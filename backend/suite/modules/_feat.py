"""Ortak özellik çıkarıcı ve kural tabanlı sınıflandırıcı (m64/m65/m66). Yalnız numpy/scipy."""
import numpy as np
from scipy import stats

ML_FEATURES = ["kurtosis", "skewness", "crest", "flatness", "tonal", "h2_ratio", "bimodal", "slope"]
CLASSES = {"sine": "Sinüs", "square": "Kare dalga", "triangle": "Üçgen dalga", "sawtooth": "Testere dişi",
           "white": "Beyaz gürültü", "pink": "Pembe gürültü", "pulse": "Darbe dizisi", "impact": "Darbe / geçici (sönümlü)"}


def welch_psd(x, fs, nseg=128):
    nseg = int(min(nseg, len(x)))
    m = max(len(x) // nseg, 1)
    segs = x[:m * nseg].reshape(m, nseg) * np.hanning(nseg)
    return np.fft.rfftfreq(nseg, 1 / fs), np.mean(np.abs(np.fft.rfft(segs, axis=1)) ** 2, axis=0)


def features(v, fs):
    """Sinyal özellikleri sözlüğü (tümü sonlu sayı)."""
    v = np.asarray(v, float)
    mean = float(v.mean()); x = v - mean; s = float(x.std())
    out = {"mean": mean, "std": s, "rms": float(np.sqrt(np.mean(x ** 2))), "p2p": float(np.ptp(v)),
           "dc": bool(s < 0.05 * abs(mean) or s < 1e-12)}
    keys = ["kurtosis", "skewness", "crest", "zcr", "dom_freq", "centroid", "flatness", "tonal", "h2_ratio",
            "bimodal", "slope"]
    if out["dc"]:
        out.update({k: 0.0 for k in keys}); out["f0"] = 0.0
        return out
    out["kurtosis"] = float(np.mean(x ** 4) / s ** 4); out["skewness"] = float(np.mean(x ** 3) / s ** 3)
    out["crest"] = float(np.max(np.abs(x)) / out["rms"])
    out["zcr"] = float(np.mean(x[:-1] * x[1:] < 0))
    X = np.fft.rfft(x * np.hanning(len(x))); P = np.abs(X) ** 2; P[0] = 0
    f = np.fft.rfftfreq(len(x), 1 / fs); tot = P.sum() + 1e-30
    k0 = int(np.argmax(P)); b = lambda k: P[max(k - 3, 0):k + 4].sum()
    out["f0"] = float(f[k0]); out["dom_freq"] = float(f[k0] / fs)
    out["tonal"] = float(b(k0) / tot); out["centroid"] = float((f * P).sum() / tot / fs)
    out["h2_ratio"] = float(b(2 * k0) / (b(k0) + 1e-30)) if 2 * k0 + 3 < len(P) else 0.0
    fw, pw = welch_psd(x, fs); pw = pw[1:] + 1e-30
    out["flatness"] = float(np.exp(np.mean(np.log(pw))) / np.mean(pw))
    out["slope"] = float(np.polyfit(np.log10(fw[1:]), np.log10(pw), 1)[0])
    lo, hi = np.percentile(v, [1, 99]); w = 0.15 * (hi - lo)
    out["bimodal"] = float(np.mean((v < lo + w) | (v > hi - w)))
    return out


def vector(feat):
    return np.array([feat[k] for k in ML_FEATURES], float)


def classify(feat):
    """Kural tabanlı sınıflandırma -> (etiket, güven 0..1, gerekçe)."""
    if feat["dc"]:
        return "dc", 0.95, "Değişim yok (std ≈ 0): DC seviye"
    k, t, bim = feat["kurtosis"], feat["tonal"], feat["bimodal"]
    if bim > 0.85:
        return ("square", 0.9, f"İki seviyeli (bimodal {bim:.2f}), basıklık {k:.1f}") if k < 1.6 else \
               ("pulse", 0.85, f"İki seviyeli, basıklık {k:.1f} (asimetrik görev oranı)")
    if k > 6:
        return "impact", 0.8, f"Yüksek basıklık {k:.1f}, tepe faktörü {feat['crest']:.1f}: geçici/darbeli"
    if 1.65 < k < 2.1 and t > 0.5:
        if feat["h2_ratio"] > 0.15:
            return "sawtooth", 0.7, f"Çift+tek harmonikler (H2/H1 {feat['h2_ratio']:.2f}), düzgün genlik dağılımı"
        return "triangle", 0.7, f"Yalnız tek harmonikler (H2/H1 {feat['h2_ratio']:.2f}), düzgün genlik dağılımı"
    if t > 0.93:
        return "sine", min(0.99, t), f"Tek baskın bileşen (tonal {t:.2f})"
    if t > 0.5 or feat["flatness"] < 0.08:
        return "multitone", 0.6, "Birden çok ayrık spektral bileşen"
    return ("white", 0.7, f"Geniş bantlı, düzlük {feat['flatness']:.2f}, eğim {feat['slope']:.2f}") \
        if feat["slope"] > -0.5 else ("pink", 0.6, f"Geniş bantlı, 1/f eğimli (eğim {feat['slope']:.2f})")


def noise_color(feat):
    s = feat["slope"]
    return ("beyaz", s) if s > -0.5 else ("pembe", s) if s > -1.5 else ("kahverengi", s)


def make_dataset(classes, n_per_class, seed=0, fs=2000.0, duration=0.5):
    """Sentetik etiketli özellik matrisi: X (n,len(ML_FEATURES)), y (indeks), classes."""
    from backend.suite import signals
    rng = np.random.default_rng(seed)
    X, y = [], []
    for ci, c in enumerate(classes):
        for _ in range(int(n_per_class)):
            q = {"freq": rng.uniform(20, 200), "amp": rng.uniform(0.8, 1.2), "noise": 0.05, "fs": fs,
                 "duration": duration, "seed": int(rng.integers(1, 10 ** 6)), "unit": "V"}
            _, v, _ = signals.generate(c, q)
            X.append(vector(features(v, fs))); y.append(ci)
    return np.array(X), np.array(y)
