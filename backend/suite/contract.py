"""
Modül sözleşmesi. Her modül backend/suite/modules/mNN_<slug>.py dosyasıdır ve şunları tanımlar:

    MODULE = {
        "id": 13, "slug": "oscilloscope", "name": "Digital Oscilloscope", "tr": "Dijital osiloskop",
        "category": "live",                 # categories.CATEGORIES anahtarı
        "summary": "Tek cümle açıklama",
        "view": "osiloskop",                # (opsiyonel) mevcut el yapımı ekran rotası
        "features": ["Real-time waveform", "hw:PicoScope Integration", ...],
        "tools": [ {"id": "capture", "title": "Yakala", "group": None,
                    "params": [P.source(), P.num("window_s", "Pencere", 2, 0.1, 60, "s"), ...]} ],
    }
    def run(tool: str, params: dict, ctx: Ctx) -> dict   # R.result(...) döndürür

Özellik etiketleri: düz metin = uygulandı ve bir araçla çalıştırılabilir; "hw:" = fiziksel donanım /
üretici SDK'sı gerektirir (sürücü arayüzü hazır, donanımsız doğrulanamaz); "plan:" = henüz yok.
"""
import json
import math
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

from backend.suite import signals

STORE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "suite"
_LOCK = threading.Lock()


# ---------------------------------------------------------------- parametreler
class P:
    @staticmethod
    def num(name, label, default, lo=None, hi=None, unit="", step=None):
        return {"name": name, "label": label, "type": "number", "default": default, "min": lo, "max": hi,
                "unit": unit, "step": step}

    @staticmethod
    def int(name, label, default, lo=None, hi=None, unit=""):
        return {"name": name, "label": label, "type": "int", "default": default, "min": lo, "max": hi, "unit": unit}

    @staticmethod
    def sel(name, label, options, default=None):
        opts = [o if isinstance(o, (list, tuple)) else (o, o) for o in options]
        return {"name": name, "label": label, "type": "select", "options": [list(o) for o in opts],
                "default": default if default is not None else opts[0][0]}

    @staticmethod
    def text(name, label, default="", multiline=False):
        return {"name": name, "label": label, "type": "textarea" if multiline else "text", "default": default}

    @staticmethod
    def bool(name, label, default=False):
        return {"name": name, "label": label, "type": "bool", "default": default}

    @staticmethod
    def source(name="source", label="Sinyal kaynağı", default="gen:sine"):
        """'live:<kanal_id>' (canlı tampon) veya 'gen:<tür>' (signals.KINDS). Arayüz listeyi doldurur."""
        return {"name": name, "label": label, "type": "source", "default": default}

    @staticmethod
    def gen():
        """Sentetik kaynak için ortak parametreler (canlı kaynakta duration = pencere)."""
        return [P.num("freq", "Frekans", 50, 0.01, 1e5, "Hz"), P.num("amp", "Genlik", 1, 0, 1e6),
                P.num("noise", "Gürültü σ", 0.02, 0, 1e3), P.num("fs", "Örnekleme", 2000, 1, 1e6, "Hz"),
                P.num("duration", "Süre / pencere", 2, 0.01, 600, "s")]


def defaults(tool: Dict[str, Any]) -> Dict[str, Any]:
    return {p["name"]: p.get("default") for p in tool.get("params", [])}


# ---------------------------------------------------------------- sonuçlar
def _clean(x):
    if isinstance(x, np.ndarray):
        x = x.tolist()
    if isinstance(x, (list, tuple)):
        return [_clean(i) for i in x]
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (np.floating, float)):
        f = float(x)
        return f if math.isfinite(f) else None
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, np.bool_):
        return bool(x)
    return x


def _decimate(x, ys, max_points=1500):
    n = len(x)
    if n <= max_points:
        return x, ys
    idx = np.linspace(0, n - 1, max_points).astype(int)
    return np.asarray(x)[idx], [np.asarray(y)[idx] for y in ys]


