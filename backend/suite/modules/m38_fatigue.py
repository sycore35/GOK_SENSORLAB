"""38 — Fatigue & Durability Analysis (rainflow ASTM E1049, S-N, Palmgren-Miner)."""
import numpy as np

from backend.suite.contract import P, R

# Jenerik S-N kütüphanesi: N = 2e6 * (ref / Δσ)^m  (Eurocode 3 tarzı detay kategorileri; örnek değerlerdir)
SN_LIB = {
    "ec3_36": ("EC3 detay 36 (Δσc=36 MPa, m=3)", 36.0, 3.0),
    "ec3_71": ("EC3 detay 71 (Δσc=71 MPa, m=3)", 71.0, 3.0),
    "ec3_90": ("EC3 detay 90 (Δσc=90 MPa, m=3)", 90.0, 3.0),
    "ec3_160": ("EC3 detay 160 (Δσc=160 MPa, m=3)", 160.0, 3.0),
    "steel_generic": ("Jenerik çelik (Δσ=300 MPa @2e6, m=5)", 300.0, 5.0),
}
N_REF = 2e6


def _gen(freq=5):
    return [P.num("freq", "Frekans", freq, 0.01, 1e5, "Hz"), P.num("amp", "Genlik", 1, 0, 1e6),
            P.num("noise", "Gürültü σ", 0.05, 0, 1e3), P.num("fs", "Örnekleme", 500, 1, 1e6, "Hz"),
            P.num("duration", "Süre / pencere", 4, 0.01, 600, "s")]


MAT = [(k, v[0]) for k, v in SN_LIB.items()]
MODULE = {
    "id": 38, "slug": "fatigue", "name": "Fatigue & Durability Analysis", "tr": "Yorulma analizi",
    "category": "engineering",
    "summary": "ASTM E1049 rainflow sayımı, S-N eğrisi, Palmgren-Miner hasarı, ömür ve dayanım karşılaştırması.",
    "features": ["Rainflow Counting", "Load Cycle Counting", "Stress Range Histogram", "Mean/Range Matrix",
                 "S-N Curve Library", "Fatigue Damage Calculation", "Palmgren-Miner Rule", "Accumulated Damage",
                 "Fatigue Life Estimation", "Load Spectrum", "Repeated Load Analysis", "Endurance Testing",
                 "Durability Trend", "Damage Comparison", "Fatigue Report"],
    "tools": [
        {"id": "rainflow", "title": "Rainflow sayımı, histogram ve yük spektrumu",
         "params": [P.source(default="gen:rotating"), *_gen(), P.num("scale", "Ölçek (MPa/birim)", 100, 0, 1e6),
                    P.int("bins", "Aralık sınıfı sayısı", 10, 2, 50)]},
        {"id": "damage", "title": "S-N hasar, Miner toplamı ve ömür",
         "params": [P.source(default="gen:rotating"), *_gen(), P.num("scale", "Ölçek (MPa/birim)", 100, 0, 1e6),
                    P.sel("material", "S-N eğrisi", MAT, "ec3_71"),
                    P.int("repeats", "Blok tekrarı (tekrarlı yük)", 1, 1, 200),
                    P.num("cutoff", "Sayım dışı aralık (altı)", 0, 0, 1e6, "MPa")]},
        {"id": "compare", "title": "Hasar karşılaştırması ve dayanıklılık trendi",
         "params": [P.source(default="gen:rotating"), *_gen(), P.num("scale", "Ölçek (MPa/birim)", 100, 0, 1e6),
                    P.int("segments", "Trend dilimi", 6, 2, 40)]},
    ],
}


def reversals(x):
    """Ardışık eşitleri at, yalnızca dönüş noktalarını (uçlar dahil) bırak."""
    x = np.asarray(x, float)
    x = x[np.insert(np.diff(x) != 0, 0, True)]
    if len(x) < 3:
        return x
    s = np.sign(np.diff(x))
    keep = np.concatenate(([True], s[1:] != s[:-1], [True]))
    return x[keep]


def rainflow(x):
    """ASTM E1049-85 üç noktalı rainflow. Döner: [(aralık, ortalama, sayı 0.5|1.0), ...]."""
    stack, cycles = [], []
    for pt in reversals(x):
        stack.append(pt)
        while len(stack) >= 3:
            X = abs(stack[-1] - stack[-2]); Y = abs(stack[-2] - stack[-3])
            if X < Y:
                break
            mean = (stack[-2] + stack[-3]) / 2
            if len(stack) == 3:
                cycles.append((Y, mean, 0.5)); del stack[0]
            else:
                cycles.append((Y, mean, 1.0)); del stack[-3:-1]
    for a, b in zip(stack[:-1], stack[1:]):
        cycles.append((abs(b - a), (a + b) / 2, 0.5))
    return cycles


def sn_life(rng, key):
    _, ref, m = SN_LIB[key]
    return N_REF * (ref / np.maximum(rng, 1e-12)) ** m


def miner(cycles, key, cutoff=0.0):
    c = np.array([(r, n) for r, _, n in cycles if r > cutoff] or [(0.0, 0.0)])
    return float(np.sum(c[:, 1] / sn_life(c[:, 0], key)))


