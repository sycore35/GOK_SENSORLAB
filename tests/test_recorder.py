"""Datalogger: süre sınırsız kayıt, seyreltme, trend, ZIP ve API."""
import zipfile, io
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.lab import api as lab_api, recorder as rec_mod
from backend.lab.engine import LabEngine
from backend.lab.recorder import Recorder


class Clock:
    def __init__(self, t=3000.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(rec_mod, "REC_DIR", tmp_path / "rec")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False)
    def adv(s):
        for _ in range(int(s / 0.05)):
            c.t += 0.05; e.tick()
    adv(1.0)
    return e, adv


def test_records_beyond_buffer_and_decimates(env):
    e, adv = env
    r = Recorder(e)
    r.start("test", ["virtual.ref", "virtual.t_amb"], interval_s=0.0, threaded=False)
    for _ in range(4):                       # 4 × 20 s = 80 s > 60 s tampon
        adv(20.0); r.flush()
    meta = r.stop()
    n = meta["channels"]["virtual.ref"]["samples"]
    assert 79_000 < n < 81_000               # 1 kHz × 80 s, kayıpsız
    tr = Recorder.trend(meta["id"], 500)
    assert len(tr["series"]["virtual.ref"]["t"]) == 500 and tr["series"]["virtual.t_amb"]["unit"] == "°C"
    r.start("ort", ["virtual.ref"], interval_s=0.5, threaded=False); adv(5.0); m2 = r.stop()
    assert 9 <= m2["channels"]["virtual.ref"]["samples"] <= 11      # 0.5 s ortalamalar
    z = zipfile.ZipFile(io.BytesIO(Recorder.zip_bytes(meta["id"])))
    assert any(nm.endswith("meta.json") for nm in z.namelist())
    with pytest.raises(ValueError):
        r.stop()


def test_rec_api(env, monkeypatch):
    e, adv = env
    from backend import rec_api
    lab_api.set_engine(e); monkeypatch.setattr(rec_api, "_REC", None)
    from backend.main import app
    cl = TestClient(app)
    s = cl.post("/api/rec/start", json={"name": "api", "channels": ["virtual.ref"]}).json()
    assert s["recording"] and cl.post("/api/rec/start", json={}).status_code == 400
    adv(2.0); rec_api.get_recorder().flush()
    rid = s["id"]
    assert cl.delete(f"/api/rec/{rid}").status_code == 400            # süren kayıt silinmez
    assert cl.post("/api/rec/stop").json()["recording"]["channels"]["virtual.ref"]["samples"] > 1500
    assert cl.get("/api/rec/list").json()["recordings"][0]["id"] == rid
    assert cl.get(f"/api/rec/{rid}/zip").status_code == 200
    assert cl.get("/api/rec/../../etc/trend").status_code == 404
    assert cl.delete(f"/api/rec/{rid}").json()["success"]
    lab_api.set_engine(None)


def test_interval_average_has_no_partial_duplicates(env):
    """Aralık ortalamasında her zaman dilimi tek satır olmalı (boşaltma sınırında bölünmemeli)."""
    e, adv = env
    r = Recorder(e)
    m = r.start("ort", ["virtual.ref"], interval_s=0.1, threaded=False)
    for _ in range(7):
        adv(0.45); r.flush()                      # sınırlara denk gelmeyen boşaltmalar
    meta = r.stop()
    a = np.loadtxt(rec_mod.REC_DIR / meta["id"] / meta["channels"]["virtual.ref"]["file"], delimiter=",", skiprows=1)
    assert np.all(np.diff(a[:, 0]) > 0.099), a[:, 0]      # tekrarlanan zaman dilimi yok
    assert abs(len(a) - 0.45 * 7 / 0.1) <= 2
