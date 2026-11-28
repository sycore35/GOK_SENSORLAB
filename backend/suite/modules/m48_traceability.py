"""48 — Metrological Traceability Manager."""
import datetime as dt
import math

from backend.suite.contract import P, R
from backend.suite.modules._common3 import feats, html_table, tool, write_html

KINDS = [("instrument", "Referans cihaz"), ("standard", "Referans standart"), ("certificate", "Sertifika")]


def status(valid_until, today, horizon=30):
    if not valid_until:
        return "tanımsız", None
    left = (dt.date.fromisoformat(valid_until) - today).days
    return ("GEÇERSİZ (süresi doldu)" if left < 0 else "yaklaşıyor" if left <= horizon else "geçerli"), left


def _valid_until(rec):
    if rec.get("valid_until"):
        return rec["valid_until"]
    if rec.get("cal_date") and rec.get("valid_months"):
        d = dt.date.fromisoformat(rec["cal_date"]); m = d.month - 1 + int(rec["valid_months"])
        y = d.year + m // 12; mo = m % 12 + 1
        return dt.date(y, mo, min(d.day, 28)).isoformat()
    return None


MODULE = {
    "id": 48, "slug": "traceability", "name": "Metrological Traceability Manager", "tr": "Metrolojik izlenebilirlik yöneticisi",
    "category": "metrology",
    "summary": "Referans cihaz/standart/sertifika kayıtları, kalibrasyon zinciri, belirsizlik zinciri ve geçerlilik takibi.",
    "features": feats(
        "Reference Instrument Registry; Reference Standard Database; Calibration Certificate Management; Calibration Chain; "
        "Reference Device Validity; Traceability History; Uncertainty Chain; Calibration Documentation; "
        "Certificate Expiration Tracking; Traceability Report"),
    "tools": [
        tool("list", "Kayıtları listele (cihaz · standart · sertifika)",
             [P.sel("kind", "Tür", KINDS, "instrument"), P.int("horizon", "Yaklaşma ufku", 30, 1, 3650, "gün")]),
        tool("edit", "Kayıt ekle / güncelle / sil",
             [P.sel("action", "İşlem", [("none", "Hiçbiri"), ("add", "Ekle"), ("delete", "Sil (kayıt kimliği)")], "none"),
              P.sel("kind", "Tür", KINDS, "instrument"), P.text("name", "Ad", "Referans multimetre"), P.text("serial", "Seri no", "DMM-0001"),
              P.text("cert_id", "Sertifika no", "CAL-2026-001"), P.text("cal_date", "Kalibrasyon tarihi (YYYY-AA-GG)", "2026-01-15"),
              P.int("valid_months", "Geçerlilik (ay)", 12, 1, 120), P.num("U", "Genişletilmiş belirsizlik (k=2)", 0.002, 0, 1e9),
              P.text("traced_to", "İzlendiği kayıt adı/üst birim", "Ulusal standart (UME)"), P.text("lab", "Kalibrasyon lab.", "Akredite lab"),
              P.text("doc", "Doküman yolu / not", ""), P.text("record_id", "Kayıt kimliği (silme)", "")], mutates=True),
        tool("chain", "Kalibrasyon zinciri ve belirsizlik zinciri",
             [P.text("start", "Başlangıç cihaz adı", "Referans multimetre"), P.num("k", "Kapsama faktörü", 2.0, 1, 4)]),
        tool("expiry", "Sertifika süresi ve cihaz geçerliliği",
             [P.int("horizon", "Ufuk", 60, 1, 3650, "gün"), P.text("today", "Bugün (boşsa sistem tarihi)", "")]),
        tool("report", "İzlenebilirlik raporu (HTML)", [P.text("title", "Başlık", "İzlenebilirlik Raporu")], mutates=True),
    ],
}


def _all(ctx, kind=None):
    rows = ctx.store("traceability").all()
    return [r for r in rows if kind in (None, r.get("kind"))]


def _log(ctx, what):
    ctx.store("traceability_history").add({"event": what})


