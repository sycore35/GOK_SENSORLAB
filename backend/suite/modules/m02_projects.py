"""02 — Project & Experiment Manager (JSON depo: projects / experiments / reports)."""
import json
import time
from collections import Counter

from backend.suite.contract import P, R

STATUSES = [("planned", "Planlandı"), ("running", "Çalışıyor"), ("completed", "Tamamlandı"), ("aborted", "İptal")]
PACTIONS = [("list", "Listele"), ("create", "Oluştur"), ("clone", "Kopyala"), ("archive", "Arşivle"), ("restore", "Arşivden çıkar")]
EACTIONS = [("list", "Listele"), ("add", "Deney ekle"), ("status", "Durum değiştir"), ("reuse_config", "Konfigürasyonu yeniden kullan"),
            ("link_live", "Canlı cihaz/sensörleri ilişkilendir")]

MODULE = {
    "id": 2, "slug": "projects", "name": "Project & Experiment Manager", "tr": "Proje ve deney yöneticisi",
    "category": "overview",
    "summary": "Ölçüm projeleri, deney kimlikleri, hipotez, cihaz/sensör ilişkileri, durum geçmişi, arşiv ve proje raporları.",
    "features": ["Yeni ölçüm projesi oluşturma", "Projeye deney ekleme", "Deney grupları", "Deney kategorileri",
                 "Deney kimliği (Experiment ID)", "Numune/prototip tanımlama", "Deney açıklaması",
                 "Deney hedefi ve hipotezi", "Kullanılan cihazların ilişkilendirilmesi",
                 "Kullanılan sensörlerin ilişkilendirilmesi", "Deney konfigürasyonu", "Deney durumu",
                 "Tarih ve saat bilgisi", "Deney operatörü", "Deney geçmişi", "Proje arşivi", "Projeyi kopyalama",
                 "Deney konfigürasyonunu yeniden kullanma", "Proje bazında raporlar"],
    "tools": [
        {"id": "projects", "title": "Projeler (oluştur / kopyala / arşivle)", "group": "project", "mutates": True,
         "params": [P.sel("action", "İşlem", PACTIONS, "list"), P.text("name", "Proje adı", "Yeni proje"),
                    P.text("description", "Açıklama", "", True), P.text("project_id", "Proje ID (kopyala/arşiv)", ""),
                    P.bool("show_archived", "Arşivlenenleri göster", False)]},
        {"id": "project_report", "title": "Proje raporu", "group": "project",
         "params": [P.text("project_id", "Proje ID (boş=tümü)", ""), P.bool("save", "Raporu kaydet", False)]},
        {"id": "experiments", "title": "Deneyler (ekle / durum / konfigürasyon)", "group": "experiment", "mutates": True,
         "params": [P.sel("action", "İşlem", EACTIONS, "list"), P.text("project_id", "Proje ID", ""),
                    P.text("experiment_id", "Deney ID", ""), P.text("name", "Deney adı", "Yeni deney"),
                    P.text("group_name", "Deney grubu", "G1"), P.text("category", "Kategori", "Titreşim"),
                    P.text("sample", "Numune / prototip", ""), P.text("description", "Açıklama", "", True),
                    P.text("goal", "Hedef", ""), P.text("hypothesis", "Hipotez", ""), P.text("operator", "Operatör", ""),
                    P.text("devices", "Cihazlar (virgüllü)", ""), P.text("sensors", "Sensörler (virgüllü)", ""),
                    P.text("config", "Konfigürasyon (JSON)", "{}", True), P.sel("status", "Durum", STATUSES, "planned")]},
        {"id": "experiment_browse", "title": "Deney geçmişi ve arama", "group": "experiment",
         "params": [P.text("project_id", "Proje ID", ""), P.text("query", "Ara", ""), P.sel("status", "Durum", [("", "Tümü")] + STATUSES, ""),
                    P.text("group_name", "Grup", ""), P.text("experiment_id", "Geçmişi göster: Deney ID", "")]},
    ],
}


