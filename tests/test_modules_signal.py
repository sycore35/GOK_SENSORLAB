"""GOK_SENSORLAB modül 20–35 sayısal doğruluk testleri."""
import numpy as np
import pytest

from backend.lab import api as lab_api, sensorcal, experiments
from backend.lab.engine import LabEngine
from backend.suite import contract
from backend.suite.contract import Ctx
from backend.suite.modules import _dsp2 as D
from backend.suite.registry import Registry


class Clock:
    def __init__(self, t=5000.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("suite2040")
    mp = pytest.MonkeyPatch()
    mp.setattr(contract, "STORE_DIR", tmp / "store")
    mp.setattr(sensorcal, "SENSOR_DIR", tmp / "sens")
    mp.setattr(experiments, "EXPERIMENTS_DIR", tmp / "exp")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False)
    for _ in range(80):
        c.t += 0.05; e.tick()
    lab_api.set_engine(e)
    reg = Registry()
    yield reg, Ctx(engine=e, registry=reg)
    lab_api.set_engine(None); mp.undo()


def kpi(r, label):
    return next(k["value"] for k in r["kpis"] if k["label"] == label)


def test_m20_chain_stream_and_history(env):
    reg, ctx = env
    r = reg.run("processing", "run", {"chain": "detrend|lowpass:200|rms_window:0.05"}, ctx)
    assert kpi(r, "Blok sayısı") == 3 and len(r["tables"][0]["rows"]) == 3
    s = reg.run("processing", "stream", {}, ctx)
    assert kpi(s, "Gerçek zamanlı ≡ çevrimdışı hata") < 1e-9
    assert reg.run("processing", "chains", {"action": "history"}, ctx)["tables"][0]["rows"]
    with pytest.raises(ValueError):
        reg.run("processing", "run", {"chain": "bilinmeyen:1"}, ctx)


def test_m21_butterworth_cutoff(env):
    reg, ctx = env
    r = reg.run("filters", "design", {"family": "butter", "kind": "lowpass", "fc": 100, "order": 4}, ctx)
    assert abs(kpi(r, "Ölçülen −3 dB frekansı") - 100) < 3
    a = reg.run("filters", "adaptive", {}, ctx)
    assert kpi(a, "Bastırma") > 15


def test_m23_dwt_reconstruction_and_cwt_peak(env):
    reg, ctx = env
    assert kpi(reg.run("timefreq", "dwt", {}, ctx), "Mükemmel geri çatım hatası") < 1e-9
    r = reg.run("timefreq", "cwt", {"source": "gen:sine", "freq": 100, "noise": 0, "fs": 2000, "duration": 1}, ctx)
    assert abs(kpi(r, "En güçlü ölçek frekansı") - 100) < 6
    assert abs(kpi(r, "Maks |W|") - 1.0) < 0.1


def test_m24_calculus_and_stats(env):
    reg, ctx = env
    r = reg.run("timedomain", "calculus", {}, ctx)
    assert abs(kpi(r, "Türev tepe") - 2 * np.pi * 5) < 0.2
    s = reg.run("timedomain", "stats", {"noise": 0, "freq": 50, "amp": 2}, ctx)
    assert abs(kpi(s, "RMS") - 2 / np.sqrt(2)) < 0.01 and abs(kpi(s, "Tepe faktörü") - np.sqrt(2)) < 0.02


def test_m25_allan_white_noise_slope(env):
    reg, ctx = env
    r = reg.run("statistics", "allan", {"source": "gen:white", "fs": 1000, "duration": 20}, ctx)
    assert abs(kpi(r, "log-log eğim") + 0.5) < 0.08
    g = reg.run("statistics", "grr", {}, ctx)
    assert kpi(g, "GRR σ") > kpi(g, "Tekrarlanabilirlik σ (cihaz)")


def test_m26_event_count(env):
    reg, ctx = env
    r = reg.run("transient", "events", {}, ctx)
    assert kpi(r, "Olay sayısı") == 5 and abs(kpi(r, "Ort. aralık") - 0.5) < 0.01


def test_m27_frf_recovers_fn_and_delay(env):
    reg, ctx = env
    r = reg.run("crosschannel", "frf", {"fn": 120, "zeta": 0.05}, ctx)
    assert abs(kpi(r, "Tepe frekansı (|H1|)") - 120) / 120 < 0.03
    assert abs(kpi(r, "ζ (yarı-güç)") - 0.05) < 0.01
    d = reg.run("crosschannel", "delay", {"delay_ms": 7.3}, ctx)
    assert abs(kpi(d, "Gecikme (GCC-PHAT)") - 7.3) < 0.2


