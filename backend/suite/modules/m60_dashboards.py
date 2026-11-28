"""60 — Dashboard & Visualization Designer (arka uç: düzen kaydı/doğrulama + widget verisi)."""
import json
import os

import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, peak_freq, rms, tool

WIDGETS = [("oscilloscope", "Oscilloscope"), ("fft", "FFT Spectrum"), ("spectrogram", "Spectrogram"), ("waterfall", "Waterfall"), ("numeric", "Numeric Display"), ("gauge", "Gauge"),
           ("rpm", "RPM Indicator"), ("temperature", "Temperature Indicator"), ("pressure", "Pressure Indicator"), ("meter", "Digital Meter"), ("histogram", "Histogram"), ("xy", "XY Plot"),
           ("polar", "Polar Plot"), ("vector", "Vector Diagram"), ("trend", "Trend Chart"), ("alarm", "Alarm Indicator"), ("device", "Device Status"), ("channel", "Channel Status"),
           ("quality", "Data Quality Indicator"), ("system", "CPU/RAM Monitor"), ("recording", "Recording Status")]
TEMPLATES = {
    "vibration": [("oscilloscope", 0, 0, 6, 4), ("fft", 6, 0, 6, 4), ("numeric", 0, 4, 3, 2), ("gauge", 3, 4, 3, 2), ("alarm", 6, 4, 3, 2), ("quality", 9, 4, 3, 2)],
    "status": [("device", 0, 0, 4, 4), ("channel", 4, 0, 4, 4), ("system", 8, 0, 4, 2), ("recording", 8, 2, 4, 2)],
    "process": [("trend", 0, 0, 8, 4), ("temperature", 8, 0, 4, 2), ("pressure", 8, 2, 4, 2), ("histogram", 0, 4, 6, 3), ("rpm", 6, 4, 6, 3)]}
COLS = 12

MODULE = {
    "id": 60, "slug": "dashboards", "name": "Dashboard & Visualization Designer", "tr": "Pano ve görselleştirme tasarımcısı", "category": "data",
    "summary": "Çok sayfalı 12 sütunlu ızgara düzenlerini kaydet/yükle/doğrula, şablonlar ve 21 widget türü için veri üretimi (canlı/çevrimdışı).",
    "features": feats(
        "; ".join(n for _, n in WIDGETS) + "; plan:Drag & Drop; plan:Widget Resizing; Widget Configuration; Multiple Dashboard Pages; Custom Layouts; Grid System; "
        "plan:Multi-Monitor Support; Dashboard Templates; Save/Load Layout; plan:Full-screen Dashboard; Live/Offline Dashboard"),
    "tools": [
        tool("layout", "Düzen: kaydet · yükle · doğrula · şablon",
             [P.sel("action", "İşlem", [("list", "Listele"), ("template", "Şablondan oluştur ve kaydet"), ("save", "JSON'dan kaydet"), ("load", "Yükle/doğrula"), ("delete", "Sil")], "list"),
              P.text("name", "Düzen adı", "pano1"), P.sel("template", "Şablon", [(k, k) for k in TEMPLATES], "vibration"),
              P.text("json", "Düzen JSON (sayfalar → widget: id,type,x,y,w,h,config)", json.dumps({"pages": [{"name": "Ana", "widgets": [{"id": "w1", "type": "gauge", "x": 0, "y": 0, "w": 3, "h": 2, "config": {"min": 0, "max": 10}}]}]}), True)],
             mutates=True),
        tool("render", "Widget verisi üret (canlı kaynak veya sentetik)",
             [P.sel("widget", "Widget", WIDGETS, "oscilloscope"), P.source(default="gen:sine"), *G(freq=50, amp=1, noise=0.02, fs=2000, duration=1), P.num("lo", "Gösterge alt", 0, -1e9, 1e9),
              P.num("hi", "Gösterge üst", 1, -1e9, 1e9), P.num("alarm_hi", "Alarm üst eşiği", 0.9, -1e9, 1e9)]),
    ],
}


