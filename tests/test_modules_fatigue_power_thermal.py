"""Modül 38-40 sayısal doğruluk testleri."""
import numpy as np
import pytest

from backend.lab import api as lab_api, sensorcal, experiments
from backend.lab.engine import LabEngine
from backend.suite import contract
from backend.suite.contract import Ctx
from backend.suite.registry import Registry
from backend.suite.modules import m38_fatigue as fat, m40_thermal as th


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


def kpi(res, label):
    return next(k["value"] for k in res["kpis"] if k["label"] == label)


def test_rainflow_astm_example():
    cyc = fat.rainflow([-2, 1, -3, 5, -1, 3, -4, 4, -2])
    agg = {}
    for r, _, n in cyc:
        agg[r] = agg.get(r, 0) + n
    assert agg == {3: 0.5, 4: 1.5, 6: 0.5, 8: 1.0, 9: 0.5}


def test_miner_sn_life():
    assert fat.sn_life(36.0, "ec3_36") == pytest.approx(2e6)
    assert fat.miner([(36.0, 0, 1.0)] * 1000, "ec3_36") == pytest.approx(1000 / 2e6)


def test_power_single_phase(env):
    reg, ctx = env
    r = reg.run("power", "measure", {}, ctx)
    assert kpi(r, "Güç faktörü") == pytest.approx(np.cos(np.radians(30)), abs=0.02)
    assert kpi(r, "Faz açısı") == pytest.approx(30, abs=1.5)
    assert kpi(r, "Frekans") == pytest.approx(50, abs=0.1)
    assert kpi(r, "V AC RMS") == pytest.approx(311 / np.sqrt(2), rel=0.01)


def test_power_threephase_and_events(env):
    reg, ctx = env
    r = reg.run("power", "threephase", {"imb": 0}, ctx)
    assert kpi(r, "P toplam") == pytest.approx(3 * 230 * 10 * np.cos(np.radians(30)), rel=1e-3)
    assert kpi(r, "Gerilim dengesizliği (V2/V1)") < 0.01
    r = reg.run("power", "events", {}, ctx)
    assert kpi(r, "Sag sayısı") == 1 and kpi(r, "Swell sayısı") == 1 and kpi(r, "Geçici sayısı") == 1
    r = reg.run("power", "harmonics", {}, ctx)
    assert kpi(r, "THD I") == pytest.approx(np.sqrt(3) * 25, rel=0.01)


def test_thermal_sensors():
    assert float(th.tc_k_mv(100.0)) == pytest.approx(4.096, abs=0.002)
    assert float(th.rtd_ohm(100.0)) == pytest.approx(138.51, abs=0.01)
    assert float(th.ntc_temp(10000.0)) == pytest.approx(25.0, abs=0.05)
    assert float(th.tc_k_temp(4.096 - float(th.tc_k_mv(25)) + float(th.tc_k_mv(25)), 0.0)) == pytest.approx(100, abs=0.1)


def test_thermal_cycling_and_camera(env):
    reg, ctx = env
    assert kpi(reg.run("thermal", "cycling", {}, ctx), "Çevrim sayısı") == 10
    assert kpi(reg.run("thermal", "camera", {}, ctx), "Tmax") == 52


@pytest.mark.parametrize("slug", ["fatigue", "power", "thermal"])
def test_tools_default_fast(env, slug):
    import time
    reg, ctx = env
    for t in reg.spec(slug)["tools"]:
        t0 = time.time(); r = reg.run(slug, t["id"], {}, ctx)
        assert time.time() - t0 < 1.0 and (r["kpis"] or r["charts"])
