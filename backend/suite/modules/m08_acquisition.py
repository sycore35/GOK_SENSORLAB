"""08 — Acquisition Engine (sanal zamanlı üretici/tüketici simülasyonu + gerçek kanal yakalama)."""
import numpy as np

from backend.suite.contract import P, R

TRANS = {("idle", "start"): "running", ("stopped", "start"): "running", ("running", "pause"): "paused", ("paused", "resume"): "running",
         ("running", "stop"): "stopped", ("paused", "stop"): "stopped", ("error", "stop"): "stopped"}

MODULE = {
    "id": 8, "slug": "acquisition", "name": "Acquisition Engine", "tr": "Veri toplama motoru", "category": "daq",
    "summary": "Çok kanallı/cihazlı edinim kipleri, halka/çift tampon, asenkron üretici-tüketici, durum makinesi, zamanlama ve istatistik.",
    "features": ["Multi-device acquisition", "Multi-channel acquisition", "Continuous acquisition", "Finite acquisition",
                 "Single-shot acquisition", "Configurable sample rates", "Per-channel acquisition", "Batch acquisition",
                 "Buffer management", "Ring buffer", "Double buffering", "Asynchronous acquisition", "Background acquisition",
                 "Data streaming", "Queue management", "Acquisition state management", "Start/Stop/Pause/Resume",
                 "Acquisition scheduling", "hw:Hardware timestamp support", "Acquisition error handling", "Acquisition statistics"],
    "tools": [
        {"id": "simulate", "title": "Üretici/tüketici edinim simülasyonu (tampon, taşma)",
         "params": [P.sel("mode", "Kip", [("continuous", "Continuous"), ("finite", "Finite"), ("single", "Single-shot"), ("batch", "Batch")], "continuous"),
                    P.sel("buffer", "Tampon", [("ring", "Ring buffer"), ("double", "Double buffering")], "ring"),
                    P.int("channels", "Kanal", 4, 1, 64), P.num("fs", "Kanal başına örnekleme", 1000, 1, 1e6, "Hz"), P.num("duration", "Süre", 5, 0.1, 600, "s"),
                    P.int("block", "Blok (örnek)", 100, 1, 100000), P.int("capacity", "Halka kapasitesi (örnek/kanal)", 1000, 1, 10 ** 7),
                    P.num("consumer", "Tüketici hızı / üretici hızı", 0.9, 0.05, 5), P.int("batches", "Batch sayısı", 3, 1, 100)]},
        {"id": "states", "title": "Durum makinesi ve hata yönetimi",
         "params": [P.text("commands", "Komutlar (virgüllü)", "start,pause,resume,stop,pause,start,stop")]},
        {"id": "capture", "title": "Çok kanallı yakalama (canlı veya sentetik)",
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci cihaz/kanal", "gen:square"), *P.gen(),
                    P.bool("ch1", "Kanal 1 etkin", True), P.bool("ch2", "Kanal 2 etkin", True),
                    P.sel("mode", "Kip", [("finite", "Finite"), ("single", "Single-shot"), ("continuous", "Continuous (halka)")], "finite"),
                    P.int("ring_samples", "Halka kapasitesi", 1500, 16, 10 ** 7), P.int("chunk", "Akış parça boyu", 500, 16, 10 ** 6)]},
        {"id": "schedule", "title": "Edinim zamanlaması",
         "params": [P.text("jobs", "İşler (ad:başlangıç_s:süre_s;...)", "A:0:10;B:5:10;C:20:5"), P.num("fs", "Örnekleme", 1000, 1, 1e6, "Hz"),
                    P.int("channels", "Kanal", 2, 1, 64)]},
    ],
}


def sim(mode, buffer, ch, fs, dur, block, cap, cons, batches):
    block = max(1, int(block)); total = int(fs * dur)
    if mode == "single":
        total = block
    nb = batches if mode == "batch" else 1
    prod = cons_n = over = under = 0; fill = 0.0; maxfill = 0.0; lat = []
    tp = block / fs                       # üretici periyodu
    tc = tp / cons                        # tüketici periyodu (cons<1: yavaş)
    t_end = (total / fs) * 1.0
    tpn, tcn = tp, tc; full_bufs = 0
    while tpn <= t_end + 1e-12 or (tcn <= t_end + tc and fill > 0):
        if tpn <= tcn and tpn <= t_end + 1e-12:
            prod += block
            if buffer == "ring":
                fill += block
                if fill > cap:
                    over += int(fill - cap); fill = cap
            else:
                if full_bufs >= 2:
                    over += block
                else:
                    full_bufs += 1; fill = full_bufs * block
            maxfill = max(maxfill, fill); tpn += tp
        else:
            if tcn > t_end + tc:
                break
            if buffer == "ring":
                if fill >= block:
                    fill -= block; cons_n += block; lat.append(fill / fs)
                else:
                    under += 1
            else:
                if full_bufs > 0:
                    full_bufs -= 1; fill = full_bufs * block; cons_n += block; lat.append(fill / fs)
                else:
                    under += 1
            tcn += tc
        if tpn > t_end + 1e-12 and fill <= 0:
            break
    return {"prod": prod * ch * nb, "cons": cons_n * ch * nb, "over": over * ch * nb, "under": under, "maxfill": maxfill,
            "lat": float(np.mean(lat)) if lat else 0.0, "nb": nb}


