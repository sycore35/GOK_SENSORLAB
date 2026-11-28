"""01 — System Dashboard."""
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from backend.suite.contract import P, R

MODULE = {
    "id": 1, "slug": "dashboard", "name": "System Dashboard", "tr": "Sistem panosu", "category": "overview",
    "summary": "Donanım, kanal, örnekleme, veri kaybı, CPU/RAM/disk, deneyler, kalibrasyon vadeleri ve alarmlar tek bakışta.",
    "view": "canli",
    "features": ["Genel sistem durumu", "Bağlı donanım sayısı", "Aktif sensör sayısı", "Aktif ölçüm kanalları",
                 "Gerçek zamanlı veri akışı göstergesi", "Aktif deney ve oturum bilgisi", "Anlık örnekleme hızı",
                 "Veri paketleme ve aktarım hızı", "Veri kaybı göstergesi", "CPU ve RAM kullanımı",
                 "Disk yazma hızı", "Aktif kayıtların listesi", "Son deneyler", "Son oluşturulan raporlar",
                 "Kalibrasyon tarihi yaklaşan sensörler", "Donanım hata bildirimleri", "Ölçüm alarm merkezi",
                 "Hızlı ölçüm başlatma", "Hızlı cihaz bağlantısı",
                 "plan:Kullanıcı tarafından özelleştirilebilir widget'lar"],
    "tools": [
        {"id": "overview", "title": "Sistem özeti",
         "params": [P.num("window_s", "Akış penceresi", 2, 0.5, 30, "s"),
                    P.int("disk_kib", "Disk testi boyutu", 512, 16, 8192, "KiB")]},
        {"id": "activity", "title": "Kayıtlar, deneyler ve raporlar",
         "params": [P.int("limit", "Satır sayısı", 10, 1, 100)]},
        {"id": "alarms", "title": "Alarm merkezi, kalibrasyon vadeleri, donanım hataları",
         "params": [P.num("limit", "Genlik alarm sınırı", 5, 0, 1e6), P.num("cal_interval_days", "Kalibrasyon aralığı", 365, 1, 3650, "gün"),
                    P.num("warn_days", "Uyarı eşiği", 30, 1, 3650, "gün")]},
        {"id": "quick", "title": "Hızlı ölçüm ve cihaz bağlantısı", "params": [
            P.sel("action", "İşlem", [("measure", "Hızlı ölçüm (1 s özet)"), ("scan", "Cihazları tara"),
                                      ("connect_virtual", "Sanal donanımı bağla"), ("connect_esp32", "ESP32 bağla")], "measure"),
            P.num("window_s", "Ölçüm penceresi", 1, 0.2, 10, "s")], "mutates": True},
    ],
}


def _disk_speed(kib):
    data = np.random.default_rng(0).bytes(kib * 1024)
    with tempfile.NamedTemporaryFile(delete=True) as f:
        t0 = time.perf_counter(); f.write(data); f.flush()
        import os
        os.fsync(f.fileno())
        dt = max(time.perf_counter() - t0, 1e-9)
    return kib / 1024 / dt


def _sysres():
    try:
        import psutil
        return psutil.cpu_percent(interval=0.05), psutil.virtual_memory().percent
    except Exception:
        return None, None


def _loss(ctx, cid, window):
    """Zaman damgası boşluklarından örnek kaybı (>1.5 örnek aralığı)."""
    t, _ = ctx.engine.channel_data(cid, last_s=window)
    if len(t) < 4:
        return 0, len(t)
    dt = np.diff(t); step = np.median(dt)
    miss = int(np.sum(np.round(dt[dt > 1.5 * step] / step) - 1))
    return miss, len(t) + miss


