"""
GÖK SENSORLAB - Sanal Donanım (Virtual Hardware Mode)
Gerçekçi sentetik sinyaller: sinüs, kare dalga, gürültü, darbe, piezo sönümlü salınım ve Hall alanı.
Sinyaller zamanın saf fonksiyonudur (t dizisi -> değer); böylece testlerde analitik olarak doğrulanabilir.

Hall + piezo kanalları ortak "vuruş olaylarına" bağlıdır: bir vuruşta piezo sönümlü rezonans verir,
mıknatıs/tutucu hareketi nedeniyle Hall kanalında kısa bir manyetik darbe (gecikmeli) oluşur.
Bu, Sensör Füzyonu modülünün test edilebilmesi içindir. Tüm veriler SANAL olarak etiketlenir.
"""

import math
import zlib
import threading
from typing import Dict, Any, List, Optional, Tuple

import numpy as np

SIGNAL_KINDS = ("sine", "square", "noise", "impulses", "piezo_ringdown", "hall_field", "physical")

# DRV5055Z1 @5V: Vq = 2.5 V, S = 100 mV/mT (config.py ile uyumlu)
HALL_VQ_V = 2.5
HALL_SENS_V_PER_MT = 0.100

DEFAULT_PARAMS: Dict[str, Dict[str, Any]] = {
    "sine": {"amp": 1.0, "freq": 50.0, "offset": 0.0, "phase_deg": 0.0},
    "square": {"amp": 1.0, "freq": 10.0, "duty": 0.5, "offset": 0.0},
    "noise": {"std": 0.1, "offset": 0.0},
    "impulses": {"amp": 2.0, "width_s": 0.002, "offset": 0.0, "noise_std": 0.005},
    "piezo_ringdown": {"amp": 1.5, "f_n_hz": 180.0, "zeta": 0.015, "noise_std": 0.01,
                       "hum_amp": 0.02, "hum_hz": 50.0},
    "hall_field": {"b_dc_mt": 0.0, "b_ac_mt": 3.0, "f_ac_hz": 0.5, "mains_mt": 0.05,
                   "mains_hz": 50.0, "noise_mt": 0.01, "pulse_mt": 8.0, "pulse_width_s": 0.006,
                   "pulse_delay_s": 0.004, "nonlinearity": 0.0002},
    # fiziksel sensör modelleri (doğal birim): model = accel_x/y/z, gyro, tc, ambient, humidity, pressure,
    # flow, load, strain, v_l1, i_l1, mic, rpm, battery
    "physical": {"model": "accel_z", "rpm": 1490.0, "noise": 1.0},
}


