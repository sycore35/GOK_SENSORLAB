"""05 — Sensor Library & Registry (tohum: _sensordb.py; kayıtlar: sensors_inst / sensor_certs / sensor_usage)."""
import hashlib
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._sensordb import CATEGORIES, SENSORS, SENSOR_BY_ID

MODULE = {
    "id": 5, "slug": "sensors", "name": "Sensor Library & Registry", "tr": "Sensör kütüphanesi ve kayıt defteri",
    "category": "hardware",
    "summary": "25 hazır sensör (veri sayfası değerleri), 21 kategori, seri numaralı örnekler, sertifika, kullanım geçmişi ve sağlık durumu.",
    "view": "sensorler",
    "features": [*CATEGORIES, "Marka/model veritabanı", "Sensör seri numarası", "Sensör kimliği", "Ölçüm prensibi",
                 "Ölçüm aralığı", "Hassasiyet", "Çözünürlük", "Doğruluk", "Linearity", "Frequency Response",
                 "Resonance Frequency", "Operating Temperature", "Elektriksel bağlantı tipi", "Çıkış türü",
                 "Kalibrasyon katsayıları", "Veri sayfası ekleme", "Kalibrasyon sertifikası ekleme",
                 "Sensör kullanım geçmişi", "Sensör sağlık durumu"],
    "tools": [
        {"id": "browse", "title": "Sensör veritabanı",
         "params": [P.sel("category", "Kategori", [("all", "Tümü")] + [(c, c) for c in CATEGORIES], "all"), P.text("query", "Marka/model ara", "")]},
        {"id": "detail", "title": "Sensör özellikleri, frekans yanıtı ve dönüşüm",
         "params": [P.sel("sensor", "Sensör", [(s["id"], f"{s['brand']} {s['model']}") for s in SENSORS], "drv5055z1"),
                    P.num("volts", "Ham çıkış gerilimi", 2.6, -50, 50, "V"), P.num("q", "Rezonans kalite faktörü Q", 10, 0.5, 200)]},
        {"id": "register", "title": "Örnek, sertifika, veri sayfası ve kullanım kaydı", "mutates": True,
         "params": [P.sel("action", "İşlem", [("list", "Listele"), ("add", "Sensör örneği ekle"), ("certificate", "Sertifika ekle"),
                                              ("datasheet", "Veri sayfası ekle"), ("usage", "Kullanım kaydı")], "list"),
                    P.sel("sensor", "Sensör modeli", [(s["id"], s["model"]) for s in SENSORS], "drv5055z1"),
                    P.text("serial_no", "Seri numarası", ""), P.text("instance_id", "Örnek ID", ""),
                    P.text("ref", "Sertifika no / veri sayfası yolu-URL", ""), P.text("valid_until", "Sertifika geçerlilik (YYYY-AA-GG)", ""),
                    P.num("hours", "Kullanım süresi", 1, 0, 1e5, "saat"), P.text("note", "Not", "")]},
        {"id": "health", "title": "Sensör sağlık durumu",
         "params": [P.num("max_hours", "Servis aralığı", 2000, 1, 1e6, "saat")]},
    ],
}


def _kp_cat():
    return {c: sum(1 for s in SENSORS if s["category"] == c) for c in CATEGORIES}


def _file_hash(ref):
    try:
        f = Path(ref)
        if f.is_file():
            return hashlib.sha256(f.read_bytes()).hexdigest()[:16]
    except OSError:
        pass
    return ""


