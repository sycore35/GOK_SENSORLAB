"""10 — Trigger & Event Engine (kenar/seviye/mod: backend/lab/trigger.py; pencere/darbe/desen/koşul: bu modül)."""
import ast

import numpy as np

from backend.lab.trigger import TriggerEngine
from backend.suite.contract import P, R

EDGE_OPTS = [("rising", "Rising Edge"), ("falling", "Falling Edge"), ("either", "Edge (her ikisi)"),
             ("level_above", "Level (üstünde)"), ("level_below", "Level (altında)")]

MODULE = {
    "id": 10, "slug": "trigger", "name": "Trigger & Event Engine", "tr": "Tetik ve olay motoru", "category": "daq",
    "summary": "Kenar/seviye/pencere/darbe genişliği/desen tetikleri, Auto-Normal-Single-Manual kipleri, ön/son tetik, holdoff ve koşul oluşturucu.",
    "view": "osiloskop",
    "features": ["Edge Trigger", "Rising Edge", "Falling Edge", "Level Trigger", "Window Trigger", "Pulse Width Trigger",
                 "Pattern Trigger", "Digital Trigger", "hw:External Trigger", "Manual Trigger", "Auto Trigger", "Normal Trigger",
                 "Single Trigger", "Pre-trigger Recording", "Post-trigger Recording", "Trigger Holdoff", "Multi-channel Trigger",
                 "Trigger Condition Builder", "Event-based Recording"],
    "tools": [
        {"id": "edge", "title": "Kenar / seviye tetiği (ön-son tetik, holdoff)",
         "params": [P.source(default="gen:sine"), *P.gen(), P.sel("edge", "Tür", EDGE_OPTS, "rising"), P.num("level", "Seviye", 0.3, -1e6, 1e6),
                    P.num("hysteresis", "Histerezis", 0.05, 0, 1e6), P.num("pre_s", "Ön tetik", 0.01, 0, 10, "s"), P.num("post_s", "Son tetik", 0.03, 0, 10, "s"),
                    P.sel("mode", "Mod", [("normal", "Normal"), ("single", "Single"), ("auto", "Auto")], "normal"), P.num("holdoff_s", "Holdoff", 0.05, 0, 10, "s"),
                    P.int("block", "Besleme bloğu", 200, 8, 100000)]},
        {"id": "advanced", "title": "Pencere / darbe genişliği / desen / dijital tetik",
         "params": [P.source(default="gen:pulse"), P.source("source2", "İkinci kanal (desen)", "gen:square"), *P.gen(),
                    P.sel("kind", "Tür", [("window_in", "Window: pencereye giriş"), ("window_out", "Window: pencereden çıkış"), ("pulse", "Pulse Width"),
                                          ("pattern", "Pattern"), ("digital", "Digital (eşikle bit)")], "pulse"),
                    P.num("low", "Alt eşik / seviye", 0.3, -1e6, 1e6), P.num("high", "Üst eşik", 0.8, -1e6, 1e6),
                    P.sel("polarity", "Darbe polaritesi", [("pos", "Pozitif"), ("neg", "Negatif")], "pos"),
                    P.num("wmin_ms", "Min genişlik", 1, 0, 1e5, "ms"), P.num("wmax_ms", "Max genişlik", 20, 0, 1e5, "ms"),
                    P.text("pattern", "Desen (a,b ; 1/0/x)", "1x")]},
        {"id": "builder", "title": "Koşul oluşturucu · çok kanallı tetik · olay tabanlı kayıt",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci kanal (b)", "gen:square"), *P.gen(),
                    P.text("condition", "Koşul (a,b; > < >= <= and or not)", "a > 0.5 and b > 0"), P.num("holdoff_s", "Holdoff", 0.02, 0, 10, "s"),
                    P.num("pre_s", "Ön süre", 0.01, 0, 10, "s"), P.num("post_s", "Son süre", 0.02, 0, 10, "s")]},
        {"id": "modes", "title": "Auto / Normal / Single / Manual karşılaştırması",
         "params": [P.num("amp", "Genlik", 1, 0.01, 100), P.num("level", "Seviye (genliğin üstünde = tetik yok)", 2, -100, 100),
                    P.num("manual_t", "Manuel tetik anı", 0.5, 0, 60, "s"), P.num("auto_timeout_s", "Auto zaman aşımı", 0.3, 0.01, 10, "s")]},
    ],
}

_BOOL = {ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.Compare, ast.Gt, ast.Lt, ast.GtE, ast.LtE, ast.Eq, ast.NotEq,
         ast.Name, ast.Load, ast.Constant, ast.USub, ast.BinOp, ast.Add, ast.Sub, ast.Mult}


