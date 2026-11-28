"""46 — Calibration Studio (backend/lab/sensorcal.py + report.py üzerine)."""
import datetime as dt

import numpy as np
from scipy import stats as sst

from backend.lab import report as lab_report, sensorcal
from backend.suite.contract import P, R
from backend.suite.modules._common3 import data_dir, feats, nums, rows_of, safe_name, tool

PTS = "0,0.02\n1,10.1\n2,19.9\n3,30.2\n4,40.0\n5,49.9"   # x = ham sensör çıkışı, y = referans değer


def make_fit(x, y, method, degree):
    x = np.asarray(x, float); y = np.asarray(y, float)
    if method in ("linear", "poly"):
        return sensorcal.fit_polynomial(x, y, 1 if method == "linear" else int(degree))
    base = sensorcal.fit_polynomial(x, y, 1)
    if method == "zero":
        c = [float(y[0] - x[0]), 1.0]
    elif method == "offset":
        c = [float(np.mean(y - x)), 1.0]
    elif method in ("gain", "sensitivity"):
        c = [0.0, float(np.sum(x * y) / np.sum(x * x))]
    else:
        raise ValueError(f"Bilinmeyen yöntem: {method}")
    fitted = sensorcal.evaluate(c, x); res = y - fitted
    ss = float(np.sum((y - y.mean()) ** 2))
    base.update(coefficients=c, offset=c[0], gain=c[1], fitted=[float(v) for v in fitted], residuals=[float(v) for v in res],
                rmse=float(np.sqrt(np.mean(res ** 2))), max_abs_residual=float(np.max(np.abs(res))),
                r_squared=float(1 - np.sum(res ** 2) / ss) if ss else 1.0,
                linearity_error_pct_fs=float(np.max(np.abs(res)) / (np.ptp(y) or 1) * 100),
                uncertainty_note="Yalnızca seçilen yöntemin artığı; kısıtlı model (ofset/kazanç).")
    return base


def _pts(text):
    r = rows_of(text, 2, 2)
    return [a[0] for a in r], [a[1] for a in r]


METHODS = [("zero", "Sıfır kalibrasyonu"), ("offset", "Ofset"), ("gain", "Kazanç"), ("sensitivity", "Duyarlılık"),
           ("linear", "Doğrusal"), ("poly", "Polinom / doğrusal olmayan")]

