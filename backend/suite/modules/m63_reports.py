"""63 — Advanced Report Designer: gerçek modül hesaplarından HTML/Excel rapor, sürümleme."""
import base64
import html
import time
from pathlib import Path

import numpy as np

from backend.suite import contract
from backend.suite.contract import P, R

# tür -> (Türkçe ad, [(modül, araç|None=ilk araç)])
TYPES = {
    "measurement": ("Ölçüm raporu", [("statistics", "describe"), ("timedomain", "stats")]),
    "oscilloscope": ("Osiloskop raporu", [("measurements", None), ("timedomain", "edges")]),
    "signal": ("Sinyal analizi raporu", [("fft", "spectrum"), ("timedomain", "stats"), ("statistics", "describe")]),
    "fft": ("FFT raporu", [("fft", "spectrum"), ("fft", "harmonics"), ("fft", "psd")]),
    "vibration": ("Titreşim raporu", [("vibration", "overall"), ("vibration", "spectrum")]),
    "modal": ("Modal analiz raporu", [("impact", "impact"), ("fft", "spectrum")]),
    "impact": ("Darbe testi raporu", [("impact", "impact"), ("impact", "srs")]),
    "calibration": ("Kalibrasyon raporu", [("calibration", None), ("uncertainty", None)]),
    "uncertainty": ("Belirsizlik raporu", [("uncertainty", None)]),
    "acceptance": ("Test kabul raporu", [("acceptance", None)]),
    "statistical": ("İstatistik raporu", [("statistics", "describe"), ("statistics", "distribution"), ("spc", None)]),
    "experiment": ("Deney raporu", [("statistics", "describe"), ("fft", "spectrum")]),
    "comparison": ("Çoklu deney karşılaştırma", [("comparison", None), ("statistics", "describe")]),
    "hardware": ("Donanım performans raporu", [("hardware", "health"), ("profiler", "budget"), ("integrity", "score")]),
}

MODULE = {
    "id": 63, "slug": "reports", "name": "Advanced Report Designer", "tr": "Profesyonel raporlama", "category": "data",
    "summary": "Rapor türüne göre gerçek modül hesaplarını çalıştırıp SVG grafikli HTML rapor üretir; Excel dışa aktarım ve sürümleme.",
    "features": ["Measurement Report", "Oscilloscope Report", "Signal Analysis Report", "FFT Report", "Vibration Report",
                 "Modal Analysis Report", "Impact Test Report", "Calibration Report", "Uncertainty Report",
                 "Test Acceptance Report", "Statistical Report", "Experiment Report",
                 "Multi-Experiment Comparison Report", "Hardware Performance Report", "Dynamic Report Templates",
                 "Automatic Graph Insertion", "Automatic Tables", "Measurement Summary", "Hardware Information",
                 "Sensor Specifications", "Calibration Information", "Measurement Conditions", "Processing Parameters",
                 "Statistical Results", "Measurement Uncertainty", "Data Quality Results", "Test Pass/Fail Results",
                 "Researcher Information", "Custom Logo", "plan:PDF Export", "Excel Export", "HTML Export",
                 "Report Versioning"],
    "tools": [
        {"id": "templates", "title": "Rapor şablonları", "params": []},
        {"id": "build", "title": "Rapor oluştur", "mutates": True,
         "params": [P.sel("type", "Rapor türü", [(k, v[0]) for k, v in TYPES.items()], "signal"),
                    P.text("title", "Başlık", "Ölçüm Raporu"), P.text("researcher", "Araştırmacı", ""),
                    P.text("logo", "Logo (dosya yolu veya metin)", ""),
                    P.text("sections", "Özel bölümler (modül.araç, virgülle; boş = şablon)", ""),
                    P.num("rms_limit", "Kabul sınırı RMS (0 = yok)", 0, 0, 1e9),
                    P.source(default="gen:multitone"), *P.gen()]},
        {"id": "versions", "title": "Rapor sürümleri", "params": []},
        {"id": "export", "title": "Dışa aktar (HTML/Excel)", "mutates": True,
         "params": [P.text("report_id", "Rapor kimliği (boş = son)", ""),
                    P.sel("format", "Biçim", [("xlsx", "Excel"), ("html", "HTML")], "xlsx")]},
    ],
}

