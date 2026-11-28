"""Modül 62 (video) ve 63 (reports) testleri."""
from pathlib import Path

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
    tmp = tmp_path_factory.mktemp("suite6263")
    mp = pytest.MonkeyPatch()
    mp.setattr(contract, "STORE_DIR", tmp / "store")
    mp.setattr(sensorcal, "SENSOR_DIR", tmp / "sens")
    mp.setattr(experiments, "EXPERIMENTS_DIR", tmp / "exp")
    c = Clock(); e = LabEngine(clock=c); e.start(threaded=False)
    for _ in range(80):
        c.t += 0.05; e.tick()
    lab_api.set_engine(e)
    reg = Registry()
    yield reg, Ctx(engine=e, registry=reg), tmp
    lab_api.set_engine(None); mp.undo()


def test_event_to_frame(env):
    reg, ctx, _ = env
    r = reg.run("video", "map", {"fps": 100, "offset_s": 0.1, "drift_ppm": 0, "events": "1.0", "cameras": ""}, ctx)
    assert r["tables"][0]["rows"][0][1] == 110


def test_correlation_lag(env):
    reg, ctx, _ = env
    r = reg.run("video", "correlate", {"delay_s": 0.05, "fs": 2000}, ctx)
    assert abs(r["kpis"][0]["value"] - 50) < 1.5


def test_slow_motion_and_annotations(env):
    reg, ctx, _ = env
    r = reg.run("video", "navigate", {"fps": 1000, "playback_fps": 25}, ctx)
    assert r["kpis"][0]["value"] == 40
    reg.run("video", "annotate", {"action": "add", "time_s": 2.0, "fps": 50}, ctx)
    r = reg.run("video", "annotate", {"action": "list"}, ctx)
    assert r["tables"][0]["rows"][0][1] == 100


def test_report_build_version_export(env):
    reg, ctx, tmp = env
    r = reg.run("reports", "build", {"type": "fft", "title": "T", "rms_limit": 5}, ctx)
    f = Path(r["data"]["file"])
    assert f.exists() and str(tmp) in str(f) and "<svg" in f.read_text("utf-8")
    assert "GEÇTİ" in f.read_text("utf-8")
    r2 = reg.run("reports", "build", {"type": "fft", "title": "T"}, ctx)
    assert r2["kpis"][1]["value"] == 2
    x = reg.run("reports", "export", {"format": "xlsx"}, ctx)
    assert Path(x["data"]["file"]).exists()
