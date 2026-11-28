"""09 — Timebase & Synchronization Manager."""
import time

import numpy as np

from backend.lab import dsp
from backend.suite.contract import P, R

MODULE = {
    "id": 9, "slug": "timebase", "name": "Timebase & Synchronization Manager", "tr": "Zaman tabanı ve senkronizasyon", "category": "daq",
    "summary": "Yazılım/donanım zaman damgası karşılaştırması, saat kayması ve ofset kestirimi, ortak zaman tabanına hizalama ve tanılama.",
    "features": ["hw:Hardware Timestamp", "Software Timestamp", "Monotonic Clock", "Common Timebase", "Device Clock Monitoring",
                 "Clock Drift Detection", "Clock Offset Estimation", "Timestamp Alignment", "hw:External Trigger Synchronization",
                 "hw:Shared Start Trigger", "hw:PPS Support", "hw:GPS Time Reference", "hw:IEEE 1588 PTP Integration",
                 "Resampling Alignment", "Asynchronous Channel Alignment", "Time Synchronization Diagnostics"],
    "tools": [
        {"id": "clock", "title": "Saat kayması ve ofset kestirimi",
         "params": [P.num("drift_ppm", "Cihaz saat kayması", 50, -2000, 2000, "ppm"), P.num("offset_ms", "Başlangıç ofseti", 12.5, -1e4, 1e4, "ms"),
                    P.num("hw_jitter_us", "Donanım damgası jitter σ", 2, 0, 1e4, "µs"), P.num("sw_jitter_us", "Yazılım damgası jitter σ", 800, 0, 1e5, "µs"),
                    P.num("fs", "Paket hızı", 100, 1, 1e4, "Hz"), P.num("duration", "Süre", 20, 1, 3600, "s"),
                    P.num("drift_alarm_ppm", "Kayma alarmı", 100, 0.1, 1e4, "ppm")]},
        {"id": "align", "title": "Ortak zaman tabanı ve asenkron kanal hizalama",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci kanal", "gen:sine"), *P.gen(),
                    P.num("delay_ms", "İkinci kanal gecikmesi", 3.0, -500, 500, "ms"), P.num("fs2", "İkinci kanal örnekleme", 1300, 1, 1e6, "Hz"),
                    P.num("fs_common", "Ortak fs", 1000, 1, 1e6, "Hz")]},
        {"id": "sync", "title": "Ortak başlangıç tetiği ve PPS simülasyonu",
         "params": [P.num("fs", "Örnekleme", 10000, 100, 1e6, "Hz"), P.num("start_latency_us", "Başlatma gecikmesi σ", 200, 0, 1e5, "µs"),
                    P.num("pps_drift_ppm", "PPS ile ölçülen saat kayması", 20, -500, 500, "ppm"), P.int("pps_n", "PPS sayısı", 30, 3, 600)]},
        {"id": "diagnostics", "title": "Zaman senkronizasyon tanılaması",
         "params": [P.text("timestamps", "Zaman damgaları (s, virgüllü; boş=simüle)", ""), P.num("fs", "Beklenen hız", 100, 1, 1e5, "Hz"),
                    P.num("gap_factor", "Boşluk eşiği (× periyot)", 1.5, 1.01, 100), P.bool("inject", "Simülede hata enjekte et", True)]},
    ],
}


