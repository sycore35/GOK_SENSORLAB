"""Sanal donanım: sinyaller analitik beklentilerle eşleşmeli."""
import numpy as np
import pytest

from backend.lab import dsp, virtual
from backend.lab.virtual import VirtualHardware, generate, event_times


def T(fs, dur): return np.arange(int(fs * dur)) / fs


def test_sine_values_exact():
    t = T(1000, 1.0)
    y = generate("sine", t, {"amp": 2.0, "freq": 5.0, "offset": 1.0, "phase_deg": 30})
    np.testing.assert_allclose(y, 1.0 + 2.0 * np.sin(2 * np.pi * 5 * t + np.pi / 6), atol=1e-12)


def test_square_duty_cycle_and_levels():
    t = T(10000, 1.0)
    y = generate("square", t, {"amp": 1.0, "freq": 10.0, "duty": 0.25})
    assert set(np.unique(y)) == {-1.0, 1.0}
    assert np.mean(y > 0) == pytest.approx(0.25, abs=0.01)


def test_noise_statistics():
    y = generate("noise", T(20000, 1.0), {"std": 0.3, "offset": 0.5}, rng=np.random.default_rng(7))
    assert y.mean() == pytest.approx(0.5, abs=0.02) and y.std() == pytest.approx(0.3, rel=0.03)


def test_impulses_at_event_times_with_given_width():
    t = T(10000, 1.0)
    y = generate("impulses", t, {"amp": 2.0, "width_s": 0.004, "noise_std": 0.0}, events=np.array([0.2, 0.7]))
    assert t[np.argmax(y[:5000])] == pytest.approx(0.2, abs=1e-4) and y.max() == pytest.approx(2.0, rel=1e-3)
    half = t[y > 1.0]
    first = half[half < 0.5]
    assert (first[-1] - first[0]) == pytest.approx(0.004, rel=0.1)       # FWHM = width_s


def test_piezo_ringdown_frequency_and_decay_match_theory():
    fs = 20000
    p = {"amp": 1.0, "f_n_hz": 200.0, "zeta": 0.02, "noise_std": 0.0, "hum_amp": 0.0}
    t = T(fs, 1.0)
    y = generate("piezo_ringdown", t, p, events=np.array([0.1]))
    assert np.all(y[t < 0.1] == 0)
    seg = y[(t >= 0.1) & (t < 0.4)]
    f, a = dsp.fft_spectrum(seg, fs, "hann", detrend=False)
    fd = 200.0 * np.sqrt(1 - 0.02 ** 2)
    assert dsp.dominant_frequency(f, a)["frequency_hz"] == pytest.approx(fd, abs=1.0)
    # Zarf: iki periyot farkla genlik oranı exp(-ζ ωn Δt)
    wn = 2 * np.pi * 200
    env1 = np.max(np.abs(y[(t >= 0.1) & (t < 0.1 + 1 / 200)]))
    k = 20
    env2 = np.max(np.abs(y[(t >= 0.1 + k / 200) & (t < 0.1 + (k + 1) / 200)]))
    assert env2 / env1 == pytest.approx(np.exp(-0.02 * wn * k / 200), rel=0.06)


def test_hall_field_transfer_function_and_clipping():
    p = {"b_dc_mt": 5.0, "b_ac_mt": 0.0, "mains_mt": 0.0, "noise_mt": 0.0, "pulse_mt": 0.0, "nonlinearity": 0.0}
    y = generate("hall_field", T(100, 1.0), p)
    np.testing.assert_allclose(y, 2.5 + 0.1 * 5.0)          # DRV5055Z1: 100 mV/mT, Vq = 2.5 V
    y = generate("hall_field", T(100, 0.1), {**p, "b_dc_mt": 500.0, "nonlinearity": 0.0})
    assert y.max() <= 5.0                                   # besleme rayına kırpılır


def test_hall_pulse_follows_event_with_delay():
    p = {"b_dc_mt": 0.0, "b_ac_mt": 0.0, "mains_mt": 0.0, "noise_mt": 0.0, "pulse_mt": 8.0, "pulse_delay_s": 0.004,
         "pulse_width_s": 0.006, "nonlinearity": 0.0}
    t = T(5000, 1.0)
    y = generate("hall_field", t, p, events=np.array([0.5]))
    assert t[np.argmax(y)] == pytest.approx(0.504, abs=3e-4)
    assert y.max() == pytest.approx(2.5 + 0.8, rel=1e-3)


def test_unknown_kind_raises():
    with pytest.raises(ValueError):
        generate("bogus", T(10, 1), {})


def test_event_times_periodic_and_manual():
    ev = event_times(0.0, 5.0, 2.0, 0.5, [3.3])
    np.testing.assert_allclose(ev, [0.5, 2.5, 3.3, 4.5])


def test_virtual_hardware_polls_contiguous_timestamped_blocks():
    hw = VirtualHardware()
    hw.start(1000.0)
    got = {}
    for now in (1000.3, 1000.55, 1001.0, 1002.0):
        for cid, (t, v) in hw.poll(now).items():
            got.setdefault(cid, ([], []))
            got[cid][0].append(t); got[cid][1].append(v)
    for cid, d in hw.defs.items():
        t = np.concatenate(got[cid][0])
        fs = d["fs"]
        assert len(t) == int(2.0 * fs) + 1
        assert np.allclose(np.diff(t), 1 / fs)             # süreklilik: kayıp/yinelenen örnek yok
        assert t[0] == pytest.approx(1000.0)


def test_virtual_clock_offset_shifts_timestamps_only():
    hw = VirtualHardware()
    hw.defs["virtual.hall"]["clock_offset_s"] = 0.0037
    hw.start(50.0)
    out = hw.poll(50.5)
    assert out["virtual.hall"][0][0] == pytest.approx(50.0037)
    assert out["virtual.piezo"][0][0] == pytest.approx(50.0)


def test_inject_impact_creates_piezo_response():
    hw = VirtualHardware(impact_period_s=0)           # periyodik vuruş yok
    hw.defs["virtual.piezo"]["params"] = {"noise_std": 0.0, "hum_amp": 0.0}
    hw.start(0.0)
    hw.inject_impact(at_s=0.5)
    out = hw.poll(1.0)
    t, v = out["virtual.piezo"]
    assert np.max(np.abs(v[t - 0.0 < 0.5])) == 0.0
    assert np.max(np.abs(v[t > 0.5])) > 1.0


def test_default_channels_cover_signal_kinds_and_add_channel_validates():
    hw = VirtualHardware()
    assert {d["kind"] for d in hw.defs.values()} >= {"hall_field", "piezo_ringdown", "sine"}
    with pytest.raises(ValueError):
        hw.add_channel({"id": "x", "kind": "bogus", "fs": 100})
    hw.add_channel({"id": "sq", "name": "kare", "kind": "square", "fs": 200, "params": {}})
    assert "sq" in hw.defs
