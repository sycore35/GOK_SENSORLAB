"""59 — Multi-Experiment Comparison."""
import numpy as np
from scipy import signal as sps, stats as sst

from backend.lab import experiments
from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, html_table, peak_freq, rms, svg_line, tool, write_html


def metrics(v, fs):
    v = np.asarray(v, float); return {"rms": rms(v - v.mean()), "peak": float(np.max(np.abs(v))), "mean": float(v.mean()), "std": float(v.std(ddof=1)), "freq": peak_freq(v, fs)}


def pair(ctx, p):
    a = ctx.signal(p); b = ctx.signal({**p, "freq": p["freq"] * p["f_ratio"], "amp": p["amp"] * p["a_ratio"], "seed": 2, "phase": p["phase_b"]}, "source2")
    n = min(len(a["v"]), len(b["v"])); return a, b, a["v"][:n], b["v"][:n], a["fs"]


TWO = [P.source(default="gen:sine"), P.source("source2", "İkinci kaynak", "gen:sine"), *G(freq=50, amp=1, noise=0.02, fs=2000, duration=2),
       P.num("f_ratio", "B frekans oranı (sentetik)", 1.02, 0.1, 10), P.num("a_ratio", "B genlik oranı", 1.1, 0.01, 100), P.num("phase_b", "B faz", 30, -180, 180, "°")]

MODULE = {
    "id": 59, "slug": "comparison", "name": "Multi-Experiment Comparison", "tr": "Çoklu deney karşılaştırma", "category": "data",
    "summary": "İki sinyal/deney/oturum arası bindirme, FFT/PSD, RMS/tepe, istatistik testi, frekans-faz kayması, zaman hizalama, tekrarlanabilirlik.",
    "features": feats(
        "Experiment-to-Experiment Comparison; Session-to-Session Comparison; Sensor-to-Sensor Comparison; Before/After Comparison; "
        "Waveform Overlay; FFT Comparison; PSD Comparison; RMS Comparison; Peak Comparison; Statistical Comparison; Frequency Shift; "
        "Phase Shift; Time Alignment; Correlation Comparison; Repeatability Assessment; Reproducibility Assessment; Comparison Reports"),
    "tools": [
        tool("compare", "A↔B: bindirme · FFT · PSD · RMS · tepe · istatistik · kayma · hizalama", TWO),
        tool("before_after", "Önce/sonra değişim analizi", [P.source(default="gen:sine"), *G(freq=50, amp=1, noise=0.02, fs=2000, duration=2),
                                                            P.num("change_pct", "Sentetik 'sonra' genlik değişimi", -15, -90, 500, "%")]),
        tool("experiments", "Kayıtlı deneyleri karşılaştır", [P.text("a", "Deney A (boşsa ilk)", ""), P.text("b", "Deney B (boşsa ikinci)", ""), P.text("channel", "Kanal (boşsa ilk ortak)", "")]),
        tool("repeat", "Tekrarlanabilirlik ve yeniden üretilebilirlik (ISO 5725)", [P.int("runs", "Operatör başına tekrar", 5, 2, 30), P.int("groups", "Operatör/grup", 3, 2, 10), P.num("noise", "Gürültü σ", 0.02, 0, 10),
                                                                        P.num("group_bias", "Grup sapması", 0.01, 0, 10)]),
        tool("report", "Karşılaştırma raporu (HTML)", TWO, mutates=True),
    ],
}


def _cmp(a, b, fs):
    ma, mb = metrics(a, fs), metrics(b, fs); n = len(a)
    f, pa = sps.welch(a, fs, nperseg=min(512, n)); _, pb = sps.welch(b, fs, nperseg=min(512, n)); xc = sps.correlate(a - a.mean(), b - b.mean(), "full"); lag = (int(np.argmax(xc)) - (n - 1)) / fs
    k = int(round(ma["freq"] * n / fs)); ph = float(np.degrees(np.angle(np.fft.rfft(b)[k] / np.fft.rfft(a)[k])))
    t_p = float(sst.ttest_ind(a, b, equal_var=False).pvalue); ks = float(sst.ks_2samp(a, b).pvalue)
    return ma, mb, f, pa, pb, lag, ph, t_p, ks, float(np.corrcoef(a, b)[0, 1])


