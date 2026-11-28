"""35 — Modal & Structural Dynamics Studio (sentetik basit mesnetli kiriş)."""
import numpy as np
from scipy import signal as sps
from scipy.signal import find_peaks

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

ZETAS = (0.010, 0.015, 0.020)
MODULE = {
    "id": 35, "slug": "modal", "name": "Modal & Structural Dynamics Studio", "tr": "Modal ve yapısal dinamik stüdyosu",
    "category": "engineering",
    "summary": "Çekiç/şeyker FRF testi, yarı-güç sönüm, MIF/CMIF, mod şekli + MAC, OMA (FDD) ve çalışma sapma şekilleri.",
    "features": ["Experimental Modal Analysis", "Operational Modal Analysis", "Impact Hammer Testing", "Shaker Testing",
                 "Natural Frequency Identification", "Damping Ratio Calculation", "Mode Shape Estimation",
                 "Frequency Response Function", "Coherence", "Modal Assurance Criterion (MAC)", "Mode Indicator Function",
                 "Resonance Analysis", "SISO/MIMO Modal Analysis", "Structural Geometry Import", "Measurement Point Mapping",
                 "plan:Mode Shape Animation (canlı animasyon yok; yalnız şekil grafiği)", "Operational Deflection Shapes",
                 "Structure Comparison", "Modal Report"],
    "tools": [
        {"id": "fit", "title": "Çekiç/şeyker testi: FRF · koherans · fn · ζ · rapor", "params": [
            P.sel("excitation", "Uyarım", [("hammer", "Çekiç (darbe)"), ("shaker", "Şeyker (rastgele)")], "hammer"),
            P.num("f1", "Kiriş 1. mod frekansı", 10, 2, 500, "Hz"), P.num("noise", "Ölçüm gürültüsü (bağıl)", 0.01, 0, 1),
            P.int("blocks", "Çekiç vuruşu / ortalama", 5, 1, 20), P.int("point", "Ölçüm noktası", 4, 1, 8)]},
        {"id": "shapes", "title": "Mod şekilleri · MAC · MIF/CMIF · geometri · yapı karşılaştırma", "params": [
            P.num("f1", "1. mod frekansı", 10, 2, 500, "Hz"), P.text("points", "Ölçüm noktaları x/L (boş = 8 eşit aralık)", ""),
            P.int("refs", "Referans (uyarım) sayısı (1=SISO, 2+=MIMO)", 2, 1, 3), P.num("stiff_pct", "İkinci yapı EI değişimi", -5, -60, 60, "%"),
            P.num("noise", "Gürültü (bağıl)", 0.01, 0, 0.5)]},
        {"id": "oma", "title": "Operasyonel modal analiz (FDD) · ODS", "params": [
            P.num("f1", "1. mod frekansı", 10, 2, 90, "Hz"), P.int("n_pts", "Ölçüm noktası", 6, 3, 12), P.num("duration", "Süre", 30, 5, 120, "s"),
            P.num("ods_freq", "ODS frekansı (0 = 1. mod)", 0, 0, 200, "Hz")]},
    ],
}


def xs_of(text, n=8):
    if str(text).strip():
        try:
            x = np.array([float(v) for v in str(text).split(",") if v.strip()])
        except ValueError:
            raise ValueError("Nokta konumları sayı olmalı (x/L, 0-1 arası)")
        if len(x) < 3 or x.min() <= 0 or x.max() >= 1:
            raise ValueError("En az 3 nokta ve 0<x/L<1 gerekli")
        return x
    return np.arange(1, n + 1) / (n + 1)


def beam(f1, x, nm=3, scale=1.0):
    fn = f1 * np.arange(1, nm + 1) ** 2 * np.sqrt(scale); Phi = np.array([np.sin(k * np.pi * x) for k in range(1, nm + 1)]).T
    return fn, np.array(ZETAS[:nm]), Phi


