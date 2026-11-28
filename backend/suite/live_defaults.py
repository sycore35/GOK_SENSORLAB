"""
Modül araçlarının arayüzde hangi canlı sensör kanalıyla açılacağı (source, source2, source3 sırasıyla).
Kanal yoksa / etkin değilse araç sentetik varsayılanıyla kalır. Biçimi bilinçli olarak sentetik olan araçlar
(ör. basamak yanıtı, chirp, kalibrasyon referansı, tako darbesi) eşlenmez.
"""
from typing import Any, Dict, List

V = "virtual."
MAP: Dict[str, Dict[str, List[str]]] = {
    "channels": {"*": ["hall", "piezo"]},
    "conditioning": {"*": ["hall"]},
    "acquisition": {"*": ["piezo", "hall"]},
    "timebase": {"*": ["ref", "acc_x"]},
    "trigger": {"*": ["piezo", "hall"]},
    "integrity": {"*": ["hall"]},
    "profiler": {"*": ["piezo"]},
    "oscilloscope": {"scope": ["piezo", "hall"], "persistence": ["ref"], "single": ["piezo"], "export": ["piezo"]},
    "measurements": {"measure": ["ref"], "phase": ["v_l1", "i_l1"], "stats": ["ref"]},
    "recording": {"record": ["acc_x", "acc_y"]},
    "processing": {"*": ["acc_x", "acc_y"]},
    "filters": {"*": ["v_l1"]},
    "fft": {"spectrum": ["acc_x"], "psd": ["mic"], "harmonics": ["v_l1"], "csd": ["v_l1", "i_l1"], "bands": ["acc_x"]},
    "timefreq": {"stft": ["mic"], "waterfall": ["mic"], "cwt": ["mic"], "dwt": ["acc_z"]},
    "timedomain": {"stats": ["acc_x"], "calculus": ["acc_x"], "decay": ["piezo"]},
    "statistics": {"describe": ["acc_x"], "tests": ["acc_x"], "distribution": ["acc_x"], "allan": ["acc_x"],
                   "correlation": ["load", "strain"], "regression": ["load", "strain"]},
    "transient": {"*": ["piezo"]},
    "crosschannel": {"*": ["load", "strain"]},
    "mathchannels": {"ops": ["v_l1", "i_l1"], "units": ["tc_motor"]},
    "fusion": {"hall_piezo": ["hall", "piezo"], "axes": ["acc_x", "acc_y", "acc_z"], "redundancy": ["acc_x"]},
    "reference": {"compare": ["acc_x", "acc_y"]},
    "vibration": {"*": ["acc_x"], "axes": ["acc_x", "acc_y", "acc_z"], "envelope": ["acc_z"]},
    "rotating": {"harmonics": ["acc_x"]},
    "bearing": {"*": ["acc_z"]},
    "impact": {"impact": ["piezo"], "srs": ["piezo", "acc_z"], "multisensor": ["piezo", "acc_z"]},
    "acoustic": {"levels": ["mic"], "octave": ["mic"], "spectrum": ["mic"], "events": ["mic"]},
    "strain": {"forcecurves": ["load", "strain"]},
    "fatigue": {"*": ["strain"]},
    "power": {"*": ["v_l1", "i_l1"]},
    "thermal": {"profile": ["tc_motor"], "multipoint": ["tc_motor", "t_amb"]},
    "pressure": {"flow": ["flow"], "pulse": ["p_out"]},
    "environment": {"trend": ["t_amb", "rh"]},
    "uncertainty": {"typea": ["t_amb"]},
    "spc": {"*": ["p_out"]},
    "acceptance": {"limits": ["acc_x"], "mask": ["acc_x"], "multichannel": ["acc_x", "acc_y"]},
    "comparison": {"*": ["acc_x", "acc_y"]},
    "dashboards": {"*": ["acc_x"]},
    "reports": {"*": ["acc_x"]},
    "ai": {"recognize": ["ref"], "anomaly": ["acc_x"], "multichannel": ["acc_x", "acc_y"], "assistant": ["acc_x"]},
    "maintenance": {"condition": ["acc_z"], "dashboard": ["acc_z"], "trend": ["tc_motor"]},
}
SRC_KEYS = ("source", "source2", "source3")
MIN_SAMPLES = 256
BUFFER_S = 60.0


def apply(slug: str, tools: List[Dict[str, Any]], channels: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Araç tanımlarının kopyasını döndür: eşlenen kaynak parametrelerinin varsayılanı canlı kanal olur,
    yavaş kanallarda süre/pencere en az MIN_SAMPLES örnek kapsayacak kadar uzatılır."""
    live = {c["id"]: c for c in channels if c.get("active", True)}
    real = [c["id"] for c in channels if c.get("active", True) and not c.get("simulated")]
    rules = MAP.get(slug, {})
    out = []
    for t in tools:
        chans = rules.get(t["id"], rules.get("*"))
        params = [dict(p) for p in t.get("params", [])]
        fs_min = None
        if chans:
            srcs = [p for p in params if p["type"] == "source" and p["name"] in SRC_KEYS]
            for p in srcs:
                i = SRC_KEYS.index(p["name"])
                cid = V + chans[i] if i < len(chans) else None
                if cid not in live and real:          # gerçek cihaz bağlı: ilk gerçek kanallar varsayılan olur
                    cid = real[min(i, len(real) - 1)]
                if cid in live:
                    p["default"] = f"live:{cid}"
                    fs = float(live[cid].get("fs") or 1000.0)
                    fs_min = fs if fs_min is None else min(fs_min, fs)
        if fs_min:
            for p in params:
                if p["name"] in ("duration", "window_s") and p["type"] in ("number", "int"):
                    need = min(BUFFER_S, MIN_SAMPLES / fs_min)
                    p["default"] = round(max(float(p["default"] or 0), need), 2)
                    if p.get("max") is not None and p["default"] > p["max"]:
                        p["default"] = p["max"]
        out.append({**t, "params": params, "live": bool(fs_min)})
    return out
