"""
GÖK SENSORLAB - Base Acquisition Source Interface
Standard interface for hardware connectors (ESP32 Serial, NI-DAQmx) and simulators.
"""

from abc import ABC, abstractmethod
from typing import Callable, Optional, Dict, Any

class BaseAcquisitionSource(ABC):
    """Abstract Base Class for Data Acquisition Sources"""

    def __init__(self, name: str):
        self.name = name
        self.is_connected: bool = False
        self.is_streaming: bool = False
        self.is_simulation: bool = False
        self._sample_callback: Optional[Callable[[Dict[str, Any]], None]] = None

    def set_sample_callback(self, callback: Callable[[Dict[str, Any]], None]):
        """Sets callback function invoked whenever new sample(s) are ready."""
        self._sample_callback = callback

    @abstractmethod
    def connect(self, **kwargs) -> bool:
        """Establishes connection to the physical or virtual device."""
        pass

    @abstractmethod
    def disconnect(self) -> bool:
        """Safely terminates connection and releases device resources."""
        pass

    @abstractmethod
    def start_stream(self) -> bool:
        """Starts asynchronous continuous acquisition thread/task."""
        pass

    @abstractmethod
    def stop_stream(self) -> bool:
        """Stops continuous acquisition."""
        pass

    @abstractmethod
    def get_status(self) -> Dict[str, Any]:
        """Returns structured health, connection and telemetry diagnostics."""
        pass

