"""06 — Channel Configuration Studio."""
import ast
import re

import numpy as np

from backend.suite.contract import P, R

ESP32_ADC = {36: ("ADC1", 0), 37: ("ADC1", 1), 38: ("ADC1", 2), 39: ("ADC1", 3), 32: ("ADC1", 4), 33: ("ADC1", 5), 34: ("ADC1", 6), 35: ("ADC1", 7),
             4: ("ADC2", 0), 0: ("ADC2", 1), 2: ("ADC2", 2), 15: ("ADC2", 3), 13: ("ADC2", 4), 12: ("ADC2", 5), 14: ("ADC2", 6),
             27: ("ADC2", 7), 25: ("ADC2", 8), 26: ("ADC2", 9)}
INPUT_ONLY = {34, 35, 36, 39}          # GPIO34-39 yalnız giriş (36/39 = VP/VN)
DAC_PINS = {25: "DAC1", 26: "DAC2"}
TYPES = [("AI", "Analog Input Channel"), ("AO", "Analog Output Channel"), ("DI", "Digital Input Channel"), ("DO", "Digital Output Channel")]
TEMPLATES = {
    "piezo_gpio34": {"name": "Piezo", "type": "AI", "mode": "single", "pin": 34, "unit": "mV", "adc_bits": 12, "vmin": 0, "vmax": 3.3, "fs": 1000.0,
                     "gain": 1000.0, "offset": 0.0, "color": "#e4572e", "group": "ESP32", "sensor": "piezo_disk27", "description": "ESP32 GPIO34 piezo girişi"},
    "hall_drv5055": {"name": "Hall", "type": "AI", "mode": "single", "pin": 35, "unit": "mT", "adc_bits": 12, "vmin": 0, "vmax": 3.3, "fs": 500.0,
                     "gain": 10.0, "offset": -25.0, "color": "#2e86ab", "group": "ESP32", "sensor": "drv5055z1", "description": "DRV5055: mT = (V − 2.5)/0.1"},
    "ads1115_diff": {"name": "Köprü", "type": "AI", "mode": "differential", "pin": 0, "unit": "mV", "adc_bits": 16, "vmin": -0.256, "vmax": 0.256, "fs": 128.0,
                     "gain": 1000.0, "offset": 0.0, "color": "#3bb273", "group": "ADS1115", "sensor": "lc5kg", "description": "ADS1115 AIN0-AIN1, ±0.256 V"},
}

MODULE = {
    "id": 6, "slug": "channels", "name": "Channel Configuration Studio", "tr": "Kanal yapılandırma stüdyosu", "category": "hardware",
    "summary": "AI/AO/DI/DO kanal tanımı, ESP32 GPIO34 gibi fiziksel giriş eşleme, ölçekleme, ADC LSB hesabı, sanal kanal ve şablonlar.",
    "features": ["Analog Input Channel", "hw:Analog Output Channel", "Digital Input Channel", "hw:Digital Output Channel",
                 "Differential Input", "Single-ended Input", "Kanal isimlendirme", "Kanal gruplandırma", "Kanal birimleri",
                 "Ölçeklendirme", "ADC çözünürlüğü", "Kanal başına örnekleme ayarı", "Kanal etkinleştirme/devre dışı bırakma",
                 "Kanal aralığı", "Kanal renkleri", "Fiziksel giriş eşleştirmesi", "Sensör eşleştirmesi", "Kanal açıklamaları",
                 "Sanal kanal tanımlama", "Kanal yapılandırma şablonları"],
    "tools": [
        {"id": "configure", "title": "Kanal tanımla ve doğrula", "mutates": True,
         "params": [P.text("name", "Kanal adı", "Piezo"), P.sel("type", "Tür", TYPES, "AI"),
                    P.sel("mode", "Giriş modu", [("single", "Single-ended"), ("differential", "Differential")], "single"),
                    P.int("pin", "Fiziksel giriş (ESP32 GPIO)", 34, 0, 39), P.text("unit", "Birim", "mV"), P.int("adc_bits", "ADC çözünürlüğü", 12, 1, 32, "bit"),
                    P.num("vmin", "Aralık min", 0, -100, 100, "V"), P.num("vmax", "Aralık max", 3.3, -100, 100, "V"),
                    P.num("fs", "Örnekleme", 1000, 0.001, 1e7, "Hz"), P.num("gain", "Ölçek çarpanı (birim/V)", 1000, -1e9, 1e9),
                    P.num("offset", "Ölçek ofseti (birim)", 0, -1e9, 1e9), P.bool("enabled", "Etkin", True),
                    P.text("color", "Renk", "#e4572e"), P.text("group", "Grup", "ESP32"), P.text("sensor", "Sensör kimliği", "piezo_disk27"),
                    P.text("description", "Açıklama", "ESP32 GPIO34 analog giriş"), P.bool("save", "Kaydet", False)]},
        {"id": "mapping", "title": "Fiziksel giriş eşleme tablosu (ESP32 ADC)",
         "params": [P.text("pins", "GPIO listesi", "34,35,25,12"), P.bool("wifi", "Wi-Fi kullanılıyor", False)]},
        {"id": "virtual", "title": "Sanal kanal (formül)",
         "params": [P.source("source", "Kanal a", "gen:sine"), P.source("source2", "Kanal b", "gen:square"), *P.gen(),
                    P.text("expr", "İfade (a, b, sin, sqrt, abs...)", "a*0.5 + b*0.5")]},
        {"id": "templates", "title": "Yapılandırma şablonları ve kayıtlı kanallar", "mutates": True,
         "params": [P.sel("action", "İşlem", [("list", "Listele"), ("apply", "Şablonu kayıtlı kanala uygula")], "list"),
                    P.sel("template", "Şablon", [(k, k) for k in TEMPLATES], "piezo_gpio34")]},
    ],
}

