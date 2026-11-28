"""
GÖK SENSORLAB - Gelişmiş Sinyal İşleme (DSP)
FIR/IIR süzgeç, FFT, Welch PSD, STFT spektrogram, istatistikler ve ortak zaman ekseni.
Saf numpy/scipy fonksiyonları; durum tutmaz.
"""

from typing import Dict, Any, Tuple, Optional, Sequence
import numpy as np
from scipy import signal as sps

FILTER_KINDS = ("lowpass", "highpass", "bandpass", "bandstop")
IIR_FAMILIES = ("butter", "cheby1", "bessel")


def basic_stats(x) -> Dict[str, float]:
    """RMS, tepe, tepe-tepe, tepe faktörü (crest factor) vb."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return {k: 0.0 for k in ("n", "mean", "std", "rms", "ac_rms", "min", "max", "peak", "peak_to_peak", "crest_factor")}
    mean = float(np.mean(x))
    rms = float(np.sqrt(np.mean(x ** 2)))
    ac_rms = float(np.sqrt(np.mean((x - mean) ** 2)))
    peak = float(np.max(np.abs(x)))
    return {
        "n": int(x.size),
        "mean": mean,
        "std": float(np.std(x)),
        "rms": rms,
        "ac_rms": ac_rms,
        "min": float(np.min(x)),
        "max": float(np.max(x)),
        "peak": peak,
        "peak_to_peak": float(np.max(x) - np.min(x)),
        "crest_factor": float(peak / rms) if rms > 0 else 0.0,
    }


def _norm_cutoff(cutoff, fs: float, kind: str):
    nyq = fs / 2.0
    if kind in ("bandpass", "bandstop"):
        if not isinstance(cutoff, (list, tuple)) or len(cutoff) != 2:
            raise ValueError("bandpass/bandstop için [f_alt, f_üst] gerekli.")
        lo, hi = float(cutoff[0]), float(cutoff[1])
        if not (0 < lo < hi < nyq):
            raise ValueError(f"Kesim frekansları 0 < f_alt < f_üst < Nyquist ({nyq:g} Hz) olmalı.")
        return [lo, hi]
    c = float(cutoff[0] if isinstance(cutoff, (list, tuple)) else cutoff)
    if not (0 < c < nyq):
        raise ValueError(f"Kesim frekansı 0 < f < Nyquist ({nyq:g} Hz) olmalı.")
    return c


def design_fir(kind: str, fs: float, cutoff, numtaps: int = 101, window: str = "hamming") -> np.ndarray:
    if kind not in FILTER_KINDS:
        raise ValueError(f"Bilinmeyen süzgeç türü: {kind}")
    numtaps = int(numtaps)
    if kind in ("highpass", "bandstop") and numtaps % 2 == 0:
        numtaps += 1  # tip II FIR bu türlerde kullanılamaz
    c = _norm_cutoff(cutoff, fs, kind)
    pass_zero = {"lowpass": True, "highpass": False, "bandpass": False, "bandstop": True}[kind]
    return sps.firwin(numtaps, c, pass_zero=pass_zero, window=window, fs=fs)


def design_iir(kind: str, fs: float, cutoff, order: int = 4, family: str = "butter", ripple_db: float = 1.0) -> np.ndarray:
    if kind not in FILTER_KINDS:
        raise ValueError(f"Bilinmeyen süzgeç türü: {kind}")
    if family not in IIR_FAMILIES:
        raise ValueError(f"Bilinmeyen IIR ailesi: {family}")
    c = _norm_cutoff(cutoff, fs, kind)
    btype = {"lowpass": "lowpass", "highpass": "highpass", "bandpass": "bandpass", "bandstop": "bandstop"}[kind]
    if family == "butter":
        return sps.butter(order, c, btype=btype, fs=fs, output="sos")
    if family == "cheby1":
        return sps.cheby1(order, ripple_db, c, btype=btype, fs=fs, output="sos")
    return sps.bessel(order, c, btype=btype, fs=fs, output="sos", norm="phase")


def apply_filter(x, fs: float, spec: Optional[Dict[str, Any]]) -> np.ndarray:
    """
    spec = {"type": "fir"|"iir", "kind": "lowpass"|..., "cutoff": f | [f1,f2],
            "order": n, "numtaps": n, "family": "butter", "zero_phase": True}
    spec None/"none" -> girdi aynen döner.
    """
    x = np.asarray(x, dtype=float)
    if not spec or spec.get("type") in (None, "none"):
        return x
    kind = spec.get("kind", "lowpass")
    cutoff = spec.get("cutoff")
    if cutoff is None:
        raise ValueError("Süzgeç için 'cutoff' gerekli.")
    zero_phase = bool(spec.get("zero_phase", True))
    if spec["type"] == "fir":
        taps = design_fir(kind, fs, cutoff, spec.get("numtaps", 101), spec.get("window", "hamming"))
        if x.size <= 3 * len(taps):
            raise ValueError("Sinyal FIR süzgeç uzunluğuna göre çok kısa.")
        if zero_phase:
            return sps.filtfilt(taps, [1.0], x)
        return sps.lfilter(taps, [1.0], x)
    if spec["type"] == "iir":
        sos = design_iir(kind, fs, cutoff, spec.get("order", 4), spec.get("family", "butter"), spec.get("ripple_db", 1.0))
        if zero_phase:
            return sps.sosfiltfilt(sos, x)
        return sps.sosfilt(sos, x)
    raise ValueError(f"Bilinmeyen süzgeç tipi: {spec['type']}")


def filter_response(spec: Dict[str, Any], fs: float, n: int = 256) -> Dict[str, list]:
    """Süzgecin genlik yanıtı (dB) - arayüzde gösterim için."""
    kind = spec.get("kind", "lowpass")
    if spec["type"] == "fir":
        taps = design_fir(kind, fs, spec["cutoff"], spec.get("numtaps", 101), spec.get("window", "hamming"))
        w, h = sps.freqz(taps, worN=n, fs=fs)
    else:
        sos = design_iir(kind, fs, spec["cutoff"], spec.get("order", 4), spec.get("family", "butter"), spec.get("ripple_db", 1.0))
        w, h = sps.sosfreqz(sos, worN=n, fs=fs)
    return {"freq_hz": w.tolist(), "gain_db": (20 * np.log10(np.maximum(np.abs(h), 1e-12))).tolist()}


def fft_spectrum(x, fs: float, window: str = "hann", detrend: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    """Tek taraflı genlik spektrumu. Genlik A olan bir sinüs tepe değeri ≈ A verir (pencere kazancı düzeltmeli)."""
    x = np.asarray(x, dtype=float)
    n = x.size
    if n < 4:
        return np.array([]), np.array([])
    if detrend:
        x = x - np.mean(x)
    w = sps.get_window(window, n)
    coherent_gain = np.sum(w) / n
    spec = np.fft.rfft(x * w)
    amp = np.abs(spec) / (n * coherent_gain)
    amp[1:] *= 2.0
    if n % 2 == 0:
        amp[-1] /= 2.0
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    return freqs, amp


def welch_psd(x, fs: float, nperseg: int = 1024, overlap: float = 0.5, window: str = "hann"):
    x = np.asarray(x, dtype=float)
    nperseg = int(min(nperseg, x.size))
    if nperseg < 8:
        return np.array([]), np.array([])
    f, p = sps.welch(x, fs=fs, window=window, nperseg=nperseg, noverlap=int(nperseg * overlap), detrend="constant")
    return f, p


def stft_spectrogram(x, fs: float, nperseg: int = 256, overlap: float = 0.75, window: str = "hann",
                     max_cols: int = 240, max_rows: int = 160) -> Dict[str, Any]:
    """STFT genlik spektrogramı (dB). Çıktı arayüz için sınırlı boyuta indirgenir."""
    x = np.asarray(x, dtype=float)
    nperseg = int(min(nperseg, x.size))
    if nperseg < 16:
        raise ValueError("Spektrogram için yeterli örnek yok.")
    noverlap = int(nperseg * overlap)
    f, t, sxx = sps.spectrogram(x - np.mean(x), fs=fs, window=window, nperseg=nperseg, noverlap=noverlap,
                                mode="magnitude", scaling="spectrum")
    sxx = np.asarray(sxx)
    # Zaman ekseninde indirgeme (maksimum havuzlama)
    if sxx.shape[1] > max_cols:
        k = int(np.ceil(sxx.shape[1] / max_cols))
        cols = (sxx.shape[1] // k) * k
        sxx = sxx[:, :cols].reshape(sxx.shape[0], -1, k).max(axis=2)
        t = t[:cols].reshape(-1, k).mean(axis=1)
    if sxx.shape[0] > max_rows:
        k = int(np.ceil(sxx.shape[0] / max_rows))
        rows = (sxx.shape[0] // k) * k
        sxx = sxx[:rows].reshape(-1, k, sxx.shape[1]).max(axis=1)
        f = f[:rows].reshape(-1, k).mean(axis=1)
    db = 20 * np.log10(np.maximum(sxx, 1e-12))
    return {"freq_hz": f.tolist(), "time_s": t.tolist(), "magnitude_db": db.round(2).tolist(),
            "db_min": float(db.min()), "db_max": float(db.max()), "nperseg": nperseg}


def dominant_frequency(freqs, amp, fmin: float = 0.0) -> Dict[str, float]:
    freqs = np.asarray(freqs); amp = np.asarray(amp)
    mask = freqs > fmin
    if not mask.any():
        return {"frequency_hz": 0.0, "amplitude": 0.0}
    idx = int(np.argmax(np.where(mask, amp, -1)))
    # parabolik tepe enterpolasyonu (alt-bin doğruluk)
    f0 = float(freqs[idx])
    if 0 < idx < len(amp) - 1:
        a, b, c = amp[idx - 1], amp[idx], amp[idx + 1]
        denom = (a - 2 * b + c)
        if denom != 0:
            delta = 0.5 * (a - c) / denom
            f0 = float(freqs[idx] + delta * (freqs[1] - freqs[0]))
    return {"frequency_hz": f0, "amplitude": float(amp[idx])}


# ---------------------------------------------------------------------------
# Ortak zaman ekseni (çok kanallı hizalama)
# ---------------------------------------------------------------------------
def resample_to_grid(t, v, grid) -> np.ndarray:
    """Zaman damgalı (t,v) örneklerini doğrusal enterpolasyonla `grid` üzerine taşır; kapsam dışı = NaN."""
    t = np.asarray(t, dtype=float); v = np.asarray(v, dtype=float); grid = np.asarray(grid, dtype=float)
    if t.size < 2:
        return np.full(grid.shape, np.nan)
    out = np.interp(grid, t, v)
    out[(grid < t[0]) | (grid > t[-1])] = np.nan
    return out


def common_timeline(channels: Dict[str, Tuple[np.ndarray, np.ndarray]], fs_common: float,
                    t_start: Optional[float] = None, t_end: Optional[float] = None) -> Dict[str, Any]:
    """
    Farklı hızlarda/saat ofsetlerinde örneklenmiş kanalları ortak bir ızgaraya birleştirir.
    Varsayılan aralık: tüm kanalların ortak (kesişim) kapsamı.
    """
    usable = {}
    for k, (t, v) in channels.items():
        t = np.asarray(t, dtype=float); v = np.asarray(v, dtype=float)
        if len(t) < 2:
            continue
        fs_nat = 1.0 / float(np.median(np.diff(t))) if np.median(np.diff(t)) > 0 else fs_common
        if fs_nat > 1.1 * fs_common and len(v) > 40:   # örtüşme (aliasing) önleyici alçak geçiren
            v = sps.sosfiltfilt(sps.butter(6, 0.4 * fs_common, btype="lowpass", fs=fs_nat, output="sos"), v)
        usable[k] = (t, v)
    if not usable:
        return {"t": np.array([]), "channels": {}, "fs": fs_common}
    lo = max(t[0] for t, _ in usable.values())
    hi = min(t[-1] for t, _ in usable.values())
    if t_start is not None: lo = max(lo, t_start)
    if t_end is not None: hi = min(hi, t_end)
    if hi <= lo:
        return {"t": np.array([]), "channels": {k: np.array([]) for k in usable}, "fs": fs_common}
    n = int(np.floor((hi - lo) * fs_common)) + 1
    grid = lo + np.arange(n) / fs_common
    return {"t": grid, "channels": {k: resample_to_grid(t, v, grid) for k, (t, v) in usable.items()}, "fs": fs_common}


def envelope_decimate(t, v, max_points: int = 1200) -> Tuple[np.ndarray, np.ndarray]:
    """Görüntüleme için min/maks koruyan azaltma (kısa darbeler kaybolmaz)."""
    t = np.asarray(t); v = np.asarray(v)
    n = v.size
    if n <= max_points:
        return t, v
    bins = max_points // 2
    k = n // bins
    m = bins * k
    vv = v[:m].reshape(bins, k)
    tt = t[:m].reshape(bins, k)
    imin = np.argmin(vv, axis=1); imax = np.argmax(vv, axis=1)
    rows = np.arange(bins)
    first = np.minimum(imin, imax); second = np.maximum(imin, imax)
    t_out = np.empty(bins * 2); v_out = np.empty(bins * 2)
    t_out[0::2] = tt[rows, first]; v_out[0::2] = vv[rows, first]
    t_out[1::2] = tt[rows, second]; v_out[1::2] = vv[rows, second]
    return t_out, v_out


def peak_decimate(f, a, max_points: int = 1500):
    """Spektrumu tepe koruyarak seyrelt: her bloktan en büyük genlikli kutu (genlik/THD doğruluğu korunur)."""
    f = np.asarray(f); a = np.asarray(a)
    n = len(a); step = int(np.ceil(n / max_points)) if n > max_points else 1
    if step <= 1:
        return f, a
    m = (n // step) * step
    idx = a[:m].reshape(-1, step).argmax(axis=1) + np.arange(0, m, step)
    if m < n:
        idx = np.append(idx, m + int(np.argmax(a[m:])))
    return f[idx], a[idx]
