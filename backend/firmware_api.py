"""
GÖK SENSORLAB - Firmware ve GSL dosyası API'si
  POST /api/gsl/import            GSL1 dosyasını (SD logger vb.) deney kaydı olarak içe aktar
  GET  /api/firmware              firmware/ klasöründeki kartlar (kaynak kod + README)
  GET  /api/firmware/{id}/download  kartın klasörü zip olarak
"""
import io
import json
import zipfile
from typing import Any, Dict, List

import numpy as np
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from backend.config import PROJECT_ROOT
from backend.lab import experiments
from backend.lab.hardware import parse_gsl_line

router = APIRouter()

FIRMWARE_DIR = PROJECT_ROOT / "firmware"
CARDS = {
    "esp32_daq": ("GOK DAQ - ESP32 DAQ", "ESP32-DevKitC", "C++ (Arduino)"),
    "arduino_daq": ("Arduino Uno/Nano DAQ", "Arduino Uno / Nano", "C++ (Arduino)"),
    "esp32_sd_logger": ("ESP32 SD kart kaydedici", "ESP32-DevKitC + microSD", "C++ (Arduino)"),
    "pico_daq": ("Raspberry Pi Pico DAQ", "Raspberry Pi Pico", "MicroPython"),
}
_TEXT_EXT = {".ino", ".py", ".md", ".h", ".cpp", ".txt"}
MAX_IMPORT_BYTES = 50_000_000


def _unwrap(raw: int, state: Dict[str, int]) -> int:
    v = raw + state["wrap"] * (1 << 32)
    if state["last"] is not None:
        if v - state["last"] < -(1 << 31):
            state["wrap"] += 1; v += 1 << 32
        elif v - state["last"] > (1 << 31) and state["wrap"] > 0:
            v -= 1 << 32
    if state["last"] is None or v > state["last"]:
        state["last"] = v
    return v


def parse_gsl_text(text: str) -> Dict[str, Any]:
    """GSL1 metni -> {channels: {ad: (t_s, değer)}, units, fs, info, bad}. Zaman 0'dan başlar."""
    st = {"wrap": 0, "last": None}
    raw: Dict[str, List] = {}
    units: Dict[str, str] = {}
    fs_hdr: Dict[str, float] = {}
    info: List[str] = []
    bad = 0
    for line in text.splitlines():
        r = parse_gsl_line(line)
        if r is None:
            if line.strip() and not line.startswith("#"):
                bad += 1
            continue
        k = r["type"]
        if k == "H":
            for n, u, fs in r["channels"]:
                units[n] = u; fs_hdr[n] = fs
        elif k == "I":
            info.append(r["text"])
        elif k == "D":
            t = _unwrap(r["ts_us"], st) / 1e6
            for n, v in r["values"].items():
                raw.setdefault(n, []).append((t, v))
        elif k == "B":
            t0 = _unwrap(r["ts0_us"], st) / 1e6
            dt = r["dt_us"] / 1e6
            raw.setdefault(r["name"], []).extend((t0 + i * dt, v) for i, v in enumerate(r["values"]))
    if not raw:
        raise ValueError("Dosyada geçerli GSL1 veri satırı (D/B) bulunamadı.")
    tmin = min(a[0][0] for a in raw.values())
    out = {}
    for n, lst in raw.items():
        a = np.array(lst, dtype=float)
        a = a[np.argsort(a[:, 0], kind="stable")]
        out[n] = (a[:, 0] - tmin, a[:, 1])
    return {"channels": out, "units": units, "fs": fs_hdr, "info": info, "bad": bad}


class _ImportEngine:
    """save_experiment'in beklediği en küçük motor arayüzü."""

    def __init__(self, channels, data):
        self.channels, self._data, self.annotations = channels, data, []
        self.hardware = type("HW", (), {"status": staticmethod(lambda: [])})()

    def channel_data(self, cid, last_s=None, calibrated=False):
        return self._data[cid]

    def trigger_status(self):
        return {}


@router.post("/api/gsl/import")
async def gsl_import(request: Request):
    body = await request.body()
    if len(body) > MAX_IMPORT_BYTES:
        raise HTTPException(413, "Dosya çok büyük (en çok 50 MB).")
    name, text = "gsl_import", body.decode("utf-8", "replace")
    if "json" in (request.headers.get("content-type") or ""):
        try:
            j = json.loads(text)
            name, text = str(j.get("name") or name), str(j.get("text") or "")
        except (ValueError, AttributeError):
            raise HTTPException(400, "Geçersiz JSON. Beklenen: {name, text}.")
    try:
        p = parse_gsl_text(text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    chans, data, meta = {}, {}, []
    for n, (t, v) in p["channels"].items():
        cid = f"gsl.{n}"
        fs = p["fs"].get(n) or (1.0 / float(np.median(np.diff(t))) if len(t) > 2 and np.median(np.diff(t)) > 0 else 1.0)
        chans[cid] = {"id": cid, "name": n, "unit": p["units"].get(n, "V"), "fs": fs, "device": "gsl_file", "simulated": False}
        data[cid] = (t, v)
        meta.append({"id": cid, "unit": chans[cid]["unit"], "n": int(len(v)), "fs": fs})
    notes = "GSL1 dosyasından içe aktarıldı. " + " | ".join(p["info"][:5])
    try:
        cfg = experiments.save_experiment(_ImportEngine(chans, data), name=name, notes=notes,
                                          extra_config={"imported_from": name, "bad_lines": p["bad"]})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"experiment_id": cfg["id"], "channels": meta, "bad_lines": p["bad"]}


def _card_dir(card_id: str):
    if card_id not in CARDS:
        raise HTTPException(404, f"Bilinmeyen kart: {card_id}")
    return FIRMWARE_DIR / card_id


def _card_files(d):
    return sorted(f for f in d.iterdir() if f.is_file() and f.suffix.lower() in _TEXT_EXT) if d.is_dir() else []


@router.get("/api/firmware")
def firmware_list():
    out = []
    for cid, (title, board, lang) in CARDS.items():
        d = FIRMWARE_DIR / cid
        files = [{"name": f.name, "content": f.read_text(encoding="utf-8", errors="replace")}
                 for f in _card_files(d) if f.name.lower() != "readme.md"]
        rd = d / "README.md"
        out.append({"id": cid, "title": title, "board": board, "language": lang, "files": files,
                    "readme": rd.read_text(encoding="utf-8", errors="replace") if rd.exists() else ""})
    return out


@router.get("/api/firmware/{card_id}/download")
def firmware_download(card_id: str):
    d = _card_dir(card_id)
    files = _card_files(d)
    if not files:
        raise HTTPException(404, "Kart dosyaları bulunamadı.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f"{card_id}/{f.name}")
    return Response(buf.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{card_id}.zip"'})
