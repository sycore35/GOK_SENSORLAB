"""34 — Impact & Shock Analysis (piezo darbe analizi; SRS Smallwood rekürsif filtresi)."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

EV = [P.num("k_sigma", "Eşik (k·σ̂ zarf)", 6, 2, 50), P.num("gap_ms", "Birleştirme boşluğu", 20, 1, 1000, "ms")]
IMP = D.gen_params(amp=50, noise=0.2, fs=5000, duration=2.5)

MODULE = {
    "id": 34, "slug": "impact", "name": "Impact & Shock Analysis", "tr": "Darbe ve şok analizi", "category": "engineering",
    "summary": "Darbe algılama/tepe/süre/enerji, sönüm ve çınlama, Smallwood SRS, tekrarlı darbe ve çok sensörlü korelasyon.",
    "features": ["Impact Detection", "Impact Peak Measurement", "Impact Duration", "Impact Pulse Analysis", "Impact Energy Estimation",
                 "Force-Time Analysis", "Acceleration-Time Analysis", "Shock Response Spectrum", "SRS", "Shock Pulse Comparison",
                 "Repeated Impact Analysis", "Impact Decay", "Damping Ratio", "Ringing Frequency", "Impact Count",
                 "Impact Event Statistics", "Multi-sensor Impact Correlation", "Impact Test Reporting"],
    "tools": [
        {"id": "impact", "title": "Darbe algılama · tepe · süre · enerji · sönüm · rapor", "params": [
            P.source(default="gen:impact"), *IMP, *EV, P.num("mass", "Etkin kütle", 1.0, 0.001, 1e5, "kg"),
            P.sel("unit_in", "İvme birimi", [("m/s2", "m/s²"), ("g", "g")], "m/s2")]},
        {"id": "srs", "title": "Şok tepki spektrumu (SRS) · darbe karşılaştırma", "params": [
            P.source(default="gen:impact"), P.source("source2", "Karşılaştırma darbesi", "gen:impact"), *IMP, P.num("q", "Q", 10, 0.5, 100),
            P.num("f_min", "Min frekans", 10, 1, 1e4, "Hz"), P.num("f_max", "Maks frekans", 600, 10, 1e5, "Hz"), P.int("points", "Nokta", 40, 8, 120),
            P.bool("compare", "İkinci darbeyle karşılaştır", True)]},
        {"id": "multisensor", "title": "Çok sensörlü darbe korelasyonu", "params": [
            P.source(default="gen:impact"), P.source("source2", "Sensör 2", "gen:impact"), *IMP, *EV,
            P.num("delay_ms", "Sentetik gecikme", 3, 0, 100, "ms"), P.num("gain2", "Sentetik kazanç", 0.6, 0.01, 10)]},
    ],
}


def srs(x, fs, freqs, q=10.0, kind="maximax"):
    """Smallwood (1981) rampa-değişmez rekürsif SRS: mutlak ivme, SDOF taban uyarımı."""
    zt = 1 / (2 * q); T = 1 / fs; out = []
    for fn in freqs:
        w = 2 * np.pi * fn; wd = w * np.sqrt(1 - zt * zt); E = np.exp(-zt * w * T); sn = np.sin(wd * T) / (wd * T)
        b = [1 - E * sn, 2 * E * (sn - np.cos(wd * T)), E * E - E * sn]; a = [1, -2 * E * np.cos(wd * T), E * E]
        y = sps.lfilter(b, a, x)
        out.append(y.max() if kind == "pos" else -y.min() if kind == "neg" else np.max(np.abs(y)))
    return np.array(out)


def run(tool, p, ctx):
    s = ctx.signal(p); x, fs, t = s["v"], s["fs"], s["t"]; sim = s["simulated"]
    if tool == "srs":
        fmax = min(p["f_max"], fs / 8)
        if p["f_min"] >= fmax:
            raise ValueError("Min frekans < maks frekans (≤ fs/8) olmalı")
        fr = np.geomspace(p["f_min"], fmax, int(p["points"]))
        S = srs(x, fs, fr, p["q"]); ser = {"SRS maximax": S, "pozitif": srs(x, fs, fr, p["q"], "pos"), "negatif": srs(x, fs, fr, p["q"], "neg")}
        kp = [R.kpi("SRS tepe", float(S.max()), s["unit"]), R.kpi("Tepe frekansı", float(fr[np.argmax(S)]), "Hz"), R.kpi("Q", p["q"])]
        if p["compare"]:
            s2 = ctx.signal(p, "source2"); x2 = s2["v"] * (0.7 if str(p["source2"]).startswith("gen:") else 1.0)
            S2 = srs(x2, s2["fs"], fr, p["q"]); ser = {"darbe 1": S, "darbe 2": S2}
            kp += [R.kpi("SRS oran (2/1, ort.)", float(np.mean(S2 / (S + 1e-12)))), R.kpi("SRS farkı maks", float(np.max(np.abs(S2 - S))), s["unit"])]
            sim = sim or s2["simulated"]
        return R.result(kpis=kp, charts=[R.line("Şok tepki spektrumu", fr, ser, "Hz", s["unit"], logx=True, logy=True)],
                        notes=[f"Smallwood rekürsif filtre; fmax ≤ fs/8 ile sınırlı ({fmax:g} Hz). Karşılaştırmada 2. darbe sentetik olarak 0.7× ölçeklenir."], simulated=sim)
    ev, env = D.find_events(x - np.median(x), fs, p["k_sigma"], p["gap_ms"] / 1000, 20.0)
    if not ev:
        raise ValueError("Darbe bulunamadı")
    if tool == "multisensor":
        s2 = ctx.signal(p, "source2"); y = s2["v"]
        if str(p["source2"]).startswith("gen:"):
            k = int(round(p["delay_ms"] / 1000 * fs)); y = p["gain2"] * np.concatenate([np.full(k, y[0]), y[:len(y) - k]])
        n = min(len(x), len(y)); y = y[:n]; ev2, _ = D.find_events(y - np.median(y), fs, p["k_sigma"], p["gap_ms"] / 1000, 20.0)
        rows = []
        for i0, i1, ip in ev:
            j = [e for e in ev2 if abs(e[0] - i0) < 0.05 * fs]
            if not j:
                continue
            a = x[i0:i1 + 1] - np.median(x); w = int(min(0.05 * fs, len(a))); a = a[:w]
            lo = max(j[0][0] - int(0.01 * fs), 0); b = y[lo:lo + w + int(0.02 * fs)] - np.median(y)
            cc = sps.correlate(b, a, "valid"); lag = (np.argmax(cc) + lo - i0) / fs
            rows.append([float(t[i0]), float((j[0][0] - i0) / fs * 1000), float(lag * 1000), float(np.max(np.abs(b)) / np.max(np.abs(a)))])
        if not rows:
            raise ValueError("Sensörler arasında eşleşen darbe yok")
        R_ = np.array(rows)
        return R.result(kpis=[R.kpi("Eşleşen darbe", len(rows)), R.kpi("Ort. gecikme (eşik)", float(R_[:, 1].mean()), "ms"),
                              R.kpi("Ort. gecikme (xcorr)", float(R_[:, 2].mean()), "ms"), R.kpi("Genlik oranı (S2/S1)", float(R_[:, 3].mean())),
                              R.kpi("Sensör 1 darbe", len(ev)), R.kpi("Sensör 2 darbe", len(ev2))],
                        charts=[R.line("Sensör 1 ve 2", t[:n], {"S1": x[:n], "S2": y}, "Zaman (s)", s["unit"])],
                        tables=[R.table("Darbe eşleşmeleri", ["Zaman (s)", "Gecikme eşik (ms)", "Gecikme xcorr (ms)", "Genlik oranı"], rows)],
                        simulated=sim or s2["simulated"])
    # impact
    gf = 9.80665 if p["unit_in"] == "g" else 1.0; m = p["mass"]; rows = []; pks = []
    for k, (i0, i1, ip) in enumerate(ev):
        a = (x[i0:i1 + 1] - np.median(x)) * gf; sg = np.sign(a[ip - i0]) or 1
        zc = np.where(np.sign(a[ip - i0:]) != sg)[0]; i_z = ip - i0 + (zc[0] if len(zc) else len(a) - ip + i0 - 1)
        dv = float(np.sum(a[:i_z + 1]) / fs); J = m * dv; E = 0.5 * m * dv ** 2
        pk = float(np.max(np.abs(a))); thr = 0.1 * pk; w = np.where(np.abs(a) >= thr)[0]; dur = (w[-1] - w[0] + 1) / fs
        pw = (i_z) / fs * 2
        nxt = ev[k + 1][0] if k + 1 < len(ev) else len(x); seg = x[ip:nxt] - np.median(x)
        fit = D.fit_decay(np.arange(len(seg)) / fs, env[ip:nxt]); fn = D.peak_freq(seg, fs, 1.0)
        z = D.zeta_from_sigma(fit[0], fn) if fit else None
        rows.append([k + 1, float(t[i0]), pk, float(t[ip]), pw * 1000, dur * 1000, J, E, fn, z]); pks.append(pk)
    tp = np.array([r[1] for r in rows]); iv = np.diff(tp); i0, i1, ip = ev[0]
    seg = (x[i0:i1 + ip - i0 + 1] - np.median(x)) * gf
    zs = [r[9] for r in rows if r[9]]
    return R.result(
        kpis=[R.kpi("Darbe sayısı", len(ev)), R.kpi("Tepe ivme (maks)", float(max(pks)), "m/s²"), R.kpi("Tepe ivme (ort.)", float(np.mean(pks)), "m/s²"),
              R.kpi("Süre (%10 tepe, ort.)", float(np.mean([r[5] for r in rows])), "ms"), R.kpi("Çınlama frekansı", float(np.mean([r[8] for r in rows])), "Hz"),
              R.kpi("Sönüm oranı ζ", float(np.mean(zs)) if zs else None), R.kpi("Darbe enerjisi (½mΔv²)", float(np.mean([r[7] for r in rows])), "J"),
              R.kpi("Aralık CV", float(iv.std() / iv.mean()) if len(iv) > 1 else None)],
        charts=[R.line("İvme–zaman", t, {"a": (x - np.median(x)) * gf, "zarf": env * gf}, "Zaman (s)", "m/s²"),
                R.line(f"Kuvvet–zaman (F = m·a, m={m:g} kg)", t, {"F (N)": (x - np.median(x)) * gf * m}, "Zaman (s)", "N")],
        tables=[R.table("Darbe raporu", ["#", "Başlangıç (s)", "Tepe (m/s²)", "Tepe zamanı (s)", "Darbe genişliği (ms)", "Süre %10 (ms)", "İtki J (N·s)", "Enerji (J)", "Çınlama (Hz)", "ζ"], rows)],
        notes=["Δv = ilk yarım-dalga ivme integrali (tepenin ilk sıfır geçişine kadar); enerji = ½·m·Δv² (m etkin kütle, tahmini)."], simulated=sim)
