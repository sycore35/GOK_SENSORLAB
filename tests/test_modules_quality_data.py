"""m41–m61 sayısal doğruluk testleri."""
import json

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
    tmp = tmp_path_factory.mktemp("suite4170")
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


def go(env, slug, tool, **p):
    reg, ctx = env
    return reg.run(slug, tool, p, ctx)


def test_registry_has_41_61(env):
    reg, _ = env
    for i in range(41, 62):
        assert i in reg.by_id, i
    assert not [e for e in reg.errors if any(f"m{i}_" in e for i in range(41, 62))]


def test_pressure_orifice_flow(env):
    r = go(env, "pressure", "flow", source="gen:dc", amp=20, noise=0, D=50, d=25, cd=0.61, rho=998)
    assert abs(r["data"]["q_m3s"] * 60000 - 117.46) < 0.3


def test_pressure_types_and_leak(env):
    r = go(env, "pressure", "types", source="gen:dc", amp=100, noise=0, mode="gauge", p_atm=101.325, unit_in="kPa", unit_out="kPa")
    assert abs(r["data"]["abs_kpa"] - 201.325) < 1e-6
    r = go(env, "pressure", "leak_compare", mode="leak", source="gen:drift", amp=-6, offset=500, noise=0, fs=10, duration=60, volume=5)
    assert abs(r["data"]["slope"] + 0.1) < 1e-3 and abs(r["data"]["leak"] - 0.5) < 1e-2


def test_quadrature_and_nmea(env):
    r = go(env, "motion", "encoder", ab="00 01 11 10 00 01")
    assert r["data"]["counts"] == 5 and r["data"]["bad"] == 0
    assert go(env, "motion", "encoder", ab="00 11 00")["data"]["bad"] >= 1
    r = go(env, "motion", "gnss")
    assert r["data"]["n"] == 4 and abs(r["data"]["lat0"] - (48 + 7.038 / 60)) < 1e-9


def test_environment(env):
    a = go(env, "environment", "atmos", temp=20, rh=50, pressure=898.76, p0=1013.25)
    assert abs(a["data"]["dew"] - 9.27) < 0.1 and abs(a["data"]["alt"] - 1000) < 5
    q = go(env, "environment", "aqi", pm25=35.4)
    assert q["data"]["aqi25"] == 100


def test_battery(env):
    r = go(env, "battery", "test", cap=2.0, i_dis=1.0, i_chg=1.0, r_mohm=60)
    assert abs(r["data"]["q_dis"] - 2.0) < 0.02
    assert abs(go(env, "battery", "resistance", v_rest=3.9, v_load=3.84, i_load=1.0, i_rest=0)["data"]["r_ohm"] - 0.06) < 1e-9


def test_shm_mac(env):
    assert abs(go(env, "shm", "multipoint", shape_change=0.0)["data"]["mac"] - 1.0) < 1e-9


def test_calibration_fit(env):
    r = go(env, "calibration", "fit", points="0,1\n1,3\n2,5\n3,7", method="linear")
    assert np.allclose(r["data"]["coeffs"], [1, 2]) and r["data"]["r2"] > 0.999999
    r = go(env, "calibration", "fit", points="1,2.1\n2,3.9\n3,6.0", method="gain")
    assert abs(r["data"]["coeffs"][1] - (1 * 2.1 + 2 * 3.9 + 3 * 6.0) / 14) < 1e-9
    go(env, "calibration", "save", sensor_id="t_s1")
    assert go(env, "calibration", "registry", mode="list")["data"]["n"] >= 1


def test_uncertainty(env):
    r = go(env, "uncertainty", "propagate", expr="V / I", inputs="V,10,0.01\nI,2,0.004")
    assert abs(r["data"]["y"] - 5) < 1e-9 and abs(r["data"]["uc"] - 5 * np.hypot(0.001, 0.002)) < 1e-6
    m = go(env, "uncertainty", "montecarlo", expr="V / I", inputs="V,10,0.01\nI,2,0.004", trials=200000)
    assert abs(m["data"]["u"] / r["data"]["uc"] - 1) < 0.03
    b = go(env, "uncertainty", "budget", items="a,normal,0.01,1,inf", coverage=0.95)
    assert abs(b["data"]["U"] - 0.0195996) < 1e-5
    b = go(env, "uncertainty", "budget", items="r,rect,0.03,1,inf")
    assert abs(b["data"]["uc"] - 0.03 / np.sqrt(3)) < 1e-9
    with pytest.raises(ValueError):
        go(env, "uncertainty", "propagate", expr="__import__('os')", inputs="V,1,0.1")


def test_traceability(env):
    go(env, "traceability", "edit", action="add", name="Eski cihaz", cal_date="2020-01-01", valid_months=12)
    r = go(env, "traceability", "expiry", today="2026-11-01")
    assert r["data"]["n"] == 1 and "GEÇERSİZ" in r["tables"][0]["rows"][0][4]


def test_spc(env):
    data = " ".join(["9 10 11 10 10"] * 10)
    r = go(env, "spc", "variables", data=data, n=5, chart="r")
    assert abs(r["data"]["xbb"] - 10) < 1e-9 and abs(r["data"]["ucl"] - (10 + 0.577 * 2)) < 1e-9
    x = [10.0] * 20 + [10.0 + 6] ; x = " ".join(map(str, [10, 10.2, 9.8] * 7 + [20]))
    assert go(env, "spc", "individuals", data=x)["data"]["cl"] > 0
    c = go(env, "spc", "capability", data=" ".join(map(str, np.random.default_rng(0).normal(10, 0.5, 100))), lsl=8.5, usl=11.5, n=5)
    assert abs(c["data"]["pp"] - 1.0) < 0.2


