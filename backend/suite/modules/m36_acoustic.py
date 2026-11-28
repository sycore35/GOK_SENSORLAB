"""36 — Acoustic & NVH Analysis Studio. Sinyal Pa cinsinden varsayılır (p0 = 20 µPa)."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

P0 = 20e-6
WEIGHT = [("A", "A"), ("C", "C"), ("Z", "Z (düz)")]
GEN = lambda fs=48000, dur=1: [P.num("freq", "Frekans", 1000, 1, 2e4, "Hz"), P.num("amp", "Genlik (tepe)", 1.414, 0, 1e4, "Pa"),
                               P.num("noise", "Gürültü σ", 0.0, 0, 1e3, "Pa"), P.num("fs", "Örnekleme", fs, 8000, 192000, "Hz"),
                               P.num("duration", "Süre / pencere", dur, 0.1, 20, "s")]

MODULE = {
    "id": 36, "slug": "acoustic", "name": "Acoustic & NVH Analysis Studio", "tr": "Akustik analiz",
    "category": "engineering",
    "summary": "A/C/Z ağırlıklı SPL, Leq/Lmax/Lmin/Lpeak/SEL, 1/1 ve 1/3 oktav, olay tespiti ve 94 dB kalibrasyonu.",
    "features": ["hw:Microphone Acquisition", "Sound Pressure Level", "dB Measurement", "A-weighting", "C-weighting",
                 "Z-weighting", "Leq", "Lmax", "Lmin", "Lpeak", "Sound Exposure Level", "1/1 Octave Analysis",
                 "1/3 Octave Analysis", "Acoustic FFT", "Sound Spectrum", "Noise Event Detection",
                 "plan:Acoustic Recording", "Multi-microphone Analysis", "Acoustic Source Comparison",
                 "Audio-Sensor Correlation", "Acoustic Calibration"],
    "tools": [
        {"id": "levels", "title": "SPL · Leq · Lmax · Lmin · Lpeak · SEL",
         "params": [P.source(default="gen:sine"), *GEN(), P.sel("weighting", "Ağırlık", WEIGHT, "A"),
                    P.sel("time_w", "Zaman ağırlığı", [("F", "Fast 125 ms"), ("S", "Slow 1 s")], "F")]},
        {"id": "octave", "title": "1/1 ve 1/3 oktav analizi",
         "params": [P.source(default="gen:white"), *GEN(), P.sel("band", "Bant", [("1/3", "1/3 oktav"), ("1/1", "1/1 oktav")], "1/3"),
                    P.sel("weighting", "Ağırlık", WEIGHT, "Z")]},
        {"id": "spectrum", "title": "Akustik FFT / ses spektrumu",
         "params": [P.source(default="gen:multitone"), *GEN(), P.sel("weighting", "Ağırlık", WEIGHT, "A")]},
        {"id": "events", "title": "Gürültü olayı tespiti",
         "params": [P.source(default="gen:impact"), *GEN(8000, 3), P.num("threshold", "Eşik", 20, 0, 140, "dB"),
                    P.num("min_gap", "Min. boşluk", 0.1, 0, 10, "s")]},
        {"id": "calibrate", "title": "94 dB kalibratör ile kalibrasyon",
         "params": [P.source(default="gen:sine"), *GEN(), P.num("cal_level", "Kalibratör seviyesi", 94, 60, 130, "dB"),
                    P.num("nominal", "Beklenen duyarlılık", 50, 0.1, 1e4, "mV/Pa")]},
        {"id": "compare", "title": "Çoklu mikrofon / kaynak karşılaştırma ve korelasyon",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci mikrofon / sensör", "gen:am"), *GEN(),
                    P.sel("weighting", "Ağırlık", WEIGHT, "A")]},
    ],
}


def weight_filter(kind, fs):
    """IEC 61672 analog A/C ağırlığı -> bilineer sayısal SOS; 1 kHz'de 0 dB'ye normalize."""
    if kind == "Z":
        return None
    f1, f2, f3, f4 = 20.598997, 107.65265, 737.86223, 12194.217
    z = [0.0] * (4 if kind == "A" else 2)
    pl = [-2 * np.pi * f1] * 2 + [-2 * np.pi * f4] * 2
    if kind == "A":
        pl += [-2 * np.pi * f2, -2 * np.pi * f3]
    else:
        pl = pl[:4]
    k = 1.0
    zz, pp, kk = sps.bilinear_zpk(np.array(z, complex), np.array(pl, complex), k, fs)
    sos = sps.zpk2sos(zz, pp, kk)
    _, h = sps.sosfreqz(sos, [1000.0], fs=fs)
    sos[0, :3] /= abs(h[0])
    return sos


def apply_weight(v, fs, kind):
    sos = weight_filter(kind, fs)
    return v - np.mean(v) if sos is None else sps.sosfilt(sos, v - np.mean(v))


def spl(x):
    return 20 * np.log10(max(float(x), 1e-12) / P0)


def fast_level(pw, fs, tw):
    tau = 0.125 if tw == "F" else 1.0
    y = sps.lfilter([1 - np.exp(-1 / (fs * tau))], [1, -np.exp(-1 / (fs * tau))], pw ** 2)
    return 10 * np.log10(np.maximum(y, 1e-30) / P0 ** 2)


def levels_of(v, fs, w, tw="F"):
    pw = apply_weight(v, fs, w)
    leq = 10 * np.log10(np.mean(pw ** 2) / P0 ** 2 + 1e-30)
    lt = fast_level(pw, fs, tw)
    skip = min(int(fs * (0.5 if tw == "F" else 2.0)), len(lt) // 2)
    return pw, {"leq": leq, "lmax": lt.max(), "lmin": lt[skip:].min(), "lpeak": spl(np.max(np.abs(pw))),
                "sel": leq + 10 * np.log10(len(v) / fs), "lt": lt}


def octave_bands(fmax, third):
    n = np.arange(-20, 14) if third else np.arange(-6, 5)
    fc = 1000 * (10 ** (0.3 * n / 3)) if third else 1000 * 2.0 ** n
    fc = 1000 * (2.0 ** (n / 3) if third else 2.0 ** n)
    return fc[(fc >= 20) & (fc * 2 ** (1 / (6 if third else 2)) <= fmax)]


def band_levels(v, fs, third):
    X = np.abs(np.fft.rfft(v * 1.0)) ** 2
    f = np.fft.rfftfreq(len(v), 1 / fs)
    # Parseval: ortalama kare = (2/N^2) * toplam |X|^2 (DC/Nyquist hariç yaklaşık)
    ms = 2 * X / len(v) ** 2
    fc = octave_bands(fs / 2, third)
    r = 2 ** (1 / (6 if third else 2))
    return fc, np.array([10 * np.log10(ms[(f >= c / r) & (f < c * r)].sum() / P0 ** 2 + 1e-30) for c in fc])


def run(tool, p, ctx):
    s = ctx.signal(p); v, fs = s["v"], s["fs"]; sim = s["simulated"]
    if tool == "levels":
        pw, m = levels_of(v, fs, p["weighting"], p["time_w"]); w = p["weighting"]
        t = np.arange(len(v)) / fs
        return R.result(
            kpis=[R.kpi(f"L{w}eq", m["leq"], "dB"), R.kpi(f"L{w}max ({p['time_w']})", m["lmax"], "dB"),
                  R.kpi(f"L{w}min ({p['time_w']})", m["lmin"], "dB"), R.kpi("Lpeak", m["lpeak"], "dB"),
                  R.kpi("SEL", m["sel"], "dB")],
            charts=[R.line("Zaman ağırlıklı seviye", t, {f"L{w}{p['time_w']}": m["lt"]}, "Süre (s)", "dB")],
            notes=["Ağırlık IEC 61672 A/C bilineer dönüşümü; sinyal Pa kabul edilir (p0=20 µPa)."], simulated=sim)
    if tool == "octave":
        pw = apply_weight(v, fs, p["weighting"]); third = p["band"] == "1/3"
        fc, L = band_levels(pw, fs, third)
        return R.result(kpis=[R.kpi("Toplam", 10 * np.log10(np.sum(10 ** (L / 10))), "dB"),
                              R.kpi("Baskın bant", float(fc[np.argmax(L)]), "Hz")],
                        charts=[R.bar(f"{p['band']} oktav bant seviyeleri", [f"{c:.0f}" if c >= 100 else f"{c:.1f}" for c in fc], L, "Hz", "dB")],
                        tables=[R.table("Bantlar", ["fc (Hz)", "Seviye (dB)"], [[round(float(c), 1), float(x)] for c, x in zip(fc, L)])],
                        simulated=sim)
    if tool == "spectrum":
        pw = apply_weight(v, fs, p["weighting"]); w = np.hanning(len(pw))
        f = np.fft.rfftfreq(len(pw), 1 / fs); a = 2 * np.abs(np.fft.rfft(pw * w)) / w.sum()
        L = 20 * np.log10(a / np.sqrt(2) / P0 + 1e-12); k = int(np.argmax(a[1:]) + 1)
        return R.result(kpis=[R.kpi("Tepe frekansı", float(f[k]), "Hz"), R.kpi("Tepe seviyesi", float(L[k]), "dB")],
                        charts=[R.line("Ses spektrumu", f, {"SPL": L}, "Frekans (Hz)", "dB", logx=True)], simulated=sim)
    if tool == "events":
        pw = apply_weight(v, fs, "A"); lt = fast_level(pw, fs, "F"); on = lt > float(p["threshold"])
        d = np.diff(on.astype(int)); st = list(np.where(d == 1)[0] + 1); en = list(np.where(d == -1)[0] + 1)
        if on[0]: st.insert(0, 0)
        if on[-1]: en.append(len(on))
        ev = []
        for a, b in zip(st, en):
            if ev and (a - ev[-1][1]) / fs < float(p["min_gap"]): ev[-1][1] = b
            else: ev.append([a, b])
        rows = [[i + 1, round(a / fs, 4), round((b - a) / fs, 4), float(lt[a:b].max())] for i, (a, b) in enumerate(ev)]
        return R.result(kpis=[R.kpi("Olay sayısı", len(rows), "")],
                        charts=[R.line("LAF ve eşik", np.arange(len(lt)) / fs, {"LAF": lt, "Eşik": np.full(len(lt), float(p["threshold"]))}, "Süre (s)", "dB")],
                        tables=[R.table("Olaylar", ["#", "Başlangıç (s)", "Süre (s)", "Lmax (dB)"], rows)], simulated=sim)
    if tool == "calibrate":
        rms = float(np.sqrt(np.mean((v - np.mean(v)) ** 2)))
        pa = P0 * 10 ** (float(p["cal_level"]) / 20)
        sens = rms / pa * 1000  # mV/Pa (sinyal V kabul)
        dev = 20 * np.log10(sens / float(p["nominal"]))
        return R.result(kpis=[R.kpi("Duyarlılık", sens, "mV/Pa"), R.kpi("Nominale sapma", dev, "dB", "ok" if abs(dev) < 1 else "warn"),
                              R.kpi("Kalibratör basıncı", pa, "Pa")],
                        notes=["Sinyal birimi V kabul edildi; 94 dB = 1 Pa rms."], simulated=sim)
    if tool == "compare":
        s2 = ctx.signal(p, "source2"); n = min(len(v), len(s2["v"]))
        a, b = v[:n] - np.mean(v[:n]), s2["v"][:n] - np.mean(s2["v"][:n])
        ma, mb = levels_of(v, fs, p["weighting"])[1], levels_of(s2["v"], s2["fs"], p["weighting"])[1]
        r = float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.0
        c = sps.correlate(a, b, "full") / (n * a.std() * b.std() + 1e-30); lags = sps.correlation_lags(n, n) / fs
        k = int(np.argmax(np.abs(c)))
        return R.result(kpis=[R.kpi("Leq kaynak 1", ma["leq"], "dB"), R.kpi("Leq kaynak 2", mb["leq"], "dB"),
                              R.kpi("Fark", ma["leq"] - mb["leq"], "dB"), R.kpi("Korelasyon ρ", r, ""),
                              R.kpi("En iyi gecikme", float(lags[k]), "s")],
                        charts=[R.line("Çapraz korelasyon", lags, {"ρ(τ)": c}, "Gecikme (s)", "")], simulated=True)
    raise KeyError(tool)
