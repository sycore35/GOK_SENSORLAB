"""
GÖK SENSORLAB - Laboratuvar API (/api/lab/*)
Sanal donanım, çok kanallı edinim, DSP, spektrogram, tetik, kalibrasyon, donanım yöneticisi,
sensör füzyonu, deney oturumları, dışa aktarım ve kalibrasyon raporu.
"""

import re
import time
import threading
from typing import List, Optional, Dict, Any

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from backend.lab import dsp, sensorcal, fusion, experiments, exportx, report
from backend.lab.engine import LabEngine
from backend.lab.hardware import serial_ports
from backend.lab.virtual import SIGNAL_KINDS, DEFAULT_PARAMS

router = APIRouter(prefix="/api/lab", tags=["lab"])

_ENGINE: Optional[LabEngine] = None
_ENGINE_LOCK = threading.Lock()


def get_engine() -> LabEngine:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = LabEngine()
            _ENGINE.start(auto_virtual=False)   # sanal sensör yalnız kullanıcı butonuyla başlar
        return _ENGINE


def set_engine(engine: Optional[LabEngine]):
    global _ENGINE
    _ENGINE = engine


def shutdown_engine():
    global _ENGINE
    if _ENGINE is not None:
        _ENGINE.stop()
        _ENGINE = None


def _bad(e: Exception, code: int = 400):
    raise HTTPException(status_code=code, detail=str(e.args[0]) if e.args else str(e))


# -- modeller ---------------------------------------------------------------
class FilterSpec(BaseModel):
    type: str = "none"                 # none | fir | iir
    kind: str = "lowpass"
    cutoff: Any = None                 # sayı veya [f1, f2]
    order: int = Field(4, ge=1, le=12)
    numtaps: int = Field(101, ge=3, le=2001)
    family: str = "butter"
    window: str = "hamming"
    zero_phase: bool = True
    ripple_db: float = 1.0


class AnalyzeReq(BaseModel):
    channel: str
    window_s: float = Field(2.0, gt=0, le=60)
    filter: Optional[FilterSpec] = None
    window: str = "hann"
    nperseg: int = Field(1024, ge=16, le=16384)


class SpectrogramReq(BaseModel):
    channel: str
    window_s: float = Field(5.0, gt=0, le=60)
    nperseg: int = Field(256, ge=16, le=4096)
    overlap: float = Field(0.75, ge=0, lt=0.95)
    filter: Optional[FilterSpec] = None


class VirtualChannelReq(BaseModel):
    id: str = Field(..., pattern=r"^[A-Za-z0-9_.\-]{1,40}$")
    name: str = ""
    kind: str
    fs: float = Field(1000.0, gt=0, le=50000)
    unit: str = "V"
    params: Dict[str, Any] = {}
    clock_offset_s: float = 0.0


class TriggerReq(BaseModel):
    channel: str
    level: float
    edge: str = "rising"
    hysteresis: float = 0.0
    pre_s: float = Field(0.05, ge=0, le=10)
    post_s: float = Field(0.2, ge=0, le=10)
    mode: str = "single"
    auto_timeout_s: float = Field(2.0, gt=0, le=60)
    holdoff_s: float = Field(0.0, ge=0, le=30)
    arm: bool = True


class FusionReq(BaseModel):
    channel_a: str
    channel_b: str
    window_s: float = Field(10.0, gt=1, le=60)
    fs: float = Field(1000.0, gt=10, le=20000)
    max_lag_s: float = Field(0.5, gt=0, le=5)
    tol_s: float = Field(0.05, gt=0, le=2)
    k_sigma_a: float = 5.0
    k_sigma_b: float = 5.0
    hp_a_hz: float = 25.0
    hp_b_hz: float = 20.0


class CalPoint(BaseModel):
    x: float
    y: float


class CalFitReq(BaseModel):
    points: List[CalPoint]
    degree: int = 1
    ref_uncertainty: float = Field(0.0, ge=0)


class CalSaveReq(CalFitReq):
    sensor_id: str
    name: str = ""
    unit_in: str = "V"
    unit_out: str = ""
    notes: str = ""
    simulated: bool = False
    data_source: str = "kullanıcı girişi"


class CalCaptureReq(BaseModel):
    channel: str
    seconds: float = Field(1.0, gt=0.05, le=30)


class AnnotationReq(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)
    t: Optional[float] = None
    channel: Optional[str] = None


class ExperimentSaveReq(BaseModel):
    name: str = ""
    notes: str = ""
    window_s: Optional[float] = Field(None, gt=0, le=600)


# -- kanallar ---------------------------------------------------------------
@router.get("/channels")
def list_channels():
    e = get_engine()
    return {"channels": e.channel_list(), "signal_kinds": list(SIGNAL_KINDS), "default_params": DEFAULT_PARAMS,
            "review": e.review["name"] if e.review else None}


