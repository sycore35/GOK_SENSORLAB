"""45 — Structural Health Monitoring."""
import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, html_table, peak_freq, rms, theil, tool, write_html


def mac(a, b):
    a = np.asarray(a, float); b = np.asarray(b, float)
    return float((a @ b) ** 2 / ((a @ a) * (b @ b)))


def track_series(f0, damage_pct, alpha_pct_per_c, n, seed=1, fs=2000.0, dur=1.0):
    """n pencere: sönümlü ton (f = f0·(1−hasar·k/n)·(1+α·ΔT)) + gürültü; FFT ile frekans kestirimi."""
    rng = np.random.default_rng(seed); t = np.arange(int(fs * dur)) / fs
    temps = 15 + 10 * np.sin(2 * np.pi * np.arange(n) / max(n / 2, 1)) + rng.normal(0, 0.3, n)
    ftrue = f0 * (1 - damage_pct / 100 * (np.arange(n) / (n - 1)) ** 2) * (1 + alpha_pct_per_c / 100 * (temps - 15))
    est = []
    for k in range(n):
        x = np.sin(2 * np.pi * ftrue[k] * t) * np.exp(-3 * t) + 0.05 * rng.standard_normal(len(t))
        est.append(peak_freq(x, fs))
    return np.array(est), temps, ftrue