MODULE = {
    "id": 46, "slug": "calibration", "name": "Calibration Studio", "tr": "Kalibrasyon stüdyosu", "category": "metrology",
    "summary": "Sıfır/ofset/kazanç/polinom kalibrasyonu, histerezis ve tekrarlanabilirlik, katsayı yönetimi, vade takibi ve sertifika.",
    "view": "kalibrasyon",
    "features": feats(
        "Sensor Zero Calibration; Offset Calibration; Gain Calibration; Sensitivity Calibration; Linear Calibration; "
        "Nonlinear Calibration; Multi-point Calibration; Polynomial Calibration; Reference Sensor Calibration; "
        "Hysteresis Evaluation; Repeatability Evaluation; Calibration Curve; Residual Analysis; "
        "Calibration Coefficient Management; Calibration History; Calibration Due Date; Calibration Certificate; "
        "Calibration Comparison; Automatic Coefficient Application"),
    "tools": [
        tool("fit", "Kalibrasyon uyumu · eğri · artık analizi",
             [P.text("points", "Noktalar (ham, referans)", PTS, True), P.sel("method", "Yöntem", METHODS, "linear"),
              P.int("degree", "Polinom derecesi", 2, 1, 5)]),
        tool("reference", "Referans sensörle kalibrasyon (iki kaynak)",
             [P.source(default="gen:thermal"), P.source("source2", "Referans sensör", "gen:thermal"), *[q for q in P.gen()],
              P.int("n_points", "Karşılaştırma noktası", 8, 3, 50), P.int("degree", "Derece", 1, 1, 5),
              P.num("dut_gain", "Sentetik DUT kazanç hatası", 1.03, 0.5, 2), P.num("dut_offset", "Sentetik DUT ofset", 0.05, -10, 10)]),
        tool("quality", "Histerezis ve tekrarlanabilirlik değerlendirmesi",
             [P.sel("mode", "Mod", [("hysteresis", "Histerezis"), ("repeatability", "Tekrarlanabilirlik")], "hysteresis"),
              P.text("up", "Artan yük: y değerleri", "0.0 25.2 50.3 75.1 100.0"), P.text("down", "Azalan yük: y değerleri", "0.4 25.9 50.9 75.4 100.0"),
              P.text("runs", "Tekrarlar (satır = tekrar)", "50.1 50.3 49.9 50.2\n50.0 50.4 50.0 50.1\n50.2 50.2 49.8 50.3", True),
              P.num("fs_span", "Tam skala aralığı", 100, 0.001, 1e9)]),
        tool("save", "Katsayıyı kaydet · vade tanımla · kanala uygula",
             [P.text("sensor_id", "Sensör kimliği", "demo_sensor"), P.text("points", "Noktalar", PTS, True),
              P.sel("method", "Yöntem", METHODS, "linear"), P.int("degree", "Derece", 1, 1, 5),
              P.text("unit_in", "Giriş birimi", "V"), P.text("unit_out", "Çıkış birimi", "°C"),
              P.int("interval_days", "Kalibrasyon aralığı", 365, 1, 3650, "gün"),
              P.text("apply_channel", "Kanala otomatik uygula (kanal kimliği, boş=hayır)", "")], mutates=True),
        tool("registry", "Katsayı yönetimi · geçmiş · vade · karşılaştırma",
             [P.sel("mode", "Mod", [("list", "Katsayılar + vade"), ("history", "Geçmiş"), ("due", "Vadesi geçen/yaklaşan"), ("compare", "Karşılaştır")], "list"),
              P.text("sensor_id", "Sensör", ""), P.text("sensor_b", "Karşılaştırılacak sensör", ""),
              P.int("horizon", "Vade ufku", 30, 1, 3650, "gün"), P.num("x_lo", "Karşılaştırma alt", 0, -1e6, 1e6), P.num("x_hi", "Karşılaştırma üst", 5, -1e6, 1e6)]),
        tool("certificate", "Kalibrasyon sertifikası (HTML)",
             [P.text("sensor_id", "Sensör kimliği (kayıtlı değilse geçici)", "demo_sensor"), P.text("points", "Noktalar", PTS, True),
              P.int("degree", "Derece", 1, 1, 5)], mutates=True),
    ],
}


def _curve_kpis(f, x, y):
    return [R.kpi("Ofset (c0)", f["coefficients"][0]), R.kpi("Kazanç (c1)", f["coefficients"][1]), R.kpi("R²", f["r_squared"]),
            R.kpi("RMSE", f["rmse"]), R.kpi("Doğrusallık hatası", f["linearity_error_pct_fs"], "%FS"),
            R.kpi("Genişletilmiş belirsizlik (95%)", f["expanded_uncertainty_95"])]


