"""Modül 20-40 ortak yardımcıları: güvenli formül, Morlet CWT, DWT/WP filtre bankası, olay bulma, sönüm tahmini."""
import ast
import operator

import numpy as np
from scipy import ndimage, signal as sps

from backend.suite.contract import P


# ------------------------------------------------------------------ parametre yardımcıları
def gen_params(freq=None, amp=None, noise=None, fs=None, duration=None):
    """P.gen() kopyası; verilen varsayılanlar değiştirilir."""
    out = P.gen()
    new = {"freq": freq, "amp": amp, "noise": noise, "fs": fs, "duration": duration}
    for q in out:
        if new.get(q["name"]) is not None:
            q["default"] = new[q["name"]]
    return out


def rms(x):
    x = np.asarray(x, float)
    return float(np.sqrt(np.mean(x ** 2))) if x.size else 0.0


def envelope(x):
    x = np.asarray(x, float)
    return np.abs(sps.hilbert(x - np.mean(x)))


def parse_bands(text, default="0-100,100-300"):
    out = []
    for part in str(text or default).replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            lo, hi = part.split("-")
            lo, hi = float(lo), float(hi)
        except ValueError:
            raise ValueError(f"Bant biçimi 'alt-üst' olmalı: '{part}'")
        if hi <= lo:
            raise ValueError(f"Bant üst sınırı alt sınırdan büyük olmalı: '{part}'")
        out.append((lo, hi))
    return out


def bandpass(x, fs, lo, hi, order=4):
    nyq = fs / 2
    hi = min(hi, nyq * 0.99)
    if not 0 < lo < hi:
        raise ValueError(f"Geçersiz bant: {lo}-{hi} Hz (Nyquist {nyq:g} Hz)")
    return sps.sosfiltfilt(sps.butter(order, [lo, hi], "bandpass", fs=fs, output="sos"), x)


def band_rms(x, fs, lo, hi):
    f = np.fft.rfftfreq(len(x), 1 / fs)
    X = np.fft.rfft(np.asarray(x, float) - np.mean(x)) / len(x)
    m = (f >= lo) & (f < hi)
    return float(np.sqrt(2 * np.sum(np.abs(X[m]) ** 2)))


def integrate_fd(x, fs, f_lo=0.0, f_hi=None, order=1):
    """Frekans alanında entegrasyon (order=1 hız, 2 yer değiştirme); bant dışı bastırılır."""
    x = np.asarray(x, float)
    X = np.fft.rfft(x - np.mean(x))
    f = np.fft.rfftfreq(len(x), 1 / fs)
    w = 2 * np.pi * f
    m = (f >= max(f_lo, 1e-9)) & (f <= (f_hi or fs / 2))
    H = np.zeros_like(X)
    H[m] = 1.0 / (1j * w[m]) ** order
    return np.fft.irfft(X * H, len(x))


def peak_freq(x, fs, fmin=0.0, fmax=None):
    x = np.asarray(x, float) - np.mean(x)
    w = np.hanning(len(x))
    a = np.abs(np.fft.rfft(x * w))
    f = np.fft.rfftfreq(len(x), 1 / fs)
    m = (f >= fmin) & (f <= (fmax or fs / 2))
    if not m.any():
        return 0.0
    k = np.where(m)[0][int(np.argmax(a[m]))]
    if 0 < k < len(a) - 1:  # parabolik interpolasyon
        a0, a1, a2 = np.log(a[k - 1] + 1e-30), np.log(a[k] + 1e-30), np.log(a[k + 1] + 1e-30)
        d = 0.5 * (a0 - a2) / (a0 - 2 * a1 + a2 + 1e-30)
        return float(f[k] + d * (f[1] - f[0]))
    return float(f[k])


# ------------------------------------------------------------------ wavelet
def cwt_morlet(x, fs, freqs, w0=6.0):
    """Genlik kalibreli Morlet CWT: A genlikli sinüs, kendi frekansında |W| ≈ A verir."""
    x = np.asarray(x, float)
    n = len(x)
    X = np.fft.fft(x - np.mean(x))
    om = 2 * np.pi * np.fft.fftfreq(n, 1 / fs)
    out = np.empty((len(freqs), n))
    for i, f in enumerate(freqs):
        s = w0 / (2 * np.pi * f)
        psi = np.exp(-0.5 * (s * om - w0) ** 2) * (om > 0)
        out[i] = 2 * np.abs(np.fft.ifft(X * psi))
    return out


