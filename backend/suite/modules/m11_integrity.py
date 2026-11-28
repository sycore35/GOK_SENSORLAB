"""11 — DAQ Integrity Monitor."""
import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _daq

MODULE = {
    "id": 11, "slug": "integrity", "name": "DAQ Integrity Monitor", "tr": "DAQ bütünlük izleyici", "category": "daq",
    "summary": "Seri veri akışı takibi (paket kaybı, çift paket, sıra no, CRC, zaman boşluğu) ile sinyal ve tampon sağlığı, bütünlük skoru ve hata günlüğü.",
    "features": ["Dropped Sample Detection", "Packet Loss Detection", "Duplicate Packet Detection", "Sequence Number Validation",
                 "CRC Error Detection", "Timestamp Gap Detection", "ADC Saturation Detection", "Signal Clipping Detection",
                 "Open Circuit Detection", "Short Circuit Detection", "Sensor Disconnection Detection", "Buffer Overflow Detection",
                 "Buffer Underflow Detection", "Communication Timeout", "Data Continuity Monitoring", "Noise Floor Monitoring",
                 "DC Offset Drift Monitoring", "Channel Health Indicators", "Measurement Integrity Score", "Automatic Error Logging"],
    "tools": [
        {"id": "packets", "title": "Seri veri akışı takibi (sanal akış)",
         "params": [P.num("fs", "Paket hızı", 1000, 10, 5000, "Hz"), P.int("baud", "Baud", 460800, 9600, 4000000), P.num("duration", "Süre", 2, 0.2, 10, "s"),
                    P.num("loss_pct", "Rastgele kayıp", 1.0, 0, 50, "%"), P.num("dup_pct", "Çift paket", 0.3, 0, 20, "%"),
                    P.num("crc_pct", "Bozuk paket", 0.5, 0, 20, "%"), P.num("timeout_ms", "İletişim zaman aşımı", 5, 1, 1000, "ms"),
                    P.int("buf_bytes", "TX tamponu", 256, 36, 65536, "bayt"), P.int("seed", "Tohum", 1, 0, 9999)]},
        {"id": "signal", "title": "Sinyal sağlığı (doygunluk, kırpılma, açık/kısa devre, gürültü, DC kayması)",
         "params": [P.source(default="gen:sine"), *P.gen(),
                    P.sel("fault", "Enjekte edilen hata", [("none", "Yok"), ("saturate", "ADC doygunluğu"), ("clip", "Kırpılma"), ("open", "Açık devre"),
                                                           ("short", "Kısa devre"), ("disconnect", "Sensör kopması"), ("drift", "DC kayması")], "none"),
                    P.num("vmin", "ADC min", 0, -100, 100, "V"), P.num("vmax", "ADC max", 3.3, -100, 100, "V"), P.int("bits", "ADC bit", 12, 4, 24),
                    P.num("drift_alarm", "DC kayma alarmı", 0.05, 0, 100, "V/dak")]},
        {"id": "buffers", "title": "Tampon taşması/boşalması ve iletişim zaman aşımı",
         "params": [P.num("prod_rate", "Üretici hızı", 1000, 1, 1e6, "örnek/s"), P.num("cons_rate", "Tüketici hızı", 900, 1, 1e6, "örnek/s"),
                    P.int("capacity", "Tampon", 500, 1, 10 ** 6, "örnek"), P.num("duration", "Süre", 5, 0.5, 100, "s"),
                    P.num("stall_start", "Veri kesilmesi başlangıcı", 3, 0, 100, "s"), P.num("stall_len", "Kesinti süresi", 0.5, 0, 50, "s"),
                    P.num("timeout_s", "Zaman aşımı", 0.2, 0.01, 10, "s")]},
        {"id": "score", "title": "Kanal sağlığı ve ölçüm bütünlüğü skoru", "mutates": True,
         "params": [P.source(default="gen:sine"), *P.gen(), P.num("vmin", "ADC min", -5, -100, 100, "V"), P.num("vmax", "ADC max", 5, -100, 100, "V"),
                    P.bool("log", "Hataları günlüğe yaz", False)]},
    ],
}


def apply_fault(v, fault, vmin, vmax, rng):
    v = np.asarray(v, float).copy(); n = len(v); mid = (vmin + vmax) / 2; half = (vmax - vmin) / 2
    if fault == "saturate":
        v = mid + (v - v.mean()) * 5 * half / (np.max(np.abs(v - v.mean())) or 1)
        return np.clip(v, vmin, vmax)
    if fault == "clip":
        v = mid + (v - v.mean()) / (np.max(np.abs(v - v.mean())) or 1) * half * 0.9
        return np.clip(v, mid - 0.4 * half, mid + 0.4 * half)
    if fault == "open":
        return vmax - 0.003 * half + rng.normal(0, 0.001 * half, n)
    if fault == "short":
        return rng.normal(0, 0.0005 * half, n) + vmin
    if fault == "disconnect":
        k = n // 2
        out = mid + (v - v.mean()) / (np.max(np.abs(v - v.mean())) or 1) * 0.6 * half
        out[k:] = mid + rng.normal(0, 0.0005 * half, n - k)
        return out
    if fault == "drift":
        return mid + (v - v.mean()) / (np.max(np.abs(v - v.mean())) or 1) * 0.3 * half + np.linspace(0, 0.3 * half, n)
    return mid + (v - v.mean()) / (np.max(np.abs(v - v.mean())) or 1) * 0.6 * half


