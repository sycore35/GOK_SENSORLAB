"""47 — Measurement Uncertainty Analyzer (GUM / NIST TN 1297 / GUM-S1)."""
import math

import numpy as np
from scipy import stats as sst

from backend.suite.contract import P, R
from backend.suite.modules._common3 import feats, html_table, nums, safe_expr, tool, write_html

DIV = {"normal": 1.0, "rect": math.sqrt(3), "tri": math.sqrt(6), "u": math.sqrt(2), "normal_k2": 2.0, "normal_k3": 3.0}
BUDGET = ("# ad, dağılım, değer, c (duyarlılık), serbestlik\n"
          "tekrarlanabilirlik, normal, 0.012, 1, 9\n"
          "referans (sertifika k=2), normal_k2, 0.020, 1, 50\n"
          "çözünürlük ±0.005, rect, 0.005, 1, inf\n"
          "sıcaklık etkisi, tri, 0.010, 1, inf")
INPUTS = "V, 10.000, 0.010\nI, 2.000, 0.004"


def rnd_u(U, y):
    """U'yu 2 anlamlı basamağa, sonucu aynı ondalığa yuvarla."""
    if U <= 0 or not math.isfinite(U):
        return y, U, 6
    dec = max(0, 1 - int(math.floor(math.log10(U))))
    return round(y, dec), round(U, dec), dec


def parse_budget(text):
    items = []
    for line in str(text).splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        f = [x.strip() for x in line.split(",")]
        if len(f) < 3:
            raise ValueError(f"Bütçe satırı hatalı: {line}")
        d = f[1].lower()
        if d not in DIV:
            raise ValueError(f"Bilinmeyen dağılım '{d}' (normal, rect, tri, u, normal_k2, normal_k3).")
        val = float(f[2]); c = float(f[3]) if len(f) > 3 and f[3] else 1.0
        nu = math.inf if len(f) < 5 or f[4].lower() in ("inf", "") else float(f[4])
        items.append({"name": f[0], "dist": d, "u": abs(val) / DIV[d], "c": c, "nu": nu})
    if not items:
        raise ValueError("Bütçe boş.")
    return items


def combine(items, coverage):
    ci = np.array([abs(i["c"]) * i["u"] for i in items]); uc = float(np.sqrt(np.sum(ci ** 2)))
    if uc == 0:
        raise ValueError("Birleşik belirsizlik sıfır.")
    den = sum((c ** 4) / i["nu"] for c, i in zip(ci, items) if math.isfinite(i["nu"]))
    nu_eff = math.inf if den == 0 else uc ** 4 / den            # Welch–Satterthwaite
    k = float(sst.norm.ppf((1 + coverage) / 2)) if math.isinf(nu_eff) else float(sst.t.ppf((1 + coverage) / 2, nu_eff))
    return ci, uc, nu_eff, k


def parse_inputs(text, with_dist=False):
    out = []
    for line in str(text).splitlines():
        f = [x.strip() for x in line.split(",")]
        if len(f) < 3 or not f[0] or f[0].startswith("#"):
            continue
        out.append({"name": f[0], "x": float(f[1]), "u": float(f[2]), "dist": (f[3].lower() if len(f) > 3 else "normal")})
    if not out:
        raise ValueError("Girdi büyüklüğü yok (ad, değer, u).")
    return out


def sens(f, ins):
    """Merkezî sayısal türev duyarlılık katsayıları."""
    vals = {i["name"]: i["x"] for i in ins}; c = []
    for i in ins:
        h = 1e-6 * max(abs(i["x"]), 1.0)
        a = dict(vals); b = dict(vals); a[i["name"]] += h; b[i["name"]] -= h
        c.append(float((f(**a) - f(**b)) / (2 * h)))
    return vals, c


