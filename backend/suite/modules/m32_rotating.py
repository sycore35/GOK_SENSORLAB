"""32 — Rotating Machinery Diagnostics."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D
from backend.suite.modules.m22_fft import amp_spectrum

MODULE = {
    "id": 32, "slug": "rotating", "name": "Rotating Machinery Diagnostics", "tr": "Döner makine teşhisi", "category": "engineering",
    "summary": "Takometre RPM, 1X/2X/3X harmonikleri, run-up/coast-down (Bode/Nyquist), rezonans, orbit ve burulma titreşimi.",
    "features": ["RPM Analysis", "Tachometer Integration", "Order Tracking", "Run-up Analysis", "Coast-down Analysis",
                 "1X / 2X / 3X Harmonic Analysis", "Shaft Speed Variation", "Rotational Frequency Analysis",
                 "Torsional Vibration", "Eccentricity Detection", "Misalignment Analysis", "Unbalance Detection",
                 "Resonance Detection", "Bode Plot", "Nyquist Plot", "Shaft Orbit", "Polar Plot", "Rotational Trend Analysis"],
    "tools": [
        {"id": "rpm", "title": "Takometre darbelerinden RPM · hız değişimi · trend", "params": [
            P.source(default="gen:pulse"), *D.gen_params(freq=25, noise=0.0, fs=5000, duration=2), P.int("ppr", "Devir başına darbe", 1, 1, 1000)]},
        {"id": "harmonics", "title": "1X/2X/3X harmonikleri · dengesizlik · hizalama", "params": [
            P.source(default="gen:rotating"), *D.gen_params(amp=1, noise=0.02, fs=5000, duration=2), P.num("rpm", "Devir (RPM)", 1800, 30, 60000, "rpm"),
            P.int("n_order", "Harmonik sayısı", 5, 3, 12)]},
        {"id": "runup", "title": "Run-up / coast-down · Bode · Nyquist · rezonans · order", "params": [
            P.sel("mode", "Mod", [("up", "Run-up"), ("down", "Coast-down")], "up"), P.num("rpm_lo", "Düşük RPM", 300, 30, 20000, "rpm"),
            P.num("rpm_hi", "Yüksek RPM", 3000, 60, 40000, "rpm"), P.num("fn", "Sistem doğal frekansı", 30, 2, 500, "Hz"),
            P.num("zeta", "ζ", 0.05, 0.005, 0.5), P.num("noise", "Gürültü σ", 0.02, 0, 2), P.num("duration", "Süre", 6, 2, 60, "s")]},
        {"id": "orbit", "title": "Mil orbiti (X–Y yakınlık probları)", "params": [
            P.num("ax", "X 1X genliği", 50, 1, 1000, "µm"), P.num("ay", "Y 1X genliği", 30, 1, 1000, "µm"),
            P.num("phase", "Y fazı (X'e göre)", 90, -180, 180, "°"), P.num("a2x", "2X genliği", 5, 0, 500, "µm"),
            P.num("rpm", "Devir", 1800, 30, 60000, "rpm")]},
        {"id": "torsional", "title": "Burulma titreşimi (kodlayıcı darbelerinden)", "params": [
            P.num("rpm", "Devir", 1500, 60, 30000, "rpm"), P.int("ppr", "Devir başına darbe", 60, 8, 2048),
            P.num("f_tors", "Burulma frekansı", 40, 2, 400, "Hz"), P.num("amp_deg", "Burulma genliği", 0.3, 0.001, 10, "°"),
            P.num("duration", "Süre", 2, 0.5, 20, "s")]},
    ],
}


def edge_times(x, t):
    mid = 0.5 * (np.max(x) + np.min(x)); i = np.where((x[:-1] < mid) & (x[1:] >= mid))[0]
    return t[i] + (mid - x[i]) / (x[i + 1] - x[i]) * (t[i + 1] - t[i])


def run(tool, p, ctx):
    if tool == "rpm":
        s = ctx.signal(p); te = edge_times(s["v"], s["t"])
        if len(te) < 3:
            raise ValueError("Yeterli takometre darbesi yok")
        r = 60 / (np.diff(te) * p["ppr"]); tm = te[1:]
        return R.result(kpis=[R.kpi("Ortalama RPM", float(r.mean()), "rpm"), R.kpi("Dönme frekansı", float(r.mean() / 60), "Hz"),
                              R.kpi("Hız değişimi (std)", float(r.std()), "rpm"), R.kpi("Hız dalgalanması", float((r.max() - r.min()) / r.mean() * 100), "%"),
                              R.kpi("Darbe sayısı", len(te))],
                        charts=[R.line("RPM trendi", tm, {"rpm": r}, "Zaman (s)", "rpm")], simulated=s["simulated"])
    if tool == "harmonics":
        s = ctx.signal(p); fs = s["fs"]; x = s["v"] - s["v"].mean(); fr = p["rpm"] / 60
        nc = int(len(x) / fs * fr); n = int(round(nc * fs / fr))
        if nc < 2:
            raise ValueError("Kayıt en az 2 devir içermeli")
        x = x[:n]; t = np.arange(n) / fs; rows = []; amp = {}
        for k in range(1, int(p["n_order"]) + 1):
            z = 2 * np.sum(x * np.exp(-2j * np.pi * k * fr * t)) / n
            amp[k] = abs(z); rows.append([f"{k}X", k * fr, abs(z), float(np.degrees(np.angle(z * 1j)))])
        a1 = amp[1]; r2 = amp[2] / a1 if a1 else 0; tot = np.sqrt(sum(v ** 2 for v in amp.values()))
        sub = float(np.max(np.abs(np.fft.rfft(x * np.hanning(n)))[1:]) )
        flags = [["Dengesizlik", "1X baskın (1X/toplam > %80 ve 2X/1X < 0.5)", a1 / tot > 0.8 and r2 < 0.5],
                 ["Hizalama hatası", "2X/1X > 0.5", r2 > 0.5],
                 ["Eksantriklik / gevşeklik", "3X ve üzeri / 1X > 0.5", sum(amp[k] for k in amp if k >= 3) / a1 > 0.5 if a1 else False]]
        return R.result(kpis=[R.kpi("Dönme frekansı", fr, "Hz"), R.kpi("1X genliği", a1, s["unit"]), R.kpi("2X/1X", r2),
                              R.kpi("Dengesizlik göstergesi", "VAR" if flags[0][2] else "yok", "", "warn" if flags[0][2] else "ok"),
                              R.kpi("Hizalama göstergesi", "VAR" if flags[1][2] else "yok", "", "warn" if flags[1][2] else "ok")],
                        charts=[R.bar("Harmonik genlikleri", [r[0] for r in rows], [r[2] for r in rows], "Harmonik", s["unit"])],
                        tables=[R.table("Senkron harmonikler", ["Harmonik", "Frekans (Hz)", "Genlik", "Faz (°, cos referanslı)"], rows),
                                R.table("Kural tabanlı göstergeler", ["Durum", "Kural", "Tetiklendi"], [[a, b, "evet" if c else "hayır"] for a, b, c in flags])],
                        notes=["Tam devir sayısı üzerinde senkron DFT (sızıntısız). Göstergeler basit kurallardır; kesin teşhis yerine ön uyarıdır."],
                        simulated=s["simulated"])
    if tool == "runup":
        fs = 2000.0; T = float(p["duration"]); n = int(fs * T); t = np.arange(n) / fs; lo, hi = p["rpm_lo"], p["rpm_hi"]
        if hi <= lo:
            raise ValueError("Yüksek RPM > düşük RPM olmalı")
        rpm = lo + (hi - lo) * t / T if p["mode"] == "up" else hi * (lo / hi) ** (t / T)
        f = rpm / 60; th = 2 * np.pi * np.cumsum(f) / fs; r = f / p["fn"]; z = p["zeta"]
        A = r ** 2 / np.sqrt((1 - r ** 2) ** 2 + (2 * z * r) ** 2); ph = -np.arctan2(2 * z * r, 1 - r ** 2)
        rng = np.random.default_rng(2)
        x = A * np.sin(th + ph) + 0.15 * A * np.sin(2 * th + 0.5) + p["noise"] * rng.standard_normal(n)
        w = x * np.exp(-1j * th); sos = sps.butter(4, 3.0, "low", fs=fs, output="sos")
        c = 2 * (sps.sosfiltfilt(sos, w.real) + 1j * sps.sosfiltfilt(sos, w.imag)) * 1j  # sin referanslı
        amp = np.abs(c); phase = np.degrees(np.unwrap(np.angle(c)))
        m = slice(int(0.05 * n), int(0.95 * n)); k0 = int(np.argmax(amp[m])) + m.start
        o = np.argsort(rpm[m]); fr_s = f[m][o]; am_s = amp[m][o]
        fn_e, ze = D.half_power(fr_s, am_s)
        # açı alanı order takibi
        thg = np.linspace(th[0], th[-1], int((th[-1] - th[0]) / (2 * np.pi) * 32)); xa = np.interp(thg, th, x)
        revs = (thg[-1] - thg[0]) / (2 * np.pi); O = np.abs(np.fft.rfft(xa * np.hanning(len(xa)))) * 4 / len(xa); ords = np.arange(len(O)) / revs
        mo = ords < 6
        rows = [[f"{k}X", float(O[np.argmin(np.abs(ords - k))])] for k in (1, 2, 3)]
        return R.result(
            kpis=[R.kpi("Rezonans devri", float(rpm[k0]), "rpm"), R.kpi("Rezonans frekansı (yarı-güç)", fn_e, "Hz"), R.kpi("Gerçek fn", p["fn"], "Hz"),
                  R.kpi("ζ (yarı-güç)", ze), R.kpi("Q", 1 / (2 * ze) if ze else None), R.kpi("Tepe 1X genlik", float(amp[k0]))],
            charts=[R.line("Bode: genlik", rpm[m], {"1X genlik": amp[m]}, "rpm", ""), R.line("Bode: faz", rpm[m], {"faz (°)": phase[m]}, "rpm", "°"),
                    R.line("Nyquist / kutupsal (Re–Im)", c.real[m], {"Im": c.imag[m]}, "Re", "Im", kind="scatter"),
                    R.line("Order spektrumu (açı alanı)", ords[mo], {"genlik": O[mo]}, "order", "")],
            tables=[R.table("Order genlikleri", ["Order", "Genlik"], rows)],
            notes=["Sentetik rotor; Vold-Kalman yerine senkron demodülasyon + alçak geçiren (3 Hz). Faz, sin referanslıdır."], simulated=True)
    if tool == "orbit":
        fs = 5000.0; fr = p["rpm"] / 60; t = np.arange(int(fs * 4 / fr)) / fs; w = 2 * np.pi * fr * t; ph = np.radians(p["phase"])
        x = p["ax"] * np.sin(w) + p["a2x"] * np.sin(2 * w); y = p["ay"] * np.sin(w - ph) + p["a2x"] * 0.5 * np.cos(2 * w)
        ev = np.linalg.eigvalsh(np.cov(np.vstack([x - x.mean(), y - y.mean()]))); maj, mnr = 2 * np.sqrt(2 * ev[1]), 2 * np.sqrt(2 * ev[0])
        L = np.sum((x[:-1] - 0) * np.diff(y) - (y[:-1] - 0) * np.diff(x)); prec = "ileri (forward)" if L > 0 else "geri (backward)"
        n2 = int(2 * fs / fr)
        return R.result(kpis=[R.kpi("Büyük eksen", float(maj), "µm"), R.kpi("Küçük eksen", float(mnr), "µm"), R.kpi("Eksantriklik oranı", float(mnr / maj)),
                              R.kpi("Presesyon", prec), R.kpi("Tepe (X)", float(np.max(np.abs(x))), "µm")],
                        charts=[R.line("Mil orbiti (2 devir)", x[:n2], {"Y": y[:n2]}, "X (µm)", "Y (µm)", kind="scatter")],
                        notes=["Presesyon işareti Σ(x·dy − y·dx); +X→+Y saat yönü tersi dönüş varsayılır."], simulated=True)
    if tool == "torsional":
        fr = p["rpm"] / 60; T = p["duration"]; fs0 = 20000.0; t = np.arange(int(fs0 * T)) / fs0; eps = np.radians(p["amp_deg"])
        th = 2 * np.pi * fr * t + eps * np.sin(2 * np.pi * p["f_tors"] * t)
        k = np.arange(1, int(th[-1] / (2 * np.pi) * p["ppr"]))
        tk = np.interp(k * 2 * np.pi / p["ppr"], th, t)
        dev = k * 2 * np.pi / p["ppr"] - 2 * np.pi * fr * tk  # beklenen düzgün açıdan sapma (rad)
        fs = 1000.0; tu = np.arange(tk[0], tk[-1], 1 / fs); d = np.interp(tu, tk, dev); d -= np.polyval(np.polyfit(tu, d, 1), tu)
        f, a, _ = amp_spectrum(d, fs, "hann")
        pk = int(np.argmax(a[1:])) + 1
        return R.result(kpis=[R.kpi("Burulma frekansı", float(f[pk]), "Hz"), R.kpi("Burulma genliği", float(np.degrees(a[pk])), "°"),
                              R.kpi("Gerçek genlik", p["amp_deg"], "°"), R.kpi("Hız sapması (tepe)", float(np.degrees(a[pk]) * 2 * np.pi * f[pk] / 6), "rpm")],
                        charts=[R.line("Açısal sapma", tu, {"°": np.degrees(d)}, "Zaman (s)", "°"), R.line("Burulma spektrumu", f, {"°": np.degrees(a)}, "Hz", "°")],
                        notes=["Darbe zamanlarından açısal sapma; düzgün aralıklı ızgaraya interpolasyon."], simulated=True)
    raise KeyError(tool)
