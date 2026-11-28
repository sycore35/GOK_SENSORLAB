"""
Ortak sentetik sinyal üreteçleri. Saf fonksiyonlar (tohumlu gürültü) -> analitik olarak test edilebilir.
Bütün modüller canlı kanal yoksa veya kullanıcı seçerse buradan beslenir; çıktılar SANAL etiketlenir.
"""
from typing import Any, Dict, Tuple

import numpy as np
from scipy import signal as sps

KINDS = {
    "sine": "Sinüs", "square": "Kare", "triangle": "Üçgen", "sawtooth": "Testere", "pulse": "Darbe dizisi",
    "dc": "DC", "white": "Beyaz gürültü", "pink": "Pembe gürültü", "chirp": "Chirp / sweep",
    "multitone": "Çoklu ton", "impact": "Piezo darbe (sönümlü)", "rotating": "Döner makine (1X/2X/3X)",
    "bearing": "Rulman hatası (BPFO modülasyonlu)", "mains": "Şebeke 50 Hz + harmonik", "step": "Basamak yanıtı",
    "thermal": "Termal ısınma eğrisi", "am": "Genlik modülasyonu", "drift": "Ofset kayması + gürültü",
}

DEFAULTS: Dict[str, Any] = {"freq": 50.0, "amp": 1.0, "offset": 0.0, "noise": 0.02, "fs": 2000.0,
                            "duration": 2.0, "seed": 1}


def generate(kind: str, p: Dict[str, Any] = None) -> Tuple[np.ndarray, np.ndarray, float]:
    """(t, v, fs). p: freq, amp, offset, noise, fs, duration, seed (+ türe özgü: duty, f1, f2, rpm, zeta...)."""
    q = {**DEFAULTS, **{k: v for k, v in (p or {}).items() if v is not None}}
    fs = float(q["fs"]); dur = float(q["duration"])
    n = int(max(16, min(fs * dur, 2_000_000)))
    t = np.arange(n) / fs
    f = float(q["freq"]); a = float(q["amp"])
    rng = np.random.default_rng(int(q["seed"]))
    w = 2 * np.pi * f * t
    if kind == "sine":
        v = a * np.sin(w + np.deg2rad(float(q.get("phase", 0.0))))
    elif kind == "square":
        v = a * sps.square(w, duty=float(q.get("duty", 0.5)))
    elif kind == "triangle":
        v = a * sps.sawtooth(w, 0.5)
    elif kind == "sawtooth":
        v = a * sps.sawtooth(w)
    elif kind == "pulse":
        v = a * (sps.square(w, duty=float(q.get("duty", 0.1))) > 0).astype(float)
    elif kind == "dc":
        v = np.full(n, a)
    elif kind == "white":
        v = a * rng.standard_normal(n)
    elif kind == "pink":
        x = np.fft.rfft(rng.standard_normal(n)); fr = np.fft.rfftfreq(n, 1 / fs); fr[0] = fr[1] if n > 1 else 1
        v = np.fft.irfft(x / np.sqrt(fr), n); v = a * v / (np.std(v) or 1)
    elif kind == "chirp":
        v = a * sps.chirp(t, float(q.get("f1", 5.0)), dur, float(q.get("f2", fs / 4)))
    elif kind == "multitone":
        v = a * (np.sin(w) + 0.5 * np.sin(3 * w) + 0.25 * np.sin(7.3 * w))
    elif kind == "impact":
        fn = float(q.get("fn", 180.0)); z = float(q.get("zeta", 0.02)); period = float(q.get("period", 0.5))
        tl = np.mod(t, period); wd = 2 * np.pi * fn * np.sqrt(1 - z ** 2)
        v = a * np.exp(-z * 2 * np.pi * fn * tl) * np.sin(wd * tl)
    elif kind == "rotating":
        fr0 = float(q.get("rpm", 1800.0)) / 60.0; w0 = 2 * np.pi * fr0 * t
        v = a * (np.sin(w0) + 0.4 * np.sin(2 * w0 + 0.3) + 0.15 * np.sin(3 * w0 + 0.7))
    elif kind == "bearing":
        bp = float(q.get("bpfo", 87.0)); fres = float(q.get("fres", min(3000.0, fs / 3)))
        imp = (np.mod(t, 1 / bp) < 1.5 / fs).astype(float)
        h = np.exp(-800 * t[:int(fs * 0.01)]) * np.sin(2 * np.pi * fres * t[:int(fs * 0.01)])
        v = a * np.convolve(imp, h)[:n] + 0.2 * a * np.sin(2 * np.pi * float(q.get("rpm", 1500.0)) / 60 * t)
    elif kind == "mains":
        f0 = float(q.get("freq", 50.0)); w0 = 2 * np.pi * f0 * t
        v = a * (np.sin(w0) + 0.08 * np.sin(3 * w0) + 0.05 * np.sin(5 * w0) + 0.02 * np.sin(7 * w0))
    elif kind == "step":
        fn = float(q.get("fn", 10.0)); z = float(q.get("zeta", 0.3)); t0 = dur * 0.1
        tt = np.clip(t - t0, 0, None); wn = 2 * np.pi * fn; wd = wn * np.sqrt(max(1 - z ** 2, 1e-6))
        v = a * (1 - np.exp(-z * wn * tt) * (np.cos(wd * tt) + z / np.sqrt(max(1 - z ** 2, 1e-6)) * np.sin(wd * tt)))
        v[t < t0] = 0.0
    elif kind == "thermal":
        tau = float(q.get("tau", dur / 4)); v = a * (1 - np.exp(-t / tau))
    elif kind == "am":
        v = a * (1 + 0.5 * np.sin(2 * np.pi * float(q.get("fm", 5.0)) * t)) * np.sin(w)
    elif kind == "drift":
        v = a * t / dur
    else:
        raise ValueError(f"Bilinmeyen sinyal türü: {kind}")
    v = v + float(q["offset"]) + float(q["noise"]) * rng.standard_normal(n)
    return t, v.astype(float), fs
