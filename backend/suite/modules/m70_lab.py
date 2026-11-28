"""70 — Remote Laboratory & Management Center (kullanıcılar, RBAC, envanter, yedekleme)."""
import datetime as _dt
import hashlib
import hmac
import io
import json
import secrets
import time
import zipfile
import shutil

from backend.suite import contract
from backend.suite.contract import P, R

ROLES = [("admin", "Yönetici"), ("researcher", "Araştırmacı"), ("operator", "Operatör"),
         ("technician", "Teknisyen"), ("viewer", "Gözlemci")]
PERMS = {
    "admin": {"read", "write", "comment", "approve", "manage_users", "backup"},
    "researcher": {"read", "write", "comment"},
    "operator": {"read", "write", "comment"},
    "technician": {"read", "write"},
    "viewer": {"read"},
}
ACTIONS = [("create_user", "Kullanıcı oluştur", "manage_users"), ("delete_user", "Kullanıcı sil", "manage_users"),
           ("add_equipment", "Cihaz ekle", "write"), ("log_usage", "Cihaz kullanımı kaydet", "write"),
           ("schedule", "Bakım/kalibrasyon/deney planla", "write"), ("add_project", "Proje ekle", "write"),
           ("share", "Paylaş (deney/oturum/rapor)", "write"), ("comment", "Deney yorumu", "comment"),
           ("approve", "İnceleme ve onay", "approve"), ("backup", "Yedek al", "backup"),
           ("restore", "Yedekten geri yükle", "backup")]
ACT_PERM = {a: p for a, _, p in ACTIONS}
PBKDF2_ITERS = 200_000
SESSION_TIMEOUT_S = 900

MODULE = {
    "id": 70, "slug": "lab", "name": "Remote Laboratory & Management Center",
    "tr": "Uzaktan laboratuvar yönetimi", "category": "labmgmt",
    "summary": "Kullanıcı hesapları (PBKDF2), rol bazlı yetki, cihaz envanteri/planlama, denetim kaydı ve SHA-256 doğrulamalı yedekleme.",
    "features": [
        "Remote Measurement Viewing", "plan:Live Data Streaming", "Remote Dashboard", "plan:Remote Session Access",
        "plan:Remote Report Access", "Device Status Monitoring", "hw:Network Device Discovery",
        "plan:Multi-client Support", "plan:Remote Notifications", "Connection History",
        "Laboratory Equipment Inventory", "Equipment Usage History", "Maintenance Scheduling",
        "Calibration Scheduling", "Experiment Scheduling", "Researcher Management", "Operator Management",
        "Technician Management", "Laboratory Project Management",
        "User Accounts", "Role-Based Access Control", "Administrator", "Researcher", "Operator", "Viewer",
        "Project Permissions", "Shared Experiments", "Shared Sessions", "Shared Reports", "Experiment Comments",
        "Review and Approval",
        "plan:Local Data Protection", "hw:Encrypted Connections", "User Authentication", "Access Logs",
        "Audit History", "plan:Automated Backup", "Backup Verification", "Data Recovery", "Storage Monitoring",
        "plan:Session Timeout", "plan:Secure Remote Access"],
    "tools": [
        {"id": "remote", "group": "remote", "title": "Uzaktan izleme: cihaz durumu, canlı kanallar, bağlantı geçmişi",
         "params": [P.int("window_s", "Pencere", 2, 1, 30, "s"), P.int("history", "Geçmiş kaydı", 20, 1, 200)]},
        {"id": "accounts", "group": "users", "title": "Hesaplar, RBAC matrisi ve parola doğrulama",
         "params": [P.text("name", "Kullanıcı (boş = PBKDF2 öz-sınaması)", ""), P.text("password", "Parola", "")]},
        {"id": "equipment", "group": "equipment", "title": "Envanter, kullanım geçmişi, yaklaşan bakım/kalibrasyon",
         "params": [P.int("horizon_days", "Yaklaşan plan ufku", 30, 1, 365, "gün")]},
        {"id": "security", "group": "security", "title": "Denetim kaydı, depolama izleme, yedek doğrulama",
         "params": [P.int("limit", "Denetim kaydı sayısı", 20, 1, 200)]},
        {"id": "admin", "group": "users", "mutates": True, "title": "Yönetim işlemi (yetki denetimli; varsayılan önizleme)",
         "params": [P.sel("action", "İşlem", [(a, t) for a, t, _ in ACTIONS], "create_user"),
                    P.bool("commit", "Uygula (kapalı = yalnız önizleme)", False),
                    P.text("actor", "İşlemi yapan (boş = yerel konsol)", ""),
                    P.text("actor_password", "İşlemi yapanın parolası", ""),
                    P.text("name", "Ad / hedef", "demo_user"), P.sel("role", "Rol", ROLES, "viewer"),
                    P.text("password", "Parola (boş = rastgele geçici parola, bir kez gösterilir)", ""),
                    P.sel("kind", "Tür", [("maintenance", "Bakım"), ("calibration", "Kalibrasyon"),
                                         ("experiment", "Deney"), ("session", "Oturum"), ("report", "Rapor")],
                          "maintenance"),
                    P.text("when", "Tarih (YYYY-AA-GG)", ""), P.text("text", "Metin / üyeler / yedek adı", "")]},
    ],
}


