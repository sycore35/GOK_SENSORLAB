"""DSP testleri: bilinen analitik sinyallere karşı doğrulama."""
import numpy as np
import pytest

from backend.lab import dsp


def sine(a, f, fs, dur, phase=0.0, offset=0.0):
    t = np.arange(int(fs * dur)) / fs
    return t, offset + a * np.sin(2 * np.pi * f * t + phase)


def test_rms_of_sine_is_amplitude_over_sqrt2():
    t, x = sine(2.0, 50.0, 10000, 1.0)          # tam sayıda periyot
    s = dsp.basic_stats(x)
    assert s["rms"] == pytest.approx(2.0 / np.sqrt(2), rel=1e-4)
    assert s["peak"] == pytest.approx(2.0, rel=1e-3)
    assert s["peak_to_peak"] == pytest.approx(4.0, rel=1e-3)
    assert s["crest_factor"] == pytest.approx(np.sqrt(2), rel=1e-3)   # sinüs tepe faktörü = √2


def test_stats_with_dc_offset_separates_ac_rms():
    t, x = sine(1.0, 20.0, 5000, 1.0, offset=3.0)
    s = dsp.basic_stats(x)
    assert s["mean"] == pytest.approx(3.0, abs=1e-3)
    assert s["ac_rms"] == pytest.approx(1 / np.sqrt(2), rel=1e-3)
    assert s["rms"] == pytest.approx(np.sqrt(9 + 0.5), rel=1e-3)


def test_square_wave_crest_factor_is_one():
    t = np.arange(10000) / 10000
    x = np.where((t * 10) % 1 < 0.5, 1.0, -1.0)
    assert dsp.basic_stats(x)["crest_factor"] == pytest.approx(1.0, rel=1e-3)


def test_fft_peak_frequency_and_amplitude_bin_aligned():
    t, x = sine(1.5, 50.0, 1000, 1.0)
    f, a = dsp.fft_spectrum(x, 1000)
    k = int(np.argmax(a))
    assert f[k] == pytest.approx(50.0, abs=1e-9)
    assert a[k] == pytest.approx(1.5, rel=0.01)


def test_fft_dominant_frequency_interpolates_between_bins():
    t, x = sine(1.0, 123.4, 2000, 1.0)
    f, a = dsp.fft_spectrum(x, 2000)
    dom = dsp.dominant_frequency(f, a)
    assert dom["frequency_hz"] == pytest.approx(123.4, abs=0.25)


def test_fft_two_tones_resolved():
    t, x1 = sine(1.0, 100.0, 4000, 1.0)
    _, x2 = sine(0.5, 400.0, 4000, 1.0)
    f, a = dsp.fft_spectrum(x1 + x2, 4000)
    assert a[np.argmin(abs(f - 100))] == pytest.approx(1.0, rel=0.02)
    assert a[np.argmin(abs(f - 400))] == pytest.approx(0.5, rel=0.02)
    assert a[np.argmin(abs(f - 250))] < 0.01


def test_welch_psd_power_and_peak():
    t, x = sine(2.0, 80.0, 2000, 8.0)
    f, p = dsp.welch_psd(x, 2000, nperseg=1000)
    assert f[np.argmax(p)] == pytest.approx(80.0, abs=2.0)
    df = f[1] - f[0]
    assert np.sum(p) * df == pytest.approx(2.0 ** 2 / 2, rel=0.03)     # güç = A²/2


def test_welch_white_noise_total_power_is_variance():
    rng = np.random.default_rng(1)
    x = rng.normal(0, 0.7, 40000)
    f, p = dsp.welch_psd(x, 1000, nperseg=512)
    assert np.sum(p) * (f[1] - f[0]) == pytest.approx(0.49, rel=0.05)


@pytest.mark.parametrize("spec", [
    {"type": "fir", "kind": "lowpass", "cutoff": 50.0, "numtaps": 201},
    {"type": "iir", "kind": "lowpass", "cutoff": 50.0, "order": 6, "family": "butter"},
    {"type": "iir", "kind": "lowpass", "cutoff": 50.0, "order": 6, "family": "cheby1", "ripple_db": 0.5},
    {"type": "iir", "kind": "lowpass", "cutoff": 50.0, "order": 4, "family": "bessel"},
])
def test_lowpass_passes_low_blocks_high(spec):
    fs = 2000
    _, lo = sine(1.0, 10.0, fs, 2.0)
    _, hi = sine(1.0, 400.0, fs, 2.0)
    y_lo = dsp.apply_filter(lo, fs, spec)
    y_hi = dsp.apply_filter(hi, fs, spec)
    mid = slice(400, -400)
    assert dsp.basic_stats(y_lo[mid])["peak"] == pytest.approx(1.0, rel=0.08)
    assert dsp.basic_stats(y_hi[mid])["peak"] < 0.02


def test_highpass_removes_dc_and_slow_drift():
    fs = 1000
    t, x = sine(1.0, 100.0, fs, 3.0, offset=5.0)
    y = dsp.apply_filter(x, fs, {"type": "iir", "kind": "highpass", "cutoff": 20.0, "order": 4})
    assert abs(np.mean(y[500:-500])) < 0.01
    assert dsp.basic_stats(y[500:-500])["ac_rms"] * np.sqrt(2) == pytest.approx(1.0, rel=0.03)


