"""Laboratuvar API uçtan uca (sanal saat + TestClient)."""
import io
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.lab import api as lab_api, sensorcal, experiments
from backend.lab.engine import LabEngine
from backend.main import app


class Clock:
    def __init__(self, t=2000.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(sensorcal, "SENSOR_DIR", tmp_path / "sens")
    monkeypatch.setattr(experiments, "EXPERIMENTS_DIR", tmp_path / "exp")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False)
    lab_api.set_engine(e)

    def adv(s, step=0.05):
        for _ in range(int(round(s / step))):
            c.t += step; e.tick()
    adv(4.0)
    yield TestClient(app), e, adv
    lab_api.set_engine(None)


def test_channels_and_virtual_default(ctx):
    cl, e, adv = ctx
    j = cl.get("/api/lab/channels").json()
    assert {c["id"] for c in j["channels"]} >= {"virtual.hall", "virtual.piezo", "virtual.ref"}
    assert all(c["simulated"] for c in j["channels"]) and "hall_field" in j["signal_kinds"]
    hw = cl.get("/api/lab/hardware").json()
    assert hw["default_device"] is None           # hiçbir kaynak (sanal dahil) otomatik seçilmez
    assert next(d for d in hw["devices"] if d["id"] == "virtual")["status"] == "connected"


def test_snapshot_returns_decimated_traces_and_stats(ctx):
    cl, e, adv = ctx
    j = cl.get("/api/lab/snapshot?channels=virtual.ref,virtual.piezo&window=1").json()
    ref = j["channels"]["virtual.ref"]
    assert len(ref["t"]) <= 1200 and ref["stats"]["rms"] == pytest.approx(0.707, rel=0.05)
    assert ref["t"][-1] == pytest.approx(0.0, abs=0.01)


def test_analyze_with_fir_and_validation(ctx):
    cl, e, adv = ctx
    r = cl.post("/api/lab/analyze", json={"channel": "virtual.ref", "window_s": 2,
                "filter": {"type": "fir", "kind": "lowpass", "cutoff": 100, "numtaps": 101}})
    assert r.status_code == 200
    j = r.json()
    assert j["fft"]["dominant"]["frequency_hz"] == pytest.approx(25, abs=0.5)
    assert j["stats"]["rms"] == pytest.approx(0.707, rel=0.03)
    assert cl.post("/api/lab/analyze", json={"channel": "yok"}).status_code == 404
    bad = cl.post("/api/lab/analyze", json={"channel": "virtual.ref", "filter": {"type": "iir", "cutoff": 9999}})
    assert bad.status_code == 400 and "Nyquist" in bad.json()["detail"]
    assert cl.post("/api/lab/analyze", json={"channel": "virtual.ref", "window_s": 999}).status_code == 422


def test_spectrogram_and_filter_response_and_merged(ctx):
    cl, e, adv = ctx
    j = cl.post("/api/lab/spectrogram", json={"channel": "virtual.piezo", "window_s": 3, "nperseg": 256}).json()
    assert len(j["magnitude_db"]) == len(j["freq_hz"]) and len(j["magnitude_db"][0]) == len(j["time_s"])
    fr = cl.post("/api/lab/filter-response?fs=1000", json={"type": "iir", "kind": "lowpass", "cutoff": 100}).json()
    assert len(fr["freq_hz"]) == len(fr["gain_db"])
    m = cl.get("/api/lab/merged?channels=virtual.hall,virtual.piezo&fs=300&window=2").json()
    assert set(m["channels"]) == {"virtual.hall", "virtual.piezo"} and m["n"] > 500


def test_virtual_channel_management(ctx):
    cl, e, adv = ctx
    r = cl.post("/api/lab/channels/virtual", json={"id": "sq1", "kind": "square", "fs": 500, "params": {"freq": 5}})
    assert r.status_code == 200
    adv(1.0)
    st = cl.get("/api/lab/snapshot?channels=sq1&window=0.5").json()["channels"]["sq1"]
    assert set(np.round(st["v"], 6)) <= {-1.0, 1.0} and st["stats"]["n"] > 200
    assert cl.post("/api/lab/channels/virtual", json={"id": "q", "kind": "zzz"}).status_code == 400
    p = cl.patch("/api/lab/channels/sq1/params", json={"amp": 3.0}).json()
    assert p["params"]["amp"] == 3.0
    assert cl.patch("/api/lab/channels/none/params", json={}).status_code == 404