def run(tool, p, ctx):
    if tool == "browse":
        q = str(p["query"]).lower()
        rows = [s for s in SENSORS if (p["category"] in ("all", s["category"])) and q in f"{s['brand']} {s['model']}".lower()]
        cc = _kp_cat()
        return R.result(kpis=[R.kpi("Sensör", len(rows)), R.kpi("Kategori", sum(1 for v in cc.values() if v))],
                        charts=[R.bar("Kategoriye göre sensör", list(cc), list(cc.values()), "", "adet")],
                        tables=[R.table("Sensörler", ["ID", "Marka", "Model", "Kategori", "Prensip", "Aralık", "Hassasiyet", "Çözünürlük", "Doğruluk", "Bağlantı", "Çıkış"],
                                        [[s["id"], s["brand"], s["model"], s["category"], s["principle"], s["range"], s["sensitivity"], s["resolution"],
                                          s["accuracy"], s["connection"], s["output"]] for s in rows])],
                        notes=["Değerler veri sayfası tipik/azami değerleridir; kritik uygulamada üretici belgesine bakın."])
    if tool == "detail":
        s = SENSOR_BY_ID[p["sensor"]]
        tab = [[k, "—" if v is None else str(v)] for k, v in (("Marka", s["brand"]), ("Model", s["model"]), ("Kategori", s["category"]),
               ("Ölçüm prensibi", s["principle"]), ("Ölçüm aralığı", s["range"]), ("Hassasiyet", s["sensitivity"]), ("Çözünürlük", s["resolution"]),
               ("Doğruluk", s["accuracy"]), ("Linearity", s["linearity"]), ("Frequency Response", s["freq_response"]),
               ("Resonance Frequency (Hz)", s["resonance_hz"]), ("Operating Temperature", s["op_temp"]),
               ("Elektriksel bağlantı", s["connection"]), ("Çıkış türü", s["output"]), ("Not", s["note"]))]
        kp = []; ch = []
        if s["linear"] and s["sens_v"]:
            x = (float(p["volts"]) - s["v0"]) / s["sens_v"]
            tab.append(["Kalibrasyon katsayıları", f"x = (V − {s['v0']:.4g}) / {s['sens_v']:.4g}  [{s['unit']}]"])
            kp.append(R.kpi(f"Dönüşüm ({p['volts']} V)", x, s["unit"]))
        else:
            tab.append(["Kalibrasyon katsayıları", "doğrusal V→birim modeli yok (Modül 7 veya Kalibrasyon Stüdyosu kullanın)"])
        if s["resonance_hz"]:
            f = np.logspace(1, np.log10(s["resonance_hz"] * 5), 300); r = f / s["resonance_hz"]; q = float(p["q"])
            mag = 1 / np.sqrt((1 - r ** 2) ** 2 + (r / q) ** 2)
            ch.append(R.line("Frekans yanıtı (2. derece model, normalize)", f, {"|H| dB": 20 * np.log10(mag)}, "Frekans (Hz)", "dB", logx=True))
            kp.append(R.kpi("Rezonans", s["resonance_hz"], "Hz"))
        notes = ["Frekans yanıtı seçilen Q ile ikinci derece teorik modeldir, ölçüm değil."] if ch else []
        return R.result(kpis=kp, charts=ch, tables=[R.table(f"{s['brand']} {s['model']}", ["Özellik", "Değer"], tab)], notes=notes)
    st_i, st_c, st_u = ctx.store("sensors_inst"), ctx.store("sensor_certs"), ctx.store("sensor_usage")
    if tool == "register":
        a = p["action"]; msg = None
        if a == "add":
            if not str(p["serial_no"]).strip():
                raise ValueError("Seri numarası boş olamaz.")
            r = st_i.add({"sensor": p["sensor"], "serial_no": p["serial_no"]}); msg = f"Örnek eklendi: {r['id']}"
        elif a in ("certificate", "datasheet", "usage"):
            inst = st_i.get(p["instance_id"])
            if not inst:
                raise ValueError("Geçerli bir 'Örnek ID' girin (önce 'Sensör örneği ekle').")
            if a == "certificate":
                if p["valid_until"]:
                    try:
                        datetime.strptime(p["valid_until"], "%Y-%m-%d")
                    except ValueError:
                        raise ValueError("Geçerlilik tarihi YYYY-AA-GG olmalı.")
                st_c.add({"instance_id": inst["id"], "ref": p["ref"], "valid_until": p["valid_until"], "sha256": _file_hash(p["ref"])}); msg = "Sertifika eklendi."
            elif a == "datasheet":
                st_i.update(inst["id"], {"datasheet": p["ref"], "datasheet_sha256": _file_hash(p["ref"])}); msg = "Veri sayfası bağlandı."
            else:
                st_u.add({"instance_id": inst["id"], "hours": float(p["hours"]), "note": p["note"]}); msg = "Kullanım kaydedildi."
        return R.result(tables=[
            R.table("Sensör örnekleri", ["ID", "Model", "Seri no", "Veri sayfası"], [[i["id"], i["sensor"], i["serial_no"], i.get("datasheet", "")] for i in st_i.all()]),
            R.table("Sertifikalar", ["Örnek", "No/Yol", "Geçerlilik", "SHA-256"], [[c["instance_id"], c["ref"], c["valid_until"], c["sha256"]] for c in st_c.all()]),
            R.table("Kullanım geçmişi", ["Örnek", "Saat", "Not", "Zaman"], [[u["instance_id"], u["hours"], u["note"], u["created"]] for u in st_u.all()])],
            notes=[msg] if msg else [])
    if tool == "health":
        today = datetime.now().date(); rows = []
        for i in st_i.all():
            hrs = sum(u["hours"] for u in st_u.all() if u["instance_id"] == i["id"])
            certs = [c for c in st_c.all() if c["instance_id"] == i["id"] and c["valid_until"]]
            valid = max((datetime.strptime(c["valid_until"], "%Y-%m-%d").date() for c in certs), default=None)
            probs = []
            if valid is None:
                probs.append("sertifika yok")
            elif valid < today:
                probs.append("sertifika süresi doldu")
            if hrs > float(p["max_hours"]):
                probs.append("servis saati aşıldı")
            rows.append([i["id"], i["sensor"], i["serial_no"], round(hrs, 1), str(valid or ""), "SAĞLIKLI" if not probs else "; ".join(probs)])
        return R.result(kpis=[R.kpi("Örnek", len(rows)), R.kpi("Sorunlu", sum(r[5] != "SAĞLIKLI" for r in rows), "", "warn" if any(r[5] != "SAĞLIKLI" for r in rows) else "ok")],
                        tables=[R.table("Sağlık durumu", ["Örnek", "Model", "Seri no", "Kullanım (saat)", "Sertifika geçerlilik", "Durum"], rows)],
                        notes=["Henüz örnek yok: 'Kayıt' aracıyla ekleyin."] if not rows else [])
    raise KeyError(tool)