_OK = {ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub, ast.UAdd, ast.Call,
       ast.Name, ast.Load, ast.Constant, ast.Mod}
_FN = {"sin": np.sin, "cos": np.cos, "sqrt": np.sqrt, "abs": np.abs, "exp": np.exp, "log": np.log, "tanh": np.tanh}


def safe_eval(expr, env):
    tree = ast.parse(expr, mode="eval")
    for n in ast.walk(tree):
        if type(n) not in _OK:
            raise ValueError(f"İfadede izin verilmeyen öğe: {type(n).__name__}")
        if isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in _FN):
            raise ValueError("Yalnız şu fonksiyonlar: " + ", ".join(_FN))
        if isinstance(n, ast.Name) and n.id not in env and n.id not in _FN:
            raise ValueError(f"Bilinmeyen ad: {n.id}")
    return eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}}, {**_FN, **env})


def validate(c):
    """Kanal tanımını doğrula -> (hatalar, uyarılar). ESP32 pin kuralları."""
    err, warn = [], []
    if not str(c["name"]).strip():
        err.append("Kanal adı boş.")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(c["color"])):
        err.append("Renk #RRGGBB olmalı.")
    if c["vmax"] <= c["vmin"]:
        err.append("Aralık max > min olmalı.")
    pin = int(c["pin"])
    if c["type"] == "AI":
        if pin not in ESP32_ADC:
            err.append(f"GPIO{pin} ESP32'de ADC girişi değil.")
        elif c["mode"] == "differential":
            warn.append("ESP32 yerleşik ADC'si diferansiyel değil; diferansiyel için ADS1115 gibi harici ADC kullanın.")
        if c["vmax"] > 3.3 and pin in ESP32_ADC:
            warn.append("ESP32 ADC girişi ≤ 3.3 V; üstü için bölücü gerekir.")
    elif c["type"] == "AO" and pin not in DAC_PINS:
        err.append("ESP32 DAC yalnız GPIO25/26.")
    elif c["type"] in ("DO",) and pin in INPUT_ONLY:
        err.append(f"GPIO{pin} yalnız giriş (çıkış olamaz).")
    return err, warn


