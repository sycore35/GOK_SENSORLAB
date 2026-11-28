"""56 — Measurement Data Explorer (data/measurements, data/experiments, data/suite taraması)."""
import csv
import json
import time
import zipfile
from pathlib import Path

import numpy as np

from backend import config
from backend.lab import experiments
from backend.suite import contract
from backend.suite.contract import P, R
from backend.suite.modules._common3 import data_dir, feats, rms, safe_name, sha256, tool

MAXF = 600


def _dir_size(d: Path):
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.exists() else 0


def _jload(p):
    try:
        return json.loads(Path(p).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def catalog():
    """Tüm veri kümelerini tara -> [dict]."""
    out = []
    md = Path(config.MEASUREMENTS_DIR)
    if md.exists():
        for d in sorted(md.iterdir()):
            if d.is_dir():
                m = _jload(d / "session_metadata.json")
                out.append({"kind": "measurement", "id": d.name, "path": d, "date": (m.get("start_time_iso") or "")[:10], "size": _dir_size(d), "channels": "hall,piezo",
                            "meta": m, "sensors": [], "text": d.name + " " + json.dumps(m)})
    ed = Path(experiments.EXPERIMENTS_DIR)
    if ed.exists():
        for d in sorted(ed.iterdir()):
            c = _jload(d / "config.json")
            if c:
                chs = list((c.get("channels") or {}).keys()); sens = sorted({v.get("calibration_sensor") for v in c["channels"].values() if v.get("calibration_sensor")})
                out.append({"kind": "experiment", "id": d.name, "path": d, "date": (c.get("created") or "")[:10], "size": _dir_size(d), "channels": ",".join(chs), "meta": c, "sensors": sens,
                            "text": d.name + " " + str(c.get("name")) + " " + str(c.get("notes")) + " " + ",".join(chs)})
    sd = contract.STORE_DIR
    if sd.exists():
        for f in sorted(sd.glob("*.json")):
            out.append({"kind": "suite", "id": f.name, "path": f, "date": time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime)), "size": f.stat().st_size, "channels": "", "meta": {}, "sensors": [], "text": f.name})
    return out


MODULE = {
    "id": 56, "slug": "explorer", "name": "Measurement Data Explorer", "tr": "Ölçüm veri gezgini", "category": "data",
    "summary": "Ölçüm oturumları, deneyler ve modül verilerini tarar; arama, önizleme, bütünlük, kopya tespiti, toplu içe/dışa aktarma, ilişkiler.",
    "features": feats(
        "Dataset Browser; Session Browser; Experiment Browser; plan:Project Browser; Channel Browser; Sensor-based Search; "
        "Hardware-based Search; Date-based Search; Metadata Search; Tag Filtering; Dataset Preview; Waveform Preview; "
        "File Integrity Check; Duplicate Detection; Bulk Import; Bulk Export; Dataset Comparison; Storage Statistics; "
        "Archive Management; Dataset Relationships"),
    "tools": [
        tool("browse", "Veri kümesi / oturum / deney / kanal gezgini ve arama",
             [P.sel("kind", "Tür", [("all", "Hepsi"), ("measurement", "Ölçüm oturumları"), ("experiment", "Deneyler"), ("suite", "Modül verileri")], "all"),
              P.text("query", "Metin / metadata araması", ""), P.text("channel", "Kanal (içeren)", ""), P.text("sensor", "Sensör/donanım (içeren)", ""),
              P.text("date_from", "Tarih ≥ (YYYY-AA-GG)", ""), P.text("date_to", "Tarih ≤", ""), P.text("tag", "Etiket (modül oturumlarında)", "")]),
        tool("preview", "Veri kümesi / dalga biçimi önizleme", [P.text("dataset", "Veri kümesi kimliği (boşsa ilk)", ""), P.int("max_rows", "Satır", 500, 10, 5000)]),
        tool("integrity", "Dosya bütünlüğü (SHA-256) ve kopya tespiti", [P.int("max_files", "En çok dosya", 300, 1, MAXF)]),
        tool("transfer", "Toplu içe/dışa aktarma",
             [P.sel("mode", "Mod", [("export", "Dışa: zip"), ("import", "İçe: klasörden CSV/JSON")], "export"), P.sel("kind", "Dışa aktarılacak tür", [("suite", "Modül verileri"), ("experiment", "Deneyler"), ("measurement", "Ölçümler")], "suite"),
              P.text("folder", "İçe aktarılacak klasör (mutlak yol)", "")], mutates=True),
        tool("stats", "Depolama istatistikleri · karşılaştırma · ilişkiler",
             [P.text("a", "Karşılaştırma A (kimlik)", ""), P.text("b", "Karşılaştırma B (kimlik)", "")]),
    ],
}


