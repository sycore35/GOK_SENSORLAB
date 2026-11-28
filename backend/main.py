"""
GÖK SENSORLAB - Main FastAPI Server & WebSocket Coordinator
Dual-channel industrial measurement engine for Hall Effect (DRV5055Z1) and Piezoelectric (NI USB-6009).
Serves high-performance WebSocket streams and industrial web dashboard.
"""

import sys
import time
import asyncio
import logging
from pathlib import Path
from typing import Dict, Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.config import PROJECT_ROOT, MEASUREMENTS_DIR, CALIBRATION_DIR, LOGS_DIR
from backend.acquisition.esp32_hall import ESP32HallSource
from backend.acquisition.ni6009_piezo import NI6009PiezoSource
from backend.acquisition.simulator import HardwareSimulator
from backend.processing.hall_processor import HallProcessor
from backend.processing.piezo_processor import PiezoProcessor
from backend.processing.calibration import HelmholtzCalibrator
from backend.processing.signal_analysis import SignalAnalyzer
from backend.storage.session_manager import SessionManager
from backend.lab import api as lab_api
from backend.utils.system_info import get_serial_ports, get_ni_daq_status, get_system_summary

# Configure Logging
log_file = LOGS_DIR / "gok_sensorlab.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(log_file, encoding="utf-8")
    ]
)
logger = logging.getLogger("gok_sensorlab.main")

