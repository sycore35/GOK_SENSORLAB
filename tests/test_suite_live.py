"""Modüller arayüzde ilgili canlı sensör kanalıyla açılır: eşlenen her araç canlı varsayılanla hatasız çalışmalı."""
import pytest

from backend.lab import api as lab_api, sensorcal, experiments
from backend.lab.engine import LabEngine
from backend.suite import contract, live_defaults
from backend.suite.contract import Ctx, defaults
from backend.suite.registry import Registry


class Clock:
    def __init__(self, t=9000.0): self.t = t
    def __call__(self): return self.t


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("live")
    mp = pytest.MonkeyPatch()
    mp.setattr(contract, "STORE_DIR", tmp / "store")
    mp.setattr(sensorcal, "SENSOR_DIR", tmp / "sens")
    mp.setattr(experiments, "EXPERIMENTS_DIR", tmp / "exp")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False)
    for _ in range(int(62 / 0.25)):        # tamponu doldur (yavaş kanallar için 60 s)
        c.t += 0.25; e.tick()
    lab_api.set_engine(e)
    reg = Registry()
    yield reg, Ctx(engine=e, registry=reg)
    lab_api.set_engine(None); mp.undo()


def _mapped():
    reg = Registry()
    return [(s, t["id"]) for s in live_defaults.MAP if s in reg.mods for t in reg.spec(s)["tools"]]


def test_map_refers_to_existing_modules_and_channels():
    from backend.lab.virtual import default_channel_defs
    ids = {d["id"] for d in default_channel_defs()}
    reg = Registry()
    for slug, rules in live_defaults.MAP.items():
        assert slug in reg.mods, slug
        tools = {t["id"] for t in reg.spec(slug)["tools"]}
        for tool, chans in rules.items():
            assert tool == "*" or tool in tools, f"{slug}/{tool}"
            assert all(live_defaults.V + c in ids for c in chans), f"{slug}/{tool}"


@pytest.mark.parametrize("slug,tool", _mapped())
def test_tool_runs_on_live_default(env, slug, tool):
    reg, ctx = env
    t = next(x for x in live_defaults.apply(slug, reg.spec(slug)["tools"], ctx.live_channels()) if x["id"] == tool)
    r = reg.run(slug, tool, defaults(t), ctx)
    assert any(r[k] for k in ("kpis", "charts", "tables", "notes"))


def test_power_on_live_vi_is_physical(env):
    """Canlı V/I kanallarına yapay faz eklenmez: PF = cos 32° (sanal düzenekteki motor akımı)."""
    import math
    reg, ctx = env
    t = next(x for x in live_defaults.apply("power", reg.spec("power")["tools"], ctx.live_channels()) if x["id"] == "measure")
    r = reg.run("power", "measure", defaults(t), ctx)
    pf = next(k["value"] for k in r["kpis"] if "PF" in k["label"] or "Güç faktörü" in k["label"])
    assert abs(abs(pf) - math.cos(math.radians(32))) < 0.03


def test_real_device_channels_become_defaults():
    chans = [{"id": "arduino.temp", "active": True, "simulated": False, "fs": 100.0}]
    tools = [{"id": "overall", "params": [{"name": "source", "type": "source", "default": "gen:rotating"},
                                          {"name": "duration", "type": "number", "default": 2.0}]}]
    t = live_defaults.apply("vibration", tools, chans)[0]
    assert t["params"][0]["default"] == "live:arduino.temp" and t["params"][1]["default"] == 2.56