COLORS = ["#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed"]


def _svg(ch, w=560, h=240):
    if ch["type"] == "heatmap":
        return "<p><i>(ısı haritası grafiği HTML'e gömülmedi)</i></p>"
    ml, mr, mt, mb = 52, 10, 22, 34
    series = ch["series"]
    if ch["type"] == "bar":
        xs = np.arange(len(ch["labels"]), dtype=float)
    else:
        xs = np.asarray(ch["x"], float)
    ys = [np.asarray([np.nan if v is None else v for v in s["y"]], float) for s in series]
    allv = np.concatenate(ys) if ys else np.array([0.0])
    allv = allv[np.isfinite(allv)]
    if len(allv) == 0 or len(xs) == 0:
        return ""
    x0, x1 = float(np.min(xs)), float(np.max(xs)); y0, y1 = float(allv.min()), float(allv.max())
    if ch["type"] == "bar":
        y0 = min(y0, 0.0); x0 -= .5; x1 += .5
    x1 = x1 if x1 > x0 else x0 + 1; y1 = y1 if y1 > y0 else y0 + 1
    sx = lambda x: ml + (x - x0) / (x1 - x0) * (w - ml - mr)
    sy = lambda y: h - mb - (y - y0) / (y1 - y0) * (h - mt - mb)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
         f'style="background:#fff;border:1px solid #ddd">',
         f'<text x="{w/2}" y="14" text-anchor="middle" font-size="12" font-weight="bold">{html.escape(str(ch["title"]))}</text>',
         f'<rect x="{ml}" y="{mt}" width="{w-ml-mr}" height="{h-mt-mb}" fill="none" stroke="#999"/>']
    for k in range(5):
        yv = y0 + (y1 - y0) * k / 4; xv = x0 + (x1 - x0) * k / 4
        o.append(f'<text x="{ml-4}" y="{sy(yv)+3:.1f}" text-anchor="end" font-size="9">{yv:.3g}</text>')
        if ch["type"] != "bar":
            o.append(f'<text x="{sx(xv):.1f}" y="{h-mb+12}" text-anchor="middle" font-size="9">{xv:.3g}</text>')
    if ch["type"] == "bar":
        bw = (w - ml - mr) / len(xs) * .7
        for i, lab in enumerate(ch["labels"]):
            yv = ys[0][i]
            if np.isfinite(yv):
                top, bot = sorted((sy(yv), sy(0.0)))
                o.append(f'<rect x="{sx(i)-bw/2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{max(bot-top,.5):.1f}" fill="{COLORS[0]}"/>')
            o.append(f'<text x="{sx(i):.1f}" y="{h-mb+12}" text-anchor="middle" font-size="8">{html.escape(str(lab))[:8]}</text>')
    else:
        for si, y in enumerate(ys):
            col = COLORS[si % len(COLORS)]
            if ch["type"] == "scatter":
                o += [f'<circle cx="{sx(a):.1f}" cy="{sy(b):.1f}" r="2" fill="{col}"/>' for a, b in zip(xs, y) if np.isfinite(b)]
            else:
                pts = " ".join(f"{sx(a):.1f},{sy(b):.1f}" for a, b in zip(xs, y) if np.isfinite(b))
                o.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="1.2"/>')
    o.append(f'<text x="{w/2}" y="{h-4}" text-anchor="middle" font-size="10">{html.escape(str(ch.get("xlabel","")))}</text>')
    o.append(f'<text x="10" y="{h/2}" font-size="10" transform="rotate(-90 10 {h/2})">{html.escape(str(ch.get("ylabel","")))}</text></svg>')
    return "".join(o)


