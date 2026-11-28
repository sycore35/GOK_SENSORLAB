"""
GÖK SENSORLAB - Measurement Session Manager
Orchestrates experiment recording sessions.
Creates dedicated session directories with independent CSV streams, JSON metadata, and execution logs.
"""

import json
import time
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List

from backend.config import MEASUREMENTS_DIR
from backend.storage.csv_writer import AsyncCSVWriter

logger = logging.getLogger("gok_sensorlab.session_manager")

HALL_CSV_HEADERS = [
    "timestamp",
    "elapsed_time_s",
    "sensor_type",
    "source_device",
    "channel",
    "sample_index",
    "raw_voltage_mv",
    "calibrated_b_gauss",
    "calibrated_b_mt",
    "zero_offset_mv",
    "sensitivity_mv_per_g",
    "sample_rate_hz",
    "data_quality",
    "session_id"
]

PIEZO_CSV_HEADERS = [
    "timestamp",
    "elapsed_time_s",
    "sensor_type",
    "source_device",
    "channel",
    "sample_index",
    "raw_voltage_v",
    "calibrated_value",
    "measurement_unit",
    "sample_rate_hz",
    "data_quality",
    "session_id"
]

class SessionManager:
    """Manages active recording session, directory structure, metadata and logs."""

    def __init__(self):
        self.is_recording: bool = False
        self.current_session_id: Optional[str] = None
        self.current_session_dir: Optional[Path] = None
        self.start_time: float = 0.0
        self.stop_time: Optional[float] = None

        self._hall_writer: Optional[AsyncCSVWriter] = None
        self._piezo_writer: Optional[AsyncCSVWriter] = None
        self._log_file: Optional[Path] = None

        # Statistics
        self.hall_samples_count: int = 0
        self.piezo_samples_count: int = 0

    def get_queue_stats(self) -> Dict[str, Any]:
        """Returns pending queue sizes and dropped samples for active writers."""
        return {
            "hall_queue_size": self._hall_writer.get_queue_size() if self._hall_writer else 0,
            "piezo_queue_size": self._piezo_writer.get_queue_size() if self._piezo_writer else 0,
            "hall_dropped": self._hall_writer.get_dropped_samples_count() if self._hall_writer else 0,
            "piezo_dropped": self._piezo_writer.get_dropped_samples_count() if self._piezo_writer else 0,
        }

    def start_session(self, session_name: str = "", metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Initiates a new recording session with a fresh directory."""
        if self.is_recording:
            return {"success": False, "error": "Zaten aktif bir kayıt oturumu devam ediyor."}

        timestamp_str = time.strftime("%Y-%m-%d_%H-%M-%S")
        suffix = f"_{session_name.strip()}" if session_name.strip() else ""
        self.current_session_id = f"GOK_SENSORLAB_{timestamp_str}{suffix}"
        self.current_session_dir = MEASUREMENTS_DIR / self.current_session_id
        self.current_session_dir.mkdir(parents=True, exist_ok=True)

        self.start_time = time.time()
        self.stop_time = None
        self.hall_samples_count = 0
        self.piezo_samples_count = 0

        # Initialize CSV Writers
        hall_path = self.current_session_dir / "hall_data.csv"
        piezo_path = self.current_session_dir / "piezo_data.csv"
        self._log_file = self.current_session_dir / "measurement_log.txt"

        self._hall_writer = AsyncCSVWriter(hall_path, HALL_CSV_HEADERS)
        self._piezo_writer = AsyncCSVWriter(piezo_path, PIEZO_CSV_HEADERS)

        self._hall_writer.start()
        self._piezo_writer.start()

        self._write_log(f"Session started: {self.current_session_id}")

        # Write Initial Metadata JSON
        initial_meta = {
            "session_id": self.current_session_id,
            "start_time_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.start_time)),
            "start_time_unix": self.start_time,
            "status": "RECORDING",
            "metadata": metadata or {}
        }
        self._save_metadata(initial_meta)

        self.is_recording = True
        logger.info("Session started: %s", self.current_session_id)
        return {
            "success": True,
            "session_id": self.current_session_id,
            "session_path": str(self.current_session_dir)
        }

    def record_hall_sample(self, sample: Dict[str, Any]):
        """Records a processed Hall effect sample."""
        if not self.is_recording or not self._hall_writer:
            return

        self.hall_samples_count += 1
        elapsed = sample.get("timestamp", time.time()) - self.start_time

        row = [
            f"{sample.get('timestamp', time.time()):.6f}",
            f"{elapsed:.4f}",
            "Hall_Effect_DRV5055Z1",
            sample.get("source", "esp32"),
            sample.get("channel", "hall_drv5055"),
            self.hall_samples_count,
            f"{sample.get('raw_voltage_mv', 0.0):.3f}",
            f"{sample.get('calibrated_b_gauss', 0.0):.3f}",
            f"{sample.get('calibrated_b_mt', 0.0):.4f}",
            f"{sample.get('zero_offset_mv', 2500.0):.2f}",
            f"{sample.get('sensitivity_mv_per_gauss', 10.0):.2f}",
            sample.get("sps", 0.0),
            "SIMULATED" if sample.get("is_simulated") else "VALID",
            self.current_session_id
        ]
        self._hall_writer.write_row(row)

    def record_piezo_sample(self, sample: Dict[str, Any]):
        """Records a processed Piezoelectric sample."""
        if not self.is_recording or not self._piezo_writer:
            return

        self.piezo_samples_count += 1
        elapsed = sample.get("timestamp", time.time()) - self.start_time

        row = [
            f"{sample.get('timestamp', time.time()):.6f}",
            f"{elapsed:.4f}",
            "Piezoelectric_Transducer",
            sample.get("source", "ni6009"),
            sample.get("channel", "ai0"),
            self.piezo_samples_count,
            f"{sample.get('raw_voltage_v', 0.0):.5f}",
            f"{sample.get('raw_voltage_v', 0.0):.5f}",
            "Volt",
            sample.get("sps", 0.0),
            "SIMULATED" if sample.get("is_simulated") else "VALID",
            self.current_session_id
        ]
        self._piezo_writer.write_row(row)

    def stop_session(self) -> Dict[str, Any]:
        """Finalizes and flushes active recording session."""
        if not self.is_recording:
            return {"success": False, "error": "Aktif bir kayıt oturumu bulunmuyor."}

        self.stop_time = time.time()
        duration_s = round(self.stop_time - self.start_time, 2)

        self._write_log(f"Session stopped. Duration: {duration_s}s. Hall samples: {self.hall_samples_count}, Piezo samples: {self.piezo_samples_count}")

        if self._hall_writer:
            self._hall_writer.stop()
            self._hall_writer = None

        if self._piezo_writer:
            self._piezo_writer.stop()
            self._piezo_writer = None

        # Finalize Metadata JSON
        final_meta = {
            "session_id": self.current_session_id,
            "start_time_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.start_time)),
            "stop_time_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.stop_time)),
            "duration_seconds": duration_s,
            "hall_samples_count": self.hall_samples_count,
            "piezo_samples_count": self.piezo_samples_count,
            "status": "COMPLETED",
            "files": {
                "hall_csv": "hall_data.csv",
                "piezo_csv": "piezo_data.csv",
                "log_file": "measurement_log.txt"
            }
        }
        self._save_metadata(final_meta)

        session_id = self.current_session_id
        session_path = str(self.current_session_dir)

        self.is_recording = False
        self.current_session_id = None
        self.current_session_dir = None

        logger.info("Session %s completed successfully.", session_id)
        return {
            "success": True,
            "session_id": session_id,
            "duration_seconds": duration_s,
            "hall_samples": self.hall_samples_count,
            "piezo_samples": self.piezo_samples_count,
            "session_path": session_path
        }

    def _write_log(self, message: str):
        """Appends entry to session execution log."""
        if self._log_file:
            timestamp = time.strftime("[%Y-%m-%d %H:%M:%S]")
            try:
                with open(self._log_file, "a", encoding="utf-8") as f:
                    f.write(f"{timestamp} {message}\n")
            except Exception as e:
                logger.warning("Failed to write to session log: %s", e)

    def _save_metadata(self, meta_dict: Dict[str, Any]):
        """Writes metadata json file."""
        if self.current_session_dir:
            meta_path = self.current_session_dir / "session_metadata.json"
            try:
                with open(meta_path, "w", encoding="utf-8") as f:
                    json.dump(meta_dict, f, indent=2, ensure_ascii=False)
            except Exception as e:
                logger.warning("Failed to write metadata: %s", e)

    @staticmethod
    def list_past_sessions() -> List[Dict[str, Any]]:
        """Returns summary of all recorded sessions stored in data/measurements."""
        sessions = []
        if not MEASUREMENTS_DIR.exists():
            return sessions

        for session_folder in sorted(MEASUREMENTS_DIR.iterdir(), reverse=True):
            if session_folder.is_dir() and (session_folder / "session_metadata.json").exists():
                try:
                    with open(session_folder / "session_metadata.json", "r", encoding="utf-8") as f:
                        meta = json.load(f)
                    sessions.append(meta)
                except Exception:
                    sessions.append({
                        "session_id": session_folder.name,
                        "status": "CORRUPTED_OR_INCOMPLETE"
                    })
        return sessions