def run(tool, p, ctx):
    rng = np.random.default_rng(7)
    if tool == "clock":
        n = int(p["fs"] * p["duration"]); host = np.arange(n) / p["fs"]
        dev = host * (1 + p["drift_ppm"] * 1e-6) + p["offset_ms"] * 1e-3 + rng.normal(0, p["hw_jitter_us"] * 1e-6, n)
        sw = host + rng.normal(0, p["sw_jitter_us"] * 1e-6, n)
        # cihaz saatini yazılım damgasına göre doğrusal modelle: dev = (1+d)·sw + off
        A = np.vstack([sw, np.ones(n)]).T; (slope, off), *_ = np.linalg.lstsq(A, dev, rcond=None)
        drift = (slope - 1) * 1e6; resid = dev - (slope * sw + off)
        mono = [time.monotonic() for _ in range(2000)]; res = np.diff(mono); res = res[res > 0]
        alarm = abs(drift) > p["drift_alarm_ppm"]
        return R.result(
            kpis=[R.kpi("Kestirilen kayma", drift, "ppm", "alarm" if alarm else "ok"), R.kpi("Kestirilen ofset", off * 1e3, "ms"),
                  R.kpi("Donanım damgası jitter", float(np.std(dev - (np.polyval(np.polyfit(host, dev, 1), host))) * 1e6), "µs"),
                  R.kpi("Yazılım damgası jitter", float(np.std(sw - host) * 1e6), "µs"),
                  R.kpi("Monotonik saat çözünürlüğü", float(res.min() * 1e9) if len(res) else None, "ns"),
                  R.kpi("Monotonik", "evet" if np.all(np.diff(mono) >= 0) else "HAYIR", "", "ok")],
            charts=[R.line("Saat sapması (cihaz − yazılım)", host, {"sapma (ms)": (dev - sw) * 1e3}, "t (s)", "ms"),
                    R.line("Doğrusal modelden kalıntı", host, {"kalıntı (µs)": resid * 1e6}, "t (s)", "µs")],
            notes=["Donanım damgası cihaz saatinden (kayma+ofset), yazılım damgası ana makine varış zamanından gelir (jitter büyük).",
                   "Gerçek cihaz saati donanım gerektirir; burada cihaz saati sanal modeldir."], simulated=True)
    if tool == "align":
        a, b = ctx.signal(p), ctx.signal(p, "source2")
        tb = np.arange(int(p["fs2"] * p["duration"])) / p["fs2"]
        if str(p["source2"]).startswith("gen:"):        # gecikmeli ve farklı hızda ikinci kanal (aynı sentetik tür, gecikmeli)
            from backend.suite import signals
            kind = str(p["source2"]).replace("gen:", "")
            q = {**{k: p.get(k) for k in ("freq", "amp", "noise", "duration")}, "fs": p["fs2"]}
            t0, v0, _ = signals.generate(kind, q)
            vb = np.interp(t0 - p["delay_ms"] * 1e-3, t0, v0); tb = t0
        else:
            vb, tb = b["v"], b["t"] + p["delay_ms"] * 1e-3
        out = dsp.common_timeline({"a": (a["t"], a["v"]), "b": (tb, vb)}, float(p["fs_common"]))
        ga, gb = out["channels"]["a"], out["channels"]["b"]
        if len(ga) < 16:
            raise ValueError("Ortak zaman aralığı çok kısa.")
        xc = np.correlate(gb - gb.mean(), ga - ga.mean(), "full"); lag = (np.argmax(xc) - (len(ga) - 1)) / p["fs_common"]
        k = int(round(-lag * p["fs_common"])); gb_al = np.roll(gb, k)
        m = slice(abs(k) + 1, len(ga) - abs(k) - 1)
        return R.result(
            kpis=[R.kpi("Ortak fs", p["fs_common"], "Hz"), R.kpi("Kestirilen gecikme", lag * 1e3, "ms"), R.kpi("Uygulanan düzeltme", k / p["fs_common"] * 1e3, "ms"),
                  R.kpi("Hizalama sonrası ρ", float(np.corrcoef(ga[m], gb_al[m])[0, 1]))],
            charts=[R.line("Hizalamadan önce (ortak ızgara)", out["t"], {"a": ga, "b": gb}, "t (s)", ""),
                    R.line("Hizalamadan sonra", out["t"], {"a": ga, "b": gb_al}, "t (s)", "")],
            notes=["Kanallar ortak ızgaraya (backend/lab/dsp.common_timeline) yeniden örneklenir; gecikme çapraz ilintiyle kestirilir (örnek ızgarası çözünürlüğü)."],
            simulated=a["simulated"] or b["simulated"])
    if tool == "sync":
        fs = p["fs"]; n = 400
        latency = rng.normal(0, p["start_latency_us"] * 1e-6, 2)
        t = np.arange(n) / fs; edge_t = 0.005
        d1 = (t >= edge_t + latency[0]).astype(float); d2 = (t >= edge_t + latency[1]).astype(float)
        i1, i2 = int(np.argmax(d1 > 0.5)), int(np.argmax(d2 > 0.5)); skew = i2 - i1
        pps_s = np.arange(int(p["pps_n"])) * (1 + p["pps_drift_ppm"] * 1e-6) + rng.normal(0, 2e-7, int(p["pps_n"]))
        est = (np.polyfit(np.arange(len(pps_s)), pps_s, 1)[0] - 1) * 1e6
        return R.result(
            kpis=[R.kpi("Başlatma farkı (örnek)", skew, "örnek"), R.kpi("Başlatma farkı", skew / fs * 1e6, "µs"),
                  R.kpi("PPS ile kestirilen kayma", est, "ppm"), R.kpi("PPS ayarı", p["pps_drift_ppm"], "ppm")],
            charts=[R.line("Ortak tetik kenarı (iki cihaz)", t[:60], {"cihaz 1": d1[:60], "cihaz 2": d2[:60]}, "t (s)", "", kind="step")],
            notes=["Simülasyon: iki cihazın ortak tetik kenarına göre başlangıç farkı kenar örneğinden ölçülür; PPS aralıklarından saat kayması doğrusal uyumla bulunur.",
                   "Gerçek harici tetik/PPS/GPS/PTP girişi donanım gerektirir."], simulated=True)
    if tool == "diagnostics":
        txt = str(p["timestamps"]).strip(); dt0 = 1 / p["fs"]
        if txt:
            try:
                ts = np.array([float(x) for x in txt.split(",") if x.strip()])
            except ValueError:
                raise ValueError("Zaman damgaları sayı olmalı.")
            sim = False
        else:
            ts = np.arange(500) * dt0 + rng.normal(0, dt0 * 0.02, 500)
            if p["inject"]:
                ts[200:] += 5 * dt0; ts[350] = ts[349] - dt0 * 0.5; ts[420:] -= 0.2 * dt0
            sim = True
        if len(ts) < 3:
            raise ValueError("En az 3 zaman damgası gerekir.")
        d = np.diff(ts); step = np.median(d); rows = []
        for i, x in enumerate(d):
            if x <= 0:
                rows.append([i + 1, ts[i + 1], "GERİ/TEKRAR", x * 1e3])
            elif x > p["gap_factor"] * step:
                rows.append([i + 1, ts[i + 1], f"BOŞLUK ({int(round(x / step)) - 1} örnek)", x * 1e3])
        return R.result(kpis=[R.kpi("Medyan periyot", step * 1e3, "ms"), R.kpi("Kestirilen fs", 1 / step, "Hz"), R.kpi("Jitter σ", float(np.std(d[(d > 0) & (d < p['gap_factor'] * step)]) * 1e6), "µs"),
                              R.kpi("Anormallik", len(rows), "", "ok" if not rows else "alarm")],
                        charts=[R.line("Örnekler arası süre", np.arange(len(d)), {"Δt (ms)": d * 1e3}, "örnek", "ms")],
                        tables=[R.table("Anormallikler", ["İndeks", "Zaman (s)", "Tür", "Δt (ms)"], rows)], simulated=sim)
    raise KeyError(tool)