def _csv(v):
    return [x.strip() for x in str(v or "").split(",") if x.strip()]


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def run(tool, p, ctx):
    ps, es = ctx.store("projects"), ctx.store("experiments")
    if tool == "projects":
        a = p["action"]
        if a == "create":
            if not str(p["name"]).strip():
                raise ValueError("Proje adı boş olamaz.")
            n = len(ps.all()) + 1
            r = ps.add({"id": f"PRJ-{n:03d}", "name": p["name"], "description": p["description"], "archived": False})
            msg = f"Proje oluşturuldu: {r['id']}"
        elif a in ("clone", "archive", "restore"):
            src = ps.get(p["project_id"])
            if not src:
                raise ValueError(f"Proje bulunamadı: {p['project_id']!r}")
            if a == "archive":
                ps.update(src["id"], {"archived": True, "archived_at": _now()}); msg = "Arşivlendi."
            elif a == "restore":
                ps.update(src["id"], {"archived": False}); msg = "Arşivden çıkarıldı."
            else:
                new = ps.add({"id": f"PRJ-{len(ps.all()) + 1:03d}", "name": src["name"] + " (kopya)",
                              "description": src.get("description", ""), "archived": False, "cloned_from": src["id"]})
                k = 0
                for e in [x for x in es.all() if x.get("project_id") == src["id"]]:
                    k += 1
                    es.add({**{kk: e.get(kk) for kk in ("name", "group_name", "category", "sample", "description", "goal",
                                                         "hypothesis", "devices", "sensors", "config")},
                            "id": f"EXP-{new['id'][4:]}-{k:03d}", "project_id": new["id"], "status": "planned",
                            "operator": "", "history": [{"t": _now(), "status": "planned", "note": "kopyalandı"}]})
                msg = f"{new['id']} oluşturuldu ({k} deney konfigürasyonu kopyalandı)."
        else:
            msg = None
        rows = [x for x in ps.all() if p["show_archived"] or not x.get("archived")]
        cnt = Counter(e.get("project_id") for e in es.all())
        return R.result(kpis=[R.kpi("Proje", len(rows)), R.kpi("Toplam deney", len(es.all()))],
                        tables=[R.table("Projeler", ["ID", "Ad", "Oluşturma", "Deney", "Arşiv"],
                                        [[x["id"], x["name"], x["created"], cnt.get(x["id"], 0), "evet" if x.get("archived") else ""] for x in rows])],
                        notes=[msg] if msg else [])
    if tool == "experiments":
        a = p["action"]; msg = None
        if a == "add":
            pr = ps.get(p["project_id"])
            if not pr:
                raise ValueError("Önce geçerli bir proje ID girin (Projeler aracı).")
            try:
                cfg = json.loads(p["config"] or "{}")
            except ValueError:
                raise ValueError("Konfigürasyon geçerli JSON değil.")
            k = sum(1 for e in es.all() if e.get("project_id") == pr["id"]) + 1
            r = es.add({"id": f"EXP-{pr['id'][4:]}-{k:03d}", "project_id": pr["id"], "name": p["name"],
                        "group_name": p["group_name"], "category": p["category"], "sample": p["sample"],
                        "description": p["description"], "goal": p["goal"], "hypothesis": p["hypothesis"],
                        "operator": p["operator"], "devices": _csv(p["devices"]), "sensors": _csv(p["sensors"]),
                        "config": cfg, "status": p["status"], "started": _now() if p["status"] == "running" else None,
                        "history": [{"t": _now(), "status": p["status"], "note": "oluşturuldu"}]})
            msg = f"Deney oluşturuldu: {r['id']}"
        elif a in ("status", "reuse_config", "link_live"):
            e = es.get(p["experiment_id"])
            if not e:
                raise ValueError(f"Deney bulunamadı: {p['experiment_id']!r}")
            if a == "status":
                es.update(e["id"], {"status": p["status"], "history": e.get("history", []) + [{"t": _now(), "status": p["status"], "note": ""}],
                                    **({"started": _now()} if p["status"] == "running" else {})})
                msg = "Durum güncellendi."
            elif a == "link_live":
                devs = [d["id"] for d in ctx.engine.hardware.status() if d["status"] == "connected"]
                sens = sorted({c["calibration_sensor"] for c in ctx.live_channels() if c.get("calibration_sensor")})
                es.update(e["id"], {"devices": devs, "sensors": sens,
                                    "config": {**(e.get("config") or {}), "channels": [c["id"] for c in ctx.live_channels()]}})
                msg = f"Cihazlar {devs}, sensörler {sens} ilişkilendirildi."
            else:
                pr = ps.get(p["project_id"]) or ps.get(e["project_id"])
                k = sum(1 for x in es.all() if x.get("project_id") == pr["id"]) + 1
                r = es.add({"id": f"EXP-{pr['id'][4:]}-{k:03d}", "project_id": pr["id"], "name": e["name"] + " (yeniden)",
                            "group_name": e.get("group_name"), "category": e.get("category"), "devices": e.get("devices"),
                            "sensors": e.get("sensors"), "config": e.get("config"), "status": "planned", "operator": "",
                            "history": [{"t": _now(), "status": "planned", "note": f"{e['id']} konfigürasyonu"}]})
                msg = f"Konfigürasyon {e['id']} -> {r['id']} kopyalandı."
        rows = [x for x in es.all() if not p["project_id"] or x.get("project_id") == p["project_id"]]
        return R.result(kpis=[R.kpi("Deney", len(rows))],
                        tables=[R.table("Deneyler", ["Deney ID", "Ad", "Grup", "Kategori", "Durum", "Operatör", "Tarih"],
                                        [[x["id"], x["name"], x.get("group_name"), x.get("category"), x.get("status"), x.get("operator"), x["created"]] for x in rows])],
                        notes=[msg] if msg else [])
    if tool == "experiment_browse":
        rows = es.all()
        if p["project_id"]:
            rows = [x for x in rows if x.get("project_id") == p["project_id"]]
        if p["status"]:
            rows = [x for x in rows if x.get("status") == p["status"]]
        if p["group_name"]:
            rows = [x for x in rows if x.get("group_name") == p["group_name"]]
        q = str(p["query"]).lower()
        if q:
            rows = [x for x in rows if q in json.dumps(x, ensure_ascii=False).lower()]
        tables = [R.table("Sonuçlar", ["Deney ID", "Ad", "Numune", "Hedef", "Hipotez", "Cihazlar", "Sensörler", "Durum"],
                          [[x["id"], x["name"], x.get("sample"), x.get("goal"), x.get("hypothesis"),
                            ", ".join(x.get("devices") or []), ", ".join(x.get("sensors") or []), x.get("status")] for x in rows])]
        if p["experiment_id"]:
            e = es.get(p["experiment_id"])
            if not e:
                raise ValueError("Deney bulunamadı.")
            tables.append(R.table(f"Geçmiş {e['id']}", ["Zaman", "Durum", "Not"], [[h["t"], h["status"], h["note"]] for h in e.get("history", [])]))
        return R.result(kpis=[R.kpi("Eşleşen", len(rows))], tables=tables,
                        notes=["Kayıt yoksa önce Projeler ve Deneyler araçlarıyla ekleyin."] if not es.all() else [])
    if tool == "project_report":
        es_all = es.all(); prs = ps.all()
        sel = [x for x in prs if not p["project_id"] or x["id"] == p["project_id"]]
        if p["project_id"] and not sel:
            raise ValueError("Proje bulunamadı.")
        rows = []
        for pr in sel:
            ex = [e for e in es_all if e.get("project_id") == pr["id"]]
            c = Counter(e.get("status") for e in ex)
            rows.append([pr["id"], pr["name"], len(ex), c.get("completed", 0), c.get("running", 0), c.get("planned", 0), c.get("aborted", 0)])
        if p["save"]:
            for r in rows:
                ctx.store("reports").add({"title": f"Proje raporu {r[0]}", "project_id": r[0], "summary": r[1:]})
        return R.result(kpis=[R.kpi("Proje", len(rows)), R.kpi("Deney", sum(r[2] for r in rows)),
                              R.kpi("Tamamlanan", sum(r[3] for r in rows))],
                        charts=[R.bar("Proje başına deney", [r[0] for r in rows], [r[2] for r in rows], "", "deney")] if rows else [],
                        tables=[R.table("Proje özeti", ["ID", "Ad", "Deney", "Tamam", "Çalışan", "Plan", "İptal"], rows)],
                        notes=[] if rows else ["Henüz proje yok."])
    raise KeyError(tool)
