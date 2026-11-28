"""28 — Mathematical & Derived Channel Engine (ast beyaz listeli güvenli formül; eval/exec YOK)."""
import ast

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

UNITS = {  # ad: (büyüklük, SI'ye çarpan, SI'ye ofset)
    "m/s2": ("ivme", 1, 0), "g": ("ivme", 9.80665, 0), "mm/s2": ("ivme", 1e-3, 0), "in/s2": ("ivme", 0.0254, 0),
    "m/s": ("hız", 1, 0), "mm/s": ("hız", 1e-3, 0), "in/s": ("hız", 0.0254, 0), "km/h": ("hız", 1 / 3.6, 0),
    "m": ("uzunluk", 1, 0), "mm": ("uzunluk", 1e-3, 0), "um": ("uzunluk", 1e-6, 0), "in": ("uzunluk", 0.0254, 0),
    "mil": ("uzunluk", 25.4e-6, 0), "ft": ("uzunluk", 0.3048, 0),
    "Pa": ("basınç", 1, 0), "kPa": ("basınç", 1e3, 0), "bar": ("basınç", 1e5, 0), "mbar": ("basınç", 100, 0),
    "psi": ("basınç", 6894.757, 0), "atm": ("basınç", 101325, 0),
    "N": ("kuvvet", 1, 0), "kN": ("kuvvet", 1e3, 0), "lbf": ("kuvvet", 4.4482216, 0), "kgf": ("kuvvet", 9.80665, 0),
    "Nm": ("tork", 1, 0), "lbf-ft": ("tork", 1.3558179, 0),
    "W": ("güç", 1, 0), "kW": ("güç", 1e3, 0), "hp": ("güç", 745.69987, 0),
    "V": ("gerilim", 1, 0), "mV": ("gerilim", 1e-3, 0), "uV": ("gerilim", 1e-6, 0),
    "Hz": ("frekans", 1, 0), "kHz": ("frekans", 1e3, 0), "rpm": ("frekans", 1 / 60, 0),
    "rad": ("açı", 1, 0), "deg": ("açı", np.pi / 180, 0),
    "s": ("zaman", 1, 0), "ms": ("zaman", 1e-3, 0), "us": ("zaman", 1e-6, 0), "min": ("zaman", 60, 0),
    "degC": ("sıcaklık", 1, 273.15), "K": ("sıcaklık", 1, 0), "degF": ("sıcaklık", 5 / 9, 255.3722222222),
}

OPS = [("sum", "Kanal toplama a+b"), ("sub", "Kanal çıkarma a−b"), ("mul", "Kanal çarpma a·b"), ("div", "Kanal bölme a/b"),
       ("mean", "Kanal ortalaması (a+b)/2"), ("diff", "Kanal farkı (ardışık örnek farkı)"),
       ("integ", "Kanal entegrasyonu ∫a dt"), ("deriv", "Kanal türevi da/dt"), ("delay", "Kanal geciktirme"),
       ("scale", "Kanal ölçeklendirme k·a+b₀")]

MODULE = {
    "id": 28, "slug": "mathchannels", "name": "Mathematical & Derived Channel Engine", "tr": "Matematiksel ve türetilmiş kanallar",
    "category": "signal",
    "summary": "Kanal aritmetiği, güvenli (ast beyaz listeli) kullanıcı formülleri, birim dönüştürme ve sanal kanal tanımları.",
    "features": ["Kanal toplama", "Kanal çıkarma", "Kanal çarpma", "Kanal bölme", "Kanal ortalaması", "Kanal farkı",
                 "Kanal entegrasyonu", "Kanal türevi", "Kanal geciktirme", "Kanal ölçeklendirme", "Birim dönüştürme",
                 "Kullanıcı formülleri", "Koşullu hesaplama", "Multi-channel Formula", "Real-time Derived Channels",
                 "Virtual Channel Creation", "Formula Validation", "Formula History"],
    "tools": [
        {"id": "ops", "title": "Temel kanal işlemleri", "params": [
            P.source(default="gen:sine"), P.source("source2", "Kanal b", "gen:triangle"), *P.gen(),
            P.sel("op", "İşlem", OPS, "sum"), P.num("k", "k (ölçek / gecikme örnek)", 2, -1e6, 1e6),
            P.num("b0", "b₀ (ofset)", 0, -1e6, 1e6)]},
        {"id": "formula", "title": "Formül değerlendirici (a, b, c kanalları)", "mutates": True, "params": [
            P.source(default="gen:pulse"), P.source("source2", "b", "gen:sine"), P.source("source3", "c", "gen:sine"),
            *D.gen_params(freq=25, noise=0, fs=2000, duration=2),
            P.text("expr", "Formül", "rpm_from_pulses(a, ppr)"), P.text("consts", "Sabitler (ad=değer,...)", "ppr=1"),
            P.bool("validate_only", "Yalnız doğrula", False)]},
        {"id": "units", "title": "Birim dönüştürme", "params": [
            P.source(default="gen:sine"), *P.gen(), P.text("from_unit", "Kaynak birim", "g"), P.text("to_unit", "Hedef birim", "m/s2")]},
        {"id": "virtual", "title": "Sanal kanal tanımları", "mutates": True, "params": [
            P.sel("action", "İşlem", [("list", "Listele"), ("save", "Kaydet"), ("delete", "Sil"), ("evaluate", "Değerlendir"),
                                      ("history", "Formül geçmişi")], "list"),
            P.text("name", "Ad", "rpm"), P.text("expr", "Formül", "rpm_from_pulses(a, 1)"), P.text("unit", "Birim", "rpm"),
            P.source(default="gen:pulse"), P.source("source2", "b", "gen:sine"), *D.gen_params(freq=25, noise=0, fs=2000, duration=2)]},
    ],
}


