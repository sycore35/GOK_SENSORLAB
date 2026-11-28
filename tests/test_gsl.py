"""GSL1: ayrıştırıcı, GslDevice (sahte seri), dosya içe aktarma, firmware listesi."""
import io
import json
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.lab import experiments
from backend.lab.engine import LabEngine
from backend.lab.hardware import HardwareManager, parse_gsl_line, generic_devices
from backend.main import app
from tests.test_lab_hardware import FakeSerial, wait_poll

HDR = "#GSL1 board=gok-daq-esp32 fw=1.0 ch=piezo:V:5000,hall:mT:200,ntc:degC:10\n"


class WSerial(FakeSerial):
    def __init__(self, *a):
        super().__init__(*a); self.written = b""

    def write(self, b): self.written += b


def test_parse_header_and_units():
    r = parse_gsl_line(HDR)
    assert r["type"] == "H" and r["board"] == "gok-daq-esp32" and r["fw"] == "1.0"
    assert r["channels"] == [("piezo", "V", 5000.0), ("hall", "mT", 200.0), ("ntc", "°C", 10.0)]


def test_parse_d_b_i_e():
    assert parse_gsl_line("D,1234567,ntc=24.81,hall=-0.42") == {"type": "D", "ts_us": 1234567, "values": {"ntc": 24.81, "hall": -0.42}}
    b = parse_gsl_line("B,piezo,1234000,200,0.01,0.02,-0.03")
    assert b["name"] == "piezo" and b["ts0_us"] == 1234000 and b["dt_us"] == 200 and b["values"] == [0.01, 0.02, -0.03]
    assert parse_gsl_line("I,drop=3") == {"type": "I", "text": "drop=3"}
    assert parse_gsl_line("E,ADS1115 yok") == {"type": "E", "text": "ADS1115 yok"}


@pytest.mark.parametrize("line", ["", "merhaba", "D,abc,x=1", "D,1,x", "D,1,x=zz", "B,piezo,1,0,1.0", "B,piezo,1,200",
                                  "#GSL1 board=x", "#GSL1 ch=a:V", "#GSL1 ch=a:V:0", "1,2,3"])
def test_parse_garbage(line):
    assert parse_gsl_line(line) is None


def test_gokdaq_first_in_generic_devices():
    assert generic_devices()[0].id == "gokdaq"


def test_device_end_to_end_blocks_and_wrap():
    ser = WSerial()
    m = HardwareManager(serial_factory=lambda p, b, t: ser)
    assert m.connect("gokdaq", {"port": "/dev/fake"})["success"]
    assert ser.written == b"INFO\n"
    start = (1 << 32) - 5000                           # 5 ms sonra 32-bit taşma
    lines = HDR + "".join(f"B,piezo,{(start + k * 5000) & 0xFFFFFFFF},200,{','.join('%.3f' % (j * 0.001) for j in range(25))}\n"
                          for k in range(4))
    lines += f"D,{(start + 1000) & 0xFFFFFFFF},ntc=25.5,hall=0.5\nI,drop=2\nE,ADS yok\nçöp\n"
    ser.feed(lines.encode())
    d = m.get("gokdaq")
    data = wait_poll(d, 100)
    t, v = data["gokdaq.piezo"]
    assert len(t) == 100
    assert np.all(np.diff(t) > 0), "taşma sonrası zaman geri sarmamalı"
    assert t[24] - t[0] == pytest.approx(24 * 200e-6, abs=1e-6)
    assert t[25] - t[0] == pytest.approx(5e-3, abs=1e-6)
    assert t[-1] - t[0] == pytest.approx(3 * 5e-3 + 24 * 200e-6, abs=1e-5)
    assert "gokdaq.ntc" in data
    defs = {c["id"]: c for c in d.channel_defs()}
    assert defs["gokdaq.ntc"]["unit"] == "°C" and defs["gokdaq.piezo"]["fs"] == 5000.0
    for _ in range(200):
        if d.bad_lines and d.drops:
            break
        import time; time.sleep(0.01)
    assert d.drops == 2 and d.last_error == "ADS yok" and d.bad_lines == 1 and d.board == "gok-daq-esp32"
    m.disconnect("gokdaq")


