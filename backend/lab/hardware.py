"""
GÖK SENSORLAB - Donanım Yöneticisi (Hardware Manager)
Cihaz profilleri: Sanal Donanım (varsayılan), ESP32 (seri), ADS1115 (ESP32 üzerinden I2C), NI-DAQ (nidaqmx).
Gerçek sürücüler bağlanamazsa İstisna fırlatmaz; açık Türkçe mesajla durum="error" döner.

DÜRÜSTLÜK NOTU: Bu makinede gerçek donanım yoktur. Seri ayrıştırıcılar ve sahte seri port ile test edilmiştir;
fiziksel ESP32/ADS1115/NI-DAQ ile sahada doğrulama yapılmamıştır.
"""

import sys
import threading
import time
import logging
from typing import Dict, Any, List, Optional, Tuple, Callable

import numpy as np

from backend.lab.virtual import VirtualHardware, SIGNAL_KINDS

logger = logging.getLogger("gok_sensorlab.hardware")

ADS1115_FS_VOLTS = {"6.144": 6.144, "4.096": 4.096, "2.048": 2.048, "1.024": 1.024, "0.512": 0.512, "0.256": 0.256}


# ---------------------------------------------------------------------------
# Saf ayrıştırıcılar (test edilebilir)
# ---------------------------------------------------------------------------
def parse_esp32_line(line: str) -> Optional[Tuple[Optional[float], List[float]]]:
    """
    Desteklenen satırlar (docs/SERIAL_PROTOCOL.md ve Piezo Sensör projesiyle uyumlu):
      S,<seq>,<ts_us>,<adc_raw>,<mv>      -> (ts_s, [mv])
      T,<ts_us>,<v1>,<v2>,...             -> (ts_s, [v1, v2...])
      <v1>,<v2>,...                       -> (None, [v1, v2...])
    Geçersiz satır -> None.
    """
    line = (line or "").strip()
    if not line or line.startswith("#"):
        return None
    parts = [p.strip() for p in line.split(",")]
    try:
        if parts[0] == "S":
            if len(parts) < 5:
                return None
            return int(parts[2]) / 1e6, [float(parts[4])]
        if parts[0] == "T":
            if len(parts) < 3:
                return None
            return int(parts[1]) / 1e6, [float(p) for p in parts[2:]]
        vals = [float(p) for p in parts]
        return (None, vals) if vals else None
    except ValueError:
        return None


def parse_ads1115_line(line: str, fs_range_v: float = 4.096, channels: Optional[List[int]] = None
                       ) -> Optional[Tuple[Optional[float], List[float]]]:
    """
    ESP32 -> ADS1115 satırı:  ADS,<ts_us>,<raw0>[,<raw1>,<raw2>,<raw3>]   (raw = işaretli 16 bit sayım)
    Dönüş değerleri mV:  mV = raw * (fs_range_v*1000) / 32768
    """
    parts = [p.strip() for p in (line or "").split(",")]
    if len(parts) < 3 or parts[0] != "ADS":
        return None
    try:
        ts = int(parts[1]) / 1e6
        raws = [int(p) for p in parts[2:]]
    except ValueError:
        return None
    if any(r < -32768 or r > 32767 for r in raws):
        return None
    lsb_mv = fs_range_v * 1000.0 / 32768.0
    sel = channels if channels is not None else list(range(len(raws)))
    try:
        return ts, [raws[i] * lsb_mv for i in sel]
    except IndexError:
        return None


# ---------------------------------------------------------------------------
# Cihaz temel sınıfı
# ---------------------------------------------------------------------------
class Device:
    kind = "base"
    title = "Cihaz"
    description = ""

    def __init__(self, device_id: str):
        self.id = device_id
        self.status = "disconnected"       # disconnected | connected | error
        self.message = "Bağlı değil."
        self.config: Dict[str, Any] = {}
        self.connected_at: Optional[float] = None
        self.samples_total = 0

    def connect(self, config: Optional[Dict[str, Any]] = None) -> bool:
        raise NotImplementedError

    def disconnect(self) -> None:
        self.status = "disconnected"
        self.message = "Bağlantı kesildi."

    def poll(self, now: float) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
        return {}

    def channel_defs(self) -> List[Dict[str, Any]]:
        return []

    def _fail(self, msg: str) -> bool:
        self.status = "error"
        self.message = msg
        logger.warning("%s: %s", self.id, msg)
        return False

    def _ok(self, msg: str) -> bool:
        self.status = "connected"
        self.message = msg
        self.connected_at = time.time()
        return True

    def describe(self) -> Dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "title": self.title, "description": self.description,
                "group": getattr(self, "group", "virtual" if self.kind == "virtual" else "mcu"),
                "status": self.status, "message": self.message, "config": self.config,
                "channels": [c["id"] for c in self.channel_defs()], "samples_total": self.samples_total,
                "simulated": self.kind == "virtual"}


