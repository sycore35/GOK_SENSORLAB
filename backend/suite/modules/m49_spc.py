"""49 — Statistical Process Control."""
import math

import numpy as np
from scipy import stats as sst

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, nums, theil, tool

N = list(range(2, 11))
A2 = dict(zip(N, [1.880, 1.023, 0.729, 0.577, 0.483, 0.419, 0.373, 0.337, 0.308]))
D3 = dict(zip(N, [0, 0, 0, 0, 0, 0.076, 0.136, 0.184, 0.223]))
D4 = dict(zip(N, [3.267, 2.574, 2.282, 2.114, 2.004, 1.924, 1.864, 1.816, 1.777]))
D2 = dict(zip(N, [1.128, 1.693, 2.059, 2.326, 2.534, 2.704, 2.847, 2.970, 3.078]))
A3 = dict(zip(N, [2.659, 1.954, 1.628, 1.427, 1.287, 1.182, 1.099, 1.032, 0.975]))
B3 = dict(zip(N, [0, 0, 0, 0, 0.030, 0.118, 0.185, 0.239, 0.284]))
B4 = dict(zip(N, [3.267, 2.568, 2.266, 2.089, 1.970, 1.882, 1.815, 1.761, 1.716]))
C4 = dict(zip(N, [0.7979, 0.8862, 0.9213, 0.9400, 0.9515, 0.9594, 0.9650, 0.9693, 0.9727]))


def we_rules(x, cl, sigma):
    """Western Electric kuralları -> {kural: [indeksler]} (sigma: tek nokta sigma'sı, değişken olabilir)."""
    x = np.asarray(x, float); sg = np.broadcast_to(np.asarray(sigma, float), x.shape); z = (x - cl) / np.where(sg == 0, 1, sg)
    out = {"WE1 (3σ dışı)": [int(i) for i in np.where(np.abs(z) > 3)[0]], "WE2 (3'ten 2 > 2σ)": [], "WE3 (5'ten 4 > 1σ)": [], "WE4 (8 ardışık aynı yan)": []}
    for i in range(len(z)):
        for s in (1, -1):
            if i >= 2 and sum(s * z[j] > 2 for j in range(i - 2, i + 1)) >= 2 and s * z[i] > 2:
                out["WE2 (3'ten 2 > 2σ)"].append(i)
            if i >= 4 and sum(s * z[j] > 1 for j in range(i - 4, i + 1)) >= 4 and s * z[i] > 1:
                out["WE3 (5'ten 4 > 1σ)"].append(i)
            if i >= 7 and all(s * z[j] > 0 for j in range(i - 7, i + 1)):
                out["WE4 (8 ardışık aynı yan)"].append(i)
    return {k: sorted(set(v)) for k, v in out.items()}


def data_of(p, ctx):
    txt = str(p.get("data", "")).strip()
    if txt:
        return np.array(nums(txt)), False
    s = ctx.signal(p)
    return s["v"], s["simulated"]


def subgroups(x, n):
    k = len(x) // n
    if k < 3:
        raise ValueError("En az 3 alt grup için yeterli veri yok.")
    return np.asarray(x[:k * n]).reshape(k, n)


def _viol_table(v):
    return R.table("Western Electric ihlalleri", ["Kural", "Nokta sayısı", "İndeksler"], [[k, len(i), str(i[:15])] for k, i in v.items()])


DATA = P.text("data", "Veri (boşsa kaynak sinyal)", "")

