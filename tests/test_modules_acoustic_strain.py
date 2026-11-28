import numpy as np
import pytest

from backend.lab import api as lab_api, sensorcal, experiments
from backend.lab.engine import LabEngine
from backend.suite import contract
from backend.suite.contract import Ctx
from backend.suite.registry import Registry


class Clock:
    def __init__(self, t=5000.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("suite")
    mp = pytest.MonkeyPatch()
    mp.setattr(contract, "STORE_DIR", tmp / "store")
    mp.setattr(sensorcal, "SENSOR_DIR", tmp / "sens")
    mp.setattr(experiments, "EXPERIMENTS_DIR", tmp / "exp")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False)
    for _ in range(80):
        c.t += 0.05; e.tick()
    lab_api.set_engine(e)
    reg = Registry()
    yield reg, Ctx(engine=e, registry=reg)
    lab_api.set_engine(None); mp.undo()


def kpi(r, label):
    return next(k["value"] for k in r["kpis"] if k["label"].startswith(label))


@pytest.mark.parametrize("slug", ["acoustic", "strain"])
def test_defaults_run(env, slug):
    reg, ctx = env
    for t in reg.spec(slug)["tools"]:
        assert reg.run(slug, t["id"], {}, ctx)


def test_spl_94db_and_weighting(env):
    reg, ctx = env
    base = {"source": "gen:sine", "freq": 1000, "amp": 1.41421356, "noise": 0, "fs": 48000, "duration": 1}
    z = reg.run("acoustic", "levels", {**base, "weighting": "Z"}, ctx)
    assert abs(kpi(z, "LZeq") - 94.0) < 0.1
    a = reg.run("acoustic", "levels", {**base, "weighting": "A"}, ctx)
    assert abs(kpi(a, "LAeq") - 94.0) < 0.2
    a100 = reg.run("acoustic", "levels", {**base, "freq": 100, "weighting": "A"}, ctx)
    assert abs(kpi(a100, "LAeq") - (94 - 19.1)) < 0.4  # A(100 Hz) = -19.1 dB
    sel = kpi(z, "SEL"); assert abs(sel - 94.0) < 0.1


def test_third_octave_and_calibration(env):
    reg, ctx = env
    r = reg.run("acoustic", "octave", {"source": "gen:sine", "freq": 1000, "amp": 1.41421356, "noise": 0, "fs": 48000, "duration": 1}, ctx)
    assert abs(kpi(r, "Baskın") - 1000) < 1 and abs(kpi(r, "Toplam") - 94.0) < 0.2
    c = reg.run("acoustic", "calibrate", {"source": "gen:sine", "freq": 1000, "amp": 0.0707107, "cal_level": 93.9794, "noise": 0, "fs": 48000, "duration": 1}, ctx)
    assert abs(kpi(c, "Duyarlılık") - 50.0) < 0.1


def test_bridge_and_rosette(env):
    reg, ctx = env
    # Tam köprü, GF=2, 5 V: 1 mV/V... 5 mV çıkış -> 1 mV/V -> 500 µε
    b = reg.run("strain", "bridge", {"config": "full", "vout_mv": 5.0, "vex": 5, "gf": 2.0, "gain": 1}, ctx)
    assert abs(kpi(b, "Mikrostrain") - 500) < 1e-6
    q = reg.run("strain", "bridge", {"config": "quarter", "vout_mv": 1.25, "vex": 5, "gf": 2.0, "gain": 1}, ctx)
    assert 500 < kpi(q, "Mikrostrain") < 505
    # Tek eksenli çekme: ea=1000, ec=-300 (ν=0.3), eb=(ea+ec)/2 -> asal = ea, ec
    r = reg.run("strain", "rosette", {"ea": 1000, "eb": 350, "ec": -300, "E": 200, "nu": 0.3}, ctx)
    assert abs(kpi(r, "ε1") - 1000) < 1e-6 and abs(kpi(r, "ε2") + 300) < 1e-6 and abs(kpi(r, "σ2")) < 1e-6
    assert abs(kpi(r, "σ1") - 200) < 1e-6  # 200 GPa * 1000 µε


def test_loadcell_and_modulus(env):
    reg, ctx = env
    r = reg.run("strain", "loadcell", {"mv_v": 1.0, "rated_mv_v": 2.0, "capacity": 1000, "arm": 0.5}, ctx)
    assert abs(kpi(r, "Kuvvet (nominal)") - 500) < 1e-9 and abs(kpi(r, "Tork") - 250) < 1e-6
    c = reg.run("strain", "curve", {"E": 70, "sy": 250, "noise": 0}, ctx)
    assert abs(kpi(c, "Young") - 70) < 0.5