def _physical(t, p, ev, rng):
    """Gerçekçi bir motor-pompa test düzeneği: tüm kanallar aynı makineye ve aynı vuruş olaylarına bağlı."""
    m = p["model"]; f1 = p["rpm"] / 60.0; w1 = 2 * np.pi * f1 * t; k = float(p["noise"])
    n = lambda s: k * rng.normal(0.0, s, t.shape)

    def ring(fn, z, amp):
        y = np.zeros(t.shape); wn = 2 * math.pi * fn; wd = wn * math.sqrt(1 - z * z)
        for te in ev:
            d = t - te; mm = d >= 0
            y[mm] += amp * np.exp(-z * wn * d[mm]) * np.sin(wd * d[mm])
        return y
    if m in ("accel_x", "accel_y", "accel_z"):           # g — dengesizlik 1X, kaçıklık 2X, rulman BPFO 3.58X
        ph = {"accel_x": 0.0, "accel_y": math.pi / 2, "accel_z": 0.3}[m]
        y = 0.35 * np.sin(w1 + ph) + 0.12 * np.sin(2 * w1 + 2 * ph) + 0.05 * np.sin(3.58 * w1) + ring(320.0, 0.03, 2.5)
        return y + (1.0 if m == "accel_z" else 0.0) + n(0.02)
    if m == "gyro":                                        # °/s
        return 4.0 * np.sin(2 * np.pi * 0.2 * t) + ring(18.0, 0.08, 25.0) + n(0.15)
    if m == "tc":                                          # °C — motor sargısı ısınma + yük salınımı
        return 24.0 + 41.0 * (1 - np.exp(-np.mod(t, 1800.0) / 420.0)) + 0.6 * np.sin(2 * np.pi * t / 90.0) + n(0.05)
    if m == "ambient":
        return 23.4 + 0.4 * np.sin(2 * np.pi * t / 600.0) + n(0.02)
    if m == "humidity":                                    # %RH
        return 46.0 - 2.0 * np.sin(2 * np.pi * t / 600.0) + n(0.1)
    if m == "pressure":                                    # bar — pompa çıkışı, 7 kanatlı darbeler
        return 4.2 + 0.08 * np.sin(7 * w1) + 0.03 * np.sin(14 * w1) + ring(55.0, 0.1, 0.6) + n(0.004)
    if m == "flow":                                        # L/dk
        return 118.0 + 1.5 * np.sin(2 * np.pi * 0.05 * t) + n(0.3)
    if m == "load":                                        # N — çevrimsel yükleme 0.5 Hz
        return 2500.0 + 1500.0 * np.sin(2 * np.pi * 0.5 * t) + ring(60.0, 0.05, 900.0) + n(4.0)
    if m == "strain":                                      # µε — aynı yükün kiriş gerinimi
        return 340.0 + 210.0 * np.sin(2 * np.pi * 0.5 * t - 0.05) + ring(60.0, 0.05, 120.0) + n(1.5)
    if m == "v_l1":                                        # V — 230 Vrms, %3 5. ve %1.5 7. harmonik
        w = 2 * np.pi * 50.0 * t
        return 325.3 * (np.sin(w) + 0.03 * np.sin(5 * w) + 0.015 * np.sin(7 * w)) + n(0.5)
    if m == "i_l1":                                        # A — 12 Arms, 32° geride, motor akımı harmonikleri
        w = 2 * np.pi * 50.0 * t - math.radians(32)
        return 16.97 * (np.sin(w) + 0.06 * np.sin(5 * w) + 0.04 * np.sin(7 * w)) + n(0.05)
    if m == "mic":                                         # Pa — 1X/kanat geçiş tonu + gürültü (~78 dB)
        return 0.12 * np.sin(7 * w1) + 0.05 * np.sin(2 * np.pi * 1000.0 * t) + ring(900.0, 0.02, 2.0) + n(0.08)
    if m == "rpm":                                         # rpm — enkoder hızı
        return p["rpm"] + 6.0 * np.sin(2 * np.pi * 0.3 * t) + n(0.8)
    if m == "battery":                                     # V — 4S Li-ion yavaş deşarj
        return 16.4 - 0.9 * np.mod(t, 3600.0) / 3600.0 - 0.02 * np.sin(2 * np.pi * 0.5 * t) + n(0.002)
    raise ValueError(f"Bilinmeyen fiziksel model: {m}")


def _seeded_rng(seed: int, name: str, block: int) -> np.random.Generator:
    return np.random.default_rng([seed & 0xFFFFFFFF, zlib.crc32(name.encode()) & 0xFFFFFFFF, block & 0xFFFFFFFF])


def event_times(t0: float, t1: float, period_s: float, phase_s: float, manual: List[float]) -> np.ndarray:
    """[t0, t1] aralığındaki vuruş olayları: periyodik + elle enjekte edilenler."""
    ev: List[float] = []
    if period_s and period_s > 0:
        k0 = math.floor((t0 - phase_s) / period_s)
        k1 = math.ceil((t1 - phase_s) / period_s)
        ev.extend(phase_s + k * period_s for k in range(max(k0, 0), k1 + 1))
    ev.extend(manual)
    arr = np.array(sorted(ev), dtype=float)
    return arr[(arr >= t0) & (arr <= t1)] if arr.size else arr