# ------------------------------------------------------------ parola / RBAC
def hash_password(pw, salt=None, iters=PBKDF2_ITERS):
    salt = salt or secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, iters)
    return {"algo": "pbkdf2-sha256", "iters": iters, "salt": salt.hex(), "hash": h.hex()}


def verify_password(pw, rec):
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(rec["salt"]), int(rec["iters"]))
    return hmac.compare_digest(h.hex(), rec["hash"])


def can(role, perm):
    return perm in PERMS.get(role, set())


def _audit(ctx, actor, action, ok, detail=""):
    ctx.store("lab_audit").add({"actor": actor or "konsol", "action": action, "ok": bool(ok), "detail": detail,
                                "ts": time.time()})


def _user(ctx, name):
    return next((u for u in ctx.store("lab_users").all() if u.get("name") == name), None)


# ------------------------------------------------------------ yedekleme
def _backup_dir():
    return contract.STORE_DIR / "backups"


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def make_backup():
    src = contract.STORE_DIR
    src.mkdir(parents=True, exist_ok=True)
    files = sorted(f for f in src.iterdir() if f.is_file() and f.suffix == ".json")
    manifest = {f.name: _sha(f.read_bytes()) for f in files}
    bd = _backup_dir(); bd.mkdir(parents=True, exist_ok=True)
    path = bd / f"backup_{time.strftime('%Y%m%d_%H%M%S')}_{int(time.time() * 1e6) % 10 ** 6:06d}.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
        z.writestr("MANIFEST.json", json.dumps(manifest, indent=1))
    digest = _sha(path.read_bytes())
    path.with_suffix(".sha256").write_text(digest, "utf-8")
    return path, digest, len(files)


def verify_backup(path):
    """-> (ok, mesaj). Zip SHA-256 yan dosyası + her üyenin MANIFEST özeti."""
    try:
        data = path.read_bytes()
        side = path.with_suffix(".sha256")
        if not side.exists() or side.read_text("utf-8").strip() != _sha(data):
            return False, "zip SHA-256 uyuşmuyor/yan dosya yok"
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            man = json.loads(z.read("MANIFEST.json"))
            for n, h in man.items():
                if _sha(z.read(n)) != h:
                    return False, f"bozuk üye: {n}"
        return True, f"{len(man)} dosya doğrulandı"
    except Exception as e:
        return False, f"okunamadı: {e}"


def _backups():
    bd = _backup_dir()
    return sorted(bd.glob("backup_*.zip")) if bd.exists() else []


