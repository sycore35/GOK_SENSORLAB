"""24 — Time Domain Analysis."""
import numpy as np
from scipy import integrate

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

MODULE = {
    "id": 24, "slug": "timedomain", "name": "Time Domain Analysis", "tr": "Zaman alanı analizi", "category": "signal",
    "summary": "Zaman alanı göstergeleri (RMS, tepe, faktörler), basamak/darbe parametreleri, zarf/sönüm ve türev-integral.",
    "features": ["Mean", "Median", "RMS", "Peak", "Peak-to-Peak", "Variance", "Standard Deviation", "Signal Offset",
                 "Crest Factor", "Shape Factor", "Impulse Factor", "Clearance Factor", "Rise Time", "Fall Time",
                 "Settling Time", "Overshoot", "Undershoot", "Zero Crossing", "Pulse Width", "Periodicity",
                 "Decay Rate", "Signal Envelope", "Signal Energy", "Signal Power", "Integration", "Differentiation"],
    "tools": [
        {"id": "stats", "title": "İstatistik ve şekil faktörleri", "params": [P.source(default="gen:sine"), *P.gen()]},
        {"id": "edges", "title": "Kenar · yerleşme · aşım · darbe genişliği", "params": [
            P.source(default="gen:step"), *D.gen_params(freq=10, noise=0.001, fs=2000, duration=1),
            P.num("settle_pct", "Yerleşme bandı", 2, 0.1, 20, "%")]},
        {"id": "decay", "title": "Zarf ve sönüm hızı", "params": [P.source(default="gen:impact"), *D.gen_params(noise=0.002, duration=0.5)]},
        {"id": "calculus", "title": "Türev ve integral", "params": [
            P.source(default="gen:sine"), *D.gen_params(freq=5, noise=0.0, fs=2000, duration=1),
            P.bool("remove_mean", "İntegralden önce ortalamayı çıkar", True)]},
    ],
}


def _cross_rate(x):
    s = np.signbit(x - 0.0)
    return int(np.sum(s[1:] != s[:-1]))


