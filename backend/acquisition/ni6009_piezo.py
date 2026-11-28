"""
GÖK SENSORLAB - NI USB-6009 DAQ Piezoelectric Acquisition Engine
Communicates with National Instruments USB-6009 DAQ using the official nidaqmx driver.
Includes strict driver verification, dynamic device/channel discovery, and resilient error recovery.
"""

import time
import logging
import threading
from typing import Optional, Dict, Any, List

from backend.acquisition.base import BaseAcquisitionSource

logger = logging.getLogger("gok_sensorlab.ni6009_piezo")

class NI6009PiezoSource(BaseAcquisitionSource):
    """
    Acquisition engine for Piezoelectric Sensor via NI USB-6009 DAQ.
    Uses nidaqmx driver to configure analog input tasks.
    """

    def __init__(self):
        super().__init__(name="NI_USB6009_Piezo")
        self.device_name: str = "Dev1"
        self.channel_name: str = "ai0"
        self.terminal_config: str = "Differential"  # Differential or RSE
        self.min_val_v: float = -10.0
        self.max_val_v: float = 10.0
        self.sample_rate_hz: int = 1000
        self.samples_per_read: int = 100

        self._task = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        # Telemetry
        self.total_samples_acquired: int = 0
        self.instantaneous_sps: float = 0.0
        self._rate_counter: int = 0
        self._rate_last_calc_time: float = time.time()
        self.error_message: Optional[str] = None
        
        # Driver Status Check
        self.driver_available: bool = False
        self.driver_version: str = "Bilinmiyor"
        self.driver_error_reason: Optional[str] = None
        self._check_nidaqmx_driver()

    def _check_nidaqmx_driver(self):
        """Validates if nidaqmx Python package and NI-DAQmx C driver are available."""
        try:
            import nidaqmx
            import nidaqmx.system
            try:
                system = nidaqmx.system.System.local()
                self.driver_version = str(system.driver_version)
                self.driver_available = True
                self.driver_error_reason = None
                logger.info("NI-DAQmx driver verified. Version: %s", self.driver_version)
            except Exception as e:
                self.driver_available = False
                err_type = type(e).__name__
                if "DaqNotSupportedError" in err_type or "darwin" in str(e).lower():
                    self.driver_error_reason = "NI-DAQmx sürücüsü mevcut işletim sisteminde (macOS/Darwin) desteklenmiyor. NI-DAQmx Windows veya Linux x86_64 gerektirir."
                elif "DaqNotFoundError" in err_type:
                    self.driver_error_reason = "NI-DAQmx C sürücü kütüphanesi (nicaiu.dll) sistemde bulunamadı. Lütfen NI-DAQmx Runtime kurun."
                else:
                    self.driver_error_reason = f"NI-DAQmx sürücü hatası: {str(e)}"
                logger.warning("NI-DAQmx driver check notice: %s", self.driver_error_reason)
        except ImportError:
            self.driver_available = False
            self.driver_error_reason = "nidaqmx Python kütüphanesi kurulu değil."
            logger.warning(self.driver_error_reason)

    @staticmethod
    def list_available_devices() -> Dict[str, Any]:
        """
        Discovers all physical NI DAQ devices connected and their AI physical channels.
        Returns empty lists safely if driver is not present.
        """
        try:
            import nidaqmx
            import nidaqmx.system
            system = nidaqmx.system.System.local()
            devices = []
            for dev in system.devices:
                channels = [ch.name for ch in dev.ai_physical_chans]
                devices.append({
                    "name": dev.name,
                    "product_type": dev.product_type,
                    "is_simulated": dev.is_simulated,
                    "ai_channels": channels
                })
            return {
                "driver_ok": True,
                "driver_version": str(system.driver_version),
                "devices": devices,
                "error": None
            }
        except Exception as e:
            return {
                "driver_ok": False,
                "driver_version": None,
                "devices": [],
                "error": str(e)
            }

    def connect(self, device_name: str = "Dev1", channel_name: str = "ai0",
                terminal_config: str = "Differential", voltage_range: float = 10.0,
                sample_rate_hz: int = 1000) -> bool:
        """Configures the NI-DAQmx task for the specified channel and parameters."""
        self.error_message = None
        self._check_nidaqmx_driver()

        if not self.driver_available:
            self.error_message = self.driver_error_reason or "NI-DAQmx sürücüsü kullanılamıyor."
            logger.error(self.error_message)
            self.is_connected = False
            return False

        self.device_name = device_name
        self.channel_name = channel_name
        self.terminal_config = terminal_config
        self.max_val_v = abs(voltage_range)
        self.min_val_v = -self.max_val_v
        self.sample_rate_hz = sample_rate_hz

        try:
            import nidaqmx
            from nidaqmx.constants import TerminalConfiguration, AcquisitionType

            physical_channel = f"{self.device_name}/{self.channel_name}"
            logger.info("Initializing NI DAQ task on %s (Range: ±%.1fV, Rate: %d Hz)...",
                        physical_channel, self.max_val_v, self.sample_rate_hz)

            term_cfg = (TerminalConfiguration.DIFF if self.terminal_config.lower() == "differential"
                        else TerminalConfiguration.RSE)

            # Test-create and verify task configuration
            test_task = nidaqmx.Task()
            test_task.ai_channels.add_ai_voltage_chan(
                physical_channel=physical_channel,
                name_to_assign_to_channel="",
                terminal_config=term_cfg,
                min_val=self.min_val_v,
                max_val=self.max_val_v
            )
            test_task.timing.cfg_samp_clk_timing(
                rate=float(self.sample_rate_hz),
                sample_mode=AcquisitionType.CONTINUOUS,
                samps_per_chan=self.samples_per_read * 10
            )
            test_task.close()

            self.is_connected = True
            logger.info("NI DAQ channel %s successfully verified and ready.", physical_channel)
            return True

        except Exception as e:
            self.error_message = f"NI USB-6009 bağlantı hatası: {str(e)}"
            logger.error(self.error_message)
            self.is_connected = False
            return False

    def disconnect(self) -> bool:
        """Safely stops task and frees hardware handle."""
        self.stop_stream()
        self.is_connected = False
        return True

    def start_stream(self) -> bool:
        """Starts continuous hardware acquisition in background thread."""
        if not self.is_connected:
            self.error_message = "NI DAQ cihazına bağlı değilken ölçüm başlatılamaz."
            logger.error(self.error_message)
            return False

        if self.is_streaming:
            return True

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._acquisition_worker, daemon=True)
        self._thread.start()
        self.is_streaming = True
        logger.info("NI DAQ acquisition thread started.")
        return True

    def stop_stream(self) -> bool:
        """Halts the hardware acquisition."""
        if not self.is_streaming:
            return True

        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self.is_streaming = False

        if self._task:
            try:
                self._task.stop()
                self._task.close()
            except Exception as e:
                logger.warning("Error while closing NI task: %s", e)
            self._task = None

        logger.info("NI DAQ acquisition thread stopped.")
        return True

    def _acquisition_worker(self):
        """Worker thread executing continuous NI-DAQmx reads."""
        try:
            import nidaqmx
            from nidaqmx.constants import TerminalConfiguration, AcquisitionType

            physical_channel = f"{self.device_name}/{self.channel_name}"
            term_cfg = (TerminalConfiguration.DIFF if self.terminal_config.lower() == "differential"
                        else TerminalConfiguration.RSE)

            self._task = nidaqmx.Task()
            self._task.ai_channels.add_ai_voltage_chan(
                physical_channel=physical_channel,
                terminal_config=term_cfg,
                min_val=self.min_val_v,
                max_val=self.max_val_v
            )
            self._task.timing.cfg_samp_clk_timing(
                rate=float(self.sample_rate_hz),
                sample_mode=AcquisitionType.CONTINUOUS,
                samps_per_chan=self.samples_per_read * 5
            )
            self._task.start()

            dt = 1.0 / self.sample_rate_hz

            while not self._stop_event.is_set():
                # Read block of samples
                voltages = self._task.read(number_of_samples_per_channel=self.samples_per_read, timeout=2.0)
                now = time.time()
                block_len = len(voltages)
                t_start = now - (block_len * dt)

                for i, v in enumerate(voltages):
                    sample_t = t_start + (i * dt)
                    self.total_samples_acquired += 1
                    self._update_sps()

                    if self._sample_callback:
                        self._sample_callback({
                            "source": "ni6009",
                            "timestamp": sample_t,
                            "channel": physical_channel,
                            "raw_voltage_v": float(v),
                            "sample_index": self.total_samples_acquired
                        })

        except Exception as e:
            self.error_message = f"NI-DAQmx donanım okuma hatası: {str(e)}"
            logger.error(self.error_message)
            self.is_connected = False
            self.is_streaming = False
        finally:
            if self._task:
                try:
                    self._task.close()
                except Exception:
                    pass
                self._task = None

    def _update_sps(self):
        """Tracks instantaneous sampling rate."""
        self._rate_counter += 1
        now = time.time()
        elapsed = now - self._rate_last_calc_time
        if elapsed >= 1.0:
            self.instantaneous_sps = round(self._rate_counter / elapsed, 1)
            self._rate_counter = 0
            self._rate_last_calc_time = now

    def get_status(self) -> Dict[str, Any]:
        """Provides status diagnostics."""
        return {
            "name": self.name,
            "connected": self.is_connected,
            "streaming": self.is_streaming,
            "is_simulation": False,
            "driver_available": self.driver_available,
            "driver_version": self.driver_version,
            "driver_error_reason": self.driver_error_reason,
            "device": self.device_name,
            "channel": self.channel_name,
            "terminal_config": self.terminal_config,
            "voltage_range": f"±{self.max_val_v}V",
            "sample_rate_hz": self.sample_rate_hz,
            "total_samples": self.total_samples_acquired,
            "instantaneous_sps": self.instantaneous_sps,
            "error_message": self.error_message
        }