def _consts(text):
    out = {}
    for kv in str(text or "").split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            try:
                out[k.strip()] = float(v)
            except ValueError:
                raise ValueError(f"Sabit sayı olmalı: {kv}")
    return out


def _env(ctx, p, keys=("source", "source2", "source3")):
    names, sim, fs, t = {}, False, None, None
    for nm, key in zip("abc", keys):
        if key in p and p[key]:
            try:
                s = ctx.signal(p, key)
            except ValueError:
                if nm == "a":
                    raise
                continue
            n = len(s["v"])
            if fs is None:
                fs, t = s["fs"], s["t"]
            names[nm] = np.resize(s["v"], len(t)) if n != len(t) else s["v"]
            sim = sim or s["simulated"]
    names.update({"t": t, "fs": float(fs), "pi": float(np.pi), "e": float(np.e)})
    return names, fs, t, sim


def evaluate(expr, names, fs):
    y = D.safe_eval(expr, names, {**D.math_funcs(), **D.signal_funcs(fs)})
    y = np.asarray(y, float)
    return y * np.ones(len(names["t"])) if y.ndim == 0 else y


def run(tool, p, ctx):
    if tool == "units":
        a, b = p["from_unit"].strip(), p["to_unit"].strip()
        for u in (a, b):
            if u not in UNITS:
                raise ValueError(f"Bilinmeyen birim: {u}. Desteklenen: {', '.join(UNITS)}")
        if UNITS[a][0] != UNITS[b][0]:
            raise ValueError(f"Birimler uyumsuz: {a} ({UNITS[a][0]}) → {b} ({UNITS[b][0]})")
        s = ctx.signal(p)
        fa, oa = UNITS[a][1:]; fb, ob = UNITS[b][1:]
        y = ((s["v"] * fa + oa) - ob) / fb
        return R.result(kpis=[R.kpi("Çarpan (b→hedef, ofsetsiz)", fa / fb), R.kpi("Giriş RMS", D.rms(s["v"]), a), R.kpi("Çıkış RMS", D.rms(y), b),
                              R.kpi("1 " + a, float((fa + oa - ob) / fb), b)],
                        charts=[R.line("Dönüştürülmüş sinyal", s["t"], {a: s["v"], b: y}, "Zaman (s)", "")],
                        tables=[R.table("Desteklenen birimler", ["Birim", "Büyüklük"], [[k, v[0]] for k, v in UNITS.items()])],
                        simulated=s["simulated"])
    if tool == "ops":
        nm, fs, t, sim = _env(ctx, p, ("source", "source2"))
        a, b = nm["a"], nm.get("b", nm["a"]); k = p["k"]; op = p["op"]
        f = D.signal_funcs(fs)
        y = {"sum": a + b, "sub": a - b, "mul": a * b, "div": np.divide(a, b, out=np.full_like(a, np.nan), where=np.abs(b) > 1e-12),
             "mean": (a + b) / 2, "diff": np.r_[0, np.diff(a)], "integ": a,
             "deriv": f["diff"](a), "delay": f["delay"](a, k), "scale": k * a + p["b0"]}[op]
        if op == "integ":
            y = np.concatenate([[0], np.cumsum(0.5 * (a[1:] + a[:-1]) / fs)])
        return R.result(kpis=[R.kpi("Çıkış RMS", D.rms(y)), R.kpi("Çıkış tepe", float(np.nanmax(np.abs(y)))), R.kpi("Çıkış ortalama", float(np.nanmean(y)))],
                        charts=[R.line(dict(OPS)[op], t, {"a": a, "b": b, "çıkış": y}, "Zaman (s)", "")], simulated=sim)
    if tool == "formula":
        nm, fs, t, sim = _env(ctx, p)
        nm.update(_consts(p["consts"]))
        tree, uv, uf = D.check_expr(p["expr"], nm, {**D.math_funcs(), **D.signal_funcs(fs)})
        info = [["Kullanılan değişkenler", ", ".join(sorted(uv)) or "-"], ["Kullanılan işlevler", ", ".join(sorted(uf)) or "-"],
                ["Düğüm sayısı", sum(1 for _ in ast.walk(tree))]]
        if p["validate_only"]:
            return R.result(kpis=[R.kpi("Doğrulama", "geçerli", "", "ok")], tables=[R.table("Formül doğrulama", ["Alan", "Değer"], info)],
                            notes=["Yalnızca beyaz listedeki işlev/operatörler kabul edilir; eval/exec/özellik erişimi yoktur."])
        y = evaluate(p["expr"], nm, fs)
        ctx.store("formula_history").add({"expr": p["expr"], "consts": p["consts"], "source": p["source"], "mean": float(np.nanmean(y))})
        return R.result(kpis=[R.kpi("Ortalama", float(np.nanmean(y))), R.kpi("RMS", D.rms(y[np.isfinite(y)])),
                              R.kpi("Min", float(np.nanmin(y))), R.kpi("Maks", float(np.nanmax(y)))],
                        charts=[R.line("Türetilmiş kanal: " + p["expr"], t, {"sonuç": y, "a": nm["a"]}, "Zaman (s)", "")],
                        tables=[R.table("Formül çözümlemesi", ["Alan", "Değer"], info)],
                        notes=["İşlevler: " + ", ".join(sorted({**D.math_funcs(), **D.signal_funcs(fs)}))], data={"derived": y[:20000]}, simulated=sim)
    if tool == "virtual":
        st = ctx.store("virtual_channels"); a = p["action"]; rows = st.all()
        if a == "save":
            if not p["name"].strip():
                raise ValueError("Ad gerekli")
            nm, fs, t, _ = _env(ctx, p, ("source", "source2"))
            D.check_expr(p["expr"], {**nm, "c": nm["a"]}, {**D.math_funcs(), **D.signal_funcs(fs)})
            old = next((r for r in rows if r.get("name") == p["name"]), None)
            patch = {"name": p["name"], "expr": p["expr"], "unit": p["unit"]}
            st.update(old["id"], patch) if old else st.add(patch)
            return R.result(notes=[f"Sanal kanal '{p['name']}' kaydedildi."], kpis=[R.kpi("Sanal kanal sayısı", len(st.all()))])
        if a == "delete":
            r = next((r for r in rows if r.get("name") == p["name"]), None)
            return R.result(notes=["Silindi." if r and st.delete(r["id"]) else "Kayıt bulunamadı."])
        if a == "history":
            h = ctx.store("formula_history").all()[-50:]
            return R.result(kpis=[R.kpi("Kayıt", len(h))], tables=[R.table("Formül geçmişi", ["Zaman", "Formül", "Sabitler", "Ortalama"],
                                                                         [[r["created"], r["expr"], r["consts"], r["mean"]] for r in h])],
                            notes=[] if h else ["Geçmiş boş."])
        if a == "evaluate":
            if not rows:
                return R.result(notes=["Kayıtlı sanal kanal yok; önce 'Kaydet'."])
            nm, fs, t, sim = _env(ctx, p, ("source", "source2"))
            ser, tb = {}, []
            for r in rows:
                y = evaluate(r["expr"], {**nm, "c": nm["a"]}, fs); ser[r["name"]] = y
                tb.append([r["name"], r["expr"], r.get("unit"), float(np.nanmean(y)), D.rms(y)])
            return R.result(kpis=[R.kpi("Değerlendirilen kanal", len(rows))], charts=[R.line("Sanal kanallar", t, ser, "Zaman (s)", "")],
                            tables=[R.table("Sanal kanallar", ["Ad", "Formül", "Birim", "Ortalama", "RMS"], tb)],
                            notes=["Kaynak olarak canlı kanal (live:<id>) seçilirse son pencere üzerinde gerçek zamanlı türetilir."], simulated=sim)
        return R.result(kpis=[R.kpi("Sanal kanal sayısı", len(rows))],
                        tables=[R.table("Sanal kanal tanımları", ["Ad", "Formül", "Birim"], [[r["name"], r["expr"], r.get("unit")] for r in rows])],
                        notes=["Tanımlar depoda tutulur; motora kalıcı kanal olarak eklenmez (LabEngine'de türetilmiş kanal API'si yok), istenen kaynak üzerinde anında değerlendirilir."])
    raise KeyError(tool)