def restore_backup(path):
    ok, msg = verify_backup(path)
    if not ok:
        raise ValueError(f"Yedek doğrulanamadı, geri yükleme yapılmadı: {msg}")
    n = 0
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name == "MANIFEST.json" or "/" in name or "\\" in name or not name.endswith(".json"):
                continue
            (contract.STORE_DIR / name).write_bytes(z.read(name)); n += 1
    return n


def _dir_size(d):
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) if d.exists() else 0


# ------------------------------------------------------------ araçlar
def _remote(p, ctx):
    chans = ctx.live_channels()
    rows = [[c["id"], c["name"], c.get("display_unit", c.get("unit", "")), c.get("fs"), "evet" if c.get("active", True) else "hayır",
             "sim" if c.get("simulated") else "gerçek"] for c in chans]
    charts = []
    for c in chans[:3]:
        try:
            t, v = ctx.engine.channel_data(c["id"], last_s=float(p["window_s"]))
            if len(t) > 2:
                charts.append(R.line(f"Canlı: {c['name']}", t - t[0], {c["name"]: v}, "s", c.get("display_unit", "")))
        except Exception:
            pass
    hist = ctx.store("lab_audit").all()[-int(p["history"]):][::-1]
    htab = [[time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(h["ts"])), h["actor"], h["action"],
             "ok" if h["ok"] else "red"] for h in hist]
    tables = [R.table("Kanal / cihaz durumu", ["Kanal", "Ad", "Birim", "fs", "Aktif", "Kaynak"], rows),
              R.table("Bağlantı / işlem geçmişi", ["Zaman", "Kullanıcı", "İşlem", "Sonuç"], htab)]
    return R.result(kpis=[R.kpi("Kanal", len(chans)), R.kpi("Aktif", sum(1 for c in chans if c.get("active", True))),
                          R.kpi("Geçmiş kaydı", len(htab))],
                    charts=charts, tables=tables,
                    notes=["Uygulama yalnız 127.0.0.1 üzerinde dinler; uzak erişim, TLS ve çok istemci yok (plan)."],
                    simulated=any(c.get("simulated") for c in chans))


def _accounts(p, ctx):
    users = ctx.store("lab_users").all()
    mat = [[r] + ["✓" if can(r, k) else "–" for k in ("read", "write", "comment", "approve", "manage_users", "backup")]
           for r, _ in ROLES]
    tables = [R.table("RBAC izin matrisi", ["Rol", "Oku", "Yaz", "Yorum", "Onay", "Kullanıcı yön.", "Yedek"], mat),
              R.table("Hesaplar", ["Kullanıcı", "Rol", "Oluşturma"],
                      [[u["name"], u["role"], u.get("created", "")] for u in users])]
    kpis = [R.kpi("Hesap", len(users))]
    notes = []
    name = str(p["name"]).strip()
    if name:
        u = _user(ctx, name)
        ok = bool(u) and verify_password(str(p["password"]), u["pw"])
        _audit(ctx, name, "login", ok)
        kpis.append(R.kpi("Kimlik doğrulama", "doğru" if ok else "reddedildi", "", "ok" if ok else "alarm"))
    else:
        t0 = time.perf_counter()
        pw = secrets.token_urlsafe(8); rec = hash_password(pw)
        good, bad = verify_password(pw, rec), verify_password(pw + "x", rec)
        ms = (time.perf_counter() - t0) * 1e3
        kpis += [R.kpi("Doğru parola", "kabul" if good else "HATA", "", "ok" if good else "alarm"),
                 R.kpi("Yanlış parola", "red" if not bad else "HATA", "", "ok" if not bad else "alarm"),
                 R.kpi("PBKDF2 yineleme", PBKDF2_ITERS), R.kpi("2 türetme süresi", ms, "ms")]
        notes.append("Öz-sınama rastgele geçici parolayla yapıldı; hiçbir şey saklanmadı.")
    return R.result(kpis=kpis, tables=tables, notes=notes)


