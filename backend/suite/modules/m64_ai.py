"""64 — AI Signal Intelligence: yerel kural+özellik tabanlı sinyal zekâsı (yerel, internet bağlantısı gerektirmez)."""
import re

import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _feat

MODULE = {
    "id": 64, "slug": "ai", "name": "AI Signal Intelligence", "tr": "Yapay zekâ sinyal zekâsı", "category": "ai",
    "summary": "Yerel özellik ve kural tabanlı sinyal tanıma, anomali açıklama, çok kanallı analiz ve otomatik rapor taslağı.",
    "features": ["Signal Type Recognition", "Waveform Classification", "Frequency Component Identification",
                 "Transient Identification", "Noise Classification", "Pattern Recognition",
                 "Signal Anomaly Explanation", "Multi-channel Behaviour Analysis", "Automatic Signal Summary",
                 "plan:Experiment Result Interpretation", "Measurement Assistant", "Analysis Recommendation",
                 "Natural Language Data Query", "Automatic Technical Notes", "Automatic Report Drafting"],
    "tools": [
        {"id": "recognize", "title": "Sinyal tanıma ve özet", "params": [P.source(default="gen:square"), *P.gen()]},
        {"id": "anomaly", "title": "Anomali açıklama",
         "params": [P.source(default="gen:sine"), *P.gen(), P.int("windows", "Pencere sayısı", 8, 3, 64),
                    P.num("thr", "Eşik (robust σ)", 3.5, 1, 20)]},
        {"id": "multichannel", "title": "Çok kanallı davranış",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci kaynak", "gen:square"), *P.gen()]},
        {"id": "assistant", "title": "Ölçüm asistanı ve rapor taslağı",
         "params": [P.source(default="gen:rotating"), *P.gen(),
                    P.text("query", "Soru (Türkçe anahtar sözcük)", "rms ve tepe frekansı nedir? tür nedir?")]},
    ],
}


def _peaks(v, fs, n=6):
    x = v - v.mean(); X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) * 4 / len(x)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    idx, _ = sps.find_peaks(X, height=X.max() * 0.1, distance=4)
    idx = idx[np.argsort(X[idx])[::-1][:n]]
    return f, X, idx


def _transients(v, fs, k=6.0):
    x = v - np.median(v); mad = np.median(np.abs(x)) * 1.4826 + 1e-12
    idx, _ = sps.find_peaks(np.abs(x), height=k * mad, distance=max(int(fs * 0.01), 1))
    return idx


