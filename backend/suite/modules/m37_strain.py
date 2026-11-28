"""37 — Strain, Stress & Force Analysis."""
import numpy as np

from backend.suite.contract import P, R

MODULE = {
    "id": 37, "slug": "strain", "name": "Strain, Stress & Force Analysis", "tr": "Gerilme, kuvvet ve yük analizi",
    "category": "engineering",
    "summary": "Wheatstone köprüsünden mikrostrain, rozet ile asal gerinim/gerilme, yük hücresi, kuvvet-zaman ve gerilme-gerinim eğrisi.",
    "features": ["Strain Gauge Measurement", "Microstrain", "Wheatstone Bridge Measurement", "Strain Rosette",
                 "Axial Strain", "Shear Strain", "Principal Strain", "Stress Calculation", "Principal Stress",
                 "Young's Modulus Estimation", "Load Cell Measurement", "Force Measurement", "Torque Measurement",
                 "Force-Time Curve", "Force-Displacement Curve", "Stress-Strain Curve", "Load Distribution",
                 "Bridge Calibration", "Load Comparison", "Mechanical Test Reporting"],
    "tools": [
        {"id": "bridge", "title": "Wheatstone köprüsü → mikrostrain",
         "params": [P.sel("config", "Köprü", [("quarter", "Çeyrek"), ("half", "Yarım (eğilme)"), ("full", "Tam (eğilme)"), ("full_axial", "Tam (eksenel, Poisson)")], "quarter"),
                    P.num("vout_mv", "Çıkış", 1.0, -1000, 1000, "mV"), P.num("vex", "Besleme", 5, 0.1, 30, "V"),
                    P.num("gf", "Gauge faktörü", 2.0, 0.5, 10), P.num("gain", "Yükselteç", 1, 1, 10000),
                    P.num("nu", "Poisson", 0.3, 0, 0.5)]},
        {"id": "rosette", "title": "Strain rozeti (0/45/90) · asal gerinim ve gerilme",
         "params": [P.num("ea", "ε_a (0°)", 800, -5000, 5000, "µε"), P.num("eb", "ε_b (45°)", 500, -5000, 5000, "µε"),
                    P.num("ec", "ε_c (90°)", -100, -5000, 5000, "µε"), P.num("E", "Elastisite modülü", 200, 1, 1000, "GPa"),
                    P.num("nu", "Poisson", 0.3, 0, 0.5)]},
        {"id": "loadcell", "title": "Yük hücresi · kuvvet · tork · köprü kalibrasyonu",
         "params": [P.num("mv_v", "Ölçülen çıkış", 1.2, -10, 10, "mV/V"), P.num("rated_mv_v", "Nominal çıkış", 2.0, 0.1, 10, "mV/V"),
                    P.num("capacity", "Kapasite", 1000, 1, 1e6, "N"), P.num("arm", "Kol uzunluğu (tork)", 0.25, 0, 100, "m"),
                    P.text("cal_points", "Kalibrasyon (yük:mV/V)", "0:0,250:0.5,500:1.0,750:1.5,1000:2.0"),
                    P.num("n_cells", "Hücre sayısı (dağılım)", 4, 1, 4)]},
        {"id": "curve", "title": "Gerilme-gerinim eğrisi · Young modülü · akma",
         "params": [P.source(default="gen:step"), P.num("E", "Gerçek E (sentetik)", 70, 1, 500, "GPa"),
                    P.num("sy", "Akma (sentetik)", 250, 10, 2000, "MPa"), P.num("area", "Kesit alanı", 50, 0.1, 1e4, "mm²"),
                    P.num("length", "Ölçü boyu", 50, 1, 1000, "mm"), P.num("noise", "Gürültü", 0.5, 0, 50, "MPa"),
                    P.num("fit_max", "Doğrusal fit üst sınırı", 0.6, 0.1, 0.95, "×σy")]},
        {"id": "forcecurves", "title": "Kuvvet-zaman, kuvvet-yer değiştirme ve yük karşılaştırma",
         "params": [P.source(default="gen:step"), P.source("source2", "Yer değiştirme / ikinci yük", "gen:triangle"),
                    P.num("freq", "Frekans", 2, 0.01, 100, "Hz"), P.num("amp", "Genlik", 100, 0, 1e6, "N"),
                    P.num("noise", "Gürültü σ", 0.5, 0, 1e3), P.num("fs", "Örnekleme", 500, 10, 1e5, "Hz"),
                    P.num("duration", "Süre", 2, 0.1, 60, "s")]},
    ],
}


def bridge_to_strain(vout_mv, vex, gf, gain, config, nu):
    r = vout_mv / 1000.0 / gain / vex
    if config == "quarter":   # tam ifade: r = GFε/4 /(1+GFε/2)
        e = 4 * r / (gf * (1 - 2 * r))
    elif config == "half":
        e = 2 * r / gf
    elif config == "full":
        e = r / gf
    else:
        e = r / (gf * (1 + nu) / 2)
    return e * 1e6


def rosette(ea, eb, ec, E, nu):
    """ε µε, E GPa -> asal gerinimler, açı, kayma, asal gerilmeler (MPa)."""
    avg = (ea + ec) / 2; rad = np.sqrt(((ea - eb) ** 2 + (eb - ec) ** 2) / 2)
    e1, e2 = avg + rad, avg - rad
    th = 0.5 * np.degrees(np.arctan2(2 * eb - ea - ec, ea - ec))
    s1 = E * 1e3 / (1 - nu ** 2) * (e1 + nu * e2) * 1e-6
    s2 = E * 1e3 / (1 - nu ** 2) * (e2 + nu * e1) * 1e-6
    return {"e1": e1, "e2": e2, "theta": th, "gamma": 2 * eb - ea - ec, "s1": s1, "s2": s2,
            "vm": float(np.sqrt(s1 ** 2 - s1 * s2 + s2 ** 2)), "tau": (s1 - s2) / 2}


