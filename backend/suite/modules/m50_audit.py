"""50 — Measurement Validation & Audit (hash zinciri, içerik adresli arşiv, HMAC imza)."""
import hashlib
import hmac
import io
import json
import os
import secrets
import uuid

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, data_dir, dump, feats, now, sha256, tool

CATS = [("config", "Yapılandırma"), ("calibration", "Kalibrasyon sürümü"), ("filter", "Filtre parametresi"), ("analysis", "Analiz parametresi"),
        ("user", "Kullanıcı etkinliği"), ("experiment", "Deney denetim izi"), ("report", "Rapor üretimi")]
GENESIS = "0" * 64


def _h(prev, rec):
    return sha256((prev + dump(rec)).encode())


def append(ctx, category, user, action, detail):
    st = ctx.store("audit_log"); rows = st.all(); prev = rows[-1]["hash"] if rows else GENESIS
    rec = {"id": uuid.uuid4().hex[:10], "created": now(), "seq": len(rows) + 1, "category": category, "user": user, "action": action, "detail": detail, "prev": prev}
    rec["hash"] = _h(prev, {k: v for k, v in rec.items() if k not in ("hash",)})
    return st.add(rec)


def verify_chain(rows):
    prev = GENESIS
    for i, r in enumerate(rows):
        body = {k: v for k, v in r.items() if k != "hash"}
        if r.get("prev") != prev or _h(prev, body) != r.get("hash"):
            return False, i + 1
        prev = r["hash"]
    return True, None


def validate_signal(v):
    v = np.asarray(v, float); n = len(v); nan = int((~np.isfinite(v)).sum())
    flat = bool(np.ptp(v[np.isfinite(v)]) == 0) if n and nan < n else True
    top = float(np.max(np.abs(v[np.isfinite(v)]))) if nan < n else 0.0
    clip = int(np.sum(np.abs(v) >= top * 0.9999)) if top > 0 else 0
    return {"n": n, "nan": nan, "flatline": flat, "clipped_samples": clip if clip > max(3, 0.01 * n) else 0}


def _key():
    p = data_dir("audit") / "hmac.key"
    if not p.exists():
        p.write_text(secrets.token_hex(32), "utf-8")
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
    return bytes.fromhex(p.read_text("utf-8").strip())


