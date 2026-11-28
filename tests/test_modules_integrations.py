"""Modül 67-69: betik alt süreci, Modbus çerçeveleri, eklenti keşfi."""
import json

import pytest

from backend.lab import api as lab_api
from backend.lab.engine import LabEngine
from backend.suite import contract
from backend.suite.contract import Ctx
from backend.suite.registry import Registry
from backend.suite.modules import m67_python, m69_gateway


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("suite6769")
    mp = pytest.MonkeyPatch()
    mp.setattr(contract, "STORE_DIR", tmp / "store")
    e = LabEngine(); e.start(threaded=False)
    lab_api.set_engine(e)
    reg = Registry()
    yield reg, Ctx(engine=e, registry=reg)
    lab_api.set_engine(None); mp.undo()


def kpi(r, label):
    return next(k["value"] for k in r["kpis"] if k["label"] == label)


def test_script_rms(env):
    reg, ctx = env
    r = reg.run("python", "run_script", {"noise": 0, "amp": 2, "freq": 50, "fs": 2000, "duration": 1}, ctx)
    assert kpi(r, "Durum") == "tamam"
    assert kpi(r, "rms") == pytest.approx(2 / 2 ** 0.5, rel=1e-3)


def test_script_timeout():
    r = m67_python.execute("while True: pass", {"v": [1.0]}, timeout=0.5)
    assert r["timeout"] and not r["ok"]


def test_modbus_rtu_crc_known():
    fr = m69_gateway.rtu_encode(1, m69_gateway.pdu_request(3, 0, 10))
    assert fr.hex(" ").upper() == "01 03 00 00 00 0A C5 CD"
    with pytest.raises(ValueError):
        m69_gateway.rtu_decode(fr[:-1] + b"\x00")


def test_modbus_tcp_roundtrip(env):
    pdu = m69_gateway.pdu_request(16, 5, values=[1, 2, 65535])
    tid, unit, back = m69_gateway.tcp_decode(m69_gateway.tcp_encode(9, 3, pdu))
    assert (tid, unit, back) == (9, 3, pdu)
    assert m69_gateway.pdu_decode(back) == {"fc": 16, "addr": 5, "qty": 3}
    reg, ctx = env
    r = reg.run("gateway", "loopback", {}, ctx)
    assert kpi(r, "Doğrulama") == "tamam"


def test_plugin_discovery(env, tmp_path, monkeypatch):
    reg, ctx = env
    monkeypatch.setattr(contract, "STORE_DIR", tmp_path)
    d = tmp_path / "plugins" / "demo"; d.mkdir(parents=True)
    (d / "plugin.json").write_text(json.dumps({"name": "demo", "category": "Export Plugins", "version": "1.2.0"}))
    r = reg.run("plugins", "discover", {}, ctx)
    assert kpi(r, "Harici eklenti") == 1 and r["tables"][0]["rows"][0][0] == "demo"
    reg.run("plugins", "install", {"name": "x_plug"}, ctx)
    assert kpi(reg.run("plugins", "discover", {}, ctx), "Harici eklenti") == 2


def test_default_tools_fast(env):
    import time
    reg, ctx = env
    for slug in ("python", "plugins", "gateway"):
        for t in reg.spec(slug)["tools"]:
            t0 = time.perf_counter(); reg.run(slug, t["id"], {}, ctx)
            assert time.perf_counter() - t0 < 2.0, (slug, t["id"])
