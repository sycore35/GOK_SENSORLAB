"""52 — Test Procedure Library (parametrik, sentetik veriyle çalışan test prosedürleri)."""
import json

import numpy as np
from scipy import signal as sps

from backend.suite import signals
from backend.suite.contract import P, R
from backend.suite.modules._common3 import feats, peak_freq, rms, safe_expr, step_info, tool


def _g(kind, **kw):
    t, v, fs = signals.generate(kind, kw); return t, v, fs


def p_sensor_response(q):
    t, v, fs = _g("step", fn=q["fn"], zeta=q["zeta"], amp=1, noise=0.002, fs=2000, duration=1)
    s = step_info(t, v)
    return [("Yükselme süresi", s["rise"], "s"), ("Aşım", s["overshoot_pct"], "%"), ("Yerleşme", s["settling"], "s")], [("Yükselme ≤ limit", s["rise"] <= q["rise_max"], f"{s['rise']:.4f} s")]


def p_piezo_impact(q):
    t, v, fs = _g("impact", fn=q["fn"], zeta=q["zeta"], amp=q["amp"], noise=0, fs=20000, period=0.5, duration=0.5)
    pk, _ = sps.find_peaks(v, height=0.02 * v.max()); d = np.log(v[pk[0]] / v[pk[min(5, len(pk) - 1)]]) / min(5, len(pk) - 1)
    z = d / np.sqrt(4 * np.pi ** 2 + d ** 2); f = peak_freq(v[:int(0.2 * fs)], fs)
    return [("Tepe", float(v.max()), "V"), ("Doğal frekans", f, "Hz"), ("Sönüm oranı ζ (log. azalma)", float(z), "")], [("fn toleransı", abs(f - q["fn"]) / q["fn"] < 0.03, f"{f:.1f} Hz")]


def p_hall_rpm(q):
    fs = 20000.0; t = np.arange(int(fs * 1.0)) / fs; f = q["rpm"] / 60 * q["ppr"]; v = (np.sin(2 * np.pi * f * t) > 0).astype(float)
    edges = int(np.sum(np.diff(v) > 0)); rpm = edges / q["ppr"] * 60 / 1.0
    return [("Kenar sayısı", edges, ""), ("Ölçülen devir", rpm, "dev/dak")], [("Devir hatası < 1%", abs(rpm - q["rpm"]) / q["rpm"] < 0.01, f"{rpm:.1f}")]


def p_vibration(q):
    t, v, fs = _g("rotating", rpm=q["rpm"], amp=q["amp"], noise=0.02, fs=5000, duration=2)
    r = rms(v - v.mean()); z = "A" if r < 1.12 else "B" if r < 2.8 else "C" if r < 7.1 else "D"
    return [("RMS hız", r, "mm/s"), ("ISO 10816 bölgesi", z, ""), ("Baskın frekans", peak_freq(v, fs), "Hz")], [("Bölge A/B", z in "AB", z)]


def p_motor(q):
    t, v, fs = _g("rotating", rpm=q["rpm"], amp=1, noise=0.01, fs=5000, duration=2); f1 = q["rpm"] / 60
    X = np.abs(np.fft.rfft(v * np.hanning(len(v)))); fr = np.fft.rfftfreq(len(v), 1 / fs)
    a = lambda f: float(X[np.argmin(np.abs(fr - f))]); r2, r3 = a(2 * f1) / a(f1), a(3 * f1) / a(f1)
    return [("1X frekansı", f1, "Hz"), ("2X/1X", r2, ""), ("3X/1X", r3, "")], [("Hizasızlık göstergesi 2X/1X < 0.5", r2 < 0.5, f"{r2:.2f}")]


def p_cal_ver(q):
    pts = np.array([0, 25, 50, 75, 100.0]); meas = pts * q["gain"] + q["offset"]; err = (meas - pts) / 100 * 100
    return [("Maks hata", float(np.max(np.abs(err))), "%FS")], [("Hata ≤ tolerans", float(np.max(np.abs(err))) <= q["tol_pct"], f"{np.max(np.abs(err)):.3f} %FS")]