def signal_checks(v, fs, vmin, vmax, bits):
    """-> dict bulgular. v gerilim (ADC girişi, V)."""
    n = len(v); full = vmax - vmin; lsb = full / 2 ** bits
    codes = np.clip(np.round((v - vmin) / lsb), 0, 2 ** bits - 1)
    sat = float(np.mean((codes <= 0) | (codes >= 2 ** bits - 1)))
    mx, mn = v.max(), v.min()
    flat_hi = np.mean(np.isclose(v, mx, atol=lsb * 0.5)); flat_lo = np.mean(np.isclose(v, mn, atol=lsb * 0.5))
    clip = float(max(flat_hi, flat_lo)) if (flat_hi > 0.02 or flat_lo > 0.02) and sat < 0.5 else 0.0
    sd = float(np.std(v)); mean = float(np.mean(v))
    near_rail_hi = (vmax - mean) < 0.02 * full; near_rail_lo = (mean - vmin) < 0.02 * full
    open_c = bool(sd < 0.01 * full and near_rail_hi)
    short_c = bool(sd < 0.01 * full and near_rail_lo)
    h = n // 2; sd1 = float(np.std(v[:h])); sd2 = float(np.std(v[h:]))
    disc = bool(sd1 > 0.01 * full and sd2 < 0.05 * sd1)
    noise = float(np.std(np.diff(v)) / np.sqrt(2))
    k = 10; seg = n // k
    mm = np.array([v[i * seg:(i + 1) * seg].mean() for i in range(k)]); tt = np.arange(k) * seg / fs / 60
    drift = float(np.polyfit(tt, mm, 1)[0]) if seg > 1 else 0.0
    return {"sat": sat, "clip": clip, "open": open_c, "short": short_c, "disc": disc, "noise": noise, "drift": drift, "lsb": lsb, "std": sd}


