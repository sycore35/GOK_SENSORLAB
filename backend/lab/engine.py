"""
GÖK SENSORLAB - Çok Kanallı Edinim Motoru
Farklı cihazlardan gelen kanalları zaman damgalı halka tamponlarında tutar, ortak zaman eksenine hizalar,
tetikleme/kalibrasyon/analiz/dışa aktarım katmanlarına tek erişim noktası sağlar.
"""

import threading
import time
import logging
from typing import Dict, Any, List, Optional, Tuple, Callable

import numpy as np

from backend.lab import dsp, sensorcal
from backend.lab.hardware import HardwareManager, Device, VirtualDevice
from backend.lab.trigger import TriggerEngine

logger = logging.getLogger("gok_sensorlab.engine")


class ChannelBuffer:
    """Zaman damgalı örnekler için sabit kapasiteli halka tampon."""

    def __init__(self, capacity: int):
        self.capacity = max(int(capacity), 16)
        self._t = np.zeros(self.capacity)
        self._v = np.zeros(self.capacity)
        self._n = 0          # toplam yazılan
        self._lock = threading.Lock()

    def append(self, t, v):
        t = np.asarray(t, float); v = np.asarray(v, float)
        if len(t) > self.capacity:
            t, v = t[-self.capacity:], v[-self.capacity:]
        with self._lock:
            k = len(t)
            pos = self._n % self.capacity
            first = min(k, self.capacity - pos)
            self._t[pos:pos + first] = t[:first]; self._v[pos:pos + first] = v[:first]
            if k > first:
                self._t[:k - first] = t[first:]; self._v[:k - first] = v[first:]
            self._n += k

    def __len__(self):
        return min(self._n, self.capacity)

    @property
    def total(self):
        return self._n

    def get(self, last_s: Optional[float] = None, t_from: Optional[float] = None) -> Tuple[np.ndarray, np.ndarray]:
        with self._lock:
            n = min(self._n, self.capacity)
            if n == 0:
                return np.empty(0), np.empty(0)
            start = (self._n - n) % self.capacity
            idx = (start + np.arange(n)) % self.capacity
            t, v = self._t[idx].copy(), self._v[idx].copy()
        if last_s is not None and len(t):
            m = t >= t[-1] - last_s
            t, v = t[m], v[m]
        if t_from is not None:
            m = t >= t_from
            t, v = t[m], v[m]
        return t, v

    def load(self, t, v):
        with self._lock:
            self._n = 0
        self.append(t, v)


