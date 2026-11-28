"""Arayüzde görünen Türkçe metinleri topla -> frontend/i18n/_strings_tr.json (çeviri için girdi)."""
import json, re, sys, tempfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TR = re.compile(r"[çğıöşüÇĞİÖŞÜ]|\b(ve|ile|yok|bir|için|veya|kanal|ölçüm|sinyal|araç|kayıt|değer|süre|sayı|sanal|hata|durum|kaynak|bağla|seç|aralık|örnek|sıklık|hız|birim|ad|eşik|deney|rapor|sensör|cihaz|giriş|çıkış|gürültü|genlik|frekans|pencere|ortalama|tepe|alt|üst|toplam|uyarı|tamam|kapat|aç|başlat|durdur)\b", re.I)
strings = set()


def add(s):
    if not isinstance(s, str):
        return
    s = s.strip()
    if 2 <= len(s) <= 400 and TR.search(s) and not s.startswith(("http", "/", "#")):
        strings.add(s)


class P(HTMLParser):
    skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"): self.skip += 1
        for k, v in attrs:
            if k in ("title", "placeholder", "aria-label", "alt") and v: add(v)
    def handle_endtag(self, tag):
        if tag in ("script", "style"): self.skip -= 1
    def handle_data(self, d):
        if not self.skip: add(re.sub(r"\s+", " ", d))


P().feed((ROOT / "frontend/index.html").read_text("utf-8"))
for js in ["scope.js", "instruments.js", "hwcode.js", "sources.js", "suite.js", "suite_dashboard.js", "app.js", "lab.js", "dashboard.js", "charts.js", "connection.js", "nav.js"]:
    src = (ROOT / "frontend/js" / js).read_text("utf-8")
    for m in re.finditer(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`([^`]*)`', src):
        t = m.group(1) or m.group(2) or m.group(3) or ""
        if "<" in t or "${" in t:
            for part in re.split(r"<[^>]+>|\$\{(?:[^{}]|\{[^{}]*\})*\}", t): add(part)
        else:
            add(t)

from backend.suite import contract
contract.STORE_DIR = Path(tempfile.mkdtemp()) / "store"
from backend.lab import api as lab_api, sensorcal, experiments
sensorcal.SENSOR_DIR = Path(tempfile.mkdtemp()); experiments.EXPERIMENTS_DIR = Path(tempfile.mkdtemp())
from backend.lab.engine import LabEngine
from backend.lab.hardware import HardwareManager
from backend.suite.registry import Registry
from backend.suite.contract import Ctx
from backend.suite.categories import CATEGORIES
from backend.suite import signals

class C:
    t = 1000.0
    def __call__(self): return self.t
c = C(); e = LabEngine(clock=c); e.start(threaded=False)
for _ in range(60): c.t += 0.05; e.tick()
lab_api.set_engine(e)
reg = Registry(); ctx = Ctx(engine=e, registry=reg)
for cat in CATEGORIES: add(cat[3])
for v in signals.KINDS.values(): add(v)
for d in HardwareManager().status(): add(d["title"]); add(d["description"])
for ch in e.channel_list(): add(ch["name"])
for slug in reg.mods:
    sp = reg.spec(slug); add(sp["tr"]); add(sp["summary"])
    for f in sp["features"]: add(f.split(":", 1)[-1])
    for t in sp["tools"]:
        add(t["title"])
        for p in t.get("params", []):
            add(p.get("label")); add(p.get("unit"))
            for o in p.get("options", []) or []: add(o[1])
        try:
            r = reg.run(slug, t["id"], {}, ctx)
        except Exception:
            continue
        for k in r["kpis"]: add(k["label"]); add(str(k.get("unit") or "")); add(k["value"] if isinstance(k["value"], str) else None)
        for ch in r["charts"]:
            add(ch.get("title")); add(ch.get("xlabel")); add(ch.get("ylabel")); add(ch.get("zlabel"))
            for s in ch.get("series", []): add(s.get("name"))
            for l in ch.get("labels", []) or []: add(str(l))
        for tb in r["tables"]:
            add(tb["title"]); [add(x) for x in tb["columns"]]
            for row in tb["rows"][:40]:
                for cell in row:
                    if isinstance(cell, str): add(cell)
        for n in r["notes"]: add(n)
out = ROOT / "frontend/i18n/_strings_tr.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(sorted(strings), ensure_ascii=False, indent=0), "utf-8")
print(len(strings), sum(len(s) for s in strings))
