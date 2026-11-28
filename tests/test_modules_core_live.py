"""Modül 1-19 sayısal doğruluk testleri."""
import numpy as np
import pytest

from tests.test_suite import env  # noqa: F401
from backend.suite.modules import _daq, _drivers, m07_conditioning as m07, m17_protocols as m17


def kpi(r, label):
    return next(k["value"] for k in r["kpis"] if k["label"] == label)


def test_m01_overview(env):
    reg, ctx = env
    r = reg.run("dashboard", "overview", {}, ctx)
    assert kpi(r, "Aktif kanal") >= 1 and kpi(r, "Veri kaybı") >= 0


def test_m02_project_experiment_flow(env):
    reg, ctx = env
    reg.run("projects", "projects", {"action": "create", "name": "P"}, ctx)
    pid = ctx.store("projects").all()[0]["id"]
    reg.run("projects", "experiments", {"action": "add", "project_id": pid, "name": "E", "config": "{}"}, ctx)
    r = reg.run("projects", "project_report", {"project_id": pid}, ctx)
    assert kpi(r, "Deney") == 1
    reg.run("projects", "projects", {"action": "clone", "project_id": pid}, ctx)
    assert len(ctx.store("experiments").all()) == 2


def test_m03_capabilities(env):
    reg, ctx = env
    r = reg.run("hardware", "capabilities", {"family": "ads1115"}, ctx)
    assert r["tables"][0]["rows"][0][6] == 16


def test_m04_semver():
    assert _drivers.compatible("1.1.0") and not _drivers.compatible("2.0.0")


def test_m05_hall_conversion(env):
    reg, ctx = env
    r = reg.run("sensors", "detail", {"sensor": "drv5055z1", "volts": 2.6}, ctx)
    assert kpi(r, "Dönüşüm (2.6 V)") == pytest.approx(1.0)


def test_m06_lsb(env):
    reg, ctx = env
    r = reg.run("channels", "configure", {"name": "P", "type": "AI", "mode": "single", "pin": 34, "unit": "mV", "adc_bits": 12, "vmin": 0, "vmax": 3.3, "fs": 1000,
                                          "gain": 1000, "offset": 0, "enabled": True, "color": "#e4572e", "group": "g", "sensor": "", "description": "", "save": False}, ctx)
    assert kpi(r, "ADC LSB") == pytest.approx(3.3 / 4096 * 1e3)


def test_m07_physics():
    assert m07.k_emf_mv(100) == pytest.approx(4.096, abs=2e-3) and m07.k_emf_mv(1000) == pytest.approx(41.276, abs=2e-3)
    assert float(m07.rtd_resistance(100)) == pytest.approx(138.5055, abs=1e-3)
    assert m07.rtd_temperature(138.5055) == pytest.approx(100, abs=1e-3)
    assert m07.bridge_ratio("quarter", 2.1e-3) == pytest.approx(2.1e-3 / (4 + 2 * 2.1e-3))


def test_m07_4_20(env):
    reg, ctx = env
    r = reg.run("conditioning", "loop", {"mode": "4-20", "value": 50, "lo": 0, "hi": 100, "rshunt": 250}, ctx)
    assert kpi(r, "Döngü akımı") == pytest.approx(12.0)


def test_m08_overflow(env):
    reg, ctx = env
    r = reg.run("acquisition", "simulate", {"mode": "continuous", "buffer": "ring", "channels": 1, "fs": 1000, "duration": 5, "block": 100, "capacity": 150, "consumer": 0.5, "batches": 1}, ctx)
    assert kpi(r, "Taşma kaybı") > 0


def test_m09_drift_estimate(env):
    reg, ctx = env
    r = reg.run("timebase", "clock", {"drift_ppm": 50, "sw_jitter_us": 100}, ctx)
    assert kpi(r, "Kestirilen kayma") == pytest.approx(50, abs=15)


def test_m10_window_pulse(env):
    reg, ctx = env
    r = reg.run("trigger", "advanced", {"source": "gen:pulse", "kind": "pulse", "noise": 0, "freq": 10, "low": 0.5, "wmin_ms": 5, "wmax_ms": 20}, ctx)
    assert kpi(r, "Olay") >= 15


def test_m10_condition():
    a = np.array([0, 1, 1, 0.]); b = np.array([1, 1, -1, 1.])
    from backend.suite.modules.m10_trigger import eval_cond
    assert eval_cond("a > 0.5 and b > 0", {"a": a, "b": b}).tolist() == [False, True, False, False]