def _load(p, ctx):
    s = ctx.signal(p)
    x = np.asarray(s["v"], float) * float(p["scale"])
    return s, x


def run(tool, p, ctx):
    s, x = _load(p, ctx)
    if tool == "rainflow":
        cyc = rainflow(x)
        if not cyc:
            raise ValueError("Sinyalde döngü bulunamadı")
        r = np.array([c[0] for c in cyc]); m = np.array([c[1] for c in cyc]); n = np.array([c[2] for c in cyc])
        nb = int(p["bins"])
        edges = np.linspace(0, r.max() * 1.0001, nb + 1)
        h = np.histogram(r, edges, weights=n)[0]
        ctr = (edges[:-1] + edges[1:]) / 2
        medges = np.linspace(m.min(), m.max() + 1e-9, nb + 1)
        z = np.histogram2d(m, r, [medges, edges], weights=n)[0].T
        order = np.argsort(r)[::-1]
        cum = np.cumsum(n[order])
        top = [[i + 1, float(r[k]), float(m[k]), float(n[k])] for i, k in enumerate(order[:10])]
        return R.result(
            kpis=[R.kpi("Toplam döngü", float(n.sum()), ""), R.kpi("En büyük aralık", float(r.max()), "MPa"),
                  R.kpi("Ortalama aralık", float(np.average(r, weights=n)), "MPa"),
                  R.kpi("Yarım döngü sayısı", int(np.sum(n == 0.5)))],
            charts=[R.bar("Gerilim aralığı histogramı", [f"{c:.1f}" for c in ctr], h, "Aralık (MPa)", "Döngü"),
                    R.heatmap("Ortalama / aralık matrisi", (medges[:-1] + medges[1:]) / 2, ctr, z,
                              "Ortalama (MPa)", "Aralık (MPa)", "Döngü"),
                    R.line("Yük spektrumu (aşılma sayısı)", r[order], {"Kümülatif döngü": cum}, "Aralık (MPa)",
                           "Döngü", kind="step", logy=True)],
            tables=[R.table("En büyük döngüler", ["#", "Aralık", "Ortalama", "Sayı"], top)],
            simulated=s["simulated"])
    if tool == "damage":
        key = p["material"]
        cyc = rainflow(np.tile(x, int(p["repeats"])))
        D = miner(cyc, key, float(p["cutoff"]))
        reps = int(p["repeats"])
        d_block = D / reps
        life_blocks = 1 / d_block if d_block > 0 else float("inf")
        dur = float(p.get("duration") or len(x) / s["fs"])
        life_h = life_blocks * dur / 3600 if np.isfinite(life_blocks) else None
        rows = [[float(r), float(n), float(sn_life(r, key)), float(n / sn_life(r, key))]
                for r, _, n in sorted(cyc, key=lambda c: -c[0])[:10]]
        st = "ok" if D < 0.5 else ("warn" if D < 1 else "alarm")
        return R.result(
            kpis=[R.kpi("Birikmiş hasar D (Miner)", D, "", st), R.kpi("Blok başına hasar", d_block, ""),
                  R.kpi("Ömür (blok)", life_blocks if np.isfinite(life_blocks) else None, "blok"),
                  R.kpi("Ömür (süre)", life_h, "saat"), R.kpi("S-N", SN_LIB[key][0])],
            charts=[R.line("S-N eğrisi", np.logspace(3, 8, 60),
                           {SN_LIB[key][0]: SN_LIB[key][1] * (N_REF / np.logspace(3, 8, 60)) ** (1 / SN_LIB[key][2])},
                           "N (döngü)", "Δσ (MPa)", logx=True, logy=True)],
            tables=[R.table("Yorulma raporu (en hasarlı döngüler)", ["Aralık (MPa)", "n", "N", "n/N"], rows)],
            notes=["Palmgren-Miner: D = Σ nᵢ/Nᵢ; D≥1 kırılma. Jenerik S-N değerleri örnektir, malzeme verisiyle değiştirin."],
            simulated=s["simulated"])
    if tool == "compare":
        cyc = rainflow(x)
        names = [v[0] for v in SN_LIB.values()]
        Ds = [miner(cyc, k) for k in SN_LIB]
        seg = int(p["segments"]); L = len(x) // seg
        if L < 8:
            raise ValueError("Dilim başına örnek yetersiz")
        inc = [miner(rainflow(x[i * L:(i + 1) * L]), "ec3_71") for i in range(seg)]
        return R.result(
            kpis=[R.kpi("En hasarlı eğri", names[int(np.argmax(Ds))]), R.kpi("En yüksek D", float(max(Ds)))],
            charts=[R.bar("Eğri başına hasar", [k for k in SN_LIB], Ds, "", "D"),
                    R.line("Dayanıklılık trendi (EC3-71)", np.arange(1, seg + 1),
                           {"Dilim hasarı": inc, "Kümülatif": np.cumsum(inc)}, "Dilim", "D")],
            tables=[R.table("Hasar karşılaştırması", ["S-N", "D"], [[n, d] for n, d in zip(names, Ds)])],
            simulated=s["simulated"])
    raise KeyError(tool)