def run(tool_id, p, ctx):
    if tool_id in ("compare", "report"):
        sa, sb, a, b, fs = pair(ctx, p); ma, mb, f, pa, pb, lag, ph, tp, ks, r = _cmp(a, b, fs); t = sa["t"][:len(a)]
        rows = [[k, ma[k], mb[k], mb[k] - ma[k], (mb[k] - ma[k]) / ma[k] * 100 if ma[k] else None] for k in ma]
        if tool_id == "report":
            body = html_table(["Metrik", "A", "B", "Fark", "%"], [[x[0]] + [f"{v:.5g}" if v is not None else "-" for v in x[1:]] for x in rows]) + svg_line(t, {"A": a, "B": b}, "Bindirme") \
                   + svg_line(f, {"A": 10 * np.log10(pa + 1e-30), "B": 10 * np.log10(pb + 1e-30)}, "PSD (dB)") + f"<p>Frekans kayması: {mb['freq'] - ma['freq']:.3f} Hz, faz: {ph:.1f}°, gecikme: {lag * 1000:.2f} ms, Welch t p={tp:.3g}</p>"
            path = write_html("reports", "comparison_report", "Karşılaştırma Raporu", body)
            return R.result(kpis=[R.kpi("Rapor", path.name)], data={"path": str(path)}, notes=[f"Yazıldı: {path}"], simulated=True)
        return R.result(kpis=[R.kpi("Frekans kayması", mb["freq"] - ma["freq"], "Hz"), R.kpi("Faz kayması (B−A)", ph, "°"), R.kpi("Zaman hizalama gecikmesi", lag * 1000, "ms"), R.kpi("RMS oranı B/A", mb["rms"] / ma["rms"]),
                              R.kpi("Korelasyon", r), R.kpi("Welch t-testi p", tp, "", "warn" if tp < 0.05 else "ok"), R.kpi("KS testi p", ks)],
                        charts=[R.line("Dalga biçimi bindirme", t, {"A": a, "B": b}, "t (s)"), R.line("PSD karşılaştırma", f, {"A": 10 * np.log10(pa + 1e-30), "B": 10 * np.log10(pb + 1e-30)}, "Hz", "dB/Hz")],
                        tables=[R.table("Metrikler", ["Metrik", "A", "B", "Fark", "%"], rows)], data={"df": mb["freq"] - ma["freq"], "phase": ph, "lag": lag, "rms_a": ma["rms"], "rms_b": mb["rms"], "corr": r}, simulated=sa["simulated"] and True)
    if tool_id == "before_after":
        s = ctx.signal(p); a = s["v"]; b = ctx.signal({**p, "amp": p["amp"] * (1 + p["change_pct"] / 100), "seed": 5})["v"]; ma, mb = metrics(a, s["fs"]), metrics(b, s["fs"])
        return R.result(kpis=[R.kpi("RMS değişimi", (mb["rms"] / ma["rms"] - 1) * 100, "%"), R.kpi("Tepe değişimi", (mb["peak"] / ma["peak"] - 1) * 100, "%")], data={"rms_change_pct": (mb["rms"] / ma["rms"] - 1) * 100},
                        tables=[R.table("Önce / sonra", ["Metrik", "Önce", "Sonra"], [[k, ma[k], mb[k]] for k in ma])], simulated=True)
    if tool_id == "experiments":
        lst = experiments.list_experiments()
        if len(lst) < 2:
            return R.result(notes=[f"Karşılaştırma için en az 2 kayıtlı deney gerekir (mevcut: {len(lst)}). 'Deneyler' modülünden kaydedin."], data={"n": len(lst)})
        ia = p["a"] or lst[0]["id"]; ib = p["b"] or lst[1]["id"]; ca, da, _ = experiments.load_experiment(ia); cb, db, _ = experiments.load_experiment(ib)
        ch = p["channel"] or next((c for c in da if c in db), None)
        if ch is None or ch not in da or ch not in db:
            raise ValueError("Ortak kanal bulunamadı.")
        (ta, va), (tb, vb) = da[ch], db[ch]; fsa = 1 / np.median(np.diff(ta)); n = min(len(va), len(vb)); ma, mb, f, pa, pb, lag, ph, tp, ks, r = _cmp(va[:n], vb[:n], fsa)
        return R.result(kpis=[R.kpi("Kanal", ch), R.kpi("RMS A / B", f"{ma['rms']:.4g} / {mb['rms']:.4g}"), R.kpi("Frekans kayması", mb["freq"] - ma["freq"], "Hz"), R.kpi("Korelasyon", r)],
                        charts=[R.line("Deney bindirme", np.arange(n) / fsa, {ia[:15]: va[:n], ib[:15]: vb[:n]}, "t (s)")], data={"rms_a": ma["rms"], "rms_b": mb["rms"]})
    if tool_id == "repeat":
        g, n = int(p["groups"]), int(p["runs"]); rng = np.random.default_rng(4); x = np.array([[1 + p["group_bias"] * (i - (g - 1) / 2) + rng.normal(0, p["noise"]) for _ in range(n)] for i in range(g)])
        sr2 = float(x.var(axis=1, ddof=1).mean()); sb2 = max(float(x.mean(axis=1).var(ddof=1)) - sr2 / n, 0.0); sR = float(np.sqrt(sr2 + sb2))
        return R.result(kpis=[R.kpi("s_r (tekrarlanabilirlik)", float(np.sqrt(sr2))), R.kpi("s_L (gruplar arası)", float(np.sqrt(sb2))), R.kpi("s_R (yeniden üretilebilirlik)", sR),
                              R.kpi("Tekrarlanabilirlik sınırı r=2.8·s_r", 2.8 * float(np.sqrt(sr2))), R.kpi("Yeniden üretilebilirlik sınırı R=2.8·s_R", 2.8 * sR)],
                        data={"sr": float(np.sqrt(sr2)), "sR": sR}, simulated=True, notes=["ISO 5725-2 bileşenleri; dengeli tek yönlü ANOVA tahmini."])
    raise KeyError(tool_id)