def p_repeat(q):
    r = [rms(_g("sine", amp=1, noise=q["noise"], seed=s, fs=2000, duration=0.5)[1]) for s in range(int(q["n"]))]
    cv = float(np.std(r, ddof=1) / np.mean(r) * 100)
    return [("Ortalama RMS", float(np.mean(r)), ""), ("s", float(np.std(r, ddof=1)), ""), ("CV", cv, "%")], [("CV ≤ limit", cv <= q["cv_max"], f"{cv:.3f} %")]


def p_reprod(q):
    ops = [[rms(_g("sine", amp=1 + 0.004 * o, noise=q["noise"], seed=10 * o + s, fs=2000, duration=0.5)[1]) for s in range(5)] for o in range(3)]
    a = np.array(ops); sr2 = float(a.var(axis=1, ddof=1).mean()); sb2 = max(float(a.mean(axis=1).var(ddof=1)) - sr2 / 5, 0); sR = float(np.sqrt(sr2 + sb2))
    return [("s_r (tekrarlanabilirlik)", float(np.sqrt(sr2)), ""), ("s_R (yeniden üretilebilirlik)", sR, "")], [("s_R ≤ limit", sR <= q["sR_max"], f"{sR:.5f}")]


def p_thermal(q):
    n = int(q["cycles"]); rate = q["rate"]; per = 2 * (q["t_hi"] - q["t_lo"]) / rate + 2 * q["dwell"]
    return [("Çevrim süresi", per, "dk"), ("Toplam süre", per * n / 60, "saat")], [("Hız ≤ 15 K/dk", rate <= 15, f"{rate} K/dk")]


def p_pressure(q):
    t, v, fs = _g("step", fn=q["fn"], zeta=0.6, amp=q["span"], noise=0.05, fs=1000, duration=1); s = step_info(t, v)
    return [("Yükselme", s["rise"], "s"), ("Aşım", s["overshoot_pct"], "%")], [("Aşım ≤ limit", s["overshoot_pct"] <= q["ov_max"], f"{s['overshoot_pct']:.1f} %")]


def p_endurance(q):
    n = int(q["cycles"]); x = np.linspace(0, n, 20); drift = q["drift_per_1k"] * x / 1000 + np.random.default_rng(1).normal(0, 0.002, 20)
    sl = float(np.polyfit(x / 1000, drift, 1)[0])
    return [("Sapma eğimi", sl, "birim/1000 çevrim"), ("Son sapma", float(drift[-1]), "")], [("Sapma ≤ limit", abs(float(drift[-1])) <= q["limit"], f"{drift[-1]:.4f}")]


def p_fatigue(q):
    D = sum(n / (q["C"] * s ** (-q["m"])) for s, n in zip(q["stress"], q["counts"]))
    return [("Miner hasarı D", float(D), "")], [("D < 1", D < 1, f"{D:.4f}")]


def p_pq(q):
    t, v, fs = _g("mains", freq=q["f"], amp=q["vrms"] * np.sqrt(2), noise=0, fs=10000, duration=1); r = rms(v)
    X = np.abs(np.fft.rfft(v)); k1 = int(q["f"]); thd = float(np.sqrt(np.sum(X[[h * k1 for h in range(2, 14)]] ** 2)) / X[k1] * 100)
    return [("Vrms", r, "V"), ("THD", thd, "%")], [("EN 50160: ±10 % Vn", abs(r - 230) / 230 <= 0.1, f"{r:.1f} V"), ("THD ≤ 8 %", thd <= 8, f"{thd:.2f} %")]


def p_custom(q):
    t, v, fs = _g(q["kind"], freq=q["freq"], amp=q["amp"], noise=0.02, fs=2000, duration=1)
    m = {"rms": rms(v), "peak": float(np.max(np.abs(v))), "mean": float(v.mean()), "freq": peak_freq(v, fs)}
    return [(k, x, "") for k, x in m.items()], [(q["expr"], bool(safe_expr(q["expr"])(**m)), "")]


