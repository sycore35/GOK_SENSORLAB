"""30 — Reference Signal & Comparison Analyzer."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

TOL = [P.num("tol_pct", "Tolerans bandı (referans tepesinin %)", 10, 0.1, 100, "%"),
       P.num("pass_pct", "Geçme için bant içi örnek", 99, 50, 100, "%")]

MODULE = {
    "id": 30, "slug": "reference", "name": "Reference Signal & Comparison Analyzer", "tr": "Referans sinyal ve karşılaştırma",
    "category": "signal",
    "summary": "Altın referans, referans kütüphanesi, NCC/RMSE/MAE, frekans-faz-zaman kayması, spektrum ve tolerans bandı geç/kal.",
    "features": ["Golden Reference Creation", "Reference Waveform Library", "Signal Overlay", "Normalized Cross-correlation",
                 "RMSE", "MAE", "Peak Difference", "Frequency Difference", "Phase Difference", "Time Shift Detection",
                 "Amplitude Deviation", "Frequency Response Comparison", "Spectrum Comparison", "Tolerance Band",
                 "Pass/Fail Assessment", "Previous Experiment Comparison"],
    "tools": [
        {"id": "compare", "title": "Test sinyali ↔ referans karşılaştırma", "params": [
            P.source(default="gen:sine"), P.source("source2", "Referans", "gen:sine"), *D.gen_params(freq=50, noise=0.02, fs=2000, duration=1),
            P.num("test_gain", "Sentetik test kazancı", 1.05, 0.1, 10), P.num("test_shift_ms", "Sentetik test kayması", 1.5, -100, 100, "ms"), *TOL]},
        {"id": "golden", "title": "Altın referans oluştur (N kayıt ort. ± kσ)", "mutates": True, "params": [
            P.source(default="gen:sine"), *D.gen_params(noise=0.05, fs=2000, duration=1), P.int("runs", "Kayıt sayısı", 10, 3, 200),
            P.num("k", "Bant genişliği k·σ", 3, 1, 6), P.bool("save", "Kütüphaneye kaydet", False), P.text("name", "Ad", "altin")]},
        {"id": "library", "title": "Referans kütüphanesi · önceki ölçümle karşılaştır", "mutates": True, "params": [
            P.sel("action", "İşlem", [("list", "Listele"), ("save", "Kaydet"), ("delete", "Sil"), ("compare", "Karşılaştır")], "list"),
            P.text("name", "Ad", "ref1"), P.source(default="gen:sine"), *D.gen_params(freq=50, noise=0.02, fs=2000, duration=1), *TOL]},
    ],
}


def metrics(x, r, fs):
    n = min(len(x), len(r)); x, r = np.asarray(x[:n], float), np.asarray(r[:n], float)
    xc, rc = x - x.mean(), r - r.mean()
    ncc0 = float(np.sum(xc * rc) / (np.linalg.norm(xc) * np.linalg.norm(rc) + 1e-30))
    L = 2 * n; cc = np.fft.irfft(np.fft.rfft(xc, L).conj() * np.fft.rfft(rc, L), L)  # r gecikmesi: +lag => r, x'e göre geç
    cc = np.concatenate([cc[-n + 1:], cc[:n]]) / (np.linalg.norm(xc) * np.linalg.norm(rc) + 1e-30); lg = np.arange(-n + 1, n)
    k = int(np.argmax(cc));
    if 0 < k < len(cc) - 1:
        a0, a1, a2 = cc[k - 1], cc[k], cc[k + 1]; lag = (lg[k] + 0.5 * (a0 - a2) / (a0 - 2 * a1 + a2 + 1e-30)) / fs
    else:
        lag = lg[k] / fs
    fr, fx = D.peak_freq(r, fs, 0.5), D.peak_freq(x, fs, 0.5)
    t = np.arange(n) / fs; e = np.exp(-2j * np.pi * fr * t)
    ph = float(np.degrees(np.angle(np.sum(x * e) / (np.sum(r * e) + 1e-30))))
    return {"n": n, "ncc0": ncc0, "ncc_max": float(cc[k]), "lag_s": float(-lag), "rmse": float(np.sqrt(np.mean((x - r) ** 2))),
            "mae": float(np.mean(np.abs(x - r))), "peak_diff": float(np.max(np.abs(x)) - np.max(np.abs(r))), "f_test": fx, "f_ref": fr,
            "df": fx - fr, "phase": ph, "amp_dev": float((D.rms(x) / (D.rms(r) + 1e-30) - 1) * 100)}


def _kp(m, u):
    return [R.kpi("NCC (gecikmesiz)", m["ncc0"]), R.kpi("NCC (maks)", m["ncc_max"]), R.kpi("RMSE", m["rmse"], u), R.kpi("MAE", m["mae"], u),
            R.kpi("Tepe farkı", m["peak_diff"], u), R.kpi("Frekans farkı", m["df"], "Hz"), R.kpi("Faz farkı", m["phase"], "°"),
            R.kpi("Zaman kayması", m["lag_s"] * 1000, "ms"), R.kpi("Genlik sapması (RMS)", m["amp_dev"], "%")]


def _tol(x, r, tol_pct, pass_pct):
    band = tol_pct / 100 * np.max(np.abs(r)); n = min(len(x), len(r)); inside = np.abs(x[:n] - r[:n]) <= band
    frac = float(np.mean(inside) * 100)
    return band, inside, frac, frac >= pass_pct


def run(tool, p, ctx):
    if tool == "compare":
        s, s2 = ctx.signal(p), ctx.signal(p, "source2"); fs = s["fs"]; x, r = s["v"], s2["v"]
        if str(p["source"]).startswith("gen:"):
            k = int(round(p["test_shift_ms"] / 1000 * fs)); x = np.roll(p["test_gain"] * x, k)
        n = min(len(x), len(r)); x, r = x[:n], r[:n]; t = s["t"][:n]
        m = metrics(x, r, fs); band, ins, frac, ok = _tol(x, r, p["tol_pct"], p["pass_pct"])
        nper = min(512, n // 2)
        f, Px = sps.welch(x, fs=fs, nperseg=nper); _, Pr = sps.welch(r, fs=fs, nperseg=nper)
        ratio = 10 * np.log10((Px + 1e-20) / (Pr + 1e-20))
        return R.result(
            kpis=_kp(m, s["unit"]) + [R.kpi("Tolerans bandı içinde", frac, "%"), R.kpi("Karar", "GEÇTİ" if ok else "KALDI", "", "ok" if ok else "alarm")],
            charts=[R.line("Üst üste bindirme ve tolerans bandı", t, {"test": x, "referans": r, "bant üst": r + band, "bant alt": r - band}, "Zaman (s)", s["unit"]),
                    R.line("Fark (test − referans)", t, {"fark": x - r}, "Zaman (s)", s["unit"]),
                    R.line("Spektrum karşılaştırma", f, {"test dB": 10 * np.log10(Px + 1e-20), "referans dB": 10 * np.log10(Pr + 1e-20)}, "Hz", "dB"),
                    R.line("Frekans yanıtı oranı (test/ref)", f[1:], {"dB": ratio[1:]}, "Hz", "dB")],
            notes=["Gecikme > 0: test, referanstan geç. Sentetik test kazancı/kayması yalnız gen: kaynakta uygulanır."],
            simulated=s["simulated"] or s2["simulated"])
    st = ctx.store("reference_library")
    if tool == "golden":
        if not str(p["source"]).startswith("gen:"):
            raise ValueError("Altın referans için N bağımsız kayıt gerekir: sentetik kaynak seçin veya tek kaydı kütüphanede saklayın")
        runs = np.array([ctx.signal({**p, "seed": 100 + i})["v"] for i in range(int(p["runs"]))])
        mu, sg = runs.mean(0), runs.std(0, ddof=1); t = np.arange(runs.shape[1]) / runs[0].size * p["duration"]
        s0 = ctx.signal(p)
        if p["save"]:
            old = next((q for q in st.all() if q.get("name") == p["name"]), None)
            row = {"name": p["name"], "kind": "golden", "fs": s0["fs"], "v": mu, "sigma": sg}
            st.update(old["id"], row) if old else st.add(row)
        return R.result(kpis=[R.kpi("Kayıt sayısı", len(runs)), R.kpi("Ort. σ", float(sg.mean())), R.kpi("Bant yarı genişliği (ort.)", float(p["k"] * sg.mean())),
                              R.kpi("Kütüphaneye kaydedildi", "evet" if p["save"] else "hayır")],
                        charts=[R.line("Altın referans ± kσ", s0["t"], {"ortalama": mu, "üst": mu + p["k"] * sg, "alt": mu - p["k"] * sg}, "Zaman (s)", s0["unit"])],
                        simulated=True)
    rows = st.all(); a = p["action"]
    if a == "save":
        s = ctx.signal(p); old = next((q for q in rows if q.get("name") == p["name"]), None)
        row = {"name": p["name"], "kind": "waveform", "fs": s["fs"], "v": s["v"], "sigma": None}
        st.update(old["id"], row) if old else st.add(row)
        return R.result(notes=[f"'{p['name']}' kütüphaneye kaydedildi ({len(s['v'])} örnek)."], kpis=[R.kpi("Kütüphane", len(st.all()))], simulated=s["simulated"])
    if a == "delete":
        q = next((q for q in rows if q.get("name") == p["name"]), None)
        return R.result(notes=["Silindi." if q and st.delete(q["id"]) else "Kayıt bulunamadı."])
    if a == "compare":
        q = next((q for q in rows if q.get("name") == p["name"]), None)
        if not q:
            raise ValueError(f"Kütüphanede '{p['name']}' yok; önce 'Kaydet' veya 'Altın referans'")
        s = ctx.signal(p); r = np.asarray(q["v"], float)
        r = np.interp(np.linspace(0, 1, len(s["v"])), np.linspace(0, 1, len(r)), r) if len(r) != len(s["v"]) else r
        m = metrics(s["v"], r, s["fs"]); band, ins, frac, ok = _tol(s["v"], r, p["tol_pct"], p["pass_pct"])
        return R.result(kpis=_kp(m, s["unit"]) + [R.kpi("Tolerans bandı içinde", frac, "%"), R.kpi("Karar", "GEÇTİ" if ok else "KALDI", "", "ok" if ok else "alarm")],
                        charts=[R.line(f"Mevcut ↔ kayıtlı '{p['name']}'", s["t"], {"mevcut": s["v"], "kayıtlı": r}, "Zaman (s)", s["unit"])], simulated=s["simulated"])
    return R.result(kpis=[R.kpi("Kayıtlı referans", len(rows))],
                    tables=[R.table("Referans dalga şekli kütüphanesi", ["Ad", "Tür", "Örnek", "fs (Hz)", "Kayıt zamanı"],
                                    [[q["name"], q.get("kind"), len(q.get("v", [])), q.get("fs"), q.get("created")] for q in rows])],
                    notes=[] if rows else ["Kütüphane boş; 'Kaydet' veya 'Altın referans' ile doldurun."])