def _exp_channels(item):
    c, d, _ = experiments.load_experiment(item["id"])
    return d


def run(tool_id, p, ctx):
    items = catalog()
    if tool_id == "browse":
        rows = []
        for it in items:
            if p["kind"] != "all" and it["kind"] != p["kind"]:
                continue
            if p["query"] and p["query"].lower() not in it["text"].lower():
                continue
            if p["channel"] and p["channel"].lower() not in it["channels"].lower():
                continue
            if p["sensor"] and p["sensor"].lower() not in (" ".join(it["sensors"]) + " " + json.dumps(it["meta"].get("devices", ""), default=str)).lower():
                continue
            if p["date_from"] and it["date"] < p["date_from"] or p["date_to"] and it["date"] > p["date_to"]:
                continue
            rows.append([it["kind"], it["id"], it["date"], round(it["size"] / 1024, 1), it["channels"][:40]])
        tags = []
        for r in ctx.store("measurement_sessions").all():
            if not p["tag"] or p["tag"] in r.get("tags", []):
                tags.append([r["session_id"], r["name"], ", ".join(r.get("tags", [])), r["status"]])
        return R.result(kpis=[R.kpi("Eşleşen veri kümesi", len(rows)), R.kpi("Toplam", len(items)), R.kpi("Etiket filtresi (oturum)", len(tags))],
                        tables=[R.table("Veri kümeleri", ["Tür", "Kimlik", "Tarih", "KB", "Kanallar"], rows[:200]), R.table("Modül oturumları (etiket)", ["Kimlik", "Ad", "Etiketler", "Durum"], tags)],
                        data={"n": len(rows), "total": len(items)})
    if tool_id == "preview":
        it = next((x for x in items if x["id"] == p["dataset"]), None) or next((x for x in items if x["kind"] in ("experiment", "measurement")), None)
        if it is None:
            return R.result(notes=["Önizlenecek ölçüm/deney verisi yok. Önce bir deney kaydedin."], data={"n": 0})
        N = int(p["max_rows"])
        if it["kind"] == "experiment":
            d = _exp_channels(it); cid = next(iter(d)); t, v = d[cid]; t, v = t[:N], v[:N]; lab = cid
        elif it["kind"] == "measurement":
            f = it["path"] / "piezo_data.csv"; t = []; v = []
            with open(f, newline="", encoding="utf-8") as fh:
                for i, row in enumerate(csv.DictReader(fh)):
                    if i >= N:
                        break
                    t.append(float(row["elapsed_time_s"])); v.append(float(row["calibrated_value"]))
            t = np.array(t); v = np.array(v); lab = "piezo"
        else:
            return R.result(notes=[f"{it['id']}: JSON modül verisi, dalga biçimi yok."], data={"n": 0})
        if len(v) == 0:   # başlatılıp hemen durdurulan kayıt: yalnızca başlık satırı var
            return R.result(notes=[f"{it['id']}: kayıtta örnek yok (boş oturum)."], data={"n": 0, "id": it["id"]})
        return R.result(kpis=[R.kpi("Veri kümesi", it["id"]), R.kpi("Örnek", len(v)), R.kpi("RMS", rms(v)), R.kpi("Min / Maks", f"{np.min(v):.4g} / {np.max(v):.4g}")],
                        charts=[R.line(f"Önizleme: {lab}", t, {lab: v}, "t (s)")], data={"n": len(v), "id": it["id"]})
    if tool_id == "integrity":
        seen = {}; rows = []; n = 0; bad = 0
        for it in items:
            if it["kind"] == "suite":
                continue
            for f in sorted(it["path"].rglob("*")):
                if f.is_file() and n < int(p["max_files"]):
                    h = sha256(f.read_bytes()); n += 1; seen.setdefault(h, []).append(f"{it['id']}/{f.name}")
            if it["kind"] == "measurement":
                m = it["meta"]; f = it["path"] / "piezo_data.csv"
                if f.exists() and m.get("piezo_samples_count") is not None:
                    cnt = sum(1 for _ in open(f, encoding="utf-8")) - 1
                    ok = cnt == m["piezo_samples_count"]; bad += (not ok); rows.append([it["id"], "piezo satır = metadata", "tamam" if ok else f"UYUMSUZ ({cnt} ≠ {m['piezo_samples_count']})"])
            elif it["kind"] == "experiment":
                try:
                    d = _exp_channels(it); ok = all(len(d[c][1]) == it["meta"]["channels"][c]["n_samples"] for c in d); bad += (not ok); rows.append([it["id"], "npz örnek sayısı = config", "tamam" if ok else "UYUMSUZ"])
                except Exception as e:
                    bad += 1; rows.append([it["id"], "npz okunamadı", str(e)[:60]])
        dups = [v for v in seen.values() if len(v) > 1 and not all(x.endswith("measurement_log.txt") for x in v)]
        return R.result(kpis=[R.kpi("Taranan dosya", n), R.kpi("Bütünlük sorunu", bad, "", "alarm" if bad else "ok"), R.kpi("Kopya kümesi", len(dups), "", "warn" if dups else "ok")],
                        tables=[R.table("Bütünlük", ["Veri kümesi", "Kontrol", "Sonuç"], rows[:100]), R.table("Kopya dosyalar (aynı SHA-256)", ["Dosyalar"], [[" | ".join(v[:4])] for v in dups[:50]])],
                        data={"files": n, "bad": bad, "dups": len(dups)})
    if tool_id == "transfer":
        if p["mode"] == "export":
            sel = [it for it in items if it["kind"] == p["kind"]]; zp = data_dir("exports") / f"bulk_{p['kind']}_{time.strftime('%Y%m%d-%H%M%S')}.zip"; cnt = 0
            with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
                for it in sel[:200]:
                    if it["path"].is_dir():
                        for f in it["path"].rglob("*"):
                            if f.is_file():
                                z.write(f, f"{it['id']}/{f.relative_to(it['path'])}"); cnt += 1
                    else:
                        z.write(it["path"], it["id"]); cnt += 1
            return R.result(kpis=[R.kpi("Dosya", cnt), R.kpi("Zip", zp.name), R.kpi("Boyut", round(zp.stat().st_size / 1024, 1), "KB")], data={"path": str(zp), "files": cnt}, notes=[f"Yazıldı: {zp}"])
        if not p["folder"]:
            return R.result(notes=["İçe aktarma için klasör yolu girin (yalnızca .csv/.json kopyalanır)."], data={"imported": 0})
        src = Path(p["folder"])
        if not src.is_dir():
            raise ValueError("Klasör bulunamadı.")
        dst = data_dir("imports"); n = 0
        for f in sorted(src.iterdir())[:200]:
            if f.is_file() and f.suffix.lower() in (".csv", ".json") and f.stat().st_size < 50_000_000:
                (dst / (safe_name(f.stem) + f.suffix.lower())).write_bytes(f.read_bytes()); n += 1
        return R.result(kpis=[R.kpi("İçe aktarılan", n)], data={"imported": n}, notes=[f"Hedef: {dst}"])
    if tool_id == "stats":
        by = {}
        for it in items:
            by.setdefault(it["kind"], [0, 0]); by[it["kind"]][0] += 1; by[it["kind"]][1] += it["size"]
        arch = [r for r in ctx.store("measurement_sessions").all() if r["status"] == "archived"]
        rel = []
        ex = [it for it in items if it["kind"] == "experiment"]
        for i in range(len(ex)):
            for j in range(i + 1, len(ex)):
                sh = set(ex[i]["sensors"]) & set(ex[j]["sensors"]) or (set(ex[i]["channels"].split(",")) & set(ex[j]["channels"].split(",")) - {""})
                if sh:
                    rel.append([ex[i]["id"], ex[j]["id"], ", ".join(sorted(sh))[:50]])
        cmp_rows = []
        if p["a"] and p["b"]:
            for key in (p["a"], p["b"]):
                it = next((x for x in items if x["id"] == key), None)
                if it is None or it["kind"] != "experiment":
                    raise ValueError(f"Karşılaştırma yalnızca deneyler için; bulunamadı: {key}")
                for cid, (t, v) in _exp_channels(it).items():
                    cmp_rows.append([key, cid, len(v), float(np.mean(v)), rms(v)])
        return R.result(kpis=[R.kpi("Toplam boyut", round(sum(v[1] for v in by.values()) / 1024, 1), "KB"), R.kpi("Arşivlenmiş oturum", len(arch)), R.kpi("İlişki", len(rel))],
                        charts=[R.bar("Tür başına boyut (KB)", list(by), [v[1] / 1024 for v in by.values()], "", "KB")] if by else [],
                        tables=[R.table("Depolama", ["Tür", "Adet", "Boyut KB"], [[k, v[0], round(v[1] / 1024, 1)] for k, v in by.items()]),
                                R.table("Veri kümesi ilişkileri (ortak sensör/kanal)", ["A", "B", "Ortak"], rel[:50])] + ([R.table("Karşılaştırma", ["Deney", "Kanal", "N", "Ort", "RMS"], cmp_rows)] if cmp_rows else []),
                        data={"kinds": {k: v[0] for k, v in by.items()}, "relations": len(rel)})
    raise KeyError(tool_id)