MODULE = {
    "id": 45, "slug": "shm", "name": "Structural Health Monitoring", "tr": "Yapısal sağlık izleme", "category": "engineering",
    "summary": "Doğal frekans takibi ve sıcaklık telafisi, çok noktalı titreşim/MAC, gerinim-eğim trendi, olay geçmişi ve sağlık raporu.",
    "features": feats(
        "Long-term Structural Monitoring; Multi-point Vibration; Structural Frequency Tracking; Natural Frequency Shift; "
        "Strain Trend Monitoring; Tilt Monitoring; Displacement Monitoring; Temperature Compensation; "
        "Structural Anomaly Detection; Sensor Network Monitoring; Event History; Long-term Health Dashboard; "
        "Structural Comparison; Condition Monitoring Reports"),
    "tools": [
        tool("track", "Frekans takibi · kayma · sıcaklık telafisi · anomali",
             [P.num("f0", "Temel doğal frekans", 12.0, 0.5, 500, "Hz"), P.num("damage", "Sentetik hasar (frekans düşüşü)", 4.0, 0, 50, "%"),
              P.num("alpha", "Sıcaklık katsayısı", -0.03, -1, 1, "%/°C"), P.int("n", "Pencere sayısı", 40, 10, 200),
              P.num("z_limit", "Anomali eşiği", 3.0, 1, 10, "σ")]),
        tool("multipoint", "Çok noktalı titreşim · sensör ağı · yapı karşılaştırma",
             [P.int("n_sensors", "Sensör sayısı", 6, 2, 16), P.num("freq", "Mod frekansı", 8, 0.5, 200, "Hz"),
              P.num("amp", "Tepe genlik", 1.0, 0.001, 100), P.num("shape_change", "Hasarlı yapı şekil bozulması", 0.15, 0, 1),
              P.int("dead", "Arızalı sensör indeksi (0=yok)", 0, 0, 16)]),
        tool("strain", "Gerinim · eğim · yer değiştirme trendi",
             [P.sel("quantity", "Büyüklük", [("strain", "Gerinim (¼ köprü)"), ("tilt", "Eğim (ivmeölçer)"), ("disp", "Yer değiştirme")], "strain"),
              P.source(default="gen:drift"), *G(amp=0.002, noise=0.0002, fs=0.1, duration=36000),
              P.num("gf", "Gauge faktörü", 2.0, 0.5, 10), P.num("temp_coef", "Sıcaklık telafi katsayısı", 0.0, -1, 1, "birim/°C")]),
        tool("events", "Olay geçmişi · sağlık panosu · rapor",
             [P.sel("action", "İşlem", [("dashboard", "Pano"), ("add", "Olay ekle"), ("list", "Listele"), ("report", "Rapor yaz")], "dashboard"),
              P.text("what", "Olay", "Eşik aşımı"), P.sel("severity", "Önem", ["low", "medium", "high"], "medium")],
             mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "track":
        n = int(p["n"]); est, temps, ftrue = track_series(p["f0"], p["damage"], p["alpha"], n)
        # sıcaklık regresyonu: tam seride değil, ilk %30 (hasarsız referans) üzerinden
        k = max(5, n // 3); slope = np.polyfit(temps[:k], est[:k], 1)[0]
        comp = est - slope * (temps - temps[:k].mean())
        base = comp[:k]; mu, sd = float(base.mean()), float(base.std() or 1e-9)
        z = (comp - mu) / sd; anom = np.abs(z) > p["z_limit"]
        shift = float((comp[-5:].mean() - mu) / mu * 100)
        return R.result(
            kpis=[R.kpi("Temel frekans (referans)", mu, "Hz"), R.kpi("Frekans kayması", shift, "%", "alarm" if abs(shift) > 2 else "ok"),
                  R.kpi("Sıcaklık duyarlılığı", float(slope), "Hz/°C"), R.kpi("Anomali penceresi", int(anom.sum()), "", "alarm" if anom.any() else "ok")],
            charts=[R.line("Doğal frekans takibi", np.arange(n), {"ham": est, "sıcaklık telafili": comp}, "Pencere", "Hz"),
                    R.line("Sıcaklık", np.arange(n), {"T": temps}, "Pencere", "°C")],
            data={"shift_pct": shift, "slope": float(slope), "anomalies": int(anom.sum()), "mu": mu}, simulated=True,
            notes=["Sentetik sönümlü yapı yanıtı; telafi, ilk üçte birlik referans penceresinden doğrusal regresyonla yapılır."])
    if tool_id == "multipoint":
        n = int(p["n_sensors"]); x = (np.arange(n) + 1) / (n + 1)
        base = np.sin(np.pi * x); dmg = base * (1 + p["shape_change"] * np.cos(3 * np.pi * x)); fs = 500.0; t = np.arange(1000) / fs
        rng = np.random.default_rng(3); rows = []; rmss = []
        for i in range(n):
            sig = p["amp"] * dmg[i] * np.sin(2 * np.pi * p["freq"] * t) + 0.01 * rng.standard_normal(len(t))
            if p["dead"] == i + 1:
                sig = np.zeros(len(t))
            r = rms(sig); rmss.append(r)
            st = "ARIZALI (sinyal yok)" if r < 1e-6 else "ok"
            rows.append([i + 1, round(float(x[i]), 3), r, peak_freq(sig, fs) if r > 1e-6 else None, st])
        m = mac(base, dmg)
        return R.result(kpis=[R.kpi("MAC (sağlam ↔ hasarlı)", m, "", "ok" if m > 0.95 else "alarm"),
                              R.kpi("Çalışan sensör", sum(r[4] == "ok" for r in rows), f"/{n}"), R.kpi("Maks RMS", float(max(rmss)))],
                        charts=[R.bar("Nokta RMS", [f"S{i + 1}" for i in range(n)], rmss),
                                R.line("Mod şekli", x, {"sağlam": base, "hasarlı": dmg}, "x/L")],
                        tables=[R.table("Sensör ağı", ["Sensör", "x/L", "RMS", "Tepe Hz", "Durum"], rows)],
                        data={"mac": m}, simulated=True)
    if tool_id == "strain":
        s = ctx.signal(p); t, v = s["t"], s["v"]; q = p["quantity"]
        if q == "strain":   # ¼ köprü: ε = 4·Vr / (GF·(1 − 2·Vr)), Vr = çıkış/uyarma oranı
            y = 4 * v / (p["gf"] * (1 - 2 * v)) * 1e6; u = "µε"
        elif q == "tilt":
            y = np.degrees(np.arcsin(np.clip(v, -1, 1))); u = "°"   # v = ivme/g (statik)
        else:
            y = v * 1000; u = "mm"
        tr = theil(t / 3600, y)
        return R.result(kpis=[R.kpi("Trend", tr["slope"], u + "/saat"), R.kpi("Mann–Kendall p", tr["p"], "", "warn" if tr["p"] < 0.05 else "ok"),
                              R.kpi("Son değer", float(y[-1]), u), R.kpi("Değişim", float(y[-1] - y[0]), u)],
                        charts=[R.line("Uzun dönem trend", t / 3600, {u: y}, "t (saat)", u)],
                        data={"slope": tr["slope"], "unit": u}, simulated=s["simulated"],
                        notes=["Gerinim: ¼ köprü kabulü, Vr = ΔV/V_uyarma."])
    if tool_id == "events":
        st = ctx.store("shm_events"); a = p["action"]
        if a == "add":
            st.add({"what": p["what"], "severity": p["severity"]})
        rows = st.all(); w = {"low": 1, "medium": 3, "high": 8}
        score = max(0.0, 100 - sum(w[r["severity"]] for r in rows))
        res = R.result(kpis=[R.kpi("Sağlık endeksi", score, "/100", "ok" if score > 80 else "warn" if score > 50 else "alarm"),
                             R.kpi("Olay sayısı", len(rows)), R.kpi("Yüksek önemli", sum(r["severity"] == "high" for r in rows))],
                       tables=[R.table("Olay geçmişi", ["Zaman", "Olay", "Önem"], [[r["created"], r["what"], r["severity"]] for r in rows[-30:]])],
                       data={"score": score, "n": len(rows)})
        if a == "report":
            path = write_html("reports", "shm_report", "Yapısal Sağlık Raporu",
                              html_table(["Zaman", "Olay", "Önem"], [[r["created"], r["what"], r["severity"]] for r in rows]) + f"<p>Sağlık endeksi: {score:.0f}</p>")
            res["notes"].append(f"Rapor yazıldı: {path}")
        return res
    raise KeyError(tool_id)