def test_trigger_api_flow(ctx):
    cl, e, adv = ctx
    r = cl.post("/api/lab/trigger", json={"channel": "virtual.piezo", "level": 0.5, "edge": "rising", "pre_s": 0.01,
                                          "post_s": 0.05, "mode": "single"}).json()
    assert r["state"] == "armed" and r["configured"]
    adv(2.0)
    j = cl.get("/api/lab/trigger/captures?last=1").json()
    assert j["status"]["state"] == "done" and len(j["captures"]) == 1
    cap = j["captures"][0]
    assert 0 < cap["pre_samples"] <= 50 and cap["t_rel"][0] < 0 < cap["t_rel"][-1]
    assert cl.post("/api/lab/trigger/arm").json()["state"] == "armed"
    assert cl.post("/api/lab/trigger/disarm").json()["state"] == "idle"
    assert cl.post("/api/lab/trigger", json={"channel": "yok", "level": 0}).status_code == 404
    assert cl.post("/api/lab/trigger", json={"channel": "virtual.ref", "level": 0, "edge": "x"}).status_code == 400


def test_hardware_failures_are_reported_not_raised(ctx):
    cl, e, adv = ctx
    r = cl.post("/api/lab/hardware/esp32/connect", json={"port": "/dev/tty.NOPE"})
    assert r.status_code == 200 and r.json()["success"] is False and r.json()["device"]["status"] == "error"
    r = cl.post("/api/lab/hardware/nidaq/connect", json={})
    assert r.json()["success"] is False and r.json()["message"]
    assert cl.post("/api/lab/hardware/xyz/connect", json={}).status_code == 404
    assert cl.post("/api/lab/hardware/esp32/disconnect").json()["device"]["status"] == "disconnected"
    assert "ports" in cl.get("/api/lab/hardware/ports").json()
    adv(0.5)
    assert cl.get("/api/lab/snapshot?channels=virtual.ref&window=0.3").json()["channels"]["virtual.ref"]["stats"]["n"] > 50


def test_fusion_hall_piezo_finds_coincident_impacts(ctx):
    cl, e, adv = ctx
    adv(8.0)
    j = cl.post("/api/lab/fusion", json={"channel_a": "virtual.hall", "channel_b": "virtual.piezo",
                                        "window_s": 10, "fs": 1000}).json()
    c = j["coincidence"]
    assert c["n_a"] >= 5 and c["n_b"] >= 5
    assert c["coincidence_rate_a"] >= 0.9 and abs(c["mean_delta_s"]) < 0.02
    assert j["correlation_envelope"]["peak_corr"] > 0.1 and "nedensellik" in j["note"]
    assert j["cross_spectrum"]["max_coherence"] > 0.0 and len(j["trace"]["t"]) > 100


def test_calibration_studio_end_to_end_virtual_helmholtz(ctx):
    cl, e, adv = ctx
    pts = []
    for b in [-10, -6, -3, 0, 3, 6, 10]:
        cl.patch("/api/lab/channels/virtual.hall/params", json={"b_dc_mt": b, "b_ac_mt": 0.0, "pulse_mt": 0.0, "noise_mt": 0.005})
        adv(1.0)
        cap = cl.post("/api/lab/calibration/capture", json={"channel": "virtual.hall", "seconds": 0.5}).json()
        pts.append({"x": cap["mean"], "y": float(b)})
    lin = cl.post("/api/lab/calibration/fit", json={"points": pts, "degree": 1}).json()
    cub = cl.post("/api/lab/calibration/fit", json={"points": pts, "degree": 3}).json()
    assert lin["gain"] == pytest.approx(10.0, rel=0.02)             # 100 mV/mT -> 10 mT/V
    assert cub["r_squared"] > lin["r_squared"] and cub["linearity_error_pct_fs"] < lin["linearity_error_pct_fs"]
    assert cub["max_abs_residual"] < 0.05
    s = cl.post("/api/lab/calibration/save", json={"points": pts, "degree": 3, "sensor_id": "hall_demo", "name": "Hall demo",
                                                   "unit_in": "V", "unit_out": "mT", "simulated": True}).json()
    assert s["success"]
    assert cl.get("/api/lab/calibration/sensors").json()["sensors"][0]["sensor_id"] == "hall_demo"
    # kanala ata: kalibre değer = referans alan
    a = cl.post("/api/lab/channels/virtual.hall/calibration", json={"sensor_id": "hall_demo"}).json()
    assert a["display_unit"] == "mT"
    cl.patch("/api/lab/channels/virtual.hall/params", json={"b_dc_mt": 5.0})
    adv(1.0)
    snap = cl.get("/api/lab/snapshot?channels=virtual.hall&window=0.5").json()["channels"]["virtual.hall"]
    assert snap["unit"] == "mT" and snap["stats"]["mean"] == pytest.approx(5.0, abs=0.1)
    rep = cl.get("/api/lab/calibration/sensors/hall_demo/report")
    assert rep.status_code == 200 and "text/html" in rep.headers["content-type"]
    for token in ("Yöntem", "Katsayılar", "Belirsizlik", "<svg", "R²", "SANAL"):
        assert token in rep.text
    assert cl.get("/api/lab/calibration/sensors/yok/report").status_code == 404
    assert cl.get("/api/lab/calibration/sensors/..%2Fx").status_code in (400, 404)


