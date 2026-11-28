"""
GÖK SENSORLAB - Advanced Signal Analysis & Fusion Engine
Calculates Maxwell quadratic magnetic force proxy (B^2), cross-channel correlation,
and statistical distribution metrics (Crest factor, Kurtosis, Skewness).
"""

import math
from typing import Dict, Any, List
import numpy as np

class SignalAnalyzer:
    """Provides statistical and signal fusion calculations."""

    @staticmethod
    def calculate_maxwell_force_proxy(b_gauss: float) -> float:
        """
        Electromechanical force proxy: Fm proportional to B^2.
        For an AC magnetic field at f (e.g. 50 Hz), B^2 creates mechanical force at 2f (100 Hz).
        """
        return round(float(b_gauss ** 2), 4)

    @staticmethod
    def compute_waveform_metrics(data_points: List[float]) -> Dict[str, float]:
        """Calculates advanced statistical signal indicators."""
        if not data_points or len(data_points) < 4:
            return {"crest_factor": 0.0, "form_factor": 0.0, "skewness": 0.0, "kurtosis": 0.0}

        arr = np.array(data_points, dtype=np.float64)
        peak = float(np.max(np.abs(arr)))
        rms = float(np.sqrt(np.mean(arr ** 2)))
        mean_abs = float(np.mean(np.abs(arr)))

        crest_factor = (peak / rms) if rms > 1e-6 else 0.0
        form_factor = (rms / mean_abs) if mean_abs > 1e-6 else 0.0

        std = float(np.std(arr))
        if std > 1e-6:
            mean = float(np.mean(arr))
            skewness = float(np.mean(((arr - mean) / std) ** 3))
            kurtosis = float(np.mean(((arr - mean) / std) ** 4)) - 3.0  # Excess kurtosis
        else:
            skewness = 0.0
            kurtosis = 0.0

        return {
            "crest_factor": round(crest_factor, 3),
            "form_factor": round(form_factor, 3),
            "skewness": round(skewness, 3),
            "kurtosis": round(kurtosis, 3)
        }

