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



import zipfile
from backend.suite.modules import m70_lab as m


def run(env, tool, **p):
    reg, ctx = env
    return reg.run("lab", tool, p, ctx)


def test_pbkdf2_correct_and_wrong():
    rec = m.hash_password("s3cret-pw")
    assert rec["algo"] == "pbkdf2-sha256" and "s3cret-pw" not in str(rec)
    assert m.verify_password("s3cret-pw", rec) and not m.verify_password("s3cret-pX", rec)
    import hashlib
    assert rec["hash"] == hashlib.pbkdf2_hmac("sha256", b"s3cret-pw", bytes.fromhex(rec["salt"]), rec["iters"]).hex()


def test_default_admin_is_preview_and_writes_nothing(env):
    reg, ctx = env
    r = run(env, "admin")
    assert any("Önizleme" in n for n in r["notes"]) and ctx.store("lab_users").all() == []


def test_create_user_generates_one_time_password_and_login(env):
    reg, ctx = env
    r = run(env, "admin", action="create_user", commit=True, name="ali", role="viewer")
    pw = next(n for n in r["notes"] if "Geçici parola" in n).split(": ")[-1]
    u = ctx.store("lab_users").all()[0]
    assert pw not in str(u) and m.verify_password(pw, u["pw"])
    ok = run(env, "accounts", name="ali", password=pw)
    bad = run(env, "accounts", name="ali", password="yanlis")
    assert [k for k in ok["kpis"] if k["label"] == "Kimlik doğrulama"][0]["value"] == "doğru"
    assert [k for k in bad["kpis"] if k["label"] == "Kimlik doğrulama"][0]["value"] == "reddedildi"
    with pytest.raises(ValueError, match="Yetki yok"):
        run(env, "admin", action="add_equipment", commit=True, name="osiloskop", actor="ali", actor_password=pw)
    with pytest.raises(ValueError, match="Kimlik"):
        run(env, "admin", action="add_equipment", commit=True, name="x", actor="ali", actor_password="yanlis")
    assert ctx.store("lab_equipment").all() == []
    assert not m.can("viewer", "write") and m.can("operator", "write")


def test_backup_sha256_verify_and_restore(env):
    reg, ctx = env
    run(env, "admin", action="add_equipment", commit=True, name="osiloskop", text="Rigol")
    r = run(env, "admin", action="backup", commit=True)
    assert any("SHA-256" in n for n in r["notes"])
    bk = m._backups()[-1]
    assert m.verify_backup(bk)[0]
    ctx.store("lab_equipment").delete(ctx.store("lab_equipment").all()[0]["id"])
    assert ctx.store("lab_equipment").all() == []
    run(env, "admin", action="restore", commit=True)
    assert ctx.store("lab_equipment").all()[0]["name"] == "osiloskop"
    # bozulma tespiti
    data = bk.read_bytes(); bk.write_bytes(data[:-5] + b"xxxxx")
    assert not m.verify_backup(bk)[0]
    with pytest.raises(ValueError, match="doğrulanamadı"):
        m.restore_backup(bk)