def eval_cond(expr, env):
    tree = ast.parse(expr, mode="eval")
    for n in ast.walk(tree):
        if type(n) not in _BOOL:
            raise ValueError(f"Koşulda izin verilmeyen öğe: {type(n).__name__}")
        if isinstance(n, ast.Name) and n.id not in env:
            raise ValueError(f"Bilinmeyen ad: {n.id} (yalnız a, b)")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.BoolOp):
            vals = [ev(x) for x in n.values]
            r = vals[0]
            for v in vals[1:]:
                r = np.logical_and(r, v) if isinstance(n.op, ast.And) else np.logical_or(r, v)
            return r
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return np.logical_not(v) if isinstance(n.op, ast.Not) else -v
        if isinstance(n, ast.Compare):
            l = ev(n.left); out = np.ones_like(l, dtype=bool) if isinstance(l, np.ndarray) else True
            for op, c in zip(n.ops, n.comparators):
                r = ev(c)
                f = {ast.Gt: np.greater, ast.Lt: np.less, ast.GtE: np.greater_equal, ast.LtE: np.less_equal, ast.Eq: np.equal, ast.NotEq: np.not_equal}[type(op)]
                out = np.logical_and(out, f(l, r)); l = r
            return out
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            return a + b if isinstance(n.op, ast.Add) else (a - b if isinstance(n.op, ast.Sub) else a * b)
        if isinstance(n, ast.Name):
            return env[n.id]
        return n.value
    return np.asarray(ev(tree.body), dtype=bool) * np.ones(len(env["a"]), dtype=bool)


def rising_events(mask, hold_n=0):
    """mask False->True geçişleri; holdoff örnek sayısı içindeki tekrarlar yok sayılır."""
    idx = np.flatnonzero(mask[1:] & ~mask[:-1]) + 1
    out, last = [], -10 ** 12
    for i in idx:
        if i - last >= max(hold_n, 1):
            out.append(int(i)); last = i
    return out


def segments(events, n, fs, pre_s, post_s):
    segs = []
    for i in events:
        a, b = max(0, i - int(pre_s * fs)), min(n, i + int(post_s * fs) + 1)
        if segs and a <= segs[-1][1]:
            segs[-1][1] = max(segs[-1][1], b)
        else:
            segs.append([a, b])
    return segs


def _feed(trg, t, v, block):
    caps = []
    for i in range(0, len(v), block):
        caps += trg.process(t[i:i + block], v[i:i + block])
        if trg.state == "done":
            break
    return caps