def run(tool_id, p, ctx):
    if tool_id == "fit":
        x, y = _pts(p["points"]); f = make_fit(x, y, p["method"], p["degree"])
        xs = np.linspace(min(x), max(x), 80); res = np.array(f["residuals"])
        sw = sst.shapiro(res).pvalue if len(res) >= 3 else None
        return R.result(kpis=_curve_kpis(f, x, y),
                        charts=[R.line("Kalibrasyon eğrisi", xs, {"uyum": sensorcal.evaluate(f["coefficients"], xs)}, "ham", "referans"),
                                R.line("Noktalar", x, {"referans": y}, "ham", "", "scatter"),
                                R.line("Artıklar", x, {"artık": res}, "ham", "", "bar")],
                        tables=[R.table("Artık analizi", ["x", "y", "uyum", "artık"],
                                        [[x[i], y[i], f["fitted"][i], f["residuals"][i]] for i in range(len(x))])],
                        data={"coeffs": f["coefficients"], "r2": f["r_squared"], "rmse": f["rmse"], "shapiro_p": None if sw is None else float(sw)},
                        notes=[f["uncertainty_note"]] + ([f"Artıkların normalliği (Shapiro–Wilk) p={sw:.3f}"] if sw is not None else []))
    if tool_id == "reference":
        s = ctx.signal(p); ref = ctx.signal(p, "source2")
        n = min(len(s["v"]), len(ref["v"])); r = ref["v"][:n]; d = s["v"][:n] * p["dut_gain"] + p["dut_offset"]
        idx = np.linspace(0, n - 1, int(p["n_points"])).astype(int)
        f = sensorcal.fit_polynomial(d[idx], r[idx], int(p["degree"]))
        return R.result(kpis=_curve_kpis(f, d[idx], r[idx]),
                        charts=[R.line("DUT ↔ referans", d[idx], {"referans": r[idx], "uyum": f["fitted"]}, "DUT", "referans", "scatter")],
                        data={"gain": f["gain"], "offset": f["offset"]}, simulated=True,
                        notes=["Sentetik DUT = referans·kazanç + ofset; uyum bu hatayı tersler."])
    if tool_id == "quality":
        span = p["fs_span"]
        if p["mode"] == "hysteresis":
            up = np.array(nums(p["up"])); dn = np.array(nums(p["down"]))
            if len(up) != len(dn) or len(up) < 3:
                raise ValueError("Artan ve azalan seri aynı uzunlukta (≥3) olmalı.")
            h = np.abs(up - dn); hm = float(h.max())
            return R.result(kpis=[R.kpi("Maks histerezis", hm), R.kpi("Histerezis", hm / span * 100, "%FS", "ok" if hm / span < 0.005 else "warn")],
                            charts=[R.line("Histerezis çevrimi", np.arange(len(up)), {"artan": up, "azalan": dn}, "nokta")],
                            data={"hyst_pct": hm / span * 100})
        runs = np.array(rows_of(p["runs"], 2, 2)[:20], float)
        if runs.ndim != 2:
            raise ValueError("Her tekrar satırı aynı sayıda değer içermeli.")
        sd = runs.std(axis=1, ddof=1) if runs.shape[1] > 1 else np.zeros(len(runs))
        s_pool = float(np.sqrt(np.mean(sd ** 2))); means = runs.mean(axis=1)
        return R.result(kpis=[R.kpi("Tekrarlanabilirlik (s)", s_pool), R.kpi("%FS", s_pool / span * 100, "%"),
                              R.kpi("Tekrarlar arası ort. yayılımı", float(np.ptp(means)))],
                        tables=[R.table("Tekrarlar", ["Tekrar", "Ort", "s"], [[i + 1, float(means[i]), float(sd[i])] for i in range(len(means))])],
                        data={"s_pool": s_pool})
    if tool_id == "save":
        x, y = _pts(p["points"]); f = make_fit(x, y, p["method"], p["degree"])
        pts = [{"x": a, "y": b} for a, b in zip(x, y)]
        rec = sensorcal.save_calibration(p["sensor_id"], p["sensor_id"], p["unit_in"], p["unit_out"], pts, f,
                                         extra={"method": p["method"]})
        due = (dt.date.today() + dt.timedelta(days=int(p["interval_days"]))).isoformat()
        reg = ctx.store("calibration_due")
        for r in reg.all():
            if r.get("sensor_id") == p["sensor_id"]:
                reg.delete(r["id"])
        reg.add({"sensor_id": p["sensor_id"], "due": due, "interval_days": int(p["interval_days"])})
        note = []
        if p["apply_channel"]:
            ctx.engine.assign_calibration(p["apply_channel"], p["sensor_id"]); note.append(f"Katsayı {p['apply_channel']} kanalına uygulandı.")
        return R.result(kpis=[R.kpi("Kaydedildi", p["sensor_id"]), R.kpi("Sonraki kalibrasyon", due), R.kpi("R²", f["r_squared"])],
                        data={"coeffs": rec["coefficients"], "due": due, "history": len(rec["history"])}, notes=note)
    if tool_id == "registry":
        m = p["mode"]; today = dt.date.today(); due = {r["sensor_id"]: r["due"] for r in ctx.store("calibration_due").all()}
        cals = sensorcal.list_calibrations()
        if m == "list":
            return R.result(kpis=[R.kpi("Kayıtlı sensör", len(cals))],
                            tables=[R.table("Katsayılar", ["Sensör", "Derece", "R²", "Katsayılar", "Vade"],
                                            [[c["sensor_id"], c["degree"], c["r_squared"], str([round(v, 6) for v in c["coefficients"]]), due.get(c["sensor_id"])] for c in cals])],
                            data={"n": len(cals)}, notes=[] if cals else ["Henüz kayıtlı kalibrasyon yok (Kaydet aracı)."])
        if m == "due":
            rows = []
            for sid, d in due.items():
                left = (dt.date.fromisoformat(d) - today).days
                if left <= p["horizon"]:
                    rows.append([sid, d, left, "VADESİ GEÇTİ" if left < 0 else "yaklaşıyor"])
            return R.result(kpis=[R.kpi("Vadesi gelen", len(rows), "", "alarm" if any(r[2] < 0 for r in rows) else "ok")],
                            tables=[R.table("Vade", ["Sensör", "Tarih", "Kalan gün", "Durum"], rows)], data={"n_due": len(rows)})
        rec = sensorcal.load_calibration(p["sensor_id"]) if p["sensor_id"] else None
        if rec is None:
            raise ValueError("Geçerli bir sensör kimliği girin (kayıtlı kalibrasyon bulunamadı).")
        if m == "history":
            h = rec.get("history", []) + [{"created": rec["created"], "coefficients": rec["coefficients"], "degree": rec["degree"],
                                           "r_squared": rec["fit"].get("r_squared")}]
            return R.result(kpis=[R.kpi("Sürüm sayısı", len(h))], tables=[R.table("Geçmiş", ["Tarih", "Derece", "R²", "Katsayılar"],
                            [[x.get("created"), x.get("degree"), x.get("r_squared"), str(x.get("coefficients"))] for x in h])], data={"n": len(h)})
        rb = sensorcal.load_calibration(p["sensor_b"]) if p["sensor_b"] else None
        if rb is None:
            raise ValueError("Karşılaştırma için ikinci sensör kimliğini girin.")
        xs = np.linspace(p["x_lo"], p["x_hi"], 50); ya = sensorcal.evaluate(rec["coefficients"], xs); yb = sensorcal.evaluate(rb["coefficients"], xs)
        return R.result(kpis=[R.kpi("Maks fark", float(np.max(np.abs(ya - yb)))), R.kpi("RMS fark", float(np.sqrt(np.mean((ya - yb) ** 2))))],
                        charts=[R.line("Kalibrasyon karşılaştırma", xs, {p["sensor_id"]: ya, p["sensor_b"]: yb}, "ham")])
    if tool_id == "certificate":
        rec = sensorcal.load_calibration(p["sensor_id"])
        temp = rec is None
        if temp:
            x, y = _pts(p["points"]); f = sensorcal.fit_polynomial(x, y, p["degree"])
            rec = {"sensor_id": p["sensor_id"], "name": p["sensor_id"], "unit_in": "V", "unit_out": "birim", "created": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   "notes": "Kayıtlı kalibrasyon yok; noktalardan geçici hesap.", "points": [{"x": a, "y": b} for a, b in zip(x, y)],
                   "fit": f, "coefficients": f["coefficients"], "degree": f["degree"], "history": []}
        body = lab_report.calibration_report_html(rec)
        path = data_dir("reports") / f"cert_{safe_name(p['sensor_id'])}.html"
        path.write_text(body, "utf-8")
        return R.result(kpis=[R.kpi("Sertifika", path.name), R.kpi("R²", rec["fit"].get("r_squared"))], data={"path": str(path), "temp": temp},
                        notes=[f"Yazıldı: {path}"] + (["Kayıtlı kalibrasyon yoktu: geçici hesap kullanıldı."] if temp else []))
    raise KeyError(tool_id)