def test_m11_packet_loss_detected(env):
    reg, ctx = env
    r = reg.run("integrity", "packets", {"loss_pct": 10, "dup_pct": 0, "crc_pct": 0, "fs": 500, "duration": 2}, ctx)
    assert 5 < kpi(r, "Paket kaybı") < 15


def test_m11_faults(env):
    reg, ctx = env
    assert kpi(reg.run("integrity", "signal", {"fault": "open"}, ctx), "Açık devre") == "EVET"
    assert kpi(reg.run("integrity", "signal", {"fault": "saturate"}, ctx), "ADC doygunluğu") > 1


def test_m12_budget(env):
    reg, ctx = env
    r = reg.run("profiler", "budget", {"baud": 460800, "fs": 1000}, ctx)
    pkt = _daq.typical_packet_bytes()
    assert kpi(r, "Teorik azami paket hızı") == pytest.approx(46080 / pkt)
    assert kpi(r, "Ölçülen paket kaybı") == 0
    lo = reg.run("profiler", "budget", {"baud": 115200, "fs": 1000}, ctx)
    assert kpi(lo, "Ölçülen paket kaybı") > 30


def test_m13_autoscale(env):
    reg, ctx = env
    r = reg.run("oscilloscope", "scope", {"source": "gen:sine", "noise": 0, "amp": 2, "freq": 50, "coupling": "DC", "ch2": False}, ctx)
    assert kpi(r, "CH1 Vpp") == pytest.approx(4.0, abs=0.1)


def test_m14_measurements(env):
    reg, ctx = env
    r = reg.run("measurements", "measure", {"source": "gen:sine", "freq": 50, "amp": 2, "noise": 0, "fs": 10000, "duration": 2}, ctx)
    assert kpi(r, "Vpp") == pytest.approx(4, abs=0.01) and kpi(r, "Vrms") == pytest.approx(2 / np.sqrt(2), abs=0.01) and kpi(r, "Frekans") == pytest.approx(50, abs=0.1)
    sq = reg.run("measurements", "measure", {"source": "gen:square", "freq": 20, "amp": 1, "noise": 0, "fs": 10000, "duration": 2}, ctx)
    assert kpi(sq, "Görev oranı") == pytest.approx(50, abs=1)


def test_m15_generator(env):
    reg, ctx = env
    r = reg.run("generator", "generate", {"kind": "sine", "amp": 2, "offset": 0, "freq": 100, "fs": 10000, "duration": 0.1, "limit": 5}, ctx)
    assert kpi(r, "Tepe-tepe") == pytest.approx(4, abs=0.01)
    assert kpi(reg.run("generator", "generate", {"amp": 10, "limit": 5}, ctx), "Çıkış limiti aşımı") > 0


def test_m16_parser(env):
    reg, ctx = env
    r = reg.run("serial", "parser", {}, ctx)
    assert kpi(r, "Uyuşmayan") == 1


def test_m17_decoders():
    assert m17.crc16_modbus(bytes.fromhex("010300000002")) == 0x0BC4
    assert m17.nmea_cs("GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W") == 0x6A
    assert m17.lin_pid(0x01) == 0xC1 and m17.lin_pid(0x10) == 0x50
    assert "PGN=65265" in m17.dec_j1939("18FEF100#FFFFFFFFFFFFFFFF")[1]


def test_m17_all_samples(env):
    reg, ctx = env
    for proto, _ in m17.PROTOS:
        r = reg.run("protocols", "decode", {"protocol": proto}, ctx)
        assert r["tables"][0]["rows"]
    assert kpi(reg.run("protocols", "decode", {"protocol": "modbus_rtu"}, ctx), "Hatalı") == 0


def test_m18_record_and_compression(env):
    reg, ctx = env
    r = reg.run("recording", "record", {"mode": "manual", "man_start": 0.5, "man_stop": 1.5, "fs": 2000, "duration": 2}, ctx)
    assert kpi(r, "Kaydedilen süre") == pytest.approx(1.0, abs=0.01)
    t = reg.run("recording", "record", {"mode": "triggered", "level": 0.5, "freq": 5}, ctx)
    assert kpi(t, "Kaydedilen süre") < 2


def test_m19_quantization(env):
    reg, ctx = env
    r = reg.run("virtual", "chain", {"device": "esp32", "sensor": "hall", "noise": 0.3, "tau": 0}, ctx)
    assert kpi(r, "Nicemleme gürültüsü (rms)") == pytest.approx(kpi(r, "Kuramsal LSB/√12"), rel=0.15)