def run(tool, p, ctx):
    if tool == "packets":
        lk = _daq.simulate_link(p["fs"], int(p["baud"]), p["duration"], int(p["buf_bytes"]), p["loss_pct"] / 100, p["crc_pct"] / 100, p["dup_pct"] / 100,
                                seed=int(p["seed"]))
        a = _daq.analyze_rx(lk["rx"]); n = lk["n_sent"]
        lost = n - a["received"]
        step = 1 / p["fs"]; ts = a["ts_us"] * 1e-6
        gaps = np.flatnonzero(np.diff(ts) > 1.5 * step) if len(ts) > 2 else []
        arr_gap = np.flatnonzero(np.diff(a["arr"]) > p["timeout_ms"] * 1e-3) if len(a["arr"]) > 2 else []
        rows = [[f"{g[0]}…{g[1]}", g[1] - g[0] + 1] for g in a["gaps"][:30]]
        ok = lost == 0 and a["crc_bad"] == 0
        return R.result(
            kpis=[R.kpi("Gönderilen", n), R.kpi("Geçerli alınan", a["received"]), R.kpi("Paket kaybı", 100 * lost / n, "%", "ok" if lost == 0 else "alarm"),
                  R.kpi("Çift paket", a["dups"], "", "ok" if not a["dups"] else "warn"), R.kpi("CRC hatası", a["crc_bad"], "", "ok" if not a["crc_bad"] else "alarm"),
                  R.kpi("Sıra no boşluğu", a["missing"]), R.kpi("TX tamponu taşması", lk["dropped_buffer"], "", "ok" if not lk["dropped_buffer"] else "alarm"),
                  R.kpi("Zaman damgası boşluğu", len(gaps)), R.kpi("İletişim zaman aşımı", len(arr_gap), "", "ok" if not len(arr_gap) else "warn"),
                  R.kpi("Süreklilik", "bozuk" if not ok else "sürekli", "", "ok" if ok else "alarm")],
            tables=[R.table("Sıra numarası boşlukları", ["Eksik sıra", "Adet"], rows)],
            charts=[R.line("Hat doluluğu (TX tamponu)", np.arange(len(lk["usage"][:2000])) / p["fs"], {"bayt": lk["usage"][:2000]}, "t (s)", "bayt")],
            notes=["Sanal akış: S2 çerçevesi + XOR sağlama; CRC alanı bu araçta XOR sağlamadır (CRC-8 değil).",
                   "Sondaki kayıplar sıra no boşluğu olarak görünmez; kayıp = gönderilen − alınan."], simulated=True)
    if tool == "signal":
        rng = np.random.default_rng(3)
        s = ctx.signal(p)
        v = apply_fault(s["v"], p["fault"], p["vmin"], p["vmax"], rng) if p["fault"] != "none" or s["simulated"] else s["v"]
        c = signal_checks(v, s["fs"], p["vmin"], p["vmax"], int(p["bits"]))
        f = lambda cond: "alarm" if cond else "ok"
        return R.result(
            kpis=[R.kpi("ADC doygunluğu", c["sat"] * 100, "%", f(c["sat"] > 0.001)), R.kpi("Kırpılma", c["clip"] * 100, "%", f(c["clip"] > 0)),
                  R.kpi("Açık devre", "EVET" if c["open"] else "hayır", "", f(c["open"])), R.kpi("Kısa devre", "EVET" if c["short"] else "hayır", "", f(c["short"])),
                  R.kpi("Sensör kopması", "EVET" if c["disc"] else "hayır", "", f(c["disc"])), R.kpi("Gürültü tabanı", c["noise"] * 1e3, "mV_rms"),
                  R.kpi("DC kayması", c["drift"], "V/dak", f(abs(c["drift"]) > p["drift_alarm"])), R.kpi("ADC LSB", c["lsb"] * 1e3, "mV")],
            charts=[R.line("Sinyal (ADC girişi)", s["t"], {"v (V)": v}, "t (s)", "V")], simulated=s["simulated"],
            notes=["Açık/kısa devre sezgiseldir: sinyal ray'e yakın ve σ < %1 FS iken. Kopma: ikinci yarıda σ, ilk yarının %5'inin altına düşer."])
    if tool == "buffers":
        dt = 1e-3; fill = 0.0; ov = un = to = 0; last_rx = 0.0; t = 0.0; stalled = False; tos = []
        fills = []; ts = []
        while t < p["duration"]:
            inflow = p["prod_rate"] * dt if not (p["stall_start"] <= t < p["stall_start"] + p["stall_len"]) else 0.0
            if inflow > 0:
                last_rx = t
            elif t - last_rx > p["timeout_s"] and not stalled:
                to += 1; stalled = True; tos.append(round(t, 3))
            if inflow > 0:
                stalled = False
            fill += inflow
            if fill > p["capacity"]:
                ov += fill - p["capacity"]; fill = p["capacity"]
            out = p["cons_rate"] * dt
            if fill >= out:
                fill -= out
            else:
                un += 1; fill = 0.0
            fills.append(fill); ts.append(t); t += dt
        return R.result(kpis=[R.kpi("Taşan örnek", int(ov), "", "ok" if ov == 0 else "alarm"), R.kpi("Boşalma (underflow) olayı", un, "ms-adım", "ok" if un == 0 else "warn"),
                              R.kpi("Zaman aşımı", to, "", "ok" if to == 0 else "alarm")],
                        charts=[R.line("Tampon doluluğu", ts, {"örnek": fills}, "t (s)", "örnek")],
                        tables=[R.table("Zaman aşımı anları", ["t (s)"], [[x] for x in tos])],
                        notes=["1 ms adımlı simülasyon; üretici < tüketici ise underflow, üretici > tüketici ise taşma."], simulated=True)
    if tool == "score":
        s = ctx.signal(p); v = s["v"]; t = s["t"]
        if str(p["source"]).startswith("gen:"):
            v = apply_fault(v, "none", p["vmin"], p["vmax"], np.random.default_rng(1))
        c = signal_checks(v, s["fs"], p["vmin"], p["vmax"], 12)
        dt = np.diff(t); step = np.median(dt); miss = int(np.sum(np.round(dt[dt > 1.5 * step] / step) - 1)) if len(dt) else 0
        pen = {"örnek kaybı": min(40, 100 * miss / len(t) * 4), "ADC doygunluğu": min(25, c["sat"] * 500), "kırpılma": min(20, c["clip"] * 200),
               "açık/kısa/kopma": 30 if (c["open"] or c["short"] or c["disc"]) else 0}
        score = max(0.0, 100 - sum(pen.values()))
        errs = [k for k, x in pen.items() if x > 0]
        if p["log"] and errs:
            for e in errs:
                ctx.store("integrity_log").add({"kanal": s["name"], "hata": e, "skor": score})
        return R.result(kpis=[R.kpi("Bütünlük skoru", score, "/100", "ok" if score >= 90 else ("warn" if score >= 70 else "alarm")), R.kpi("Kayıp örnek", miss),
                              R.kpi("Gürültü tabanı", c["noise"], s["unit"]), R.kpi("Kanal durumu", "SAĞLIKLI" if not errs else "SORUNLU", "", "ok" if not errs else "alarm")],
                        tables=[R.table("Ceza kalemleri", ["Kalem", "Ceza"], [[k, x] for k, x in pen.items()]),
                                R.table("Hata günlüğü", ["Zaman", "Kanal", "Hata", "Skor"], [[r["created"], r["kanal"], r["hata"], r["skor"]] for r in ctx.store("integrity_log").all()[-20:]])],
                        notes=["Skor = 100 − (örnek kaybı + doygunluk + kırpılma + arıza cezaları)."], simulated=s["simulated"])
    raise KeyError(tool)
