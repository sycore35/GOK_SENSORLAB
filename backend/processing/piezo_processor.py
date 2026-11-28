"""
GÖK SENSORLAB - Piezoelectric Signal Processing Engine
Processes dynamic AC voltage signals from piezoelectric sensor acquired via NI USB-6009.
Computes engineering metrics (V, Vpp, Vrms, Vmean, dominant frequency via FFT).
Does not fabricate uncalibrated mechanical units (force/acceleration).
"""

import math
import collections
from typing import Dict, Any, List, Optional
import numpy as np

class PiezoProcessor:
    """Computes voltage waveform statistics and spectral properties for Piezo signals."""

    def __init__(self, buffer_size: int = 1024):
        self.buffer_size = buffer_size
        self._voltage_buffer = collections.deque(maxlen=buffer_size)
        self._timestamp_buffer = collections.deque(maxlen=buffer_size)
        
        # Statistics
        self.last_voltage_v: float = 0.0
        self.v_min: float = 0.0
        self.v_max: float = 0.0
        self.v_pp: float = 0.0
        self.v_mean: float = 0.0
        self.v_rms: float = 0.0
        self.dominant_frequency_hz: Optional[float] = None
        self.estimated_sample_rate_hz: float = 0.0
        self.total_samples: int = 0

    def reset_stats(self):
        """Clears buffers and statistics."""
        self._voltage_buffer.clear()
        self._timestamp_buffer.clear()
        self.v_min = 0.0
        self.v_max = 0.0
        self.v_pp = 0.0
        self.v_mean = 0.0
        self.v_rms = 0.0
        self.dominant_frequency_hz = None
        self.total_samples = 0

    def process_sample(self, voltage_v: float, timestamp: float) -> Dict[str, Any]:
        """
        Adds sample to rolling buffer and updates running statistics.
        Calculates instantaneous metrics and periodic FFT spectral analysis.
        """
        self._voltage_buffer.append(voltage_v)
        self._timestamp_buffer.append(timestamp)
        self.total_samples += 1
        self.last_voltage_v = voltage_v

        # Update metrics when buffer has at least 10 samples
        buf_len = len(self._voltage_buffer)
        if buf_len >= 10:
            arr = np.array(self._voltage_buffer, dtype=np.float64)
            self.v_min = float(np.min(arr))
            self.v_max = float(np.max(arr))
            self.v_pp = float(self.v_max - self.v_min)
            self.v_mean = float(np.mean(arr))
            # True RMS of recent window
            self.v_rms = float(np.sqrt(np.mean(arr ** 2)))

            # Estimate sample rate from timestamps
            if len(self._timestamp_buffer) >= 2:
                dt_total = self._timestamp_buffer[-1] - self._timestamp_buffer[0]
                if dt_total > 0:
                    self.estimated_sample_rate_hz = round((len(self._timestamp_buffer) - 1) / dt_total, 1)

            # FFT analysis when buffer is populated (every 256 samples to minimize CPU overhead)
            if buf_len >= 256 and (self.total_samples % 64 == 0):
                self._compute_spectral_peak(arr)

        return {
            "instant_voltage_v": round(self.last_voltage_v, 4),
            "v_min": round(self.v_min, 4),
            "v_max": round(self.v_max, 4),
            "v_pp": round(self.v_pp, 4),
            "v_mean": round(self.v_mean, 4),
            "v_rms": round(self.v_rms, 4),
            "dominant_frequency_hz": round(self.dominant_frequency_hz, 1) if self.dominant_frequency_hz else None,
            "estimated_sample_rate_hz": self.estimated_sample_rate_hz
        }

    def _compute_spectral_peak(self, arr: np.ndarray):
        """Calculates FFT with Hanning window to extract dominant vibration frequency."""
        try:
            n = len(arr)
            # Remove DC offset before FFT to avoid 0Hz spike
            ac_signal = arr - np.mean(arr)
            window = np.hanning(n)
            windowed = ac_signal * window

            fft_vals = np.fft.rfft(windowed)
            fft_magnitude = np.abs(fft_vals)

            fs = self.estimated_sample_rate_hz if self.estimated_sample_rate_hz > 10 else 1000.0
            freqs = np.fft.rfftfreq(n, d=1.0 / fs)

            # Ignore bins very close to 0 Hz (under 5 Hz)
            valid_mask = freqs >= 5.0
            if np.any(valid_mask):
                valid_mags = fft_magnitude[valid_mask]
                valid_freqs = freqs[valid_mask]
                peak_idx = np.argmax(valid_mags)
                self.dominant_frequency_hz = float(valid_freqs[peak_idx])
            else:
                self.dominant_frequency_hz = None
        except Exception:
            self.dominant_frequency_hz = None

    def get_latest_spectrum(self, num_bins: int = 64) -> Dict[str, Any]:
        """Provides downsampled frequency spectrum for UI FFT visualization."""
        if len(self._voltage_buffer) < 128:
            return {"frequencies": [], "magnitudes": []}

        try:
            arr = np.array(self._voltage_buffer, dtype=np.float64)
            n = len(arr)
            ac_signal = arr - np.mean(arr)
            window = np.hanning(n)
            fft_vals = np.abs(np.fft.rfft(ac_signal * window))
            fs = self.estimated_sample_rate_hz if self.estimated_sample_rate_hz > 10 else 1000.0
            freqs = np.fft.rfftfreq(n, d=1.0 / fs)

            # Downsample to num_bins for efficient websocket transmission
            if len(freqs) > num_bins:
                indices = np.linspace(0, len(freqs) - 1, num_bins, dtype=int)
                freqs = freqs[indices]
                fft_vals = fft_vals[indices]

            return {
                "frequencies": [round(float(f), 1) for f in freqs],
                "magnitudes": [round(float(m), 4) for m in fft_vals]
            }
        except Exception:
            return {"frequencies": [], "magnitudes": []}