_H = {
    "haar": [1 / np.sqrt(2), 1 / np.sqrt(2)],
    "db2": [0.48296291314469025, 0.836516303737469, 0.22414386804185735, -0.12940952255092145],
    "db4": [0.23037781330885523, 0.7148465705525415, 0.6308807679295904, -0.02798376941698385,
            -0.18703481171888114, 0.030841381835986965, 0.032883011666982945, -0.010597401784997278],
}
WAVELETS = [("haar", "Haar"), ("db2", "Daubechies 2"), ("db4", "Daubechies 4")]


def wavelet_filters(name):
    if name not in _H:
        raise ValueError(f"Bilinmeyen dalgacık: {name}")
    h = np.array(_H[name], float)
    g = h[::-1] * (-1.0) ** np.arange(len(h))
    return h, g


def _idx(n, L):
    return (2 * np.arange(n // 2)[:, None] + np.arange(L)[None, :]) % n


def dwt_step(x, name):
    h, g = wavelet_filters(name)
    ix = _idx(len(x), len(h))
    return x[ix] @ h, x[ix] @ g


def idwt_step(a, d, name):
    h, g = wavelet_filters(name)
    n = 2 * len(a)
    y = np.zeros(n)
    np.add.at(y, _idx(n, len(h)), a[:, None] * h[None, :] + d[:, None] * g[None, :])
    return y


def wavedec(x, name, level):
    x = np.asarray(x, float)
    n = len(x) // 2 ** level * 2 ** level
    if n < 2 ** level * 2:
        raise ValueError("Sinyal bu seviye için çok kısa")
    a, ds = x[:n], []
    for _ in range(level):
        a, d = dwt_step(a, name)
        ds.append(d)
    return a, ds  # ds[0] en ince detay


def waverec(a, ds, name):
    for d in reversed(ds):
        a = idwt_step(a, d, name)
    return a


def wavelet_packet(x, name, level):
    """Frekans sırasına dizilmiş düğüm katsayıları (Gray sırası)."""
    nodes = [np.asarray(x, float)]
    for _ in range(level):
        nxt = []
        for i, nd in enumerate(nodes):
            lo, hi = dwt_step(nd, name)
            nxt += [lo, hi]
        # frekans sırası: tek indeksli düğümün çocukları ters
        order = []
        for i in range(len(nodes)):
            order += [2 * i, 2 * i + 1] if i % 2 == 0 else [2 * i + 1, 2 * i]
        nodes = [nxt[j] for j in order]
    return nodes


# ------------------------------------------------------------------ olaylar / sönüm
def find_events(v, fs, k_sigma=6.0, min_gap_s=0.02, hp_hz=0.0):
    """Zarf eşiğiyle olay bölgeleri -> [(i0, i1, i_peak)]. Eşik: medyan + k·1.4826·MAD."""
    v = np.asarray(v, float)
    if hp_hz > 0:
        v = sps.sosfiltfilt(sps.butter(2, hp_hz, "highpass", fs=fs, output="sos"), v)
    env = envelope(v)
    med = np.median(env)
    mad = np.median(np.abs(env - med)) * 1.4826 or (np.std(env) * 0.1 + 1e-12)
    hi = med + k_sigma * mad
    lo = med + 0.5 * (hi - med)
    mask = env > lo
    g = max(int(min_gap_s * fs), 1)
    mask = ndimage.binary_closing(mask, np.ones(g, bool)) if g > 1 else mask
    lab, n = ndimage.label(mask)
    out = []
    for i in range(1, n + 1):
        idx = np.where(lab == i)[0]
        seg = env[idx[0]:idx[-1] + 1]
        if seg.max() >= hi:
            out.append((int(idx[0]), int(idx[-1]), int(idx[0] + np.argmax(seg))))
    return out, env


def fit_decay(t, env, frac_lo=0.05):
    """Zarf üstel sönüm: env ≈ A e^{-σ t}; (σ, A, r2). Tepe sonrası, tepenin frac_lo'sundan büyük bölgede."""
    env = np.asarray(env, float)
    k = int(np.argmax(env))
    seg = env[k:]
    m = seg > frac_lo * env[k]
    seg = seg[:np.argmin(m) if not m.all() else len(seg)]
    if len(seg) < 4:
        return None
    tt = np.asarray(t, float)[k:k + len(seg)] - t[k]
    c = np.polyfit(tt, np.log(seg + 1e-30), 1)
    pred = np.polyval(c, tt)
    y = np.log(seg + 1e-30)
    r2 = 1 - np.sum((y - pred) ** 2) / (np.sum((y - y.mean()) ** 2) + 1e-30)
    return float(-c[0]), float(np.exp(c[1])), float(r2)


def zeta_from_sigma(sigma, fn):
    """σ = ζ ωn -> ζ (zayıf sönüm)."""
    return float(sigma / (2 * np.pi * fn)) if fn > 0 else 0.0


def half_power(f, mag, k=None):
    """Tepe (k) etrafında yarı-güç (−3 dB) bant genişliği -> (fn, zeta). mag genlik (lineer)."""
    f = np.asarray(f, float); mag = np.asarray(mag, float)
    k = int(np.argmax(mag)) if k is None else k
    lvl = mag[k] / np.sqrt(2)
    i = k
    while i > 0 and mag[i] > lvl:
        i -= 1
    j = k
    while j < len(mag) - 1 and mag[j] > lvl:
        j += 1
    f1 = f[i] + (lvl - mag[i]) * (f[i + 1] - f[i]) / (mag[i + 1] - mag[i] + 1e-30) if i < k else f[k]
    f2 = f[j - 1] + (mag[j - 1] - lvl) * (f[j] - f[j - 1]) / (mag[j - 1] - mag[j] + 1e-30) if j > k else f[k]
    return float(f[k]), float((f2 - f1) / (2 * f[k])) if f[k] > 0 else 0.0


def sdof_tf(fn, zeta, fs, kind="disp"):
    """İkinci derece sistem (birim DC kazançlı) ayrık (ZOH) -> (b, a)."""
    wn = 2 * np.pi * fn
    b, a, _ = sps.cont2discrete(([wn ** 2], [1, 2 * zeta * wn, wn ** 2]), 1 / fs, method="zoh")
    return b.ravel(), a


# ------------------------------------------------------------------ güvenli formül (ast beyaz liste)
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_UN = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Not: np.logical_not}
_CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
        ast.Eq: operator.eq, ast.NotEq: operator.ne}
