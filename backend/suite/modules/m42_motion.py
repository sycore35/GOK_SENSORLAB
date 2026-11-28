"""42 — Motion & Position Analysis."""
import re

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, peak_freq, tool

# x4 kuadratür geçiş tablosu: (önceki AB, yeni AB) -> ±1 ; Gray: 00,01,11,10 ileri
_SEQ = [0b00, 0b01, 0b11, 0b10]
_STEP = {}
for i, a in enumerate(_SEQ):
    _STEP[(a, _SEQ[(i + 1) % 4])] = 1
    _STEP[(a, _SEQ[(i - 1) % 4])] = -1


def quad_decode(a, b):
    """A/B 0/1 dizileri -> (konum sayacı dizisi, hatalı geçiş sayısı). x4 çözünürlük."""
    ab = (np.asarray(a, int) << 1) | np.asarray(b, int)
    pos = np.zeros(len(ab), int); bad = 0; c = 0
    for i in range(1, len(ab)):
        if ab[i] != ab[i - 1]:
            s = _STEP.get((int(ab[i - 1]), int(ab[i])))
            if s is None:
                bad += 1
            else:
                c += s
        pos[i] = c
    return pos, bad


def quad_encode(angle_rev, ppr):
    """Mil açısı (tur) -> A/B kanalları (ppr çizgi/tur)."""
    ph = np.floor(angle_rev * ppr * 4).astype(int) % 4
    ab = np.array(_SEQ)[ph]
    return (ab >> 1) & 1, ab & 1


def nmea_ck(body):
    c = 0
    for ch in body:
        c ^= ord(ch)
    return f"{c:02X}"


def _s(body):
    return f"${body}*{nmea_ck(body)}"


SAMPLE_NMEA = "\n".join([
    _s("GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,"),
    _s("GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W"),
    _s("GPGGA,123520,4807.050,N,01131.020,E,1,08,0.9,546.0,M,46.9,M,,"),
    _s("GPRMC,123520,A,4807.050,N,01131.020,E,022.6,084.6,230394,003.1,W")])

MODULE = {
    "id": 42, "slug": "motion", "name": "Motion & Position Analysis", "tr": "Hareket ve konum analizi",
    "category": "engineering",
    "summary": "x4 kuadratür çözücü, konum/hız/ivme türetme, IMU integrasyonu, NMEA GGA/RMC ayrıştırma ve senkronizasyon.",
    "features": feats(
        "Incremental Encoder; Quadrature Decoder; Rotary Position; Linear Position; Angular Position; "
        "Angular Velocity; Angular Acceleration; Displacement Analysis; Position-Time Graph; Velocity-Time Graph; "
        "Motion Profile; IMU Integration; GPS/GNSS Data; Motion Synchronization; Speed Measurement; Position Tracking"),
    "tools": [
        tool("encoder", "Artımsal enkoder · x4 kuadratür çözücü",
             [P.int("ppr", "Çizgi/tur (PPR)", 100, 1, 10000), P.num("freq", "Mil hızı (dalgalı)", 2, 0.01, 50, "Hz"),
              P.num("amp_rev", "Salınım genliği", 3, 0.01, 100, "tur"), P.num("fs", "Örnekleme", 20000, 100, 1e6, "Hz"),
              P.num("duration", "Süre", 1, 0.05, 10, "s"), P.num("pitch", "Vida adımı (doğrusal)", 5, 0.001, 1000, "mm/tur"),
              P.text("ab", "A/B örnekleri (isteğe bağlı: 00 01 11 10 ...)", "")]),
        tool("kinematics", "Konum → hız · ivme · hareket profili",
             [P.source(default="gen:sine"), *G(freq=1, amp=90, noise=0.05, fs=1000, duration=3),
              P.sel("kind", "Konum türü", [("angular", "Açısal (°)"), ("linear", "Doğrusal (mm)")], "angular")]),
        tool("imu", "IMU integrasyonu (ivme → hız → yer değiştirme)",
             [P.source(default="gen:sine"), *G(freq=2, amp=1, noise=0.0, fs=500, duration=4),
              P.bool("detrend", "Her adımda doğrusal sapmayı gider", True)]),
        tool("gnss", "GPS/GNSS NMEA ayrıştırma (GGA/RMC)",
             [P.text("nmea", "NMEA cümleleri", SAMPLE_NMEA, True)]),
        tool("sync", "Hareket senkronizasyonu · konum takibi",
             [P.source(default="gen:sine"), P.source("source2", "İkinci eksen/ölçüm", "gen:sine"),
              *G(freq=2, amp=10, noise=0.05, fs=1000, duration=2), P.num("lag_ms", "Sentetik gecikme (2. kaynak)", 12, 0, 500, "ms")]),
    ],
}


