"""Sensör füzyonu: korelasyon gecikmesi, koherans, olay çakışması."""
import numpy as np
import pytest

from backend.lab import fusion


def test_correlation_recovers_known_delay_sign():
    fs = 1000
    rng = np.random.default_rng(4)
    a = rng.normal(0, 1, 5000)
    b = np.roll(a, 37)                              # b, a'dan 37 ms geç
    r = fusion.correlation(a, b, fs, 0.2)
    assert r["lag_s"] == pytest.approx(0.037, abs=1e-3)
    assert r["peak_corr"] > 0.99
    r2 = fusion.correlation(b, a, fs, 0.2)
    assert r2["lag_s"] == pytest.approx(-0.037, abs=1e-3)


def test_pearson_zero_lag_for_identical_and_inverted():
    x = np.sin(np.linspace(0, 20, 2000))
    assert fusion.correlation(x, x, 100)["pearson_r"] == pytest.approx(1.0)
    assert fusion.correlation(x, -x, 100)["pearson_r"] == pytest.approx(-1.0)


def test_independent_noise_has_low_correlation():
    rng = np.random.default_rng(8)
    r = fusion.correlation(rng.normal(size=20000), rng.normal(size=20000), 1000, 0.1)
    assert abs(r["pearson_r"]) < 0.03


def test_coherence_peaks_at_shared_frequency_only():
    fs = 2000; t = np.arange(0, 20, 1 / fs); rng = np.random.default_rng(9)
    common = np.sin(2 * np.pi * 120 * t)
    a = common + 0.5 * np.sin(2 * np.pi * 300 * t) + rng.normal(0, 0.3, t.size)
    b = common + 0.5 * np.sin(2 * np.pi * 710 * t + 1) + rng.normal(0, 0.3, t.size)
    cs = fusion.cross_spectrum(a, b, fs, 1024)
    f = np.array(cs["freq_hz"]); coh = np.array(cs["coherence"])
    assert cs["max_coherence_freq_hz"] == pytest.approx(120, abs=2.5)
    assert coh[np.argmin(abs(f - 120))] > 0.95
    assert coh[np.argmin(abs(f - 300))] < 0.5


def test_cross_spectrum_phase_matches_delay():
    fs = 4000; t = np.arange(0, 10, 1 / fs); f0 = 100.0; delay = 0.001
    a = np.sin(2 * np.pi * f0 * t); b = np.sin(2 * np.pi * f0 * (t - delay))
    cs = fusion.cross_spectrum(a, b, fs, 2000)
    k = int(np.argmin(abs(np.array(cs["freq_hz"]) - f0)))
    assert cs["csd_phase_rad"][k] == pytest.approx(-2 * np.pi * f0 * delay, abs=0.05)


def test_detect_events_finds_spikes_with_gap_merging():
    fs = 1000; rng = np.random.default_rng(1)
    x = rng.normal(0, 0.05, 6000)
    for te in (0.5, 2.0, 4.2):
        i = int(te * fs); x[i:i + 3] += 3.0
    x[int(2.0 * fs) + 20] += 3.0          # aynı olayın kuyruğu: birleşmeli
    ev = fusion.detect_events(x, fs, k_sigma=6, min_gap_s=0.1, hp_hz=None)
    np.testing.assert_allclose(ev, [0.5, 2.0, 4.2], atol=0.003)


def test_event_coincidence_matching_stats():
    a = [1.0, 2.0, 3.0, 4.0]
    b = [1.01, 2.02, 3.5, 9.0]
    c = fusion.event_coincidence(a, b, tol_s=0.05)
    assert c["n_matched"] == 2 and c["coincidence_rate_a"] == 0.5
    assert c["mean_delta_s"] == pytest.approx(0.015) and c["tolerance_s"] == 0.05
    assert fusion.event_coincidence([], [1.0])["coincidence_rate_a"] == 0.0


def test_event_coincidence_is_one_to_one():
    c = fusion.event_coincidence([1.0, 1.01], [1.005], tol_s=0.05)
    assert c["n_matched"] == 1