def run(tool_id, p, ctx):
    today = dt.date.today()
    if tool_id == "list":
        rows = _all(ctx, p["kind"]); out = []
        for r in rows:
            st, left = status(_valid_until(r), today, p["horizon"])
            out.append([r["id"], r.get("name"), r.get("serial"), r.get("cert_id"), r.get("cal_date"), _valid_until(r), st, r.get("U")])
        hist = ctx.store("traceability_history").all()
        return R.result(kpis=[R.kpi("Kayıt", len(rows)), R.kpi("Geçersiz", sum("GEÇERSİZ" in o[6] for o in out), "", "alarm" if any("GEÇERSİZ" in o[6] for o in out) else "ok")],
                        tables=[R.table("Kayıtlar", ["ID", "Ad", "Seri", "Sertifika", "Kal. tarihi", "Geçerli (bitiş)", "Durum", "U"], out),
                                R.table("İzlenebilirlik geçmişi", ["Zaman", "Olay"], [[h["created"], h["event"]] for h in hist[-20:]])],
                        data={"n": len(rows)}, notes=[] if rows else ["Kayıt yok; 'Kayıt ekle' aracını kullanın."])
    if tool_id == "edit":
        st = ctx.store("traceability"); a = p["action"]
        if a == "add":
            dt.date.fromisoformat(p["cal_date"])
            r = st.add({k: p[k] for k in ("kind", "name", "serial", "cert_id", "cal_date", "valid_months", "U", "traced_to", "lab", "doc")})
            _log(ctx, f"eklendi: {p['kind']} {p['name']} ({p['cert_id']})")
        elif a == "delete":
            if not st.delete(p["record_id"]):
                raise ValueError("Kayıt bulunamadı.")
            _log(ctx, f"silindi: {p['record_id']}")
        return R.result(kpis=[R.kpi("Toplam kayıt", len(st.all()))], notes=["İşlem yapılmadı." if a == "none" else "Kayıt güncellendi."], data={"n": len(st.all())})
    if tool_id == "chain":
        rows = {r["name"]: r for r in _all(ctx)}
        cur = rows.get(p["start"]); chain = []; seen = set()
        if cur is None:
            # kayıt yoksa örnek zincir (açıkça işaretli)
            chain = [("Çalışma cihazı", 0.02), ("Referans multimetre", 0.002), ("Birincil standart", 0.0002)]; demo = True
        else:
            demo = False
            while cur and cur["name"] not in seen:
                chain.append((cur["name"], float(cur.get("U") or 0))); seen.add(cur["name"]); cur = rows.get(cur.get("traced_to"))
            tail = rows.get(chain[-1][0], {}).get("traced_to")
            if tail:
                chain.append((tail, 0.0))
        u = [U / p["k"] for _, U in chain]
        cum = [math.sqrt(sum(x * x for x in u[:i + 1])) for i in range(len(u))]
        return R.result(kpis=[R.kpi("Zincir halkası", len(chain)), R.kpi("Birleşik standart belirsizlik", cum[-1]), R.kpi("Genişletilmiş (k)", cum[-1] * p["k"])],
                        tables=[R.table("Zincir", ["Halka", "U", "u = U/k", "Kümülatif u"], [[n, U, x, c] for (n, U), x, c in zip(chain, u, cum)])],
                        data={"cum_u": cum[-1], "links": len(chain)},
                        notes=(["Kayıtlı cihaz bulunamadı: örnek zincir gösterildi."] if demo else []) + ["Belirsizlikler kareler toplamının karekökü ile birleştirilir (ilişkisiz varsayım)."])
    if tool_id == "expiry":
        td = dt.date.fromisoformat(p["today"]) if p["today"] else today; rows = []
        for r in _all(ctx):
            vu = _valid_until(r); st, left = status(vu, td, p["horizon"])
            if st != "geçerli":
                rows.append([r.get("name"), r.get("cert_id"), vu, left, st])
        return R.result(kpis=[R.kpi("Süresi dolan/yaklaşan", len(rows), "", "alarm" if any("GEÇERSİZ" in r[4] for r in rows) else "ok")],
                        tables=[R.table("Sertifika takibi", ["Ad", "Sertifika", "Bitiş", "Kalan gün", "Durum"], rows)], data={"n": len(rows)})
    if tool_id == "report":
        rows = _all(ctx)
        body = html_table(["Tür", "Ad", "Seri", "Sertifika", "Bitiş", "Durum", "U"],
                          [[r.get("kind"), r.get("name"), r.get("serial"), r.get("cert_id"), _valid_until(r), status(_valid_until(r), today)[0], r.get("U")] for r in rows])
        path = write_html("reports", "traceability_report", p["title"], body)
        return R.result(kpis=[R.kpi("Kayıt", len(rows))], notes=[f"Rapor yazıldı: {path}"], data={"path": str(path)})
    raise KeyError(tool_id)
