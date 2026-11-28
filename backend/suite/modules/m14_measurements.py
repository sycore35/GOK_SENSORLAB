"""14 — Measurement Panel (osiloskop tarzı otomatik ölçümler)."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

MODULE = {
    "id": 14, "slug": "measurements", "name": "Measurement Panel", "tr": "Ölçüm paneli", "category": "live",
    "summary": "Vmax/Vmin/Vpp/Vavg/Vrms, frekans, periyot, görev oranı, darbe genişliği, yükselme/düşme zamanı, aşım, tepe faktörü, faz ve kanal gecikmesi.",
    "view": "osiloskop",
    "features": ["Vmax", "Vmin", "Vpp", "Vavg", "Vrms", "DC RMS", "AC RMS", "Frequency", "Period", "Duty Cycle", "Positive Pulse Width",
                 "Negative Pulse Width", "Rise Time", "Fall Time", "Overshoot", "Undershoot", "Peak Detection", "Crest Factor",
                 "Signal Offset", "Phase", "Channel-to-Channel Delay", "Measurement Statistics", "Measurement History"],
    "tools": [
        {"id": "measure", "title": "Otomatik ölçümler",
         "params": [P.source(default="gen:square"), *P.gen(), P.num("peak_prom", "Tepe belirginliği (oran)", 0.3, 0.01, 1)]},
        {"id": "phase", "title": "Faz ve kanallar arası gecikme",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci kanal", "gen:sine"), *P.gen(), P.num("delay_ms", "Sentetik gecikme", 2.0, -100, 100, "ms")]},
        {"id": "stats", "title": "Ölçüm istatistikleri ve geçmişi", "mutates": True,
         "params": [P.source(default="gen:sine"), *P.gen(), P.int("segments", "Pencere sayısı", 10, 2, 100), P.bool("save", "Geçmişe kaydet", False)]},
    ],
}


def _crossings(v, level, t):
    i = np.flatnonzero((v[:-1] < level) & (v[1:] >= level)); j = np.flatnonzero((v[:-1] >= level) & (v[1:] < level))
    fr = lambda k: t[k] + (level - v[k]) / (v[k + 1] - v[k]) * (t[k + 1] - t[k])
    return np.array([fr(k) for k in i]), np.array([fr(k) for k in j])


def _edge_time(t, v, lo, hi, rising):
    """10-90 % geçiş zamanlarının ortalaması."""
    times = []
    mid = (lo + hi) / 2; r_up, r_dn = _crossings(v, mid, t)
    starts = r_up if rising else r_dn
    for t0 in starts[:20]:
        k = int(np.searchsorted(t, t0)); a = max(0, k - 40); b = min(len(v), k + 40)
        tt, vv = t[a:b], v[a:b]
        l1, l2 = lo + 0.1 * (hi - lo), lo + 0.9 * (hi - lo)
        if rising:
            c1 = _crossings(vv, l1, tt)[0]; c2 = _crossings(vv, l2, tt)[0]
        else:
            c1 = _crossings(vv, l2, tt)[1]; c2 = _crossings(vv, l1, tt)[1]
        if len(c1) and len(c2):
            d = c2[0] - c1[0]
            if d > 0:
                times.append(d)
    return float(np.mean(times)) if times else None


def measure(t, v, fs, prom=0.3):
    v = np.asarray(v, float); vmax, vmin = float(v.max()), float(v.min()); mid = (vmax + vmin) / 2
    mean = float(v.mean()); rms = float(np.sqrt(np.mean(v ** 2))); ac = float(np.sqrt(np.mean((v - mean) ** 2)))
    up, dn = _crossings(v, mid, t)
    f = per = duty = wp = wn = None
    if len(up) >= 2:
        per = float(np.mean(np.diff(up))); f = 1 / per
        hi_t, lo_t = [], []
        for u in up[:-1]:
            d = dn[dn > u]
            if len(d) and d[0] < up[up > u][0]:
                hi_t.append(d[0] - u); lo_t.append(up[up > u][0] - d[0])
        if hi_t:
            wp, wn = float(np.mean(hi_t)), float(np.mean(lo_t)); duty = wp / (wp + wn) * 100
    top = float(np.median(v[v > mid])) if np.any(v > mid) else vmax; base = float(np.median(v[v <= mid])) if np.any(v <= mid) else vmin
    amp = top - base
    ov = (vmax - top) / amp * 100 if amp > 0 else None; un = (base - vmin) / amp * 100 if amp > 0 else None
    rise = _edge_time(t, v, base, top, True) if amp > 0 else None; fall = _edge_time(t, v, base, top, False) if amp > 0 else None
    pk, _ = sps.find_peaks(v, prominence=prom * (vmax - vmin))
    peak = float(np.max(np.abs(v)))
    return {"vmax": vmax, "vmin": vmin, "vpp": vmax - vmin, "vavg": mean, "vrms": rms, "dc_rms": abs(mean), "ac_rms": ac, "freq": f, "period": per, "duty": duty,
            "wpos": wp, "wneg": wn, "rise": rise, "fall": fall, "over": ov, "under": un, "peaks": pk, "crest": peak / rms if rms else None, "offset": mean}


def delay_phase(a, b, fs, f):
    a = a - a.mean(); b = b - b.mean(); n = len(a)
    xc = sps.correlate(b, a, "full", method="fft"); k = int(np.argmax(xc))
    if 0 < k < len(xc) - 1:                       # parabolik interpolasyon
        y0, y1, y2 = xc[k - 1], xc[k], xc[k + 1]; den = y0 - 2 * y1 + y2; k = k + (0.5 * (y0 - y2) / den if den else 0)
    lag = (k - (n - 1)) / fs
    ph = ((-lag * f * 360 + 180) % 360) - 180 if f else None
    return lag, ph


def run(tool, p, ctx):
    if tool == "measure":
        s = ctx.signal(p); m = measure(s["t"], s["v"], s["fs"], p["peak_prom"]); u = s["unit"]
        rows = [["Vmax", m["vmax"], u], ["Vmin", m["vmin"], u], ["Vpp", m["vpp"], u], ["Vavg", m["vavg"], u], ["Vrms", m["vrms"], u], ["DC RMS", m["dc_rms"], u],
                ["AC RMS", m["ac_rms"], u], ["Frequency", m["freq"], "Hz"], ["Period", m["period"], "s"], ["Duty Cycle", m["duty"], "%"],
                ["Positive Pulse Width", m["wpos"], "s"], ["Negative Pulse Width", m["wneg"], "s"], ["Rise Time (10-90%)", m["rise"], "s"], ["Fall Time (90-10%)", m["fall"], "s"],
                ["Overshoot", m["over"], "%"], ["Undershoot", m["under"], "%"], ["Peak count", len(m["peaks"]), ""], ["Crest Factor", m["crest"], ""], ["Signal Offset", m["offset"], u]]
        pk = m["peaks"][:12]
        return R.result(kpis=[R.kpi("Vpp", m["vpp"], u), R.kpi("Vrms", m["vrms"], u), R.kpi("Frekans", m["freq"], "Hz"), R.kpi("Görev oranı", m["duty"], "%"), R.kpi("Tepe faktörü", m["crest"])],
                        charts=[R.line("Sinyal", s["t"], {s["name"]: s["v"]}, "t (s)", u)],
                        tables=[R.table("Ölçümler", ["Ölçüm", "Değer", "Birim"], rows), R.table("Tepe noktaları", ["#", "t (s)", "Değer"], [[i + 1, float(s["t"][k]), float(s["v"][k])] for i, k in enumerate(pk)])],
                        notes=["Frekans/periyot orta seviyeli yükselen kesişimlerden; durum seviyeleri üst/alt yarının medyanından (aşım/yükselme için)."], simulated=s["simulated"])
    if tool == "phase":
        a = ctx.signal(p)
        if p["source2"] == p["source"] and a["simulated"]:
            from backend.suite import signals
            t, v, _ = signals.generate(str(p["source"]).replace("gen:", ""), {**{k: p.get(k) for k in ("freq", "amp", "noise", "duration", "fs")}, "seed": 2})
            b = {**a, "v": np.interp(a["t"] - p["delay_ms"] * 1e-3, a["t"], v)}
        else:
            b = ctx.signal(p, "source2")
        n = min(len(a["v"]), len(b["v"])); m = measure(a["t"][:n], a["v"][:n], a["fs"])
        f = m["freq"] or float(p["freq"]); lag, ph = delay_phase(a["v"][:n], b["v"][:n], a["fs"], f)
        return R.result(kpis=[R.kpi("Frekans", f, "Hz"), R.kpi("Kanallar arası gecikme", lag * 1e3, "ms"), R.kpi("Faz farkı", ph, "°")],
                        charts=[R.line("Kanallar", a["t"][:n], {"CH1": a["v"][:n], "CH2": b["v"][:n]}, "t (s)", "")],
                        notes=["Gecikme çapraz ilintiden (parabolik alt-örnek), faz = −360·f·gecikme. Pozitif gecikme CH2'nin CH1'den sonra olduğunu gösterir."],
                        simulated=a["simulated"] or b["simulated"])
    if tool == "stats":
        s = ctx.signal(p); k = int(p["segments"]); n = len(s["v"]) // k
        if n < 16:
            raise ValueError("Pencere başına örnek çok az (süreyi artırın veya pencere sayısını düşürün).")
        keys = ["vpp", "vrms", "vavg", "freq"]; hist = {x: [] for x in keys}
        for i in range(k):
            m = measure(s["t"][i * n:(i + 1) * n], s["v"][i * n:(i + 1) * n], s["fs"])
            for x in keys:
                hist[x].append(np.nan if m[x] is None else m[x])
        rows = [[x, float(np.nanmean(h)), float(np.nanstd(h)), float(np.nanmin(h)), float(np.nanmax(h))] for x, h in hist.items()]
        if p["save"]:
            ctx.store("measure_history").add({"kaynak": str(p["source"]), "özet": {r[0]: r[1] for r in rows}})
        return R.result(kpis=[R.kpi("Pencere", k), R.kpi("Vrms ortalama", rows[1][1], s["unit"]), R.kpi("Vrms σ", rows[1][2], s["unit"])],
                        charts=[R.line("Ölçüm geçmişi", np.arange(1, k + 1), {x: h for x, h in hist.items() if x != "freq"}, "pencere", s["unit"]),
                                R.line("Frekans geçmişi", np.arange(1, k + 1), {"Hz": hist["freq"]}, "pencere", "Hz")],
                        tables=[R.table("İstatistik", ["Ölçüm", "Ortalama", "σ", "Min", "Maks"], rows),
                                R.table("Kayıtlı geçmiş", ["Zaman", "Kaynak"], [[r["created"], r["kaynak"]] for r in ctx.store("measure_history").all()[-10:]])],
                        simulated=s["simulated"])
    raise KeyError(tool)
