"""58 — Experiment Notebook."""
import base64
import html
import shutil
from pathlib import Path

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, CSS, data_dir, feats, now, safe_name, sha256, svg_line, tool

FIELDS = [("objective", "Experiment Objective"), ("hypothesis", "Hypothesis"), ("method", "Experimental Method"), ("equipment", "Equipment List"),
          ("sensors", "Sensor Configuration"), ("conditions", "Measurement Conditions"), ("environment", "Environmental Conditions"),
          ("procedure", "Experiment Procedure"), ("observations", "Observations"), ("notes", "Technical Notes"), ("comments", "Researcher Comments")]
EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".txt", ".csv", ".md", ".json"}

MODULE = {
    "id": 58, "slug": "notebook", "name": "Experiment Notebook", "tr": "Deney defteri", "category": "data",
    "summary": "Deney amaç/hipotez/yöntem/ekipman kayıtları, sürümleme, ek (görsel, belge, grafik, sonuç), zaman çizelgesi ve HTML/Markdown dışa aktarma.",
    "features": feats("; ".join(n for _, n in FIELDS) + "; Image Attachments; Document Attachments; Graph Attachments; Result Attachments; Experiment Timeline; Notebook Versioning; Experiment Documentation Export"),
    "tools": [
        tool("entry", "Defter kaydı oluştur / güncelle (sürümlü)",
             [P.sel("action", "İşlem", [("create", "Yeni kayıt"), ("update", "Son kaydı güncelle")], "create"), P.text("title", "Başlık", "Titreşim deneyi"),
              *[P.text(k, n, d, True) for (k, n), d in zip(FIELDS, ["Rulman titreşimini ölç", "BPFO tepe oluşturur", "Hızlandırmalı ölçüm", "Piezo ivmeölçer, DAQ", "Kanal 1: ivme", "25 °C", "Nem %50", "1) Kur 2) Ölç", "Tepe 87 Hz", "", ""])]],
             mutates=True),
        tool("attach", "Ek ekle: görsel · belge · grafik · sonuç",
             [P.sel("kind", "Tür", [("graph", "Grafik (sinyalden SVG)"), ("result", "Sonuç (metin/JSON)"), ("image", "Görsel (dosya yolu)"), ("document", "Belge (dosya yolu)")], "graph"),
              P.text("path", "Dosya yolu (görsel/belge)", ""), P.text("text", "Sonuç metni / başlık", "RMS = 0.707 V"), P.source(default="gen:sine"), *G(duration=0.1)], mutates=True),
        tool("view", "Defter görünümü · zaman çizelgesi · sürüm farkı", [P.int("limit", "Kayıt", 10, 1, 100)]),
        tool("export", "Deney dokümantasyonunu dışa aktar (HTML)", [P.sel("format", "Biçim", [("html", "HTML"), ("md", "Markdown")], "html")], mutates=True),
    ],
}


def _last(ctx):
    rows = ctx.store("notebook").all()
    return rows[-1] if rows else None