def run(tool, p, ctx):
    if tool == "configure":
        err, warn = validate(p)
        if err:
            raise ValueError(" ".join(err))
        lsb = (p["vmax"] - p["vmin"]) / (2 ** int(p["adc_bits"]))
        row = {k: p[k] for k in ("name", "type", "mode", "pin", "unit", "adc_bits", "vmin", "vmax", "fs", "gain", "offset", "enabled",
                                 "color", "group", "sensor", "description")}
        pin = int(p["pin"]); m = ESP32_ADC.get(pin)
        if p["save"]:
            ctx.store("channel_cfg").add(row)
        v = np.array([p["vmin"], (p["vmin"] + p["vmax"]) / 2, p["vmax"]])
        phys = v * p["gain"] + p["offset"]
        return R.result(
            kpis=[R.kpi("ADC LSB", lsb * 1e3, "mV", "ok"), R.kpi("Ölçek aralığı", f"{phys[0]:.4g} … {phys[2]:.4g}", p["unit"]),
                  R.kpi("Fiziksel giriş", f"GPIO{pin} → {m[0]}_CH{m[1]}" if m else f"GPIO{pin}"),
                  R.kpi("Durum", "etkin" if p["enabled"] else "devre dışı", "", "ok" if p["enabled"] else "warn")],
            tables=[R.table("Kanal tanımı", ["Alan", "Değer"], [[k, str(v)] for k, v in row.items()])],
            charts=[R.line("Ölçekleme doğrusu", [v[0], v[2]], {p["unit"]: [phys[0], phys[2]]}, "Gerilim (V)", p["unit"])],
            notes=warn + (["Kanal kaydedildi."] if p["save"] else []))
    if tool == "mapping":
        try:
            pins = [int(x) for x in str(p["pins"]).split(",") if x.strip()]
        except ValueError:
            raise ValueError("GPIO listesi tamsayı olmalı (örn. 34,35).")
        rows = []
        for g in pins:
            m = ESP32_ADC.get(g)
            note = []
            if m and m[0] == "ADC2" and p["wifi"]:
                note.append("Wi-Fi açıkken ADC2 kullanılamaz")
            if g in INPUT_ONLY:
                note.append("yalnız giriş")
            if g in DAC_PINS:
                note.append(DAC_PINS[g])
            rows.append([f"GPIO{g}", f"{m[0]}_CH{m[1]}" if m else "ADC yok", "; ".join(note) or "uygun"])
        return R.result(kpis=[R.kpi("GPIO34", "ADC1_CH6 (giriş-yalnız)"), R.kpi("Çakışan/sorunlu", sum(r[2] != "uygun" and "DAC" not in r[2] for r in rows))],
                        tables=[R.table("Eşleme", ["Pin", "ADC kanalı", "Not"], rows)],
                        notes=["Eşleme ESP32 (WROOM-32) belgesine göredir; farklı kart/çip için doğrulayın."])
    if tool == "virtual":
        a, b = ctx.signal(p), ctx.signal(p, "source2")
        n = min(len(a["v"]), len(b["v"]))
        y = np.asarray(safe_eval(str(p["expr"]), {"a": a["v"][:n], "b": b["v"][:n]}), float) * np.ones(n)
        return R.result(kpis=[R.kpi("Ortalama", float(y.mean())), R.kpi("RMS", float(np.sqrt(np.mean(y ** 2)))), R.kpi("Örnek", n)],
                        charts=[R.line("Sanal kanal", a["t"][:n], {"a": a["v"][:n], "b": b["v"][:n], "sanal": y}, "t (s)", "")],
                        simulated=a["simulated"] or b["simulated"])
    if tool == "templates":
        st = ctx.store("channel_cfg")
        if p["action"] == "apply":
            st.add({**TEMPLATES[p["template"]], "template": p["template"], "enabled": True})
        return R.result(tables=[R.table("Şablonlar", ["Ad", "Tür", "Mod", "Pin", "Birim", "ADC", "fs", "Ölçek", "Ofset", "Sensör"],
                                        [[k, v["type"], v["mode"], v["pin"], v["unit"], v["adc_bits"], v["fs"], v["gain"], v["offset"], v["sensor"]] for k, v in TEMPLATES.items()]),
                                R.table("Kayıtlı kanallar", ["ID", "Ad", "Tür", "Pin", "Grup", "Etkin", "Renk"],
                                        [[c["id"], c["name"], c["type"], c["pin"], c["group"], c.get("enabled"), c["color"]] for c in st.all()])])
    raise KeyError(tool)
