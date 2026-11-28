"""18 — Recording & Playback Engine."""
import io
import shutil
import time

import numpy as np

from backend.lab import dsp
from backend.lab.trigger import TriggerEngine
from backend.suite.contract import P, R, STORE_DIR

MODULE = {
    "id": 18, "slug": "recording", "name": "Recording & Playback Engine", "tr": "Kayıt ve oynatma motoru", "category": "live",
    "summary": "Sürekli/tetikli/manuel kayıt, ön-son tetik, otomatik bölütleme, sıkıştırma, meta veri, oynatma, döngü, blok gezinme ve yeniden işleme.",
    "features": ["Continuous Recording", "Triggered Recording", "Manual Recording", "Multi-channel Recording", "Session Recording",
                 "Recording Scheduler", "Recording Duration", "File Size Monitoring", "Auto Segmentation", "Data Compression",
                 "Recording Metadata", "Recording Status", "Pause/Resume", "Playback", "Playback Speed", "Frame/Block Navigation",
                 "Time Selection", "Loop Playback", "Channel Selection", "Recorded Signal Reprocessing"],
    "tools": [
        {"id": "record", "title": "Kayıt (sürekli / tetikli / manuel)", "mutates": True,
         "params": [P.source(default="gen:sine"), P.source("source2", "İkinci kanal", "gen:square"), *P.gen(),
                    P.sel("mode", "Kip", [("continuous", "Continuous"), ("triggered", "Triggered"), ("manual", "Manual")], "continuous"),
                    P.bool("ch2", "Kanal 2 kaydet", True), P.num("level", "Tetik seviyesi", 0.5, -1e6, 1e6), P.num("pre_s", "Ön tetik", 0.02, 0, 10, "s"),
                    P.num("post_s", "Son tetik", 0.05, 0, 10, "s"), P.num("man_start", "Manuel başlangıç", 0.5, 0, 600, "s"), P.num("man_stop", "Manuel bitiş", 1.5, 0, 600, "s"),
                    P.num("pause_at", "Duraklatma anı (<0 yok)", -1, -1, 600, "s"), P.num("pause_len", "Duraklatma süresi", 0.2, 0, 60, "s"),
                    P.num("segment_s", "Otomatik bölüt süresi (0=yok)", 0.5, 0, 600, "s"), P.text("name", "Kayıt adı", "kayit"), P.bool("save", "Diske/depoya kaydet", False)]},
        {"id": "playback", "title": "Oynatma, zaman seçimi, döngü ve yeniden işleme",
         "params": [P.text("rec_id", "Kayıt ID (boş = sentetik örnek)", ""), P.source(default="gen:chirp"), *P.gen(), P.num("t0", "Başlangıç", 0, 0, 600, "s"),
                    P.num("t1", "Bitiş (0 = son)", 0, 0, 600, "s"), P.num("speed", "Hız", 1, 0.05, 100), P.bool("loop", "Döngü", False), P.int("loops", "Döngü sayısı", 3, 1, 100),
                    P.num("block_s", "Blok süresi", 0.25, 0.01, 60, "s"), P.int("block", "Blok no", 0, 0, 100000),
                    P.sel("channel", "Kanal", [("ch1", "Kanal 1"), ("ch2", "Kanal 2")], "ch1"),
                    P.sel("filter", "Yeniden işleme", [("none", "Yok"), ("lowpass", "Alçak geçiren"), ("highpass", "Yüksek geçiren")], "none"), P.num("cutoff", "Kesim", 100, 0.1, 1e5, "Hz")]},
        {"id": "plan", "title": "Kayıt zamanlayıcı ve disk bütçesi",
         "params": [P.int("channels", "Kanal", 4, 1, 64), P.num("fs", "Örnekleme", 10000, 1, 1e7, "Hz"), P.sel("dtype", "Tür", [("float32", "float32"), ("float64", "float64"), ("int16", "int16")], "float32"),
                    P.num("duration_s", "Kayıt süresi", 3600, 1, 1e7, "s"), P.num("interval_s", "Tekrar aralığı (0=tek)", 0, 0, 1e7, "s"), P.int("repeats", "Tekrar", 1, 1, 1000)]},
    ],
}


def _nbytes(arrs, compressed):
    b = io.BytesIO()
    (np.savez_compressed if compressed else np.savez)(b, **arrs)
    return b.tell()


