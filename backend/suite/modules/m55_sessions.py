"""55 — Measurement Session Manager."""
import json
import time

from backend.lab import sensorcal
from backend.suite.contract import P, R
from backend.suite.modules._common3 import data_dir, feats, now, safe_name, sha256, tool

ACTIONS = [("note", "Not ekle"), ("tag", "Etiket ekle"), ("end", "Bitir"), ("lock", "Kilitle"), ("unlock", "Kilidi aç"), ("archive", "Arşivle"),
           ("restore", "Arşivden geri yükle"), ("duplicate", "Çoğalt"), ("delete", "Sil")]

MODULE = {
    "id": 55, "slug": "sessions", "name": "Measurement Session Manager", "tr": "Ölçüm oturum yöneticisi", "category": "data",
    "summary": "Oturum kimliği, başlangıç/bitiş, kanal-donanım-kalibrasyon-işleme anlık görüntüleri, etiket, kilit, arşiv, çoğaltma ve arama.",
    "features": feats(
        "New Measurement Session; Session ID; Session Start/End Time; Session Metadata; Sensor Configuration Snapshot; "
        "Hardware Configuration Snapshot; Channel Configuration Snapshot; Calibration Snapshot; Processing Configuration Snapshot; "
        "Session Notes; Session Tags; Session Lock; Session Archive; Session Restore; Session Duplication; Session History; "
        "Session Export; Session Search"),
    "tools": [
        tool("new", "Yeni ölçüm oturumu (anlık görüntülerle)",
             [P.text("name", "Oturum adı", "deneme_oturumu"), P.text("operator", "Operatör", "operator"), P.text("project", "Proje", "genel"),
              P.text("tags", "Etiketler (virgülle)", "test"), P.text("notes", "Not", ""), P.text("processing", "İşleme yapılandırması (JSON)", '{"window": "hann", "filter": "none"}')], mutates=True),
        tool("manage", "Oturum işlemleri: not · etiket · kilit · arşiv · çoğalt",
             [P.text("session_id", "Oturum kimliği ('last' = son)", "last"), P.sel("action", "İşlem", ACTIONS, "note"), P.text("text", "Metin / etiket", "kontrol edildi")], mutates=True),
        tool("browse", "Oturum ara ve listele",
             [P.text("query", "Arama metni", ""), P.text("tag", "Etiket", ""), P.sel("status", "Durum", [("any", "Hepsi"), ("active", "Etkin"), ("ended", "Bitti"), ("archived", "Arşivde")], "any")]),
        tool("export", "Oturumu JSON olarak dışa aktar", [P.text("session_id", "Oturum kimliği ('last' = son)", "last")], mutates=True),
    ],
}


def _snap(ctx):
    ch = [{k: c.get(k) for k in ("id", "name", "unit", "fs", "device", "calibration_sensor", "simulated")} for c in ctx.live_channels()]
    try:
        hw = [{k: d.get(k) for k in ("id", "name", "type", "status", "simulated") if k in d} for d in ctx.engine.hardware.status()]
    except Exception:
        hw = []
    cals = [{k: c[k] for k in ("sensor_id", "degree", "created", "coefficients")} for c in sensorcal.list_calibrations()]
    return ch, hw, cals


def _find(st, sid):
    rows = st.all()
    if not rows:
        return None
    if sid == "last":
        return rows[-1]
    r = next((x for x in rows if x["id"] == sid or x.get("session_id") == sid), None)
    if r is None:
        raise ValueError(f"Oturum bulunamadı: {sid}")
    return r


def _hist(r, what):
    return (r.get("history") or []) + [{"t": now(), "event": what}]


