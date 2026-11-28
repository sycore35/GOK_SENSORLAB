"""
GÖK SENSORLAB - Oturum Yönetimi (Deney kaydet / yeniden aç)
Her deney: data/experiments/<id>/ { config.json, data.npz, annotations.json }.
Silme işlemi bilerek yoktur; yalnızca ekleme ve okuma.
"""

import json
import re
import time
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

import numpy as np

from backend.config import DATA_DIR

EXPERIMENTS_DIR = DATA_DIR / "experiments"
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]+", "_", (name or "").strip())[:40].strip("_")
    return s or "deney"


def _safe_key(cid: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", cid)


def save_experiment(engine, name: str = "", notes: str = "", window_s: Optional[float] = None,
                    base_dir: Optional[Path] = None, extra_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    base = base_dir or EXPERIMENTS_DIR
    base.mkdir(parents=True, exist_ok=True)
    exp_id = f"{time.strftime('%Y%m%d-%H%M%S')}_{_slug(name)}"
    d = base / exp_id
    n = 1
    while d.exists():
        n += 1
        d = base / f"{exp_id}-{n}"
    d.mkdir()
    arrays: Dict[str, np.ndarray] = {}
    ch_meta: Dict[str, Any] = {}
    for cid, c in engine.channels.items():
        t, v = engine.channel_data(cid, last_s=window_s, calibrated=False)
        if len(t) == 0:
            continue
        k = _safe_key(cid)
        arrays[f"t__{k}"] = t
        arrays[f"v__{k}"] = v
        ch_meta[cid] = {"key": k, "id": cid, "name": c.get("name"), "unit": c.get("unit"), "fs": c.get("fs"),
                        "device": c.get("device"), "simulated": bool(c.get("simulated")),
                        "calibration_sensor": c.get("calibration_sensor"), "kind": c.get("kind"),
                        "params": c.get("params"), "n_samples": int(len(v))}
    if not arrays:
        d.rmdir()
        raise ValueError("Kaydedilecek veri yok. Önce edinimi çalıştırın.")
    np.savez_compressed(d / "data.npz", **arrays)
    config = {
        "id": d.name, "name": name or d.name, "notes": notes, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "channels": ch_meta, "trigger": engine.trigger_status(),
        "devices": [x for x in engine.hardware.status() if x["status"] == "connected"],
        "any_simulated": any(c["simulated"] for c in ch_meta.values()),
        **(extra_config or {}),
    }
    (d / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (d / "annotations.json").write_text(json.dumps(engine.annotations, ensure_ascii=False, indent=2), encoding="utf-8")
    return config


def list_experiments(base_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    base = base_dir or EXPERIMENTS_DIR
    out = []
    if base.exists():
        for d in sorted(base.iterdir(), reverse=True):
            cfg = d / "config.json"
            if cfg.exists():
                try:
                    c = json.loads(cfg.read_text(encoding="utf-8"))
                    out.append({"id": c["id"], "name": c.get("name"), "created": c.get("created"),
                                "channels": list(c.get("channels", {}).keys()), "notes": c.get("notes", ""),
                                "any_simulated": c.get("any_simulated")})
                except Exception:
                    continue
    return out


def load_experiment(exp_id: str, base_dir: Optional[Path] = None
                    ) -> Tuple[Dict[str, Any], Dict[str, Tuple[np.ndarray, np.ndarray]], List[Dict[str, Any]]]:
    if not _ID_RE.match(exp_id or ""):
        raise ValueError("Geçersiz deney kimliği.")
    d = (base_dir or EXPERIMENTS_DIR) / exp_id
    if not (d / "config.json").exists():
        raise FileNotFoundError(f"Deney bulunamadı: {exp_id}")
    config = json.loads((d / "config.json").read_text(encoding="utf-8"))
    npz = np.load(d / "data.npz")
    data = {}
    for cid, m in config["channels"].items():
        data[cid] = (npz[f"t__{m['key']}"], npz[f"v__{m['key']}"])
    ann_p = d / "annotations.json"
    ann = json.loads(ann_p.read_text(encoding="utf-8")) if ann_p.exists() else []
    return config, data, ann


def update_annotations(exp_id: str, annotations: List[Dict[str, Any]], base_dir: Optional[Path] = None):
    if not _ID_RE.match(exp_id or ""):
        raise ValueError("Geçersiz deney kimliği.")
    d = (base_dir or EXPERIMENTS_DIR) / exp_id
    if not d.exists():
        raise FileNotFoundError(exp_id)
    (d / "annotations.json").write_text(json.dumps(annotations, ensure_ascii=False, indent=2), encoding="utf-8")