_OK_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp, ast.IfExp, ast.Call, ast.Name,
             ast.Constant, ast.Load, ast.And, ast.Or, *_BIN, *_UN, *_CMP)


def math_funcs():
    return {"sqrt": np.sqrt, "abs": np.abs, "sin": np.sin, "cos": np.cos, "tan": np.tan, "exp": np.exp,
            "log": np.log, "log10": np.log10, "sign": np.sign, "min2": np.minimum, "max2": np.maximum,
            "clip": np.clip, "where": np.where, "square": np.square, "tanh": np.tanh, "arctan": np.arctan,
            "arctan2": np.arctan2, "deg2rad": np.deg2rad, "rad2deg": np.rad2deg, "mean": np.mean, "std": np.std,
            "vmax": np.max, "vmin": np.min}


def signal_funcs(fs):
    """Örnekleme frekansına bağlı sinyal işlevleri (formüllerde kullanılabilir)."""
    def _ma(x, n):
        n = max(int(n), 1)
        return np.convolve(np.asarray(x, float), np.ones(n) / n, mode="same")

    def _lp(x, fc):
        return sps.sosfiltfilt(sps.butter(2, float(fc), "low", fs=fs, output="sos"), np.asarray(x, float))

    def _hp(x, fc):
        return sps.sosfiltfilt(sps.butter(2, float(fc), "high", fs=fs, output="sos"), np.asarray(x, float))

    def _delay(x, n):
        x = np.asarray(x, float); n = int(n)
        if n <= 0:
            return x.copy()
        return np.concatenate([np.full(min(n, len(x)), x[0]), x[:max(len(x) - n, 0)]])

    def _rpm(x, ppr=1.0):
        """Hall darbe katarından RPM (yükselen kenar aralıklarından, örnek-örnek parçalı sabit)."""
        x = np.asarray(x, float)
        mid = 0.5 * (x.max() + x.min())
        up = np.where((x[:-1] < mid) & (x[1:] >= mid))[0]
        out = np.zeros(len(x))
        if len(up) >= 2:
            dt = np.diff(up) / fs
            r = 60.0 / (dt * ppr)
            for k in range(len(r)):
                out[up[k]:up[k + 1]] = r[k]
            out[:up[0]] = r[0]; out[up[-1]:] = r[-1]
        return out
    return {"movavg": _ma, "lowpass": _lp, "highpass": _hp, "delay": _delay, "rpm_from_pulses": _rpm,
            "rms_win": lambda x, sec: np.sqrt(_ma(np.asarray(x, float) ** 2, float(sec) * fs)),
            "diff": lambda x: np.gradient(np.asarray(x, float)) * fs,
            "integ": lambda x: np.cumsum(np.asarray(x, float)) / fs,
            "envelope": lambda x: np.abs(sps.hilbert(np.asarray(x, float) - np.mean(x)))}