def _equipment(p, ctx):
    eq, use, sch = (ctx.store(n).all() for n in ("lab_equipment", "lab_usage", "lab_schedule"))
    today = _dt.date.today(); lim = today + _dt.timedelta(days=int(p["horizon_days"]))
    due, over = [], 0
    for s in sch:
        try:
            d = _dt.date.fromisoformat(s.get("when", ""))
        except ValueError:
            continue
        if s.get("done"):
            continue
        if d < today:
            over += 1
        if d <= lim:
            due.append([s.get("when"), s.get("kind"), s.get("name"), "GECİKMİŞ" if d < today else "yaklaşıyor"])
    tables = [R.table("Envanter", ["Cihaz", "Tür/not", "Kayıt"], [[e["name"], e.get("text", ""), e.get("created", "")] for e in eq]),
              R.table("Kullanım geçmişi", ["Cihaz", "Not", "Zaman"], [[u["name"], u.get("text", ""), u.get("created", "")] for u in use[-30:]]),
              R.table("Yaklaşan / geciken planlar", ["Tarih", "Tür", "Cihaz/Deney", "Durum"], sorted(due)),
              R.table("Personel", ["Kullanıcı", "Rol"], [[u["name"], u["role"]] for u in ctx.store("lab_users").all()
                                                          if u["role"] in ("researcher", "operator", "technician")])]
    return R.result(kpis=[R.kpi("Cihaz", len(eq)), R.kpi("Kullanım kaydı", len(use)), R.kpi("Planlı iş", len(sch)),
                          R.kpi("Geciken", over, "", "alarm" if over else "ok")], tables=tables,
                    notes=["Envanter boşsa 'admin' aracıyla cihaz ekleyin (commit açık)."] if not eq else [])


def _security(p, ctx):
    d = contract.STORE_DIR
    bks = _backups()
    brow, bad = [], 0
    for b in bks[-20:]:
        ok, msg = verify_backup(b); bad += (not ok)
        brow.append([b.name, f"{b.stat().st_size / 1024:.1f} KB", "geçerli" if ok else "BOZUK", msg])
    try:
        free = shutil.disk_usage(d if d.exists() else d.parent).free
    except OSError:
        free = 0
    aud = ctx.store("lab_audit").all()[-int(p["limit"]):][::-1]
    atab = [[time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(a["ts"])), a["actor"], a["action"],
             "ok" if a["ok"] else "red", a.get("detail", "")] for a in aud]
    return R.result(
        kpis=[R.kpi("Depo boyutu", _dir_size(d) / 1024, "KB"), R.kpi("Boş disk", free / 1e9, "GB"),
              R.kpi("Yedek", len(bks)), R.kpi("Bozuk yedek", bad, "", "alarm" if bad else "ok"),
              R.kpi("Oturum zaman aşımı (plan)", SESSION_TIMEOUT_S, "s")],
        tables=[R.table("Yedekler (SHA-256 doğrulaması)", ["Dosya", "Boyut", "Durum", "Ayrıntı"], brow),
                R.table("Denetim kaydı", ["Zaman", "Kullanıcı", "İşlem", "Sonuç", "Ayrıntı"], atab)],
        notes=["Parolalar PBKDF2-SHA256 + tuzla saklanır; yedek = depo JSON'larının zip'i + SHA-256 yan dosyası."])