@router.post("/channels/virtual")
def add_virtual_channel(req: VirtualChannelReq):
    e = get_engine()
    if req.kind not in SIGNAL_KINDS:
        raise HTTPException(400, f"Geçersiz sinyal türü. Seçenekler: {', '.join(SIGNAL_KINDS)}")
    if req.id in e.channels and e.channels[req.id].get("device") != "virtual":
        raise HTTPException(400, "Bu kimlik başka bir cihazın kanalına ait.")
    d = {"id": req.id, "name": req.name or req.id, "unit": req.unit, "kind": req.kind, "fs": req.fs,
         "params": req.params, "clock_offset_s": req.clock_offset_s}
    e.virtual.hw.add_channel(d)
    e._register({**d, "device": "virtual", "simulated": True})
    e.virtual.hw._next_idx[req.id] = max(int((e.clock() - (e.virtual.hw.t0 or e.clock())) * req.fs), 0)
    return {"success": True, "channel": req.id}


@router.patch("/channels/{cid}/params")
def set_virtual_params(cid: str, params: Dict[str, Any]):
    e = get_engine()
    try:
        e.virtual.hw.set_params(cid, params)
        e.channels[cid]["params"] = e.virtual.hw.defs[cid]["params"]
    except KeyError:
        raise HTTPException(404, "Sanal kanal bulunamadı.")
    return {"success": True, "params": e.virtual.hw.defs[cid]["params"]}


@router.post("/channels/{cid}/calibration")
def assign_calibration(cid: str, body: Dict[str, Any]):
    e = get_engine()
    try:
        e.assign_calibration(cid, body.get("sensor_id"))
    except KeyError:
        raise HTTPException(404, "Kanal bulunamadı.")
    except ValueError as ex:
        _bad(ex)
    return {"success": True, "channel": cid, "sensor_id": body.get("sensor_id"), "display_unit": e.channel_unit(cid)}


@router.post("/virtual/impact")
def virtual_impact():
    e = get_engine()
    at = e.inject_impact()
    return {"success": True, "at_s": at, "message": "Sanal vuruş enjekte edildi (piezo + Hall darbesi)."}


# -- görünüm / analiz ---------------------------------------------------------
@router.get("/snapshot")
def snapshot(channels: str = Query(""), window: float = Query(2.0, gt=0, le=60), max_points: int = Query(1200, ge=100, le=5000)):
    e = get_engine()
    ids = [c for c in channels.split(",") if c] or list(e.channels.keys())
    return e.snapshot(ids, window, max_points)


@router.post("/analyze")
def analyze(req: AnalyzeReq):
    e = get_engine()
    if req.channel not in e.channels:
        raise HTTPException(404, "Kanal bulunamadı.")
    try:
        return e.analyze(req.channel, req.window_s, req.filter.model_dump() if req.filter else None, req.window, req.nperseg)
    except ValueError as ex:
        _bad(ex)


@router.post("/spectrogram")
def spectrogram(req: SpectrogramReq):
    e = get_engine()
    if req.channel not in e.channels:
        raise HTTPException(404, "Kanal bulunamadı.")
    try:
        return e.spectrogram(req.channel, req.window_s, req.nperseg, req.overlap, req.filter.model_dump() if req.filter else None)
    except ValueError as ex:
        _bad(ex)


@router.post("/filter-response")
def filter_response(spec: FilterSpec, fs: float = 1000.0):
    try:
        return dsp.filter_response(spec.model_dump(), fs)
    except (ValueError, KeyError) as ex:
        _bad(ex)


@router.get("/merged")
def merged(channels: str, fs: float = Query(500.0, gt=1, le=20000), window: float = Query(2.0, gt=0, le=60), max_points: int = 1200):
    e = get_engine()
    ids = [c for c in channels.split(",") if c in e.channels]
    if len(ids) < 1:
        raise HTTPException(400, "Geçerli kanal seçilmedi.")
    m = e.merged(ids, fs, window)
    t = m["t"]
    out = {}
    td = None
    for cid, v in m["channels"].items():
        td, vd = dsp.envelope_decimate(t - (t[-1] if len(t) else 0), np.nan_to_num(v), max_points)
        out[cid] = vd.tolist()
    return {"fs": fs, "n": int(len(t)), "t": td.tolist() if td is not None else [], "channels": out}


# -- tetik --------------------------------------------------------------------
@router.post("/trigger")
def trigger_config(req: TriggerReq):
    e = get_engine()
    try:
        return e.configure_trigger(**req.model_dump())
    except KeyError as ex:
        raise HTTPException(404, str(ex.args[0]))
    except ValueError as ex:
        _bad(ex)