app = FastAPI(title="GÖK SENSORLAB", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Instantiate Core System Components
hall_source = ESP32HallSource()
piezo_source = NI6009PiezoSource()
simulator = HardwareSimulator()

hall_processor = HallProcessor(supply_voltage=5.0, sensitivity_mv_per_mt=100.0, zero_offset_mv=2500.0)
piezo_processor = PiezoProcessor(buffer_size=1024)
calibrator = HelmholtzCalibrator(coil_radius_mm=100.0, turns_count_n=200)
session_manager = SessionManager()

app.include_router(lab_api.router)


@app.middleware("http")
async def _no_stale_assets(request, call_next):
    """Arayüz dosyaları her zaman güncel sürümden yüklensin (eski app.js önbellekten çalışmasın)."""
    resp = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith(("/js/", "/css/")) or path.endswith(".html"):
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
    return resp
from backend.suite import api as suite_api  # noqa: E402
app.include_router(suite_api.router)
from backend import rec_api  # noqa: E402
app.include_router(rec_api.router)
from backend import firmware_api  # noqa: E402
app.include_router(firmware_api.router)

# WebSocket Connection Manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_json(self, data: dict):
        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception:
                dead_connections.append(connection)
        for dc in dead_connections:
            self.disconnect(dc)

ws_manager = ConnectionManager()

# Global Thread-Safe Batches for WebSocket Broadcast
_ws_lock = asyncio.Lock() if sys.version_info >= (3, 11) else None
_pending_hall_samples = []
_pending_piezo_samples = []
_active_streaming: bool = False

def _on_hall_sample(sample: Dict[str, Any]):
    """Callback for raw Hall samples from ESP32 or Simulator."""
    global _pending_hall_samples
    raw_mv = sample.get("raw_hall_mv", 2500.0)
    proc_res = hall_processor.process_sample(raw_mv)

    payload = {
        "timestamp": sample.get("timestamp", time.time()),
        "source": sample.get("source", "esp32"),
        "channel": sample.get("channel", "hall"),
        "is_simulated": sample.get("is_simulated", False),
        "raw_voltage_mv": proc_res["raw_voltage_mv"],
        "calibrated_b_gauss": proc_res["calibrated_b_gauss"],
        "calibrated_b_mt": proc_res["calibrated_b_mt"],
        "zero_offset_mv": proc_res["zero_offset_mv"],
        "sensitivity_mv_per_gauss": proc_res["sensitivity_mv_per_gauss"],
        "min_b_gauss": proc_res["min_b_gauss"],
        "max_b_gauss": proc_res["max_b_gauss"],
        "is_calibrated": proc_res["is_calibrated"],
        "is_clipped": proc_res["is_clipped"],
        "sps": hall_source.instantaneous_sps if not sample.get("is_simulated") else simulator.hall_sps
    }

    if session_manager.is_recording:
        session_manager.record_hall_sample(payload)

    _pending_hall_samples.append(payload)

def _on_piezo_sample(sample: Dict[str, Any]):
    """Callback for raw Piezo samples from NI DAQ or Simulator."""
    global _pending_piezo_samples
    raw_v = sample.get("raw_voltage_v", 0.0)
    ts = sample.get("timestamp", time.time())
    proc_res = piezo_processor.process_sample(raw_v, ts)

    payload = {
        "timestamp": ts,
        "source": sample.get("source", "ni6009"),
        "channel": sample.get("channel", "ai0"),
        "is_simulated": sample.get("is_simulated", False),
        "raw_voltage_v": proc_res["instant_voltage_v"],
        "v_min": proc_res["v_min"],
        "v_max": proc_res["v_max"],
        "v_pp": proc_res["v_pp"],
        "v_mean": proc_res["v_mean"],
        "v_rms": proc_res["v_rms"],
        "dominant_frequency_hz": proc_res["dominant_frequency_hz"],
        "estimated_sample_rate_hz": proc_res["estimated_sample_rate_hz"],
        "sps": piezo_source.instantaneous_sps if not sample.get("is_simulated") else simulator.piezo_sps
    }

    if session_manager.is_recording:
        session_manager.record_piezo_sample(payload)

    _pending_piezo_samples.append(payload)

hall_source.set_sample_callback(_on_hall_sample)
piezo_source.set_sample_callback(_on_piezo_sample)
simulator.set_sample_callback(lambda s: _on_hall_sample(s) if "raw_hall_mv" in s else _on_piezo_sample(s))

# Background Task for WebSocket Broadcast (Throttled to ~30 FPS to avoid browser freezes)
async def websocket_broadcast_task():
    global _pending_hall_samples, _pending_piezo_samples
    while True:
        await asyncio.sleep(0.033)  # ~30 Hz update rate
        if not ws_manager.active_connections:
            _pending_hall_samples.clear()
            _pending_piezo_samples.clear()
            continue

        if _pending_hall_samples or _pending_piezo_samples:
            hall_chunk = _pending_hall_samples[-50:]  # Take latest batch
            piezo_chunk = _pending_piezo_samples[-100:]
            _pending_hall_samples.clear()
            _pending_piezo_samples.clear()

            packet = {
                "type": "telemetry_batch",
                "server_time": time.time(),
                "hall_samples": hall_chunk,
                "piezo_samples": piezo_chunk,
                "spectrum": piezo_processor.get_latest_spectrum(num_bins=64) if piezo_chunk else None
            }
            await ws_manager.broadcast_json(packet)

@app.on_event("startup")
async def startup_event():
    logger.info("GÖK SENSORLAB Server starting up...")
    asyncio.create_task(websocket_broadcast_task())
    lab_api.get_engine()  # motor çalışır; hiçbir kaynak (sanal dahil) otomatik bağlanmaz

@app.on_event("shutdown")
async def shutdown_event():
    lab_api.shutdown_engine()

# Pydantic Request Models
class HallConnectRequest(BaseModel):
    port: str
    baud_rate: int = 115200

class PiezoConnectRequest(BaseModel):
    device_name: str = "Dev1"
    channel_name: str = "ai0"
    terminal_config: str = "Differential"
    voltage_range: float = 10.0
    sample_rate_hz: int = 1000

class SimulatorToggleRequest(BaseModel):
    enabled: bool
    simulate_hall: bool = True
    simulate_piezo: bool = True
    hall_rate_hz: int = 100
    piezo_rate_hz: int = 1000

class SimulatorTriggerRequest(BaseModel):
    event_type: str  # "mechanical_shock" or "magnetic_pulse"
    amplitude: float = 4.5

class StartSessionRequest(BaseModel):
    session_name: str = ""
    notes: str = ""

class HelmholtzPointRequest(BaseModel):
    current_a: float
    measured_v_mv: float
    label: str = ""

class HelmholtzConfigRequest(BaseModel):
    coil_radius_mm: float
    turns_count_n: int

# REST API Endpoints

@app.get("/api/system/status")
def get_system_status():
    """Returns comprehensive health, connection and acquisition status."""
    return {
        "status": "ONLINE",
        "system_info": get_system_summary(),
        "active_streaming": _active_streaming,
        "is_recording": session_manager.is_recording,
        "current_session_id": session_manager.current_session_id,
        "hall_source": hall_source.get_status(),
        "piezo_source": piezo_source.get_status(),
        "simulator": simulator.get_status(),
        "hall_processor": {
            "supply_voltage": hall_processor.supply_voltage,
            "zero_offset_mv": hall_processor.zero_offset_mv,
            "sensitivity_mv_per_gauss": hall_processor.sensitivity_mv_per_gauss,
            "sensitivity_mv_per_mt": hall_processor.sensitivity_mv_per_mt,
            "is_calibrated": hall_processor.is_calibrated
        },
        "piezo_processor": {
            "v_min": piezo_processor.v_min,
            "v_max": piezo_processor.v_max,
            "v_pp": piezo_processor.v_pp,
            "v_rms": piezo_processor.v_rms,
            "dominant_frequency_hz": piezo_processor.dominant_frequency_hz,
            "sample_rate_est": piezo_processor.estimated_sample_rate_hz
        }
    }

@app.get("/api/hardware/ports")
def list_ports():
    """Scans physical serial COM ports."""
    return {"ports": get_serial_ports()}

@app.get("/api/hardware/ni-daq")
def list_ni_daq():
    """Queries NI-DAQmx driver and connected devices."""
    return get_ni_daq_status()

@app.post("/api/hall/connect")
def connect_hall(req: HallConnectRequest):
    """Connects to ESP32 DRV5055Z1 probe via serial port."""
    success = hall_source.connect(port=req.port, baud_rate=req.baud_rate)
    if not success:
        raise HTTPException(status_code=400, detail=hall_source.error_message or "ESP32 bağlantısı kurulamadı.")
    if _active_streaming:
        hall_source.start_stream()
    return {"success": True, "message": f"{req.port} bağlantısı sağlandı.", "status": hall_source.get_status()}

@app.post("/api/hall/disconnect")
def disconnect_hall():
    """Disconnects ESP32."""
    hall_source.disconnect()
    return {"success": True, "message": "ESP32 bağlantısı kesildi."}

@app.post("/api/hall/zero")
def zero_hall():
    """Zeros/Tares Hall sensor baseline offset using recent samples."""
    new_vzero = hall_processor.tare_zero()
    return {"success": True, "zero_offset_mv": new_vzero, "message": f"Sıfır ofseti kilitlendi: {new_vzero:.2f} mV"}

@app.post("/api/hall/supply-mode")
def set_hall_supply_mode(supply_voltage: float):
    """Sets supply voltage mode: 5.0V or 3.3V."""
    hall_processor.set_supply_mode(supply_voltage)
    return {
        "success": True,
        "supply_voltage": hall_processor.supply_voltage,
        "sensitivity_mv_per_mt": hall_processor.sensitivity_mv_per_mt,
        "zero_offset_mv": hall_processor.zero_offset_mv
    }

@app.post("/api/piezo/connect")
def connect_piezo(req: PiezoConnectRequest):
    """Connects to NI USB-6009 analog input channel."""
    success = piezo_source.connect(
        device_name=req.device_name,
        channel_name=req.channel_name,
        terminal_config=req.terminal_config,
        voltage_range=req.voltage_range,
        sample_rate_hz=req.sample_rate_hz
    )
    if not success:
        raise HTTPException(status_code=400, detail=piezo_source.error_message or "NI USB-6009 bağlantısı kurulamadı.")
    if _active_streaming:
        piezo_source.start_stream()
    return {"success": True, "message": f"NI-6009 {req.device_name}/{req.channel_name} yapılandırıldı."}

@app.post("/api/piezo/disconnect")
def disconnect_piezo():
    """Disconnects NI DAQ."""
    piezo_source.disconnect()
    return {"success": True, "message": "NI DAQ bağlantısı kesildi."}

@app.post("/api/simulator/toggle")
def toggle_simulator(req: SimulatorToggleRequest):
    """Activates or deactivates simulation DEMO mode."""
    if req.enabled:
        simulator.connect(
            simulate_hall=req.simulate_hall,
            simulate_piezo=req.simulate_piezo,
            hall_rate_hz=req.hall_rate_hz,
            piezo_rate_hz=req.piezo_rate_hz
        )
        if _active_streaming:
            simulator.start_stream()
        return {"success": True, "message": "Simülasyon (DEMO) modu aktif.", "status": simulator.get_status()}
    else:
        simulator.disconnect()
        return {"success": True, "message": "Simülasyon modu kapatıldı."}

@app.post("/api/simulator/trigger")
def trigger_simulator(req: SimulatorTriggerRequest):
    """Triggers virtual shock or magnetic pulse in DEMO mode."""
    if req.event_type == "mechanical_shock":
        simulator.trigger_mechanical_shock(peak_volts=req.amplitude)
        return {"success": True, "message": f"Mekanik darbe üretildi: {req.amplitude:.2f} V"}
    elif req.event_type == "magnetic_pulse":
        simulator.trigger_magnetic_pulse(amplitude_gauss=req.amplitude)
        return {"success": True, "message": f"Manyetik darbe üretildi: {req.amplitude:.2f} Gauss"}
    else:
        raise HTTPException(status_code=400, detail="Geçersiz olay tipi.")

@app.post("/api/measurement/start")
def start_measurement():
    """Starts continuous data acquisition across active sources."""
    global _active_streaming
    _active_streaming = True
    
    started_sources = []
    if hall_source.is_connected:
        hall_source.start_stream()
        started_sources.append("ESP32 Hall")
    if piezo_source.is_connected:
        piezo_source.start_stream()
        started_sources.append("NI-6009 Piezo")
    if simulator.is_connected:
        simulator.start_stream()
        started_sources.append("Simülatör")

    return {
        "success": True,
        "active_streaming": True,
        "started_sources": started_sources,
        "message": f"Ölçüm başlatıldı ({', '.join(started_sources) if started_sources else 'Aktif kaynak yok'})."
    }

@app.post("/api/measurement/stop")
def stop_measurement():
    """Stops continuous acquisition."""
    global _active_streaming
    _active_streaming = False
    
    if hall_source.is_streaming:
        hall_source.stop_stream()
    if piezo_source.is_streaming:
        piezo_source.stop_stream()
    if simulator.is_streaming:
        simulator.stop_stream()

    return {"success": True, "active_streaming": False, "message": "Ölçüm durduruldu."}

@app.post("/api/recording/start")
def start_recording(req: StartSessionRequest):
    """Starts recording session with asynchronous CSV files."""
    meta = {
        "user_notes": req.notes,
        "hall_source": hall_source.get_status(),
        "piezo_source": piezo_source.get_status(),
        "hall_calibration": {
            "v_zero_mv": hall_processor.zero_offset_mv,
            "sensitivity_mv_per_gauss": hall_processor.sensitivity_mv_per_gauss
        }
    }
    result = session_manager.start_session(session_name=req.session_name, metadata=meta)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result

@app.post("/api/recording/stop")
def stop_recording():
    """Stops recording session."""
    result = session_manager.stop_session()
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    return result

@app.get("/api/recording/sessions")
def list_sessions():
    """Lists past measurement sessions."""
    return {"sessions": SessionManager.list_past_sessions()}

# Calibration Endpoints
@app.post("/api/calibration/helmholtz/config")
def config_helmholtz(req: HelmholtzConfigRequest):
    calibrator.coil_radius_mm = req.coil_radius_mm
    calibrator.turns_count_n = req.turns_count_n
    return {"success": True, "message": "Helmholtz parametreleri güncellendi."}

@app.post("/api/calibration/helmholtz/add-point")
def add_calibration_point(req: HelmholtzPointRequest):
    try:
        pt = calibrator.add_point(req.current_a, req.measured_v_mv, req.label)
        return {"success": True, "point": pt, "total_points": len(calibrator.points)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/calibration/helmholtz/fit")
def compute_calibration_fit():
    result = calibrator.compute_fit()
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error"))
    
    # Optionally update current hall processor with empirical values
    hall_processor.sensitivity_mv_per_mt = result["sensitivity_mv_per_mt"]
    hall_processor.sensitivity_mv_per_gauss = result["sensitivity_mv_per_gauss"]
    hall_processor.zero_offset_mv = result["v_zero_mv"]
    hall_processor.is_calibrated = True

    return result

@app.post("/api/calibration/helmholtz/clear")
def clear_calibration_points():
    calibrator.clear_points()
    return {"success": True, "message": "Kalibrasyon tablosu temizlendi."}

@app.post("/api/calibration/helmholtz/save")
def save_calibration_profile(profile_name: str = ""):
    path = calibrator.save_calibration_profile(profile_name)
    return {"success": True, "file_path": path}

@app.get("/api/logs")
def get_logs(lines: int = 100):
    """Reads latest lines from system log."""
    if not log_file.exists():
        return {"logs": []}
    try:
        with open(log_file, "r", encoding="utf-8") as f:
            all_lines = f.readlines()
            return {"logs": all_lines[-lines:]}
    except Exception as e:
        return {"logs": [f"Log reading error: {str(e)}"]}

# WebSocket Streaming Channel
@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await ws_manager.connect(websocket)
    try:
        # Send initial greeting with current system status
        await websocket.send_json({
            "type": "system_greeting",
            "message": "GÖK SENSORLAB Real-Time Stream Connected",
            "system_time": time.time(),
            "streaming": _active_streaming,
            "recording": session_manager.is_recording
        })
        while True:
            # Client can send commands via WS as well
            data = await websocket.receive_text()
            # Simple ping-pong keepalive
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)

# Mount Frontend Static Assets
frontend_dir = PROJECT_ROOT / "frontend"
_hw_dir = Path(__file__).resolve().parent.parent / "hardware"
_hw_dir.mkdir(exist_ok=True)
app.mount("/hw", StaticFiles(directory=_hw_dir), name="hw")   # KiCad çıktıları (şema, 3D, Gerber)
app.mount("/css", StaticFiles(directory=frontend_dir / "css"), name="css")
app.mount("/js", StaticFiles(directory=frontend_dir / "js"), name="js")
if (frontend_dir / "assets").exists():
    app.mount("/assets", StaticFiles(directory=frontend_dir / "assets"), name="assets")

@app.get("/")
def serve_index():
    return FileResponse(frontend_dir / "index.html")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=False, log_level="info")

