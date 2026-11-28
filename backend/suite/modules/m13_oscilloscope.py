"""13 — Digital Oscilloscope (ekran modeli: tetik, zaman/gerilim ölçeği, kuplaj, yakınlaştırma, kalıcılık)."""
import math

import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

MODULE = {
    "id": 13, "slug": "oscilloscope", "name": "Digital Oscilloscope", "tr": "Dijital osiloskop", "category": "live",
    "summary": "İki kanallı osiloskop: tetik (Auto/Normal/Single), zaman ve gerilim ölçeği, AC/DC, autoscale, zoom/pan, sonsuz kalıcılık ve CSV dışa aktarma.",
    "view": "osiloskop",
    "features": ["Multiple Channel Waveforms", "Real-time waveform", "Auto Trigger", "Normal Trigger", "Single Trigger", "Timebase Selection",
                 "Vertical Scale", "Horizontal Scale", "AC/DC Coupling", "Voltage Range", "Autoscale", "Zoom", "Pan", "Infinite Persistence",
                 "Waveform Overlay", "Freeze Acquisition", "Single Capture", "Multi-channel Display", "plan:Grid Configuration",
                 "Channel Enable/Disable", "Live/Offline Mode", "plan:Full-screen Mode", "Waveform Screenshot", "Graph Export"],
    "tools": [
        {"id": "scope", "title": "Ekran: dalga biçimi, tetik, ölçek, zoom/pan",
         "params": [P.source("source", "Kanal 1", "gen:sine"), P.source("source2", "Kanal 2 (offline = gen:..., canlı = live:...)", "gen:square"), *P.gen(),
                    P.bool("ch1", "Kanal 1 etkin", True), P.bool("ch2", "Kanal 2 etkin", True),
                    P.sel("coupling", "Kuplaj", [("DC", "DC"), ("AC", "AC")], "DC"), P.num("sec_div", "Zaman/div", 0.005, 1e-6, 100, "s"),
                    P.int("div_x", "Yatay div", 10, 4, 20), P.num("volts_div", "Gerilim/div (0 = autoscale)", 0, 0, 1e6, "V"), P.int("div_y", "Dikey div", 8, 4, 16),
                    P.num("vrange", "Gerilim aralığı (±, 0=sınırsız)", 0, 0, 1e6, "V"),
                    P.sel("trig_mode", "Tetik modu", [("auto", "Auto"), ("normal", "Normal"), ("single", "Single")], "auto"),
                    P.sel("edge", "Kenar", [("rising", "Yükselen"), ("falling", "Düşen")], "rising"), P.num("level", "Tetik seviyesi", 0, -1e6, 1e6, "V"),
                    P.num("zoom", "Zoom (×)", 1, 1, 1000), P.num("pan_s", "Pan (kaydırma)", 0, -100, 100, "s"), P.bool("freeze", "Edinimi dondur", False)]},
        {"id": "persistence", "title": "Sonsuz kalıcılık ve dalga biçimi bindirme",
         "params": [P.source(default="gen:sine"), *P.gen(), P.int("frames", "Çerçeve sayısı", 40, 2, 400), P.num("sec_div", "Zaman/div", 0.005, 1e-6, 100, "s"),
                    P.num("level", "Tetik seviyesi", 0, -1e6, 1e6, "V"), P.int("overlay", "Bindirilecek çerçeve", 5, 1, 20)]},
        {"id": "single", "title": "Tek yakalama (Single Capture)",
         "params": [P.source(default="gen:impact"), *P.gen(), P.num("level", "Seviye", 0.3, -1e6, 1e6), P.num("pre_div", "Ön tetik (div)", 2, 0, 10),
                    P.num("sec_div", "Zaman/div", 0.005, 1e-6, 100, "s"), P.int("div_x", "Yatay div", 10, 4, 20)]},
        {"id": "export", "title": "Grafik dışa aktarma (CSV)",
         "params": [P.source(default="gen:sine"), *P.gen(), P.int("max_rows", "Azami satır", 2000, 10, 100000)]},
    ],
}


def nice_vdiv(span, div_y):
    raw = span / max(div_y * 0.8, 1)
    if raw <= 0:
        return 1.0
    e = 10 ** math.floor(math.log10(raw)); m = raw / e
    return (1 if m <= 1 else 2 if m <= 2 else 5 if m <= 5 else 10) * e


def first_trigger(v, level, edge):
    if edge == "rising":
        idx = np.flatnonzero((v[:-1] < level) & (v[1:] >= level))
    else:
        idx = np.flatnonzero((v[:-1] > level) & (v[1:] <= level))
    return int(idx[0]) + 1 if len(idx) else None


def _prep(s, coupling):
    v = np.asarray(s["v"], float)
    if coupling == "AC":
        v = v - v.mean()
    return v