MODULE = {
    "id": 47, "slug": "uncertainty", "name": "Measurement Uncertainty Analyzer", "tr": "Ölçüm belirsizliği analizörü",
    "category": "metrology",
    "summary": "GUM belirsizlik bütçesi, Welch–Satterthwaite, sayısal duyarlılık katsayıları, GUM-S1 Monte Carlo ve sonuç raporu.",
    "features": feats(
        "Type A Uncertainty; Type B Uncertainty; Standard Uncertainty; Combined Uncertainty; Expanded Uncertainty; "
        "Coverage Factor; Confidence Interval; Sensitivity Coefficients; Error Propagation; Uncertainty Budget; "
        "Monte Carlo Simulation; Uncertainty Contribution Analysis; Uncertainty Report; Measurement Result with Uncertainty"),
    "tools": [
        tool("typea", "Tip A: tekrarlı ölçümlerden belirsizlik",
             [P.text("values", "Ölçümler (boşsa sentetik sinyal)", "10.02 10.05 9.98 10.01 10.04 9.99 10.03 10.00 10.02 10.01"),
              P.source(default="gen:dc"), P.num("amp", "Sentetik değer", 10, -1e6, 1e6), P.num("noise", "Sentetik σ", 0.03, 0, 1e3),
              P.int("n", "Örnek sayısı (sentetik)", 10, 2, 5000), P.num("coverage", "Kapsama olasılığı", 0.95, 0.5, 0.9999)]),
        tool("budget", "Belirsizlik bütçesi (Tip A/B) · W–S · katkı analizi",
             [P.text("items", "Kalemler", BUDGET, True), P.num("coverage", "Kapsama olasılığı", 0.95, 0.5, 0.9999),
              P.num("y", "Ölçüm sonucu", 10.0, -1e9, 1e9), P.text("unit", "Birim", "V")]),
        tool("propagate", "Hata yayılımı: model f(x), duyarlılık katsayıları",
             [P.text("expr", "Model (y = ...)", "V / I"), P.text("inputs", "Girdiler: ad, değer, u", INPUTS, True),
              P.num("coverage", "Kapsama olasılığı", 0.95, 0.5, 0.9999)]),
        tool("montecarlo", "GUM-S1 Monte Carlo",
             [P.text("expr", "Model (y = ...)", "V / I"), P.text("inputs", "Girdiler: ad, değer, u, dağılım(normal|rect|tri)", INPUTS, True),
              P.int("trials", "Deneme sayısı M", 100000, 1000, 1000000), P.num("coverage", "Kapsama olasılığı", 0.95, 0.5, 0.9999),
              P.int("seed", "Tohum", 1, 0, 10 ** 9)]),
        tool("report", "Belirsizlikli ölçüm sonucu raporu (HTML)",
             [P.text("items", "Bütçe kalemleri", BUDGET, True), P.num("y", "Ölçüm sonucu", 10.0, -1e9, 1e9), P.text("unit", "Birim", "V"),
              P.num("coverage", "Kapsama olasılığı", 0.95, 0.5, 0.9999)], mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "typea":
        txt = str(p["values"]).strip()
        if txt:
            x = np.array(nums(txt)); sim = False
        else:
            x = ctx.signal({**p, "fs": 1000, "duration": 5})["v"][:int(p["n"])]; sim = True
        n = len(x)
        if n < 2:
            raise ValueError("En az 2 ölçüm gerekir.")
        m = float(x.mean()); s = float(x.std(ddof=1)); u = s / math.sqrt(n); nu = n - 1
        k = float(sst.t.ppf((1 + p["coverage"]) / 2, nu))
        return R.result(kpis=[R.kpi("Ortalama", m), R.kpi("Deneysel std sapma s", s), R.kpi("Standart belirsizlik u = s/√n", u),
                              R.kpi("Serbestlik derecesi", nu), R.kpi("Kapsama faktörü k (t)", k),
                              R.kpi("Güven aralığı", f"[{m - k * u:.5g}, {m + k * u:.5g}]")],
                        data={"mean": m, "s": s, "u": u, "nu": nu, "k": k}, simulated=sim,
                        notes=["NIST TN 1297 / GUM 4.2: u(x̄) = s/√n, güven aralığı Student t ile."])
    if tool_id == "budget":
        items = parse_budget(p["items"]); ci, uc, nu, k = combine(items, p["coverage"]); U = k * uc
        y, Ur, dec = rnd_u(U, p["y"])
        rows = [[i["name"], i["dist"], i["u"], i["c"], float(c), float(c ** 2 / uc ** 2 * 100), i["nu"] if math.isfinite(i["nu"]) else "∞"] for i, c in zip(items, ci)]
        return R.result(kpis=[R.kpi("Birleşik standart belirsizlik u_c", uc), R.kpi("Etkin serbestlik ν_eff", nu if math.isfinite(nu) else "∞"),
                              R.kpi(f"Kapsama faktörü k ({p['coverage'] * 100:.2f}%)", k), R.kpi("Genişletilmiş belirsizlik U", U),
                              R.kpi("Sonuç", f"{y:.{dec}f} ± {Ur:.{dec}f} {p['unit']}")],
                        charts=[R.bar("Katkı (%)", [r[0] for r in rows], [r[5] for r in rows], "", "%")],
                        tables=[R.table("Belirsizlik bütçesi", ["Kaynak", "Dağılım", "u_i", "c_i", "|c_i·u_i|", "Katkı %", "ν_i"], rows)],
                        data={"uc": uc, "nu_eff": None if math.isinf(nu) else nu, "k": k, "U": U})
    if tool_id == "propagate":
        f = safe_expr(p["expr"]); ins = parse_inputs(p["inputs"]); vals, c = sens(f, ins)
        y = float(f(**vals)); items = [{"name": i["name"], "u": i["u"], "c": cj, "nu": math.inf} for i, cj in zip(ins, c)]
        ci, uc, nu, k = combine(items, p["coverage"])
        return R.result(kpis=[R.kpi("y", y), R.kpi("u_c(y)", uc), R.kpi("U (k=%.2f)" % k, k * uc), R.kpi("Bağıl u_c", abs(uc / y) * 100 if y else None, "%")],
                        charts=[R.bar("Katkı (%)", [i["name"] for i in ins], ci ** 2 / uc ** 2 * 100, "", "%")],
                        tables=[R.table("Duyarlılık katsayıları", ["Girdi", "x", "u(x)", "c = ∂f/∂x", "|c·u|", "Katkı %"],
                                        [[i["name"], i["x"], i["u"], cj, float(a), float(a ** 2 / uc ** 2 * 100)] for i, cj, a in zip(ins, c, ci)])],
                        data={"y": y, "uc": uc, "c": c, "k": k},
                        notes=["Birinci mertebe (GUM 5.1.2), ilişkisiz girdiler; türevler merkezî farkla sayısal."])
    if tool_id == "montecarlo":
        f = safe_expr(p["expr"]); ins = parse_inputs(p["inputs"]); M = int(p["trials"]); rng = np.random.default_rng(int(p["seed"]))
        env = {}
        for i in ins:
            if i["dist"] == "rect":
                a = i["u"] * math.sqrt(3); env[i["name"]] = rng.uniform(i["x"] - a, i["x"] + a, M)
            elif i["dist"] == "tri":
                a = i["u"] * math.sqrt(6); env[i["name"]] = rng.triangular(i["x"] - a, i["x"], i["x"] + a, M)
            else:
                env[i["name"]] = rng.normal(i["x"], i["u"], M)
        y = np.asarray(f(**env), float); ys = np.sort(y); w = int(math.ceil(p["coverage"] * M))
        j = int(np.argmin(ys[w - 1:] - ys[:M - w + 1]))
        lo, hi = float(ys[j]), float(ys[j + w - 1])
        vals, c = sens(f, ins); y0 = float(f(**vals)); uc = math.sqrt(sum((cj * i["u"]) ** 2 for cj, i in zip(c, ins)))
        h, e = np.histogram(y, bins=30)
        return R.result(kpis=[R.kpi("MC ortalama", float(y.mean())), R.kpi("MC standart belirsizlik", float(y.std(ddof=1))),
                              R.kpi("En kısa kapsama aralığı", f"[{lo:.6g}, {hi:.6g}]"), R.kpi("GUM u_c (karşılaştırma)", uc)],
                        charts=[R.bar("Çıktı dağılımı", [f"{(a + b) / 2:.4g}" for a, b in zip(e[:-1], e[1:])], h)],
                        data={"mean": float(y.mean()), "u": float(y.std(ddof=1)), "lo": lo, "hi": hi, "gum_u": uc, "gum_y": y0}, simulated=True,
                        notes=["GUM Ek 1 (S1): M denemeli dağılım yayılımı; kapsama aralığı en kısa aralıktır."])
    if tool_id == "report":
        items = parse_budget(p["items"]); ci, uc, nu, k = combine(items, p["coverage"]); U = k * uc
        y, Ur, dec = rnd_u(U, p["y"])
        line = f"y = {y:.{dec}f} ± {Ur:.{dec}f} {p['unit']} (k = {k:.2f}, yaklaşık %{p['coverage'] * 100:.2f} güven)"
        body = f"<p><b>{line}</b></p>" + html_table(["Kaynak", "Dağılım", "u_i", "c_i", "Katkı %"],
                                                    [[i["name"], i["dist"], f"{i['u']:.4g}", i["c"], f"{c ** 2 / uc ** 2 * 100:.1f}"] for i, c in zip(items, ci)])
        path = write_html("reports", "uncertainty_report", "Ölçüm Belirsizliği Raporu", body)
        return R.result(kpis=[R.kpi("Sonuç", line)], data={"path": str(path), "line": line}, notes=[f"Rapor yazıldı: {path}"])
    raise KeyError(tool_id)