def generate(kind: str, t, params: Dict[str, Any], events: Optional[np.ndarray] = None,
             rng: Optional[np.random.Generator] = None) -> np.ndarray:
    """Zaman dizisi t (s) için sinyal değerleri. Hall kanalı VOLT, diğerleri doğal birimde."""
    if kind not in DEFAULT_PARAMS:
        raise ValueError(f"Bilinmeyen sinyal türü: {kind}")
    t = np.asarray(t, dtype=float)
    p = {**DEFAULT_PARAMS[kind], **(params or {})}
    rng = rng or np.random.default_rng(0)
    ev = np.asarray(events if events is not None else [], dtype=float)

    if kind == "sine":
        return p["offset"] + p["amp"] * np.sin(2 * np.pi * p["freq"] * t + math.radians(p["phase_deg"]))
    if kind == "square":
        phase = (t * p["freq"]) % 1.0
        return p["offset"] + p["amp"] * np.where(phase < p["duty"], 1.0, -1.0)
    if kind == "noise":
        return p["offset"] + rng.normal(0.0, p["std"], t.shape)
    if kind == "impulses":
        y = np.full(t.shape, float(p["offset"]))
        w = max(float(p["width_s"]), 1e-6)
        for te in ev:
            y += p["amp"] * np.exp(-0.5 * ((t - te) / (w / 2.355)) ** 2)  # FWHM = width_s
        return y + rng.normal(0.0, p["noise_std"], t.shape)
    if kind == "piezo_ringdown":
        wn = 2 * math.pi * p["f_n_hz"]
        z = p["zeta"]
        wd = wn * math.sqrt(max(1 - z * z, 1e-9))
        y = np.zeros(t.shape)
        for te in ev:
            dt = t - te
            m = dt >= 0
            y[m] += p["amp"] * np.exp(-z * wn * dt[m]) * np.sin(wd * dt[m])
        y += p["hum_amp"] * np.sin(2 * np.pi * p["hum_hz"] * t)
        return y + rng.normal(0.0, p["noise_std"], t.shape)
    if kind == "hall_field":
        b = (p["b_dc_mt"] + p["b_ac_mt"] * np.sin(2 * np.pi * p["f_ac_hz"] * t)
             + p["mains_mt"] * np.sin(2 * np.pi * p["mains_hz"] * t)
             + rng.normal(0.0, p["noise_mt"], t.shape))
        sig = max(float(p["pulse_width_s"]), 1e-6) / 2.355
        for te in ev:
            b = b + p["pulse_mt"] * np.exp(-0.5 * ((t - te - p["pulse_delay_s"]) / sig) ** 2)
        b_eff = b - p["nonlinearity"] * b ** 3  # küçük kübik doğrusalsızlık (kalibrasyon stüdyosu için)
        return np.clip(HALL_VQ_V + HALL_SENS_V_PER_MT * b_eff, 0.0, 5.0)
    if kind == "physical":
        return _physical(t, p, ev, rng)
    raise ValueError(f"Bilinmeyen sinyal türü: {kind}")


def default_channel_defs() -> List[Dict[str, Any]]:
    return [
        {"id": "virtual.hall", "name": "Hall (DRV5055Z1 sanal)", "unit": "V", "kind": "hall_field", "fs": 500.0, "sensor": "Hall Effect",
         "params": {}, "clock_offset_s": 0.0},
        {"id": "virtual.piezo", "name": "Piezo (sanal)", "unit": "V", "kind": "piezo_ringdown", "fs": 5000.0, "sensor": "Piezoelectric",
         "params": {}, "clock_offset_s": 0.0},
        {"id": "virtual.ref", "name": "Referans sinüs 25 Hz", "unit": "V", "kind": "sine", "fs": 1000.0, "sensor": "Voltage",
         "params": {"freq": 25.0, "amp": 1.0}, "clock_offset_s": 0.0},
    ] + [
        {"id": f"virtual.{cid}", "name": name, "unit": unit, "kind": "physical", "fs": fs, "sensor": sensor,
         "params": {"model": model}, "clock_offset_s": 0.0}
        for cid, name, unit, fs, sensor, model in PHYSICAL_CHANNELS
    ]


# id, ad, birim, fs, sensör kategorisi, model — motor + pompa test düzeneği
PHYSICAL_CHANNELS = [
    ("acc_x", "İvmeölçer X (yatak)", "g", 2000.0, "Accelerometer", "accel_x"),
    ("acc_y", "İvmeölçer Y (yatak)", "g", 2000.0, "Accelerometer", "accel_y"),
    ("acc_z", "İvmeölçer Z (yatak)", "g", 2000.0, "Accelerometer", "accel_z"),
    ("gyro_z", "Jiroskop Z", "°/s", 200.0, "Gyroscope", "gyro"),
    ("tc_motor", "Termokupl K · motor sargısı", "°C", 10.0, "Temperature", "tc"),
    ("t_amb", "Ortam sıcaklığı (PT100)", "°C", 2.0, "Temperature", "ambient"),
    ("rh", "Bağıl nem", "%RH", 2.0, "Humidity", "humidity"),
    ("p_out", "Pompa çıkış basıncı", "bar", 500.0, "Pressure", "pressure"),
    ("flow", "Debi", "L/dk", 20.0, "Flow", "flow"),
    ("load", "Yük hücresi", "N", 500.0, "Load Cell", "load"),
    ("strain", "Gerinim ölçer (kiriş)", "µε", 500.0, "Strain Gauge", "strain"),
    ("v_l1", "Şebeke gerilimi L1", "V", 5000.0, "Voltage", "v_l1"),
    ("i_l1", "Motor akımı L1", "A", 5000.0, "Current", "i_l1"),
    ("mic", "Mikrofon (1 m)", "Pa", 8000.0, "Acoustic", "mic"),
    ("rpm", "Enkoder hızı", "rpm", 50.0, "Position", "rpm"),
    ("batt", "Batarya paketi 4S", "V", 5.0, "Voltage", "battery"),
]