def run(tool, p, ctx):
    if tool == "simulate":
        r = sim(p["mode"], p["buffer"], int(p["channels"]), p["fs"], p["duration"], p["block"], p["capacity"], p["consumer"], int(p["batches"]))
        loss = 100 * r["over"] / r["prod"] if r["prod"] else 0
        return R.result(
            kpis=[R.kpi("Üretilen örnek", r["prod"]), R.kpi("Tüketilen", r["cons"]), R.kpi("Taşma kaybı", r["over"], "örnek", "ok" if r["over"] == 0 else "alarm"),
                  R.kpi("Kayıp oranı", loss, "%"), R.kpi("Tüketici beklemesi (underflow)", r["under"]), R.kpi("Azami doluluk", r["maxfill"], "örnek"),
                  R.kpi("Ort. kuyruk gecikmesi", r["lat"] * 1e3, "ms"), R.kpi("Toplam veri hızı", p["channels"] * p["fs"], "örnek/s")],
            tables=[R.table("İstatistik", ["Alan", "Değer"], [["kip", p["mode"]], ["tampon", p["buffer"]], ["batch", r["nb"]], ["kapasite", p["capacity"]]])],
            notes=["Sanal zamanlı simülasyon: tüketici yavaşsa (oran < 1) halka taşar; çift tamponda iki dolu tampon varken gelen düşer.",
                   "Hata yönetimi: taşma bir hata sayacı olarak raporlanır, edinim sürer."], simulated=True)
    if tool == "states":
        st = "idle"; rows = []; err = 0
        for i, c in enumerate(x.strip().lower() for x in str(p["commands"]).split(",") if x.strip()):
            nxt = TRANS.get((st, c))
            if nxt is None:
                err += 1; rows.append([i, c, st, st, "GEÇERSİZ (hata kaydedildi)"])
            else:
                rows.append([i, c, st, nxt, "ok"]); st = nxt
        return R.result(kpis=[R.kpi("Son durum", st), R.kpi("Geçersiz komut", err, "", "ok" if not err else "warn")],
                        tables=[R.table("Geçişler", ["#", "Komut", "Önce", "Sonra", "Sonuç"], rows)], simulated=True)
    if tool == "capture":
        ch = []
        if p["ch1"]:
            ch.append(("Kanal 1", ctx.signal(p)))
        if p["ch2"]:
            ch.append(("Kanal 2", ctx.signal(p, "source2")))
        if not ch:
            raise ValueError("En az bir kanal etkin olmalı.")
        rows, series, tt = [], {}, None
        for name, s in ch:
            v, t = s["v"], s["t"]
            if p["mode"] == "single":
                v, t = v[:int(p["chunk"])], t[:int(p["chunk"])]
            if p["mode"] == "continuous":
                v, t = v[-int(p["ring_samples"]):], t[-int(p["ring_samples"]):]
            fs_meas = float(1 / np.median(np.diff(t))) if len(t) > 2 else float("nan")
            chunks = int(np.ceil(len(v) / int(p["chunk"])))
            rows.append([name, s["name"], len(v), fs_meas, chunks, "SANAL" if s["simulated"] else "gerçek"])
            series[name] = v
            tt = t if tt is None or len(t) < len(tt) else tt
        m = min(len(v) for v in series.values())
        return R.result(kpis=[R.kpi("Kanal", len(ch)), R.kpi("Toplam örnek", sum(r[2] for r in rows)),
                              R.kpi("Ölçülen fs (zaman damgasından)", rows[0][3], "Hz")],
                        charts=[R.line("Yakalanan veri", tt[:m], {k: v[:m] for k, v in series.items()}, "t (s)", "")],
                        tables=[R.table("Kanallar", ["Kanal", "Kaynak", "Örnek", "Ölçülen fs (Hz)", "Akış parçası", "Tür"], rows)],
                        notes=["Donanım örnekleme hızı (zaman damgası), çizim hızı ve seri aktarım hızı ayrı ölçülür; burada yalnız örnekleme hızı verilir (seri bütçe: Modül 12).",
                               "Arka plan edinimi: canlı kaynaklarda veriyi motorun arka plan iş parçacığı toplar; araç tamponu okur."],
                        simulated=any(s["simulated"] for _, s in ch))
    if tool == "schedule":
        jobs = []
        for j in str(p["jobs"]).split(";"):
            if not j.strip():
                continue
            try:
                n, a, b = j.split(":"); jobs.append((n.strip(), float(a), float(b)))
            except ValueError:
                raise ValueError(f"İş biçimi ad:başlangıç:süre olmalı: {j!r}")
        jobs.sort(key=lambda x: x[1]); rows = []
        for i, (n, a, d) in enumerate(jobs):
            clash = [m[0] for m in jobs if m[0] != n and m[1] < a + d and a < m[1] + m[2]]
            rows.append([n, a, a + d, d, int(d * p["fs"] * p["channels"]), ", ".join(clash) or "—"])
        return R.result(kpis=[R.kpi("İş", len(jobs)), R.kpi("Çakışma", sum(r[5] != "—" for r in rows), "", "warn" if any(r[5] != "—" for r in rows) else "ok"),
                              R.kpi("Toplam örnek", sum(r[4] for r in rows))],
                        tables=[R.table("Zamanlama", ["İş", "Başlangıç (s)", "Bitiş (s)", "Süre (s)", "Örnek", "Çakışan"], rows)],
                        charts=[R.line("Zaman çizelgesi (1 = çalışır)", [0] + [x for j in jobs for x in (j[1], j[1], j[1] + j[2], j[1] + j[2])],
                                       {"aktif": [0] + [y for j in jobs for y in (0, 1, 1, 0)]}, "t (s)", "", kind="step")] if jobs else [], simulated=True)
    raise KeyError(tool)