def _levels(x):
    n = len(x)
    lo, hi = float(np.median(x[:max(n // 20, 3)])), float(np.median(x[-max(n // 10, 3):]))
    p1, p99 = np.percentile(x, [1, 99])
    if abs(hi - lo) < 0.2 * (p99 - p1):
        lo, hi = float(p1), float(p99)
    return lo, hi


def run(tool, p, ctx):
    s = ctx.signal(p); x, fs, t = s["v"], s["fs"], s["t"]; u = s["unit"]
    N = len(x); T = N / fs
    if tool == "stats":
        mean, rms = float(np.mean(x)), D.rms(x); peak = float(np.max(np.abs(x))); ma = float(np.mean(np.abs(x)))
        zc = _cross_rate(x - mean)
        xc = x - mean
        ac = np.correlate(xc, xc, "full")[N - 1:] / (np.sum(xc ** 2) + 1e-30)
        k = int(np.argmax(ac < 0)) if (ac < 0).any() else 0
        per = None; strength = None
        if k > 0:
            j = k + int(np.argmax(ac[k:])); per = j / fs; strength = float(ac[j])
        energy = float(integrate.trapezoid(x ** 2, t))
        rows = [["Ortalama (offset)", mean, u], ["Medyan", float(np.median(x)), u], ["RMS", rms, u],
                ["Tepe (|x| maks)", peak, u], ["Tepeden tepeye", float(np.ptp(x)), u], ["Varyans", float(np.var(x)), u + "²"],
                ["Standart sapma", float(np.std(x)), u], ["Tepe faktörü", peak / rms if rms else None, ""],
                ["Şekil faktörü (RMS/ort|x|)", rms / ma if ma else None, ""], ["Darbe faktörü (tepe/ort|x|)", peak / ma if ma else None, ""],
                ["Boşluk faktörü (tepe/(ort√|x|)²)", peak / float(np.mean(np.sqrt(np.abs(x)))) ** 2 if ma else None, ""],
                ["Sinyal enerjisi ∫x²dt", energy, u + "²·s"], ["Sinyal gücü (ort x²)", float(np.mean(x ** 2)), u + "²"],
                ["Sıfır geçiş sayısı (ort. çıkarılmış)", zc, ""], ["Sıfır geçiş → frekans", zc / (2 * T), "Hz"],
                ["Periyot (özilinti)", per, "s"], ["Periyodiklik gücü", strength, ""]]
        return R.result(kpis=[R.kpi("RMS", rms, u), R.kpi("Tepe", peak, u), R.kpi("Tepe faktörü", peak / rms if rms else None),
                              R.kpi("Ortalama", mean, u), R.kpi("Periyot", per, "s")],
                        charts=[R.line("Sinyal", t, {"x": x}, "Zaman (s)", u)],
                        tables=[R.table("Zaman alanı göstergeleri", ["Gösterge", "Değer", "Birim"], rows)], simulated=s["simulated"])
    if tool == "edges":
        lo, hi = _levels(x)
        if abs(hi - lo) < 1e-12:
            raise ValueError("Sinyalde seviye değişimi yok")
        y = (x - lo) / (hi - lo)
        if hi < lo:
            pass
        def first(cond, start=0):
            idx = np.where(cond[start:])[0]
            return int(idx[0]) + start if len(idx) else None
        i10 = first(y >= 0.1); i90 = first(y >= 0.9, i10 or 0) if i10 is not None else None
        rise = (i90 - i10) / fs if i90 is not None else None
        ih = first(y >= 0.9)
        fall = None
        if ih is not None:
            j90 = first(y <= 0.9, ih)
            j10 = first(y <= 0.1, j90) if j90 is not None else None
            fall = (j10 - j90) / fs if j10 is not None else None
        band = p["settle_pct"] / 100
        out = np.where(np.abs(y - 1) > band)[0]
        start = first(y > 0.02) or 0
        settle = (out[-1] + 1 - start) / fs if len(out) and out[-1] + 1 < N else (None if len(out) else 0.0)
        over = float(max(y.max() - 1, 0) * 100); under = float(max(-y.min(), 0) * 100)
        # darbe genişliği: %50 eşiği, tam darbeler
        b = y >= 0.5; d = np.diff(b.astype(int)); ups = np.where(d == 1)[0] + 1; dns = np.where(d == -1)[0] + 1
        widths = []
        for up in ups:
            nxt = dns[dns > up]
            if len(nxt):
                widths.append((nxt[0] - up) / fs)
        wids = np.array(widths)
        per = float(np.mean(np.diff(ups)) / fs) if len(ups) > 1 else None
        rows = [["Düşük / yüksek seviye", f"{lo:.4g} / {hi:.4g}"], ["Yükselme süresi (%10-90)", rise],
                ["Düşme süresi (%90-10)", fall], ["Yerleşme süresi", settle], ["Aşım %", over], ["Alt aşım %", under],
                ["Tam darbe sayısı", len(wids)], ["Darbe genişliği (ort.)", float(wids.mean()) if len(wids) else None],
                ["Darbe periyodu", per]]
        return R.result(kpis=[R.kpi("Yükselme süresi", rise, "s"), R.kpi("Düşme süresi", fall, "s"),
                              R.kpi("Yerleşme süresi", settle, "s"), R.kpi("Aşım", over, "%"), R.kpi("Alt aşım", under, "%"),
                              R.kpi("Darbe genişliği", float(wids.mean()) if len(wids) else None, "s")],
                        charts=[R.line("Normalize sinyal (0=düşük, 1=yüksek)", t, {"y": y, "%10": np.full(N, .1), "%90": np.full(N, .9)},
                                       "Zaman (s)", "")],
                        tables=[R.table("Kenar parametreleri", ["Parametre", "Değer"], rows)],
                        notes=["Seviyeler baş/son medyanlarından; dar kenarlar için örnekleme sıklığı kenar süresinden ≥10× büyük olmalı."],
                        simulated=s["simulated"])
    if tool == "decay":
        env = D.envelope(x)
        fit = D.fit_decay(t, env)
        if not fit:
            raise ValueError("Sönüm için yeterli veri yok")
        sg, A, r2 = fit; fn = D.peak_freq(x, fs, 1.0)
        k = int(np.argmax(env)); tt = t[k:]
        return R.result(kpis=[R.kpi("Sönüm hızı σ", sg, "1/s"), R.kpi("Zaman sabiti τ", 1 / sg, "s"),
                              R.kpi("Sönüm hızı", 20 * np.log10(np.e) * sg, "dB/s"), R.kpi("Doğrultu frekansı", fn, "Hz"),
                              R.kpi("Sönüm oranı ζ", D.zeta_from_sigma(sg, fn)), R.kpi("Uyum R²", r2)],
                        charts=[R.line("Zarf ve üstel uyum", t, {"x": x, "zarf": env,
                                                                 "uyum": np.where(t >= t[k], A * np.exp(-sg * (t - t[k])), np.nan)},
                                       "Zaman (s)", u)], simulated=s["simulated"])
    if tool == "calculus":
        xi = x - x.mean() if p["remove_mean"] else x
        I = integrate.cumulative_trapezoid(xi, t, initial=0); dx = np.gradient(x, 1 / fs)
        return R.result(kpis=[R.kpi("Türev tepe", float(np.max(np.abs(dx))), u + "/s"), R.kpi("İntegral tepe", float(np.max(np.abs(I))), u + "·s"),
                              R.kpi("Toplam integral", float(I[-1]), u + "·s")],
                        charts=[R.line("x, dx/dt, ∫x dt", t, {"x": x, "dx/dt": dx, "∫x dt": I}, "Zaman (s)", "")],
                        simulated=s["simulated"])
    raise KeyError(tool)
