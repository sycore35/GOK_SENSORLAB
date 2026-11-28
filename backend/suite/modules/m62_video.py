"""62 — Synchronized Camera & Video Studio: olay zamanı <-> kare numarası eşleme, gecikme kestirimi, açıklama."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

MODULE = {
    "id": 62, "slug": "video", "name": "Synchronized Camera & Video Studio", "tr": "Kamera ve ölçüm senkronizasyonu",
    "category": "data",
    "summary": "Olay zamanını kare numarasına (fps, ofset, drift) eşler; sensör-video gecikmesini çapraz ilintiyle bulur; kare açıklamaları tutar.",
    "features": ["hw:Camera Integration", "hw:Video Recording", "plan:High-speed Video Import",
                 "Multiple Camera Support", "hw:External Camera Trigger", "Video-Time Alignment",
                 "Frame-by-Frame Navigation", "Slow Motion", "Video Annotation", "Event-to-Frame Mapping",
                 "Sensor-to-Video Correlation", "hw:Thermal Video Integration", "plan:Synchronized Playback",
                 "plan:Video Export"],
    "tools": [
        {"id": "map", "title": "Olay → kare eşleme (çoklu kamera)",
         "params": [P.num("fps", "Kamera fps", 240, 1, 100000, "fps"), P.num("offset_s", "Zaman ofseti", 0.0125, -100, 100, "s"),
                    P.num("drift_ppm", "Saat kayması", 50, -1e5, 1e5, "ppm"),
                    P.text("events", "Olay zamanları (s)", "0.5, 1.25, 2.0"),
                    P.text("cameras", "Ek kameralar (ad:ofset_s:fps)", "cam2:0.004:120")]},
        {"id": "navigate", "title": "Kare gezintisi ve ağır çekim",
         "params": [P.num("fps", "Çekim fps", 1000, 1, 100000, "fps"), P.num("playback_fps", "Oynatma fps", 30, 1, 1000, "fps"),
                    P.int("start_frame", "Başlangıç karesi", 100, 0, 10 ** 9), P.int("count", "Kare sayısı", 8, 1, 500)]},
        {"id": "correlate", "title": "Sensör–video ilintisi (gecikme kestirimi)",
         "params": [P.source(default="gen:impact"), P.source("source2", "Video hareket sinyali", "gen:impact"),
                    *P.gen(), P.num("delay_s", "Sentetik video gecikmesi", 0.05, 0, 1, "s")]},
        {"id": "annotate", "title": "Video açıklamaları", "mutates": True,
         "params": [P.sel("action", "İşlem", [("add", "Ekle"), ("list", "Listele"), ("clear", "Temizle")], "add"),
                    P.num("time_s", "Zaman", 1.0, 0, 1e6, "s"), P.text("text", "Not", "Darbe başlangıcı"),
                    P.num("fps", "Kamera fps", 240, 1, 100000, "fps"), P.num("offset_s", "Zaman ofseti", 0.0, -100, 100, "s")]},
    ],
}


def _floats(s):
    out = []
    for x in str(s).replace(";", ",").split(","):
        if x.strip():
            try:
                out.append(float(x))
            except ValueError:
                raise ValueError(f"Sayı bekleniyordu: '{x.strip()}'")
    return out


def frame_of(t, fps, offset_s=0.0, drift_ppm=0.0):
    """Sensör zamanı t -> kare no. Video saati = (t + ofset) * (1 + drift)."""
    return int(round((t + offset_s) * (1 + drift_ppm * 1e-6) * fps))


def run(tool, p, ctx):
    if tool == "map":
        ev = _floats(p["events"])
        if not ev:
            raise ValueError("En az bir olay zamanı girin.")
        cams = [("cam1", float(p["offset_s"]), float(p["fps"]), float(p["drift_ppm"]))]
        for c in str(p["cameras"]).split(","):
            if c.strip():
                try:
                    n, o, f = c.strip().split(":")
                    cams.append((n, float(o), float(f), float(p["drift_ppm"])))
                except ValueError:
                    raise ValueError("Kamera biçimi ad:ofset_s:fps olmalı.")
        rows = [[f"{t:g}"] + [frame_of(t, f, o, d) for _, o, f, d in cams] for t in ev]
        tmax = max(ev)
        drift_frames = tmax * float(p["drift_ppm"]) * 1e-6 * float(p["fps"])
        return R.result(
            kpis=[R.kpi("Kamera sayısı", len(cams)), R.kpi("Kare süresi", 1000 / float(p["fps"]), "ms"),
                  R.kpi(f"Drift etkisi (t={tmax:g} s)", drift_frames, "kare")],
            tables=[R.table("Olay → kare numarası", ["Olay t (s)"] + [c[0] for c in cams], rows)],
            notes=["Kare = round((t + ofset)·(1 + drift)·fps). Gerçek kamera ofseti/kayması dış ölçümle bulunmalıdır."])
    if tool == "navigate":
        fps, pb = float(p["fps"]), float(p["playback_fps"])
        f0, n = int(p["start_frame"]), int(p["count"])
        fr = np.arange(f0, f0 + n)
        slow = fps / pb
        rows = [[int(k), float(k / fps), float((k - f0) / pb)] for k in fr]
        return R.result(
            kpis=[R.kpi("Ağır çekim katsayısı", slow, "×"), R.kpi("Kare aralığı", 1000 / fps, "ms"),
                  R.kpi("Gerçek süre", n / fps * 1000, "ms"), R.kpi("Oynatma süresi", n / pb, "s")],
            charts=[R.line("Kare → gerçek zaman", fr, {"t (s)": fr / fps}, "Kare no", "s", kind="scatter")],
            tables=[R.table("Kare tablosu", ["Kare", "Gerçek t (s)", "Oynatma t (s)"], rows)])
    if tool == "correlate":
        a, b = ctx.signal(p), ctx.signal(p, "source2")
        fs = a["fs"]
        vb = b["v"]
        if str(p["source2"]).startswith("gen:"):  # sentetik video sinyaline bilinen gecikme uygula
            k = int(round(float(p["delay_s"]) * fs))
            vb = np.concatenate([np.zeros(k), vb])[:len(vb)]
        n = min(len(a["v"]), len(vb))
        x = a["v"][:n] - np.mean(a["v"][:n]); y = vb[:n] - np.mean(vb[:n])
        c = sps.correlate(y, x, mode="full", method="fft")
        lags = sps.correlation_lags(n, n, "full")
        c = c / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-30)
        i = int(np.argmax(c))
        lag = lags[i] / fs
        return R.result(
            kpis=[R.kpi("Gecikme (video − sensör)", lag * 1000, "ms"), R.kpi("Korelasyon tepesi", float(c[i]))],
            charts=[R.line("Çapraz ilinti", lags / fs, {"r": c}, "Gecikme (s)", "r")],
            notes=["Pozitif gecikme: video sensörden geç."], simulated=a["simulated"] or b["simulated"])
    if tool == "annotate":
        st = ctx.store("video_annotations")
        act = p["action"]
        if act == "add":
            st.add({"time_s": float(p["time_s"]), "text": str(p["text"]),
                    "frame": frame_of(float(p["time_s"]), float(p["fps"]), float(p["offset_s"])), "fps": float(p["fps"])})
        elif act == "clear":
            for r in st.all():
                st.delete(r["id"])
        rows = sorted(st.all(), key=lambda r: r["time_s"])
        return R.result(kpis=[R.kpi("Açıklama sayısı", len(rows))],
                        tables=[R.table("Açıklamalar", ["t (s)", "Kare", "Not"],
                                        [[r["time_s"], r["frame"], r["text"]] for r in rows])],
                        notes=["Açıklamalar yerel depoda saklanır; video dosyası içine işlenmez."])
    raise KeyError(tool)
