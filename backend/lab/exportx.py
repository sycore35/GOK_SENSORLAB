"""
GÖK SENSORLAB - Gelişmiş Dışa Aktarım: CSV, Excel (.xlsx, openpyxl), HDF5 (h5py).
Kütüphane kurulu değilse ExportUnavailable (Türkçe mesaj + öneri) fırlatılır; CSV her zaman çalışır.
"""

import csv
import io
import tempfile
import os
from pathlib import Path
from typing import Dict, Any, List, Optional

import numpy as np


class ExportUnavailable(Exception):
    pass


def available_formats() -> Dict[str, Dict[str, Any]]:
    fm = {"csv": {"available": True, "message": ""}}
    try:
        import openpyxl  # noqa: F401
        fm["xlsx"] = {"available": True, "message": ""}
    except ImportError:
        fm["xlsx"] = {"available": False, "message": "openpyxl kurulu değil (pip install openpyxl). CSV kullanın."}
    try:
        import h5py  # noqa: F401
        fm["hdf5"] = {"available": True, "message": ""}
    except ImportError:
        fm["hdf5"] = {"available": False, "message": "h5py kurulu değil (pip install h5py). CSV veya Excel kullanın."}
    return fm


def _table(merged: Dict[str, Any]):
    t = np.asarray(merged["t"], float)
    cols = list(merged["channels"].keys())
    mat = np.column_stack([np.asarray(merged["channels"][c], float) for c in cols]) if cols else np.empty((len(t), 0))
    return t, cols, mat


def to_csv(merged: Dict[str, Any], meta: Dict[str, Any]) -> bytes:
    t, cols, mat = _table(merged)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# GOK SENSORLAB", f"fs_common_hz={merged.get('fs')}", f"simulated={meta.get('any_simulated')}"])
    units = meta.get("units", {})
    w.writerow(["time_s"] + [f"{c} [{units.get(c, '')}]" for c in cols])
    for i in range(len(t)):
        w.writerow([f"{t[i]:.6f}"] + ["" if not np.isfinite(x) else f"{x:.9g}" for x in mat[i]])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(merged: Dict[str, Any], meta: Dict[str, Any], annotations: Optional[List[Dict[str, Any]]] = None) -> bytes:
    try:
        import openpyxl
    except ImportError as e:
        raise ExportUnavailable("Excel dışa aktarımı için openpyxl kurulu değil. CSV'yi kullanın.") from e
    t, cols, mat = _table(merged)
    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Veri")
    units = meta.get("units", {})
    ws.append(["time_s"] + [f"{c} [{units.get(c, '')}]" for c in cols])
    for i in range(len(t)):
        ws.append([float(t[i])] + [None if not np.isfinite(x) else float(x) for x in mat[i]])
    wm = wb.create_sheet("Meta")
    wm.append(["Anahtar", "Değer"])
    for k, v in {"fs_common_hz": merged.get("fs"), "n_samples": int(len(t)), "simulated": meta.get("any_simulated"),
                 "name": meta.get("name"), "notes": meta.get("notes")}.items():
        wm.append([k, "" if v is None else str(v)])
    wa = wb.create_sheet("Notlar")
    wa.append(["t", "kanal", "metin"])
    for a in annotations or []:
        wa.append([a.get("t"), a.get("channel") or "", a.get("text")])
    with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as f:
        path = f.name
    try:
        wb.save(path)
        return Path(path).read_bytes()
    finally:
        os.unlink(path)


def to_hdf5(merged: Dict[str, Any], meta: Dict[str, Any], annotations: Optional[List[Dict[str, Any]]] = None) -> bytes:
    try:
        import h5py
    except ImportError as e:
        raise ExportUnavailable("HDF5 dışa aktarımı için h5py kurulu değil. CSV veya Excel kullanın.") from e
    t, cols, mat = _table(merged)
    with tempfile.NamedTemporaryFile(suffix=".h5", delete=False) as f:
        path = f.name
    try:
        with h5py.File(path, "w") as h:
            h.attrs["producer"] = "GOK SENSORLAB"
            h.attrs["fs_common_hz"] = float(merged.get("fs") or 0)
            h.attrs["simulated"] = bool(meta.get("any_simulated"))
            h.attrs["name"] = str(meta.get("name") or "")
            h.attrs["notes"] = str(meta.get("notes") or "")
            h.create_dataset("time_s", data=t, compression="gzip")
            g = h.create_group("channels")
            for i, c in enumerate(cols):
                ds = g.create_dataset(c.replace("/", "_"), data=mat[:, i], compression="gzip")
                ds.attrs["unit"] = str(meta.get("units", {}).get(c, ""))
                ds.attrs["channel_id"] = c
            ga = h.create_group("annotations")
            for a in annotations or []:
                sub = ga.create_group(str(a.get("id", len(ga))))
                sub.attrs["t"] = float(a.get("t", 0)); sub.attrs["text"] = str(a.get("text", ""))
        return Path(path).read_bytes()
    finally:
        os.unlink(path)
