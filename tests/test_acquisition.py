"""
GÖK SENSORLAB - Acquisition Unit Tests
Verifies ESP32 UniversalSensorParser for 5 formats, simulator output, and NI-6009 driver resilience.
"""

import unittest
import time
from backend.acquisition.esp32_hall import ESP32HallSource
from backend.acquisition.simulator import HardwareSimulator
from backend.acquisition.ni6009_piezo import NI6009PiezoSource

class TestAcquisition(unittest.TestCase):

    def setUp(self):
        self.esp = ESP32HallSource()
        self.sim = HardwareSimulator()

    def test_parser_json_format(self):
        line = '{"hall": 2540.5, "piezo": 120.3, "seq": 101, "ts_us": 12345678}'
        sample = self.esp._parse_line(line)
        self.assertIsNotNone(sample)
        self.assertEqual(sample["raw_hall_mv"], 2540.5)
        self.assertEqual(sample["raw_piezo_mv"], 120.3)
        self.assertEqual(sample["device_seq"], 101)

    def test_parser_s2_frame(self):
        line = 'S2,42,153000,1650.0,2512.5'
        sample = self.esp._parse_line(line)
        self.assertIsNotNone(sample)
        self.assertEqual(sample["device_seq"], 42)
        self.assertEqual(sample["raw_piezo_mv"], 1650.0)
        self.assertEqual(sample["raw_hall_mv"], 2512.5)

    def test_parser_s_frame(self):
        line = 'S,12,987654,1024,150.0,2480.0'
        sample = self.esp._parse_line(line)
        self.assertIsNotNone(sample)
        self.assertEqual(sample["device_seq"], 12)
        self.assertEqual(sample["raw_piezo_mv"], 150.0)
        self.assertEqual(sample["raw_hall_mv"], 2480.0)

    def test_parser_csv_formats(self):
        # Two values: piezo, hall
        s1 = self.esp._parse_line("120.5, 2530.0")
        self.assertIsNotNone(s1)
        self.assertEqual(s1["raw_piezo_mv"], 120.5)
        self.assertEqual(s1["raw_hall_mv"], 2530.0)

        # Three values: ts_ms, piezo, hall
        s2 = self.esp._parse_line("1050.0, 130.0, 2525.0")
        self.assertIsNotNone(s2)
        self.assertEqual(s2["raw_piezo_mv"], 130.0)
        self.assertEqual(s2["raw_hall_mv"], 2525.0)

    def test_parser_single_hall_value(self):
        s = self.esp._parse_line("HALL: 2510.8")
        self.assertIsNotNone(s)
        self.assertEqual(s["raw_hall_mv"], 2510.8)

    def test_simulator_generation(self):
        samples = []
        self.sim.set_sample_callback(lambda s: samples.append(s))
        self.sim.connect(simulate_hall=True, simulate_piezo=True, hall_rate_hz=50, piezo_rate_hz=100)
        self.sim.start_stream()
        time.sleep(0.15)
        self.sim.stop_stream()
        self.sim.disconnect()

        self.assertGreater(len(samples), 0)
        first = samples[0]
        self.assertTrue(first.get("is_simulated"))

    def test_ni_daq_resilience(self):
        # Must not crash when driver is missing or unsupported
        ni = NI6009PiezoSource()
        status = ni.get_status()
        self.assertIn("driver_available", status)
        # Attempting to connect without driver should return False and error message
        res = ni.connect(device_name="Dev1", channel_name="ai0")
        if not ni.driver_available:
            self.assertFalse(res)
            self.assertIsNotNone(ni.error_message)

if __name__ == "__main__":
    unittest.main()