@router.get("/trigger")
def trigger_status():
    return get_engine().trigger_status()


@router.post("/trigger/arm")
def trigger_arm():
    try:
        return get_engine().trigger_arm()
    except ValueError as ex:
        _bad(ex)


@router.post("/trigger/disarm")
def trigger_disarm():
    return get_engine().trigger_disarm()


@router.get("/trigger/captures")
def trigger_captures(last: int = Query(1, ge=1, le=20)):
    e = get_engine()
    return {"status": e.trigger_status(), "captures": e.trigger_captures(last)}


# -- donanım yöneticisi -------------------------------------------------------
@router.get("/hardware")
def hardware_status():
    e = get_engine()
    return {"devices": e.hardware.status(), "default_device": None}


@router.get("/hardware/ports")
def hardware_ports():
    return {"ports": serial_ports()}


@router.post("/hardware/{device_id}/connect")
def hardware_connect(device_id: str, config: Optional[Dict[str, Any]] = None):
    e = get_engine()
    try:
        res = e.connect_device(device_id, config)
    except KeyError as ex:
        raise HTTPException(404, str(ex.args[0]))
    # Başarısız bağlantı HTTP 200 + success=false döner: arayüz mesajı gösterir, sunucu hatası değildir.
    return res


@router.post("/hardware/{device_id}/disconnect")
def hardware_disconnect(device_id: str):
    e = get_engine()
    try:
        return e.hardware.disconnect(device_id)
    except KeyError as ex:
        raise HTTPException(404, str(ex.args[0]))


# -- füzyon -------------------------------------------------------------------
@router.post("/fusion")
def run_fusion(req: FusionReq):
    e = get_engine()
    for c in (req.channel_a, req.channel_b):
        if c not in e.channels:
            raise HTTPException(404, f"Kanal bulunamadı: {c}")
    m = e.merged([req.channel_a, req.channel_b], req.fs, req.window_s)
    if len(m["t"]) < 64:
        raise HTTPException(400, "Füzyon için yeterli ortak veri yok. Birkaç saniye bekleyin.")
    a, b = m["channels"][req.channel_a], m["channels"][req.channel_b]
    ok = np.isfinite(a) & np.isfinite(b)
    try:
        res = fusion.fuse(m["t"][ok], a[ok], b[ok], req.fs, req.max_lag_s, req.tol_s,
                          req.k_sigma_a, req.k_sigma_b, req.hp_a_hz, req.hp_b_hz)
    except ValueError as ex:
        _bad(ex)
    t_end = float(m["t"][-1])
    # Görüntüleme için zaman eksenini sona göre göreli yap
    res["t_ref"] = t_end
    res["events_a_rel"] = [x - t_end for x in res["events_a"]]
    res["events_b_rel"] = [x - t_end for x in res["events_b"]]
    for p in res["coincidence"]["pairs"]:
        p["t_a_rel"] = p["t_a"] - t_end
    td, ad = dsp.envelope_decimate(m["t"] - t_end, np.nan_to_num(a), 1000)
    _, bd = dsp.envelope_decimate(m["t"] - t_end, np.nan_to_num(b), 1000)
    res["trace"] = {"t": td.tolist(), "a": ad.tolist(), "b": bd.tolist()}
    res["channels"] = [req.channel_a, req.channel_b]
    res["note"] = ("Gecikme işareti: lag > 0 ise B, A'ya göre geç. Olay çakışması istatistiksel bir bağıntıdır, "
                   "nedensellik kanıtı değildir.")
    return res


# -- kalibrasyon stüdyosu -----------------------------------------------------
@router.post("/calibration/fit")
def cal_fit(req: CalFitReq):
    try:
        return sensorcal.fit_polynomial([p.x for p in req.points], [p.y for p in req.points], req.degree, req.ref_uncertainty)
    except ValueError as ex:
        _bad(ex)


@router.post("/calibration/capture")
def cal_capture(req: CalCaptureReq):
    """Seçili kanalın son N saniyesinin HAM (kalibrasyonsuz) ortalaması - nokta toplamak için."""
    e = get_engine()
    if req.channel not in e.channels:
        raise HTTPException(404, "Kanal bulunamadı.")
    t, v = e.channel_data(req.channel, last_s=req.seconds, calibrated=False)
    if len(v) < 5:
        raise HTTPException(400, "Yeterli örnek yok.")
    return {"channel": req.channel, "mean": float(np.mean(v)), "std": float(np.std(v, ddof=1)), "n": int(len(v)),
            "unit": e.channels[req.channel]["unit"], "simulated": bool(e.channels[req.channel].get("simulated"))}


