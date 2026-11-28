"""
GÖK SENSORLAB - Helmholtz Coil & Hall Sensor Calibration System
Implements the physics of a Helmholtz coil calibration setup:
B = (4/5)^(3/2) * mu0 * N * I / R
Calculates empirical sensor sensitivity (mV/mT, mV/Gauss), zero voltage offset (Vzero), and linearity (R^2).
Saves calibration profiles to JSON files.
"""

import json
import math
import time
from pathlib import Path
from typing import Dict, Any, List, Optional
import numpy as np

from backend.config import CALIBRATION_DIR

MU_0 = 1.25663706212e-6  # Vacuum permeability in T*m / A

class CalibrationPoint:
    """Represents a single calibration point."""
    def __init__(self, current_a: float, ref_b_mt: float, ref_b_gauss: float,
                 measured_v_mv: float, label: str = ""):
        self.current_a = current_a
        self.ref_b_mt = ref_b_mt
        self.ref_b_gauss = ref_b_gauss
        self.measured_v_mv = measured_v_mv
        self.label = label

    def to_dict(self) -> Dict[str, Any]:
        return {
            "current_a": self.current_a,
            "ref_b_mt": round(self.ref_b_mt, 4),
            "ref_b_gauss": round(self.ref_b_gauss, 3),
            "measured_v_mv": round(self.measured_v_mv, 3),
            "label": self.label
        }

class HelmholtzCalibrator:
    """Manages Helmholtz coil reference generation and multi-point calibration fits."""

    def __init__(self, coil_radius_mm: float = 100.0, turns_count_n: int = 200):
        self.coil_radius_mm = coil_radius_mm
        self.turns_count_n = turns_count_n
        self.points: List[CalibrationPoint] = []
        
        # Fit results
        self.empirical_sensitivity_mv_per_mt: float = 100.0
        self.empirical_sensitivity_mv_per_gauss: float = 10.0
        self.empirical_v_zero_mv: float = 2500.0
        self.r_squared: float = 1.0
        self.is_calibrated: bool = False
        self.last_calibration_time: Optional[str] = None

    def calculate_helmholtz_field(self, current_amps: float) -> Dict[str, float]:
        """
        Calculates theoretical B-field produced at coil center:
        B(Tesla) = (4/5)^(3/2) * mu0 * N * I / R
        """
        r_meters = self.coil_radius_mm / 1000.0
        if r_meters <= 0:
            raise ValueError("Bobin yarıçapı sıfırdan büyük olmalıdır.")

        coeff = (4.0 / 5.0) ** 1.5  # ≈ 0.71554175
        b_tesla = coeff * MU_0 * self.turns_count_n * current_amps / r_meters
        b_mt = b_tesla * 1000.0
        b_gauss = b_mt * 10.0

        return {
            "b_tesla": b_tesla,
            "b_mt": b_mt,
            "b_gauss": b_gauss
        }

    def add_point(self, current_a: float, measured_v_mv: float, label: str = "") -> Dict[str, Any]:
        """Adds a calibration data point with theoretical reference."""
        field = self.calculate_helmholtz_field(current_a)
        pt = CalibrationPoint(
            current_a=current_a,
            ref_b_mt=field["b_mt"],
            ref_b_gauss=field["b_gauss"],
            measured_v_mv=measured_v_mv,
            label=label or f"{current_a:+.2f}A"
        )
        self.points.append(pt)
        return pt.to_dict()

    def clear_points(self):
        """Clears calibration table."""
        self.points.clear()
        self.is_calibrated = False

    def compute_fit(self) -> Dict[str, Any]:
        """
        Performs linear regression:
        V_measured (mV) = Sensitivity (mV/mT) * B_ref (mT) + V_zero (mV)
        """
        if len(self.points) < 2:
            return {
                "success": False,
                "error": "Doğrusal regresyon için en az 2 kalibrasyon noktası gereklidir."
            }

        x_b_mt = np.array([p.ref_b_mt for p in self.points], dtype=np.float64)
        y_v_mv = np.array([p.measured_v_mv for p in self.points], dtype=np.float64)

        # Linear fit: y = slope * x + intercept
        slope, intercept = np.polyfit(x_b_mt, y_v_mv, 1)

        # Compute R^2
        y_pred = slope * x_b_mt + intercept
        ss_res = np.sum((y_v_mv - y_pred) ** 2)
        ss_tot = np.sum((y_v_mv - np.mean(y_v_mv)) ** 2)
        r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 0 else 1.0

        self.empirical_sensitivity_mv_per_mt = float(slope)
        self.empirical_sensitivity_mv_per_gauss = float(slope / 10.0)
        self.empirical_v_zero_mv = float(intercept)
        self.r_squared = float(r2)
        self.is_calibrated = True
        self.last_calibration_time = time.strftime("%Y-%m-%d %H:%M:%S")

        return {
            "success": True,
            "sensitivity_mv_per_mt": round(self.empirical_sensitivity_mv_per_mt, 3),
            "sensitivity_mv_per_gauss": round(self.empirical_sensitivity_mv_per_gauss, 3),
            "v_zero_mv": round(self.empirical_v_zero_mv, 3),
            "r_squared": round(self.r_squared, 5),
            "point_count": len(self.points),
            "calibration_timestamp": self.last_calibration_time
        }

    def save_calibration_profile(self, profile_name: str = "") -> str:
        """Saves current calibration to data/calibration/ directory as JSON."""
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        name = profile_name or f"calibration_{timestamp}"
        filename = f"{name}.json"
        filepath = CALIBRATION_DIR / filename

        profile_data = {
            "profile_name": name,
            "timestamp": timestamp,
            "coil_radius_mm": self.coil_radius_mm,
            "turns_count_n": self.turns_count_n,
            "points": [p.to_dict() for p in self.points],
            "fit_results": {
                "sensitivity_mv_per_mt": self.empirical_sensitivity_mv_per_mt,
                "sensitivity_mv_per_gauss": self.empirical_sensitivity_mv_per_gauss,
                "v_zero_mv": self.empirical_v_zero_mv,
                "r_squared": self.r_squared
            }
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(profile_data, f, indent=2, ensure_ascii=False)

        return str(filepath)