def check_expr(expr, names, funcs):
    """Beyaz liste doğrulaması. Döner (kullanılan_değişkenler, kullanılan_işlevler). eval/exec/attribute YOK."""
    expr = str(expr or "").strip()
    if not expr:
        raise ValueError("Formül boş")
    if len(expr) > 400:
        raise ValueError("Formül çok uzun (en fazla 400 karakter)")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"Formül sözdizimi hatası: {e.msg}")
    used_v, used_f = set(), set()
    for n in ast.walk(tree):
        if not isinstance(n, _OK_NODES):
            raise ValueError(f"İzin verilmeyen ifade türü: {type(n).__name__}")
        if isinstance(n, ast.Constant) and (isinstance(n.value, bool) or not isinstance(n.value, (int, float))):
            raise ValueError("Yalnızca sayısal sabitlere izin verilir")
        if isinstance(n, ast.Call):
            if not isinstance(n.func, ast.Name) or n.func.id not in funcs:
                raise ValueError(f"Bilinmeyen/izinsiz işlev: {getattr(n.func, 'id', '?')}")
            if n.keywords:
                raise ValueError("Anahtar sözcüklü argüman desteklenmez")
            used_f.add(n.func.id)
    callnames = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and id(n) not in callnames:
            if n.id not in names:
                raise ValueError(f"Bilinmeyen değişken: {n.id} (kullanılabilir: {', '.join(sorted(names))})")
            used_v.add(n.id)
    return tree, used_v, used_f


def safe_eval(expr, names, funcs):
    """ast ile güvenli değerlendirme. names: {ad: dizi/sayı}, funcs: {ad: çağrılabilir}."""
    tree, _, _ = check_expr(expr, names, funcs)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            return names[n.id]
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and np.max(np.abs(b)) > 16:
                raise ValueError("Üs en fazla 16 olabilir")
            with np.errstate(all="ignore"):
                return _BIN[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp):
            return _UN[type(n.op)](ev(n.operand))
        if isinstance(n, ast.Compare):
            left, res = ev(n.left), True
            for op, c in zip(n.ops, n.comparators):
                right = ev(c)
                res = np.logical_and(res, _CMP[type(op)](left, right)); left = right
            return res
        if isinstance(n, ast.BoolOp):
            vals = [np.asarray(ev(x), bool) for x in n.values]
            f = np.logical_and if isinstance(n.op, ast.And) else np.logical_or
            out = vals[0]
            for v in vals[1:]:
                out = f(out, v)
            return out
        if isinstance(n, ast.IfExp):
            return np.where(ev(n.test), ev(n.body), ev(n.orelse))
        if isinstance(n, ast.Call):
            with np.errstate(all="ignore"):
                return funcs[n.func.id](*[ev(a) for a in n.args])
        raise ValueError("İzin verilmeyen ifade")
    return ev(tree)