MODULE = {
    "id": 50, "slug": "audit", "name": "Measurement Validation & Audit", "tr": "Ölçüm doğrulama ve denetim", "category": "metrology",
    "summary": "SHA-256 sağlama, içerik adresli değiştirilemez ham veri arşivi, hash zincirli denetim günlüğü ve HMAC imzalı rapor.",
    "features": feats(
        "Raw Data Integrity; Immutable Raw Data Archive; Data Checksum; Configuration History; Calibration Version History; "
        "Filter Parameter History; Analysis Parameter History; User Activity Log; Experiment Audit Trail; "
        "Report Generation History; Measurement Validation; Data Provenance; Result Reproducibility; Signed Report; "
        "Configuration Change Tracking"),
    "tools": [
        tool("log_add", "Denetim günlüğüne kayıt ekle (hash zinciri)",
             [P.sel("category", "Kategori", CATS, "config"), P.text("user", "Kullanıcı", "operator"), P.text("action", "İşlem", "parametre değişti"),
              P.text("detail", "Ayrıntı (ör. eski→yeni)", "fs: 1000 → 2000")], mutates=True),
        tool("log_view", "Günlüğü göster ve zincir bütünlüğünü doğrula",
             [P.sel("category", "Kategori", [("all", "Tümü")] + CATS, "all"), P.int("limit", "Satır", 30, 1, 500)]),
        tool("archive", "Ham veriyi değiştirilemez arşive yaz · SHA-256 · doğrulama",
             [P.source(default="gen:sine"), *G(duration=1), P.text("note", "Kaynak / köken notu", "sentetik sinüs"), P.text("parent", "Üst veri SHA-256 (köken)", "")], mutates=True),
        tool("verify", "Arşiv bütünlüğü · köken · sonuç tekrarlanabilirliği",
             [P.sel("mode", "Mod", [("integrity", "Arşiv + zincir bütünlüğü"), ("reproducibility", "Sonuç tekrarlanabilirliği")], "integrity"),
              P.source(default="gen:multitone"), *G(duration=1)]),
        tool("sign", "HMAC-SHA256 imzalı rapor (imzala / doğrula)",
             [P.sel("mode", "Mod", [("sign", "İmzala"), ("verify", "Doğrula")], "sign"), P.text("report", "Rapor metni", "Ölçüm raporu: RMS=0.707 V", True),
              P.text("signature", "İmza (doğrulama için)", "")], mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "log_add":
        try:
            json.loads(p["detail"]) if str(p["detail"]).strip().startswith(("{", "[")) else None
        except ValueError:
            raise ValueError("Ayrıntı JSON gibi başlıyorsa geçerli JSON olmalı.")
        r = append(ctx, p["category"], p["user"], p["action"], p["detail"])
        return R.result(kpis=[R.kpi("Sıra", r["seq"]), R.kpi("Hash", r["hash"][:16] + "…")], data={"hash": r["hash"], "seq": r["seq"]})
    if tool_id == "log_view":
        rows = ctx.store("audit_log").all(); ok, bad = verify_chain(rows)
        sel = [r for r in rows if p["category"] in ("all", r["category"])][-int(p["limit"]):]
        return R.result(kpis=[R.kpi("Kayıt", len(rows)), R.kpi("Zincir", "BÜTÜN" if ok else f"BOZUK (#{bad})", "", "ok" if ok else "alarm")],
                        tables=[R.table("Denetim günlüğü", ["#", "Zaman", "Kategori", "Kullanıcı", "İşlem", "Ayrıntı", "Hash"],
                                        [[r["seq"], r["created"], r["category"], r["user"], r["action"], r["detail"], r["hash"][:12]] for r in sel])],
                        data={"ok": ok, "bad_at": bad, "n": len(rows)})
    if tool_id == "archive":
        s = ctx.signal(p); v = np.asarray(s["v"], "<f8"); buf = io.BytesIO(); np.save(buf, v); b = buf.getvalue(); h = sha256(b)
        d = data_dir("audit", "archive"); f = d / f"{h}.npy"; new = not f.exists()
        if new:
            f.write_bytes(b)
            try:
                os.chmod(f, 0o444)
            except OSError:
                pass
        meta = {"sha256": h, "n": len(v), "fs": s["fs"], "note": p["note"], "parent": p["parent"] or None, "simulated": s["simulated"]}
        mp = d / f"{h}.json"
        if not mp.exists():
            mp.write_text(json.dumps({**meta, "created": now()}, ensure_ascii=False), "utf-8")
        val = validate_signal(v); append(ctx, "experiment", "system", "ham veri arşivlendi", f"{h[:16]} n={len(v)}")
        return R.result(kpis=[R.kpi("SHA-256", h[:24] + "…"), R.kpi("Örnek", len(v)), R.kpi("Yeni arşiv", "evet" if new else "hayır (aynı içerik zaten var)"),
                              R.kpi("NaN", val["nan"], "", "ok" if not val["nan"] else "alarm"), R.kpi("Düz çizgi", "evet" if val["flatline"] else "hayır", "", "warn" if val["flatline"] else "ok"),
                              R.kpi("Kırpılmış örnek", val["clipped_samples"], "", "warn" if val["clipped_samples"] else "ok")],
                        data={"sha256": h, "new": new, **val}, simulated=s["simulated"],
                        notes=["Dosya içerik adresli (ad = SHA-256) ve salt-okunur; aynı içerik tekrar yazılamaz, değişiklik hash uyuşmazlığıyla görünür."])
    if tool_id == "verify":
        if p["mode"] == "integrity":
            d = data_dir("audit", "archive"); bad = []; n = 0; rows = []
            for f in sorted(d.glob("*.npy")):
                n += 1; ok = sha256(f.read_bytes()) == f.stem
                m = json.loads((d / f"{f.stem}.json").read_text("utf-8")) if (d / f"{f.stem}.json").exists() else {}
                rows.append([f.stem[:16] + "…", "tamam" if ok else "DEĞİŞTİRİLMİŞ", m.get("note"), (m.get("parent") or "-")[:16]])
                if not ok:
                    bad.append(f.stem)
            ok2, at = verify_chain(ctx.store("audit_log").all())
            return R.result(kpis=[R.kpi("Arşiv dosyası", n), R.kpi("Bozuk dosya", len(bad), "", "alarm" if bad else "ok"), R.kpi("Günlük zinciri", "bütün" if ok2 else f"bozuk #{at}", "", "ok" if ok2 else "alarm")],
                            tables=[R.table("Arşiv ve köken", ["SHA-256", "Durum", "Not", "Üst (köken)"], rows)], data={"files": n, "bad": len(bad), "chain_ok": ok2})
        s1 = ctx.call("fft", "spectrum", {"source": p["source"], "fs": p["fs"], "duration": p["duration"], "freq": p["freq"], "amp": p["amp"], "noise": p["noise"], "seed": 7})
        s2 = ctx.call("fft", "spectrum", {"source": p["source"], "fs": p["fs"], "duration": p["duration"], "freq": p["freq"], "amp": p["amp"], "noise": p["noise"], "seed": 7})
        h1, h2 = sha256(dump(s1["charts"]).encode()), sha256(dump(s2["charts"]).encode())
        return R.result(kpis=[R.kpi("Sonuç 1", h1[:16] + "…"), R.kpi("Sonuç 2", h2[:16] + "…"), R.kpi("Tekrarlanabilir", "evet" if h1 == h2 else "HAYIR", "", "ok" if h1 == h2 else "alarm")],
                        data={"same": h1 == h2}, simulated=True, notes=["Aynı veri + aynı parametre + aynı tohum → bit-bit aynı sonuç beklenir."])
    if tool_id == "sign":
        key = _key(); msg = str(p["report"]).encode("utf-8"); sig = hmac.new(key, msg, hashlib.sha256).hexdigest()
        if p["mode"] == "sign":
            append(ctx, "report", "system", "rapor imzalandı", sig[:16])
            return R.result(kpis=[R.kpi("İmza (HMAC-SHA256)", sig)], data={"signature": sig}, notes=["Anahtar yerel olarak data/suite/audit/hmac.key içinde (0600). İmza yalnız bu kuruluma ait anahtarla doğrulanır."])
        ok = hmac.compare_digest(sig, str(p["signature"]).strip().lower())
        return R.result(kpis=[R.kpi("İmza", "GEÇERLİ" if ok else "GEÇERSİZ", "", "ok" if ok else "alarm")], data={"valid": ok})
    raise KeyError(tool_id)
