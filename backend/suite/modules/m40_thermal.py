"""40 — Thermal Measurement Studio."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

# NIST ITS-90 tip K: E(T) [mV], 0..1372 °C polinomu + üstel terim; negatif tarafta ayrı polinom
_K_POS = [-1.7600413686e-02, 3.8921204975e-02, 1.8558770032e-05, -9.9457592874e-08, 3.1840945719e-10,
          -5.6072844889e-13, 5.6075059059e-16, -3.2020720003e-19, 9.7151147152e-23, -1.2104721275e-26]
_K_NEG = [0.0, 3.9450128025e-02, 2.3622373598e-05, -3.2858906784e-07, -4.9904828777e-09, -6.7509059173e-11,
          -5.7410327428e-13, -3.1088872894e-15, -1.0451609365e-17, -1.9889266878e-20, -1.6322697486e-23]
_A, _B, _C = 3.9083e-3, -5.775e-7, -4.183e-12  # Callendar-Van Dusen (IEC 60751)
_SH = (1.129148e-3, 2.34125e-4, 8.76741e-8)    # Steinhart-Hart, 10k NTC


def tc_k_mv(T):
    T = np.asarray(T, float)
    pos = np.polyval(_K_POS[::-1], T) + 0.1185976 * np.exp(-1.183432e-4 * (T - 126.9686) ** 2)
    return np.where(T >= 0, pos, np.polyval(_K_NEG[::-1], T))


def rtd_ohm(T, r0=100.0):
    T = np.asarray(T, float)
    return r0 * (1 + _A * T + _B * T ** 2 + np.where(T < 0, _C * (T - 100) * T ** 3, 0.0))


def ntc_temp(R_ohm):
    lr = np.log(np.asarray(R_ohm, float))
    return 1 / (_SH[0] + _SH[1] * lr + _SH[2] * lr ** 3) - 273.15


_GRID = np.arange(-200, 1372, 0.05)


def inv_grid(fwd, y):
    g = fwd(_GRID)
    return np.interp(y, g, _GRID)


def tc_k_temp(mv, cjc=0.0):
    return inv_grid(tc_k_mv, np.asarray(mv, float) + float(tc_k_mv(cjc)))


def rtd_temp(ohm, r0=100.0):
    return inv_grid(lambda T: rtd_ohm(T, r0), ohm)


def ntc_ohm(T):
    g = np.logspace(2, 6, 4000); tg = ntc_temp(g)
    return np.interp(np.asarray(T, float), tg[::-1], g[::-1])


SENS = {"tc_k": ("Termokupl tip K", "mV", 1372), "rtd_pt100": ("RTD Pt100", "Ω", 850),
        "rtd_pt1000": ("RTD Pt1000", "Ω", 850), "ntc10k": ("Termistör NTC 10k (Steinhart–Hart)", "Ω", 150)}


def _g(freq, fs, dur):
    return [P.num("freq", "Frekans", freq, 0.001, 1e5, "Hz"), P.num("amp", "Genlik", 1, 0, 1e6),
            P.num("noise", "Gürültü σ", 0.02, 0, 1e3), P.num("fs", "Örnekleme", fs, 1, 1e6, "Hz"),
            P.num("duration", "Süre / pencere", dur, 0.01, 600, "s")]


def _temp(p, ctx, key="source"):
    s = ctx.signal(p, key)
    T = float(p["baseline"]) + float(p["gain"]) * np.asarray(s["v"], float)
    return s, np.asarray(s["t"], float), T


_TP = [P.num("baseline", "Taban sıcaklık", 25, -200, 1000, "°C"), P.num("gain", "Kazanç (°C/birim)", 60, -1e4, 1e4)]

MODULE = {
    "id": 40, "slug": "thermal", "name": "Thermal Measurement Studio", "tr": "Termal ölçüm", "category": "engineering",
    "summary": "Sensör dönüşümleri (K tipi, Pt100, NTC), sıcaklık profili, ısınma hızı, düzgünlük, çevrim ve eşik olayları.",
    "features": ["hw:Thermocouple Acquisition", "hw:RTD Acquisition", "hw:Thermistor Acquisition",
                 "Multi-point Temperature", "Temperature-Time Graph", "Temperature Gradient", "Heating Rate",
                 "Cooling Rate", "Thermal Cycling", "Thermal Stability", "Thermal Uniformity",
                 "Temperature Thresholds", "Thermal Event Detection", "Thermal Camera Data Import",
                 "Temperature-Sensor Correlation", "Thermal Trend Analysis", "Thermal Report"],
    "tools": [
        {"id": "sensors", "title": "Sensör dönüşümü (CVD · Steinhart–Hart · NIST K)",
         "params": [P.sel("sensor", "Sensör", [(k, v[0]) for k, v in SENS.items()], "rtd_pt100"),
                    P.num("t_min", "Alt", -50, -200, 1300, "°C"), P.num("t_max", "Üst", 150, -190, 1300, "°C"),
                    P.int("points", "Nokta", 21, 3, 400), P.num("cjc", "Soğuk nokta (kupl)", 25, -20, 80, "°C")]},
        {"id": "profile", "title": "Sıcaklık–zaman profili, hızlar, eşik/olay, rapor",
         "params": [P.source(default="gen:thermal"), *_g(1, 100, 10), *_TP,
                    P.num("t_high", "Üst eşik", 70, -200, 1500, "°C"), P.num("t_low", "Alt eşik", 30, -200, 1500, "°C"),
                    P.num("rate_limit", "Hızlı değişim sınırı", 20, 0.01, 1e5, "°C/s"),
                    P.num("smooth_s", "Türev yumuşatma", 0.5, 0.01, 60, "s")]},
        {"id": "multipoint", "title": "Çok noktalı sıcaklık · düzgünlük · gradyan · korelasyon",
         "params": [P.source(default="gen:thermal"), P.source("source2", "Referans sensör", "gen:thermal"),
                    *_g(1, 100, 10), *_TP, P.int("n_points", "Nokta sayısı", 6, 2, 16),
                    P.num("spread", "Noktalar arası fark", 2, 0, 50, "%"), P.num("spacing", "Aralık", 20, 0.1, 1e4, "mm")]},
        {"id": "cycling", "title": "Termal çevrim",
         "params": [P.source(default="gen:triangle"), *_g(0.5, 100, 20),
                    P.num("baseline", "Orta sıcaklık", 60, -200, 1000, "°C"), P.num("gain", "Genlik (°C/birim)", 40, -1e4, 1e4)]},
        {"id": "camera", "title": "Termal kamera matrisi içe aktar (CSV)",
         "params": [P.text("matrix", "Sıcaklık matrisi (satır=satır, virgül/boşluk)",
                           "24 25 26 25 24\n25 31 38 32 25\n26 38 52 39 26\n25 33 40 33 25\n24 25 26 25 24", True),
                    P.num("alarm", "Alarm", 50, -200, 2000, "°C")]},
    ],
}


def _runs(mask):
    out, s = [], None
    for k, m in enumerate(list(mask) + [False]):
        if m and s is None:
            s = k
        if not m and s is not None:
            out.append((s, k - 1)); s = None
    return out


def run(tool, p, ctx):
    if tool == "sensors":
        sk = p["sensor"]; lo, hi = float(p["t_min"]), float(p["t_max"])
        if hi <= lo:
            raise ValueError("Üst sıcaklık alttan büyük olmalı")
        name, unit, tmax = SENS[sk]
        T = np.linspace(max(lo, -200), min(hi, tmax), int(p["points"])); cjc = float(p["cjc"])
        if sk == "tc_k":
            x = tc_k_mv(T) - float(tc_k_mv(cjc)); back = tc_k_temp(x, cjc)
        elif sk.startswith("rtd"):
            r0 = 100.0 if sk == "rtd_pt100" else 1000.0
            x = rtd_ohm(T, r0); back = rtd_temp(x, r0)
        else:
            T = np.clip(T, -40, 150); x = ntc_ohm(T); back = ntc_temp(x)
        err = np.abs(back - T)
        sens = np.gradient(x, T)
        return R.result(
            kpis=[R.kpi("Sensör", name), R.kpi("Maks. geri dönüşüm hatası", float(err.max()), "°C", "ok" if err.max() < 0.1 else "warn"),
                  R.kpi("Hassasiyet (orta)", float(sens[len(sens) // 2]), unit + "/°C")],
            charts=[R.line(f"{name}: çıkış–sıcaklık", T, {unit: x}, "°C", unit),
                    R.line("Hassasiyet", T, {unit + "/°C": sens}, "°C", unit + "/°C")],
            tables=[R.table("Dönüşüm", ["T (°C)", unit, "T geri (°C)", "Hata"], [[float(a), float(b), float(c), float(d)] for a, b, c, d in zip(T, x, back, err)][:40])],
            notes=["Tip K: NIST ITS-90 polinomu, soğuk nokta telafisi; RTD: Callendar–Van Dusen; NTC: Steinhart–Hart (jenerik 10k katsayıları)."])
    if tool == "profile":
        s, t, T = _temp(p, ctx); fs = s["fs"]
        w = max(1, int(float(p["smooth_s"]) * fs)); Ts = np.convolve(np.pad(T, (w // 2, w - w // 2 - 1), mode="edge"), np.ones(w) / w, "valid")
        dT = np.gradient(Ts, 1 / fs)
        tail = T[int(len(T) * 0.8):]
        slope = np.polyfit(t, T, 1)[0] * 60
        hi, lo, lim = float(p["t_high"]), float(p["t_low"]), float(p["rate_limit"])
        ev = []
        for a, b in _runs(T > hi):
            ev.append(["Üst eşik aşıldı", float(t[a]), float(T[a:b + 1].max())])
        for a, b in _runs(T < lo):
            ev.append(["Alt eşik altında", float(t[a]), float(T[a:b + 1].min())])
        for a, b in _runs(np.abs(dT) > lim):
            ev.append(["Hızlı değişim", float(t[a]), float(dT[a:b + 1][np.argmax(np.abs(dT[a:b + 1]))])])
        ev.sort(key=lambda e: e[1])
        rep = [["Tmin", float(T.min()), "°C"], ["Tmax", float(T.max()), "°C"], ["Tort", float(T.mean()), "°C"],
               ["Isınma hızı (maks)", float(dT.max()), "°C/s"], ["Soğuma hızı (min)", float(dT.min()), "°C/s"],
               ["Kararlılık σ (son %20)", float(tail.std()), "°C"], ["Trend", float(slope), "°C/dk"]]
        return R.result(
            kpis=[R.kpi("Maks. ısınma hızı", float(dT.max()), "°C/s"), R.kpi("Maks. soğuma hızı", float(dT.min()), "°C/s"),
                  R.kpi("Kararlılık σ (son %20)", float(tail.std()), "°C", "ok" if tail.std() < 2 else "warn"),
                  R.kpi("Trend", float(slope), "°C/dk"), R.kpi("Tmax", float(T.max()), "°C", "alarm" if T.max() > hi else "ok"),
                  R.kpi("Olay sayısı", len(ev))],
            charts=[R.line("Sıcaklık–zaman", t, {"T (°C)": T, "Eşik üst": np.full_like(T, hi), "Eşik alt": np.full_like(T, lo)}, "s", "°C"),
                    R.line("dT/dt", t, {"°C/s": dT}, "s", "°C/s")],
            tables=[R.table("Termal olaylar", ["Olay", "Zaman (s)", "Değer"], ev), R.table("Termal rapor", ["Büyüklük", "Değer", "Birim"], rep)],
            simulated=s["simulated"])
    if tool == "multipoint":
        s, t, T0 = _temp(p, ctx); n = int(p["n_points"]); sp = float(p["spread"]) / 100
        base = float(p["baseline"]); rng = np.random.default_rng(7)
        M = np.array([base + (T0 - base) * (1 + sp * (k - (n - 1) / 2) / max(n - 1, 1) * 2) + 0.2 * rng.standard_normal(len(t)) for k in range(n)])
        s2, _, Tr = _temp(p, ctx, "source2"); m = min(len(Tr), M.shape[1])
        r = float(np.corrcoef(M.mean(0)[:m], Tr[:m])[0, 1]); a1, a0 = np.polyfit(Tr[:m], M.mean(0)[:m], 1)
        unif = M.max(0) - M.min(0); tail = slice(int(len(t) * 0.8), None)
        means = M[:, tail].mean(1); grad = np.diff(means) / float(p["spacing"])
        return R.result(
            kpis=[R.kpi("Düzgünlük (son %20, maks−min)", float(unif[tail].mean()), "°C"), R.kpi("Maks. fark", float(unif.max()), "°C"),
                  R.kpi("Maks. gradyan", float(np.abs(grad).max()), "°C/mm"), R.kpi("Korelasyon r", r), R.kpi("Eğim", float(a1))],
            charts=[R.line("Çok noktalı sıcaklık", t, {f"P{k + 1}": M[k] for k in range(n)}, "s", "°C"),
                    R.line("Düzgünsüzlük (maks−min)", t, {"ΔT": unif}, "s", "°C"),
                    R.bar("Nokta başına ortalama (son %20)", [f"P{k + 1}" for k in range(n)], means, "", "°C")],
            tables=[R.table("Gradyan", ["Aralık", "ΔT/Δx (°C/mm)"], [[f"P{k + 1}→P{k + 2}", float(g)] for k, g in enumerate(grad)])],
            simulated=True)
    if tool == "cycling":
        s, t, T = _temp(p, ctx); ptp = np.ptp(T)
        pk, _ = sps.find_peaks(T, prominence=0.3 * ptp); vl, _ = sps.find_peaks(-T, prominence=0.3 * ptp)
        if len(pk) == 0:
            raise ValueError("Çevrim bulunamadı")
        dT = np.gradient(T, t)
        rows = [[i + 1, float(t[k]), float(T[k])] for i, k in enumerate(pk)]
        return R.result(
            kpis=[R.kpi("Çevrim sayısı", int(len(pk))), R.kpi("Tmax ort.", float(T[pk].mean()), "°C"),
                  R.kpi("Tmin ort.", float(T[vl].mean()) if len(vl) else None, "°C"),
                  R.kpi("Çevrim genliği ΔT", float(T[pk].mean() - T[vl].mean()) if len(vl) else None, "°C"),
                  R.kpi("Maks. rampa", float(np.percentile(dT, 95)), "°C/s")],
            charts=[R.line("Termal çevrim", t, {"T": T}, "s", "°C")],
            tables=[R.table("Tepe noktaları", ["#", "Zaman (s)", "Tmax"], rows[:30])], simulated=s["simulated"])
    if tool == "camera":
        try:
            rows = [[float(x) for x in ln.replace(",", " ").replace(";", " ").split()] for ln in str(p["matrix"]).splitlines() if ln.strip()]
            Z = np.array(rows, float)
        except ValueError:
            raise ValueError("Matris yalnızca sayı içermeli ve satırlar eşit uzunlukta olmalı")
        if Z.ndim != 2 or Z.shape[0] < 2 or Z.shape[1] < 2:
            raise ValueError("En az 2×2 matris gerekli")
        r, c = np.unravel_index(np.argmax(Z), Z.shape)
        return R.result(
            kpis=[R.kpi("Tmax", float(Z.max()), "°C", "alarm" if Z.max() > float(p["alarm"]) else "ok"), R.kpi("Tmin", float(Z.min()), "°C"),
                  R.kpi("Tort", float(Z.mean()), "°C"), R.kpi("Sıcak nokta (satır,sütun)", f"{r},{c}"), R.kpi("Düzgünlük σ", float(Z.std()), "°C")],
            charts=[R.heatmap("Termal harita", np.arange(Z.shape[1]), np.arange(Z.shape[0]), Z, "x", "y", "°C")],
            notes=["Dosya/CSV içe aktarma; kamera bağlantısı değil."])
    raise KeyError(tool)