def test_calibration_validation_errors(ctx):
    cl, e, adv = ctx
    r = cl.post("/api/lab/calibration/fit", json={"points": [{"x": 1, "y": 1}], "degree": 1})
    assert r.status_code == 400
    r = cl.post("/api/lab/calibration/save", json={"points": [{"x": 1, "y": 1}, {"x": 2, "y": 2}], "sensor_id": "../hack"})
    assert r.status_code == 400
    assert cl.post("/api/lab/channels/virtual.hall/calibration", json={"sensor_id": "yok"}).status_code == 400


def test_experiment_save_open_annotate_leave_via_api(ctx):
    cl, e, adv = ctx
    cl.post("/api/lab/annotations", json={"text": "Test notu", "channel": "virtual.piezo"})
    s = cl.post("/api/lab/experiments", json={"name": "api deney", "notes": "x"}).json()
    eid = s["experiment"]["id"]
    assert cl.get("/api/lab/experiments").json()["experiments"][0]["id"] == eid
    o = cl.post(f"/api/lab/experiments/{eid}/open").json()
    assert o["annotations"][0]["text"] == "Test notu"
    assert cl.get("/api/lab/channels").json()["review"] == "api deney"
    assert cl.post("/api/lab/analyze", json={"channel": "virtual.ref", "window_s": 1}).status_code == 200
    assert cl.post("/api/lab/experiments/yok/open").status_code == 404
    assert cl.post("/api/lab/experiments/leave").json()["success"]
    assert cl.get("/api/lab/channels").json()["review"] is None
    adv(1.0)
    assert cl.post("/api/lab/annotations", json={"text": ""}).status_code == 422


def test_export_endpoints_all_formats_and_fallback(ctx, monkeypatch):
    cl, e, adv = ctx
    r = cl.get("/api/lab/export?fmt=csv&channels=virtual.hall,virtual.ref&fs=100&window=2")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and b"time_s" in r.content
    r = cl.get("/api/lab/export?fmt=xlsx&fs=100&window=2")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = cl.get("/api/lab/export?fmt=hdf5&fs=100&window=2")
    assert r.status_code == 200 and r.content[:8] == b"\x89HDF\r\n\x1a\n"
    assert cl.get("/api/lab/export?fmt=pdf").status_code == 400
    import sys
    monkeypatch.setitem(sys.modules, "h5py", None)
    r = cl.get("/api/lab/export?fmt=hdf5&fs=100&window=2")
    assert r.status_code == 501 and "fmt=csv" in r.json()["detail"]
    assert cl.get("/api/lab/export/formats").json()["hdf5"]["available"] is False


def test_impact_endpoint_generates_response(ctx):
    cl, e, adv = ctx
    e.virtual.hw.impact_period_s = 0
    adv(0.5)
    cl.post("/api/lab/virtual/impact")
    adv(0.5)
    st = cl.get("/api/lab/snapshot?channels=virtual.piezo&window=0.5").json()["channels"]["virtual.piezo"]["stats"]
    assert st["peak"] > 0.5


def test_legacy_endpoints_still_work(ctx):
    cl, e, adv = ctx
    assert cl.get("/api/system/status").json()["status"] == "ONLINE"
    assert cl.get("/").status_code == 200


def test_server_engine_does_not_autostart_virtual(monkeypatch):
    lab_api.set_engine(None)
    try:
        e = lab_api.get_engine()
        assert e.virtual.status != "connected" and e.channel_list() == []
    finally:
        lab_api.shutdown_engine()