@router.post("/calibration/save")
def cal_save(req: CalSaveReq):
    if not sensorcal.valid_sensor_id(req.sensor_id):
        raise HTTPException(400, "Geçersiz sensör kimliği (harf, rakam, _ ve -; en çok 40 karakter).")
    try:
        fit = sensorcal.fit_polynomial([p.x for p in req.points], [p.y for p in req.points], req.degree, req.ref_uncertainty)
    except ValueError as ex:
        _bad(ex)
    rec = sensorcal.save_calibration(req.sensor_id, req.name, req.unit_in, req.unit_out,
                                     [p.model_dump() for p in req.points], fit, req.notes,
                                     extra={"simulated": req.simulated, "data_source": req.data_source})
    return {"success": True, "sensor_id": req.sensor_id, "record": rec}


@router.get("/calibration/sensors")
def cal_list():
    return {"sensors": sensorcal.list_calibrations()}


@router.get("/calibration/sensors/{sensor_id}")
def cal_get(sensor_id: str):
    if not sensorcal.valid_sensor_id(sensor_id):
        raise HTTPException(400, "Geçersiz sensör kimliği.")
    rec = sensorcal.load_calibration(sensor_id)
    if rec is None:
        raise HTTPException(404, "Kalibrasyon bulunamadı.")
    return rec


@router.get("/calibration/sensors/{sensor_id}/report", response_class=HTMLResponse)
def cal_report(sensor_id: str):
    if not sensorcal.valid_sensor_id(sensor_id):
        raise HTTPException(400, "Geçersiz sensör kimliği.")
    rec = sensorcal.load_calibration(sensor_id)
    if rec is None:
        raise HTTPException(404, "Kalibrasyon bulunamadı.")
    return HTMLResponse(report.calibration_report_html(rec))


# -- deneyler / notlar ----------------------------------------------------------
@router.post("/annotations")
def add_annotation(req: AnnotationReq):
    return get_engine().add_annotation(req.text, req.t, req.channel)


@router.get("/annotations")
def get_annotations():
    return {"annotations": get_engine().annotations}


@router.post("/experiments")
def save_experiment(req: ExperimentSaveReq):
    e = get_engine()
    try:
        cfg = experiments.save_experiment(e, req.name, req.notes, req.window_s)
    except ValueError as ex:
        _bad(ex)
    return {"success": True, "experiment": cfg}


@router.get("/experiments")
def list_experiments():
    return {"experiments": experiments.list_experiments()}


@router.post("/experiments/leave")
def leave_experiment():
    get_engine().leave_review()
    return {"success": True, "message": "Canlı moda dönüldü."}


@router.post("/experiments/{exp_id}/open")
def open_experiment(exp_id: str):
    e = get_engine()
    try:
        cfg, data, ann = experiments.load_experiment(exp_id)
    except FileNotFoundError:
        raise HTTPException(404, "Deney bulunamadı.")
    except ValueError as ex:
        _bad(ex)
    e.load_review(cfg["name"], cfg["channels"], data, ann, cfg)
    return {"success": True, "experiment": cfg, "annotations": ann,
            "message": "Deney inceleme modunda açıldı (canlı akış durdu)."}


# -- dışa aktarım ---------------------------------------------------------------
@router.get("/export/formats")
def export_formats():
    return exportx.available_formats()


@router.get("/export")
def export(fmt: str = "csv", channels: str = "", fs: float = Query(500.0, gt=1, le=20000), window: float = Query(10.0, gt=0, le=600)):
    e = get_engine()
    ids = [c for c in channels.split(",") if c in e.channels] or list(e.channels.keys())
    if not ids:
        raise HTTPException(400, "Dışa aktarılacak kanal yok.")
    m = e.merged(ids, fs, window)
    if len(m["t"]) == 0:
        raise HTTPException(400, "Ortak zaman aralığında veri yok.")
    meta = {"units": {c: e.channel_unit(c) for c in ids}, "any_simulated": any(e.channels[c].get("simulated") for c in ids),
            "name": e.review["name"] if e.review else "canlı", "notes": e.notes}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    try:
        if fmt == "csv":
            body, mt, ext = exportx.to_csv(m, meta), "text/csv; charset=utf-8", "csv"
        elif fmt == "xlsx":
            body, mt, ext = exportx.to_xlsx(m, meta, e.annotations), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
        elif fmt in ("hdf5", "h5"):
            body, mt, ext = exportx.to_hdf5(m, meta, e.annotations), "application/x-hdf5", "h5"
        else:
            raise HTTPException(400, "Biçim csv, xlsx veya hdf5 olmalı.")
    except exportx.ExportUnavailable as ex:
        raise HTTPException(501, f"{ex} (Yedek: /api/lab/export?fmt=csv)")
    return Response(body, media_type=mt, headers={"Content-Disposition": f'attachment; filename="gok_sensorlab_{stamp}.{ext}"'})
