"""
GÖK SENSORLAB - ESP32 Serial Communication Engine
Connects to ESP32 DevKit V4 reading Hall Effect (DRV5055Z1 via ADS1115 / ADC).
Robust thread-safe reader with UniversalSensorParser supporting 5 serial formats.
"""

import time
import json
import logging
import threading
from typing import Optional, Dict, Any, List

import serial
import serial.tools.list_ports

from backend.acquisition.base import BaseAcquisitionSource

logger = logging.getLogger("gok_sensorlab.esp32_hall")

class ESP32HallSource(BaseAcquisitionSource):
    """Acquisition source for ESP32 Hall Effect probe and serial data logger."""

    def __init__(self):
        super().__init__(name="ESP32_HallProbe")
        self.port: Optional[str] = None
        self.baud_rate: int = 115200
        self.timeout_s: float = 1.0
        self._serial_conn: Optional[serial.Serial] = None
        
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # Telemetry & Diagnostics
        self.total_packets_received: int = 0
        self.total_bytes_read: int = 0
        self.corrupted_packets: int = 0
        self.last_raw_line: str = ""
        self.last_packet_timestamp: float = 0.0
        self.instantaneous_sps: float = 0.0
        self._rate_counter: int = 0
        self._rate_last_calc_time: float = time.time()
        self.error_message: Optional[str] = None

    @staticmethod
    def list_available_ports() -> List[Dict[str, str]]:
        """Scans the operating system for physical USB-Serial COM / tty ports."""
        found_ports = []
        for port in serial.tools.list_ports.comports():
            found_ports.append({
                "port": port.device,
                "description": port.description or "Unknown Serial Device",
                "hardware_id": port.hwid or "N/A"
            })
        return found_ports

    def connect(self, port: str = "", baud_rate: int = 115200, timeout: float = 1.0) -> bool:
        """Opens the serial connection to ESP32."""
        self.port = port
        self.baud_rate = baud_rate
        self.timeout_s = timeout
        self.error_message = None

        if not self.port:
            self.error_message = "Port belirtilmedi. Lütfen kullanılabilir bir COM/tty portu seçin."
            logger.error(self.error_message)
            return False

        try:
            logger.info("Opening serial port %s @ %d baud...", self.port, self.baud_rate)
            self._serial_conn = serial.Serial(
                port=self.port,
                baudrate=self.baud_rate,
                timeout=self.timeout_s,
                write_timeout=1.0
            )
            # Flush existing hardware buffer noise
            self._serial_conn.reset_input_buffer()
            self.is_connected = True
            logger.info("Serial connection established successfully on %s", self.port)
            return True
        except serial.SerialException as e:
            self.error_message = f"Seri port açılamadı ({self.port}): {str(e)}"
            logger.error(self.error_message)
            self._serial_conn = None
            self.is_connected = False
            return False
        except Exception as e:
            self.error_message = f"Beklenmeyen seri bağlantı hatası: {str(e)}"
            logger.exception(self.error_message)
            self._serial_conn = None
            self.is_connected = False
            return False

    def disconnect(self) -> bool:
        """Safely stops acquisition and closes the serial port."""
        self.stop_stream()
        if self._serial_conn and self._serial_conn.is_open:
            try:
                self._serial_conn.close()
                logger.info("Serial port %s closed.", self.port)
            except Exception as e:
                logger.warning("Error while closing serial port: %s", e)
        self._serial_conn = None
        self.is_connected = False
        return True

    def start_stream(self) -> bool:
        """Starts background reader thread."""
        if not self.is_connected or not self._serial_conn:
            self.error_message = "Cihaza bağlı değilken veri akışı başlatılamaz."
            logger.error(self.error_message)
            return False

        if self.is_streaming:
            return True

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._acquisition_worker, daemon=True)
        self._thread.start()
        self.is_streaming = True
        logger.info("ESP32 acquisition thread started.")
        return True

    def stop_stream(self) -> bool:
        """Halts the background worker."""
        if not self.is_streaming:
            return True

        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self.is_streaming = False
        logger.info("ESP32 acquisition thread stopped.")
        return True

    def _acquisition_worker(self):
        """Continuously reads lines from serial port and parses packets."""
        while not self._stop_event.is_set():
            if not self._serial_conn or not self._serial_conn.is_open:
                self.error_message = "Seri bağlantı koptu."
                logger.error(self.error_message)
                self.is_connected = False
                self.is_streaming = False
                break

            try:
                raw_bytes = self._serial_conn.readline()
                if not raw_bytes:
                    continue  # Timeout, continue waiting

                self.total_bytes_read += len(raw_bytes)
                line = raw_bytes.decode("utf-8", errors="replace").strip()
                if not line:
                    continue

                self.last_raw_line = line
                sample = self._parse_line(line)
                if sample:
                    self.total_packets_received += 1
                    self.last_packet_timestamp = time.time()
                    self._update_sps()

                    if self._sample_callback:
                        self._sample_callback(sample)
                else:
                    self.corrupted_packets += 1

            except serial.SerialException as e:
                self.error_message = f"Seri haberleşme hatası: {str(e)}"
                logger.error(self.error_message)
                self.is_connected = False
                self.is_streaming = False
                break
            except Exception as e:
                self.corrupted_packets += 1
                logger.debug("Parse error on line '%s': %s", self.last_raw_line, e)

    def _update_sps(self):
        """Computes instantaneous SPS (samples per second)."""
        self._rate_counter += 1
        now = time.time()
        elapsed = now - self._rate_last_calc_time
        if elapsed >= 1.0:
            self.instantaneous_sps = round(self._rate_counter / elapsed, 1)
            self._rate_counter = 0
            self._rate_last_calc_time = now

    def _parse_line(self, line: str) -> Optional[Dict[str, Any]]:
        """
        Universal Sensor Parser
        Recognizes:
        1. JSON: {"hall": 2510.5, "piezo": ...}
        2. S2 Frame: S2,seq,ts_us,piezo_raw,hall_raw
        3. S Frame: S,seq,ts_us,adc,piezo_raw,hall_raw
        4. Timed CSV: ts_ms, piezo, hall
        5. Simple CSV: piezo, hall
        6. Single Float / Keyed Hall: "2504.2" or "H:2504.2"
        """
        now = time.time()

        # Format 1: JSON
        if line.startswith("{") and line.endswith("}"):
            try:
                data = json.loads(line)
                hall_val = data.get("hall") or data.get("h") or data.get("gauss") or data.get("b")
                piezo_val = data.get("piezo") or data.get("p") or data.get("v")
                return {
                    "source": "esp32",
                    "timestamp": now,
                    "channel": "hall_drv5055",
                    "raw_hall_mv": float(hall_val) if hall_val is not None else 0.0,
                    "raw_piezo_mv": float(piezo_val) if piezo_val is not None else None,
                    "device_seq": data.get("seq", self.total_packets_received),
                    "device_ts_us": data.get("ts_us", 0),
                    "raw_line": line
                }
            except Exception:
                return None

        # Format 2 & 3: Frame format (S2,seq,... or S,seq,...)
        if line.startswith("S2,") or line.startswith("S,"):
            parts = [p.strip() for p in line.split(",")]
            try:
                if parts[0] == "S2" and len(parts) >= 5:
                    seq = int(parts[1])
                    ts_us = int(parts[2])
                    piezo_raw = float(parts[3])
                    hall_raw = float(parts[4])
                    return {
                        "source": "esp32",
                        "timestamp": now,
                        "channel": "hall_drv5055",
                        "raw_hall_mv": hall_raw,
                        "raw_piezo_mv": piezo_raw,
                        "device_seq": seq,
                        "device_ts_us": ts_us,
                        "raw_line": line
                    }
                elif parts[0] == "S" and len(parts) >= 6:
                    seq = int(parts[1])
                    ts_us = int(parts[2])
                    # adc_raw = parts[3]
                    piezo_raw = float(parts[4])
                    hall_raw = float(parts[5])
                    return {
                        "source": "esp32",
                        "timestamp": now,
                        "channel": "hall_drv5055",
                        "raw_hall_mv": hall_raw,
                        "raw_piezo_mv": piezo_raw,
                        "device_seq": seq,
                        "device_ts_us": ts_us,
                        "raw_line": line
                    }
            except (ValueError, IndexError):
                return None

        # Format 4 & 5: Comma-separated values
        if "," in line:
            parts = [p.strip() for p in line.split(",")]
            try:
                floats = [float(p) for p in parts if p]
                if len(floats) == 2:
                    # piezo, hall
                    return {
                        "source": "esp32",
                        "timestamp": now,
                        "channel": "hall_drv5055",
                        "raw_piezo_mv": floats[0],
                        "raw_hall_mv": floats[1],
                        "device_seq": self.total_packets_received,
                        "device_ts_us": 0,
                        "raw_line": line
                    }
                elif len(floats) == 3:
                    # ts_ms, piezo, hall
                    return {
                        "source": "esp32",
                        "timestamp": now,
                        "channel": "hall_drv5055",
                        "device_ts_ms": floats[0],
                        "raw_piezo_mv": floats[1],
                        "raw_hall_mv": floats[2],
                        "device_seq": self.total_packets_received,
                        "device_ts_us": int(floats[0] * 1000),
                        "raw_line": line
                    }
            except ValueError:
                return None

        # Format 6: Keyed or Single Value (e.g. H:2504.2 or 2504.2)
        clean_str = line.upper().replace("HALL:", "").replace("H:", "").replace("B:", "").strip()
        try:
            val = float(clean_str)
            return {
                "source": "esp32",
                "timestamp": now,
                "channel": "hall_drv5055",
                "raw_hall_mv": val,
                "raw_piezo_mv": None,
                "device_seq": self.total_packets_received,
                "device_ts_us": 0,
                "raw_line": line
            }
        except ValueError:
            return None

    def get_status(self) -> Dict[str, Any]:
        """Provides status dict for UI and health-checks."""
        return {
            "name": self.name,
            "connected": self.is_connected,
            "streaming": self.is_streaming,
            "is_simulation": False,
            "port": self.port,
            "baud_rate": self.baud_rate,
            "total_packets": self.total_packets_received,
            "total_bytes": self.total_bytes_read,
            "corrupted_packets": self.corrupted_packets,
            "instantaneous_sps": self.instantaneous_sps,
            "last_raw_line": self.last_raw_line,
            "error_message": self.error_message
        }