def frf(f, fn, z, Phi, i, j):
    w = 2 * np.pi * f[:, None]; wn = 2 * np.pi * fn[None, :]
    return np.sum(-w ** 2 * Phi[i, :] * Phi[j, :] / (wn ** 2 - w ** 2 + 2j * z[None, :] * wn * w), axis=1)  # akselerans


def mac(a, b):
    return float(abs(np.vdot(a, b)) ** 2 / (np.vdot(a, a).real * np.vdot(b, b).real))


def pick(f, mag, n):
    idx, _ = find_peaks(mag, height=mag.max() * 0.03, distance=5); idx = np.sort(idx[np.argsort(mag[idx])[::-1][:n]]); out = []
    for k in idx:
        if 0 < k < len(mag) - 1:
            a0, a1, a2 = np.log(mag[k - 1] + 1e-30), np.log(mag[k] + 1e-30), np.log(mag[k + 1] + 1e-30)
            d = 0.5 * (a0 - a2) / (a0 - 2 * a1 + a2 + 1e-30); out.append((k, f[k] + d * (f[1] - f[0])))
    return out


def run(tool, p, ctx):
    rng = np.random.default_rng(8)
    if tool == "fit":
        fs, T = 1000.0, 4.0; nb = int(p["blocks"]); x = np.arange(1, 9) / 9; fn, z, Phi = beam(p["f1"], x)
        i = int(p["point"]) - 1; src = 1; tt = np.arange(int(T * fs)) / fs
        h = sum(Phi[i, k] * Phi[src, k] / (2 * np.pi * fn[k] * np.sqrt(1 - z[k] ** 2)) * np.exp(-z[k] * 2 * np.pi * fn[k] * tt) *
                np.sin(2 * np.pi * fn[k] * np.sqrt(1 - z[k] ** 2) * tt) for k in range(3))
        n = int(T * fs)
        if p["excitation"] == "hammer":
            pulse = np.zeros(n); m = int(0.002 * fs) + 1; pulse[:m] = 1000 * np.sin(np.pi * np.arange(m) / (m - 1))
            F = np.concatenate([pulse] * nb); Y = np.concatenate([sps.fftconvolve(pulse, h)[:n]] * nb); win, nper = "boxcar", n
        else:
            F = rng.standard_normal(n * max(nb, 10)) * 100; Y = sps.fftconvolve(F, h)[:len(F)]; win, nper = "hann", 4096
        Y = np.gradient(np.gradient(Y)) * fs ** 2  # ivme (akselerans FRF)
        Y = Y + p["noise"] * np.std(Y) * rng.standard_normal(len(Y))
        f, Gff = sps.welch(F, fs=fs, nperseg=nper, window=win); _, Gfy = sps.csd(F, Y, fs=fs, nperseg=nper, window=win)
        _, Gyy = sps.welch(Y, fs=fs, nperseg=nper, window=win); H = Gfy / Gff; coh = np.abs(Gfy) ** 2 / (Gff * Gyy + 1e-30)
        mag = np.abs(H); pk = pick(f, np.where(f > 0.5 * p['f1'], mag, 0), 3); rows = []
        for q, (k, fe) in enumerate(pk):
            fh, zh = D.half_power(f, mag, k); rows.append([q + 1, float(fn[q]), float(fe), float((fe / fn[q] - 1) * 100), float(ZETAS[q]), float(zh), float(coh[k])])
        return R.result(
            kpis=[R.kpi(f"fn{r[0]}", r[2], "Hz") for r in rows] + [R.kpi(f"ζ{r[0]}", r[5]) for r in rows[:3]],
            charts=[R.line("FRF genliği |H1|", f[1:], {"|H|": 20 * np.log10(mag[1:] + 1e-30)}, "Hz", "dB"), R.line("FRF Im(H) (karesel bileşen)", f[1:], {"Im H": H.imag[1:]}, "Hz", ""),
                    R.line("Koherans", f, {"γ²": coh}, "Hz", "")],
            tables=[R.table("Modal rapor (nokta %d, %s)" % (i + 1, p["excitation"]), ["Mod", "Gerçek fn", "Tahmin fn", "Hata %", "Gerçek ζ", "Tahmin ζ (yarı-güç)", "Koherans"], rows)],
            notes=["Sentetik kiriş; ζ, |H1| yarı-güç bant genişliğinden. Çekiçte pencere yok (geçici sinyal tam kayıtta); koherans ≈1 iyi ölçüm."], simulated=True)
    if tool == "shapes":
        x = xs_of(p["points"]); n = len(x); f = np.arange(0.5 * p['f1'], 1.3 * 9 * p['f1'], 0.05); fn, z, Phi = beam(p["f1"], x); fn2, _, Phi2 = beam(p["f1"], x, 3, 1 + p["stiff_pct"] / 100)
        refs = list(range(min(int(p["refs"]), n)))
        def H_of(fn_, Ph):
            H = np.zeros((len(f), n, len(refs)), complex)
            for a in range(n):
                for b, r in enumerate(refs):
                    H[:, a, b] = frf(f, fn_, z, Ph, a, r)
            return H * (1 + p["noise"] * (rng.standard_normal(H.shape) + 1j * rng.standard_normal(H.shape)))
        def ident(H):
            cm = np.linalg.svd(H, compute_uv=False)[:, 0]; pk = pick(f, cm, 3); shp = []
            for k, fe in pk:
                col = H[k, :, 0]; v = col.imag; shp.append(v / (np.linalg.norm(v) + 1e-30))
            return cm, pk, shp, np.linalg.svd(H, compute_uv=False)
        H1, H2 = H_of(fn, Phi), H_of(fn2, Phi2); cm1, pk1, sh1, sv1 = ident(H1); cm2, pk2, sh2, _ = ident(H2)
        if len(pk1) < 3 or len(pk2) < 3:
            raise ValueError("3 mod belirlenemedi")
        M = np.array([[mac(sh1[a], Phi[:, b]) for b in range(3)] for a in range(3)])
        M12 = np.array([[mac(sh1[a], sh2[b]) for b in range(3)] for a in range(3)])
        mag = np.abs(H1[:, :, 0]); mif = 1 - np.abs(np.sum(H1[:, :, 0].real * mag, 1)) / (np.sum(mag ** 2, 1) + 1e-30)
        rows = [[k + 1, float(fn[k]), float(pk1[k][1]), float(pk2[k][1]), float((pk2[k][1] / pk1[k][1] - 1) * 100), float(M[k, k]), float(M12[k, k])] for k in range(3)]
        xx = np.linspace(0, 1, 60); sh = {}
        for k in range(3):
            s_ = np.sign(np.vdot(sh1[k], Phi[:, k]).real) or 1
            sh[f"mod {k + 1} (tahmin)"] = np.interp(xx, np.r_[0, x, 1], np.r_[0, s_ * sh1[k] / np.max(np.abs(sh1[k])), 0])
            sh[f"mod {k + 1} (teori)"] = np.sin((k + 1) * np.pi * xx)
        lab = ["1", "2", "3"]
        return R.result(
            kpis=[R.kpi("MAC köşegen min", float(np.min(np.diag(M)))), R.kpi("Mod 1 fn", rows[0][2], "Hz"), R.kpi("Mod 2 fn", rows[1][2], "Hz"), R.kpi("Mod 3 fn", rows[2][2], "Hz"),
                  R.kpi("Yapı 2 / 1 frekans kayması (mod 1)", rows[0][4], "%"), R.kpi("Referans sayısı", len(refs), "", None)],
            charts=[R.line("Mod şekilleri (tahmin / teori)", xx, sh, "x/L", ""), R.line("CMIF (tekil değerler)", f, {f"σ{i + 1}": np.log10(np.linalg.svd(H1, compute_uv=False)[:, i] + 1e-30) for i in range(len(refs))}, "Hz", "log10"),
                    R.line("Mod gösterge fonksiyonu (MIF)", f, {"MIF": mif}, "Hz", ""), R.heatmap("MAC (tahmin × teori)", lab, lab, M, "teori modu", "tahmin modu", "MAC")],
            tables=[R.table("Mod tablosu ve yapı karşılaştırma", ["Mod", "Gerçek fn", "Yapı 1 fn", "Yapı 2 fn", "Δf %", "MAC(teori)", "MAC(yapı1,yapı2)"], rows),
                    R.table("Ölçüm noktası eşlemesi", ["Nokta #", "x/L"], [[i + 1, float(v)] for i, v in enumerate(x)])],
            notes=["Şekil: referans sütununda rezonansta Im{H}. MIMO: çok referanslı CMIF (SVD). Yapı 2: EI değişimiyle frekanslar ∝√EI, şekiller aynı (MAC≈1)."], simulated=True)
    # oma
    fs = 400.0; n = int(fs * p["duration"]); npt = int(p["n_pts"]); x = np.arange(1, npt + 1) / (npt + 1); fn, z, Phi = beam(p["f1"], x)
    if fn[2] > fs / 2 * 0.9:
        raise ValueError("fn3 Nyquist'e çok yakın; f1'i düşürün")
    q = np.array([sps.lfilter(*D.sdof_tf(fn[k], z[k], fs), rng.standard_normal(n)) for k in range(3)])
    Y = Phi @ q; Y = Y + 0.01 * Y.std() * rng.standard_normal(Y.shape); nper = 1024
    f, _ = sps.csd(Y[0], Y[0], fs=fs, nperseg=nper); G = np.zeros((len(f), npt, npt), complex)
    for a in range(npt):
        for b in range(a, npt):
            c = sps.csd(Y[a], Y[b], fs=fs, nperseg=nper)[1]; G[:, a, b] = c; G[:, b, a] = np.conj(c)
    U, S, _ = np.linalg.svd(G); s1 = S[:, 0]; pk = pick(f, np.sqrt(s1), 3)
    if len(pk) < 3:
        raise ValueError("3 mod belirlenemedi")
    rows = []
    for q_, (k, fe) in enumerate(pk):
        v = U[k, :, 0]; v = np.real(v * np.exp(-1j * np.angle(v[np.argmax(np.abs(v))]))); fh, zh = D.half_power(f, np.sqrt(s1), k)
        rows.append([q_ + 1, float(fn[q_]), float(fe), float(mac(v, Phi[:, q_])), float(zh)])
    fo = p["ods_freq"] or pk[0][1]; ko = int(np.argmin(np.abs(f - fo))); ref = 0
    ods = G[ko, :, ref] / np.sqrt(abs(G[ko, ref, ref])); ph = np.angle(ods); ods_s = np.abs(ods) * np.sign(np.cos(ph - ph[np.argmax(np.abs(ods))]))
    return R.result(
        kpis=[R.kpi(f"fn{r[0]} (FDD)", r[2], "Hz") for r in rows] + [R.kpi("MAC min", float(min(r[3] for r in rows))), R.kpi("ODS frekansı", float(f[ko]), "Hz")],
        charts=[R.line("FDD birinci tekil değer (dB)", f, {"σ₁": 10 * np.log10(s1 + 1e-30)}, "Hz", "dB"),
                R.line("Çalışma sapma şekli (ODS)", x, {"ODS": ods_s / np.max(np.abs(ods_s))}, "x/L", "")],
        tables=[R.table("OMA sonuçları", ["Mod", "Gerçek fn", "FDD fn", "MAC", "ζ (yarı-güç, yaklaşık)"], rows)],
        notes=["Frekans alanı ayrıştırma (FDD): çıkış CSD matrisinin SVD'si; bilinmeyen beyaz uyarım. Sönüm yarı-güçle yaklaşıktır (EFDD değil)."], simulated=True)
