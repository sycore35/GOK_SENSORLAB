"""22 — FFT & Spectrum Analyzer (referans modül: sözleşme örneği)."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

WINDOWS = [("hann", "Hann"), ("hamming", "Hamming"), ("blackman", "Blackman"), ("flattop", "Flat Top"),
           ("boxcar", "Rectangular"), ("exponential", "Exponential")]

MODULE = {
    "id": 22, "slug": "fft", "name": "FFT & Spectrum Analyzer", "tr": "Frekans analizörü", "category": "signal",
    "summary": "Pencereli FFT, PSD/CSD, harmonik analiz, THD/SNR/SINAD, ortalama ve tepe tutma.",
    "view": "spektrum",
    "features": ["FFT", "Real FFT", "Complex FFT", "Inverse FFT", "Power Spectrum", "Power Spectral Density",
                 "Cross Power Spectral Density", "Auto Spectral Density", "Frequency Resolution",
                 "Spectral Leakage Analysis", "Windowing", "Hann Window", "Hamming Window", "Blackman Window",
                 "Flat Top Window", "Rectangular Window", "Exponential Window", "Peak Detection", "Peak Frequency",
                 "Peak Amplitude", "Harmonic Analysis", "Interharmonic Analysis", "THD", "THD+N", "SNR", "SINAD",
                 "Spectral Averaging", "Peak Hold", "Noise Floor", "Harmonic Cursor", "Frequency Band Analysis"],
    "tools": [
        {"id": "spectrum", "title": "Genlik spektrumu ve tepe noktaları",
         "params": [P.source(default="gen:multitone"), *P.gen(), P.sel("window", "Pencere", WINDOWS, "hann"),
                    P.sel("scale", "Ölçek", [("lin", "Doğrusal"), ("db", "dB")], "db"),
                    P.int("averages", "Ortalama (Welch blok)", 1, 1, 64), P.bool("peak_hold", "Tepe tutma", False)]},
        {"id": "psd", "title": "Güç spektral yoğunluğu (Welch)",
         "params": [P.source(default="gen:pink"), *P.gen(), P.int("nperseg", "Segment", 512, 16, 65536),
                    P.sel("window", "Pencere", WINDOWS, "hann")]},
        {"id": "harmonics", "title": "Harmonik analiz · THD · SNR · SINAD",
         "params": [P.source(default="gen:mains"), *P.gen(), P.int("n_harm", "Harmonik sayısı", 10, 2, 50)]},
        {"id": "csd", "title": "Çapraz güç spektral yoğunluğu",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci kaynak", "gen:multitone"), *P.gen(),
                    P.int("nperseg", "Segment", 512, 16, 65536)]},
        {"id": "bands", "title": "Frekans bandı enerjileri",
         "params": [P.source(default="gen:multitone"), *P.gen(), P.text("bands", "Bantlar (Hz)", "0-100,100-300,300-1000")]},
    ],
}


def _win(name, n):
    return sps.get_window(("exponential", None, n / 5) if name == "exponential" else name, n, fftbins=True)


def amp_spectrum(v, fs, window="hann"):
    v = np.asarray(v, float) - np.mean(v)
    w = _win(window, len(v))
    X = np.fft.rfft(v * w)
    f = np.fft.rfftfreq(len(v), 1 / fs)
    a = 2 * np.abs(X) / np.sum(w)
    return f, a, X


def harmonic_metrics(v, fs, n_harm=10):
    f, a, _ = amp_spectrum(v, fs, "flattop")
    p = a ** 2 / 2
    k0 = int(np.argmax(p[1:]) + 1)
    f0 = f[k0]; df = f[1] - f[0]; bw = 4

    def band(k):
        return slice(max(k - bw, 1), min(k + bw + 1, len(p)))
    p_fund = p[band(k0)].sum()
    harm = []
    p_h = 0.0
    for h in range(2, n_harm + 1):
        k = int(round(h * f0 / df))
        if k >= len(p) - 1:
            break
        ph = p[band(k)].sum(); p_h += ph
        harm.append([h, round(h * f0, 3), float(np.sqrt(2 * ph)), float(10 * np.log10(ph / p_fund + 1e-30))])
    p_total = p[1:].sum()
    p_noise = max(p_total - p_fund - p_h, 1e-30)
    return {"f0": f0, "fund_amp": float(np.sqrt(2 * p_fund)), "thd": float(np.sqrt(p_h / p_fund)),
            "thdn": float(np.sqrt((p_total - p_fund) / p_fund)), "snr": float(10 * np.log10(p_fund / p_noise)),
            "sinad": float(10 * np.log10(p_fund / max(p_total - p_fund, 1e-30))), "harm": harm, "f": f, "a": a}


def run(tool, p, ctx):
    s = ctx.signal(p)
    v, fs = s["v"], s["fs"]
    if tool == "spectrum":
        nav = int(p["averages"])
        if nav > 1:
            seg = len(v) // nav
            specs = [amp_spectrum(v[i * seg:(i + 1) * seg], fs, p["window"]) for i in range(nav)]
            f = specs[0][0]; stack = np.array([x[1] for x in specs])
            a = stack.max(0) if p["peak_hold"] else stack.mean(0)
        else:
            f, a, _ = amp_spectrum(v, fs, p["window"])
        idx, _ = sps.find_peaks(a, height=a.max() * 0.05, distance=3)
        idx = idx[np.argsort(a[idx])[::-1][:8]]
        floor = float(np.median(a))
        y = 20 * np.log10(a + 1e-12) if p["scale"] == "db" else a
        return R.result(
            kpis=[R.kpi("Tepe frekansı", round(float(f[idx[0]]), 3) if len(idx) else None, "Hz"),
                  R.kpi("Tepe genliği", float(a[idx[0]]) if len(idx) else None, s["unit"]),
                  R.kpi("Frekans çözünürlüğü", float(fs / (len(v) // max(nav, 1))), "Hz"),
                  R.kpi("Gürültü tabanı", float(20 * np.log10(floor + 1e-12)), "dB")],
            charts=[R.line("Genlik spektrumu", f, {s["name"]: y}, "Frekans (Hz)",
                           "dB" if p["scale"] == "db" else s["unit"])],
            tables=[R.table("Tepe noktaları", ["#", "Frekans (Hz)", "Genlik"],
                            [[i + 1, round(float(f[k]), 3), float(a[k])] for i, k in enumerate(idx)])],
            simulated=s["simulated"])
    if tool == "psd":
        f, pxx = sps.welch(v, fs, window=p["window"], nperseg=min(int(p["nperseg"]), len(v)))
        return R.result(kpis=[R.kpi("Toplam güç", float(np.trapezoid(pxx, f)), s["unit"] + "²"),
                              R.kpi("Tepe", float(f[np.argmax(pxx)]), "Hz")],
                        charts=[R.line("PSD", f, {"PSD": 10 * np.log10(pxx + 1e-30)}, "Frekans (Hz)", "dB/Hz")],
                        simulated=s["simulated"])
    if tool == "harmonics":
        m = harmonic_metrics(v, fs, int(p["n_harm"]))
        return R.result(kpis=[R.kpi("Temel frekans", round(m["f0"], 3), "Hz"), R.kpi("THD", m["thd"] * 100, "%"),
                              R.kpi("THD+N", m["thdn"] * 100, "%"), R.kpi("SNR", m["snr"], "dB"),
                              R.kpi("SINAD", m["sinad"], "dB")],
                        charts=[R.bar("Harmonik genlikleri", [f"H{h[0]}" for h in m["harm"]], [h[2] for h in m["harm"]],
                                      "", s["unit"])],
                        tables=[R.table("Harmonikler", ["n", "Frekans (Hz)", "Genlik", "dBc"], m["harm"])],
                        simulated=s["simulated"])
    if tool == "csd":
        s2 = ctx.signal(p, "source2")
        n = min(len(v), len(s2["v"]))
        f, pxy = sps.csd(v[:n], s2["v"][:n], fs, nperseg=min(int(p["nperseg"]), n))
        return R.result(charts=[R.line("|CSD|", f, {"|Pxy|": 10 * np.log10(np.abs(pxy) + 1e-30)}, "Hz", "dB"),
                                R.line("CSD faz", f, {"faz": np.degrees(np.angle(pxy))}, "Hz", "°")],
                        kpis=[R.kpi("Ortak tepe", float(f[np.argmax(np.abs(pxy))]), "Hz")], simulated=True)
    if tool == "bands":
        f, a, _ = amp_spectrum(v, fs)
        rows = []
        for b in str(p["bands"]).split(","):
            lo, hi = (float(x) for x in b.split("-"))
            m = (f >= lo) & (f < hi)
            rows.append([b.strip(), float(np.sqrt(np.sum(a[m] ** 2) / 2))])
        return R.result(charts=[R.bar("Bant RMS", [r[0] for r in rows], [r[1] for r in rows], "Hz", s["unit"])],
                        tables=[R.table("Bant enerjisi", ["Bant (Hz)", "RMS"], rows)], simulated=s["simulated"])
    raise KeyError(tool)