def run(tool_id, p, ctx):
    st = ctx.store("measurement_sessions")
    if tool_id == "new":
        try:
            proc = json.loads(p["processing"] or "{}")
        except ValueError:
            raise ValueError("İşleme yapılandırması geçerli JSON olmalı.")
        ch, hw, cals = _snap(ctx); n = len(st.all()) + 1; sid = f"S{time.strftime('%Y%m%d-%H%M%S')}-{n:03d}"
        r = st.add({"session_id": sid, "name": p["name"], "operator": p["operator"], "project": p["project"], "tags": [t.strip() for t in p["tags"].split(",") if t.strip()],
                    "notes": [p["notes"]] if p["notes"] else [], "status": "active", "locked": False, "start": now(), "end": None,
                    "snapshot": {"channels": ch, "hardware": hw, "calibration": cals, "processing": proc},
                    "history": [{"t": now(), "event": "oluşturuldu"}]})
        return R.result(kpis=[R.kpi("Oturum kimliği", sid), R.kpi("Kanal anlık görüntüsü", len(ch)), R.kpi("Donanım", len(hw)), R.kpi("Kalibrasyon", len(cals))],
                        data={"id": r["id"], "session_id": sid, "channels": len(ch)}, notes=["Anlık görüntüler oturum açıldığı andaki canlı motor yapılandırmasıdır."])
    if tool_id == "manage":
        r = _find(st, p["session_id"])
        if r is None:
            return R.result(notes=["Henüz oturum yok; önce 'Yeni oturum' aracını çalıştırın."], data={"n": 0})
        a = p["action"]
        if r.get("status") == "archived" and a != "restore":
            raise ValueError("Arşivdeki oturum yalnızca geri yüklenebilir.")
        if r.get("locked") and a not in ("unlock", "duplicate"):
            raise ValueError("Oturum kilitli; önce kilidi açın.")
        patch = {}
        if a == "note":
            patch = {"notes": r["notes"] + [p["text"]]}
        elif a == "tag":
            patch = {"tags": sorted(set(r["tags"]) | {p["text"]})}
        elif a == "end":
            patch = {"status": "ended", "end": now()}
        elif a == "lock":
            patch = {"locked": True}
        elif a == "unlock":
            patch = {"locked": False}
        elif a == "archive":
            patch = {"status": "archived"}
        elif a == "restore":
            patch = {"status": "ended" if r.get("end") else "active"}
        elif a == "duplicate":
            cp = {k: v for k, v in r.items() if k not in ("id", "created", "session_id")}
            cp.update(session_id=r["session_id"] + "-kopya", status="active", locked=False, start=now(), end=None, history=[{"t": now(), "event": f"{r['session_id']} oturumundan çoğaltıldı"}])
            n = st.add(cp)
            return R.result(kpis=[R.kpi("Yeni oturum", n["session_id"])], data={"session_id": n["session_id"]})
        elif a == "delete":
            st.delete(r["id"]); return R.result(kpis=[R.kpi("Silindi", r["session_id"])], data={"deleted": True})
        patch["history"] = _hist(r, a + (f": {p['text']}" if a in ("note", "tag") else ""))
        n = st.update(r["id"], patch)
        return R.result(kpis=[R.kpi("Oturum", n["session_id"]), R.kpi("Durum", n["status"]), R.kpi("Kilit", "evet" if n["locked"] else "hayır")],
                        tables=[R.table("Oturum geçmişi", ["Zaman", "Olay"], [[h["t"], h["event"]] for h in n["history"]])], data={"status": n["status"], "locked": n["locked"], "tags": n["tags"]})
    if tool_id == "browse":
        q = p["query"].lower(); rows = []
        for r in st.all():
            hay = " ".join([r["name"], r["operator"], r["project"], " ".join(r["tags"]), " ".join(r["notes"])]).lower()
            if (q and q not in hay) or (p["tag"] and p["tag"] not in r["tags"]) or (p["status"] != "any" and r["status"] != p["status"]):
                continue
            rows.append([r["session_id"], r["name"], r["project"], r["operator"], ", ".join(r["tags"]), r["status"], "kilitli" if r["locked"] else "", r["start"], r["end"] or ""])
        return R.result(kpis=[R.kpi("Eşleşen oturum", len(rows)), R.kpi("Toplam", len(st.all()))],
                        tables=[R.table("Oturumlar", ["Kimlik", "Ad", "Proje", "Operatör", "Etiket", "Durum", "Kilit", "Başlangıç", "Bitiş"], rows)], data={"n": len(rows)})
    if tool_id == "export":
        r = _find(st, p["session_id"])
        if r is None:
            return R.result(notes=["Dışa aktarılacak oturum yok."], data={"n": 0})
        b = json.dumps(r, ensure_ascii=False, indent=1).encode(); f = data_dir("exports") / f"session_{safe_name(r['session_id'])}.json"; f.write_bytes(b)
        return R.result(kpis=[R.kpi("Dosya", f.name), R.kpi("SHA-256", sha256(b)[:16] + "…"), R.kpi("Boyut", len(b), "B")], data={"path": str(f), "sha256": sha256(b)}, notes=[f"Yazıldı: {f}"])
    raise KeyError(tool_id)