class VirtualHardware:
    """
    Sanal DAQ cihazı: her kanal kendi örnekleme hızı ve saat ofsetiyle zaman damgalı örnek üretir.
    poll(now) çağrıldığında son çağrıdan beri geçen süre kadar örnek üretir (gerçek zamanlı davranış).
    """
    SEED = 20261108

    def __init__(self, channel_defs: Optional[List[Dict[str, Any]]] = None,
                 impact_period_s: float = 1.2, impact_phase_s: float = 0.35, seed: int = SEED):
        self._lock = threading.Lock()
        self.seed = seed
        self.impact_period_s = impact_period_s
        self.impact_phase_s = impact_phase_s
        self.manual_events: List[float] = []
        self.defs: Dict[str, Dict[str, Any]] = {d["id"]: dict(d) for d in (channel_defs or default_channel_defs())}
        self.t0: Optional[float] = None      # akış başlangıcı (duvar saati)
        self._next_idx: Dict[str, int] = {cid: 0 for cid in self.defs}
        self._blocks: Dict[str, int] = {cid: 0 for cid in self.defs}

    # -- yapılandırma -------------------------------------------------------
    def start(self, now: float):
        with self._lock:
            self.t0 = now
            self._next_idx = {cid: 0 for cid in self.defs}

    def stop(self):
        with self._lock:
            self.t0 = None

    @property
    def running(self) -> bool:
        return self.t0 is not None

    def add_channel(self, d: Dict[str, Any]):
        if d["kind"] not in SIGNAL_KINDS:
            raise ValueError(f"Geçersiz sinyal türü: {d['kind']}")
        with self._lock:
            self.defs[d["id"]] = dict(d)
            self._next_idx.setdefault(d["id"], 0)
            self._blocks.setdefault(d["id"], 0)

    def remove_channel(self, cid: str):
        with self._lock:
            self.defs.pop(cid, None)

    def set_params(self, cid: str, params: Dict[str, Any]):
        with self._lock:
            if cid not in self.defs:
                raise KeyError(cid)
            self.defs[cid]["params"] = {**self.defs[cid].get("params", {}), **params}

    def inject_impact(self, at_s: Optional[float] = None, now: Optional[float] = None):
        """Elle vuruş: at_s akış başlangıcına göre saniye; verilmezse şimdi."""
        with self._lock:
            if at_s is None:
                at_s = (now - self.t0) if (now is not None and self.t0 is not None) else 0.0
            self.manual_events.append(float(at_s))
        return at_s

    # -- üretim -------------------------------------------------------------
    def generate_block(self, cid: str, i0: int, i1: int) -> Tuple[np.ndarray, np.ndarray]:
        d = self.defs[cid]
        idx = np.arange(i0, i1)
        t_true = idx / d["fs"]
        ev = event_times(t_true[0] - 3.0, t_true[-1] + 0.1, self.impact_period_s, self.impact_phase_s,
                         self.manual_events) if len(t_true) else np.array([])
        blk = self._blocks[cid]; self._blocks[cid] += 1
        v = generate(d["kind"], t_true, d.get("params", {}), ev, _seeded_rng(self.seed, cid, blk))
        return t_true, v

    def poll(self, now: float) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
        """Her kanal için (zaman damgaları [duvar saati], değerler)."""
        out: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
        with self._lock:
            if self.t0 is None:
                return out
            elapsed = now - self.t0
            for cid, d in self.defs.items():
                i0 = self._next_idx.get(cid, 0)
                i1 = int(math.floor(elapsed * d["fs"])) + 1
                if i1 - i0 <= 0:
                    continue
                i1 = min(i1, i0 + int(d["fs"] * 5))  # tek turda en fazla 5 s
                t_true, v = self.generate_block(cid, i0, i1)
                self._next_idx[cid] = i1
                out[cid] = (self.t0 + d.get("clock_offset_s", 0.0) + t_true, v)
        return out
