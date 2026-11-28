"""Çok kanallı edinim motoru: sanal saatle deterministik entegrasyon testleri."""
import numpy as np
import pytest

from backend.lab.engine import LabEngine, ChannelBuffer
from backend.lab import sensorcal


class Clock:
    def __init__(self, t=1000.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture
def eng(tmp_path, monkeypatch):
    monkeypatch.setattr(sensorcal, "SENSOR_DIR", tmp_path / "sensors")
    clk = Clock()
    e = LabEngine(clock=clk)
    e.start(threaded=False)
    e.clk = clk
    return e


def advance(e, secs, step=0.05):
    n = int(round(secs / step))
    for _ in range(n):
        e.clk.t += step
        e.tick()


def test_ring_buffer_wraps_and_keeps_latest_in_order():
    b = ChannelBuffer(100)
    b.append(np.arange(70.0), np.arange(70.0))
    b.append(np.arange(70.0, 130.0), np.arange(70.0, 130.0))
    t, v = b.get()
    assert len(t) == 100 and t[0] == 30 and t[-1] == 129 and np.all(np.diff(t) == 1)
    t, v = b.get(last_s=9.5)
    assert t[0] == 120
    assert b.total == 130


def test_virtual_mode_is_default_and_streams_all_channels(eng):
    assert eng.virtual.status == "connected"
    advance(eng, 3.0)
    ids = {c["id"] for c in eng.channel_list()}
    assert {"virtual.hall", "virtual.piezo", "virtual.ref"} <= ids
    for c in eng.channel_list():
        assert c["simulated"] is True and c["samples"] >= int(3.0 * c["fs"]) - 1


def test_each_channel_keeps_its_own_native_rate(eng):
    advance(eng, 2.0)
    assert eng.channel_fs("virtual.hall") == pytest.approx(500, rel=0.01)
    assert eng.channel_fs("virtual.piezo") == pytest.approx(5000, rel=0.01)


def test_merged_timeline_has_common_grid_and_matches_reference_sine(eng):
    advance(eng, 3.0)
    m = eng.merged(["virtual.hall", "virtual.piezo", "virtual.ref"], 400.0, 2.0)
    t = m["t"]
    assert np.allclose(np.diff(t), 1 / 400.0)
    ref = m["channels"]["virtual.ref"]
    np.testing.assert_allclose(ref, np.sin(2 * np.pi * 25.0 * (t - eng.virtual.hw.t0)), atol=0.02)
    assert not any(np.isnan(v).any() for v in m["channels"].values())


def test_analyze_ref_channel_matches_sine_theory(eng):
    advance(eng, 3.0)
    r = eng.analyze("virtual.ref", window_s=2.0)
    assert r["fft"]["dominant"]["frequency_hz"] == pytest.approx(25.0, abs=0.3)
    assert r["stats"]["rms"] == pytest.approx(1 / np.sqrt(2), rel=0.02)
    assert r["stats"]["crest_factor"] == pytest.approx(np.sqrt(2), rel=0.03)
    f = np.array(r["psd"]["freq_hz"])
    assert f[np.argmax(r["psd"]["psd"])] == pytest.approx(25.0, abs=2.0)


def test_filtering_through_engine_removes_mains_hum_from_hall(eng):
    eng.virtual.hw.set_params("virtual.hall", {"pulse_mt": 0.0})
    advance(eng, 4.0)
    raw = eng.analyze("virtual.hall", window_s=3.0)
    filt = eng.analyze("virtual.hall", window_s=3.0, filt={"type": "iir", "kind": "lowpass", "cutoff": 20.0, "order": 6})
    def amp_at(res, f0):
        f = np.array(res["fft"]["freq_hz"]); a = np.array(res["fft"]["amplitude"])
        return a[np.argmin(abs(f - f0))]
    assert amp_at(raw, 50.0) == pytest.approx(0.005, rel=0.1)                   # 0.05 mT * 0.1 V/mT = 5 mV şebeke tırmanışı
    assert amp_at(filt, 50.0) < amp_at(raw, 50.0) * 0.01
    assert filt["v_raw"] is not None


def test_analysis_without_data_gives_clear_error(tmp_path):
    e = LabEngine(clock=Clock())
    e.start(threaded=False)
    with pytest.raises(ValueError, match="yeterli veri"):
        e.analyze("virtual.ref", 1.0)


def test_spectrogram_of_piezo_shows_ringdown_band(eng):
    advance(eng, 5.0)
    sg = eng.spectrogram("virtual.piezo", window_s=4.0, nperseg=512)
    f = np.array(sg["freq_hz"]); m = np.array(sg["magnitude_db"])
    band = m[np.argmin(abs(f - 180))].max()
    far = m[np.argmin(abs(f - 1200))].max()
    assert band > far + 30


def test_trigger_captures_virtual_impact_with_pre_and_post(eng):
    eng.configure_trigger("virtual.piezo", level=0.5, edge="rising", pre_s=0.01, post_s=0.05, mode="normal", holdoff_s=0.5)
    advance(eng, 4.0)
    caps = eng.trigger.captures
    assert len(caps) >= 2
    t0 = eng.virtual.hw.t0
    rel = [c["trigger_time"] - t0 for c in caps]
    assert rel[0] == pytest.approx(0.35, abs=0.003)         # ilk periyodik vuruş 0.35 s
    assert rel[1] - rel[0] == pytest.approx(1.2, abs=0.003)
    c = caps[0]
    assert c["pre_samples"] == 50 and c["post_samples"] == 250
    out = eng.trigger_captures(1)[0]
    assert out["stats"]["peak"] > 0.5 and out["t_rel"][0] < 0 < out["t_rel"][-1]


def test_single_trigger_then_manual_impact_and_rearm(eng):
    eng.configure_trigger("virtual.piezo", level=0.5, pre_s=0.01, post_s=0.02, mode="single")
    advance(eng, 1.0)
    assert eng.trigger.state == "done" and len(eng.trigger.captures) == 1
    eng.virtual.hw.impact_period_s = 0
    eng.trigger_arm()
    advance(eng, 0.5)
    assert eng.trigger.state == "armed"
    at = eng.inject_impact()
    advance(eng, 0.5)
    assert len(eng.trigger.captures) == 2
    assert eng.trigger.captures[1]["trigger_time"] - eng.virtual.hw.t0 == pytest.approx(at, abs=0.005)


def test_trigger_requires_known_channel(eng):
    with pytest.raises(KeyError):
        eng.configure_trigger("yok", 0.0)


def test_calibration_assignment_changes_displayed_values_and_unit(eng):
    sensorcal.save_calibration("hall_t", "Hall T", "V", "mT", [{"x": 2.5, "y": 0.0}, {"x": 3.5, "y": 10.0}],
                               sensorcal.fit_polynomial([2.5, 3.5], [0.0, 10.0], 1))
    eng.virtual.hw.set_params("virtual.hall", {"b_dc_mt": 4.0, "b_ac_mt": 0.0, "pulse_mt": 0.0, "nonlinearity": 0.0})
    advance(eng, 1.0)
    eng.assign_calibration("virtual.hall", "hall_t")
    _, raw = eng.channel_data("virtual.hall", last_s=0.5, calibrated=False)
    _, cal = eng.channel_data("virtual.hall", last_s=0.5)
    assert raw.mean() == pytest.approx(2.9, abs=0.01) and cal.mean() == pytest.approx(4.0, abs=0.1)
    assert eng.channel_unit("virtual.hall") == "mT"
    with pytest.raises(ValueError):
        eng.assign_calibration("virtual.hall", "yok_kalibrasyon")
    eng.assign_calibration("virtual.hall", None)
    assert eng.channel_unit("virtual.hall") == "V"


def test_real_device_failure_does_not_break_virtual_acquisition(eng):
    r = eng.connect_device("nidaq", {})
    assert r["success"] is False
    advance(eng, 1.0)
    assert eng.channels["virtual.ref"]["active"] and eng.buffers["virtual.ref"].total > 900


def test_annotations_use_latest_timestamp(eng):
    advance(eng, 1.0)
    a = eng.add_annotation("  vuruş  ", channel="virtual.piezo")
    assert a["text"] == "vuruş" and a["t"] == pytest.approx(eng.clk.t, abs=0.1)


def test_analyze_spectrum_decimation_keeps_peaks():
    """Spektrum 1500 noktaya seyreltilirken tepe genlikleri kaybolmamalı (harmonik/THD doğruluğu)."""
    import numpy as np
    from backend.lab.engine import LabEngine
    class C:
        t = 100.0
        def __call__(self): return self.t
    c = C(); e = LabEngine(clock=c); e.start(threaded=False)
    for _ in range(60): c.t += 0.05; e.tick()
    r = e.analyze("virtual.v_l1", window_s=2.0)
    f, a = np.array(r["fft"]["freq_hz"]), np.array(r["fft"]["amplitude"])
    a1 = a[np.argmin(abs(f - 50))]; a5 = a[abs(f - 250) < 2].max(); a7 = a[abs(f - 350) < 2].max()
    assert abs(a1 - 325.3) < 3 and abs(a5 - 0.03 * 325.3) < 0.5 and abs(a7 - 0.015 * 325.3) < 0.3, (a1, a5, a7)