def test_bandpass_and_bandstop_fir():
    fs = 2000
    t = np.arange(4 * fs) / fs
    x = np.sin(2 * np.pi * 50 * t) + np.sin(2 * np.pi * 300 * t)
    bp = dsp.apply_filter(x, fs, {"type": "fir", "kind": "bandpass", "cutoff": [250, 350], "numtaps": 301})
    f, a = dsp.fft_spectrum(bp[600:-600], fs)
    assert a[np.argmin(abs(f - 300))] > 0.9 and a[np.argmin(abs(f - 50))] < 0.02
    bs = dsp.apply_filter(x, fs, {"type": "fir", "kind": "bandstop", "cutoff": [250, 350], "numtaps": 301})
    f, a = dsp.fft_spectrum(bs[600:-600], fs)
    assert a[np.argmin(abs(f - 50))] > 0.9 and a[np.argmin(abs(f - 300))] < 0.02


def test_causal_filter_has_group_delay_but_zero_phase_does_not():
    fs = 1000
    t, x = sine(1.0, 5.0, fs, 2.0)
    spec = {"type": "fir", "kind": "lowpass", "cutoff": 40.0, "numtaps": 101}
    y0 = dsp.apply_filter(x, fs, {**spec, "zero_phase": True})
    y1 = dsp.apply_filter(x, fs, {**spec, "zero_phase": False})
    c0 = np.argmax(np.correlate(y0[300:-300], x[300:-300], "full")) - (len(x[300:-300]) - 1)
    c1 = np.argmax(np.correlate(y1[300:-300], x[300:-300], "full")) - (len(x[300:-300]) - 1)
    assert c0 == 0 and abs(c1 - 50) <= 1      # (101-1)/2 örnek grup gecikmesi


def test_invalid_filter_parameters_raise_clear_errors():
    with pytest.raises(ValueError, match="Nyquist"):
        dsp.design_iir("lowpass", 1000, 600.0)
    with pytest.raises(ValueError):
        dsp.design_fir("bandpass", 1000, 100.0)
    with pytest.raises(ValueError):
        dsp.design_fir("nope", 1000, 100.0)


def test_filter_response_is_minus3db_at_cutoff_for_butterworth():
    r = dsp.filter_response({"type": "iir", "kind": "lowpass", "cutoff": 100.0, "order": 4, "family": "butter"}, 2000, n=2048)
    f = np.array(r["freq_hz"]); g = np.array(r["gain_db"])
    assert g[np.argmin(abs(f - 100))] == pytest.approx(-3.01, abs=0.15)


def test_spectrogram_tracks_frequency_change_over_time():
    fs = 2000
    _, a = sine(1.0, 100.0, fs, 2.0)
    _, b = sine(1.0, 400.0, fs, 2.0)
    x = np.concatenate([a, b])
    sg = dsp.stft_spectrogram(x, fs, nperseg=256, overlap=0.75)
    f = np.array(sg["freq_hz"]); m = np.array(sg["magnitude_db"]); tt = np.array(sg["time_s"])
    early = f[np.argmax(m[:, np.argmin(abs(tt - 0.8))])]
    late = f[np.argmax(m[:, np.argmin(abs(tt - 3.2))])]
    assert early == pytest.approx(100, abs=fs / 256)
    assert late == pytest.approx(400, abs=fs / 256)
    assert m.shape == (len(f), len(tt))


def test_common_timeline_aligns_channels_with_different_rates_and_offsets():
    ta = 100.00 + np.arange(0, 5, 1 / 100.0)           # 100 Hz
    tb = 100.0037 + np.arange(0, 5, 1 / 1000.0)        # 1 kHz, 3.7 ms saat ofseti
    va, vb = 2 * ta, -1 * tb + 7
    m = dsp.common_timeline({"a": (ta, va), "b": (tb, vb)}, 250.0)
    t = m["t"]
    assert t[0] == pytest.approx(tb[0], abs=1e-9)                       # ortak kesişim
    assert t[-1] <= ta[-1] + 1e-9
    np.testing.assert_allclose(m["channels"]["a"], 2 * t, atol=1e-6)    # doğrusal sinyal tam yeniden oluşur
    np.testing.assert_allclose(m["channels"]["b"], -t + 7, atol=1e-6)
    assert not np.isnan(m["channels"]["a"]).any()


def test_common_timeline_antialiases_when_downsampling():
    fs = 5000
    t = np.arange(0, 2, 1 / fs)
    x = np.sin(2 * np.pi * 1000 * t)            # 200 Hz ızgarada tam 5. harmonik -> DC'ye katlanırdı
    m = dsp.common_timeline({"x": (t, x)}, 200.0)
    assert np.nanstd(m["channels"]["x"][20:-20]) < 0.02


def test_resample_outside_coverage_is_nan():
    out = dsp.resample_to_grid([1, 2, 3], [1, 2, 3], [0, 1.5, 4])
    assert np.isnan(out[0]) and np.isnan(out[2]) and out[1] == pytest.approx(1.5)


def test_envelope_decimate_keeps_narrow_spike():
    t = np.arange(100000) / 1000.0
    x = np.zeros_like(t); x[54321] = 9.0
    td, xd = dsp.envelope_decimate(t, x, 800)
    assert len(xd) <= 800 and xd.max() == 9.0
