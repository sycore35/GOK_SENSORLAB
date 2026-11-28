"""Modül 64 (AI), 65 (ML), 66 (bakım): sözleşme ve sayısal doğruluk."""
import time

import numpy as np
import pytest

from backend.lab import api as lab_api, sensorcal, experiments
from backend.lab.engine import LabEngine
from backend.suite import contract
from backend.suite.contract import Ctx
from backend.suite.modules import _feat, m65_ml, m66_maintenance
from backend.suite.registry import Registry

SLUGS = ["ai", "ml", "maintenance"]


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


def test_modules_load_and_tools_run_fast(env):
    reg, ctx = env
    assert reg.errors == []
    import importlib
    for slug, mod in [("ai", "m64_ai"), ("ml", "m65_ml"), ("maintenance", "m66_maintenance")]:
        M = importlib.import_module(f"backend.suite.modules.{mod}")
        assert 2 <= len(M.MODULE["tools"]) <= 5
        for t in M.MODULE["tools"]:
            t0 = time.time(); r = reg.run(slug, t["id"], contract.defaults(t), ctx)
            assert time.time() - t0 < 1.0, (slug, t["id"])
            assert "kpis" in r


@pytest.mark.parametrize("kind,label", [("sine", "sine"), ("square", "square"), ("white", "white"),
                                        ("pulse", "pulse"), ("triangle", "triangle"), ("impact", "impact")])
def test_ai_classifies_waveforms(env, kind, label):
    reg, ctx = env
    r = reg.run("ai", "recognize", {"source": f"gen:{kind}", "freq": 50, "amp": 1, "noise": 0.03, "fs": 2000, "duration": 2}, ctx)
    assert r["data"]["label"] == label


def test_kmeans_separates_two_blobs():
    rng = np.random.default_rng(0)
    X = np.r_[rng.normal(0, .3, (40, 2)), rng.normal(5, .3, (40, 2))]
    lab, _, _ = m65_ml.kmeans(X, 2, 0)
    assert len(set(lab[:40])) == 1 and len(set(lab[40:])) == 1 and lab[0] != lab[-1]


def test_ml_train_and_infer_versioning(env):
    reg, ctx = env
    r = reg.run("ml", "train", {"model": "all", "classes": "sine,square,triangle,white,pulse,impact", "n_per_class": 25,
                                "test_frac": 0.3, "k": 5, "epochs": 100, "seed": 0}, ctx)
    assert r["data"]["accuracy"] > 0.9
    n0 = len(ctx.store("ml_models").all())
    inf = reg.run("ml", "infer", {"source": "gen:square", "freq": 50, "amp": 1, "noise": 0.03, "fs": 2000, "duration": 2}, ctx)
    assert inf["kpis"][0]["value"] == "square"
    assert [x["version"] for x in ctx.store("ml_models").all()][-1] == n0


def test_ml_anomaly_detects_outliers(env):
    reg, ctx = env
    r = reg.run("ml", "anomaly", {"method": "iforest", "n_normal": 90, "n_anom": 10, "seed": 0}, ctx)
    assert r["data"]["auc"] > 0.9


def test_roc_auc_known():
    assert m65_ml.auc(np.array([.1, .2, .8, .9]), np.array([0, 0, 1, 1])) == 1.0
    assert m65_ml.auc(np.array([.5, .5]), np.array([0, 1])) == 0.5


def test_rul_on_known_exponential(env):
    reg, ctx = env
    t = np.arange(80.0); y = 0.5 + 0.05 * np.exp(0.05 * t)
    r = reg.run("maintenance", "rul", {"series": ",".join(f"{v:.8f}" for v in y), "dt": 1, "threshold": 5, "n": 60, "seed": 1}, ctx)
    truth = np.log((5 - 0.5) / 0.05) / 0.05 - 79          # ~11.0
    assert r["data"]["rul"] == pytest.approx(truth, rel=0.05)


def test_condition_score_orders_health(env):
    reg, ctx = env
    base = {"freq": 50, "amp": 1, "noise": 0.02, "fs": 2000, "duration": 2, "baseline_rms": 0.77, "run_freq": 30, "bpfo": 87}
    good = reg.run("maintenance", "condition", {"source": "gen:rotating", **base}, ctx)["kpis"][0]["value"]
    bad = reg.run("maintenance", "condition", {"source": "gen:impact", **base}, ctx)["kpis"][0]["value"]
    assert good > 90 and bad < good - 30


def test_history_mutates_and_trend_drift(env):
    reg, ctx = env
    reg.run("maintenance", "history", {"action": "add", "machine": "M1", "action_text": "yağlama", "note": ""}, ctx)
    assert len(ctx.store("maintenance_history").all()) == 1
    r = reg.run("maintenance", "trend", {"source": "gen:drift", "freq": 50, "amp": 1, "noise": 0.02, "fs": 2000, "duration": 2,
                                         "metric": "mean", "windows": 20}, ctx)
    assert r["kpis"][3]["value"] == "VAR"
