"""Oturum yönetimi (kaydet/yeniden aç) ve gelişmiş dışa aktarım."""
import csv
import io
import json
import sys

import numpy as np
import pytest

from backend.lab import experiments, exportx, sensorcal
from backend.lab.engine import LabEngine


class Clock:
    def __init__(self, t=500.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture
def eng(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "EXPERIMENTS_DIR", tmp_path / "exp")
    monkeypatch.setattr(sensorcal, "SENSOR_DIR", tmp_path / "sens")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False); e.c = c
    for _ in range(60):
        c.t += 0.05; e.tick()
    return e


def test_save_and_reopen_experiment_roundtrip(eng):
    eng.add_annotation("ilk vuruş", t=500.4, channel="virtual.piezo")
    cfg = experiments.save_experiment(eng, "Deneme 1", "oda sıcaklığı")
    assert cfg["any_simulated"] is True and "virtual.hall" in cfg["channels"]
    listing = experiments.list_experiments()
    assert listing[0]["id"] == cfg["id"] and listing[0]["any_simulated"]

    c2, data, ann = experiments.load_experiment(cfg["id"])
    t0, v0 = eng.channel_data("virtual.piezo", calibrated=False)
    np.testing.assert_array_equal(data["virtual.piezo"][1], v0)
    np.testing.assert_array_equal(data["virtual.piezo"][0], t0)
    assert ann[0]["text"] == "ilk vuruş" and c2["notes"] == "oda sıcaklığı"

    # yeni motor: incelemeye aç ve aynı analiz sonucu
    e2 = LabEngine(clock=Clock(9999.0))
    e2.load_review(c2["name"], c2["channels"], data, ann, c2)
    a1 = eng.analyze("virtual.ref", 2.0)
    a2 = e2.analyze("virtual.ref", 2.0)
    assert a2["fft"]["dominant"]["frequency_hz"] == pytest.approx(a1["fft"]["dominant"]["frequency_hz"])
    assert e2.review["name"] == "Deneme 1" and e2.annotations[0]["channel"] == "virtual.piezo"
    e2.tick()                                   # inceleme modunda canlı akış eklemez
    assert e2.buffers["virtual.ref"].total == len(data["virtual.ref"][1])


def test_experiment_dir_names_are_unique_and_nothing_is_overwritten(eng):
    a = experiments.save_experiment(eng, "aynı")
    b = experiments.save_experiment(eng, "aynı")
    assert a["id"] != b["id"] and len(experiments.list_experiments()) == 2


def test_save_without_data_refuses(tmp_path, monkeypatch):
    monkeypatch.setattr(experiments, "EXPERIMENTS_DIR", tmp_path / "e")
    e = LabEngine(clock=Clock()); e.start(threaded=False)
    with pytest.raises(ValueError, match="veri yok"):
        experiments.save_experiment(e, "boş")
    assert experiments.list_experiments() == []


def test_load_rejects_traversal_and_missing():
    with pytest.raises(ValueError):
        experiments.load_experiment("../../etc")
    with pytest.raises(FileNotFoundError):
        experiments.load_experiment("yok-deney")


def test_update_annotations_persists(eng):
    cfg = experiments.save_experiment(eng, "n")
    experiments.update_annotations(cfg["id"], [{"id": 1, "t": 1.0, "text": "yeni"}])
    assert experiments.load_experiment(cfg["id"])[2][0]["text"] == "yeni"


@pytest.fixture
def merged(eng):
    return eng.merged(["virtual.hall", "virtual.ref"], 200.0, 2.0), {"units": {"virtual.hall": "V", "virtual.ref": "V"},
                                                                       "any_simulated": True, "name": "t", "notes": "n"}


def test_csv_export_columns_values_and_simulated_flag(merged):
    m, meta = merged
    raw = exportx.to_csv(m, meta).decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(raw)))
    assert rows[0][0] == "# GOK SENSORLAB" and "simulated=True" in rows[0][2]
    assert rows[1] == ["time_s", "virtual.hall [V]", "virtual.ref [V]"]
    assert len(rows) - 2 == len(m["t"])
    assert float(rows[5][2]) == pytest.approx(m["channels"]["virtual.ref"][3], rel=1e-6)


def test_xlsx_export_opens_with_openpyxl(merged, eng):
    openpyxl = pytest.importorskip("openpyxl")
    m, meta = merged
    eng.add_annotation("not")
    blob = exportx.to_xlsx(m, meta, eng.annotations)
    assert blob[:2] == b"PK"
    wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True)
    assert wb.sheetnames == ["Veri", "Meta", "Notlar"]
    rows = list(wb["Veri"].iter_rows(values_only=True))
    assert rows[0] == ("time_s", "virtual.hall [V]", "virtual.ref [V]") and len(rows) == len(m["t"]) + 1
    assert rows[10][2] == pytest.approx(m["channels"]["virtual.ref"][9])
    assert list(wb["Notlar"].iter_rows(values_only=True))[1][2] == "not"


def test_hdf5_export_roundtrip(merged, tmp_path):
    h5py = pytest.importorskip("h5py")
    m, meta = merged
    blob = exportx.to_hdf5(m, meta, [])
    p = tmp_path / "x.h5"; p.write_bytes(blob)
    with h5py.File(p, "r") as h:
        assert h.attrs["simulated"] and h.attrs["fs_common_hz"] == 200.0
        np.testing.assert_allclose(h["time_s"][:], m["t"])
        np.testing.assert_allclose(h["channels/virtual.ref"][:], m["channels"]["virtual.ref"])
        assert h["channels/virtual.ref"].attrs["unit"] == "V"


def test_missing_libraries_degrade_gracefully(merged, monkeypatch):
    m, meta = merged
    monkeypatch.setitem(sys.modules, "h5py", None)
    monkeypatch.setitem(sys.modules, "openpyxl", None)
    with pytest.raises(exportx.ExportUnavailable, match="h5py"):
        exportx.to_hdf5(m, meta)
    with pytest.raises(exportx.ExportUnavailable, match="openpyxl"):
        exportx.to_xlsx(m, meta)
    fm = exportx.available_formats()
    assert fm["csv"]["available"] and not fm["xlsx"]["available"] and not fm["hdf5"]["available"]
    assert "CSV" in fm["hdf5"]["message"]
    assert exportx.to_csv(m, meta)            # CSV hâlâ çalışır