def run(tool_id, p, ctx):
    st = ctx.store("notebook")
    if tool_id == "entry":
        vals = {k: p[k] for k, _ in FIELDS}
        if p["action"] == "create":
            r = st.add({"title": p["title"], **vals, "versions": [], "attachments": [], "timeline": [{"t": now(), "event": "oluşturuldu"}]})
        else:
            r = _last(ctx)
            if r is None:
                raise ValueError("Güncellenecek kayıt yok; önce yeni kayıt oluşturun.")
            snap = {k: r.get(k) for k in ["title"] + [f for f, _ in FIELDS]}; snap["t"] = now()
            r = st.update(r["id"], {"title": p["title"], **vals, "versions": r["versions"] + [snap], "timeline": r["timeline"] + [{"t": now(), "event": f"güncellendi (sürüm {len(r['versions']) + 2})"}]})
        return R.result(kpis=[R.kpi("Kayıt", r["id"]), R.kpi("Sürüm", len(r["versions"]) + 1), R.kpi("Alan", len(FIELDS))], data={"id": r["id"], "version": len(r["versions"]) + 1})
    if tool_id == "attach":
        r = _last(ctx)
        if r is None:
            return R.result(notes=["Ek eklemek için önce bir defter kaydı oluşturun."], data={"n": 0})
        d = data_dir("notebook", "attachments"); k = p["kind"]
        if k == "graph":
            s = ctx.signal(p); svg = svg_line(s["t"], {s["name"]: s["v"]}, p["text"] or "Grafik", xl="s"); b = svg.encode(); f = d / f"{sha256(b)[:12]}.svg"; f.write_bytes(b)
            att = {"kind": "graph", "file": f.name, "title": p["text"], "sha256": sha256(b)}
        elif k == "result":
            b = p["text"].encode(); f = d / f"{sha256(b)[:12]}.txt"; f.write_bytes(b); att = {"kind": "result", "file": f.name, "title": p["text"][:60], "sha256": sha256(b)}
        else:
            src = Path(p["path"]).expanduser()
            if not src.is_file() or src.suffix.lower() not in EXTS or src.stat().st_size > 10_000_000:
                raise ValueError("Geçerli bir dosya yolu girin (png/jpg/gif/svg/pdf/txt/csv/md/json, ≤10 MB).")
            b = src.read_bytes(); f = d / f"{sha256(b)[:12]}_{safe_name(src.stem)}{src.suffix.lower()}"; f.write_bytes(b); att = {"kind": k, "file": f.name, "title": src.name, "sha256": sha256(b)}
        st.update(r["id"], {"attachments": r["attachments"] + [att], "timeline": r["timeline"] + [{"t": now(), "event": f"ek: {k} {att['file']}"}]})
        return R.result(kpis=[R.kpi("Ek türü", k), R.kpi("Dosya", att["file"]), R.kpi("SHA-256", att["sha256"][:16] + "…")], data=att, simulated=(k == "graph" and s["simulated"]))
    if tool_id == "view":
        rows = st.all()[-int(p["limit"]):]
        if not rows:
            return R.result(notes=["Defterde kayıt yok."], data={"n": 0})
        tl = [[e["t"], r["title"], e["event"]] for r in rows for e in r["timeline"]]; diffs = []
        for r in rows:
            prev = r["versions"][-1] if r["versions"] else None
            if prev:
                for k, _ in FIELDS:
                    if prev.get(k) != r.get(k):
                        diffs.append([r["title"], k, str(prev.get(k))[:40], str(r.get(k))[:40]])
        return R.result(kpis=[R.kpi("Kayıt", len(rows)), R.kpi("Toplam ek", sum(len(r["attachments"]) for r in rows)), R.kpi("Değişen alan (son sürüm)", len(diffs))],
                        tables=[R.table("Kayıtlar", ["Kimlik", "Başlık", "Amaç", "Sürüm", "Ek"], [[r["id"], r["title"], r["objective"][:40], len(r["versions"]) + 1, len(r["attachments"])] for r in rows]),
                                R.table("Zaman çizelgesi", ["Zaman", "Kayıt", "Olay"], sorted(tl)), R.table("Sürüm farkı", ["Kayıt", "Alan", "Önce", "Sonra"], diffs)], data={"n": len(rows), "diffs": len(diffs)})
    if tool_id == "export":
        r = _last(ctx)
        if r is None:
            return R.result(notes=["Dışa aktarılacak kayıt yok."], data={"n": 0})
        d = data_dir("notebook", "attachments"); name = safe_name(r["title"])
        if p["format"] == "md":
            md = f"# {r['title']}\n\n" + "".join(f"## {n}\n{r[k]}\n\n" for k, n in FIELDS) + "## Ekler\n" + "".join(f"- {a['kind']}: {a['title']} ({a['file']})\n" for a in r["attachments"])
            f = data_dir("reports") / f"notebook_{name}.md"; f.write_text(md, "utf-8")
        else:
            e = html.escape; body = "".join(f"<h2>{n}</h2><p>{e(str(r[k]))}</p>" for k, n in FIELDS) + "<h2>Ekler</h2>"
            for a in r["attachments"]:
                fp = d / a["file"]
                if a["file"].endswith(".svg"):
                    body += fp.read_text("utf-8")
                elif a["file"].endswith((".png", ".jpg", ".jpeg", ".gif")):
                    body += f'<img style="max-width:100%" src="data:image/{fp.suffix[1:]};base64,{base64.b64encode(fp.read_bytes()).decode()}">'
                else:
                    body += f"<p>{e(a['kind'])}: {e(a['title'])} <small>({a['file']}, sha256 {a['sha256'][:12]})</small></p>"
            f = data_dir("reports") / f"notebook_{name}.html"; f.write_text(f"<!doctype html><meta charset=utf-8><style>{CSS}</style><h1>{e(r['title'])}</h1>{body}", "utf-8")
        return R.result(kpis=[R.kpi("Dosya", f.name), R.kpi("Ek", len(r["attachments"]))], data={"path": str(f)}, notes=[f"Yazıldı: {f}"])
    raise KeyError(tool_id)