MODULE = {
    "id": 49, "slug": "spc", "name": "Statistical Process Control", "tr": "İstatistiksel proses kontrolü", "category": "metrology",
    "summary": "X̄-R/S, I-MR, C/P/U/NP kontrol kartları, Western Electric kuralları, Cp/Cpk/Pp/Ppk ve parti karşılaştırma.",
    "features": feats(
        "X-bar Chart; R Chart; S Chart; Individuals Chart; Moving Range; C Chart; P Chart; U Chart; Control Limits; "
        "Process Capability; Cp; Cpk; Pp; Ppk; Process Drift; Batch Comparison; Statistical Quality Trends"),
    "tools": [
        tool("variables", "X̄–R ve X̄–S kartları",
             [P.source(default="gen:dc"), *G(amp=10, noise=0.5, fs=100, duration=5), DATA, P.int("n", "Alt grup büyüklüğü", 5, 2, 10),
              P.sel("chart", "Kart", [("r", "X̄–R"), ("s", "X̄–S")], "r")]),
        tool("individuals", "I–MR kartı · EWMA ile sürüklenme",
             [P.source(default="gen:dc"), *G(amp=10, noise=0.5, fs=50, duration=2), DATA, P.num("lam", "EWMA λ", 0.2, 0.01, 1), P.num("L", "EWMA L", 3.0, 1, 5)]),
        tool("attributes", "C · P · U · NP kartları",
             [P.sel("chart", "Kart", [("c", "C (kusur sayısı)"), ("u", "U (birim başına kusur)"), ("p", "P (hatalı oranı)"), ("np", "NP (hatalı sayısı)")], "p"),
              P.text("counts", "Satırlar: sayım, örnek büyüklüğü", "4,100\n6,100\n3,100\n5,100\n9,100\n2,100\n5,100\n4,100\n19,100\n3,100", True)]),
        tool("capability", "Süreç yeteneği Cp · Cpk · Pp · Ppk",
             [P.source(default="gen:dc"), *G(amp=10, noise=0.5, fs=100, duration=5), DATA, P.num("lsl", "Alt spesifikasyon (LSL)", 8.5, -1e9, 1e9),
              P.num("usl", "Üst spesifikasyon (USL)", 11.5, -1e9, 1e9), P.int("n", "Alt grup büyüklüğü", 5, 2, 10)]),
        tool("batches", "Parti karşılaştırma · kalite trendi",
             [P.text("batches", "Her satır: ad: değerler", "A: 10.1 10.0 9.9 10.2 10.0\nB: 10.3 10.4 10.2 10.5 10.3\nC: 9.9 10.0 10.1 9.8 10.0", True),
              P.num("lsl", "LSL", 9.0, -1e9, 1e9), P.num("usl", "USL", 11.0, -1e9, 1e9)]),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "variables":
        x, sim = data_of(p, ctx); n = int(p["n"]); g = subgroups(x, n); xb = g.mean(1); rr = np.ptp(g, axis=1); ss = g.std(axis=1, ddof=1)
        xbb = float(xb.mean())
        if p["chart"] == "r":
            rb = float(rr.mean()); lim = (xbb - A2[n] * rb, xbb + A2[n] * rb); sdl, sdu = D3[n] * rb, D4[n] * rb; sig = A2[n] * rb / 3; spread, sb, nm = rr, rb, "R"
        else:
            sb = float(ss.mean()); lim = (xbb - A3[n] * sb, xbb + A3[n] * sb); sdl, sdu = B3[n] * sb, B4[n] * sb; sig = A3[n] * sb / 3; spread, nm = ss, "S"
        v = we_rules(xb, xbb, sig); k = np.arange(1, len(xb) + 1)
        out = int(((xb < lim[0]) | (xb > lim[1])).sum())
        return R.result(kpis=[R.kpi("X̄̄ (merkez)", xbb), R.kpi("UCL / LCL (X̄)", f"{lim[1]:.4f} / {lim[0]:.4f}"), R.kpi(f"{nm} merkez", sb),
                              R.kpi(f"UCL/LCL ({nm})", f"{sdu:.4f} / {sdl:.4f}"), R.kpi("Limit dışı X̄", out, "", "alarm" if out else "ok"),
                              R.kpi("Alt grup sayısı", len(xb))],
                        charts=[R.line("X̄ kartı", k, {"X̄": xb, "UCL": np.full(len(k), lim[1]), "CL": np.full(len(k), xbb), "LCL": np.full(len(k), lim[0])}, "Alt grup"),
                                R.line(f"{nm} kartı", k, {nm: spread, "UCL": np.full(len(k), sdu), "LCL": np.full(len(k), sdl)}, "Alt grup")],
                        tables=[_viol_table(v)], data={"xbb": xbb, "lcl": lim[0], "ucl": lim[1], "spread": sb, "out": out, "we": {a: len(b) for a, b in v.items()}},
                        simulated=sim, notes=["Sabitler tablosu n=2…10 (A2, A3, D3, D4, B3, B4)."])
    if tool_id == "individuals":
        x, sim = data_of(p, ctx); mr = np.abs(np.diff(x)); mrb = float(mr.mean()); cl = float(x.mean())
        ucl, lcl = cl + 2.66 * mrb, cl - 2.66 * mrb; sig = mrb / D2[2]
        lam = p["lam"]; z = np.zeros(len(x)); z[0] = cl
        for i in range(1, len(x)):
            z[i] = lam * x[i] + (1 - lam) * z[i - 1]
        iw = np.arange(1, len(x) + 1); w = p["L"] * sig * np.sqrt(lam / (2 - lam) * (1 - (1 - lam) ** (2 * iw)))
        drift = np.where(np.abs(z - cl) > w)[0]; v = we_rules(x, cl, sig); k = np.arange(1, len(x) + 1)
        return R.result(kpis=[R.kpi("Merkez", cl), R.kpi("UCL / LCL", f"{ucl:.4f} / {lcl:.4f}"), R.kpi("MR̄", mrb), R.kpi("MR UCL (3.267·MR̄)", 3.267 * mrb),
                              R.kpi("EWMA sürüklenme noktası", int(len(drift)), "", "alarm" if len(drift) else "ok"), R.kpi("σ (MR̄/1.128)", sig)],
                        charts=[R.line("Bireysel değerler (I)", k, {"x": x, "UCL": np.full(len(k), ucl), "LCL": np.full(len(k), lcl), "CL": np.full(len(k), cl)}, "Gözlem"),
                                R.line("Hareketli aralık (MR)", k[1:], {"MR": mr, "UCL": np.full(len(k) - 1, 3.267 * mrb)}, "Gözlem"),
                                R.line("EWMA", k, {"z": z, "üst": cl + w, "alt": cl - w}, "Gözlem")],
                        tables=[_viol_table(v)], data={"cl": cl, "ucl": ucl, "lcl": lcl, "sigma": sig, "drift_pts": int(len(drift))}, simulated=sim)
    if tool_id == "attributes":
        rows = [nums(l) for l in p["counts"].splitlines() if l.strip()]
        d = np.array([r[0] for r in rows]); n = np.array([r[1] if len(r) > 1 else 1 for r in rows]); ch = p["chart"]
        if ch == "c":
            cb = d.mean(); cl = np.full(len(d), cb); half = 3 * math.sqrt(cb); ucl = cl + half; lcl = np.clip(cl - half, 0, None); y = d
        elif ch == "np":
            nb = n.mean(); pb = d.sum() / n.sum(); cl = np.full(len(d), nb * pb); half = 3 * math.sqrt(nb * pb * (1 - pb)); ucl = cl + half; lcl = np.clip(cl - half, 0, None); y = d
        elif ch == "p":
            pb = d.sum() / n.sum(); cl = np.full(len(d), pb); half = 3 * np.sqrt(pb * (1 - pb) / n); ucl = np.clip(cl + half, 0, 1); lcl = np.clip(cl - half, 0, None); y = d / n
        else:
            ub = d.sum() / n.sum(); cl = np.full(len(d), ub); half = 3 * np.sqrt(ub / n); ucl = cl + half; lcl = np.clip(cl - half, 0, None); y = d / n
        out = np.where((y > ucl) | (y < lcl))[0]; k = np.arange(1, len(d) + 1)
        return R.result(kpis=[R.kpi("Merkez çizgi", float(cl.mean())), R.kpi("Ort. UCL", float(ucl.mean())), R.kpi("Limit dışı", int(len(out)), "", "alarm" if len(out) else "ok")],
                        charts=[R.line(f"{ch.upper()} kartı", k, {"değer": y, "UCL": ucl, "CL": cl, "LCL": lcl}, "Örnek")],
                        data={"cl": float(cl.mean()), "ucl": float(ucl.mean()), "out": [int(i) for i in out]})
    if tool_id == "capability":
        x, sim = data_of(p, ctx); lsl, usl = p["lsl"], p["usl"]
        if usl <= lsl:
            raise ValueError("USL, LSL'den büyük olmalı.")
        n = int(p["n"]); g = subgroups(x, n); sw = float(np.ptp(g, axis=1).mean() / D2[n]); so = float(x.std(ddof=1)); m = float(x.mean())
        cp = (usl - lsl) / (6 * sw); cpk = min(usl - m, m - lsl) / (3 * sw); pp = (usl - lsl) / (6 * so); ppk = min(usl - m, m - lsl) / (3 * so)
        ppm = (sst.norm.cdf(lsl, m, so) + sst.norm.sf(usl, m, so)) * 1e6
        sl = 3 * ppk + 1.5
        return R.result(kpis=[R.kpi("Cp", cp), R.kpi("Cpk", cpk, "", "ok" if cpk >= 1.33 else "warn" if cpk >= 1 else "alarm"), R.kpi("Pp", pp),
                              R.kpi("Ppk", ppk, "", "ok" if ppk >= 1.33 else "warn" if ppk >= 1 else "alarm"), R.kpi("Beklenen hatalı", ppm, "ppm"),
                              R.kpi("σ içi / toplam", f"{sw:.4f} / {so:.4f}")],
                        charts=[R.bar("Dağılım", [f"{a:.2f}" for a in np.histogram(x, 20)[1][:-1]], np.histogram(x, 20)[0])],
                        data={"cp": cp, "cpk": cpk, "pp": pp, "ppk": ppk, "ppm": ppm, "mean": m}, simulated=sim,
                        notes=["σ(içi) = R̄/d2 (alt grup), σ(toplam) = örnek std. Normal dağılım varsayımı."])
    if tool_id == "batches":
        names, groups = [], []
        for line in p["batches"].splitlines():
            if ":" in line:
                a, b = line.split(":", 1); names.append(a.strip()); groups.append(np.array(nums(b)))
        if len(groups) < 2:
            raise ValueError("En az iki parti girin.")
        f, pv = sst.f_oneway(*groups); m = [g.mean() for g in groups]; s = [g.std(ddof=1) for g in groups]
        cpk = [min(p["usl"] - a, a - p["lsl"]) / (3 * b) for a, b in zip(m, s)]; tr = theil(np.arange(len(m)), m) if len(m) >= 3 else {"slope": 0.0}
        return R.result(kpis=[R.kpi("ANOVA F", float(f)), R.kpi("p", float(pv), "", "alarm" if pv < 0.05 else "ok"), R.kpi("Parti ortalama trendi", float(tr["slope"]), "/parti")],
                        charts=[R.bar("Parti ortalamaları", names, m)],
                        tables=[R.table("Partiler", ["Parti", "n", "Ort", "s", "Cpk"], [[names[i], len(groups[i]), float(m[i]), float(s[i]), float(cpk[i])] for i in range(len(groups))])],
                        data={"p": float(pv), "f": float(f)}, notes=["p<0,05: partiler arası ortalama farkı anlamlı."])
    raise KeyError(tool_id)