class VirtualDevice(Device):
    kind = "virtual"
    title = "Sanal sensör düzeneği (SİMÜLASYON)"
    description = "Gerçek cihaz yokken test için 19 sanal kanal (motor-pompa düzeneği). Yalnız elle başlatılır; veriler SANAL etiketlidir."

    def __init__(self, hw: Optional[VirtualHardware] = None):
        super().__init__("virtual")
        self.hw = hw or VirtualHardware()

    def connect(self, config=None) -> bool:
        config = config or {}
        if "impact_period_s" in config:
            self.hw.impact_period_s = float(config["impact_period_s"])
        self.config = {"impact_period_s": self.hw.impact_period_s}
        self.hw.start(time.time() if "now" not in (config or {}) else config["now"])
        return self._ok("Sanal donanım çalışıyor (sentetik veri).")

    def disconnect(self) -> None:
        self.hw.stop()
        super().disconnect()

    def poll(self, now):
        out = self.hw.poll(now)
        self.samples_total += sum(len(v) for _, v in out.values())
        return out

    def channel_defs(self):
        return [{"id": d["id"], "name": d["name"], "unit": d.get("unit", "V"), "fs": d["fs"],
                 "device": self.id, "simulated": True, "kind": d["kind"], "params": d.get("params", {}),
                 "sensor": d.get("sensor")}
                for d in self.hw.defs.values()]


