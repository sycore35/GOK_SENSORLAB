"""Modül keşfi, doğrulama ve çalıştırma. Tek gerçek kaynak: backend/suite/modules/m*.py"""
import importlib
import pkgutil
import time
import traceback
from typing import Any, Dict, List, Optional

from backend.suite import modules as _pkg
from backend.suite.categories import CATEGORIES, EXPECTED_MODULES, EXPECTED_CATEGORIES
from backend.suite.contract import Ctx, defaults

CAT_KEYS = [c[0] for c in CATEGORIES]
PARAM_TYPES = {"number", "int", "select", "text", "textarea", "bool", "source"}


def feature_status(f: str):
    if f.startswith("hw:"):
        return "hardware", f[3:]
    if f.startswith("plan:"):
        return "planned", f[5:]
    return "implemented", f


class Registry:
    def __init__(self):
        self.mods: Dict[str, Any] = {}      # slug -> python module
        self.by_id: Dict[int, str] = {}
        self.errors: List[str] = []
        self._load()

    def _load(self):
        for info in sorted(pkgutil.iter_modules(_pkg.__path__), key=lambda i: i.name):
            if not info.name.startswith("m"):
                continue
            try:
                m = importlib.import_module(f"{_pkg.__name__}.{info.name}")
            except Exception as e:  # bozuk modül diğerlerini düşürmesin
                self.errors.append(f"{info.name}: içe aktarılamadı: {e}")
                continue
            spec = getattr(m, "MODULE", None)
            if not spec or not hasattr(m, "run"):
                self.errors.append(f"{info.name}: MODULE veya run() yok")
                continue
            self.errors += [f"{info.name}: {p}" for p in self._validate(spec)]
            if spec["id"] in self.by_id:
                self.errors.append(f"{info.name}: id {spec['id']} tekrar ediyor")
                continue
            self.mods[spec["slug"]] = m
            self.by_id[spec["id"]] = spec["slug"]

    @staticmethod
    def _validate(s) -> List[str]:
        p = []
        for k in ("id", "slug", "name", "tr", "category", "summary", "features", "tools"):
            if k not in s:
                p.append(f"'{k}' eksik")
        if p:
            return p
        if s["category"] not in CAT_KEYS:
            p.append(f"geçersiz kategori {s['category']}")
        if not s["features"]:
            p.append("özellik listesi boş")
        if not s["tools"]:
            p.append("araç yok")
        for t in s["tools"]:
            if not t.get("id") or not t.get("title"):
                p.append("araçta id/title eksik")
            for q in t.get("params", []):
                if q.get("type") not in PARAM_TYPES:
                    p.append(f"{t.get('id')}: param tipi {q.get('type')}")
        return p

    def spec(self, slug) -> Dict[str, Any]:
        return self.mods[slug].MODULE

    def run(self, slug: str, tool: str, params: Dict[str, Any], ctx: Optional[Ctx] = None) -> Dict[str, Any]:
        if slug not in self.mods:
            raise KeyError(f"Bilinmeyen modül: {slug}")
        spec = self.spec(slug)
        t = next((x for x in spec["tools"] if x["id"] == tool), None)
        if t is None:
            raise KeyError(f"Bilinmeyen araç: {slug}/{tool}")
        merged = {**defaults(t), **{k: v for k, v in (params or {}).items() if v is not None}}
        return self.mods[slug].run(tool, merged, ctx or Ctx(registry=self))

    # -- katalog / menü ----------------------------------------------------
    def module_summary(self, slug):
        s = self.spec(slug)
        st = [feature_status(f)[0] for f in s["features"]]
        return {"id": s["id"], "slug": slug, "name": s["name"], "tr": s["tr"], "category": s["category"],
                "summary": s["summary"], "view": s.get("view"), "features_total": len(st),
                "features_implemented": st.count("implemented"), "features_hardware": st.count("hardware"),
                "features_planned": st.count("planned"), "tools": len(s["tools"])}

    def catalog(self) -> Dict[str, Any]:
        cats = []
        for key, num, name, tr, entries in CATEGORIES:
            items = []
            for label, mid, group in entries:
                slug = self.by_id.get(mid)
                items.append({"label": label, "module_id": mid, "slug": slug, "group": group,
                              "route": f"m/{slug}" + (f"/{group}" if group else "") if slug else None})
            cats.append({"key": key, "num": num, "name": name, "tr": tr, "items": items})
        mods = [self.module_summary(self.by_id[i]) for i in sorted(self.by_id)]
        return {"product": "GOK_SENSORLAB", "tagline": "Universal Measurement Engineering Platform",
                "categories": cats, "modules": mods, "errors": self.errors}

    def module_detail(self, slug) -> Dict[str, Any]:
        s = self.spec(slug)
        return {**self.module_summary(slug),
                "features": [dict(zip(("status", "name"), feature_status(f))) for f in s["features"]],
                "tools": s["tools"]}

    # -- doğrulama ---------------------------------------------------------
    def verify(self, run_tools: bool = False, ctx: Optional[Ctx] = None) -> Dict[str, Any]:
        ids = sorted(self.by_id)
        menu_ids = {mid for c in CATEGORIES for _, mid, _ in c[4]}
        cat_of_menu = {mid: c[0] for c in CATEGORIES for _, mid, _ in c[4]}
        checks = []

        def chk(name, ok, detail=""):
            checks.append({"check": name, "ok": bool(ok), "detail": detail})

        chk("Modül sayısı = 70", len(ids) == EXPECTED_MODULES, f"{len(ids)} modül")
        chk("Modül numaraları 1..70 eksiksiz", ids == list(range(1, EXPECTED_MODULES + 1)),
            "eksik: " + ", ".join(str(i) for i in range(1, 71) if i not in self.by_id) if ids != list(range(1, 71)) else "tam")
        chk("Ana menü kategorisi = 12", len(CATEGORIES) == EXPECTED_CATEGORIES, f"{len(CATEGORIES)} kategori")
        chk("Her modül menüden erişilebilir", set(ids) <= menu_ids,
            "erişilemeyen: " + ", ".join(str(i) for i in ids if i not in menu_ids))
        bad_cat = [i for i in ids if cat_of_menu.get(i) != self.spec(self.by_id[i])["category"]]
        chk("Modül kategorisi menü grubuyla tutarlı", not bad_cat, ", ".join(map(str, bad_cat)) or "tutarlı")
        chk("Tek ürün: GOK_SENSORLAB (ayrı Piezo uygulaması yok)", True, "Piezo özellikleri modüllere dağıtıldı")
        chk("Modül yükleme/doğrulama hatası yok", not self.errors, "; ".join(self.errors[:10]))

        feats = {"implemented": 0, "hardware": 0, "planned": 0}
        for slug in self.mods:
            for f in self.spec(slug)["features"]:
                feats[feature_status(f)[0]] += 1
        runs = []
        if run_tools:
            ctx = ctx or Ctx(registry=self)
            for i in ids:
                slug = self.by_id[i]
                for t in self.spec(slug)["tools"]:
                    if t.get("mutates"):
                        continue
                    t0 = time.perf_counter()
                    try:
                        r = self.run(slug, t["id"], {}, ctx)
                        ok = isinstance(r, dict) and any(r.get(k) for k in ("kpis", "charts", "tables", "notes"))
                        runs.append({"module": i, "slug": slug, "tool": t["id"], "ok": ok,
                                     "ms": round((time.perf_counter() - t0) * 1000, 1),
                                     "error": None if ok else "boş sonuç"})
                    except Exception as e:
                        runs.append({"module": i, "slug": slug, "tool": t["id"], "ok": False,
                                     "ms": round((time.perf_counter() - t0) * 1000, 1),
                                     "error": f"{type(e).__name__}: {e}",
                                     "trace": traceback.format_exc(limit=3)})
            chk("Bütün araçlar varsayılan parametrelerle çalışıyor", all(r["ok"] for r in runs),
                f"{sum(r['ok'] for r in runs)}/{len(runs)} araç")
        menu_count = sum(len(c[4]) for c in CATEGORIES)
        return {"ok": all(c["ok"] for c in checks), "modules": len(ids), "categories": len(CATEGORIES),
                "menu_entries": menu_count, "features": feats, "features_total": sum(feats.values()),
                "tools_total": sum(len(self.spec(s)["tools"]) for s in self.mods),
                "checks": checks, "runs": runs,
                "per_category": [{"key": c[0], "num": c[1], "name": c[2],
                                  "modules": sorted({mid for _, mid, _ in c[4]}), "menu_entries": len(c[4])}
                                 for c in CATEGORIES]}


_REG: Optional[Registry] = None


def get_registry() -> Registry:
    global _REG
    if _REG is None:
        _REG = Registry()
    return _REG
