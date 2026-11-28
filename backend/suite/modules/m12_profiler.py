"""12 — Acquisition Performance Profiler."""
import json
import os
import tempfile
import time

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _daq

MODULE = {
    "id": 12, "slug": "profiler", "name": "Acquisition Performance Profiler", "tr": "Edinim performans profilleyici", "category": "daq",
    "summary": "460800 baud @ 1000 Hz bütçe testi (teorik paket hızı, ölçülen kayıp), örnekleme kararlılığı, gecikmeler, disk/CPU/RAM ve benchmark raporu.",
    "features": ["Gerçek örnekleme hızı", "Hedef örnekleme hızı", "Örnekleme kararlılığı", "ADC conversion timing", "UART aktarım hızı",
                 "Paket başına byte sayısı", "Paket geliş aralığı", "Paket kaybı oranı", "Serial buffer kullanımı", "Queue latency",
                 "Acquisition latency", "Processing latency", "Recording throughput", "Disk write speed", "plan:Grafik FPS",
                 "plan:Grafik güncelleme gecikmesi", "CPU kullanımı", "RAM kullanımı", "Çoklu kanal performansı",
                 "plan:Uzun süreli stress test", "Benchmark raporu"],
    "tools": [
        {"id": "budget", "title": "Seri bütçe testi (baud / 10 bit / paket baytı)",
         "params": [P.int("baud", "Baud", 460800, 1200, 12000000), P.num("fs", "Hedef paket/örnekleme hızı", 1000, 1, 100000, "Hz"),
                    P.int("pkt_bytes", "Paket baytı (0 = S2 çerçevesinden)", 0, 0, 4096), P.num("duration", "Test süresi", 3, 0.2, 10, "s"),
                    P.int("buf_bytes", "TX/seri tampon", 256, 16, 65536, "bayt"), P.num("adc_fs", "ADC gerçek hızı (cihazdan bildirilen)", 1000, 1, 1e6, "Hz"),
                    P.num("loss_pct", "Rastgele hat kaybı", 0, 0, 50, "%"), P.int("seed", "Tohum", 1, 0, 9999)]},
        {"id": "timing", "title": "Örnekleme kararlılığı ve ADC dönüşüm süresi",
         "params": [P.source(default="gen:sine"), *P.gen(), P.num("jitter_us", "Sentetik damga jitter σ", 30, 0, 1e5, "µs"),
                    P.num("conv_us", "ADC dönüşüm süresi", 20, 0.1, 1e5, "µs"), P.num("overhead_us", "Okuma/gönderme ek süresi", 100, 0, 1e6, "µs")]},
        {"id": "host", "title": "Ana makine: CPU, RAM, disk, işleme ve kayıt",
         "params": [P.int("samples", "Test örnek sayısı", 100000, 1000, 2000000), P.int("disk_kib", "Disk testi", 512, 16, 8192, "KiB")]},
        {"id": "stress", "title": "Çoklu kanal kıyaslaması (kısa)",
         "params": [P.num("fs", "Kanal başına hız", 10000, 100, 1e6, "Hz"), P.num("seconds", "Veri süresi / deneme", 1, 0.1, 5, "s"),
                    P.text("channels", "Kanal sayıları", "1,2,4,8")]},
        {"id": "report", "title": "Benchmark raporu",
         "params": [P.int("baud", "Baud", 460800, 1200, 12000000), P.num("fs", "Hedef hız", 1000, 1, 100000, "Hz")]},
    ],
}


def _budget(p):
    pkt = int(p["pkt_bytes"]) or _daq.typical_packet_bytes()
    rate = p["baud"] / 10.0
    max_pps = rate / pkt
    lk = _daq.simulate_link(p["fs"], int(p["baud"]), p["duration"], int(p["buf_bytes"]), p["loss_pct"] / 100, seed=int(p["seed"]))
    a = _daq.analyze_rx(lk["rx"])
    lost = lk["n_sent"] - a["received"]
    arr = np.diff(a["arr"]) if len(a["arr"]) > 2 else np.array([0.0])
    return pkt, rate, max_pps, lk, a, lost, arr


