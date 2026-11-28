"""
Datalogger: canlı kanalları süre sınırı olmadan diske kaydeder.
Motoru değiştirmez; arka plan iş parçacığı halka tamponları `t_from` ile periyodik okur ve kanal başına
CSV'ye ekler (isteğe bağlı aralık ortalaması ile seyreltme). Kayıt klasörü: data/recordings/<id>/.
"""
import csv
import io
import json
import shutil
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

REC_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "recordings"


def _safe(cid: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in cid)


class Recorder:
    def __init__(self, engine, period_s: float = 0.5):
        self.engine = engine
        self.period_s = period_s
        self.active: Optional[Dict[str, Any]] = None
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    # -- kayıt ----------------------------------------------------------------
    def start(self, name: str = "", channels: Optional[List[str]] = None, interval_s: float = 0.0,
              threaded: bool = True) -> Dict[str, Any]:
        with self._lock:
            if self.active:
                raise ValueError("Zaten bir kayıt sürüyor.")
            live = [c for c in self.engine.channel_list() if c.get("active", True)]
            ids = [c["id"] for c in live if not channels or c["id"] in channels]
            if not ids:
                raise ValueError("Kaydedilecek etkin kanal yok. Önce bir veri kaynağı bağlayın.")
            rid = time.strftime("%Y%m%d-%H%M%S")
            d = REC_DIR / rid
            d.mkdir(parents=True, exist_ok=True)
            meta = {"id": rid, "name": (name or "").strip() or f"Kayıt {rid}", "started": time.time(),
                    "interval_s": float(max(0.0, interval_s)), "channels": {}}
            files = {}
            for c in live:
                if c["id"] not in ids:
                    continue
                meta["channels"][c["id"]] = {"name": c["name"], "unit": c.get("display_unit") or c.get("unit"),
                                             "fs": c.get("fs"), "simulated": bool(c.get("simulated")), "samples": 0,
                                             "file": _safe(c["id"]) + ".csv"}
                fh = open(d / meta["channels"][c["id"]]["file"], "w", newline="", encoding="utf-8")
                fh.write(f"time_s,{_safe(c['id'])}_{meta['channels'][c['id']]['unit']}\n")
                files[c["id"]] = fh
            t_now = self.engine._latest_time() or time.time()
            self.active = {"meta": meta, "dir": d, "files": files, "last_t": {cid: t_now for cid in files}, "t0": t_now}
            (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
        if threaded:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self.status()

    def _loop(self):
        while not self._stop.wait(self.period_s):
            try:
                self.flush()
            except Exception:
                pass

    def flush(self, final: bool = False):
        with self._lock:
            a = self.active
            if not a:
                return
            iv = a["meta"]["interval_s"]
            for cid, fh in a["files"].items():
                try:
                    t, v = self.engine.channel_data(cid, t_from=a["last_t"][cid])
                except KeyError:
                    continue
                m = t > a["last_t"][cid]
                t, v = t[m], v[m]
                if not len(t):
                    continue
                tt = t - a["t0"]
                if iv > 0:
                    k = np.floor(tt / iv + 1e-9).astype(np.int64)   # tek dilim indeksi: sınır örneği iki tarafa düşmez
                    if not final:                                    # yarım kalan son dilimi sonraki boşaltmaya bırak
                        keep = k < k[-1]
                        if not keep.any():
                            continue
                        t, v, tt, k = t[keep], v[keep], tt[keep], k[keep]
                a["last_t"][cid] = float(t[-1])
                if iv > 0:                                   # aralık ortalaması (uzun süreli loglama)
                    edges = np.flatnonzero(np.diff(k)) + 1
                    groups = np.split(np.arange(len(k)), edges)
                    tt = np.array([k[g[0]] * iv + iv / 2 for g in groups])
                    v = np.array([float(np.mean(v[g])) for g in groups])
                buf = io.StringIO()
                np.savetxt(buf, np.column_stack([tt, v]), fmt=["%.6f", "%.6g"], delimiter=",")
                fh.write(buf.getvalue()); fh.flush()
                a["meta"]["channels"][cid]["samples"] += len(tt)

    def stop(self) -> Dict[str, Any]:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self.flush(final=True)
        with self._lock:
            a = self.active
            if not a:
                raise ValueError("Süren kayıt yok.")
            for fh in a["files"].values():
                fh.close()
            a["meta"]["stopped"] = time.time()
            a["meta"]["duration_s"] = round(a["meta"]["stopped"] - a["meta"]["started"], 3)
            (a["dir"] / "meta.json").write_text(json.dumps(a["meta"], ensure_ascii=False, indent=1), "utf-8")
            self.active = None
            return a["meta"]

    def status(self) -> Dict[str, Any]:
        a = self.active
        if not a:
            return {"recording": False}
        m = a["meta"]
        size = sum((a["dir"] / c["file"]).stat().st_size for c in m["channels"].values() if (a["dir"] / c["file"]).exists())
        return {"recording": True, "id": m["id"], "name": m["name"], "elapsed_s": round(time.time() - m["started"], 1),
                "bytes": size, "samples": sum(c["samples"] for c in m["channels"].values()),
                "channels": list(m["channels"])}

    # -- arşiv ------------------------------------------------------------------
    @staticmethod
    def list() -> List[Dict[str, Any]]:
        out = []
        if REC_DIR.exists():
            for d in sorted(REC_DIR.iterdir(), reverse=True):
                f = d / "meta.json"
                if f.exists():
                    try:
                        m = json.loads(f.read_text("utf-8"))
                    except ValueError:
                        continue
                    m["bytes"] = sum(p.stat().st_size for p in d.glob("*.csv"))
                    out.append(m)
        return out

    @staticmethod
    def _dir(rid: str) -> Path:
        d = (REC_DIR / _safe(rid)).resolve()
        if d.parent != REC_DIR.resolve() or not (d / "meta.json").exists():
            raise FileNotFoundError(rid)
        return d

    @staticmethod
    def zip_bytes(rid: str) -> bytes:
        d = Recorder._dir(rid)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(d.iterdir()):
                z.write(p, f"{d.name}/{p.name}")
        return buf.getvalue()

    @staticmethod
    def delete(rid: str):
        shutil.rmtree(Recorder._dir(rid))

    @staticmethod
    def trend(rid: str, max_points: int = 1500) -> Dict[str, Any]:
        d = Recorder._dir(rid)
        m = json.loads((d / "meta.json").read_text("utf-8"))
        series = {}
        for cid, c in m["channels"].items():
            p = d / c["file"]
            try:
                a = np.loadtxt(p, delimiter=",", skiprows=1, ndmin=2)
            except (ValueError, OSError):
                continue
            if not len(a):
                continue
            if len(a) > max_points:
                idx = np.linspace(0, len(a) - 1, max_points).astype(int)
                a = a[idx]
            series[cid] = {"t": a[:, 0].round(4).tolist(), "v": a[:, 1].tolist(), "unit": c["unit"], "name": c["name"]}
        return {"meta": m, "series": series}