def run(tool, p, ctx):
    if tool == "overview":
        chans = ctx.live_channels()
        hw = ctx.engine.hardware.status() if chans or ctx.engine else []
        conn = [d for d in hw if d["status"] == "connected"]
        act = [c for c in chans if c.get("active", True)]
        sensors = {c["calibration_sensor"] for c in act if c.get("calibration_sensor")}
        total_fs = sum(float(c["fs"]) for c in act)
        miss = tot = 0
        rows = []
        for c in act:
            m, n = _loss(ctx, c["id"], float(p["window_s"])); miss += m; tot += n
            t, _ = ctx.engine.channel_data(c["id"], last_s=float(p["window_s"]))
            rows.append([c["id"], c["name"], c["fs"], len(t), m, "SANAL" if c["simulated"] else "gerçek"])
        loss = 100 * miss / tot if tot else 0.0
        cpu, ram = _sysres(); disk = _disk_speed(int(p["disk_kib"]))
        flow = sum(r[3] for r in rows)
        exps = [e for e in ctx.store("experiments").all() if e.get("status") == "running"]
        kp = [R.kpi("Sistem durumu", "Hata var" if any(d["status"] == "error" for d in hw) else "Normal", "",
                    "alarm" if any(d["status"] == "error" for d in hw) else "ok"),
              R.kpi("Bağlı donanım", len(conn), f"/ {len(hw)}"), R.kpi("Aktif sensör (kalibrasyonlu)", len(sensors)),
              R.kpi("Aktif kanal", len(act), f"/ {len(chans)}"),
              R.kpi("Veri akışı", flow, f"örnek / {p['window_s']} s", "ok" if flow else "warn"),
              R.kpi("Anlık örnekleme (toplam)", total_fs, "Hz"),
              R.kpi("Tampon veri hızı", total_fs * 8, "B/s"),
              R.kpi("Veri kaybı", loss, "%", "ok" if loss < 0.1 else "alarm"),
              R.kpi("CPU", cpu, "%"), R.kpi("RAM", ram, "%"), R.kpi("Disk yazma", disk, "MiB/s"),
              R.kpi("Aktif deney", len(exps))]
        return R.result(kpis=kp, tables=[
            R.table("Kanallar", ["Kimlik", "Ad", "fs (Hz)", "Örnek", "Kayıp", "Tür"], rows),
            R.table("Donanım", ["Kimlik", "Tür", "Durum", "Mesaj"], [[d["id"], d["kind"], d["status"], d["message"]] for d in hw]),
            R.table("Aktif deney/oturum", ["ID", "Ad", "Operatör"], [[e["id"], e.get("name"), e.get("operator")] for e in exps])],
            notes=["Paket hızı seri hatta değil, uygulama tamponu için tahmindir (örnek/s × 8 B); seri bütçe için Modül 12.",
                   "Disk yazma hızı geçici dosyaya fsync ile ölçülür."],
            simulated=any(c["simulated"] for c in act))
    if tool == "activity":
        from backend.lab import experiments
        n = int(p["limit"])
        rec = [e for e in ctx.store("recordings").all() if e.get("status") in ("running", "paused")]
        ex = experiments.list_experiments()[:n]
        reports = ctx.store("reports").all()[-n:]
        return R.result(
            kpis=[R.kpi("Aktif kayıt", len(rec)), R.kpi("Kayıtlı deney", len(ex)), R.kpi("Rapor", len(reports))],
            tables=[R.table("Aktif kayıtlar", ["ID", "Ad", "Durum"], [[r["id"], r.get("name"), r.get("status")] for r in rec]),
                    R.table("Son deneyler", ["ID", "Ad", "Tarih", "Kanallar"], [[e["id"], e["name"], e["created"], len(e["channels"])] for e in ex]),
                    R.table("Son raporlar", ["ID", "Başlık", "Proje", "Tarih"], [[r["id"], r.get("title"), r.get("project_id"), r.get("created")] for r in reports])],
            notes=["Veri yoksa tablolar boştur; kayıtlar Modül 2 ve 18 tarafından oluşturulur."])
    if tool == "alarms":
        from backend.lab import sensorcal
        now = datetime.now(); rows = []
        for c in sensorcal.list_calibrations():
            try:
                due = datetime.strptime(c["created"], "%Y-%m-%d %H:%M:%S") + timedelta(days=float(p["cal_interval_days"]))
            except Exception:
                continue
            left = (due - now).days
            rows.append([c["sensor_id"], c["created"], due.strftime("%Y-%m-%d"), left,
                         "GECİKMİŞ" if left < 0 else ("YAKLAŞIYOR" if left <= p["warn_days"] else "ok")])
        hwerr = [[d["id"], d["message"]] for d in ctx.engine.hardware.status() if d["status"] == "error"]
        alarms = []
        for c in ctx.live_channels():
            t, v = ctx.engine.channel_data(c["id"], last_s=2.0)
            if len(v) and float(np.max(np.abs(v))) > float(p["limit"]):
                alarms.append([c["id"], float(np.max(np.abs(v))), float(p["limit"]), "AŞIM"])
        return R.result(
            kpis=[R.kpi("Alarm", len(alarms), "", "alarm" if alarms else "ok"),
                  R.kpi("Vadesi yaklaşan/geçen sensör", sum(1 for r in rows if r[4] != "ok"), "", "warn" if any(r[4] != "ok" for r in rows) else "ok"),
                  R.kpi("Donanım hatası", len(hwerr), "", "alarm" if hwerr else "ok")],
            tables=[R.table("Ölçüm alarmları", ["Kanal", "Tepe", "Sınır", "Durum"], alarms),
                    R.table("Kalibrasyon vadeleri", ["Sensör", "Kalibrasyon", "Vade", "Kalan gün", "Durum"], rows),
                    R.table("Donanım hataları", ["Cihaz", "Mesaj"], hwerr)],
            simulated=any(c["simulated"] for c in ctx.live_channels()))
    if tool == "quick":
        a = p["action"]
        if a == "scan":
            return R.result(tables=[R.table("Cihazlar", ["Kimlik", "Tür", "Durum", "Mesaj"],
                                            [[d["id"], d["kind"], d["status"], d["message"]] for d in ctx.engine.hardware.status()])])
        if a.startswith("connect_"):
            dev = a[8:]
            r = ctx.engine.connect_device(dev)
            return R.result(kpis=[R.kpi("Bağlantı", "başarılı" if r["success"] else "başarısız", "", "ok" if r["success"] else "alarm")],
                            notes=[r["message"]], simulated=dev == "virtual")
        rows = []
        for c in ctx.live_channels():
            t, v = ctx.engine.channel_data(c["id"], last_s=float(p["window_s"]))
            if len(v):
                rows.append([c["id"], c["display_unit"], float(v.mean()), float(v.std()), float(v.min()), float(v.max())])
        if not rows:
            raise ValueError("Ölçülecek canlı kanal yok.")
        return R.result(kpis=[R.kpi("Ölçülen kanal", len(rows))],
                        tables=[R.table("Hızlı ölçüm", ["Kanal", "Birim", "Ortalama", "σ", "Min", "Maks"], rows)],
                        simulated=any(c["simulated"] for c in ctx.live_channels()))
    raise KeyError(tool)