def run(tool, p, ctx):
    if tool == "scope":
        chans = []
        if p["ch1"]:
            chans.append(("CH1", ctx.signal(p, "source")))
        if p["ch2"]:
            chans.append(("CH2", ctx.signal(p, "source2")))
        if not chans:
            raise ValueError("En az bir kanal etkin olmalı.")
        fs = chans[0][1]["fs"]; ref = _prep(chans[0][1], p["coupling"])
        i0 = first_trigger(ref, p["level"], p["edge"])
        trig = i0 is not None
        if not trig:
            if p["trig_mode"] == "auto":
                i0 = 0
            else:
                return R.result(kpis=[R.kpi("Tetik", "YOK (bekleniyor)", "", "warn")], notes=[f"{p['trig_mode'].title()} modunda tetik koşulu oluşmadı; ekran önceki görüntüyü korur."],
                                simulated=any(s["simulated"] for _, s in chans))
        win = p["sec_div"] * p["div_x"]; span_s = win / p["zoom"]
        t_start = max(0.0, i0 / fs + p["pan_s"]); n0 = int(t_start * fs); n1 = n0 + max(2, int(span_s * fs))
        series, allv, tt = {}, [], None
        for name, s in chans:
            v = _prep(s, p["coupling"]); seg = v[n0:n1]
            if p["vrange"] > 0:
                seg = np.clip(seg, -p["vrange"], p["vrange"])
            if len(seg) > 1:
                series[name] = seg; allv.append(seg)
                if tt is None or len(seg) < len(tt):
                    tt = np.arange(len(seg)) / fs + t_start - i0 / fs
        if not allv:
            raise ValueError("Pan/zoom ekranı veri dışına taşıdı.")
        m = min(len(x) for x in allv); series = {k: x[:m] for k, x in series.items()}; tt = tt[:m]
        span = float(max(x.max() for x in allv) - min(x.min() for x in allv))
        vdiv = p["volts_div"] if p["volts_div"] > 0 else nice_vdiv(span, int(p["div_y"]))
        kp = [R.kpi("Tetik", "bulundu" if trig else "AUTO (zorlanmış)", "", "ok" if trig else "warn"), R.kpi("Zaman/div", p["sec_div"] / p["zoom"], "s"),
              R.kpi("Gerilim/div", vdiv, "V"), R.kpi("Ekran penceresi", span_s * 1e3, "ms"), R.kpi("Dondurulmuş", "evet" if p["freeze"] else "hayır")]
        for name, x in series.items():
            kp.append(R.kpi(f"{name} Vpp", float(x.max() - x.min()), "V"))
        return R.result(kpis=kp, charts=[R.line(f"Osiloskop ({p['div_x']} × {p['div_y']} div, {vdiv:g} V/div)", tt, series, "t (s)", "V")],
                        notes=["Grafik PNG olarak dışa aktarılabilir (genel sayfa); CSV için 'Grafik dışa aktarma' aracı."], simulated=any(s["simulated"] for _, s in chans))
    if tool == "persistence":
        s = ctx.signal(p); v = s["v"]; fs = s["fs"]; n = max(8, int(p["sec_div"] * 10 * fs)); frames = []
        i = 0
        while len(frames) < int(p["frames"]):
            idx = first_trigger(v[i:], p["level"], "rising")
            if idx is None:
                break
            a = i + idx
            if a + n > len(v):
                break
            frames.append(v[a:a + n]); i = a + n // 2
        if len(frames) < 2:
            raise ValueError("Yeterli tetik çerçevesi yok (seviye/süreyi artırın).")
        F = np.array(frames); t = np.arange(n) / fs
        vb = np.linspace(F.min(), F.max(), 60); H = np.zeros((60, n))
        for fr in F:
            H[np.clip(np.searchsorted(vb, fr) - 1, 0, 59), np.arange(n)] += 1
        ov = {f"çerçeve {k + 1}": F[k] for k in range(min(int(p["overlay"]), len(F)))}
        return R.result(kpis=[R.kpi("Birikmiş çerçeve", len(F)), R.kpi("Çerçeve süresi", n / fs * 1e3, "ms"), R.kpi("Çerçeveler arası σ (tepe)", float(np.std(F.max(1))), "V")],
                        charts=[R.heatmap("Sonsuz kalıcılık (yoğunluk)", t, vb, H, "t (s)", "V", "sayım"), R.line("Dalga biçimi bindirme", t, ov, "t (s)", "V")],
                        simulated=s["simulated"])
    if tool == "single":
        s = ctx.signal(p); v = s["v"]; fs = s["fs"]; n = int(p["sec_div"] * p["div_x"] * fs); pre = int(p["pre_div"] * p["sec_div"] * fs)
        i0 = first_trigger(v, p["level"], "rising")
        if i0 is None:
            return R.result(kpis=[R.kpi("Tek yakalama", "tetik bekliyor", "", "warn")], notes=["Seviyeyi aşan yükselen kenar bulunamadı."], simulated=s["simulated"])
        a = max(0, i0 - pre); seg = v[a:a + n]; t = (np.arange(len(seg)) + a - i0) / fs
        return R.result(kpis=[R.kpi("Tetik anı", i0 / fs, "s", "ok"), R.kpi("Vpp", float(seg.max() - seg.min()), "V"), R.kpi("Örnek", len(seg))],
                        charts=[R.line("Tek yakalama (t=0 tetik)", t, {s["name"]: seg}, "t (s)", "V")], simulated=s["simulated"])
    if tool == "export":
        s = ctx.signal(p); k = int(p["max_rows"]); step = max(1, len(s["v"]) // k)
        t, v = s["t"][::step][:k], s["v"][::step][:k]
        csv = "t_s,v\n" + "\n".join(f"{a:.9g},{b:.9g}" for a, b in zip(t, v))
        return R.result(kpis=[R.kpi("Satır", len(t)), R.kpi("Bayt", len(csv))], charts=[R.line("Dışa aktarılan veri", t, {s["name"]: v}, "t (s)", s["unit"])],
                        data={"csv": csv}, notes=["CSV 'data.csv' alanındadır; grafik PNG olarak genel sayfadan indirilir."], simulated=s["simulated"])
    raise KeyError(tool)