def _deriv(y, fs):
    v = np.gradient(y, 1 / fs); return v, np.gradient(v, 1 / fs)


def run(tool_id, p, ctx):
    if tool_id == "encoder":
        fs = float(p["fs"]); n = int(fs * p["duration"]); t = np.arange(n) / fs
        txt = str(p["ab"]).strip()
        if txt:
            codes = [int(x, 2) for x in re.findall(r"[01]{2}", txt)]
            if len(codes) < 2:
                raise ValueError("En az iki A/B örneği girin (ör. 00 01 11 10).")
            a = [c >> 1 for c in codes]; b = [c & 1 for c in codes]; true = None; t = np.arange(len(codes)) / fs
        else:
            ang = p["amp_rev"] * np.sin(2 * np.pi * p["freq"] * t)
            a, b = quad_encode(ang, int(p["ppr"])); true = np.floor(ang * p["ppr"] * 4)
        pos, bad = quad_decode(a, b)
        rev = pos / (4 * p["ppr"]); deg = rev * 360
        err = None
        # kodlayıcı başlangıcı: ilk faz farkı gideriliyor
        if true is not None:
            ph0 = int(np.floor(ang[0] * p["ppr"] * 4)); err = int(np.max(np.abs(pos - (true - ph0))))
        v, _ = _deriv(deg, fs)
        return R.result(
            kpis=[R.kpi("Sayaç (x4)", int(pos[-1])), R.kpi("Açısal konum", float(deg[-1]), "°"),
                  R.kpi("Doğrusal konum", float(rev[-1] * p["pitch"]), "mm"),
                  R.kpi("Geçersiz geçiş", bad, "", "ok" if bad == 0 else "warn"),
                  R.kpi("Çözüm hatası", err, "sayım", "ok" if err in (0, None) else "warn"),
                  R.kpi("Çözünürlük", 360 / (4 * p["ppr"]), "°/sayım")],
            charts=[R.line("Çözülen konum", t, {"açı (°)": deg}, "t (s)", "°"),
                    R.line("A/B (ilk 60 ms)", t[:int(0.06 * fs)] if len(t) > 10 else t,
                           {"A": np.asarray(a)[:int(0.06 * fs)] if len(t) > 10 else a,
                            "B": np.asarray(b)[:int(0.06 * fs)] + 1.5 if len(t) > 10 else np.asarray(b) + 1.5}, "t (s)", "", "step")],
            data={"counts": int(pos[-1]), "bad": bad, "err": err}, simulated=not txt,
            notes=["Çözücü x4 durum tablosudur; yön tersine ve hatalı (iki bit birden değişen) geçişler sayılır."])
    if tool_id == "kinematics":
        s = ctx.signal(p); y, t, fs = s["v"], s["t"], s["fs"]
        v, a = _deriv(y, fs); u = "°" if p["kind"] == "angular" else "mm"
        rpm = float(np.mean(np.abs(v))) / 6.0 if p["kind"] == "angular" else None
        vmax = float(np.max(np.abs(v)))
        mv = np.abs(v) > 0.02 * vmax
        phases = "hareketli" if mv.mean() > 0.9 else ("bekleme+hareket" if mv.any() else "durağan")
        k = [R.kpi("Yer değiştirme", float(y.max() - y.min()), u), R.kpi("Maks hız", vmax, u + "/s"),
             R.kpi("Maks ivme", float(np.max(np.abs(a))), u + "/s²"), R.kpi("Hareket profili", phases)]
        if rpm is not None:
            k.append(R.kpi("Ort. mutlak hız", rpm, "dev/dak"))
        return R.result(kpis=k, charts=[R.line("Konum-zaman", t, {"x": y}, "t (s)", u),
                                        R.line("Hız-zaman", t, {"v": v}, "t (s)", u + "/s"),
                                        R.line("İvme-zaman", t, {"a": a}, "t (s)", u + "/s²")],
                        data={"vmax": vmax, "amax": float(np.max(np.abs(a)))}, simulated=s["simulated"])
    if tool_id == "imu":
        s = ctx.signal(p); a, t = s["v"] - np.mean(s["v"]), s["t"]
        def integ(x):
            y = np.concatenate([[0], np.cumsum((x[1:] + x[:-1]) / 2 * np.diff(t))])
            if p["detrend"]:
                y = y - np.polyval(np.polyfit(t, y, 1), t)
            return y
        v = integ(a); d = integ(v)
        return R.result(kpis=[R.kpi("Hız tepe-tepe", float(np.ptp(v)), "m/s"), R.kpi("Yer değiştirme tepe-tepe", float(np.ptp(d)), "m"),
                              R.kpi("Son hız", float(v[-1]), "m/s")],
                        charts=[R.line("İvme", t, {"a": a}, "t (s)"), R.line("Hız", t, {"v": v}, "t (s)"),
                                R.line("Yer değiştirme", t, {"d": d}, "t (s)")],
                        data={"d_pp": float(np.ptp(d))}, simulated=s["simulated"],
                        notes=["Çift integrasyon sapar; sapma giderme yalnız doğrusal bileşeni kaldırır. İvme birimi m/s² varsayıldı."])
    if tool_id == "gnss":
        def ll(v, hemi):
            d = int(float(v) // 100); m = float(v) - d * 100; x = d + m / 60
            return -x if hemi in "SW" else x
        fixes = []; bad = 0
        for line in str(p["nmea"]).splitlines():
            line = line.strip()
            if not line.startswith("$"):
                continue
            body, _, ck = line[1:].partition("*")
            if ck.upper() != nmea_ck(body):
                bad += 1; continue
            f = body.split(",")
            try:
                if f[0][2:] == "GGA":
                    fixes.append({"type": "GGA", "time": f[1], "lat": ll(f[2], f[3]), "lon": ll(f[4], f[5]),
                                  "fix": int(f[6]), "sats": int(f[7]), "hdop": float(f[8]), "alt": float(f[9])})
                elif f[0][2:] == "RMC":
                    fixes.append({"type": "RMC", "time": f[1], "lat": ll(f[3], f[4]), "lon": ll(f[5], f[6]),
                                  "speed_ms": float(f[7]) * 0.514444, "course": float(f[8]), "valid": f[2] == "A"})
            except (ValueError, IndexError):
                bad += 1
        if not fixes:
            raise ValueError("Geçerli GGA/RMC cümlesi bulunamadı.")
        pts = [(x["lat"], x["lon"]) for x in fixes if x["type"] == "GGA"] or [(x["lat"], x["lon"]) for x in fixes]
        dist = 0.0
        for (a1, o1), (a2, o2) in zip(pts[:-1], pts[1:]):
            h = np.sin(np.radians(a2 - a1) / 2) ** 2 + np.cos(np.radians(a1)) * np.cos(np.radians(a2)) * np.sin(np.radians(o2 - o1) / 2) ** 2
            dist += 2 * 6371000 * np.arcsin(np.sqrt(h))
        sp = [x["speed_ms"] for x in fixes if x["type"] == "RMC"]
        return R.result(kpis=[R.kpi("Geçerli cümle", len(fixes)), R.kpi("Sağlama hatalı", bad, "", "ok" if not bad else "warn"),
                              R.kpi("İz uzunluğu", float(dist), "m"), R.kpi("Ort. hız", float(np.mean(sp)) if sp else None, "m/s")],
                        tables=[R.table("Konumlar", ["Tür", "Zaman", "Enlem", "Boylam", "Ayrıntı"],
                                        [[x["type"], x["time"], round(x["lat"], 6), round(x["lon"], 6),
                                          (f"{x['alt']} m, {x['sats']} uydu" if x["type"] == "GGA" else f"{x['speed_ms']:.2f} m/s, {x['course']}°")]
                                         for x in fixes])],
                        charts=[R.line("İz (boylam-enlem)", [q[1] for q in pts], {"enlem": [q[0] for q in pts]}, "boylam", "enlem", "scatter")],
                        data={"n": len(fixes), "dist": float(dist), "lat0": fixes[0]["lat"], "lon0": fixes[0]["lon"]},
                        notes=["Metin ayrıştırma gerçektir; GNSS alıcısı bağlama ayrı donanım gerektirir."])
    if tool_id == "sync":
        s1 = ctx.signal(p)
        p2 = dict(p); p2["seed"] = 1
        s2 = ctx.signal(p2, "source2")
        fs = s1["fs"]; n = min(len(s1["v"]), len(s2["v"])); a = s1["v"][:n]; b = s2["v"][:n]
        if str(p["source2"]).startswith("gen:"):
            b = np.roll(b, int(p["lag_ms"] / 1000 * fs))
        a0, b0 = a - a.mean(), b - b.mean()
        xc = np.correlate(a0, b0, "full"); k = int(np.argmax(xc) - (n - 1)); lag = -k / fs
        f = peak_freq(a, fs); ph = (360 * f * lag) % 360
        err = a - b
        return R.result(kpis=[R.kpi("Gecikme (b, a'ya göre)", lag * 1000, "ms"), R.kpi("Faz farkı", ph, "°"),
                              R.kpi("Takip hatası RMS", float(np.sqrt(np.mean(err ** 2)))), R.kpi("Maks takip hatası", float(np.max(np.abs(err)))),
                              R.kpi("Hız oranı", float(np.std(a) / np.std(b)) if np.std(b) else None)],
                        charts=[R.line("Eksenler", s1["t"][:n], {"a": a, "b": b}, "t (s)")],
                        data={"lag_ms": lag * 1000}, simulated=True)
    raise KeyError(tool_id)
