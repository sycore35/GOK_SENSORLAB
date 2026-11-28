"""
GÖK SENSORLAB - Configuration & Constants
Defines default hardware parameters, calibration defaults, communication settings, and file paths.
"""

from pathlib import Path
from pydantic import BaseModel, Field

# Base Directory Resolution
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
MEASUREMENTS_DIR = DATA_DIR / "measurements"
CALIBRATION_DIR = DATA_DIR / "calibration"
LOGS_DIR = PROJECT_ROOT / "logs"

# Ensure runtime directories exist
DATA_DIR.mkdir(exist_ok=True)
MEASUREMENTS_DIR.mkdir(exist_ok=True)
CALIBRATION_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

class ServerConfig(BaseModel):
    """FastAPI & WebSocket Server Configuration"""
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "info"
    ws_broadcast_interval_ms: int = 33  # ~30 FPS broadcast throttle for WebSockets to protect browser UI

class HallHardwareConfig(BaseModel):
    """
    Texas Instruments DRV5055Z1 + ADS1115 Configuration
    Referenced to DATA_LOGGER_SEMA.jpg schematic
    """
    sensor_model: str = "DRV5055Z1"
    adc_model: str = "ADS1115"
    supply_voltage_v: float = Field(default=5.0, description="Nominal supply voltage (5.0V or 3.3V)")
    # At 5.0V supply: nominal sensitivity is 100.0 mV/mT (10.0 mV/Gauss), quiescent Vq = 2.50V (2500 mV)
    # At 3.3V supply: nominal sensitivity is 60.0 mV/mT (6.0 mV/Gauss), quiescent Vq = 1.65V (1650 mV)
    sensitivity_mv_per_mt: float = Field(default=100.0, description="mV per milliTesla")
    sensitivity_mv_per_gauss: float = Field(default=10.0, description="mV per Gauss")
    zero_offset_mv: float = Field(default=2500.0, description="Quiescent zero voltage (mV)")
    differential_gain: float = Field(default=1.0, description="Circuit gain factor")
    ads1115_pga_range_mv: float = Field(default=1024.0, description="PGA ±1.024V differential")
    max_ads1115_sps: int = 860
    
    # Serial Port Settings
    default_port: str = ""
    baud_rate: int = 115200
    supported_baud_rates: list[int] = [9600, 19200, 38400, 57600, 115200, 460800, 921600]
    timeout_s: float = 1.0

class PiezoHardwareConfig(BaseModel):
    """
    National Instruments NI USB-6009 DAQ Configuration
    Piezoelectric dynamic signal measurement
    """
    daq_device_name: str = "Dev1"
    default_channel: str = "ai0"
    terminal_config: str = "Differential"  # Differential or RSE
    voltage_range_min_v: float = -10.0
    voltage_range_max_v: float = 10.0
    supported_voltage_ranges: list[float] = [1.0, 2.0, 5.0, 10.0]
    sample_rate_hz: int = 1000
    supported_sample_rates: list[int] = [100, 500, 1000, 2000, 5000, 10000]
    samples_per_read: int = 100

class HelmholtzConfig(BaseModel):
    """
    Helmholtz Coil Calibration Parameters:
    B = (4/5)^(3/2) * mu0 * N * I / R
    """
    coil_radius_mm: float = Field(default=100.0, description="Radius R of Helmholtz coil in mm")
    turns_count_n: int = Field(default=200, description="Number of turns per coil N")
    current_amps_i: float = Field(default=2.78, description="Current I in Amperes")
    mu0: float = 1.25663706212e-6  # Vacuum permeability in T*m/A

# Instantiate global defaults
server_config = ServerConfig()
hall_config = HallHardwareConfig()
piezo_config = PiezoHardwareConfig()
helmholtz_config = HelmholtzConfig()

