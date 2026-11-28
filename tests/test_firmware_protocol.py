"""Firmware kaynaklarındaki GSL1 biçim dizgilerinin docs/GSL1_PROTOCOL_AND_PINMAP.md §3 ile tutarlılığı (kaba regresyon)."""
import re
from pathlib import Path

import pytest

from backend.lab.hardware import parse_gsl_line

ROOT = Path(__file__).resolve().parents[1]
FW = ROOT / "firmware"
FILES = {
    "esp32_daq": FW / "esp32_daq/esp32_daq.ino",
    "arduino_daq": FW / "arduino_daq/arduino_daq.ino",
    "esp32_sd_logger": FW / "esp32_sd_logger/esp32_sd_logger.ino",
    "pico_daq": FW / "pico_daq/main.py",
}
# docs §3 tablosu: kanal -> birim (SD logger'a özgü piezo_rms/piezo_pk piezo ile aynı birim: V)
DOC_UNITS = {"piezo": "V", "hall": "mT", "ntc": "degC", "aux": "V", "ax": "g", "ay": "g", "az": "g",
             "piezo_rms": "V", "piezo_pk": "V"}


def _doc_channels():
    """docs §3 tablosundaki kanal adları (ilk sütun, 'ax, ay, az' dahil)."""
    sec = (ROOT / "docs/GSL1_PROTOCOL_AND_PINMAP.md").read_text(encoding="utf-8").split("## 3.", 1)[1]
    names = set()
    for m in re.finditer(r"^\| ([a-z, ]+) \|", sec, re.M):
        names |= {x.strip() for x in m.group(1).split(",")}
    return names - {"kanal"}


def _src(name):
    return FILES[name].read_text(encoding="utf-8")


def _header_channels(src):
    """Kaynaktaki 'ad:birim:' üçlülerinin (ad, birim) çifti (fs sayısı derleme anında yazılır)."""
    return re.findall(r"([a-z_]+):(V|mV|mT|degC|g|dps|bar|Pa|A|%RH):", src)


def _data_keys(src):
    """D satırlarında kullanılan 'ad=' anahtarları (ör. ",hall=%.4f", F(",ntc="))."""
    keys = set(re.findall(r'[,"]((?:piezo_rms|piezo_pk|piezo|hall|ntc|aux|ax|ay|az))=', src))
    keys |= set(re.findall(r'\{\d+, "(hall|ntc|aux)"', src))      # ESP32 DAQ: kanal tablosu ("%s=%.4f" ile yazılır)
    return sorted(keys)


@pytest.mark.parametrize("name", FILES)
def test_header_format_and_channels_match_docs(name):
    src = _src(name)
    assert "#GSL1 board=" in src and " fw=" in src and " ch=piezo:V:" in src
    chans = _header_channels(src)
    assert {a for a, _ in chans} >= {"piezo", "hall", "ntc"}
    docs = _doc_channels()
    for ad, unit in chans:
        assert DOC_UNITS.get(ad) == unit, f"{name}: {ad} birimi {unit}, docs {DOC_UNITS.get(ad)}"
        assert ad in docs or ad in ("piezo_rms", "piezo_pk"), f"{name}: docs §3'te olmayan kanal {ad}"
    ch = ",".join(f"{a}:{u}:100" for a, u in chans)
    h = parse_gsl_line(f"#GSL1 board=x fw=1.0 ch={ch}")
    assert h and h["type"] == "H" and [c[0] for c in h["channels"]] == [a for a, _ in chans]


@pytest.mark.parametrize("name", FILES)
def test_data_line_formats_parse(name):
    src = _src(name)
    keys = _data_keys(src)
    assert {"hall", "ntc"} <= set(keys), f"{name}: D anahtarları eksik: {keys}"
    assert all(k in DOC_UNITS for k in keys)
    d = parse_gsl_line("D,1234567," + ",".join(f"{k}=1.5" for k in keys))
    assert d and d["type"] == "D" and set(d["values"]) == set(keys)
    if name != "esp32_sd_logger":      # SD logger yalnız D satırı yazar; diğerleri B bloğu da üretir
        assert re.search(r"B,piezo,", src), f"{name}: B,piezo satır biçimi yok"
        b = parse_gsl_line("B,piezo,1234000,200,0.0123,0.0131,-0.0100")
        assert b and b["name"] == "piezo" and len(b["values"]) == 3


@pytest.mark.parametrize("name", ["esp32_daq", "arduino_daq", "pico_daq"])
def test_header_repeats_every_5s(name):
    assert re.search(r"HEADER_PERIOD_MS\s*=\s*5000", _src(name))


def test_esp32_rate_limits():
    m = re.search(r"RATE_MIN = (\d+), RATE_MAX = (\d+)", _src("esp32_daq"))
    assert m and 100 <= int(m.group(1)) < int(m.group(2)) <= 10000
