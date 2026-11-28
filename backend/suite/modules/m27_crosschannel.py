"""27 — Cross-channel Analysis & FRF (H1/H2, koherans, gecikme, SISO/SIMO/MISO/MIMO)."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

MODE = P.sel("mode", "Çıkış kaynağı", [("synthetic", "Bilinen 2. derece sistem (sentetik)"),
                                        ("channels", "İkinci kanal (kaynak 2)")], "synthetic")
SYS = [P.num("fn", "Sistem fn", 120, 1, 1e4, "Hz"), P.num("zeta", "Sistem ζ", 0.05, 0.001, 1, ""),
       P.num("delay_ms", "Saf gecikme", 0, 0, 500, "ms"), P.num("noise_out", "Çıkış gürültüsü σ", 0.01, 0, 10)]

MODULE = {
    "id": 27, "slug": "crosschannel", "name": "Cross-channel Analysis & FRF", "tr": "Kanallar arası analiz ve FRF",
    "category": "signal",
    "summary": "H1/H2 FRF, koherans, CSD, gecikme kestirimi, grup gecikmesi ve SISO/SIMO/MISO/MIMO tahmini.",
    "features": ["Cross-correlation", "Cross Spectral Density", "Magnitude Squared Coherence",
                 "Transfer Function Estimation", "Frequency Response Function", "Phase Response", "Amplitude Response",
                 "Time Delay Estimation", "Group Delay", "Multi-input Analysis", "Multi-output Analysis", "SISO", "SIMO",
                 "MISO", "MIMO", "Signal Coupling Analysis", "Input/Output Comparison"],
    "tools": [
        {"id": "frf", "title": "FRF (H1/H2) · koherans · CSD · faz · grup gecikmesi", "params": [
            P.source(default="gen:white"), P.source("source2", "Çıkış (kanal modunda)", "gen:white"), *D.gen_params(amp=1, noise=0, fs=2000, duration=10),
            MODE, *SYS, P.int("nperseg", "Welch segmenti", 2048, 64, 32768)]},
        {"id": "delay", "title": "Zaman gecikmesi kestirimi (xcorr · GCC-PHAT · faz eğimi)", "params": [
            P.source(default="gen:white"), P.source("source2", "Çıkış (kanal modunda)", "gen:white"), *D.gen_params(amp=1, noise=0, fs=2000, duration=5),
            MODE, P.num("delay_ms", "Sentetik gecikme", 7.3, 0, 500, "ms"), P.num("noise_out", "Çıkış gürültüsü σ", 0.05, 0, 10)]},
        {"id": "mimo", "title": "SISO / SIMO / MISO / MIMO sistem tahmini", "params": [
            P.sel("config", "Yapılandırma", [("SISO", "SISO"), ("SIMO", "SIMO (1→2)"), ("MISO", "MISO (2→1)"), ("MIMO", "MIMO (2→2)")], "MIMO"),
            P.num("coupling", "Giriş korelasyonu c", 0.0, 0, 0.99), P.num("noise_out", "Çıkış gürültüsü σ", 0.02, 0, 10),
            P.num("fs", "Örnekleme", 1000, 100, 1e5, "Hz"), P.num("duration", "Süre", 20, 2, 120, "s")]},
    ],
}


def fdelay(x, tau):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x))
    return np.fft.irfft(X * np.exp(-2j * np.pi * f * tau), len(x))


def pair(p, ctx):
    s = ctx.signal(p); x, fs = s["v"], s["fs"]
    if p["mode"] == "channels":
        s2 = ctx.signal(p, "source2"); n = min(len(x), len(s2["v"]))
        return x[:n], s2["v"][:n], fs, s["simulated"] or s2["simulated"], None
    rng = np.random.default_rng(7)
    if "fn" in p:
        b, a = D.sdof_tf(p["fn"], p["zeta"], fs); y = sps.lfilter(b, a, x)
    else:
        y = x.copy()
    y = fdelay(y, p["delay_ms"] / 1000 * fs) + p["noise_out"] * rng.standard_normal(len(x))
    return x, y, fs, True, p


def _gd(f, H):
    return -np.gradient(np.unwrap(np.angle(H)), 2 * np.pi * f)


def run(tool, p, ctx):
    if tool == "mimo":
        fs, T = float(p["fs"]), float(p["duration"]); n = int(fs * T); rng = np.random.default_rng(3)
        w1, w2 = rng.standard_normal(n), rng.standard_normal(n); c = p["coupling"]
        x1, x2 = w1, c * w1 + np.sqrt(1 - c ** 2) * w2
        fns = {(0, 0): (80, .03, 1.0), (0, 1): (150, .04, 0.6), (1, 0): (80, .03, 0.5), (1, 1): (200, .05, 1.2)}
        cfg = p["config"]; ni = 2 if cfg in ("MISO", "MIMO") else 1; no = 2 if cfg in ("SIMO", "MIMO") else 1
        X = [x1, x2][:ni]; Y, Ht = [], {}
        for o in range(no):
            y = p["noise_out"] * rng.standard_normal(n)
            for i in range(ni):
                fn, z, g = fns[(o, i)]; bb, aa = D.sdof_tf(fn, z, fs); y = y + sps.lfilter(bb * g, aa, X[i])
            Y.append(y)
        nper = 1024
        fr, _ = sps.csd(X[0], X[0], fs=fs, nperseg=nper)
        Sxx = np.zeros((len(fr), ni, ni), complex)
        for j in range(ni):
            for i in range(ni):
                Sxx[:, j, i] = sps.csd(X[j], X[i], fs=fs, nperseg=nper)[1]
        rows, charts, errs = [], [], []
        ser = {}
        for o in range(no):
            Gxy = np.stack([sps.csd(X[j], Y[o], fs=fs, nperseg=nper)[1] for j in range(ni)], axis=1)[..., None]
            Hh = np.linalg.solve(Sxx, Gxy)[..., 0]  # (F, ni)
            for i in range(ni):
                fn, z, g = fns[(o, i)]
                b, a = D.sdof_tf(fn, z, fs); b = b * g
                Ht = sps.freqz(b, a, worN=fr, fs=fs)[1]
                m = (fr > 0.5 * fn) & (fr < 1.5 * fn)
                e = float(np.mean(np.abs(Hh[m, i] - Ht[m]) / np.abs(Ht[m])) * 100); errs.append(e)
                k = np.argmax(np.abs(Hh[:, i]))
                _, coh = sps.coherence(X[i], Y[o], fs=fs, nperseg=nper)
                rows.append([f"x{i + 1}→y{o + 1}", fn, float(fr[k]), float(np.abs(Hh[k, i])), g, e, float(coh[k])])
                ser[f"|H{o + 1}{i + 1}|"] = 20 * np.log10(np.abs(Hh[:, i]) + 1e-12)
        sig = X + Y
        cm = np.array([[float(np.mean(sps.coherence(a, b, fs=fs, nperseg=nper)[1])) if a is not b else 1.0 for b in sig] for a in sig])
        labs = [f"x{i + 1}" for i in range(ni)] + [f"y{o + 1}" for o in range(no)]
        return R.result(
            kpis=[R.kpi("Yapılandırma", f"{cfg} ({ni}→{no})"), R.kpi("Ort. FRF bağıl hatası (fn çevresi)", float(np.mean(errs)), "%",
                                                                   "ok" if np.mean(errs) < 15 else "warn"),
                  R.kpi("Giriş koşul sayısı (ort.)", float(np.mean(np.linalg.cond(Sxx))))],
            charts=[R.line("Tahmin edilen FRF genlikleri", fr, ser, "Hz", "dB"),
                    R.heatmap("Sinyaller arası ortalama koherans (bağlaşım)", labs, labs, cm, "", "", "γ²")],
            tables=[R.table("Yol bazında tahmin", ["Yol", "Gerçek fn", "Tahmin tepe f", "|H| tepe", "Gerçek kazanç", "Hata %", "Koherans"], rows)],
            notes=["H = Gyx·Gxx⁻¹ (frekans başına). Girişler korele (c yüksek) ise Gxx kötü koşullanır ve MISO/MIMO tahmini bozulur."],
            simulated=True)
    x, y, fs, sim, ps = pair(p, ctx)
    if tool == "delay":
        n = len(x); L = 2 * n
        X, Y = np.fft.rfft(x, L), np.fft.rfft(y, L)
        out = {}
        for name, G in (("xcorr", np.conj(X) * Y), ("GCC-PHAT", np.conj(X) * Y / (np.abs(np.conj(X) * Y) + 1e-12))):
            cc = np.fft.irfft(G, L); cc = np.concatenate([cc[-n + 1:], cc[:n]]); lg = np.arange(-n + 1, n)
            m = np.abs(lg) <= int(0.5 * fs); k = int(np.argmax(cc[m])); kk = np.where(m)[0][k]
            a0, a1, a2 = cc[kk - 1], cc[kk], cc[kk + 1]
            out[name] = (lg[kk] + 0.5 * (a0 - a2) / (a0 - 2 * a1 + a2 + 1e-30)) / fs, lg[m] / fs, cc[m]
        f, Pxy = sps.csd(x, y, fs=fs, nperseg=1024); _, coh = sps.coherence(x, y, fs=fs, nperseg=1024)
        good = (coh > 0.9) & (f > 0.02 * fs) & (f < 0.4 * fs)
        sl = np.polyfit(2 * np.pi * f[good], np.unwrap(np.angle(Pxy))[good], 1)[0] if good.sum() > 5 else np.nan
        tau_ph = -sl
        true = ps["delay_ms"] / 1000 if ps else None
        rows = [["Çapraz ilinti (parabolik)", out["xcorr"][0] * 1000], ["GCC-PHAT", out["GCC-PHAT"][0] * 1000],
                ["Faz eğimi (CSD)", tau_ph * 1000], ["Gerçek (sentetik)", None if true is None else true * 1000]]
        return R.result(kpis=[R.kpi("Gecikme (xcorr)", out["xcorr"][0] * 1000, "ms"), R.kpi("Gecikme (GCC-PHAT)", out["GCC-PHAT"][0] * 1000, "ms"),
                              R.kpi("Gecikme (faz eğimi)", float(tau_ph * 1000), "ms"),
                              R.kpi("Gerçek", None if true is None else true * 1000, "ms")],
                        charts=[R.line("Çapraz ilinti / GCC-PHAT (±50 ms)", out["xcorr"][1][np.abs(out["xcorr"][1]) < 0.05],
                                       {"xcorr (norm.)": out["xcorr"][2][np.abs(out["xcorr"][1]) < 0.05] / np.max(np.abs(out["xcorr"][2])),
                                        "GCC-PHAT (norm.)": out["GCC-PHAT"][2][np.abs(out["GCC-PHAT"][1]) < 0.05] / np.max(np.abs(out["GCC-PHAT"][2]))},
                                       "τ (s)", "")],
                        tables=[R.table("Gecikme kestirimleri", ["Yöntem", "ms"], rows)],
                        notes=["τ > 0: çıkış girişe göre geç."], simulated=sim)
    # frf
    nper = int(min(p["nperseg"], len(x) // 2))
    f, Pxx = sps.welch(x, fs=fs, nperseg=nper); _, Pyy = sps.welch(y, fs=fs, nperseg=nper)
    _, Pxy = sps.csd(x, y, fs=fs, nperseg=nper); _, Pyx = sps.csd(y, x, fs=fs, nperseg=nper)
    H1 = Pxy / Pxx; H2 = Pyy / Pyx; coh = np.abs(Pxy) ** 2 / (Pxx * Pyy)
    mag = np.abs(H1); k = int(np.argmax(mag[1:])) + 1
    fn_e, zeta_e = D.half_power(f, mag, k)
    gd = _gd(f, H1)
    kp = [R.kpi("Tepe frekansı (|H1|)", fn_e, "Hz"), R.kpi("ζ (yarı-güç)", zeta_e), R.kpi("Tepe |H1|", float(mag[k])),
          R.kpi("Koherans (tepede)", float(coh[k]), "", "ok" if coh[k] > .9 else "warn"),
          R.kpi("RMS çıkış/giriş", float(D.rms(y) / D.rms(x)))]
    rows = [["fn (Hz)", ps["fn"] if ps else None, fn_e], ["ζ", ps["zeta"] if ps else None, zeta_e],
            ["DC kazancı", 1.0 if ps else None, float(mag[1])]]
    return R.result(
        kpis=kp,
        charts=[R.line("Genlik yanıtı |H1| · |H2|", f[1:], {"|H1|": 20 * np.log10(mag[1:]), "|H2|": 20 * np.log10(np.abs(H2[1:]))}, "Hz", "dB"),
                R.line("Faz yanıtı", f[1:], {"H1 faz (°)": np.degrees(np.unwrap(np.angle(H1)))[1:]}, "Hz", "°"),
                R.line("Koherans γ²", f, {"γ²": coh}, "Hz", ""),
                R.line("Grup gecikmesi", f[1:], {"ms": gd[1:] * 1000}, "Hz", "ms"),
                R.line("Çapraz güç spektrumu |Gxy|", f[1:], {"|Gxy|": np.abs(Pxy)[1:]}, "Hz", "", logy=True)],
        tables=[R.table("Gerçek / tahmin", ["Parametre", "Gerçek", "Tahmin"], rows)],
        notes=["H1 = Gxy/Gxx (girişteki gürültüye bağışık değil, çıkış gürültüsünden yansız); H2 = Gyy/Gyx."], simulated=sim)