def test_audit_chain_and_signature(env):
    go(env, "audit", "log_add", action="a"); go(env, "audit", "log_add", action="b")
    assert go(env, "audit", "log_view")["data"]["ok"]
    path = contract.STORE_DIR / "audit_log.json"
    rows = json.loads(path.read_text("utf-8")); rows[0]["detail"] = "DEĞİŞTİ"; path.write_text(json.dumps(rows), "utf-8")
    v = go(env, "audit", "log_view")["data"]; assert not v["ok"] and v["bad_at"] == 1
    s = go(env, "audit", "sign", mode="sign", report="x")["data"]["signature"]
    assert go(env, "audit", "sign", mode="verify", report="x", signature=s)["data"]["valid"]
    assert not go(env, "audit", "sign", mode="verify", report="y", signature=s)["data"]["valid"]
    assert go(env, "audit", "verify", mode="reproducibility")["data"]["same"]
    a = go(env, "audit", "archive"); assert go(env, "audit", "verify", mode="integrity")["data"]["bad"] == 0 and a["data"]["nan"] == 0


def test_sequencer(env):
    assert go(env, "sequencer", "run")["data"]["status"] == "TAMAM"
    seq = json.dumps({"steps": [{"type": "set", "var": "x", "value": "3"}, {"type": "check", "name": "c", "expr": "x > 5", "on_fail": "abort"}, {"type": "set", "var": "y", "value": "1"}]})
    r = go(env, "sequencer", "run", sequence=seq); assert r["data"]["status"] == "İPTAL" and "y" not in r["data"]["vars"]
    t = json.dumps({"timeout_s": 1, "steps": [{"type": "wait", "seconds": 2}]})
    assert go(env, "sequencer", "run", sequence=t)["data"]["status"] == "İPTAL"
    assert go(env, "sequencer", "save", name="s1")["data"]["version"] == 1 and go(env, "sequencer", "save", name="s1")["data"]["version"] == 2
    assert go(env, "sequencer", "validate", sequence='{"steps":[{"type":"zzz"}]}')["data"]["errors"]


def test_procedures_and_acceptance(env):
    r = go(env, "procedures", "run", procedure="hall_rpm", overrides='{"rpm": 1500, "ppr": 4}')
    assert r["data"]["ok"] and abs(r["data"]["metrics"]["Ölçülen devir"] - 1500) < 15
    r = go(env, "acceptance", "statistical", values="10.02 10.05 9.98 10.01 10.04 9.99 10.03 10.00 10.02 10.01 9.97 10.06")
    assert 3.65 < r["data"]["k"] < 3.85
    r = go(env, "acceptance", "limits", noise=0, vmax=0.5)
    assert not r["data"]["ok"] and r["data"]["events"] >= 1


def test_outputs(env):
    assert go(env, "outputs", "command", channel="AO1", value=15)["data"]["value"] == 10
    assert go(env, "outputs", "command", channel="MOTOR1", value=1000, interlock_ok=False)["data"]["value"] == 0
    assert go(env, "outputs", "command", channel="AO1", value=5, estop=True)["data"]["value"] == 0
    assert abs(go(env, "outputs", "pid", ki=0.5)["data"]["sse"]) < 1.0


def test_sessions(env):
    go(env, "sessions", "new", name="deney")
    go(env, "sessions", "manage", action="lock")
    with pytest.raises(ValueError):
        go(env, "sessions", "manage", action="note")
    go(env, "sessions", "manage", action="unlock")
    assert go(env, "sessions", "manage", action="tag", text="onay")["data"]["tags"] == ["onay", "test"]
    assert go(env, "sessions", "browse", tag="onay")["data"]["n"] == 1


def test_formats_roundtrip(env):
    r = go(env, "formats", "roundtrip")
    st = r["data"]["rows"]
    assert st["csv"] == st["json"] == st["xml"] == st["bin"] == st["mat"] == st["unv"] == "tamam" and st["wav"] == "tamam"
    assert r["data"]["worst"] < 1e-9
    assert go(env, "formats", "export", format="unv", chmap="ch1=a")["data"]["err"] < 1e-9


def test_notebook_comparison_dashboards_viz(env):
    go(env, "notebook", "entry", title="d1")
    assert go(env, "notebook", "entry", action="update", title="d1", objective="yeni")["data"]["version"] == 2
    r = go(env, "comparison", "before_after", change_pct=-15, noise=0)
    assert abs(r["data"]["rms_change_pct"] + 15) < 0.5
    c = go(env, "comparison", "compare", noise=0, a_ratio=1.1, f_ratio=1.0, phase_b=0)
    assert abs(c["data"]["rms_b"] / c["data"]["rms_a"] - 1.1) < 0.01
    assert go(env, "dashboards", "layout", action="template", name="t", template="vibration")["data"]["widgets"] == 6
    bad = json.dumps({"pages": [{"name": "p", "widgets": [{"id": "a", "type": "gauge", "x": 0, "y": 0, "w": 4, "h": 2}, {"id": "b", "type": "gauge", "x": 2, "y": 1, "w": 4, "h": 2}]}]})
    with pytest.raises(ValueError):
        go(env, "dashboards", "layout", action="save", name="x", json=bad)
    g = go(env, "viz3d", "geometry")["data"]
    assert g["verts"] == 8 and g["faces"] == 12 and abs(g["area"] - 6) < 1e-9 and abs(g["volume"] - 1) < 1e-9 and g["closed"]