def _tbl(cols, rows):
    e = html.escape
    th = "".join(f"<th>{e(str(c))}</th>" for c in cols)
    tr = "".join("<tr>" + "".join(f"<td>{e(_f(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{tr}</table>"


def _f(x):
    return "—" if x is None else (f"{x:.6g}" if isinstance(x, float) else str(x))


def _logo(spec):
    if not spec:
        return ""
    try:
        pth = Path(spec)
        if pth.is_file() and pth.suffix.lower() in (".png", ".jpg", ".jpeg", ".svg"):
            mime = "image/svg+xml" if pth.suffix.lower() == ".svg" else "image/" + pth.suffix.lower()[1:].replace("jpg", "jpeg")
            return f'<img src="data:{mime};base64,{base64.b64encode(pth.read_bytes()).decode()}" style="height:48px">'
    except OSError:
        pass
    return f'<b style="font-size:20px">{html.escape(spec)}</b>'


def _sections(rtype, custom, reg):
    if custom.strip():
        out = []
        for s in custom.split(","):
            m, _, t = s.strip().partition(".")
            out.append((m, t or None))
        return out
    return TYPES[rtype][1]


def _compute(ctx, p, spec_list):
    """-> (sections, notes). Yalnız kayıtlı modüller çağrılır; olmayan/hatalı bölüm nota yazılır."""
    mods = ctx.registry.mods
    keep = {k: v for k, v in p.items() if k not in ("type", "title", "researcher", "logo", "sections", "rms_limit")}
    secs, notes = [], []
    for slug, tool in spec_list:
        if slug not in mods:
            notes.append(f"Modül yok, bölüm atlandı: {slug}"); continue
        tools = [t["id"] for t in mods[slug].MODULE["tools"]]
        tool = tool if tool in tools else tools[0]
        use = {pp["name"]: keep[pp["name"]] for t in mods[slug].MODULE["tools"] if t["id"] == tool
               for pp in t["params"] if pp["name"] in keep}
        try:
            r = ctx.call(slug, tool, use)
        except Exception as e:
            notes.append(f"{slug}.{tool} çalışmadı: {e}"); continue
        secs.append({"module": slug, "tool": tool, "title": f"{mods[slug].MODULE['tr']} — {tool}", "params": use, "result": r})
    return secs, notes


def _build(p, ctx):
    rtype = p["type"]
    if rtype not in TYPES:
        raise ValueError("Bilinmeyen rapor türü.")
    s = ctx.signal(p)
    v = np.asarray(s["v"], float)
    secs, notes = _compute(ctx, p, _sections(rtype, str(p["sections"]), ctx.registry))
    rms = float(np.sqrt(np.mean(v ** 2)))
    summary = [["Örnek sayısı", len(v)], ["Süre (s)", float(len(v) / s["fs"])], ["Ortalama", float(v.mean())],
               ["RMS", rms], ["Std", float(v.std())], ["Tepe-tepe", float(v.max() - v.min())]]
    quality = [["NaN/Inf", int((~np.isfinite(v)).sum())],
               ["Kırpma (|x|≥%99.9 maks.)", int((np.abs(v) >= 0.999 * np.abs(v).max()).sum())],
               ["Örnekleme (Hz)", float(s["fs"])]]
    cond = [["Kaynak", str(p["source"])], ["Sinyal adı", s["name"]], ["Birim", s["unit"]],
            ["Sentetik", "evet" if s["simulated"] else "hayır"], ["Tarih", time.strftime("%Y-%m-%d %H:%M:%S")]]
    chan = []
    if str(p["source"]).startswith("live:"):
        try:
            ch = next(c for c in ctx.live_channels() if c["id"] == str(p["source"])[5:])
            chan = [["Kanal", ch["name"]], ["Cihaz", ch.get("device")], ["Kalibrasyon sensörü", ch.get("calibration_sensor")],
                    ["Tür", ch.get("kind")], ["fs (Hz)", ch["fs"]]]
        except StopIteration:
            pass
    passfail = None
    lim = float(p["rms_limit"])
    if lim > 0:
        passfail = ["GEÇTİ" if rms <= lim else "KALDI", rms, lim]
    return {"signal": s, "sections": secs, "notes": notes, "summary": summary, "quality": quality, "cond": cond,
            "chan": chan, "passfail": passfail, "rms": rms}


def _html(rec, d):
    e = html.escape
    o = [f'<!doctype html><html lang="tr"><meta charset="utf-8"><title>{e(rec["title"])}</title>'
         '<style>body{font:14px sans-serif;max-width:900px;margin:24px auto;color:#222}table{border-collapse:collapse;margin:8px 0}'
         'td,th{border:1px solid #ccc;padding:3px 8px;font-size:12px}th{background:#f0f2f5}h2{border-bottom:2px solid #2563eb}'
         '.pass{color:#059669}.fail{color:#dc2626}.sim{background:#fff3cd;padding:4px 8px}</style><body>',
         f'<div style="display:flex;justify-content:space-between">{_logo(rec["logo"])}<span>Sürüm v{rec["version"]}</span></div>',
         f'<h1>{e(rec["title"])}</h1><p>{e(TYPES[rec["type"]][0])} · Araştırmacı: {e(rec["researcher"] or "—")} · {rec["created"]}</p>']
    if d["signal"]["simulated"]:
        o.append('<p class="sim">Veri SENTETİK (sanal) kaynaktan; gerçek ölçüm değildir.</p>')
    o.append("<h2>Ölçüm özeti</h2>" + _tbl(["Büyüklük", "Değer"], d["summary"]))
    o.append("<h2>Ölçüm koşulları</h2>" + _tbl(["Alan", "Değer"], d["cond"]))
    if d["chan"]:
        o.append("<h2>Donanım / sensör bilgisi</h2>" + _tbl(["Alan", "Değer"], d["chan"]))
    o.append("<h2>Veri kalitesi</h2>" + _tbl(["Ölçüt", "Değer"], d["quality"]))
    if d["passfail"]:
        pf = d["passfail"]
        o.append(f'<h2>Kabul sonucu</h2><p class="{"pass" if pf[0]=="GEÇTİ" else "fail"}"><b>{pf[0]}</b> — RMS {pf[1]:.4g} / sınır {pf[2]:.4g}</p>')
    for sc in d["sections"]:
        r = sc["result"]
        o.append(f"<h2>{e(sc['title'])}</h2>")
        o.append("<p><b>İşleme parametreleri:</b> " + e(", ".join(f"{k}={_f(v)}" for k, v in sc["params"].items())) + "</p>")
        if r["kpis"]:
            o.append(_tbl(["Gösterge", "Değer", "Birim"], [[k["label"], k["value"], k["unit"]] for k in r["kpis"]]))
        o += [_svg(c) for c in r["charts"]]
        o += [f"<h3>{e(t['title'])}</h3>" + _tbl(t["columns"], t["rows"][:60]) for t in r["tables"]]
        o += [f"<p><i>{e(n)}</i></p>" for n in r["notes"][:3]]
    o += [f"<p><i>{e(n)}</i></p>" for n in d["notes"]]
    o.append("<p><small>Bu rapor akreditasyon belgesi değildir.</small></p></body></html>")
    return "".join(o)


def _rdir():
    d = Path(contract.STORE_DIR) / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _xlsx(rec, d, path):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Özet"
    ws.append([rec["title"]]); ws.append(["Tür", rec["type"], "Sürüm", rec["version"]]); ws.append([])
    for name, rows in (("Özet", d["summary"]), ("Koşullar", d["cond"]), ("Kalite", d["quality"])):
        ws.append([name]); [ws.append(r) for r in rows]; ws.append([])
    for i, sc in enumerate(d["sections"]):
        w = wb.create_sheet(f"{i+1}-{sc['module']}"[:31])
        for k in sc["result"]["kpis"]:
            w.append([k["label"], k["value"], k["unit"]])
        for t in sc["result"]["tables"]:
            w.append([]); w.append([t["title"]]); w.append(t["columns"]); [w.append(list(r)) for r in t["rows"]]
    wb.save(path)


def run(tool, p, ctx):
    st = ctx.store("reports")
    if tool == "templates":
        return R.result(kpis=[R.kpi("Şablon sayısı", len(TYPES))],
                        tables=[R.table("Rapor şablonları", ["Tür", "Ad", "Bölümler", "Hazır"],
                                        [[k, v[0], ", ".join(f"{m}.{t or '*'}" for m, t in v[1]),
                                          sum(m in ctx.registry.mods for m, _ in v[1])] for k, v in TYPES.items()])],
                        notes=["Özel bölüm: 'modül.araç' listesi build aracına verilebilir."])
    if tool == "build":
        d = _build(p, ctx)
        title = str(p["title"]).strip() or "Rapor"
        ver = 1 + sum(1 for r in st.all() if r.get("title") == title)
        rec = {"title": title, "type": p["type"], "version": ver, "researcher": str(p["researcher"]),
               "logo": str(p["logo"]), "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        rid = st.add({**rec, "file": "", "rms": d["rms"]})["id"]
        path = _rdir() / f"{rid}.html"
        path.write_text(_html(rec, d), "utf-8")
        st.update(rid, {"file": str(path)})
        return R.result(kpis=[R.kpi("Rapor kimliği", rid), R.kpi("Sürüm", ver), R.kpi("Bölüm sayısı", len(d["sections"])),
                              R.kpi("RMS", d["rms"], d["signal"]["unit"], None if not d["passfail"] else
                                    ("ok" if d["passfail"][0] == "GEÇTİ" else "alarm"))],
                        tables=[R.table("Dosya", ["Yol"], [[str(path)]]), R.table("Özet", ["Büyüklük", "Değer"], d["summary"])],
                        notes=d["notes"] + ["PDF için HTML dosyasını tarayıcıdan yazdırın (PDF kütüphanesi yok)."],
                        data={"id": rid, "file": str(path)}, simulated=d["signal"]["simulated"])
    if tool == "versions":
        rows = sorted(st.all(), key=lambda r: (r["title"], r["version"]))
        return R.result(kpis=[R.kpi("Rapor sayısı", len(rows))],
                        tables=[R.table("Sürümler", ["Kimlik", "Başlık", "Sürüm", "Tür", "Tarih", "Dosya"],
                                        [[r["id"], r["title"], r["version"], r["type"], r["created"], r.get("file")] for r in rows])],
                        notes=[] if rows else ["Henüz rapor yok; 'Rapor oluştur' aracını çalıştırın."])
    if tool == "export":
        rows = st.all()
        if not rows:
            run("build", {**{pp["name"]: pp["default"] for t in MODULE["tools"] if t["id"] == "build" for pp in t["params"]}}, ctx)
            rows = st.all()
        rid = str(p["report_id"]).strip()
        rec = st.get(rid) if rid else rows[-1]
        if not rec:
            raise ValueError(f"Rapor bulunamadı: {rid}")
        if p["format"] == "html":
            return R.result(tables=[R.table("HTML", ["Yol"], [[rec["file"]]])], data={"file": rec["file"]})
        bp = {pp["name"]: pp["default"] for t in MODULE["tools"] if t["id"] == "build" for pp in t["params"]}
        bp["type"] = rec["type"]
        d = _build(bp, ctx)
        out = _rdir() / f"{rec['id']}.xlsx"
        _xlsx(rec, d, out)
        return R.result(kpis=[R.kpi("Sayfa sayısı", 1 + len(d["sections"]))], tables=[R.table("Excel", ["Yol"], [[str(out)]])],
                        notes=["Excel içeriği varsayılan sinyal kaynağıyla yeniden hesaplanır."], data={"file": str(out)}, simulated=True)
    raise KeyError(tool)
