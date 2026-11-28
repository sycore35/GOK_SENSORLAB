"""
GÖK SENSORLAB - Hardware Simulator (DEMO Mode)
Generates physics-based synthetic signals for testing when physical ESP32 or NI-6009 hardware is disconnected.
All output samples are unambiguously tagged with `is_simulated = True`.
"""

import time
import math
import random
import logging
import threading
from typing import Optional, Dict, Any

from backend.acquisition.base import BaseAcquisitionSource

logger = logging.getLogger("gok_sensorlab.simulator")

class HardwareSimulator(BaseAcquisitionSource):
    """
    Simulates both DRV5055Z1 Hall probe and Piezoelectric transducer.
    Allows independent or combined testing of GUI, signal processing, and CSV logging.
    """

    def __init__(self):
        super().__init__(name="HARDWARE_SIMULATOR")
        self.is_simulation = True
        self.simulate_hall: bool = True
        self.simulate_piezo: bool = True

        self.hall_rate_hz: int = 100       # Typical ADS1115 sample rate for dashboard
        self.piezo_rate_hz: int = 1000     # Typical NI USB-6009 rate
        
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        # Physical simulation variables
        self._start_time: float = 0.0
        self._sample_index: int = 0
        self._hall_sample_index: int = 0
        self._piezo_sample_index: int = 0

        # Physical parameters
        self.ambient_b_gauss: float = 0.5  # Earth's ambient magnetic field (~0.5 Gauss)
        self.magnet_amplitude_g: float = 0.0  # Dynamic perturbation (e.g. approaching magnet)
        self.piezo_impulse_v: float = 0.0
        self.piezo_impulse_decay: float = 0.95

        # Telemetry
        self.hall_sps: float = 0.0
        self.piezo_sps: float = 0.0
        self._hall_counter: int = 0
        self._piezo_counter: int = 0
        self._last_calc_time: float = time.time()

    def connect(self, simulate_hall: bool = True, simulate_piezo: bool = True,
                hall_rate_hz: int = 100, piezo_rate_hz: int = 1000) -> bool:
        """Enables the simulation engine."""
        self.simulate_hall = simulate_hall
        self.simulate_piezo = simulate_piezo
        self.hall_rate_hz = hall_rate_hz
        self.piezo_rate_hz = piezo_rate_hz
        self.is_connected = True
        logger.info("Simulator initialized (Hall: %s @ %dHz, Piezo: %s @ %dHz)",
                    self.simulate_hall, self.hall_rate_hz, self.simulate_piezo, self.piezo_rate_hz)
        return True

    def disconnect(self) -> bool:
        """Stops and resets simulator."""
        self.stop_stream()
        self.is_connected = False
        return True

    def start_stream(self) -> bool:
        """Starts worker thread generating data streams."""
        if self.is_streaming:
            return True
        self._stop_event.clear()
        self._start_time = time.time()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        self.is_streaming = True
        logger.info("Simulator continuous stream started.")
        return True

    def stop_stream(self) -> bool:
        """Stops stream."""
        if not self.is_streaming:
            return True
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self.is_streaming = False
        logger.info("Simulator stream stopped.")
        return True

    def trigger_mechanical_shock(self, peak_volts: float = 4.5):
        """Simulates an impact on the piezoelectric sensor."""
        self.piezo_impulse_v = peak_volts
        logger.info("Simulated piezo shock triggered: %.2f V", peak_volts)

    def trigger_magnetic_pulse(self, amplitude_gauss: float = 25.0):
        """Simulates a magnet brought near the DRV5055Z1 sensor."""
        self.magnet_amplitude_g = amplitude_gauss
        logger.info("Simulated magnetic pulse triggered: %.2f Gauss", amplitude_gauss)

    def _worker(self):
        """Continuous simulation loop emitting samples at required rates."""
        hall_dt = 1.0 / self.hall_rate_hz
        piezo_dt = 1.0 / self.piezo_rate_hz
        
        last_hall_time = time.time()
        last_piezo_time = time.time()

        while not self._stop_event.is_set():
            now = time.time()
            t_elapsed = now - self._start_time

            # 1. Hall Stream Step
            if self.simulate_hall and (now - last_hall_time >= hall_dt):
                last_hall_time = now
                self._hall_sample_index += 1
                self._hall_counter += 1

                # Physical simulation of DRV5055Z1 @ 5.0V supply:
                # Quiescent Vzero = 2500 mV
                # Sensitivity = 10 mV/Gauss
                # Slow sinusoidal magnetic variation (e.g. rotating magnetic dipole at 0.5 Hz)
                # + 50 Hz mains electromagnetic interference
                # + random thermal sensor noise
                slow_field = 12.0 * math.sin(2 * math.pi * 0.5 * t_elapsed)
                mains_hum = 0.4 * math.sin(2 * math.pi * 50.0 * t_elapsed)
                noise = random.gauss(0, 0.15)
                
                # Decay magnet pulse if any
                if abs(self.magnet_amplitude_g) > 0.05:
                    current_field = self.ambient_b_gauss + slow_field + mains_hum + self.magnet_amplitude_g + noise
                    self.magnet_amplitude_g *= 0.98
                else:
                    current_field = self.ambient_b_gauss + slow_field + mains_hum + noise

                # Transfer equation: Vout = 2500 mV + (B_gauss * 10 mV/Gauss)
                raw_hall_mv = 2500.0 + (current_field * 10.0)

                sample = {
                    "source": "SIMULATOR",
                    "is_simulated": True,
                    "channel": "hall_drv5055_sim",
                    "timestamp": now,
                    "elapsed_time_s": t_elapsed,
                    "raw_hall_mv": raw_hall_mv,
                    "sample_index": self._hall_sample_index
                }

                if self._sample_callback:
                    self._sample_callback(sample)

            # 2. Piezo Stream Step
            if self.simulate_piezo and (now - last_piezo_time >= piezo_dt):
                last_piezo_time = now
                self._piezo_sample_index += 1
                self._piezo_counter += 1

                # Physical simulation of Piezo disc:
                # Resonant vibration at ~120 Hz + 50 Hz acoustic hum + mechanical broadband noise
                vibe_120hz = 0.35 * math.sin(2 * math.pi * 120.0 * t_elapsed)
                vibe_240hz = 0.12 * math.sin(2 * math.pi * 240.0 * t_elapsed)
                mains_leak = 0.05 * math.sin(2 * math.pi * 50.0 * t_elapsed)
                noise = random.gauss(0, 0.02)

                # Damped shock oscillation
                shock_val = 0.0
                if abs(self.piezo_impulse_v) > 0.005:
                    shock_val = self.piezo_impulse_v * math.sin(2 * math.pi * 180.0 * t_elapsed)
                    self.piezo_impulse_v *= self.piezo_impulse_decay

                raw_voltage_v = vibe_120hz + vibe_240hz + mains_leak + shock_val + noise

                sample = {
                    "source": "SIMULATOR",
                    "is_simulated": True,
                    "channel": "piezo_ni6009_sim",
                    "timestamp": now,
                    "elapsed_time_s": t_elapsed,
                    "raw_voltage_v": raw_voltage_v,
                    "sample_index": self._piezo_sample_index
                }

                if self._sample_callback:
                    self._sample_callback(sample)

            # Update SPS calculations every 1 second
            if now - self._last_calc_time >= 1.0:
                dt_calc = now - self._last_calc_time
                self.hall_sps = round(self._hall_counter / dt_calc, 1)
                self.piezo_sps = round(self._piezo_counter / dt_calc, 1)
                self._hall_counter = 0
                self._piezo_counter = 0
                self._last_calc_time = now

            # Sleep tiny interval to prevent CPU starvation
            time.sleep(0.0005)

    def get_status(self) -> Dict[str, Any]:
        """Telemetry diagnostics."""
        return {
            "name": self.name,
            "connected": self.is_connected,
            "streaming": self.is_streaming,
            "is_simulation": True,
            "simulate_hall": self.simulate_hall,
            "simulate_piezo": self.simulate_piezo,
            "hall_sps": self.hall_sps,
            "piezo_sps": self.piezo_sps,
            "hall_samples": self._hall_sample_index,
            "piezo_samples": self._piezo_sample_index
        }

