"""
GÖK SENSORLAB - Storage Unit Tests
Tests asynchronous CSV writes, session folder structure, metadata JSON, and recovery.
"""

import os
import time
import json
import shutil
import unittest
from pathlib import Path

from backend.storage.csv_writer import AsyncCSVWriter
from backend.storage.session_manager import SessionManager, HALL_CSV_HEADERS, PIEZO_CSV_HEADERS
from backend.config import PROJECT_ROOT

TEST_TMP_DIR = PROJECT_ROOT / "tests" / "tmp_data"

class TestStorage(unittest.TestCase):

    def setUp(self):
        if TEST_TMP_DIR.exists():
            shutil.rmtree(TEST_TMP_DIR)
        TEST_TMP_DIR.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        if TEST_TMP_DIR.exists():
            shutil.rmtree(TEST_TMP_DIR)

    def test_async_csv_writer(self):
        csv_path = TEST_TMP_DIR / "test_output.csv"
        writer = AsyncCSVWriter(csv_path, ["t", "val1", "val2"])
        writer.start()

        for i in range(100):
            writer.write_row([time.time(), i, i * 2.5])

        writer.stop()

        self.assertTrue(csv_path.exists())
        with open(csv_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        
        # Header + 100 rows = 101 lines
        self.assertEqual(len(lines), 101)
        self.assertEqual(lines[0].strip(), "t,val1,val2")

    def test_session_manager_lifecycle(self):
        sm = SessionManager()
        # Start
        res = sm.start_session("unit_test_run")
        self.assertTrue(res["success"])
        self.assertTrue(sm.is_recording)
        session_dir = sm.current_session_dir
        self.assertTrue(session_dir.exists())

        # Record samples
        for i in range(10):
            sm.record_hall_sample({
                "timestamp": time.time(),
                "source": "sim",
                "raw_voltage_mv": 2510.0 + i,
                "calibrated_b_gauss": 1.0 + i * 0.1,
                "calibrated_b_mt": 0.1 + i * 0.01,
                "zero_offset_mv": 2500.0,
                "sensitivity_mv_per_gauss": 10.0
            })
            sm.record_piezo_sample({
                "timestamp": time.time(),
                "source": "sim",
                "raw_voltage_v": 0.123 + i * 0.01
            })

        # Stop
        stop_res = sm.stop_session()
        self.assertTrue(stop_res["success"])
        self.assertFalse(sm.is_recording)

        # Verify generated files
        hall_csv = session_dir / "hall_data.csv"
        piezo_csv = session_dir / "piezo_data.csv"
        meta_json = session_dir / "session_metadata.json"
        log_txt = session_dir / "measurement_log.txt"

        self.assertTrue(hall_csv.exists())
        self.assertTrue(piezo_csv.exists())
        self.assertTrue(meta_json.exists())
        self.assertTrue(log_txt.exists())

        with open(meta_json, "r", encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["hall_samples_count"], 10)
        self.assertEqual(meta["piezo_samples_count"], 10)

if __name__ == "__main__":
    unittest.main()