class R:
    @staticmethod
    def kpi(label, value, unit="", status=None):
        """status: None | ok | warn | alarm"""
        return {"label": label, "value": value, "unit": unit, "status": status}

    @staticmethod
    def line(title, x, series: Dict[str, Any], xlabel="", ylabel="", kind="line", logx=False, logy=False,
             max_points=1500):
        """series: {"ad": y_dizisi}. kind: line | scatter | bar | step"""
        names = list(series.keys())
        xs, ys = _decimate(np.asarray(x, dtype=float), [np.asarray(series[k], dtype=float) for k in names],
                           max_points if kind != "bar" else 10 ** 9)
        return {"type": kind, "title": title, "x": xs, "series": [{"name": k, "y": y} for k, y in zip(names, ys)],
                "xlabel": xlabel, "ylabel": ylabel, "logx": logx, "logy": logy}

    @staticmethod
    def bar(title, labels: List[str], values, xlabel="", ylabel=""):
        return {"type": "bar", "title": title, "labels": list(labels),
                "series": [{"name": ylabel or title, "y": np.asarray(values, dtype=float)}],
                "xlabel": xlabel, "ylabel": ylabel}

    @staticmethod
    def heatmap(title, x, y, z, xlabel="", ylabel="", zlabel=""):
        """z: len(y) x len(x) matris (ör. dB)."""
        z = np.asarray(z, dtype=float)
        if z.shape[1] > 400:
            idx = np.linspace(0, z.shape[1] - 1, 400).astype(int); z = z[:, idx]; x = np.asarray(x)[idx]
        if z.shape[0] > 200:
            idy = np.linspace(0, z.shape[0] - 1, 200).astype(int); z = z[idy, :]; y = np.asarray(y)[idy]
        return {"type": "heatmap", "title": title, "x": x, "y": y, "z": z, "xlabel": xlabel, "ylabel": ylabel,
                "zlabel": zlabel}

    @staticmethod
    def table(title, columns: List[str], rows: List[List[Any]]):
        return {"title": title, "columns": columns, "rows": rows}

    @staticmethod
    def result(kpis=None, charts=None, tables=None, notes=None, data=None, simulated=False):
        return _clean({"kpis": kpis or [], "charts": charts or [], "tables": tables or [],
                       "notes": notes or [], "data": data or {}, "simulated": bool(simulated)})


# ---------------------------------------------------------------- kalıcı depo
class Store:
    """Basit JSON kayıt deposu (data/suite/<ad>.json). Kayıtlar 'id' alanı taşır."""

    def __init__(self, name: str):
        self.path = STORE_DIR / f"{name}.json"

    def _read(self) -> List[Dict[str, Any]]:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (FileNotFoundError, ValueError):
            return []

    def _write(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(_clean(rows), ensure_ascii=False, indent=1), "utf-8")
        tmp.replace(self.path)

    def all(self) -> List[Dict[str, Any]]:
        with _LOCK:
            return self._read()

    def get(self, rid):
        return next((r for r in self.all() if r.get("id") == rid), None)

    def add(self, row: Dict[str, Any]) -> Dict[str, Any]:
        with _LOCK:
            rows = self._read()
            row = {"id": row.get("id") or uuid.uuid4().hex[:10], "created": time.strftime("%Y-%m-%d %H:%M:%S"),
                   **row}
            rows.append(row); self._write(rows)
            return row

    def update(self, rid, patch: Dict[str, Any]):
        with _LOCK:
            rows = self._read()
            for r in rows:
                if r.get("id") == rid:
                    r.update(patch); self._write(rows); return r
            raise KeyError(f"Kayıt yok: {rid}")

    def delete(self, rid) -> bool:
        with _LOCK:
            rows = self._read(); n = len(rows)
            rows = [r for r in rows if r.get("id") != rid]; self._write(rows)
            return len(rows) < n


# ---------------------------------------------------------------- bağlam
class Ctx:
    """Modüllerin ortak altyapıya erişimi: canlı motor, sinyal kaynağı, depo, modüller arası çağrı."""

    def __init__(self, engine=None, registry=None):
        self._engine = engine
        self.registry = registry

    @property
    def engine(self):
        if self._engine is None:
            from backend.lab.api import get_engine
            self._engine = get_engine()
        return self._engine

    def store(self, name: str) -> Store:
        return Store(name)

    def live_channels(self) -> List[Dict[str, Any]]:
        try:
            return self.engine.channel_list()
        except Exception:
            return []

    def signal(self, params: Dict[str, Any], key: str = "source") -> Dict[str, Any]:
        """Kaynağı çöz -> {"t","v","fs","unit","name","simulated"}. Sentetikte P.gen() parametreleri kullanılır."""
        src = str(params.get(key) or "gen:sine")
        if src.startswith("live:"):
            cid = src[5:]
            dur = float(params.get("duration") or params.get("window_s") or 2.0)
            t, v = self.engine.channel_data(cid, last_s=dur)
            if len(t) < 8:
                raise ValueError(f"Kanalda yeterli veri yok: {cid}")
            ch = next((c for c in self.engine.channel_list() if c["id"] == cid), {})
            return {"t": t - t[0], "v": v, "fs": self.engine.channel_fs(cid), "unit": ch.get("display_unit", "V"),
                    "name": ch.get("name", cid), "simulated": bool(ch.get("simulated"))}
        kind = src[4:] if src.startswith("gen:") else src
        t, v, fs = signals.generate(kind, params)
        return {"t": t, "v": v, "fs": fs, "unit": params.get("unit") or "V", "name": signals.KINDS.get(kind, kind),
                "simulated": True}

    def call(self, slug: str, tool: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Başka bir modülün aracını çağır (modüller arası ortak altyapı)."""
        return self.registry.run(slug, tool, params or {}, self)
