"""19 — Virtual Hardware & Fault Injection Lab."""
import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _daq

DEVICES = {"esp32": ("Virtual ESP32", 12, 0.0, 3.3), "arduino": ("Virtual Arduino", 10, 0.0, 5.0), "ads1115": ("Virtual ADS1115", 16, -4.096, 4.096),
           "nidaq": ("Virtual NI-DAQ", 16, -10.0, 10.0), "ai": ("Virtual Analog Input", 12, 0.0, 3.3), "di": ("Virtual Digital Input", 1, 0.0, 3.3)}
SENSORS = ["piezo", "hall", "accelerometer", "gyroscope", "temperature", "pressure", "encoder", "loadcell"]

MODULE = {
    "id": 19, "slug": "virtual", "name": "Virtual Hardware & Fault Injection Lab", "tr": "Sanal donanım ve hata enjeksiyonu", "category": "live",
    "summary": "Sanal cihaz+sensör zinciri, ADC nicemleme, gürültü/kayma/doygunluk/kopma, paket kaybı/jitter/gecikme/taşma, hata senaryosu ve sanal-fiziksel karşılaştırma.",
    "view": "canli",
    "features": ["Virtual ESP32", "Virtual Arduino", "Virtual ADS1115", "Virtual NI-DAQ", "Virtual Analog Input", "Virtual Digital Input",
                 "Virtual Piezoelectric Sensor", "Virtual Hall Sensor", "Virtual Accelerometer", "Virtual Gyroscope", "Virtual Temperature Sensor",
                 "Virtual Pressure Sensor", "Virtual Encoder", "Virtual Load Cell", "Adjustable Sample Rate", "ADC Resolution Simulation", "Quantization Noise",
                 "Signal Noise", "Offset Drift", "Gain Error", "Sensor Saturation", "Sensor Disconnection", "Packet Loss", "Timestamp Jitter",
                 "Communication Latency", "Buffer Overflow", "Sampling Instability", "Sensor Response Simulation", "Fault Scenario Builder", "Virtual/Physical Comparison"],
    "tools": [
        {"id": "chain", "title": "Sanal cihaz + sensör zinciri",
         "params": [P.sel("device", "Cihaz", [(k, v[0]) for k, v in DEVICES.items()], "esp32"), P.sel("sensor", "Sensör", [(s, s) for s in SENSORS], "piezo"),
                    P.num("fs", "Örnekleme", 2000, 10, 1e5, "Hz"), P.num("duration", "Süre", 0.5, 0.05, 5, "s"), P.int("bits", "ADC bit (0 = cihaz)", 0, 0, 24),
                    P.num("noise", "Sinyal gürültüsü σ", 0.01, 0, 5, "V"), P.num("drift", "Ofset kayması", 0.0, -5, 5, "V/s"), P.num("gain_err", "Kazanç hatası", 0, -50, 50, "%"),
                    P.num("tau", "Sensör zaman sabiti", 0.002, 0, 5, "s")]},
        {"id": "faults", "title": "Hata senaryosu oluşturucu",
         "params": [P.text("scenario", "Senaryo (t:hata:süre;...)", "0.2:saturation:0.1;0.5:disconnect:0.1;0.8:dropout:0.05"), P.num("fs", "Örnekleme", 2000, 100, 1e5, "Hz"),
                    P.num("duration", "Süre", 1, 0.1, 5, "s")]},
        {"id": "link", "title": "İletişim hataları: kayıp, jitter, gecikme, taşma, kararsız örnekleme",
         "params": [P.num("fs", "Paket hızı", 1000, 10, 5000, "Hz"), P.int("baud", "Baud", 460800, 9600, 4000000), P.num("loss_pct", "Paket kaybı", 2, 0, 50, "%"),
                    P.num("jitter_us", "Zaman damgası jitter", 100, 0, 1e4, "µs"), P.num("latency_ms", "Ek gecikme", 5, 0, 1000, "ms"), P.int("buf_bytes", "TX tamponu", 256, 36, 65536, "bayt"),
                    P.num("duration", "Süre", 2, 0.2, 10, "s")]},
        {"id": "compare", "title": "Sanal / fiziksel karşılaştırma",
         "params": [P.source(default="gen:sine"), P.source("source2", "Fiziksel / referans kaynak", "gen:sine"), *P.gen(), P.num("gain_err", "Sanal kazanç hatası", 3, -50, 50, "%"),
                    P.num("delay_ms", "Sanal gecikme", 1, -100, 100, "ms")]},
    ],
}


def sensor_signal(kind, t, rng):
    if kind == "piezo":
        tl = np.mod(t, 0.25); return 1.5 * np.exp(-30 * tl) * np.sin(2 * np.pi * 180 * tl)
    if kind == "hall":
        return 2.5 + 0.1 * (3 * np.sin(2 * np.pi * 5 * t))
    if kind == "accelerometer":
        return 1.65 + 0.3 * np.sin(2 * np.pi * 25 * t)
    if kind == "gyroscope":
        return 1.65 + 0.2 * np.sin(2 * np.pi * 2 * t)
    if kind == "temperature":
        return 1.0 + 0.01 * (25 + 10 * (1 - np.exp(-t / 0.3)))
    if kind == "pressure":
        return 0.5 + 2.0 * (101.3 + 5 * np.sin(2 * np.pi * 1 * t)) / 700
    if kind == "encoder":
        return (np.floor(np.mod(t * 20, 1) * 4) % 4 >= 2).astype(float) * 3.3
    return 0.02 * (1 + np.sin(2 * np.pi * 0.5 * t) * 0.8)