def validate(layout):
    errs = []; npages = 0; nw = 0
    for pg in layout.get("pages", []):
        npages += 1; occ = {}
        for w in pg.get("widgets", []):
            nw += 1
            if w.get("type") not in dict(WIDGETS):
                errs.append(f"{pg.get('name')}/{w.get('id')}: bilinmeyen widget '{w.get('type')}'"); continue
            try:
                x, y, ww, h = (int(w[k]) for k in ("x", "y", "w", "h"))
            except (KeyError, ValueError, TypeError):
                errs.append(f"{w.get('id')}: x,y,w,h tamsayı olmalı"); continue
            if x < 0 or y < 0 or ww < 1 or h < 1 or x + ww > COLS:
                errs.append(f"{w.get('id')}: ızgara dışı (sütun sınırı {COLS})"); continue
            for i in range(x, x + ww):
                for j in range(y, y + h):
                    if (i, j) in occ:
                        errs.append(f"{w.get('id')}: {occ[(i, j)]} ile çakışıyor"); break
                    occ[(i, j)] = w.get("id")
                else:
                    continue
                break
    if not npages:
        errs.append("En az bir sayfa gerekir")
    return errs, npages, nw


def run(tool_id, p, ctx):
    if tool_id == "layout":
        st = ctx.store("dashboards"); a = p["action"]
        if a in ("template", "save"):
            if a == "template":
                lay = {"pages": [{"name": p["template"], "widgets": [{"id": f"w{i + 1}", "type": t, "x": x, "y": y, "w": w, "h": h, "config": {}} for i, (t, x, y, w, h) in enumerate(TEMPLATES[p["template"]])]}]}
            else:
                try:
                    lay = json.loads(p["json"])
                except ValueError:
                    raise ValueError("Düzen geçerli JSON olmalı.")
            errs, npg, nw = validate(lay)
            if errs:
                raise ValueError("Düzen geçersiz: " + "; ".join(errs[:3]))
            for r in st.all():
                if r["name"] == p["name"]:
                    st.delete(r["id"])
            st.add({"name": p["name"], "layout": lay}); return R.result(kpis=[R.kpi("Kaydedildi", p["name"]), R.kpi("Sayfa", npg), R.kpi("Widget", nw)], data={"pages": npg, "widgets": nw})
        if a == "delete":
            ok = any(r["name"] == p["name"] and st.delete(r["id"]) for r in st.all()); return R.result(kpis=[R.kpi("Silindi", "evet" if ok else "bulunamadı")], data={"deleted": ok})
        if a == "load":
            r = next((x for x in st.all() if x["name"] == p["name"]), None)
            if r is None:
                raise ValueError("Düzen bulunamadı.")
            errs, npg, nw = validate(r["layout"]); return R.result(kpis=[R.kpi("Sayfa", npg), R.kpi("Widget", nw), R.kpi("Doğrulama", "temiz" if not errs else f"{len(errs)} sorun")], notes=[json.dumps(r["layout"], ensure_ascii=False)], data={"layout": r["layout"], "errors": errs})
        rows = st.all()
        return R.result(kpis=[R.kpi("Kayıtlı düzen", len(rows))], tables=[R.table("Düzenler", ["Ad", "Sayfa", "Widget"], [[r["name"], len(r["layout"]["pages"]), sum(len(pg["widgets"]) for pg in r["layout"]["pages"])] for r in rows]),
                                                                       R.table("Şablonlar", ["Ad", "Widget"], [[k, ", ".join(w[0] for w in v)] for k, v in TEMPLATES.items()])], data={"n": len(rows)})
    if tool_id == "render":
        wd = p["widget"]; live = str(p["source"]).startswith("live:")
        if wd == "device":
            try:
                hw = ctx.engine.hardware.status()
            except Exception:
                hw = []
            return R.result(kpis=[R.kpi("Cihaz", len(hw)), R.kpi("Bağlı", sum(d.get("status") == "connected" for d in hw))], tables=[R.table("Cihazlar", ["Ad", "Durum"], [[d.get("name", d.get("id")), d.get("status")] for d in hw])], data={"n": len(hw)})
        if wd == "channel":
            ch = ctx.live_channels(); return R.result(kpis=[R.kpi("Kanal", len(ch)), R.kpi("Etkin", sum(bool(c.get("active")) for c in ch))],
                                                       tables=[R.table("Kanallar", ["Kimlik", "Ad", "fs", "Etkin", "Sanal"], [[c["id"], c["name"], c["fs"], c.get("active"), c.get("simulated")] for c in ch])], data={"n": len(ch)})
        if wd == "system":
            try:
                import psutil
                cpu = psutil.cpu_percent(interval=0.05); mem = psutil.virtual_memory().percent
            except Exception:
                cpu = os.getloadavg()[0] * 100 / (os.cpu_count() or 1); mem = None
            return R.result(kpis=[R.kpi("CPU", cpu, "%"), R.kpi("RAM", mem, "%")], data={"cpu": cpu, "mem": mem})
        if wd == "recording":
            act = [r for r in ctx.store("measurement_sessions").all() if r.get("status") == "active"]
            return R.result(kpis=[R.kpi("Etkin oturum (Oturum yöneticisi)", len(act))], notes=["Kayıt durumu modül-55 oturumlarından türetilir; donanım kaydı göstergesi değildir."], data={"active": len(act)})
        s = ctx.signal(p); v, t, fs = s["v"], s["t"], s["fs"]; sim = s["simulated"]; r_ = rms(v); pf = peak_freq(v, fs); res = None
        if wd == "oscilloscope":
            res = R.result(charts=[R.line("Osiloskop", t, {s["name"]: v}, "t (s)", s["unit"])], kpis=[R.kpi("Tepe-tepe", float(np.ptp(v)))])
        elif wd == "fft":
            f = np.fft.rfftfreq(len(v), 1 / fs); res = R.result(charts=[R.line("FFT", f, {"dB": 20 * np.log10(2 * np.abs(np.fft.rfft((v - v.mean()) * np.hanning(len(v)))) / np.hanning(len(v)).sum() + 1e-12)}, "Hz", "dB")], kpis=[R.kpi("Tepe", pf, "Hz")])
        elif wd in ("spectrogram", "waterfall"):
            f, tt, S = sps.spectrogram(v, fs, nperseg=min(256, len(v) // 4)); res = R.result(charts=[R.heatmap("Spektrogram", tt, f, 10 * np.log10(S + 1e-20), "t (s)", "Hz", "dB")])
        elif wd in ("numeric", "meter", "temperature", "pressure"):
            res = R.result(kpis=[R.kpi({"temperature": "Sıcaklık", "pressure": "Basınç"}.get(wd, "Değer"), float(v[-1]), s["unit"]), R.kpi("Ortalama", float(v.mean())), R.kpi("RMS", r_)])
        elif wd == "gauge":
            frac = float(np.clip((v[-1] - p["lo"]) / ((p["hi"] - p["lo"]) or 1), 0, 1)); res = R.result(kpis=[R.kpi("Gösterge", frac * 100, "%"), R.kpi("Değer", float(v[-1]))], data={"fraction": frac})
        elif wd == "rpm":
            res = R.result(kpis=[R.kpi("Devir (baskın frekans × 60)", pf * 60, "dev/dak")])
        elif wd == "histogram":
            h, e = np.histogram(v, 30); res = R.result(charts=[R.bar("Histogram", [f"{(a + b) / 2:.3g}" for a, b in zip(e[:-1], e[1:])], h)])
        elif wd == "xy":
            res = R.result(charts=[R.line("XY", v[:-5], {"v(t+5)": v[5:]}, "v(t)", "", "scatter")])
        elif wd in ("polar", "vector"):
            k = int(round(pf * len(v) / fs)); X = np.fft.rfft(v)[k]; ph = float(np.degrees(np.angle(X))); mg = float(2 * abs(X) / len(v))
            res = R.result(kpis=[R.kpi("Genlik", mg), R.kpi("Faz", ph, "°")], charts=[R.line("Fazör", [0, mg * np.cos(np.radians(ph))], {"y": [0, mg * np.sin(np.radians(ph))]}, "Re", "Im", "scatter")])
        elif wd == "trend":
            n = len(v) // 20 * 20; res = R.result(charts=[R.line("Trend (RMS)", np.arange(20), {"RMS": [rms(c) for c in v[:n].reshape(20, -1)]}, "Pencere")])
        elif wd == "alarm":
            al = bool(np.max(np.abs(v)) > p["alarm_hi"]); res = R.result(kpis=[R.kpi("Alarm", "AKTİF" if al else "normal", "", "alarm" if al else "ok")], data={"alarm": al})
        elif wd == "quality":
            nan = float((~np.isfinite(v)).mean()); clip = float((np.abs(v) >= np.max(np.abs(v)) * 0.9999).mean()); res = R.result(kpis=[R.kpi("Geçersiz örnek", nan * 100, "%"), R.kpi("Kırpılma", clip * 100, "%"), R.kpi("Kalite", "iyi" if nan == 0 and clip < 0.01 else "şüpheli")])
        res["simulated"] = sim; res["notes"] = ["Çevrimdışı/sentetik veri." if not live else "Canlı kanal verisi."]; res["data"] = {**res.get("data", {}), "widget": wd, "live": live}
        return res
    raise KeyError(tool_id)