PROCS = {
    "sensor_response": ("Sensor Response Test", p_sensor_response, {"fn": 10, "zeta": 0.5, "rise_max": 0.1}, ["Fonksiyon üreteci", "Veri toplama"], ["Test sensörü"]),
    "piezo_impact": ("Piezo Impact Test", p_piezo_impact, {"fn": 180, "zeta": 0.02, "amp": 1.0}, ["Darbe çekici", "Ölçüm yükselticisi"], ["Piezo ivmeölçer"]),
    "hall_rpm": ("Hall RPM Test", p_hall_rpm, {"rpm": 1500, "ppr": 4}, ["Motor/Dönüş kaynağı", "Takometre"], ["Hall sensör"]),
    "vibration": ("Vibration Test", p_vibration, {"rpm": 1800, "amp": 1.5}, ["Titreşim tablası/makine"], ["İvmeölçer"]),
    "motor": ("Motor Diagnostic Test", p_motor, {"rpm": 1800}, ["Motor", "Sürücü"], ["İvmeölçer", "Akım probu"]),
    "cal_verification": ("Calibration Verification", p_cal_ver, {"gain": 1.002, "offset": 0.05, "tol_pct": 0.5}, ["Referans standart"], ["Doğrulanan sensör"]),
    "repeatability": ("Repeatability Test", p_repeat, {"n": 10, "noise": 0.01, "cv_max": 1.0}, ["Sabit düzenek"], ["Test sensörü"]),
    "reproducibility": ("Reproducibility Test", p_reprod, {"noise": 0.01, "sR_max": 0.02}, ["Farklı operatör/ortam"], ["Test sensörü"]),
    "thermal_cycling": ("Thermal Cycling Test", p_thermal, {"t_lo": -20, "t_hi": 80, "rate": 10, "dwell": 15, "cycles": 10}, ["Termal oda"], ["Sıcaklık sensörü"]),
    "pressure_response": ("Pressure Response Test", p_pressure, {"fn": 30, "span": 100, "ov_max": 15}, ["Basınç kaynağı"], ["Basınç sensörü"]),
    "endurance": ("Endurance Test", p_endurance, {"cycles": 100000, "drift_per_1k": 0.001, "limit": 0.2}, ["Çevrim makinesi"], ["Test sensörü"]),
    "fatigue": ("Fatigue Test", p_fatigue, {"C": 1e12, "m": 3.0, "stress": [100, 150, 200], "counts": [1e5, 2e4, 3e3]}, ["Yorulma tezgâhı"], ["Gerinim ölçer"]),
    "power_quality": ("Power Quality Test", p_pq, {"f": 50, "vrms": 231}, ["Şebeke/Güç kaynağı"], ["Gerilim probu"]),
    "custom": ("Custom Test Procedure", p_custom, {"kind": "sine", "freq": 50, "amp": 1.0, "expr": "rms > 0.5 and rms < 0.9"}, ["Kullanıcı tanımlı"], ["Kullanıcı tanımlı"]),
}
OPTS = [(k, v[0]) for k, v in PROCS.items()]

MODULE = {
    "id": 52, "slug": "procedures", "name": "Test Procedure Library", "tr": "Test prosedürü kütüphanesi", "category": "automation",
    "summary": "14 hazır prosedür (sensör yanıtı, darbe, RPM, titreşim, motor, kalibrasyon doğrulama, yorulma...), sürümleme ve dokümantasyon.",
    "features": feats(
        "Sensor Response Test; Piezo Impact Test; Hall RPM Test; Vibration Test; Motor Diagnostic Test; Calibration Verification; "
        "Repeatability Test; Reproducibility Test; Thermal Cycling Test; Pressure Response Test; Endurance Test; Fatigue Test; "
        "Power Quality Test; Custom Test Procedure; Procedure Versioning; Procedure Documentation; "
        "Required Equipment Definition; Required Sensor Definition; Test Parameter Templates"),
    "tools": [
        tool("catalog", "Prosedür kataloğu · ekipman · sensör · parametre şablonları", []),
        tool("run", "Prosedürü çalıştır (sentetik veri)",
             [P.sel("procedure", "Prosedür", OPTS, "sensor_response"), P.text("overrides", "Parametre geçersiz kılma (JSON)", "{}"),
              P.text("saved", "Kayıtlı özel prosedür adı (boşsa kütüphane)", "")]),
        tool("save", "Özel prosedürü kaydet (sürümle)",
             [P.text("name", "Ad", "ozel_test_1"), P.sel("base", "Temel prosedür", OPTS, "custom"), P.text("params", "Parametreler (JSON)", '{"expr": "rms > 0.5"}'),
              P.text("equipment", "Gerekli ekipman (virgülle)", "Fonksiyon üreteci"), P.text("sensors", "Gerekli sensör (virgülle)", "İvmeölçer"), P.text("notes", "Açıklama", "")], mutates=True),
        tool("doc", "Prosedür dokümantasyonu", [P.sel("procedure", "Prosedür", OPTS, "vibration"), P.text("saved", "Kayıtlı özel prosedür (isteğe bağlı)", "")]),
    ],
}


