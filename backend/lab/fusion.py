"""
GÖK SENSORLAB - Sensör Füzyonu (Hall + Piezo ortak analiz)
Korelasyon (gecikme tahmini), çapraz spektrum + koherans, olay çakışması (coincidence).
Girdiler ortak zaman ızgarasında eşit uzunlukta iki dizidir (bkz. dsp.common_timeline).
"""

from typing import Dict, Any, List, Optional
import numpy as np
from scipy import signal as sps

from backend.lab import dsp


def correlation(a, b, fs: float, max_lag_s: float = 0.5) -> Dict[str, Any]:
    """
    Sıfır gecikmede Pearson r ve normalize çapraz korelasyon tepe noktası.
    lag_s > 0  =>  b, a'ya göre GEÇ (b(t) ≈ a(t - lag)).
    """
    a = np.asarray(a, float); b = np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    n = min(a.size, b.size)
    if n < 8:
        raise ValueError("Korelasyon için yeterli ortak örnek yok.")
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    na, nb = np.sqrt(np.sum(a * a)), np.sqrt(np.sum(b * b))
    if na == 0 or nb == 0:
        return {"pearson_r": 0.0, "peak_corr": 0.0, "lag_s": 0.0, "lags_s": [0.0], "xcorr": [0.0]}
    r0 = float(np.sum(a * b) / (na * nb))
    full = sps.correlate(b, a, mode="full", method="fft") / (na * nb)
    lags = sps.correlation_lags(n, n, mode="full")
    m = int(max_lag_s * fs)
    sel = np.abs(lags) <= m
    lags, full = lags[sel], full[sel]
    k = int(np.argmax(np.abs(full)))
    step = max(1, len(lags) // 600)
    return {"pearson_r": r0, "peak_corr": float(full[k]), "lag_s": float(lags[k] / fs),
            "lags_s": (lags[::step] / fs).tolist(), "xcorr": full[::step].tolist()}


def cross_spectrum(a, b, fs: float, nperseg: int = 512) -> Dict[str, Any]:
    a = np.asarray(a, float); b = np.asarray(b, float)
    n = min(a.size, b.size)
    nperseg = int(min(nperseg, n))
    if nperseg < 16:
        raise ValueError("Çapraz spektrum için yeterli örnek yok.")
    f, pxy = sps.csd(a[:n], b[:n], fs=fs, nperseg=nperseg, noverlap=nperseg // 2)
    f2, coh = sps.coherence(a[:n], b[:n], fs=fs, nperseg=nperseg, noverlap=nperseg // 2)
    kmax = int(np.argmax(coh[1:]) + 1)
    return {"freq_hz": f.tolist(), "csd_mag": np.abs(pxy).tolist(), "csd_phase_rad": np.angle(pxy).tolist(),
            "coherence": coh.tolist(), "max_coherence": float(coh[kmax]), "max_coherence_freq_hz": float(f2[kmax])}


def detect_events(x, fs: float, k_sigma: float = 5.0, min_gap_s: float = 0.1, hp_hz: Optional[float] = 5.0,
                  t0: float = 0.0) -> List[float]:
    """
    Dayanıklı (MAD tabanlı) eşik ile olay zamanları. |x| > k * σ_robust olan bölgelerin
    ilk eşik aşımı alınır; min_gap_s içindeki tekrarlar birleştirilir.
    """
    x = np.asarray(x, float)
    x = np.nan_to_num(x, nan=float(np.nanmedian(x)) if np.isfinite(x).any() else 0.0)
    if hp_hz and hp_hz < fs / 2 * 0.9 and x.size > 40:
        x = dsp.apply_filter(x, fs, {"type": "iir", "kind": "highpass", "cutoff": hp_hz, "order": 2, "zero_phase": True})
    x = x - np.median(x)
    sigma = 1.4826 * np.median(np.abs(x))
    if sigma <= 0:
        sigma = float(np.std(x)) or 1.0
    idx = np.nonzero(np.abs(x) > k_sigma * sigma)[0]
    events: List[float] = []
    if idx.size:
        # eşik üstü örnekleri min_gap_s'den kısa aralıklarla gruplayıp her grubun başlangıcını olay say
        starts = np.concatenate([[0], np.nonzero(np.diff(idx) > min_gap_s * fs)[0] + 1])
        events = [float(t0 + idx[i] / fs) for i in starts]
    return events


def event_coincidence(ev_a: List[float], ev_b: List[float], tol_s: float = 0.05) -> Dict[str, Any]:
    """A ve B olay listelerinin tol_s penceresinde eşleştirilmesi (açgözlü, bire-bir)."""
    a = sorted(ev_a); b = sorted(ev_b)
    used = set()
    pairs = []
    for ta in a:
        best, bj = None, None
        for j, tb in enumerate(b):
            if j in used:
                continue
            d = tb - ta
            if abs(d) <= tol_s and (best is None or abs(d) < abs(best)):
                best, bj = d, j
        if bj is not None:
            used.add(bj)
            pairs.append({"t_a": ta, "t_b": b[bj], "delta_s": float(best)})
    deltas = [p["delta_s"] for p in pairs]
    return {
        "n_a": len(a), "n_b": len(b), "n_matched": len(pairs),
        "coincidence_rate_a": len(pairs) / len(a) if a else 0.0,
        "coincidence_rate_b": len(pairs) / len(b) if b else 0.0,
        "mean_delta_s": float(np.mean(deltas)) if deltas else None,
        "std_delta_s": float(np.std(deltas)) if deltas else None,
        "pairs": pairs, "tolerance_s": tol_s,
    }


def fuse(t, a, b, fs: float, max_lag_s: float = 0.5, tol_s: float = 0.05,
         k_sigma_a: float = 5.0, k_sigma_b: float = 5.0, hp_a_hz: float = 25.0, hp_b_hz: float = 20.0) -> Dict[str, Any]:
    t = np.asarray(t, float)
    t0 = float(t[0]) if t.size else 0.0
    ev_a = detect_events(a, fs, k_sigma_a, hp_hz=hp_a_hz, t0=t0)
    ev_b = detect_events(b, fs, k_sigma_b, hp_hz=hp_b_hz, t0=t0)
    # Korelasyon için olay tabanlı zarf: yüksek geçiren sonrası |x|
    ea = np.abs(dsp.apply_filter(np.nan_to_num(a), fs, {"type": "iir", "kind": "highpass", "cutoff": hp_a_hz, "order": 2}))
    eb = np.abs(dsp.apply_filter(np.nan_to_num(b), fs, {"type": "iir", "kind": "highpass", "cutoff": hp_b_hz, "order": 2}))
    return {
        "fs": fs,
        "correlation_raw": correlation(a, b, fs, max_lag_s),
        "correlation_envelope": correlation(ea, eb, fs, max_lag_s),
        "cross_spectrum": cross_spectrum(a, b, fs),
        "events_a": ev_a, "events_b": ev_b,
        "coincidence": event_coincidence(ev_a, ev_b, tol_s),
    }