def run(tool, p, ctx):
    if tool == "record":
        chans = [("ch1", ctx.signal(p))] + ([("ch2", ctx.signal(p, "source2"))] if p["ch2"] else [])
        fs = chans[0][1]["fs"]; n = min(len(s["v"]) for _, s in chans); t = np.arange(n) / fs
        keep = np.ones(n, bool)
        ref = chans[0][1]["v"][:n]
        if p["mode"] == "triggered":
            trg = TriggerEngine(fs, p["level"], "rising", 0.0, p["pre_s"], p["post_s"], "normal", 2.0, p["pre_s"] + p["post_s"]); trg.arm()
            caps = []
            for i in range(0, n, 100):
                caps += trg.process(t[i:i + 100], ref[i:i + 100])
                if trg.state == "done":
                    trg.arm()
            keep[:] = False
            for c in caps:
                keep |= (t >= c["t_rel"][0] + c["trigger_time"] - 1e-12) & (t <= c["t_rel"][-1] + c["trigger_time"] + 1e-12)
        elif p["mode"] == "manual":
            keep = (t >= p["man_start"]) & (t < p["man_stop"])
        if p["pause_at"] >= 0:
            keep &= ~((t >= p["pause_at"]) & (t < p["pause_at"] + p["pause_len"]))
        idx = np.flatnonzero(keep)
        if len(idx) < 2:
            raise ValueError("Kayıt koşulu hiç örnek üretmedi (seviye/zaman aralığını değiştirin).")
        arrs = {"t": t[idx].astype(np.float64)}
        for k, s in chans:
            arrs[k] = np.asarray(s["v"][:n])[idx].astype(np.float32)
        raw, comp = _nbytes(arrs, False), _nbytes(arrs, True)
        segs = int(np.ceil((t[idx][-1] - t[idx][0]) / p["segment_s"])) if p["segment_s"] > 0 else 1
        meta = {"fs": fs, "mode": p["mode"], "channels": [k for k, _ in chans], "samples": len(idx), "duration_s": float(len(idx) / fs),
                "simulated": any(s["simulated"] for _, s in chans), "created": time.strftime("%Y-%m-%d %H:%M:%S"), "segments": segs}
        msg = []
        if p["save"]:
            d = STORE_DIR / "recordings"; d.mkdir(parents=True, exist_ok=True)
            rec = ctx.store("recordings").add({"name": p["name"], "status": "completed", **meta})
            np.savez_compressed(d / f"{rec['id']}.npz", **arrs); msg = [f"Kaydedildi: {rec['id']}"]
        grow = np.linspace(0, comp, 20) / 1024
        return R.result(kpis=[R.kpi("Durum", "tamamlandı", "", "ok"), R.kpi("Kaydedilen süre", meta["duration_s"], "s"), R.kpi("Örnek", len(idx)), R.kpi("Bölüt", segs),
                              R.kpi("Ham boyut", raw / 1024, "KiB"), R.kpi("Sıkıştırılmış", comp / 1024, "KiB"), R.kpi("Sıkıştırma oranı", raw / comp, "×")],
                        charts=[R.line("Kaydedilen veri", arrs["t"], {k: arrs[k] for k, _ in chans}, "t (s)", ""),
                                R.line("Dosya boyutu büyümesi", np.linspace(0, meta["duration_s"], 20), {"KiB": grow}, "t (s)", "KiB")],
                        tables=[R.table("Meta veri", ["Alan", "Değer"], [[k, str(v)] for k, v in meta.items()])], notes=msg, simulated=meta["simulated"])
    if tool == "playback":
        if p["rec_id"]:
            f = STORE_DIR / "recordings" / f"{p['rec_id']}.npz"
            if not f.is_file():
                raise ValueError(f"Kayıt bulunamadı: {p['rec_id']}")
            z = np.load(f); t, ch = z["t"], {k: z[k].astype(float) for k in z.files if k != "t"}; sim = True; fs = 1 / float(np.median(np.diff(t)))
        else:
            s = ctx.signal(p); t, fs, sim = s["t"], s["fs"], s["simulated"]; ch = {"ch1": s["v"]}
        if p["channel"] not in ch:
            raise ValueError("Seçilen kanal kayıtta yok.")
        t1 = p["t1"] or float(t[-1]); m = (t >= p["t0"]) & (t <= t1)
        if m.sum() < 16:
            raise ValueError("Zaman seçimi çok kısa.")
        tt, v = t[m], ch[p["channel"]][m]
        out = v
        if p["filter"] != "none":
            out = dsp.apply_filter(v, fs, {"type": "iir", "kind": p["filter"], "cutoff": p["cutoff"], "order": 4})
        nb = int(np.ceil((tt[-1] - tt[0]) / p["block_s"])); b = min(int(p["block"]), nb - 1); bn = int(p["block_s"] * fs)
        seg = slice(b * bn, (b + 1) * bn); wall = (tt[-1] - tt[0]) / p["speed"] * (p["loops"] if p["loop"] else 1)
        return R.result(kpis=[R.kpi("Oynatma süresi", float(wall), "s"), R.kpi("Hız", p["speed"], "×"), R.kpi("Blok", f"{b + 1}/{nb}"), R.kpi("Döngü", p["loops"] if p["loop"] else 1),
                              R.kpi("RMS önce", float(np.sqrt(np.mean(v ** 2)))), R.kpi("RMS sonra", float(np.sqrt(np.mean(out ** 2))))],
                        charts=[R.line("Seçili blok", tt[seg], {"orijinal": v[seg], "işlenmiş": out[seg]}, "t (s)", "")],
                        notes=["Oynatma süresi = seçim/hız × döngü; gerçek zamanlı akış arayüzde yapılır."], simulated=sim)
    if tool == "plan":
        w = {"float32": 4, "float64": 8, "int16": 2}[p["dtype"]]; per = p["channels"] * p["fs"] * w * p["duration_s"]; tot = per * p["repeats"]
        free = shutil.disk_usage(STORE_DIR.parent if STORE_DIR.parent.exists() else ".").free
        rows = [[i + 1, i * (p["duration_s"] + p["interval_s"]), i * (p["duration_s"] + p["interval_s"]) + p["duration_s"], per / 1e6] for i in range(min(p["repeats"], 50))]
        return R.result(kpis=[R.kpi("Veri hızı", p["channels"] * p["fs"] * w / 1e6, "MB/s"), R.kpi("Tek kayıt", per / 1e6, "MB"), R.kpi("Toplam", tot / 1e6, "MB", "ok" if tot < free else "alarm"),
                              R.kpi("Boş disk", free / 1e9, "GB")], tables=[R.table("Zamanlama", ["#", "Başlangıç (s)", "Bitiş (s)", "Boyut (MB)"], rows)])
    raise KeyError(tool)