def _autocorr_period(v, fs):
    x = v - v.mean(); n = len(x)
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * n)) ** 2)[:n // 2]; ac = ac / (ac[0] + 1e-30)
    idx, _ = sps.find_peaks(ac, height=0.2)
    return (float(idx[0] / fs), float(ac[idx[0]])) if len(idx) else (None, 0.0)


def _summary(feat, s, label):
    lab = _feat.CLASSES.get(label, {"dc": "DC seviye", "multitone": "Çok bileşenli periyodik"}.get(label, label))
    txt = f"{s['name']}: {lab}; RMS {feat['rms']:.4g} {s['unit']}, tepe-tepe {feat['p2p']:.4g}, baskın frekans {feat['f0']:.4g} Hz."
    return lab, txt


def _recommend(feat, label, simulated):
    r = []
    if label == "impact":
        r.append("Geçici olay var: zaman-frekans (STFT/dalgacık) analizi ve tetikli kayıt önerilir.")
    if label in ("white", "multitone") or feat["flatness"] > 0.3:
        r.append("Geniş bantlı içerik: PSD (Welch) ve gürültü tabanı ölçümü önerilir.")
    if label in ("sine", "square", "triangle", "sawtooth"):
        r.append("Periyodik sinyal: harmonik analiz (THD/SNR) ve frekans sayacı önerilir.")
    if feat["crest"] > 5:
        r.append("Tepe faktörü yüksek: ADC kırpılmasını ve girdi aralığını kontrol edin.")
    if simulated:
        r.append("Veri sentetik: gerçek kanalla doğrulayın.")
    return r or ["Ek öneri yok."]


def run(tool, p, ctx):
    s = ctx.signal(p)
    v, fs = s["v"], s["fs"]
    feat = _feat.features(v, fs)
    label, conf, why = _feat.classify(feat)
    if tool == "recognize":
        f, X, idx = _peaks(v, fs)
        f0 = f[idx[0]] if len(idx) else 0.0
        comp = []
        for k in idx:
            r = f[k] / f0 if f0 else 0
            comp.append([round(float(f[k]), 3), float(X[k]), f"{r:.2f}×f0 (harmonik)" if abs(r - round(r)) < 0.03 and round(r) >= 1
                         else "bağımsız bileşen"])
        tr = _transients(v, fs)
        per, strength = _autocorr_period(v, fs)
        col, slope = _feat.noise_color(feat)
        lab, summ = _summary(feat, s, label)
        notes = [summ, f"Gerekçe: {why}.", *_recommend(feat, label, s["simulated"])]
        if label == "white":
            notes.append(f"Gürültü rengi: {col} (spektral eğim {slope:.2f}).")
        return R.result(
            kpis=[R.kpi("Sinyal türü", lab), R.kpi("Güven", round(conf * 100), "%"),
                  R.kpi("Baskın frekans", round(feat["f0"], 3), "Hz"),
                  R.kpi("Geçici olay", len(tr)), R.kpi("Periyodiklik", round(strength, 2))],
            charts=[R.line("Genlik spektrumu", f, {"|X|": X}, "Hz", s["unit"])],
            tables=[R.table("Frekans bileşenleri", ["Hz", "Genlik", "Not"], comp),
                    R.table("Özellikler", ["Özellik", "Değer"],
                            [[k, round(float(feat[k]), 4)] for k in ("rms", "kurtosis", "crest", "skewness", "flatness", "tonal", "bimodal", "slope")]),
                    R.table("Geçici olaylar", ["t (s)", "Genlik"], [[round(float(s["t"][i]), 4), float(v[i])] for i in tr[:10]])],
            notes=notes + ([f"Periyot ≈ {per:.4g} s (öz-ilinti)."] if per else []),
            data={"label": label, "confidence": conf, "noise_color": col, "period_s": per}, simulated=s["simulated"])
    if tool == "anomaly":
        nw = int(p["windows"]); m = len(v) // nw
        if m < 16:
            raise ValueError("Pencere başına yeterli örnek yok; pencere sayısını azaltın.")
        names = ["rms", "kurtosis", "crest", "flatness", "centroid"]
        F = np.array([[_feat.features(v[i * m:(i + 1) * m], fs)[k] for k in names] for i in range(nw)])
        med = np.median(F, 0); mad = np.median(np.abs(F - med), 0) * 1.4826
        mad = np.maximum(mad, 1e-3 * np.maximum(np.abs(med), 1e-6))
        z = (F - med) / mad
        bad = np.where(np.abs(z).max(1) > float(p["thr"]))[0]
        rows = []
        for i in bad:
            j = int(np.argmax(np.abs(z[i])))
            rows.append([int(i), round(float(s["t"][i * m]), 3), names[j],
                         f"{names[j]} medyandan {abs(z[i, j]):.1f}σ {'yüksek' if z[i, j] > 0 else 'düşük'}"])
        return R.result(
            kpis=[R.kpi("Anormal pencere", len(bad), "", "alarm" if len(bad) else "ok"), R.kpi("Pencere", nw)],
            charts=[R.line("Robust z-skoru (maks)", np.arange(nw), {"|z|": np.abs(z).max(1)}, "Pencere", "σ", kind="bar")],
            tables=[R.table("Açıklamalı anomaliler", ["Pencere", "t (s)", "Özellik", "Açıklama"], rows)],
            notes=["Anomali yok: pencereler birbiriyle tutarlı."] if not len(bad) else [], simulated=s["simulated"])
    if tool == "multichannel":
        s2 = ctx.signal(p, "source2"); n = min(len(v), len(s2["v"])); a, b = v[:n], s2["v"][:n]
        f2 = _feat.features(b, s2["fs"]); l2 = _feat.classify(f2)[0]
        cc = float(np.corrcoef(a, b)[0, 1]) if np.std(a) > 0 and np.std(b) > 0 else 0.0
        xc = sps.correlate(a - a.mean(), b - b.mean(), "full"); lag = int(np.argmax(np.abs(xc)) - (n - 1))
        return R.result(
            kpis=[R.kpi("Korelasyon", round(cc, 4)), R.kpi("Gecikme", lag / fs * 1000, "ms"),
                  R.kpi("RMS oranı", feat["rms"] / (f2["rms"] + 1e-30))],
            tables=[R.table("Kanal karşılaştırma", ["Kanal", "Tür", "RMS", "Baskın Hz", "Basıklık"],
                            [[s["name"], label, feat["rms"], feat["f0"], feat["kurtosis"]],
                             [s2["name"], l2, f2["rms"], f2["f0"], f2["kurtosis"]]])],
            charts=[R.line("Kanallar", np.arange(min(n, 400)) / fs, {s["name"]: a[:400], s2["name"]: b[:400]}, "s", "")],
            notes=["Kanallar " + ("güçlü ilişkili." if abs(cc) > 0.8 else "bağımsız davranıyor." if abs(cc) < 0.3 else "kısmen ilişkili.")],
            simulated=True)
    if tool == "assistant":
        q = str(p["query"]).lower(); ans = []
        pairs = [("rms", f"RMS = {feat['rms']:.4g} {s['unit']}"), ("tepe", f"Tepe-tepe = {feat['p2p']:.4g} {s['unit']}"),
                 ("frekans", f"Baskın frekans = {feat['f0']:.4g} Hz"), ("basık", f"Basıklık = {feat['kurtosis']:.3g}"),
                 ("tepe faktör", f"Tepe faktörü = {feat['crest']:.3g}"), ("ortalama", f"Ortalama = {feat['mean']:.4g} {s['unit']}"),
                 ("tür", f"Sinyal türü: {_feat.CLASSES.get(label, label)} (güven {conf:.0%})"),
                 ("gürültü", f"Gürültü rengi: {_feat.noise_color(feat)[0]}")]
        for key, txt in pairs:
            if re.search(key, q) and txt not in ans:
                ans.append(txt)
        if not ans:
            ans = ["Sorudan anahtar sözcük bulunamadı (rms, tepe, frekans, basıklık, ortalama, tür, gürültü)."]
        lab, summ = _summary(feat, s, label)
        recs = _recommend(feat, label, s["simulated"])
        draft = [f"Ölçüm raporu taslağı — {s['name']}", f"Özet: {summ}", f"Bulgu: {why}.", "Öneriler: " + " ".join(recs)]
        return R.result(kpis=[R.kpi("Sinyal türü", lab), R.kpi("RMS", feat["rms"], s["unit"])],
                        notes=[*ans, "— Teknik notlar —", f"fs = {fs:g} Hz, N = {len(v)}, süre = {len(v) / fs:.3g} s.",
                               *recs, "— Rapor taslağı —", *draft],
                        data={"answers": ans, "draft": "\n".join(draft)}, simulated=s["simulated"])
    raise KeyError(tool)