def test_engine_registers_channels_from_header():
    ser = WSerial()
    e = LabEngine(serial_factory=lambda p, b, t: ser)
    e.connect_device("gokdaq", {"port": "/dev/fake"})
    assert not any(c.startswith("gokdaq.") for c in e.channels)
    ser.feed((HDR + "B,piezo,1000,200,0.1,0.2,0.3\nD,2000,ntc=22.0\n").encode())
    import time
    for _ in range(100):
        e.tick()
        if "gokdaq.ntc" in e.buffers and len(e.buffers["gokdaq.ntc"]):
            break
        time.sleep(0.01)
    ch = {c["id"]: c for c in e.channel_list()}
    assert ch["gokdaq.ntc"]["unit"] == "°C" and "gokdaq.hall" in ch
    assert e.channels["gokdaq.piezo"]["fs"] == 5000.0 and len(e.buffers["gokdaq.piezo"]) == 3
    e.stop()


GSL = ("#GSL1 board=gok-sd fw=1.0 ch=piezo_rms:V:1000,ntc:degC:10\nI,start=2026-01-02 03:04:05\n"
       + "".join(f"D,{i * 100000},ntc={20 + i * 0.1:.2f},piezo_rms=0.0{i}\n" for i in range(20)) + "bozuk\n")


def test_import_json_and_plain(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "EXPERIMENTS_DIR", tmp_path / "exp")
    c = TestClient(app)
    r = c.post("/api/gsl/import", json={"name": "LOG 0001", "text": GSL})
    assert r.status_code == 200, r.text
    j = r.json()
    ch = {x["id"]: x for x in j["channels"]}
    assert ch["gsl.ntc"]["n"] == 20 and ch["gsl.ntc"]["unit"] == "°C" and ch["gsl.piezo_rms"]["fs"] == 1000.0 and j["bad_lines"] == 1
    cfg, data, _ = experiments.load_experiment(j["experiment_id"], tmp_path / "exp")
    t, v = data["gsl.ntc"]
    assert t[0] == 0 and t[-1] == pytest.approx(1.9) and v[-1] == pytest.approx(21.9)
    assert "start=2026-01-02" in cfg["notes"]
    r2 = c.post("/api/gsl/import", content=GSL, headers={"content-type": "text/plain"})
    assert r2.status_code == 200 and r2.json()["experiment_id"] != j["experiment_id"]


def test_import_rejects_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "EXPERIMENTS_DIR", tmp_path / "exp")
    c = TestClient(app)
    assert c.post("/api/gsl/import", json={"name": "x", "text": "merhaba\n"}).status_code == 400
    assert c.post("/api/gsl/import", content="{bozuk", headers={"content-type": "application/json"}).status_code == 400


def test_firmware_list_and_download():
    c = TestClient(app)
    cards = c.get("/api/firmware").json()
    assert {x["id"] for x in cards} == {"esp32_daq", "arduino_daq", "esp32_sd_logger", "pico_daq"}
    for x in cards:
        assert x["files"] and x["files"][0]["content"] and x["readme"] and x["title"] and x["board"] and x["language"]
    z = c.get("/api/firmware/pico_daq/download")
    assert z.status_code == 200
    assert "pico_daq/main.py" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert c.get("/api/firmware/yok/download").status_code == 404


def test_device_reset_keeps_time_monotonic():
    """Kart çalışırken sıfırlanırsa (µs sayacı 0'a döner) zaman ekseni geriye gitmemeli."""
    ser = WSerial()
    m = HardwareManager(serial_factory=lambda p, b, t: ser)
    assert m.connect("gokdaq", {"port": "/dev/fake"})["success"]
    before = "".join(f"D,{50_000_000 + k * 100_000},ntc={20 + k}\n" for k in range(5))     # t ≈ 50 s
    after = "".join(f"D,{k * 100_000},ntc={30 + k}\n" for k in range(5))                    # yeniden başladı
    ser.feed((HDR + before + HDR + after).encode())
    t, v = wait_poll(m.get("gokdaq"), 10)["gokdaq.ntc"]
    assert len(t) == 10 and np.all(np.diff(t) > 0), t
    assert v[5] == 30
    m.disconnect("gokdaq")