def _admin(p, ctx):
    act = p["action"]
    if act not in ACT_PERM:
        raise ValueError("Bilinmeyen işlem")
    actor = str(p["actor"]).strip()
    if actor:
        u = _user(ctx, actor)
        if not u or not verify_password(str(p["actor_password"]), u["pw"]):
            _audit(ctx, actor, act, False, "kimlik doğrulama başarısız")
            raise ValueError("Kimlik doğrulama başarısız")
        role = u["role"]
    else:
        role = "admin"  # yerel konsol (yalnız 127.0.0.1)
    if not can(role, ACT_PERM[act]):
        _audit(ctx, actor, act, False, f"yetki yok ({role})")
        raise ValueError(f"Yetki yok: '{role}' rolü '{ACT_PERM[act]}' iznine sahip değil")
    name, commit = str(p["name"]).strip(), bool(p["commit"])
    notes = [] if commit else ["Önizleme: hiçbir şey yazılmadı (commit kapalı)."]
    kpis = [R.kpi("İşlem", act), R.kpi("Yetki", "var", "", "ok"), R.kpi("Uygulandı", "evet" if commit else "hayır")]
    if act in ("create_user", "delete_user", "add_equipment", "log_usage", "schedule", "add_project", "share",
               "comment", "approve") and not name:
        raise ValueError("Ad / hedef boş olamaz")
    if act in ("schedule",) and p["when"]:
        try:
            _dt.date.fromisoformat(str(p["when"]))
        except ValueError:
            raise ValueError("Tarih YYYY-AA-GG biçiminde olmalı")
    users = ctx.store("lab_users")
    if act == "create_user":
        if _user(ctx, name):
            raise ValueError(f"Kullanıcı zaten var: {name}")
        pw = str(p["password"]); gen = not pw
        if gen:
            pw = secrets.token_urlsafe(12)
        elif len(pw) < 8:
            raise ValueError("Parola en az 8 karakter olmalı")
        if commit:
            users.add({"name": name, "role": p["role"], "pw": hash_password(pw)})
            if gen:
                notes.append(f"Geçici parola (yalnız şimdi gösterilir, saklanmaz): {pw}")
        else:
            notes.append("Parola boşsa rastgele geçici parola üretilir ve bir kez gösterilir.")
    elif act == "delete_user":
        u = _user(ctx, name)
        if not u:
            raise ValueError(f"Kullanıcı yok: {name}")
        if commit:
            users.delete(u["id"])
    elif act == "backup":
        if commit:
            path, dg, n = make_backup()
            notes.append(f"Yedek: {path.name} · SHA-256 {dg[:16]}… · {n} dosya")
        else:
            notes.append(f"Yedeklenecek dosya sayısı: {len([f for f in contract.STORE_DIR.glob('*.json')]) if contract.STORE_DIR.exists() else 0}")
    elif act == "restore":
        bks = _backups()
        sel = next((b for b in bks if b.name == str(p["text"]).strip()), bks[-1] if bks and not str(p["text"]).strip() else None)
        if sel is None:
            raise ValueError("Geri yüklenecek yedek bulunamadı (Metin alanına yedek adını yazın)")
        ok, msg = verify_backup(sel)
        notes.append(f"{sel.name}: {msg}")
        if commit:
            notes.append(f"{restore_backup(sel)} dosya geri yüklendi")
        elif not ok:
            raise ValueError(f"Yedek doğrulanamadı: {msg}")
    else:
        store, rec = {"add_equipment": ("lab_equipment", {"name": name, "text": p["text"]}),
                      "log_usage": ("lab_usage", {"name": name, "text": p["text"], "by": actor or "konsol"}),
                      "schedule": ("lab_schedule", {"name": name, "kind": p["kind"], "when": p["when"]}),
                      "add_project": ("lab_projects", {"name": name, "members": p["text"]}),
                      "share": ("lab_shares", {"name": name, "kind": p["kind"], "with": p["text"]}),
                      "comment": ("lab_comments", {"name": name, "text": p["text"], "by": actor or "konsol"}),
                      "approve": ("lab_approvals", {"name": name, "approved_by": actor or "konsol", "note": p["text"]})}[act]
        if commit:
            ctx.store(store).add(rec)
    if commit:
        _audit(ctx, actor, act, True, name)
    return R.result(kpis=kpis, notes=notes)


def run(tool, p, ctx):
    fn = {"remote": _remote, "accounts": _accounts, "equipment": _equipment, "security": _security,
          "admin": _admin}.get(tool)
    if fn is None:
        raise KeyError(tool)
    return fn(p, ctx)
