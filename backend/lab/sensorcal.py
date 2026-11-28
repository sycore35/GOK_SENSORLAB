"""
GÖK SENSORLAB - Sensör Kalibrasyon Stüdyosu
Ofset, kazanç ve doğrusallık: polinom en küçük kareler uyumu, R², artıklar, belirsizlik tahmini.
Katsayılar sensör başına data/calibration/sensors/<sensor_id>.json içinde saklanır (silme yok, sürüm geçmişi tutulur).

Model: y_fiziksel = c0 + c1*x + c2*x² + ...   (x = ham ölçüm, ör. volt; y = referans, ör. mT)
"""

import json
import re
import time
from pathlib import Path
from typing import Dict, Any, List, Optional

import numpy as np
from scipy import stats as sps_stats

from backend.config import CALIBRATION_DIR

SENSOR_DIR = CALIBRATION_DIR / "sensors"
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")


def valid_sensor_id(sensor_id: str) -> bool:
    return bool(_ID_RE.match(sensor_id or ""))


def evaluate(coeffs: List[float], x):
    """Polinom değerlendir (c0 + c1 x + ...)."""
    x = np.asarray(x, dtype=float)
    y = np.zeros_like(x)
    for c in reversed(coeffs):
        y = y * x + c
    return y


def fit_polynomial(x, y, degree: int = 1, ref_uncertainty: float = 0.0) -> Dict[str, Any]:
    """
    Polinom uyumu. Döndürür: katsayılar (artan derece), standart hatalar, R², RMSE, artıklar,
    doğrusallık hatası (%FS), %95 kapsama için genişletilmiş belirsizlik tahmini.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.shape != y.shape or x.ndim != 1:
        raise ValueError("x ve y aynı uzunlukta tek boyutlu olmalı.")
    degree = int(degree)
    if not 1 <= degree <= 5:
        raise ValueError("Polinom derecesi 1 ile 5 arasında olmalı.")
    n = x.size
    if n < degree + 1:
        raise ValueError(f"Derece {degree} için en az {degree + 1} nokta gerekli (var: {n}).")
    if np.ptp(x) == 0:
        raise ValueError("Tüm x değerleri aynı; uyum yapılamaz.")

    # Koşullandırma için x'i ölçekle: u = (x - xm)/xs ; sonra katsayıları x'e geri dönüştür
    xm, xs = float(x.mean()), float(x.std() or 1.0)
    u = (x - xm) / xs
    V = np.vander(u, degree + 1, increasing=True)
    beta_u, *_ = np.linalg.lstsq(V, y, rcond=None)
    # u-katsayılarından x-katsayılarına dönüşüm (binom açılımı)
    from math import comb
    coeffs = np.zeros(degree + 1)
    for k, bk in enumerate(beta_u):
        # bk * ((x - xm)/xs)^k
        for j in range(k + 1):
            coeffs[j] += bk * comb(k, j) * (-xm) ** (k - j) / xs ** k
    fitted = evaluate(list(coeffs), x)
    resid = y - fitted
    dof = n - (degree + 1)
    ss_res = float(np.sum(resid ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    rmse = float(np.sqrt(ss_res / n))
    sigma = float(np.sqrt(ss_res / dof)) if dof > 0 else None
    span = float(np.ptp(y)) or 1.0

    se_coeff: Optional[List[float]] = None
    cov_u: Optional[np.ndarray] = None
    if sigma is not None:
        try:
            cov_u = sigma ** 2 * np.linalg.inv(V.T @ V)
            # katsayı standart hataları için x-uzayında kovaryans: C = T cov T^T
            T = np.zeros((degree + 1, degree + 1))
            for k in range(degree + 1):
                for j in range(k + 1):
                    T[j, k] = comb(k, j) * (-xm) ** (k - j) / xs ** k
            se_coeff = np.sqrt(np.maximum(np.diag(T @ cov_u @ T.T), 0)).tolist()
        except np.linalg.LinAlgError:
            cov_u = None

    # Tahmin belirsizliği (95 %): u_pred = sqrt(sigma² + v' cov v + u_ref²)
    k95 = float(sps_stats.t.ppf(0.975, dof)) if dof > 0 else None
    expanded_at_mean = None
    if sigma is not None and cov_u is not None and k95 is not None:
        v0 = np.vander(np.array([0.0]), degree + 1, increasing=True)[0]
        u_pred = np.sqrt(sigma ** 2 + v0 @ cov_u @ v0 + ref_uncertainty ** 2)
        expanded_at_mean = float(k95 * u_pred)

    return {
        "degree": degree,
        "n_points": int(n),
        "coefficients": [float(c) for c in coeffs],            # c0 (ofset), c1 (kazanç), ...
        "coefficient_std_errors": se_coeff,
        "offset": float(coeffs[0]),
        "gain": float(coeffs[1]),
        "r_squared": float(r2),
        "rmse": rmse,
        "residual_std": sigma,
        "dof": int(dof),
        "residuals": [float(r) for r in resid],
        "fitted": [float(f) for f in fitted],
        "max_abs_residual": float(np.max(np.abs(resid))),
        "linearity_error_pct_fs": float(np.max(np.abs(resid)) / span * 100.0),
        "full_scale_span": span,
        "coverage_factor_95": k95,
        "expanded_uncertainty_95": expanded_at_mean,   # kalibrasyon aralığı ortasında, y birimiyle
        "ref_uncertainty": float(ref_uncertainty),
        "uncertainty_note": ("TAHMİN: yalnızca uyum artığı (t-dağılımı, %95) ve girilen referans belirsizliğini "
                             "içerir; sıcaklık, histerezis, tekrarlanabilirlik dahil değildir."),
    }


def _path(sensor_id: str) -> Path:
    if not valid_sensor_id(sensor_id):
        raise ValueError("Geçersiz sensör kimliği (harf, rakam, _ ve - ; en çok 40 karakter).")
    return SENSOR_DIR / f"{sensor_id}.json"


def save_calibration(sensor_id: str, name: str, unit_in: str, unit_out: str, points: List[Dict[str, float]],
                     fit: Dict[str, Any], notes: str = "", base_dir: Optional[Path] = None,
                     extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    p = (base_dir / f"{sensor_id}.json") if base_dir else _path(sensor_id)
    if base_dir is None and not valid_sensor_id(sensor_id):
        raise ValueError("Geçersiz sensör kimliği.")
    p.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "sensor_id": sensor_id, "name": name or sensor_id, "unit_in": unit_in, "unit_out": unit_out,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"), "notes": notes,
        "points": points,
        "fit": {k: fit[k] for k in fit},
        "coefficients": fit["coefficients"], "degree": fit["degree"],
    }
    history: List[Dict[str, Any]] = []
    if p.exists():
        try:
            old = json.loads(p.read_text(encoding="utf-8"))
            history = old.get("history", [])
            history.append({"created": old.get("created"), "coefficients": old.get("coefficients"),
                            "degree": old.get("degree"), "r_squared": old.get("fit", {}).get("r_squared")})
        except Exception:
            pass
    record.update(extra or {})
    record["history"] = history[-50:]
    p.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def load_calibration(sensor_id: str, base_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    p = (base_dir / f"{sensor_id}.json") if base_dir else _path(sensor_id)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def list_calibrations(base_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    d = base_dir or SENSOR_DIR
    out = []
    if d.exists():
        for f in sorted(d.glob("*.json")):
            try:
                r = json.loads(f.read_text(encoding="utf-8"))
                out.append({"sensor_id": r["sensor_id"], "name": r.get("name"), "unit_in": r.get("unit_in"),
                            "unit_out": r.get("unit_out"), "degree": r.get("degree"),
                            "r_squared": r.get("fit", {}).get("r_squared"), "created": r.get("created"),
                            "coefficients": r.get("coefficients")})
            except Exception:
                continue
    return out