def test_m28_safe_formula(env):
    reg, ctx = env
    r = reg.run("mathchannels", "formula", {}, ctx)
    assert abs(kpi(r, "Ortalama") - 1500) < 5
    for bad in ('__import__("os")', "a.__class__", "a[0]", "(lambda: 1)()"):
        with pytest.raises(ValueError):
            reg.run("mathchannels", "formula", {"expr": bad}, ctx)
    u = reg.run("mathchannels", "units", {"from_unit": "g", "to_unit": "m/s2"}, ctx)
    assert abs(kpi(u, "Çarpan (b→hedef, ofsetsiz)") - 9.80665) < 1e-6
    with pytest.raises(ValueError):
        reg.run("mathchannels", "units", {"from_unit": "g", "to_unit": "Pa"}, ctx)


def test_m29_kalman_beats_gyro_and_raw(env):
    reg, ctx = env
    r = reg.run("fusion", "imu", {}, ctx)
    k, g, a = kpi(r, "RMSE Kalman"), kpi(r, "RMSE jiroskop integrali"), kpi(r, "RMSE ivmeden açı")
    assert k < a and k < g and kpi(r, "RMSE tamamlayıcı") < a
    h = reg.run("fusion", "hall_piezo", {"delay_ms": 12}, ctx)
    assert abs(kpi(h, "Zarf gecikmesi (piezo−Hall)") - 12) < 3


def test_m30_time_shift_detection(env):
    reg, ctx = env
    r = reg.run("reference", "compare", {"test_shift_ms": 1.5, "test_gain": 1.05}, ctx)
    assert abs(kpi(r, "Zaman kayması") - 1.5) < 0.1 and abs(kpi(r, "Genlik sapması (RMS)") - 5.0) < 0.3
    assert kpi(r, "NCC (maks)") > 0.99


def test_m31_velocity_by_frequency_domain_integration(env):
    reg, ctx = env
    r = reg.run("vibration", "overall", {"source": "gen:sine", "freq": 100, "amp": 1, "noise": 0, "fs": 5000, "duration": 2}, ctx)
    exp = (1 / np.sqrt(2)) / (2 * np.pi * 100) * 1000
    assert abs(kpi(r, "Toplam hız RMS") - exp) / exp < 0.02


def test_m32_rpm_and_runup_resonance(env):
    reg, ctx = env
    assert abs(kpi(reg.run("rotating", "rpm", {}, ctx), "Ortalama RPM") - 1500) < 1
    r = reg.run("rotating", "runup", {"fn": 30, "zeta": 0.05}, ctx)
    assert abs(kpi(r, "Rezonans devri") - 1800) < 120
    t = reg.run("rotating", "torsional", {"f_tors": 40, "amp_deg": 0.3}, ctx)
    assert abs(kpi(t, "Burulma frekansı") - 40) < 0.5 and abs(kpi(t, "Burulma genliği") - 0.3) < 0.03


def test_m33_bearing_frequencies_and_classification(env):
    reg, ctx = env
    r = reg.run("bearing", "freqs", {"nb": 9, "d": 7.94, "pitch": 39.04, "rpm": 1500}, ctx)
    assert abs(kpi(r, "BPFO") - 3.585 * 25) < 0.2 and abs(kpi(r, "BPFI") - 5.415 * 25) < 0.2
    d = reg.run("bearing", "diagnose", {"fault": "bpfo"}, ctx)
    assert kpi(d, "Sınıflandırma") == "BPFO"
    g = reg.run("bearing", "gearbox", {"severity": 0.0}, ctx)
    assert kpi(g, "Yan bant oranı (SER)") < 0.05


def test_m34_srs_resonance_gain(env):
    reg, ctx = env
    r = reg.run("impact", "srs", {"source": "gen:sine", "freq": 100, "amp": 1, "noise": 0, "fs": 5000, "duration": 2, "q": 10,
                                  "f_min": 100, "f_max": 200, "points": 8, "compare": False}, ctx)
    assert abs(kpi(r, "SRS tepe") - 10) < 1.0
    i = reg.run("impact", "impact", {}, ctx)
    assert kpi(i, "Darbe sayısı") == 6 or kpi(i, "Darbe sayısı") == 5


def test_m35_modal_identification(env):
    reg, ctx = env
    r = reg.run("modal", "fit", {}, ctx)
    rows = r["tables"][0]["rows"]
    assert len(rows) == 3 and all(abs(x[3]) < 0.5 for x in rows) and all(abs(x[5] - x[4]) < 0.004 for x in rows)
    s = reg.run("modal", "shapes", {}, ctx)
    assert kpi(s, "MAC köşegen min") > 0.99
    o = reg.run("modal", "oma", {}, ctx)
    assert kpi(o, "MAC min") > 0.99


def test_dsp2_helpers():
    a, ds = D.wavedec(np.random.default_rng(0).standard_normal(256), "db4", 4)
    assert np.allclose(D.waverec(a, ds, "db4")[:256], D.waverec(a, ds, "db4"))
    x = np.random.default_rng(1).standard_normal(256)
    a, ds = D.wavedec(x, "haar", 3)
    assert np.max(np.abs(D.waverec(a, ds, "haar") - x)) < 1e-12
