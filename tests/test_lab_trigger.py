"""Tetik motoru: kenar/seviye, ön/son-tetik, blok sınırından bağımsızlık."""
import numpy as np
import pytest

from backend.lab.trigger import TriggerEngine

FS = 1000.0


def feed(tg, t, v, bs):
    out = []
    for i in range(0, len(t), bs):
        out += tg.process(t[i:i + bs], v[i:i + bs])
    return out


def ramp_signal():
    t = np.arange(0, 2, 1 / FS)
    return t, np.sin(2 * np.pi * 2 * t)           # 2 Hz sinüs


def test_rising_edge_pre_and_post_sample_counts():
    t, v = ramp_signal()
    tg = TriggerEngine(FS, level=0.5, edge="rising", pre_s=0.05, post_s=0.1, mode="normal"); tg.arm()
    caps = feed(tg, t, v, 100)
    c = caps[1]
    assert c["pre_samples"] == 50 and c["post_samples"] == 100 and len(c["v"]) == 151
    i = c["pre_samples"]
    assert c["v"][i - 1] < 0.5 <= c["v"][i]                       # tetik örneği seviyeyi yukarı geçer
    assert c["t_rel"][i] == 0.0
    assert c["trigger_time"] == pytest.approx(1 / 24 + 0.5, abs=2e-3)     # sin(4πt)=0.5 -> t = 1/24 s (+ bir periyot)


def test_falling_edge():
    t, v = ramp_signal()
    tg = TriggerEngine(FS, level=0.0, edge="falling", pre_s=0.02, post_s=0.02, mode="single"); tg.arm()
    caps = feed(tg, t, v, 64)
    assert len(caps) == 1
    c = caps[0]
    assert c["trigger_time"] == pytest.approx(0.25, abs=2e-3)      # sin(2π2t) 0'ı aşağı geçer t=0.25 s
    assert c["v"][c["pre_samples"] - 1] > 0 >= c["v"][c["pre_samples"]]


def test_result_independent_of_block_size():
    t, v = ramp_signal()
    res = []
    for bs in (1, 7, 333, 5000):
        tg = TriggerEngine(FS, level=0.5, edge="rising", pre_s=0.03, post_s=0.07, mode="normal"); tg.arm()
        feed(tg, t, v, bs)
        res.append([(round(c["trigger_time"], 6), c["pre_samples"], c["post_samples"]) for c in tg.captures])
    assert all(r == res[0] for r in res) and len(res[0]) == 4


def test_single_mode_disarms_after_one_capture():
    t, v = ramp_signal()
    tg = TriggerEngine(FS, level=0.5, edge="rising", post_s=0.05, mode="single"); tg.arm()
    caps = feed(tg, t, v, 50)
    assert len(caps) == 1 and tg.state == "done"


def test_hysteresis_rejects_noise_retrigger():
    rng = np.random.default_rng(3)
    t = np.arange(0, 1, 1 / FS)
    v = np.where(t < 0.5, 0.0, 1.0) + rng.normal(0, 0.05, t.size)     # gürültülü tek basamak
    no_h = TriggerEngine(FS, level=0.5, edge="rising", post_s=0.01, mode="normal", hysteresis=0.0); no_h.arm()
    feed(no_h, t, v, 100)
    h = TriggerEngine(FS, level=0.5, edge="rising", post_s=0.01, mode="normal", hysteresis=0.2); h.arm()
    feed(h, t, v, 100)
    assert len(h.captures) == 1 and len(no_h.captures) >= 1
    assert h.captures[0]["trigger_time"] == pytest.approx(0.5, abs=0.02)


def test_insufficient_pre_history_reported():
    t = np.arange(0, 1, 1 / FS)
    v = np.where(t < 0.01, 0.0, 1.0)
    tg = TriggerEngine(FS, level=0.5, pre_s=0.2, post_s=0.01); tg.arm()
    c = feed(tg, t, v, 100)[0]
    assert c["pre_samples"] < c["pre_requested"]


def test_level_trigger_fires_on_state_not_edge():
    t = np.arange(0, 1, 1 / FS)
    v = np.full_like(t, 2.0)                  # baştan itibaren seviyenin üstünde
    edge = TriggerEngine(FS, level=1.0, edge="rising", post_s=0.01); edge.arm()
    assert feed(edge, t, v, 100) == []        # kenar yok
    lvl = TriggerEngine(FS, level=1.0, edge="level_above", post_s=0.01); lvl.arm()
    assert len(feed(lvl, t, v, 100)) == 1


def test_auto_mode_forces_capture_when_no_trigger():
    t = np.arange(0, 3, 1 / FS)
    v = np.zeros_like(t)
    tg = TriggerEngine(FS, level=5.0, edge="rising", pre_s=0.05, post_s=0.05, mode="auto", auto_timeout_s=1.0); tg.arm()
    caps = feed(tg, t, v, 100)
    assert caps and caps[0]["forced"] is True
    n = TriggerEngine(FS, level=5.0, edge="rising", mode="normal"); n.arm()
    assert feed(n, t, v, 100) == []


def test_disarmed_engine_never_triggers_and_rearm_works():
    t, v = ramp_signal()
    tg = TriggerEngine(FS, level=0.5, post_s=0.01, mode="single")
    assert feed(tg, t[:1000], v[:1000], 100) == []
    tg.arm()
    assert len(feed(tg, t[1000:], v[1000:], 100)) == 1


def test_invalid_config():
    with pytest.raises(ValueError):
        TriggerEngine(FS, edge="sideways")
    with pytest.raises(ValueError):
        TriggerEngine(FS, mode="x")
    with pytest.raises(ValueError):
        TriggerEngine(0.0)


def test_holdoff_suppresses_ringing_retriggers_and_keeps_pre_history():
    t = np.arange(0, 2, 1 / FS)
    v = np.exp(-(t - 0.2).clip(0) * 8) * np.sin(2 * np.pi * 50 * (t - 0.2).clip(0)) * (t >= 0.2) * 2
    plain = TriggerEngine(FS, level=0.5, post_s=0.02, mode="normal"); plain.arm(); feed(plain, t, v, 100)
    hold = TriggerEngine(FS, level=0.5, post_s=0.02, pre_s=0.01, mode="normal", holdoff_s=0.5); hold.arm(); feed(hold, t, v, 100)
    assert len(plain.captures) > 1 and len(hold.captures) == 1