def _cal(text):
    pts = sorted((float(a), float(b)) for a, b in (x.split(":") for x in str(text).split(",")))
    if len(pts) < 2:
        raise ValueError("En az 2 kalibrasyon noktası gerekir (yük:mV/V).")
    return np.array(pts)


def run(tool, p, ctx):
    if tool == "bridge":
        e = bridge_to_strain(p["vout_mv"], p["vex"], p["gf"], p["gain"], p["config"], p["nu"])
        return R.result(kpis=[R.kpi("Mikrostrain", e, "µε"), R.kpi("Gerinim", e * 1e-6, "m/m"),
                              R.kpi("Köprü oranı", p["vout_mv"] / p["gain"] / p["vex"], "mV/V")],
                        notes=["Çeyrek köprüde doğrusal olmama düzeltmesi uygulanır."])
    if tool == "rosette":
        m = rosette(p["ea"], p["eb"], p["ec"], p["E"], p["nu"])
        return R.result(kpis=[R.kpi("ε1", m["e1"], "µε"), R.kpi("ε2", m["e2"], "µε"), R.kpi("Asal açı", m["theta"], "°"),
                              R.kpi("Kayma γ", m["gamma"], "µε"), R.kpi("σ1", m["s1"], "MPa"), R.kpi("σ2", m["s2"], "MPa"),
                              R.kpi("von Mises", m["vm"], "MPa"), R.kpi("τmax", m["tau"], "MPa")],
                        tables=[R.table("Eksenel gerinimler", ["Yön", "µε"], [["0°", p["ea"]], ["45°", p["eb"]], ["90°", p["ec"]]])])
    if tool == "loadcell":
        cap, rated = p["capacity"], p["rated_mv_v"]
        f = p["mv_v"] / rated * cap
        cal = _cal(p["cal_points"]); k, b = np.polyfit(cal[:, 1], cal[:, 0], 1)
        fit = k * cal[:, 1] + b; nl = float(np.max(np.abs(fit - cal[:, 0])) / cap * 100)
        fc = k * p["mv_v"] + b; n = int(p["n_cells"])
        share = [f / n] * n
        return R.result(kpis=[R.kpi("Kuvvet (nominal)", f, "N"), R.kpi("Kuvvet (kalibrasyonlu)", fc, "N"),
                              R.kpi("Tork", fc * p["arm"], "N·m"), R.kpi("Kalibrasyon eğimi", float(k), "N/(mV/V)"),
                              R.kpi("Doğrusal olmama", nl, "% FS", "ok" if nl < 0.1 else "warn")],
                        charts=[R.line("Köprü kalibrasyonu", cal[:, 1], {"Ölçülen": cal[:, 0], "Fit": fit}, "mV/V", "N")],
                        tables=[R.table("Yük dağılımı (eşit varsayım)", ["Hücre", "Yük (N)"], [[i + 1, float(x)] for i, x in enumerate(share)])])
    if tool == "curve":
        n = 400; A, L = p["area"], p["length"]; E, sy = p["E"] * 1e3, p["sy"]
        eps = np.linspace(0, 0.012, n); rng = np.random.default_rng(3)
        sig = np.where(eps < sy / E, E * eps, sy + 0.02 * E * (eps - sy / E)) + p["noise"] * rng.standard_normal(n)
        m = (sig > 0.05 * sy) & (sig < p["fit_max"] * sy)
        Eh, c0 = np.polyfit(eps[m], sig[m], 1)
        off = sig - Eh * (eps - 0.002) - c0  # %0.2 offset akma
        i = int(np.argmax((off < 0) & (eps > 0.002))) if np.any((off < 0) & (eps > 0.002)) else n - 1
        return R.result(kpis=[R.kpi("Young modülü", Eh / 1e3, "GPa"), R.kpi("%0.2 akma", float(sig[i]), "MPa"),
                              R.kpi("Maks. gerilme", float(sig.max()), "MPa"), R.kpi("Maks. kuvvet", float(sig.max() * A), "N")],
                        charts=[R.line("Gerilme-gerinim", eps * 100, {"σ": sig, "Elastik fit": Eh * eps + c0}, "Gerinim (%)", "MPa")],
                        notes=["Eğri sentetik elasto-plastik modeldir; gerçek test verisi değildir."], simulated=True)
    if tool == "forcecurves":
        s1 = ctx.signal(p); s2 = ctx.signal(p, "source2"); n = min(len(s1["v"]), len(s2["v"]))
        f1, f2 = s1["v"][:n], s2["v"][:n]; t = s1["t"][:n]
        c = np.polyfit(f2, f1, 1) if np.std(f2) > 0 else [0, 0]
        return R.result(kpis=[R.kpi("Maks. kuvvet 1", float(f1.max()), s1["unit"]), R.kpi("Maks. kuvvet 2", float(f2.max()), s2["unit"]),
                              R.kpi("Yük oranı 1/2", float(np.sqrt(np.mean(f1 ** 2)) / (np.sqrt(np.mean(f2 ** 2)) or 1)), ""),
                              R.kpi("Rijitlik (eğim)", float(c[0]), "")],
                        charts=[R.line("Kuvvet-zaman", t, {"Yük 1": f1, "Yük 2": f2}, "Süre (s)", ""),
                                R.line("Kuvvet-yer değiştirme", f2, {"F": f1}, "x", "F", kind="scatter")],
                        simulated=s1["simulated"] or s2["simulated"])
    raise KeyError(tool)
