"""
GÖK SENSORLAB - System and Hardware Discovery Utilities
Scans serial ports, checks NI DAQ driver readiness, queries host system specs.
"""

import sys
import platform
from typing import Dict, Any, List

import serial.tools.list_ports

def get_serial_ports() -> List[Dict[str, str]]:
    """Returns detected serial COM / tty ports with descriptions."""
    ports = []
    for p in serial.tools.list_ports.comports():
        ports.append({
            "device": p.device,
            "name": p.name or p.device,
            "description": p.description or "Seri Aygıt",
            "hwid": p.hwid or "N/A"
        })
    return ports

def get_ni_daq_status() -> Dict[str, Any]:
    """Inspects NI-DAQmx Python package and C-runtime driver availability."""
    result = {
        "installed": False,
        "driver_version": None,
        "supported_platform": sys.platform in ["win32", "linux"],
        "platform_name": sys.platform,
        "devices": [],
        "message": ""
    }

    try:
        import nidaqmx
        import nidaqmx.system
        try:
            system = nidaqmx.system.System.local()
            result["installed"] = True
            result["driver_version"] = str(system.driver_version)
            devices = []
            for dev in system.devices:
                ai_chans = [ch.name for ch in dev.ai_physical_chans]
                devices.append({
                    "name": dev.name,
                    "product_type": dev.product_type,
                    "is_simulated": dev.is_simulated,
                    "channels": ai_chans
                })
            result["devices"] = devices
            result["message"] = f"NI-DAQmx sürücüsü devrede ({len(devices)} cihaz bulundu)."
        except Exception as e:
            err_name = type(e).__name__
            if "DaqNotSupportedError" in err_name or "darwin" in str(e).lower():
                result["message"] = "NI-DAQmx bu işletim sisteminde (macOS/Darwin) desteklenmiyor. NI USB-6009 için Windows veya Linux x86_64 gereklidir."
            elif "DaqNotFoundError" in err_name:
                result["message"] = "NI-DAQmx C sürücüsü (nicaiu.dll) bulunamadı. Lütfen National Instruments DAQmx sürücüsünü kurun."
            else:
                result["message"] = f"NI-DAQmx sürücü erişim hatası: {str(e)}"
    except ImportError:
        result["message"] = "nidaqmx Python kütüphanesi kurulu değil."

    return result

def get_system_summary() -> Dict[str, Any]:
    """Provides platform, OS version and Python runtime details."""
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "python_version": platform.python_version(),
        "architecture": platform.machine()
    }