class LabEngine:
    def __init__(self, clock: Callable[[], float] = time.time, buffer_s: float = 60.0,
                 serial_factory=None, sensor_dir=None):
        self.clock = clock
        self.buffer_s = buffer_s
        self.sensor_dir = sensor_dir
        self.channels: Dict[str, Dict[str, Any]] = {}
        self.buffers: Dict[str, ChannelBuffer] = {}
        self.annotations: List[Dict[str, Any]] = []
        self.hardware = HardwareManager(self._on_device_connect, self._on_device_disconnect, serial_factory)
        self.trigger: Optional[TriggerEngine] = None
        self.trigger_channel: Optional[str] = None
        self.review: Optional[Dict[str, Any]] = None   # kayıtlı deney incelemesi (canlı akış durur)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._cal_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self.notes = ""

    # -- cihaz bağlantıları -------------------------------------------------
    @property
    def virtual(self) -> VirtualDevice:
        return self.hardware.devices["virtual"]  # type: ignore[return-value]

    def _register(self, cdef: Dict[str, Any]):
        cid = cdef["id"]
        prev = self.channels.get(cid, {})
        self.channels[cid] = {**cdef, "active": True,
                              "calibration_sensor": prev.get("calibration_sensor"), "label": cdef["name"]}
        if cid not in self.buffers:
            self.buffers[cid] = ChannelBuffer(cdef["fs"] * self.buffer_s)

    def _on_device_connect(self, dev: Device):
        for cdef in dev.channel_defs():
            self._register(cdef)

    def _on_device_disconnect(self, dev: Device):
        for cid, c in self.channels.items():
            if c.get("device") == dev.id:
                c["active"] = False

    def connect_device(self, device_id: str, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        cfg = dict(config or {})
        if device_id == "virtual":
            cfg["now"] = self.clock()
        return self.hardware.connect(device_id, cfg)

    def start(self, auto_virtual: bool = True, threaded: bool = True):
        if auto_virtual and self.virtual.status != "connected":
            self.connect_device("virtual")
        if threaded and not (self._thread and self._thread.is_alive()):
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        for d in self.hardware.connected():
            self.hardware.disconnect(d.id)

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                logger.exception("tick hatası")
            time.sleep(0.04)

    # -- veri akışı ---------------------------------------------------------
    def tick(self, now: Optional[float] = None):
        """Bağlı cihazları yokla, tamponlara yaz, tetikleyiciyi besle."""
        if self.review is not None:
            return
        now = self.clock() if now is None else now
        for dev in self.hardware.connected():
            data = dev.poll(now)
            if getattr(dev, "defs_dirty", False):          # GSL1 başlığı yeni/değişen kanal bildirdi
                dev.defs_dirty = False
                for cdef in dev.channel_defs():
                    self._register(cdef)
            for cid, (t, v) in data.items():
                if cid not in self.channels:
                    self._register({"id": cid, "name": cid, "unit": "V", "fs": max(1.0 / max(np.median(np.diff(t)), 1e-6), 1.0) if len(t) > 1 else 1000.0, "device": dev.id})
                self.buffers[cid].append(t, v)
                if self.trigger and cid == self.trigger_channel:
                    self.trigger.process(t, v)

    def inject_impact(self) -> float:
        return self.virtual.hw.inject_impact(now=self.clock())

    def add_annotation(self, text: str, t: Optional[float] = None, channel: Optional[str] = None) -> Dict[str, Any]:
        a = {"id": len(self.annotations) + 1, "t": float(t if t is not None else self._latest_time() or self.clock()),
             "text": text.strip()[:500], "channel": channel, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        self.annotations.append(a)
        return a

    def _latest_time(self) -> Optional[float]:
        ts = [b.get(last_s=0.0)[0] for b in self.buffers.values() if len(b)]
        ts = [t[-1] for t in ts if len(t)]
        return max(ts) if ts else None

    # -- kanal erişimi ------------------------------------------------------
    def get_calibration(self, sensor_id: str) -> Optional[Dict[str, Any]]:
        return sensorcal.load_calibration(sensor_id, self.sensor_dir)

    def channel_unit(self, cid: str, calibrated: bool = True) -> str:
        c = self.channels[cid]
        if calibrated and c.get("calibration_sensor"):
            cal = self.get_calibration(c["calibration_sensor"])
            if cal:
                return cal.get("unit_out") or c["unit"]
        return c["unit"]

    def channel_data(self, cid: str, last_s: Optional[float] = None, calibrated: bool = True,
                     t_from: Optional[float] = None) -> Tuple[np.ndarray, np.ndarray]:
        if cid not in self.buffers:
            raise KeyError(f"Bilinmeyen kanal: {cid}")
        t, v = self.buffers[cid].get(last_s=last_s, t_from=t_from)
        sid = self.channels[cid].get("calibration_sensor")
        if calibrated and sid and len(v):
            cal = self.get_calibration(sid)
            if cal:
                v = sensorcal.evaluate(cal["coefficients"], v)
        return t, v

    def channel_fs(self, cid: str) -> float:
        t, _ = self.buffers[cid].get(last_s=2.0)
        if len(t) > 3:
            d = np.median(np.diff(t))
            if d > 0:
                return float(1.0 / d)
        return float(self.channels[cid]["fs"])

    def assign_calibration(self, cid: str, sensor_id: Optional[str]):
        if cid not in self.channels:
            raise KeyError(cid)
        if sensor_id:
            if self.get_calibration(sensor_id) is None:
                raise ValueError(f"Kalibrasyon bulunamadı: {sensor_id}")
        self.channels[cid]["calibration_sensor"] = sensor_id or None

    def channel_list(self) -> List[Dict[str, Any]]:
        out = []
        for cid, c in self.channels.items():
            b = self.buffers[cid]
            out.append({"id": cid, "name": c["name"], "unit": c["unit"], "display_unit": self.channel_unit(cid),
                        "fs": c["fs"], "device": c.get("device"), "active": c.get("active", True),
                        "simulated": bool(c.get("simulated")), "calibration_sensor": c.get("calibration_sensor"),
                        "kind": c.get("kind"), "params": c.get("params"), "samples": b.total,
                        "sensor": c.get("sensor")})
        return out

    # -- görünüm / analiz ---------------------------------------------------
    def snapshot(self, channel_ids: List[str], window_s: float = 2.0, max_points: int = 1200) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        t_now = self._latest_time()
        for cid in channel_ids:
            if cid not in self.buffers:
                continue
            t, v = self.channel_data(cid, last_s=window_s)
            if len(t) == 0:
                out[cid] = {"t": [], "v": [], "stats": dsp.basic_stats([])}
                continue
            st = dsp.basic_stats(v)
            td, vd = dsp.envelope_decimate(t - (t_now if t_now else t[-1]), v, max_points)
            out[cid] = {"t": td.round(6).tolist(), "v": vd.tolist(), "stats": st, "unit": self.channel_unit(cid),
                        "fs": self.channel_fs(cid)}
        return {"server_time": self.clock(), "t_now": t_now, "window_s": window_s, "channels": out,
                "review": bool(self.review), "annotations": self.annotations[-50:]}

    def analyze(self, cid: str, window_s: float = 2.0, filt: Optional[Dict[str, Any]] = None,
                window: str = "hann", nperseg: int = 1024, max_points: int = 1200) -> Dict[str, Any]:
        t, v = self.channel_data(cid, last_s=window_s)
        if len(v) < 32:
            raise ValueError("Analiz için yeterli veri yok (en az 32 örnek). Önce edinimi başlatın/bekleyin.")
        fs = self.channel_fs(cid)
        vf = dsp.apply_filter(v, fs, filt) if filt and filt.get("type") not in (None, "none") else v
        f, amp = dsp.fft_spectrum(vf, fs, window)
        pf, pxx = dsp.welch_psd(vf, fs, nperseg)
        td, vd = dsp.envelope_decimate(t - t[-1], vf, max_points)
        _, vraw = dsp.envelope_decimate(t - t[-1], v, max_points)
        fd, ad = dsp.peak_decimate(f, amp, 1500)            # tepe koruyan seyreltme (adım seçmek genlikleri düşürür)
        pfd, pxd = dsp.peak_decimate(pf, pxx, 1500)
        return {
            "channel": cid, "unit": self.channel_unit(cid), "fs": fs, "n": int(len(v)), "window_s": float(t[-1] - t[0]),
            "t": td.tolist(), "v": vd.tolist(), "v_raw": vraw.tolist() if filt and filt.get("type") not in (None, "none") else None,
            "stats_raw": dsp.basic_stats(v), "stats": dsp.basic_stats(vf),
            "fft": {"freq_hz": fd.tolist(), "amplitude": ad.tolist(),
                    "dominant": dsp.dominant_frequency(f, amp, fmin=0.5)},
            "psd": {"freq_hz": pfd.tolist(), "psd": pxd.tolist(), "unit": f"{self.channel_unit(cid)}²/Hz",
                    "nperseg": int(min(nperseg, len(v)))},
            "filter": filt,
        }

    def spectrogram(self, cid: str, window_s: float = 5.0, nperseg: int = 256, overlap: float = 0.75,
                    filt: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        t, v = self.channel_data(cid, last_s=window_s)
        if len(v) < 64:
            raise ValueError("Spektrogram için yeterli veri yok.")
        fs = self.channel_fs(cid)
        if filt and filt.get("type") not in (None, "none"):
            v = dsp.apply_filter(v, fs, filt)
        sg = dsp.stft_spectrogram(v, fs, nperseg, overlap)
        sg.update({"channel": cid, "fs": fs, "unit": self.channel_unit(cid), "window_s": float(t[-1] - t[0])})
        return sg

    def merged(self, channel_ids: List[str], fs_common: float, window_s: Optional[float] = None) -> Dict[str, Any]:
        chans = {}
        for cid in channel_ids:
            t, v = self.channel_data(cid, last_s=window_s)
            chans[cid] = (t, v)
        return dsp.common_timeline(chans, fs_common)

    # -- tetikleyici --------------------------------------------------------
    def configure_trigger(self, channel: str, level: float, edge: str = "rising", hysteresis: float = 0.0,
                          pre_s: float = 0.05, post_s: float = 0.2, mode: str = "single", auto_timeout_s: float = 2.0,
                          holdoff_s: float = 0.0, arm: bool = True) -> Dict[str, Any]:
        if channel not in self.channels:
            raise KeyError(f"Bilinmeyen kanal: {channel}")
        fs = self.channel_fs(channel)
        # Seviye, kanalın ham (kalibrasyonsuz) biriminde verilir; arayüz bunu belirtir.
        self.trigger = TriggerEngine(fs, level, edge, hysteresis, pre_s, post_s, mode, auto_timeout_s, holdoff_s)
        self.trigger_channel = channel
        if arm:
            self.trigger.arm()
        return self.trigger_status()

    def trigger_status(self) -> Dict[str, Any]:
        if not self.trigger:
            return {"configured": False}
        s = self.trigger.status()
        s.update({"configured": True, "channel": self.trigger_channel})
        return s

    def trigger_arm(self):
        if not self.trigger:
            raise ValueError("Önce tetikleyiciyi yapılandırın.")
        self.trigger.arm()
        return self.trigger_status()

    def trigger_disarm(self):
        if self.trigger:
            self.trigger.disarm()
        return self.trigger_status()

    def trigger_captures(self, last: int = 1, max_points: int = 1500) -> List[Dict[str, Any]]:
        if not self.trigger:
            return []
        out = []
        for c in self.trigger.captures[-last:]:
            t, v = c["t_rel"], c["v"]
            td, vd = dsp.envelope_decimate(t, v, max_points)
            out.append({"id": c["id"], "trigger_time": c["trigger_time"], "pre_samples": c["pre_samples"],
                        "post_samples": c["post_samples"], "pre_requested": c["pre_requested"],
                        "forced": c["forced"], "fs": c["fs"], "t_rel": td.tolist(), "v": vd.tolist(),
                        "stats": dsp.basic_stats(c["v"]), "channel": self.trigger_channel})
        return out

    # -- inceleme (deney yeniden açma) --------------------------------------
    def load_review(self, name: str, channels: Dict[str, Dict[str, Any]], data: Dict[str, Tuple[np.ndarray, np.ndarray]],
                    annotations: List[Dict[str, Any]], meta: Dict[str, Any]):
        self.channels = {}
        self.buffers = {}
        for cid, cdef in channels.items():
            self.channels[cid] = {**cdef, "active": False, "label": cdef.get("name", cid)}
            t, v = data.get(cid, (np.empty(0), np.empty(0)))
            buf = ChannelBuffer(max(len(v), 16))
            if len(v):
                buf.append(t, v)
            self.buffers[cid] = buf
        self.annotations = list(annotations)
        self.review = {"name": name, "meta": meta}

    def leave_review(self):
        self.review = None
        self.channels = {}
        self.buffers = {}
        self.annotations = []
        for d in self.hardware.connected():
            for cdef in d.channel_defs():
                self._register(cdef)
