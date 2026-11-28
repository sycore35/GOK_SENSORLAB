"""
GÖK SENSORLAB - Hall Effect Processing Engine
Transforms raw voltages from TI DRV5055Z1 Hall probe into calibrated magnetic field units (mT and Gauss).
Manages Zero/Tare baseline offsets, supply voltage ratiometric scaling, and sensitivity parameters.
"""

import collections
from typing import Dict, Any, List

class HallProcessor:
    """Processes raw Hall sensor measurements into physical magnetic flux density."""

    def __init__(self, supply_voltage: float = 5.0, sensitivity_mv_per_mt: float = 100.0,
                 zero_offset_mv: float = 2500.0):
        self.supply_voltage: float = supply_voltage
        # At 5.0V: 100 mV/mT = 10 mV/Gauss
        # At 3.3V: 60 mV/mT = 6 mV/Gauss
        self.sensitivity_mv_per_mt: float = sensitivity_mv_per_mt
        self.sensitivity_mv_per_gauss: float = self.sensitivity_mv_per_mt / 10.0
        self.zero_offset_mv: float = zero_offset_mv
        self.is_calibrated: bool = False

        # Rolling buffer for moving averages and Zero (Tare) computation
        self._history = collections.deque(maxlen=300)
        
        # Statistics
        self.last_b_gauss: float = 0.0
        self.last_b_mt: float = 0.0
        self.min_b_gauss: float = float("inf")
        self.max_b_gauss: float = float("-inf")
        self.sample_count: int = 0

    def set_supply_mode(self, supply_v: float):
        """Sets supply voltage mode (5.0V or 3.3V) and adjusts nominal parameters."""
        self.supply_voltage = supply_v
        if abs(supply_v - 5.0) < 0.5:
            self.sensitivity_mv_per_mt = 100.0
            self.sensitivity_mv_per_gauss = 10.0
            self.zero_offset_mv = 2500.0
        elif abs(supply_v - 3.3) < 0.5:
            self.sensitivity_mv_per_mt = 60.0
            self.sensitivity_mv_per_gauss = 6.0
            self.zero_offset_mv = 1650.0

    def tare_zero(self) -> float:
        """
        Zero / Tare algorithm:
        Calculates arithmetic mean of the last up to 200 samples in history
        and locks it as the new zero baseline (V_zero).
        """
        if not self._history:
            return self.zero_offset_mv

        samples_to_avg = list(self._history)[-200:]
        avg_v = sum(samples_to_avg) / len(samples_to_avg)
        self.zero_offset_mv = round(avg_v, 2)
        self.is_calibrated = True
        return self.zero_offset_mv

    def reset_stats(self):
        """Resets running min/max statistics."""
        self.min_b_gauss = float("inf")
        self.max_b_gauss = float("-inf")
        self.sample_count = 0

    def process_sample(self, raw_hall_mv: float) -> Dict[str, Any]:
        """
        Converts raw millivolts to B (mT) and B (Gauss):
        B(mT) = (V_raw_mv - V_zero_mv) / (Sensitivity_mv_per_mt)
        B(Gauss) = B(mT) * 10.0 = (V_raw_mv - V_zero_mv) / Sensitivity_mv_per_gauss
        """
        self._history.append(raw_hall_mv)
        self.sample_count += 1

        delta_v = raw_hall_mv - self.zero_offset_mv
        
        # Guard against zero division
        sens_g = self.sensitivity_mv_per_gauss if self.sensitivity_mv_per_gauss != 0 else 10.0
        b_gauss = delta_v / sens_g
        b_mt = b_gauss * 0.1

        self.last_b_gauss = b_gauss
        self.last_b_mt = b_mt

        if b_gauss < self.min_b_gauss:
            self.min_b_gauss = b_gauss
        if b_gauss > self.max_b_gauss:
            self.max_b_gauss = b_gauss

        # Saturation check: DRV5055 linear output range is 0.2V to Vcc-0.2V
        is_clipped = raw_hall_mv <= 200.0 or raw_hall_mv >= (self.supply_voltage * 1000.0 - 200.0)

        return {
            "raw_voltage_mv": round(raw_hall_mv, 3),
            "calibrated_b_gauss": round(b_gauss, 3),
            "calibrated_b_mt": round(b_mt, 4),
            "zero_offset_mv": self.zero_offset_mv,
            "sensitivity_mv_per_gauss": self.sensitivity_mv_per_gauss,
            "min_b_gauss": round(self.min_b_gauss, 3) if self.min_b_gauss != float("inf") else 0.0,
            "max_b_gauss": round(self.max_b_gauss, 3) if self.max_b_gauss != float("-inf") else 0.0,
            "is_calibrated": self.is_calibrated,
            "is_clipped": is_clipped
        }