class SerialDevice(Device):
    """ESP32 / ADS1115 ortak seri okuyucu. serial_factory test için enjekte edilebilir."""
    default_baud = 115200

    def __init__(self, device_id: str, serial_factory: Optional[Callable[..., Any]] = None):
        super().__init__(device_id)
        self._factory = serial_factory
        self._ser = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._pending: Dict[str, List[Tuple[float, float]]] = {}
        self._cols: List[str] = []
        self._units: List[str] = []
        self._fs = 1000.0
        self._dev_offset: Optional[float] = None
        self._n = 0
        self._t_start: Optional[float] = None
        self.bad_lines = 0
        self.good_lines = 0

    def _open(self, port, baud):
        if self._factory:
            return self._factory(port, baud, 0.2)
        import serial  # yerel import: kurulu değilse anlaşılır hata
        return serial.Serial(port, baud, timeout=0.2)

    def _parse(self, line: str):
        raise NotImplementedError

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        port = cfg.get("port", "")
        if not port:
            return self._fail("Seri port seçilmedi. Önce 'Portları tara' ile bir port seçin.")
        baud = int(cfg.get("baud_rate", self.default_baud))
        self._fs = float(cfg.get("fs_hint_hz", self._fs))
        try:
            self._ser = self._open(port, baud)
        except ImportError:
            return self._fail("pyserial kurulu değil (pip install pyserial).")
        except Exception as e:  # SerialException, FileNotFoundError, PermissionError...
            return self._fail(f"{port} açılamadı: {e}. Kablo/port adını ve izinleri kontrol edin.")
        self.config = {**cfg, "baud_rate": baud}
        self._stop.clear()
        self._pending = {}
        self._dev_offset = None; self._n = 0; self._t_start = None
        self.bad_lines = self.good_lines = 0
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()
        return self._ok(f"{port} @ {baud} baud açıldı. Veri bekleniyor.")

    def disconnect(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        try:
            if self._ser:
                self._ser.close()
        except Exception:
            pass
        self._ser = None
        super().disconnect()

    def _reader(self):
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = self._ser.read(256) if self._ser is not None else b""
            except Exception as e:
                self.status, self.message = "error", f"Seri okuma hatası: {e}"
                return
            if not chunk:
                time.sleep(0.005)
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                self._ingest_line(raw.decode("utf-8", "replace"), time.time())
            if len(buf) > 4096:
                buf = b""

    def _ingest_line(self, line: str, host_now: float):
        res = self._parse(line)
        if res is None:
            if line.strip() and not line.strip().startswith("#"):   # '#' satırları başlık/yorumdur
                self.bad_lines += 1
            return
        self.good_lines += 1
        dev_ts, vals = res
        if dev_ts is not None:
            if self._dev_offset is None:
                self._dev_offset = host_now - dev_ts       # cihaz saatini ana makine saatine bağla
            t = dev_ts + self._dev_offset                 # düzenli aralıklı cihaz zaman damgası korunur
        else:
            if self._t_start is None:
                self._t_start = host_now
            t = self._t_start + self._n / self._fs
            if abs(t - host_now) > 0.25:                  # sürüklenme düzeltmesi
                self._t_start = host_now - self._n / self._fs
                t = host_now
        self._n += 1
        with self._lock:
            for i, v in enumerate(vals):
                col = self._cols[i] if i < len(self._cols) else f"ch{i}"
                self._pending.setdefault(f"{self.id}.{col}", []).append((t, v))

    def poll(self, now):
        with self._lock:
            pend, self._pending = self._pending, {}
        out = {}
        for cid, lst in pend.items():
            a = np.array(lst, dtype=float)
            out[cid] = (a[:, 0], a[:, 1])
            self.samples_total += len(lst)
        return out

    def channel_defs(self):
        return [{"id": f"{self.id}.{c}", "name": f"{self.title} {c}", "unit": self._units[i] if i < len(self._units) else "mV",
                 "fs": self._fs, "device": self.id, "simulated": False}
                for i, c in enumerate(self._cols)]

    def describe(self):
        d = super().describe()
        d["bad_lines"] = self.bad_lines
        d["good_lines"] = self.good_lines
        return d


class ESP32Device(SerialDevice):
    kind = "esp32"
    title = "ESP32 (seri)"
    description = "ESP32 USB-seri akışı: 'S,seq,ts_us,adc,mv' | 'T,ts_us,v1,v2' | 'v1,v2' satırları. Birim mV."

    def __init__(self, serial_factory=None):
        super().__init__("esp32", serial_factory)

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        cols = cfg.get("columns", ["ch0"])
        self._cols = [c.strip() for c in (cols.split(",") if isinstance(cols, str) else cols) if str(c).strip()]
        units = [u.strip() for u in str(cfg.get("units", "mV")).split(",") if u.strip()] or ["mV"]
        self._units = [units[i] if i < len(units) else units[-1] for i in range(len(self._cols))]
        return super().connect(cfg)

    def _parse(self, line):
        return parse_esp32_line(line)


class ADS1115Device(SerialDevice):
    kind = "ads1115"
    title = "ADS1115 (I2C, ESP32 köprüsü)"
    description = "ESP32'ye I2C ile bağlı ADS1115; satır biçimi 'ADS,ts_us,raw0[,raw1..]'. Birim mV (PGA'ya göre)."

    def __init__(self, serial_factory=None):
        super().__init__("ads1115", serial_factory)
        self._range = 4.096
        self._sel: Optional[List[int]] = None
        self.default_baud = 115200

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        rng = str(cfg.get("pga_range_v", "4.096"))
        if rng not in ADS1115_FS_VOLTS:
            return self._fail(f"Geçersiz PGA aralığı: {rng}. Seçenekler: {', '.join(ADS1115_FS_VOLTS)} V.")
        self._range = ADS1115_FS_VOLTS[rng]
        sel = cfg.get("adc_channels", [0])
        sel = [int(x) for x in (sel.split(",") if isinstance(sel, str) else sel)]
        if not sel or any(i not in (0, 1, 2, 3) for i in sel):
            return self._fail("ADS1115 kanalları 0-3 aralığında olmalı.")
        self._sel = sel
        self._cols = [f"a{i}" for i in sel]
        self._units = ["mV"] * len(sel)
        self._fs = float(cfg.get("fs_hint_hz", 860))
        return super().connect(cfg)

    def _parse(self, line):
        # sel indeksleri ham dizide kanal numarasıdır; ESP32 yalnızca seçili kanalları gönderiyorsa tüm sütunlar alınır
        res = parse_ads1115_line(line, self._range, None)
        if res is None:
            return None
        ts, vals = res
        if len(vals) == len(self._sel):
            return ts, vals
        try:
            return ts, [vals[i] for i in self._sel]
        except IndexError:
            return None


class NIDAQDevice(Device):
    kind = "nidaq"
    title = "NI-DAQ (nidaqmx)"
    description = "National Instruments DAQ (ör. USB-6009). Windows/Linux + NI-DAQmx sürücüsü gerekir; macOS desteklenmez."

    def __init__(self):
        super().__init__("nidaq")
        self._task = None
        self._fs = 1000.0
        self._cid = "nidaq.ai0"
        self._t_next: Optional[float] = None
        self._n = 0

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        dev = cfg.get("device_name", "Dev1"); ch = cfg.get("channel_name", "ai0")
        self._fs = float(cfg.get("sample_rate_hz", 1000))
        rng = float(cfg.get("voltage_range", 10.0))
        if sys.platform == "darwin":
            return self._fail("NI-DAQmx macOS'ta desteklenmiyor. NI cihazı için Windows veya Linux (x86_64) gereklidir. "
                              "Bu makinede Sanal Donanım kullanın.")
        try:
            import nidaqmx
            from nidaqmx.constants import AcquisitionType, TerminalConfiguration
        except ImportError:
            return self._fail("nidaqmx Python paketi kurulu değil (pip install nidaqmx).")
        try:
            task = nidaqmx.Task()
            term = TerminalConfiguration.DIFF if cfg.get("terminal_config", "Differential") == "Differential" else TerminalConfiguration.RSE
            task.ai_channels.add_ai_voltage_chan(f"{dev}/{ch}", terminal_config=term, min_val=-rng, max_val=rng)
            task.timing.cfg_samp_clk_timing(self._fs, sample_mode=AcquisitionType.CONTINUOUS, samps_per_chan=int(self._fs * 2))
            task.start()
        except Exception as e:
            try:
                task.close()
            except Exception:
                pass
            return self._fail(f"NI-DAQ başlatılamadı: {type(e).__name__}: {e}. Sürücü kurulumunu ve cihaz adını ({dev}) kontrol edin.")
        self._task = task
        self._cid = f"nidaq.{ch}"
        self._t_next = time.time(); self._n = 0
        self.config = cfg
        return self._ok(f"{dev}/{ch} @ {self._fs:g} Hz örnekleniyor.")

    def disconnect(self) -> None:
        try:
            if self._task is not None:
                self._task.stop(); self._task.close()
        except Exception:
            pass
        self._task = None
        super().disconnect()

    def poll(self, now):
        if self._task is None:
            return {}
        try:
            from nidaqmx.constants import READ_ALL_AVAILABLE
            data = np.asarray(self._task.read(number_of_samples_per_channel=READ_ALL_AVAILABLE, timeout=0.0), dtype=float).ravel()
        except Exception as e:
            self.status, self.message = "error", f"NI-DAQ okuma hatası: {e}"
            return {}
        if data.size == 0:
            return {}
        t = now - (data.size - 1 - np.arange(data.size)) / self._fs
        self.samples_total += data.size
        return {self._cid: (t, data)}

    def channel_defs(self):
        return [{"id": self._cid, "name": "NI-DAQ " + self._cid.split(".")[-1], "unit": "V", "fs": self._fs,
                 "device": self.id, "simulated": False}] if self.status == "connected" else []


def serial_ports() -> List[Dict[str, str]]:
    try:
        import serial.tools.list_ports as lp
        return [{"device": p.device, "description": p.description or "Seri Aygıt"} for p in lp.comports()]
    except Exception:
        return []


# ============================================================================ genel cihaz türleri
import re as _re
import socket as _socket
import struct as _struct

_SPLIT = _re.compile(r"[,;\t ]+")


def _csv_list(v, cast=str):
    if v is None or v == "":
        return []
    items = v.split(",") if isinstance(v, str) else list(v)
    return [cast(x.strip() if isinstance(x, str) else x) for x in items if str(x).strip() != ""]


def parse_generic_line(line: str, time_col: str = "none"):
    """
    Genel ASCII satır ayrıştırıcı -> (ts_s | None, [değerler], [adlar] | None)
      * ESP32 biçimleri (S,.. / T,..) önce denenir
      * Arduino Serial Plotter: 'temp:23.4 hum:45' veya 'temp:23.4,hum:45' -> adlı sütunlar
      * '1.2,3.4' | '1.2;3.4' | '1.2\t3.4' | '1.2 3.4'
      * time_col = us | ms | s -> ilk sütun cihaz zaman damgası
    """
    line = (line or "").strip()
    if not line or line.startswith("#"):
        return None
    if line[0] in "ST" and line[1:2] == ",":
        r = parse_esp32_line(line)
        return (r[0], r[1], None) if r else None
    try:
        if ":" in line:
            names, vals = [], []
            for tok in _SPLIT.split(line):
                if not tok:
                    continue
                k, _, v = tok.partition(":")
                names.append(_re.sub(r"[^A-Za-z0-9_]", "_", k.strip()) or f"ch{len(names)}"); vals.append(float(v))
            return (None, vals, names) if vals else None
        vals = [float(x) for x in _SPLIT.split(line) if x]
    except ValueError:
        return None
    if not vals:
        return None
    if time_col in ("us", "ms", "s"):
        if len(vals) < 2:
            return None
        div = {"us": 1e6, "ms": 1e3, "s": 1.0}[time_col]
        return vals[0] / div, vals[1:], None
    return None, vals, None


class LineSerialDevice(SerialDevice):
    """USB-seri üzerinden ASCII satır gönderen her mikrodenetleyici / datalogger."""

    def __init__(self, device_id, kind, title, description, default_baud=115200, serial_factory=None, group="mcu"):
        super().__init__(device_id, serial_factory)
        self.kind, self.title, self.description, self.default_baud, self.group = kind, title, description, default_baud, group
        self._time_col = "none"; self._gain: List[float] = []; self._offset: List[float] = []

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        self._cols = [_re.sub(r"[^A-Za-z0-9_]", "_", c) for c in _csv_list(cfg.get("columns", "ch0"))] or ["ch0"]
        units = _csv_list(cfg.get("units", "V"))
        self._units = [units[i] if i < len(units) else (units[-1] if units else "V") for i in range(len(self._cols))]
        self._gain = _csv_list(cfg.get("gain", ""), float)
        self._offset = _csv_list(cfg.get("offset", ""), float)
        self._time_col = str(cfg.get("time_col", "none"))
        return super().connect(cfg)

    def _parse(self, line):
        r = parse_generic_line(line, self._time_col)
        if r is None:
            return None
        ts, vals, names = r
        if names:                                       # Serial Plotter adları -> sütunlar (yeni ad gelirse eklenir)
            for n in names:
                if n not in self._cols:
                    self._cols.append(n); self._units.append(self._units[-1] if self._units else "V")
            order = {n: i for i, n in enumerate(names)}
            vals = [vals[order[c]] if c in order else float("nan") for c in self._cols]
        out = []
        for i, v in enumerate(vals):
            g = self._gain[i] if i < len(self._gain) else (self._gain[-1] if self._gain else 1.0)
            o = self._offset[i] if i < len(self._offset) else 0.0
            out.append(v * g + o)
        return ts, out

    def channel_defs(self):
        return [{"id": f"{self.id}.{c}", "name": f"{self.title.split(' (')[0]} · {c}",
                 "unit": self._units[i] if i < len(self._units) else "V",
                 "fs": self._fs, "device": self.id, "simulated": False} for i, c in enumerate(self._cols)]


class _SockStream:
    """Seri port gibi davranan TCP istemci / UDP dinleyici (read(n) + close())."""

    def __init__(self, proto, host, port):
        self.proto = proto
        if proto == "udp":
            self.s = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
            self.s.bind((host or "0.0.0.0", port))
        else:
            self.s = _socket.create_connection((host, port), timeout=3.0)
        self.s.settimeout(0.2)

    def read(self, n):
        try:
            d = self.s.recv(65535 if self.proto == "udp" else n)
            if self.proto == "tcp" and d == b"":
                raise ConnectionError("Bağlantı karşı taraftan kapatıldı")
            return d if self.proto == "tcp" or d.endswith(b"\n") else d + b"\n"
        except _socket.timeout:
            return b""

    def close(self):
        self.s.close()


class NetworkDevice(LineSerialDevice):
    """Wi-Fi/Ethernet: ESP32 vb. TCP sunucusuna bağlan veya UDP paketlerini dinle (satır biçimi seri ile aynı)."""

    def __init__(self):
        super().__init__("network", "network", "Ağ akışı (TCP / UDP)",
                         "Wi-Fi ESP32, Ethernet datalogger: TCP istemci veya UDP dinleyici; satır biçimi seri ile aynı.",
                         0, None, "network")

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        proto = str(cfg.get("proto", "tcp")).lower()
        host = str(cfg.get("host", "") or ("0.0.0.0" if proto == "udp" else ""))
        try:
            port = int(cfg.get("net_port", 0))
        except (TypeError, ValueError):
            port = 0
        if proto not in ("tcp", "udp") or not (0 < port < 65536) or (proto == "tcp" and not host):
            return self._fail("Ağ ayarı eksik: protokol (tcp/udp), IP adresi ve port (1-65535) girin.")
        cfg["port"] = f"{proto}://{host}:{port}"
        cfg["baud_rate"] = 0
        return super().connect(cfg)

    def _open(self, port, baud):
        if self._factory:
            return self._factory(port, baud, 0.2)
        proto, rest = port.split("://", 1)
        host, p = rest.rsplit(":", 1)
        return _SockStream(proto, host, int(p))


def modbus_crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def modbus_read_request(slave: int, fc: int, start: int, count: int) -> bytes:
    pdu = _struct.pack(">BBHH", slave, fc, start, count)
    return pdu + _struct.pack("<H", modbus_crc16(pdu))


def modbus_parse_response(frame: bytes, slave: int, fc: int, count: int, signed: bool = False) -> List[int]:
    if len(frame) < 5:
        raise ValueError("Yanıt kısa")
    if frame[1] & 0x80:
        raise ValueError(f"Modbus istisna kodu {frame[2]}")
    n = frame[2]
    body, crc = frame[:3 + n], frame[3 + n:5 + n]
    if frame[0] != slave or frame[1] != fc or n != 2 * count or len(crc) != 2:
        raise ValueError("Beklenmeyen yanıt")
    if _struct.unpack("<H", crc)[0] != modbus_crc16(body):
        raise ValueError("CRC hatası")
    return list(_struct.unpack(">" + ("h" if signed else "H") * count, frame[3:3 + n]))


class ModbusRTUDevice(LineSerialDevice):
    """RS-485 Modbus RTU sensör/datalogger: tutma (FC03) veya giriş (FC04) registerlarını periyodik yoklar."""

    def __init__(self, serial_factory=None):
        super().__init__("modbus", "modbus", "Modbus RTU (RS-485)",
                         "RS-485/USB dönüştürücü ile Modbus RTU sensör ve dataloggerlar: FC03/FC04 yoklama, CRC denetimi.",
                         9600, serial_factory, "industrial")
        self.crc_errors = 0

    def connect(self, config=None) -> bool:
        cfg = dict(config or {})
        try:
            self._slave = int(cfg.get("slave", 1)); self._fc = int(cfg.get("fc", 3))
            self._start = int(cfg.get("start_reg", 0)); self._count = int(cfg.get("reg_count", 1))
            self._poll = float(cfg.get("poll_hz", 10)); self._signed = str(cfg.get("signed", "false")).lower() in ("1", "true", "yes")
            self._parity = str(cfg.get("parity", "N"))[:1].upper()
        except (TypeError, ValueError):
            return self._fail("Modbus ayarları sayısal olmalı (adres, register, adet, yoklama hızı).")
        if not (1 <= self._slave <= 247 and self._fc in (3, 4) and 1 <= self._count <= 60 and 0.1 <= self._poll <= 100):
            return self._fail("Modbus: adres 1-247, fonksiyon 3/4, adet 1-60, yoklama 0.1-100 Hz olmalı.")
        if not cfg.get("columns"):
            cfg["columns"] = ",".join(f"r{self._start + i}" for i in range(self._count))
        cfg["fs_hint_hz"] = self._poll
        self.crc_errors = 0
        return super().connect(cfg)

    def _open(self, port, baud):
        if self._factory:
            return self._factory(port, baud, 0.2)
        import serial
        return serial.Serial(port, baud, parity=self._parity if self._parity in "NEO" else "N", timeout=0.2)

    def _reader(self):
        req = modbus_read_request(self._slave, self._fc, self._start, self._count)
        need = 5 + 2 * self._count
        while not self._stop.is_set():
            t0 = time.time()
            try:
                self._ser.reset_input_buffer() if hasattr(self._ser, "reset_input_buffer") else None
                self._ser.write(req)
                frame = b""
                while len(frame) < need and time.time() - t0 < 0.5:
                    frame += self._ser.read(need - len(frame)) or b""
                regs = modbus_parse_response(frame, self._slave, self._fc, self._count, self._signed)
                self._ingest_line(",".join(str(r) for r in regs), time.time())
            except ValueError:
                self.crc_errors += 1; self.bad_lines += 1
            except Exception as e:
                self.status, self.message = "error", f"Modbus okuma hatası: {e}"
                return
            self._stop.wait(max(0.0, 1.0 / self._poll - (time.time() - t0)))

    def describe(self):
        d = super().describe(); d["crc_errors"] = self.crc_errors
        return d


_GSL_UNITS = {"degC": "°C"}


def _gsl_name(n: str) -> str:
    return _re.sub(r"[^A-Za-z0-9_]", "_", n.strip())


def parse_gsl_line(line: str) -> Optional[Dict[str, Any]]:
    """
    GSL1 satırını ayrıştırır (docs/GSL1_PROTOCOL_AND_PINMAP.md). Bozuk satır -> None.
      #GSL1 board=.. fw=.. ch=ad:birim:fs,..  -> {"type":"H","board","fw","channels":[(ad, birim, fs)]}
      D,ts_us,ad=değer[,ad=değer]             -> {"type":"D","ts_us","values":{ad: değer}}
      B,ad,ts0_us,dt_us,v1,v2,...             -> {"type":"B","name","ts0_us","dt_us","values":[..]}
      I,metin / E,metin                       -> {"type":"I"|"E","text"}
    """
    s = (line or "").strip()
    if not s:
        return None
    try:
        if s.startswith("#GSL1"):
            kv = dict(tok.partition("=")[::2] for tok in s[5:].split())
            chans = []
            for item in kv.get("ch", "").split(","):
                p = item.split(":")
                if len(p) != 3 or not _gsl_name(p[0]):
                    return None
                fs = float(p[2])
                if fs <= 0:
                    return None
                chans.append((_gsl_name(p[0]), _GSL_UNITS.get(p[1], p[1]), fs))
            return {"type": "H", "board": kv.get("board", ""), "fw": kv.get("fw", ""), "channels": chans} if chans else None
        head = s[:2]
        if head in ("I,", "E,"):
            return {"type": s[0], "text": s[2:]}
        parts = s.split(",")
        if parts[0] == "D" and len(parts) >= 3:
            vals = {}
            for tok in parts[2:]:
                k, eq, v = tok.partition("=")
                if not eq or not _gsl_name(k):
                    return None
                vals[_gsl_name(k)] = float(v)
            return {"type": "D", "ts_us": int(parts[1]), "values": vals}
        if parts[0] == "B" and len(parts) >= 5 and len(parts) <= 4 + 1000:
            dt = int(parts[3])
            if dt <= 0 or not _gsl_name(parts[1]):
                return None
            return {"type": "B", "name": _gsl_name(parts[1]), "ts0_us": int(parts[2]), "dt_us": dt,
                    "values": [float(x) for x in parts[4:]]}
    except ValueError:
        return None
    return None


class GslDevice(LineSerialDevice):
    """GOK DAQ kartı: GSL1 başlığından kanalları öğrenir; D (tek örnek) ve B (blok) satırlarını işler."""

    def __init__(self, serial_factory=None):
        super().__init__("gokdaq", "gokdaq", "GOK DAQ kartı (GSL1, otomatik)",
                         "ESP32 DAQ / Arduino / Pico / SD logger kartlarının GSL1 akışı: kanal adı, birim ve hız "
                         "'#GSL1' başlığından otomatik okunur. Ayar gerekmez, yalnız port seçin.",
                         921600, serial_factory, "mcu")
        self.defs_dirty = False           # engine.tick yeni kanal tanımlarını kaydetsin diye
        self._ch_fs: Dict[str, float] = {}
        self._wrap = 0
        self._last_abs: Optional[int] = None
        self._last_host_t: Optional[float] = None
        self.board = ""; self.fw = ""; self.last_info = ""; self.last_error = ""; self.drops = 0

    def connect(self, config=None) -> bool:
        self._cols, self._units, self._ch_fs = [], [], {}
        self._wrap, self._last_abs, self.defs_dirty, self._last_host_t = 0, None, False, None
        self.board = self.fw = self.last_info = self.last_error = ""; self.drops = 0
        ok = SerialDevice.connect(self, config)
        if ok and self._ser is not None and hasattr(self._ser, "write"):
            try:
                self._ser.write(b"INFO\n")        # başlığı hemen iste
            except Exception:
                pass
        return ok

    def _open(self, port, baud):
        try:
            return super()._open(port, baud)
        except OSError as e:
            if e.errno == 25 and baud > 115200 and not self._factory:   # macOS: sahte (pty) portlar özel baud'u kabul etmez
                return super()._open(port, 115200)
            raise

    def _unwrap(self, raw: int) -> int:
        """32-bit µs sayacının taşmasını düzeltir (geri kalan örnekler küçük geri adımlar olabilir)."""
        v = raw + self._wrap * (1 << 32)
        if self._last_abs is not None:
            if v - self._last_abs < -(1 << 31):
                self._wrap += 1; v += 1 << 32
            elif v - self._last_abs > (1 << 31) and self._wrap > 0:
                v -= 1 << 32                      # taşmadan önceki eski örnek
        if self._last_abs is None or v > self._last_abs:
            self._last_abs = v
        return v

    RESET_JUMP_US = 2_000_000          # bundan büyük geri sıçrama = kart yeniden başladı (taşma değil)

    def _t(self, ts_us: int, host_now: float) -> float:
        if self._last_abs is not None:
            cur = ts_us + self._wrap * (1 << 32)
            back = self._last_abs - cur
            if self.RESET_JUMP_US < back < (1 << 31):   # sayaç 0'a döndü: saat eşlemesini sıfırla
                self._wrap, self._last_abs, self._dev_offset = 0, None, None
                self.last_info = "Kart yeniden başladı (zaman damgası sıfırlandı)"
        dev_s = self._unwrap(ts_us) / 1e6
        if self._dev_offset is None:
            self._dev_offset = host_now - dev_s
            if self._last_host_t is not None and dev_s + self._dev_offset <= self._last_host_t:
                self._dev_offset = self._last_host_t + 1e-6 - dev_s       # ana makine ekseninde geri gitme
        t = dev_s + self._dev_offset
        if self._last_host_t is None or t > self._last_host_t:
            self._last_host_t = t
        return t

    def _add_channel(self, name: str, unit: str, fs: float):
        if name not in self._cols:
            self._cols.append(name); self._units.append(unit)
        i = self._cols.index(name)
        if self._units[i] != unit or self._ch_fs.get(name) != fs:
            self._units[i] = unit
            self._ch_fs[name] = fs
            self.defs_dirty = True
        elif name not in self._ch_fs:
            self._ch_fs[name] = fs; self.defs_dirty = True

    def _ingest_line(self, line: str, host_now: float):
        r = parse_gsl_line(line)
        if r is None:
            if line.strip() and not line.strip().startswith("#"):
                self.bad_lines += 1
            return
        self.good_lines += 1
        k = r["type"]
        with self._lock:
            if k == "H":
                self.board, self.fw = r["board"], r["fw"]
                for n, u, fs in r["channels"]:
                    self._add_channel(n, u, fs)
            elif k == "I":
                self.last_info = r["text"]
                if r["text"].startswith("drop="):
                    try:
                        self.drops = int(r["text"][5:])
                    except ValueError:
                        pass
            elif k == "E":
                self.last_error = r["text"]
            elif k == "D":
                t = self._t(r["ts_us"], host_now)
                for n, v in r["values"].items():
                    if n not in self._cols:
                        self._add_channel(n, "V", self._fs)
                    self._pending.setdefault(f"{self.id}.{n}", []).append((t, v))
            elif k == "B":
                n = r["name"]
                if n not in self._cols:
                    self._add_channel(n, "V", 1e6 / r["dt_us"])
                t0 = self._t(r["ts0_us"], host_now)
                dt = r["dt_us"] / 1e6
                self._pending.setdefault(f"{self.id}.{n}", []).extend((t0 + i * dt, v) for i, v in enumerate(r["values"]))

    def channel_defs(self):
        with self._lock:
            return [{"id": f"{self.id}.{c}", "name": f"GOK DAQ · {c}", "unit": self._units[i],
                     "fs": self._ch_fs.get(c, self._fs), "device": self.id, "simulated": False}
                    for i, c in enumerate(self._cols)]

    def describe(self):
        d = super().describe()
        d.update(board=self.board, fw=self.fw, drops=self.drops, last_info=self.last_info, last_error=self.last_error)
        return d


def generic_devices(serial_factory=None) -> List[Device]:
    return [
        GslDevice(serial_factory),
        LineSerialDevice("arduino", "arduino", "Arduino (Uno / Mega / Nano)",
                         "Serial.println ile CSV veya Serial Plotter ('ad:değer') satırları; analogRead/I2C sensörler.",
                         115200, serial_factory),
        LineSerialDevice("stm32", "stm32", "STM32 (Nucleo / Blue Pill, USB-CDC)",
                         "USB-CDC veya ST-Link VCP üzerinden ASCII satırlar; yüksek baud desteklenir.", 921600, serial_factory),
        LineSerialDevice("pico", "pico", "Raspberry Pi Pico / RP2040",
                         "MicroPython print() veya C SDK printf ile ASCII satırlar.", 115200, serial_factory),
        LineSerialDevice("datalogger", "datalogger", "Seri datalogger / genel ASCII",
                         "Herhangi bir RS-232/USB datalogger: CSV, noktalı virgül, sekme veya boşluk ayraçlı satırlar.",
                         9600, serial_factory, "logger"),
        ModbusRTUDevice(serial_factory),
        NetworkDevice(),
    ]


class HardwareManager:
    """Cihaz profili kaydı + bağlan/kes/durum. Kanallar engine'e geri bildirilir."""

    def __init__(self, on_connect: Optional[Callable[[Device], None]] = None,
                 on_disconnect: Optional[Callable[[Device], None]] = None,
                 serial_factory: Optional[Callable[..., Any]] = None):
        self.devices: Dict[str, Device] = {}
        self._on_connect = on_connect
        self._on_disconnect = on_disconnect
        for d in (VirtualDevice(), ESP32Device(serial_factory), ADS1115Device(serial_factory), NIDAQDevice(),
                  *generic_devices(serial_factory)):
            self.devices[d.id] = d

    def get(self, device_id: str) -> Device:
        if device_id not in self.devices:
            raise KeyError(f"Bilinmeyen cihaz: {device_id}")
        return self.devices[device_id]

    def connect(self, device_id: str, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        d = self.get(device_id)
        if d.status == "connected":
            d.disconnect()
            if self._on_disconnect:
                self._on_disconnect(d)
        ok = d.connect(config)
        if ok and self._on_connect:
            self._on_connect(d)
        return {"success": ok, "message": d.message, "device": d.describe()}

    def disconnect(self, device_id: str) -> Dict[str, Any]:
        d = self.get(device_id)
        d.disconnect()
        if self._on_disconnect:
            self._on_disconnect(d)
        return {"success": True, "message": d.message, "device": d.describe()}

    def connected(self) -> List[Device]:
        return [d for d in self.devices.values() if d.status == "connected"]

    def status(self) -> List[Dict[str, Any]]:
        return [d.describe() for d in self.devices.values()]