def run(tool, p, ctx):
    if tool == "edge":
        s = ctx.signal(p); t, v, fs = s["t"], s["v"], s["fs"]
        trg = TriggerEngine(fs, p["level"], p["edge"], p["hysteresis"], p["pre_s"], p["post_s"], p["mode"], 2.0, p["holdoff_s"])
        trg.arm(); caps = []
        for i in range(0, len(v), int(p["block"])):
            got = trg.process(t[i:i + int(p["block"])], v[i:i + int(p["block"])]); caps += got
            if got and p["mode"] == "single":
                break
            if got and p["mode"] != "single" and trg.state == "done":
                trg.arm()
        mm = min(len(c["v"]) for c in caps[:4]) if caps else 0
        ser = {f"yakalama {k + 1}": c["v"][:mm] for k, c in enumerate(caps[:4])}
        ch = [R.line("Tetik yakalamaları (t=0 tetik anı)", caps[0]["t_rel"][:mm], ser, "t (s)", s["unit"])] if caps else []
        return R.result(kpis=[R.kpi("Yakalama", len(caps), "", "ok" if caps else "warn"), R.kpi("Ön örnek", caps[0]["pre_samples"] if caps else 0),
                              R.kpi("Son örnek", caps[0]["post_samples"] if caps else 0), R.kpi("Zorlanmış (auto)", sum(c["forced"] for c in caps))],
                        charts=ch, tables=[R.table("Yakalamalar", ["#", "Tetik zamanı (s)", "Ön", "Son", "Zorlanmış"],
                                                   [[k + 1, c["trigger_time"], c["pre_samples"], c["post_samples"], c["forced"]] for k, c in enumerate(caps)])],
                        notes=[] if caps else ["Tetik koşulu sağlanmadı: seviyeyi sinyal aralığına çekin."], simulated=s["simulated"])
    if tool == "advanced":
        s = ctx.signal(p); t, v, fs = s["t"], s["v"], s["fs"]; k = p["kind"]
        if k in ("window_in", "window_out"):
            lo, hi = sorted((p["low"], p["high"])); inside = (v >= lo) & (v <= hi)
            ev = rising_events(inside if k == "window_in" else ~inside)
            info = f"pencere [{lo}, {hi}]"
        elif k == "pulse":
            mask = (v > p["low"]) if p["polarity"] == "pos" else (v < p["low"])
            d = np.diff(np.r_[0, mask.astype(int), 0]); st, en = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
            w = (en - st) / fs * 1e3
            ev = [int(a) for a, ww in zip(st, w) if p["wmin_ms"] <= ww <= p["wmax_ms"]]
            info = f"genişlik {p['wmin_ms']}-{p['wmax_ms']} ms; bulunan darbe {len(st)}, medyan {np.median(w) if len(w) else 0:.2f} ms"
        elif k == "pattern":
            b = ctx.signal(p, "source2"); n = min(len(v), len(b["v"])); pat = str(p["pattern"]).strip().lower()
            if len(pat) != 2 or any(c not in "01x" for c in pat):
                raise ValueError("Desen iki karakter olmalı (a,b): 1, 0 veya x.")
            bits = [(v[:n] > p["low"]), (b["v"][:n] > p["low"])]
            m = np.ones(n, bool)
            for bt, c in zip(bits, pat):
                if c != "x":
                    m &= bt if c == "1" else ~bt
            ev = rising_events(m); info = f"desen a,b = {pat}"
        else:
            bit = v > p["low"]; ev = rising_events(bit); info = "eşikle dijitalleştirilmiş yükselen kenar"
        pts = np.array(ev, dtype=int)
        return R.result(kpis=[R.kpi("Olay", len(ev), "", "ok" if ev else "warn"), R.kpi("İlk olay", float(t[ev[0]]) if ev else None, "s")],
                        charts=[R.line("Sinyal ve tetik noktaları", t, {s["name"]: v}, "t (s)", s["unit"])] +
                               ([R.line("Tetik noktaları", t[pts], {"olay": v[pts]}, "t (s)", s["unit"], kind="scatter")] if len(pts) else []),
                        tables=[R.table("Olaylar", ["#", "Zaman (s)", "Değer"], [[i + 1, float(t[j]), float(v[j])] for i, j in enumerate(ev[:50])])],
                        notes=[info], simulated=s["simulated"])
    if tool == "builder":
        a, b = ctx.signal(p), ctx.signal(p, "source2"); n = min(len(a["v"]), len(b["v"])); fs = a["fs"]
        mask = eval_cond(str(p["condition"]), {"a": a["v"][:n], "b": b["v"][:n]})
        ev = rising_events(mask, int(p["holdoff_s"] * fs)); segs = segments(ev, n, fs, p["pre_s"], p["post_s"])
        return R.result(kpis=[R.kpi("Koşul doğru oranı", float(mask.mean()) * 100, "%"), R.kpi("Olay", len(ev)), R.kpi("Kayıt parçası", len(segs)),
                              R.kpi("Kaydedilen süre", sum(y - x for x, y in segs) / fs, "s")],
                        charts=[R.line("Koşul ve kanallar", a["t"][:n], {"a": a["v"][:n], "b": b["v"][:n], "koşul": mask.astype(float)}, "t (s)", "")],
                        tables=[R.table("Olay tabanlı kayıt parçaları", ["#", "Başlangıç (s)", "Bitiş (s)", "Süre (ms)"],
                                        [[i + 1, x / fs, y / fs, (y - x) / fs * 1e3] for i, (x, y) in enumerate(segs)])],
                        notes=["Çakışan ön/son pencereler birleştirilir; her parça tek kayıt olur."], simulated=True)
    if tool == "modes":
        fs = 1000.0; t = np.arange(int(1.5 * fs)) / fs; v = p["amp"] * np.sin(2 * np.pi * 5 * t); rows = []
        for mode in ("auto", "normal", "single"):
            trg = TriggerEngine(fs, p["level"], "rising", 0.0, 0.05, 0.1, mode, p["auto_timeout_s"], 0.0); trg.arm()
            caps = _feed(trg, t, v, 100)
            rows.append([mode, len(caps), "evet" if any(c["forced"] for c in caps) else "hayır"])
        i = int(p["manual_t"] * fs); a0, b0 = max(0, i - 50), min(len(v), i + 100)
        rows.append(["manual", 1, "evet (kullanıcı anı)"])
        return R.result(kpis=[R.kpi("Seviye", p["level"]), R.kpi("Sinyal tepesi", p["amp"])],
                        charts=[R.line("Manuel tetik penceresi", t[a0:b0] - p["manual_t"], {"v": v[a0:b0]}, "t (s)", "V")],
                        tables=[R.table("Mod karşılaştırması", ["Mod", "Yakalama", "Zorlanmış"], rows)],
                        notes=["Seviye sinyal tepesinden büyükse Normal/Single bekler, Auto zaman aşımında zorlar, Manual kullanıcı anında yakalar."], simulated=True)
    raise KeyError(tool)
