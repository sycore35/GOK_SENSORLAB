"""68 — Eklenti ve uzantı yöneticisi (data/suite/plugins/<ad>/plugin.json manifestleri)."""
import importlib.util
import json
import re

from backend.suite import contract
from backend.suite.contract import P, R

PLATFORM_VERSION = (1, 0, 0)
CATS = ["Hardware Drivers", "Sensor Definitions", "Signal Processing Blocks", "Analysis Algorithms",
        "Protocol Decoders", "Visualization Widgets", "Export Plugins", "Report Templates", "Test Procedures",
        "Python Extensions"]
PERMS = {"read_data", "write_data", "network_local", "hardware", "filesystem"}
_NAME = re.compile(r"^[a-z0-9_]{2,40}$")

MODULE = {
    "id": 68, "slug": "plugins", "name": "Plugin & Extension Manager", "tr": "Eklenti yönetimi",
    "category": "integrations",
    "summary": "Manifest tabanlı eklenti keşfi, kurulum kaydı, etkin/pasif, sürüm, bağımlılık ve uyumluluk denetimi.",
    "features": [*CATS, "Plugin Discovery", "Plugin Installation", "Plugin Enable/Disable", "Plugin Versioning",
                 "Dependency Management", "Compatibility Validation", "plan:Plugin Permissions",
                 "Plugin Configuration", "Plugin Diagnostics", "plan:Custom Plugin SDK"],
    "tools": [
        {"id": "discover", "title": "Eklentileri keşfet", "params": []},
        {"id": "install", "title": "Eklenti kaydı oluştur (manifest)", "mutates": True,
         "params": [P.text("name", "Ad (a-z, 0-9, _)", "ornek_eklenti"), P.sel("category", "Kategori", CATS, CATS[3]),
                    P.text("version", "Sürüm", "1.0.0"), P.text("requires", "Python bağımlılıkları (virgülle)", "numpy"),
                    P.text("min_platform", "Asgari platform", "1.0.0"),
                    P.text("permissions", "İzinler (virgülle)", "read_data"),
                    P.text("config", "Yapılandırma (JSON)", "{}")]},
        {"id": "toggle", "title": "Etkinleştir / pasifleştir", "mutates": True,
         "params": [P.text("name", "Ad", "ornek_eklenti"), P.bool("enabled", "Etkin", True)]},
        {"id": "diagnostics", "title": "Tanılama: bağımlılık ve uyumluluk", "params": []},
    ],
}


def plugins_dir():
    return contract.STORE_DIR / "plugins"


def _ver(s):
    try:
        return tuple(int(x) for x in str(s).split("."))
    except ValueError:
        return None


def discover(base=None):
    """Manifestleri oku -> [dict]; bozuk manifest 'error' alanıyla gelir."""
    base = base or plugins_dir()
    out = []
    if not base.is_dir():
        return out
    for d in sorted(base.iterdir()):
        f = d / "plugin.json"
        if not f.is_file():
            continue
        try:
            m = json.loads(f.read_text("utf-8"))
            if not isinstance(m, dict):
                raise ValueError("manifest nesne değil")
            m.setdefault("name", d.name); m["_dir"] = d.name
        except ValueError as e:
            m = {"name": d.name, "_dir": d.name, "error": str(e)}
        out.append(m)
    return out


def check(m):
    """Manifest sorunları listesi."""
    if m.get("error"):
        return [f"manifest okunamadı: {m['error']}"]
    probs = []
    if m.get("category") not in CATS:
        probs.append(f"bilinmeyen kategori: {m.get('category')}")
    v = _ver(m.get("version"))
    if v is None:
        probs.append("sürüm geçersiz")
    mp = _ver(m.get("min_platform", "0"))
    if mp is None or mp > PLATFORM_VERSION:
        probs.append(f"platform uyumsuz (gerekli {m.get('min_platform')})")
    for dep in m.get("requires", []):
        try:
            ok = importlib.util.find_spec(dep) is not None
        except Exception:
            ok = False
        if not ok:
            probs.append(f"bağımlılık yok: {dep}")
    bad = set(m.get("permissions", [])) - PERMS
    if bad:
        probs.append(f"geçersiz izin: {', '.join(sorted(bad))}")
    return probs


def _core(ctx):
    reg = getattr(ctx, "registry", None)
    return sorted(reg.by_id.items()) if reg else []


def run(tool, p, ctx):
    if tool == "discover":
        ps = discover()
        rows = [[m["name"], m.get("category", "-"), m.get("version", "-"),
                 "etkin" if m.get("enabled", True) else "pasif"] for m in ps]
        return R.result(kpis=[R.kpi("Harici eklenti", len(ps)), R.kpi("Çekirdek eklenti (yerleşik modül)", len(_core(ctx)))],
                        tables=[R.table("Harici eklentiler", ["Ad", "Kategori", "Sürüm", "Durum"], rows)],
                        notes=[f"Konum: {plugins_dir()}", "Yerleşik modüller çekirdek eklenti sayılır; harici eklenti kodu çalıştırılmaz."])
    if tool == "install":
        name = str(p["name"]).strip()
        if not _NAME.match(name):
            raise ValueError("Ad yalnız küçük harf, rakam ve _ içermeli (2-40).")
        try:
            cfg = json.loads(p["config"] or "{}")
        except ValueError:
            raise ValueError("Yapılandırma geçerli JSON değil.")
        split = lambda s: [x.strip() for x in str(s).split(",") if x.strip()]
        m = {"name": name, "category": p["category"], "version": p["version"], "enabled": True,
             "requires": split(p["requires"]), "min_platform": p["min_platform"],
             "permissions": split(p["permissions"]), "config": cfg}
        d = plugins_dir() / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "plugin.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
        probs = check(m)
        return R.result(kpis=[R.kpi("Kaydedildi", name, "", "ok" if not probs else "warn"),
                              R.kpi("Sorun", len(probs), "", "ok" if not probs else "warn")],
                        notes=probs or ["Manifest geçerli."])
    if tool == "toggle":
        f = plugins_dir() / str(p["name"]) / "plugin.json"
        if not _NAME.match(str(p["name"])) or not f.is_file():
            raise ValueError(f"Eklenti bulunamadı: {p['name']}")
        m = json.loads(f.read_text("utf-8")); m["enabled"] = bool(p["enabled"])
        f.write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
        return R.result(kpis=[R.kpi("Durum", "etkin" if m["enabled"] else "pasif")])
    if tool == "diagnostics":
        rows = []
        for m in discover():
            probs = check(m)
            rows.append([m["name"], m.get("version", "-"), "tamam" if not probs else "; ".join(probs)])
        bad = sum(r[2] != "tamam" for r in rows)
        return R.result(kpis=[R.kpi("Denetlenen", len(rows)), R.kpi("Sorunlu", bad, "", "ok" if not bad else "warn")],
                        tables=[R.table("Tanılama", ["Eklenti", "Sürüm", "Sonuç"], rows)],
                        notes=["Eklenti yoksa boş liste normaldir; 'Eklenti kaydı oluştur' ile ekleyin."])
    raise KeyError(tool)
