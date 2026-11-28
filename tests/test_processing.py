"""
GÖK SENSORLAB - Processing Unit Tests
Tests Hall voltage conversion, zero tare, Piezo waveform metrics, and Helmholtz calibration fits.
"""

import unittest
import numpy as np
from backend.processing.hall_processor import HallProcessor
from backend.processing.piezo_processor import PiezoProcessor
from backend.processing.calibration import HelmholtzCalibrator

class TestProcessing(unittest.TestCase):

    def test_hall_conversion_5v(self):
        hp = HallProcessor(supply_voltage=5.0, sensitivity_mv_per_mt=100.0, zero_offset_mv=2500.0)
        # At zero field: 2500 mV -> 0 G, 0 mT
        r0 = hp.process_sample(2500.0)
        self.assertEqual(r0["calibrated_b_gauss"], 0.0)
        self.assertEqual(r0["calibrated_b_mt"], 0.0)

        # Positive field: 2600 mV -> +100 mV delta / 10 mV/G = +10 Gauss (+1.0 mT)
        r1 = hp.process_sample(2600.0)
        self.assertEqual(r1["calibrated_b_gauss"], 10.0)
        self.assertEqual(r1["calibrated_b_mt"], 1.0)

        # Negative field: 2400 mV -> -100 mV delta / 10 mV/G = -10 Gauss (-1.0 mT)
        r2 = hp.process_sample(2400.0)
        self.assertEqual(r2["calibrated_b_gauss"], -10.0)
        self.assertEqual(r2["calibrated_b_mt"], -1.0)

    def test_hall_tare(self):
        hp = HallProcessor(supply_voltage=5.0, zero_offset_mv=2500.0)
        # Feed 50 samples at 2515 mV (ambient field)
        for _ in range(50):
            hp.process_sample(2515.0)
        new_v0 = hp.tare_zero()
        self.assertAlmostEqual(new_v0, 2515.0, places=1)
        # Next sample at 2515 should now be 0 Gauss
        r = hp.process_sample(2515.0)
        self.assertAlmostEqual(r["calibrated_b_gauss"], 0.0, places=1)

    def test_piezo_waveform_metrics(self):
        pp = PiezoProcessor(buffer_size=512)
        # Sine wave of 2.0 V amplitude, 50 Hz, sampled at 1000 Hz
        fs = 1000.0
        t = 0.0
        for i in range(256):
            t = i / fs
            v = 2.0 * np.sin(2 * np.pi * 50.0 * t)
            res = pp.process_sample(v, t)

        # Vpp should be ~ 4.0 V
        self.assertAlmostEqual(pp.v_pp, 4.0, delta=0.2)
        # Vrms for sine with peak 2.0 is 2.0 / sqrt(2) ≈ 1.414 V
        self.assertAlmostEqual(pp.v_rms, 1.414, delta=0.2)

    def test_helmholtz_calibration_fit(self):
        hc = HelmholtzCalibrator(coil_radius_mm=100.0, turns_count_n=200)
        # Points: V = 100 * B_mT + 2500
        # Calculate theoretical field for 1A and 2A
        f1 = hc.calculate_helmholtz_field(1.0)
        f2 = hc.calculate_helmholtz_field(2.0)
        
        # Simulated measurements
        v1 = 100.0 * f1["b_mt"] + 2500.0
        v2 = 100.0 * f2["b_mt"] + 2500.0

        hc.add_point(1.0, v1, label="1A")
        hc.add_point(2.0, v2, label="2A")
        fit = hc.compute_fit()

        self.assertTrue(fit["success"])
        self.assertAlmostEqual(fit["sensitivity_mv_per_mt"], 100.0, places=1)
        self.assertAlmostEqual(fit["v_zero_mv"], 2500.0, places=1)
        self.assertAlmostEqual(fit["r_squared"], 1.0, places=3)

if __name__ == "__main__":
    unittest.main()