def _host(n, disk_kib):
    out = {}
    try:
        import psutil
        out["cpu"] = psutil.cpu_percent(interval=0.05); out["ram"] = psutil.virtual_memory().percent
    except Exception:
        out["cpu"] = out["ram"] = None
    x = np.random.default_rng(0).standard_normal(n)
    t0 = time.perf_counter(); np.abs(np.fft.rfft(x)); out["fft_ms"] = (time.perf_counter() - t0) * 1e3
    data = np.random.default_rng(1).bytes(disk_kib * 1024)
    with tempfile.NamedTemporaryFile(delete=True) as f:
        t0 = time.perf_counter(); f.write(data); f.flush(); os.fsync(f.fileno()); out["disk_mibs"] = disk_kib / 1024 / max(time.perf_counter() - t0, 1e-9)
    with tempfile.TemporaryDirectory() as d:
        t0 = time.perf_counter(); np.savez_compressed(os.path.join(d, "r.npz"), v=x); dt = max(time.perf_counter() - t0, 1e-9)
        out["rec_sps"] = n / dt
    t0 = time.perf_counter(); json.dumps(x[:1500].tolist()); out["serialize_ms"] = (time.perf_counter() - t0) * 1e3
    return out


def run(tool, p, ctx):
    if tool == "budget":
        pkt, rate, max_pps, lk, a, lost, arr = _budget(p)
        util = p["fs"] / max_pps * 100; loss = 100 * lost / lk["n_sent"]
        need = p["fs"] * pkt * 10
        return R.result(
            kpis=[R.kpi("Paket baytı", pkt, "B"), R.kpi("UART bayt hızı", rate, "B/s"), R.kpi("Teorik azami paket hızı", max_pps, "paket/s"),
                  R.kpi("Hedef hız", p["fs"], "Hz"), R.kpi("Hat kullanımı", util, "%", "ok" if util < 80 else ("warn" if util <= 100 else "alarm")),
                  R.kpi("Gereken en düşük baud", need, "baud"), R.kpi("Ölçülen paket kaybı", loss, "%", "ok" if loss < 0.01 else "alarm"),
                  R.kpi("Seri tampon azami", float(lk["usage"].max()), "B"), R.kpi("Tampon kullanımı", float(lk["usage"].max()) / p["buf_bytes"] * 100, "%"),
                  R.kpi("Ort. kuyruk gecikmesi", float(lk["latency_s"].mean() * 1e3) if len(lk["latency_s"]) else 0, "ms"),
                  R.kpi("Geliş aralığı (ort ± σ)", f"{arr.mean() * 1e3:.3f} ± {arr.std() * 1e3:.3f}", "ms"), R.kpi("ADC gerçek hızı (bildirilen)", p["adc_fs"], "Hz")],
            charts=[R.line("Paket geliş aralığı", np.arange(len(arr[:1000])), {"ms": arr[:1000] * 1e3}, "paket", "ms")],
            tables=[R.table("Bütçe", ["Alan", "Değer"], [["Formül", "baud / 10 bit / paket_bayt"], ["Örnek paket", f"{pkt} bayt (S2 + *XX sağlama)"],
                                                           ["Gönderilen", lk["n_sent"]], ["Alınan", a["received"]], ["Hat tamponu taşması", lk["dropped_buffer"]]])],
            notes=["Seri aktarım hızı (paket/s), ADC'nin gerçek örnekleme hızından ayrı bir niceliktir: ADC daha hızlıysa fazla örnek firmware'de elenir, paket hızını hat belirler.",
                   "Ölçülen paket kaybı sanal seri akış simülasyonundan gelir (donanım ölçümü değildir)."], simulated=True)
    if tool == "timing":
        rng = np.random.default_rng(5); s = ctx.signal(p); t = np.asarray(s["t"], float)
        if str(p["source"]).startswith("gen:"):
            t = t + rng.normal(0, p["jitter_us"] * 1e-6, len(t)); t = np.sort(t)
        d = np.diff(t); fs_act = 1 / np.mean(d); jit = float(np.std(d) * 1e6)
        tgt = float(p["fs"]) if str(p["source"]).startswith("gen:") else float(ctx.engine.channel_fs(str(p["source"])[5:]))
        maxrate = 1e6 / (p["conv_us"] + p["overhead_us"])
        hist, edges = np.histogram(d * 1e3, bins=30)
        return R.result(
            kpis=[R.kpi("Hedef örnekleme", tgt, "Hz"), R.kpi("Gerçek örnekleme", fs_act, "Hz"), R.kpi("Hata", (fs_act - tgt) / tgt * 100, "%"),
                  R.kpi("Kararlılık (Δt σ)", jit, "µs"), R.kpi("Δt p99", float(np.percentile(d, 99) * 1e3), "ms"),
                  R.kpi("ADC dönüşüm süresi", p["conv_us"], "µs"), R.kpi("ADC döngü tavanı", maxrate, "Hz", "ok" if maxrate >= tgt else "alarm")],
            charts=[R.bar("Δt dağılımı", [f"{e:.3f}" for e in edges[:-1]], hist, "ms", "adet")],
            notes=["Tavan = 1/(dönüşüm + ek süre); gerçek cihazda dönüşüm süresi donanımda ölçülmelidir (burada girilen değer)."], simulated=s["simulated"])
    if tool == "host":
        h = _host(int(p["samples"]), int(p["disk_kib"]))
        return R.result(kpis=[R.kpi("CPU", h["cpu"], "%"), R.kpi("RAM", h["ram"], "%"), R.kpi("İşleme gecikmesi (FFT)", h["fft_ms"], "ms"),
                              R.kpi("Disk yazma", h["disk_mibs"], "MiB/s"), R.kpi("Kayıt verimi (npz sıkıştırmalı)", h["rec_sps"], "örnek/s"),
                              R.kpi("Grafik verisi serileştirme", h["serialize_ms"], "ms")],
                        notes=["Ölçümler bu makinede anlık alınır. Tarayıcı grafik FPS'i ve çizim gecikmesi tarayıcıda ölçülür (bu araç ölçmez)."])
    if tool == "stress":
        try:
            ns = [int(x) for x in str(p["channels"]).split(",") if x.strip()]
        except ValueError:
            raise ValueError("Kanal sayıları tamsayı olmalı.")
        rows = []
        for n in ns:
            m = int(p["fs"] * p["seconds"]); x = np.random.default_rng(0).standard_normal((n, m))
            t0 = time.perf_counter()
            np.abs(np.fft.rfft(x, axis=1)); x.mean(1); x.std(1); np.sqrt((x ** 2).mean(1))
            dt = max(time.perf_counter() - t0, 1e-9)
            need = n * p["fs"]; got = n * m / dt
            rows.append([n, need, got, got / need, dt * 1e3])
        return R.result(kpis=[R.kpi("En çok kanal", ns[-1]), R.kpi("En düşük yük payı", min(r[3] for r in rows), "×", "ok" if min(r[3] for r in rows) >= 1 else "alarm")],
                        charts=[R.bar("İşleme payı (× gerçek zaman)", [str(r[0]) for r in rows], [r[3] for r in rows], "kanal", "×")],
                        tables=[R.table("Çoklu kanal performansı", ["Kanal", "Gereken (örnek/s)", "Sağlanan (örnek/s)", "Pay (×)", "Süre (ms)"], rows)],
                        notes=["Kısa kıyaslama (FFT+istatistik); saatler süren stres testi yapılmaz."])
    if tool == "report":
        bp = {"baud": p["baud"], "fs": p["fs"], "pkt_bytes": 0, "duration": 2, "buf_bytes": 256, "adc_fs": p["fs"], "loss_pct": 0, "seed": 1}
        pkt, rate, mx, lk, a, lost, arr = _budget(bp); h = _host(50000, 256)
        rows = [["Paket baytı", pkt, "B"], ["UART bayt hızı", rate, "B/s"], ["Teorik azami paket hızı", mx, "paket/s"], ["Hedef hız", p["fs"], "Hz"],
                ["Hat kullanımı", p["fs"] / mx * 100, "%"], ["Ölçülen paket kaybı", 100 * lost / lk["n_sent"], "%"], ["CPU", h["cpu"], "%"], ["RAM", h["ram"], "%"],
                ["Disk yazma", h["disk_mibs"], "MiB/s"], ["FFT (50k örnek)", h["fft_ms"], "ms"]]
        return R.result(kpis=[R.kpi("Hat kullanımı", p["fs"] / mx * 100, "%", "ok" if p["fs"] < mx else "alarm")],
                        tables=[R.table("Benchmark raporu", ["Metrik", "Değer", "Birim"], rows)], simulated=True,
                        notes=["Seri bölüm sanal akıştır; ana makine bölümü gerçek ölçümdür."])
    raise KeyError(tool)
