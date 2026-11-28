"""GOK_SENSORLAB modül platformu: sözleşme, her aracın varsayılanla çalışması, sayısal doğruluk örnekleri."""
import numpy as np
import pytest
from fastapi.testclient import TestClient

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


def test_registry_loads_without_errors(env):
    reg, _ = env
    assert reg.errors == []


def _all_tools():
    reg = Registry()
    return [(s, t["id"]) for s in sorted(reg.mods, key=lambda x: reg.spec(x)["id"]) for t in reg.spec(s)["tools"]]


@pytest.mark.parametrize("slug,tool", _all_tools())
def test_every_tool_runs_with_defaults(env, slug, tool):
    reg, ctx = env
    r = reg.run(slug, tool, {}, ctx)
    assert set(r) >= {"kpis", "charts", "tables", "notes"}
    assert any(r[k] for k in ("kpis", "charts", "tables", "notes")), "boş sonuç"
    for ch in r["charts"]:
        assert ch["type"] in {"line", "scatter", "bar", "step", "heatmap"}
        if ch["type"] != "heatmap":
            for s in ch["series"]:
                n = len(ch["labels"]) if ch["type"] == "bar" and "labels" in ch else len(ch["x"])
                assert len(s["y"]) == n


def test_fft_peak_and_thd(env):
    reg, ctx = env
    r = reg.run("fft", "spectrum", {"source": "gen:sine", "freq": 123.0, "noise": 0.0, "fs": 4000, "duration": 2}, ctx)
    assert abs(r["kpis"][0]["value"] - 123.0) < 0.6
    h = reg.run("fft", "harmonics", {"source": "gen:mains", "freq": 50, "noise": 0.0, "fs": 5000, "duration": 2}, ctx)
    thd = next(k for k in h["kpis"] if k["label"] == "THD")["value"]
    assert abs(thd - np.sqrt(.08 ** 2 + .05 ** 2 + .02 ** 2) * 100) < 0.5


def test_live_source(env):
    reg, ctx = env
    ch = ctx.live_channels()[0]["id"]
    r = reg.run("fft", "spectrum", {"source": f"live:{ch}", "duration": 2}, ctx)
    assert r["charts"]


def test_api_catalog_and_verify(env):
    c = TestClient(__import__("backend.main", fromlist=["app"]).app)
    cat = c.get("/api/suite/catalog").json()
    assert len(cat["categories"]) == 12
    v = c.get("/api/suite/verify").json()
    assert v["categories"] == 12
    assert c.post("/api/suite/modules/fft/run/spectrum", json={"freq": 80}).status_code == 200
    assert c.post("/api/suite/modules/yok/run/x", json={}).status_code == 404


def test_multisensor_live_channels(env):
    """Sanal düzenek Hall/Piezo dışında fiziksel sensörler sunar ve analizler bu kanallarda doğru sonuç verir."""
    reg, ctx = env
    chans = {c["id"]: c for c in ctx.live_channels()}
    assert len({c["sensor"] for c in chans.values() if c.get("sensor")}) >= 12
    assert chans["virtual.tc_motor"]["unit"] == "°C" and chans["virtual.acc_z"]["unit"] == "g"
    h = reg.run("fft", "harmonics", {"source": "live:virtual.v_l1", "duration": 2}, ctx)
    thd = next(k for k in h["kpis"] if k["label"] == "THD")["value"]
    f0 = next(k for k in h["kpis"] if k["label"] == "Temel frekans")["value"]
    assert abs(f0 - 50) < 0.6 and abs(thd - np.hypot(3, 1.5)) < 0.4
    s = reg.run("fft", "spectrum", {"source": "live:virtual.acc_x", "duration": 2, "scale": "lin"}, ctx)
    assert abs(s["kpis"][0]["value"] - 1490 / 60) < 1.0      # 1X dengesizlik tepe noktası