def _params(o):
    try:
        d = json.loads(o or "{}")
    except ValueError:
        raise ValueError("Parametreler geçerli JSON olmalı.")
    if not isinstance(d, dict):
        raise ValueError("Parametreler bir JSON nesnesi olmalı.")
    return d


def _saved(ctx, name):
    c = [r for r in ctx.store("procedures").all() if r["name"] == name]
    if not c:
        raise ValueError("Kayıtlı prosedür bulunamadı.")
    return max(c, key=lambda r: r["version"])


def run(tool_id, p, ctx):
    if tool_id == "catalog":
        saved = ctx.store("procedures").all()
        rows = [[k, v[0], ", ".join(v[3]), ", ".join(v[4]), json.dumps(v[2], ensure_ascii=False)] for k, v in PROCS.items()]
        return R.result(kpis=[R.kpi("Hazır prosedür", len(PROCS)), R.kpi("Özel prosedür sürümü", len(saved))],
                        tables=[R.table("Kütüphane", ["Kod", "Ad", "Gerekli ekipman", "Gerekli sensör", "Varsayılan parametreler"], rows)], data={"n": len(PROCS)})
    if tool_id == "save":
        base = PROCS[p["base"]]; prm = _params(p["params"]); ver = 1 + max([r["version"] for r in ctx.store("procedures").all() if r["name"] == p["name"]] or [0])
        ctx.store("procedures").add({"name": p["name"], "version": ver, "base": p["base"], "params": prm, "equipment": [x.strip() for x in p["equipment"].split(",") if x.strip()],
                                     "sensors": [x.strip() for x in p["sensors"].split(",") if x.strip()], "notes": p["notes"]})
        return R.result(kpis=[R.kpi("Ad", p["name"]), R.kpi("Sürüm", ver), R.kpi("Temel", base[0])], data={"version": ver})
    if tool_id in ("run", "doc"):
        sv = _saved(ctx, p["saved"]) if p["saved"] else None
        key = sv["base"] if sv else p["procedure"]; name, fn, dflt, eq, sn = PROCS[key]
        q = {**dflt, **(sv["params"] if sv else {}), **(_params(p["overrides"]) if tool_id == "run" else {})}
        if sv:
            eq, sn = sv["equipment"] or eq, sv["sensors"] or sn
        if tool_id == "doc":
            rows = [["Prosedür", sv["name"] + f" v{sv['version']}" if sv else name], ["Amaç", fn.__doc__ or f"{name}: parametreli sentetik doğrulama akışı"],
                    ["Gerekli ekipman", ", ".join(eq)], ["Gerekli sensör", ", ".join(sn)], ["Parametre şablonu", json.dumps(q, ensure_ascii=False)],
                    ["Adımlar", "1) Düzeneği kur 2) Parametreleri gir 3) Prosedürü çalıştır 4) Geç/Kal ölçütlerini değerlendir 5) Rapor kaydet"]]
            return R.result(tables=[R.table("Prosedür dokümantasyonu", ["Alan", "İçerik"], rows)], data={"procedure": key, "params": q}, kpis=[R.kpi("Sürüm", sv["version"] if sv else 1)])
        metrics, checks = fn(q); ok = all(c[1] for c in checks)
        return R.result(kpis=[R.kpi(m[0], m[1], m[2]) for m in metrics] + [R.kpi("Sonuç", "GEÇTİ" if ok else "KALDI", "", "ok" if ok else "alarm")],
                        tables=[R.table("Geç/Kal ölçütleri", ["Ölçüt", "Sonuç", "Değer"], [[c[0], "GEÇTİ" if c[1] else "KALDI", c[2]] for c in checks])],
                        data={"ok": bool(ok), "metrics": {m[0]: m[1] for m in metrics}, "params": q}, simulated=True,
                        notes=["Veri sentetiktir; gerçek prosedür için gerekli ekipman/sensör kanalları bağlanmalıdır."])
    raise KeyError(tool_id)
