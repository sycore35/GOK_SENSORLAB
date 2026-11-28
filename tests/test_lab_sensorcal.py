"""Kalibrasyon stüdyosu: polinom uyumu, R², artıklar, belirsizlik, kayıt."""
import json
import numpy as np
import pytest

from backend.lab import sensorcal as sc


def test_linear_fit_recovers_offset_and_gain_exactly():
    x = np.linspace(-2, 2, 11)
    y = 3.0 + 12.5 * x
    f = sc.fit_polynomial(x, y, 1)
    assert f["offset"] == pytest.approx(3.0, abs=1e-9) and f["gain"] == pytest.approx(12.5, abs=1e-9)
    assert f["r_squared"] == pytest.approx(1.0, abs=1e-12)
    assert max(abs(r) for r in f["residuals"]) < 1e-9


def test_polynomial_fit_recovers_known_cubic_with_unscaled_x():
    x = np.linspace(2.0, 3.0, 15)                     # ofsetli aralık: koşullandırma önemli
    coeffs = [-4.0, 9.0, 0.5, -0.3]
    y = sc.evaluate(coeffs, x)
    f = sc.fit_polynomial(x, y, 3)
    np.testing.assert_allclose(f["coefficients"], coeffs, atol=1e-7)


def test_linear_fit_on_curved_data_shows_nonlinearity_that_quadratic_removes():
    x = np.linspace(0, 10, 21)
    y = 1 + 2 * x + 0.05 * x ** 2
    lin = sc.fit_polynomial(x, y, 1)
    quad = sc.fit_polynomial(x, y, 2)
    assert lin["linearity_error_pct_fs"] > 0.5
    assert quad["linearity_error_pct_fs"] < 1e-6
    assert quad["r_squared"] >= lin["r_squared"]
    # eğrilik düz uyumda sistematik (işaret değiştiren) artık bırakır
    r = np.array(lin["residuals"])
    assert r[0] > 0 and r[len(r) // 2] < 0 and r[-1] > 0


def test_slope_standard_error_matches_textbook_formula():
    rng = np.random.default_rng(11)
    x = np.linspace(0, 10, 30)
    y = 2.0 + 0.7 * x + rng.normal(0, 0.2, x.size)
    f = sc.fit_polynomial(x, y, 1)
    sigma = np.sqrt(np.sum(np.array(f["residuals"]) ** 2) / (x.size - 2))
    se_slope = sigma / np.sqrt(np.sum((x - x.mean()) ** 2))
    se_int = sigma * np.sqrt(1 / x.size + x.mean() ** 2 / np.sum((x - x.mean()) ** 2))
    assert f["coefficient_std_errors"][1] == pytest.approx(se_slope, rel=1e-6)
    assert f["coefficient_std_errors"][0] == pytest.approx(se_int, rel=1e-6)
    assert abs(f["gain"] - 0.7) < 4 * se_slope
    assert 0.9 < f["r_squared"] < 1.0
    assert f["expanded_uncertainty_95"] > 1.9 * sigma          # ≈ t(0.975) * σ
    assert "TAHMİN" in f["uncertainty_note"]


def test_reference_uncertainty_increases_expanded_uncertainty():
    x = np.linspace(0, 5, 12); y = 1 + 2 * x + np.random.default_rng(2).normal(0, 0.05, 12)
    a = sc.fit_polynomial(x, y, 1, 0.0)["expanded_uncertainty_95"]
    b = sc.fit_polynomial(x, y, 1, 0.5)["expanded_uncertainty_95"]
    assert b > a


def test_residuals_of_least_squares_sum_to_zero_and_orthogonal():
    rng = np.random.default_rng(5)
    x = np.linspace(0, 1, 25); y = 4 * x + rng.normal(0, 0.1, 25)
    f = sc.fit_polynomial(x, y, 1)
    r = np.array(f["residuals"])
    assert abs(r.sum()) < 1e-9 and abs(np.dot(r, x)) < 1e-9


@pytest.mark.parametrize("x,y,deg", [([1, 2], [1, 2], 2), ([1, 1, 1], [1, 2, 3], 1), ([1, 2, 3], [1, 2, 3], 0), ([1, 2, 3], [1, 2], 1)])
def test_invalid_inputs_raise(x, y, deg):
    with pytest.raises(ValueError):
        sc.fit_polynomial(x, y, deg)


def test_save_load_list_with_history(tmp_path):
    x = np.linspace(0, 1, 6); y = 2 * x + 1
    fit = sc.fit_polynomial(x, y, 1)
    pts = [{"x": float(a), "y": float(b)} for a, b in zip(x, y)]
    sc.save_calibration("hall_01", "Hall 01", "V", "mT", pts, fit, base_dir=tmp_path)
    fit2 = sc.fit_polynomial(x, 2 * y, 1)
    rec = sc.save_calibration("hall_01", "Hall 01", "V", "mT", pts, fit2, base_dir=tmp_path)
    assert len(rec["history"]) == 1 and rec["history"][0]["coefficients"][1] == pytest.approx(2.0)
    loaded = sc.load_calibration("hall_01", tmp_path)
    assert loaded["coefficients"][1] == pytest.approx(4.0)
    assert sc.list_calibrations(tmp_path)[0]["sensor_id"] == "hall_01"
    assert sc.load_calibration("yok", tmp_path) is None
    json.loads((tmp_path / "hall_01.json").read_text(encoding="utf-8"))


def test_sensor_id_validation_blocks_path_traversal():
    assert sc.valid_sensor_id("hall-01_A")
    for bad in ("../x", "a/b", "", "x" * 41, "a b"):
        assert not sc.valid_sensor_id(bad)