def adc(v, bits, lo, hi):
    lsb = (hi - lo) / 2 ** bits
    return np.clip(np.round((np.clip(v, lo, hi) - lo) / lsb), 0, 2 ** bits - 1) * lsb + lo, lsb


def run(tool, p, ctx):
    rng = np.random.default_rng(11)
    if tool == "chain":
        name, bits, lo, hi = DEVICES[p["device"]]; bits = int(p["bits"]) or bits
        n = int(p["fs"] * p["duration"]); t = np.arange(n) / p["fs"]
        x = sensor_signal(p["sensor"], t, rng)
        if p["tau"] > 0:
            a = 1 - np.exp(-1 / (p["fs"] * p["tau"])); y = np.empty(n); y[0] = x[0]
            for i in range(1, n):
                y[i] = y[i - 1] + a * (x[i] - y[i - 1])
            x = y
        x = x * (1 + p["gain_err"] / 100) + p["drift"] * t + rng.normal(0, p["noise"], n)
        q, lsb = adc(x, bits, lo, hi); err = q - np.clip(x, lo, hi)
        sat = float(np.mean((x <= lo) | (x >= hi))) * 100
        return R.result(kpis=[R.kpi("Cihaz", name), R.kpi("ADC", bits, "bit"), R.kpi("LSB", lsb * 1e3, "mV"), R.kpi("Nicemleme gürültüsü (rms)", float(err.std()) * 1e3, "mV"),
                              R.kpi("Kuramsal LSB/√12", lsb / np.sqrt(12) * 1e3, "mV"), R.kpi("Doygunluk", sat, "%", "ok" if sat == 0 else "alarm")],
                        charts=[R.line("Sensör → ADC", t, {"analog": x, "nicemlenmiş": q}, "t (s)", "V")], simulated=True)
    if tool == "faults":
        n = int(p["fs"] * p["duration"]); t = np.arange(n) / p["fs"]; v = 1.65 + np.sin(2 * np.pi * 20 * t); out = v.copy(); rows = []
        for item in str(p["scenario"]).split(";"):
            if not item.strip():
                continue
            try:
                a, kind, d = item.split(":"); a, d = float(a), float(d)
            except ValueError:
                raise ValueError(f"Senaryo satırı t:hata:süre olmalı: {item!r}")
            m = (t >= a) & (t < a + d)
            if kind == "saturation":
                out[m] = 3.3
            elif kind == "disconnect":
                out[m] = 0.0
            elif kind == "dropout":
                out[m] = np.nan
            elif kind == "noise":
                out[m] += rng.normal(0, 0.5, m.sum())
            elif kind == "offset":
                out[m] += 0.5
            else:
                raise ValueError(f"Bilinmeyen hata: {kind} (saturation, disconnect, dropout, noise, offset)")
            rows.append([a, kind, d, int(m.sum())])
        det = np.flatnonzero(np.isnan(out)).size
        return R.result(kpis=[R.kpi("Enjekte hata", len(rows)), R.kpi("Kayıp örnek (NaN)", int(det))],
                        charts=[R.line("Hata enjekte sinyal", t, {"ideal": v, "hatalı": out}, "t (s)", "V")],
                        tables=[R.table("Senaryo", ["t (s)", "Hata", "Süre (s)", "Etkilenen örnek"], rows)], simulated=True)
    if tool == "link":
        lk = _daq.simulate_link(p["fs"], int(p["baud"]), p["duration"], int(p["buf_bytes"]), p["loss_pct"] / 100, 0, 0, p["jitter_us"], p["latency_ms"] * 1e3, 2)
        a = _daq.analyze_rx(lk["rx"]); ts = np.diff(a["ts_us"]) * 1e-3
        return R.result(kpis=[R.kpi("Gönderilen", lk["n_sent"]), R.kpi("Alınan", a["received"]), R.kpi("Paket kaybı", 100 * (lk["n_sent"] - a["received"]) / lk["n_sent"], "%"),
                              R.kpi("Tampon taşması", lk["dropped_buffer"]), R.kpi("Damga jitter σ", float(np.std(ts - 1000 / p["fs"]) * 1e3), "µs"),
                              R.kpi("Toplam gecikme", float(np.mean(a["arr"] - a["seqs"] / p["fs"]) * 1e3), "ms")],
                        charts=[R.line("Örnekler arası damga farkı", np.arange(len(ts)), {"ms": ts}, "paket", "ms")], simulated=True)
    if tool == "compare":
        from backend.suite import signals
        a = ctx.signal(p, "source2"); kind = str(p["source"]).replace("gen:", "")
        t, v, _ = signals.generate(kind, {**{k: p.get(k) for k in ("freq", "amp", "noise", "duration", "fs")}, "seed": 5}) if str(p["source"]).startswith("gen:") else (a["t"], a["v"], a["fs"])
        vv = np.interp(t - p["delay_ms"] * 1e-3, t, v) * (1 + p["gain_err"] / 100); n = min(len(vv), len(a["v"])); x, y = a["v"][:n], vv[:n]
        k = np.polyfit(x, y, 1)
        return R.result(kpis=[R.kpi("RMSE", float(np.sqrt(np.mean((y - x) ** 2)))), R.kpi("Korelasyon", float(np.corrcoef(x, y)[0, 1])), R.kpi("Kazanç oranı", float(k[0])),
                              R.kpi("Ofset", float(k[1]))], charts=[R.line("Sanal vs referans", a["t"][:n], {"referans": x, "sanal": y}, "t (s)", "")], simulated=True)
    raise KeyError(tool)
