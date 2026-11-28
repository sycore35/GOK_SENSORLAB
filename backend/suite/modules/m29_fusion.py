"""29 — Sensor Fusion Engine (backend/lab/fusion.py + Kalman/EKF/tamamlayıcı filtre)."""
import json

import numpy as np

from backend.lab import fusion as F
from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

MODULE = {
    "id": 29, "slug": "fusion", "name": "Sensor Fusion Engine", "tr": "Sensör füzyon motoru", "category": "signal",
    "view": "fuzyon",
    "summary": "Hall+piezo korelasyon/olay çakışması, ivme+jiroskop (tamamlayıcı/Kalman/EKF), yedekli sensör oylama ve çok eksenli analiz.",
    "features": ["Hall + Piezo Correlation", "Accelerometer + Gyroscope Fusion", "IMU Fusion", "Kalman Filter",
                 "Extended Kalman Filter", "Complementary Filter", "Sensor Weighted Averaging", "Multi-sensor Synchronization",
                 "Sensor Redundancy", "Sensor Voting", "Multi-axis Analysis", "Sensor Confidence Estimation",
                 "Fused Channel Generation", "Fusion Configuration", "Fusion Result Visualization"],
    "tools": [
        {"id": "hall_piezo", "title": "Hall + piezo korelasyon · senkronizasyon · füzyon kanalı", "params": [
            P.source(default="gen:pulse"), P.source("source2", "Piezo", "gen:impact"),
            *D.gen_params(freq=2, noise=0.01, fs=2000, duration=3), P.num("delay_ms", "Sentetik piezo gecikmesi", 12, 0, 200, "ms"),
            P.num("tol_ms", "Olay çakışma toleransı", 50, 1, 1000, "ms"), P.num("max_lag", "Maks gecikme", 0.2, 0.01, 5, "s")]},
        {"id": "imu", "title": "İvme + jiroskop: tamamlayıcı · Kalman · EKF (eğim)", "params": [
            P.num("amp_deg", "Gerçek eğim genliği", 20, 1, 80, "°"), P.num("f_motion", "Hareket frekansı", 0.3, 0.05, 5, "Hz"),
            P.num("acc_noise", "İvmeölçer gürültüsü σ", 0.05, 0.001, 1, "g"), P.num("vib", "Titreşim (ax)", 0.1, 0, 2, "g"),
            P.num("gyro_noise", "Jiroskop gürültüsü σ", 0.5, 0.01, 10, "°/s"), P.num("gyro_bias", "Jiroskop ofseti", 1.0, 0, 10, "°/s"),
            P.num("alpha", "Tamamlayıcı α", 0.98, 0.5, 0.9999), P.num("q_angle", "Kalman Q açı", 1e-4, 1e-9, 1),
            P.num("q_bias", "Kalman Q ofset", 1e-8, 1e-12, 1e-2), P.num("fs", "Örnekleme", 100, 10, 2000, "Hz"),
            P.num("duration", "Süre", 20, 2, 300, "s")]},
        {"id": "redundancy", "title": "Yedekli sensör: ağırlıklı ortalama · oylama · güven", "params": [
            P.source(default="gen:sine"), *D.gen_params(freq=5, noise=0, fs=1000, duration=4),
            P.text("sigmas", "Sensör gürültüleri σ (3 adet)", "0.02,0.05,0.2"),
            P.sel("fault", "Sensör 3 arızası", [("none", "Yok"), ("drift", "Sürüklenme"), ("stuck", "Takılma"), ("spike", "Ani sıçrama")], "drift"),
            P.num("fault_at", "Arıza zamanı (oran)", 0.5, 0.05, 0.95)]},
        {"id": "axes", "title": "Çok eksenli analiz (bileşke · PCA)", "params": [
            P.source("source", "X ekseni", "gen:sine"), P.source("source2", "Y ekseni", "gen:triangle"),
            P.source("source3", "Z ekseni", "gen:multitone"), *P.gen()]},
        {"id": "config", "title": "Füzyon yapılandırması kaydı", "mutates": True, "params": [
            P.sel("action", "İşlem", [("list", "Listele"), ("save", "Kaydet"), ("delete", "Sil")], "list"),
            P.text("name", "Ad", "varsayilan"), P.text("config", "Yapılandırma (JSON)", '{"alpha": 0.98, "tol_ms": 50, "k_sigma": 5}', True)]},
    ],
}


def rmse(a, b):
    return float(np.sqrt(np.mean((np.asarray(a) - np.asarray(b)) ** 2)))


def run(tool, p, ctx):
    if tool == "config":
        st = ctx.store("fusion_config"); rows = st.all(); a = p["action"]
        if a == "save":
            try:
                cfg = json.loads(p["config"])
            except ValueError as e:
                raise ValueError(f"Geçersiz JSON: {e}")
            old = next((r for r in rows if r.get("name") == p["name"]), None)
            st.update(old["id"], {"config": cfg}) if old else st.add({"name": p["name"], "config": cfg})
            rows = st.all()
        elif a == "delete":
            r = next((r for r in rows if r.get("name") == p["name"]), None)
            if r:
                st.delete(r["id"])
            rows = st.all()
        return R.result(kpis=[R.kpi("Kayıtlı yapılandırma", len(rows))],
                        tables=[R.table("Füzyon yapılandırmaları", ["Ad", "Yapılandırma"], [[r["name"], json.dumps(r["config"], ensure_ascii=False)] for r in rows])],
                        notes=[] if rows else ["Henüz yapılandırma yok."])
    if tool == "hall_piezo":
        a, b = ctx.signal(p), ctx.signal(p, "source2"); fs = a["fs"]
        n = min(len(a["v"]), len(b["v"])); va, vb = a["v"][:n], b["v"][:n]; t = a["t"][:n]
        if str(p["source2"]).startswith("gen:") and p["delay_ms"] > 0:
            k = int(round(p["delay_ms"] / 1000 * fs)); vb = np.concatenate([np.full(k, vb[0]), vb[:n - k]])
        res = F.fuse(t, va, vb, fs, max_lag_s=p["max_lag"], tol_s=p["tol_ms"] / 1000, hp_a_hz=2.0)
        ce, cr, co = res["correlation_envelope"], res["correlation_raw"], res["coincidence"]
        lag = ce["lag_s"]; k = int(round(lag * fs))
        vb_al = np.roll(vb, -k)
        z = lambda x: (x - x.mean()) / (x.std() or 1)
        fused = z(D.envelope(va)) * abs(ce["peak_corr"]) + z(D.envelope(vb_al)) * (1 - abs(ce["peak_corr"]))
        sim = a["simulated"] or b["simulated"]
        return R.result(
            kpis=[R.kpi("Zarf gecikmesi (piezo−Hall)", lag * 1000, "ms"), R.kpi("Zarf tepe korelasyonu", ce["peak_corr"]),
                  R.kpi("Pearson r (ham)", cr["pearson_r"]), R.kpi("Hall olayı", co["n_a"]), R.kpi("Piezo olayı", co["n_b"]),
                  R.kpi("Eşleşen olay", co["n_matched"]), R.kpi("Çakışma oranı (Hall)", co["coincidence_rate_a"] * 100, "%"),
                  R.kpi("Koherans maks.", res["cross_spectrum"]["max_coherence"])],
            charts=[R.line("Hall ve hizalanmış piezo", t, {"Hall": va, "piezo (hizalı)": vb_al}, "Zaman (s)", ""),
                    R.line("Zarf çapraz ilinti", ce["lags_s"], {"xcorr": ce["xcorr"]}, "gecikme (s)", ""),
                    R.line("Füzyon kanalı", t, {"füzyon": fused}, "Zaman (s)", "z")],
            tables=[R.table("Eşleşen olay çiftleri", ["Hall (s)", "Piezo (s)", "Δ (s)"],
                            [[q["t_a"], q["t_b"], q["delta_s"]] for q in co["pairs"][:30]])],
            notes=["Senkronizasyon: zarf korelasyonunun gecikmesiyle piezo Hall zaman eksenine hizalanır."],
            data={"fused": fused[:20000], "lag_s": lag}, simulated=sim)
    if tool == "imu":
        fs, T = float(p["fs"]), float(p["duration"]); n = int(fs * T); t = np.arange(n) / fs; dt = 1 / fs
        rng = np.random.default_rng(11)
        th = np.deg2rad(p["amp_deg"]) * np.sin(2 * np.pi * p["f_motion"] * t)
        om = np.gradient(th, dt)
        gyro = om + np.deg2rad(p["gyro_bias"]) + np.deg2rad(p["gyro_noise"]) * rng.standard_normal(n)
        ax = np.sin(th) + p["vib"] * np.sin(2 * np.pi * 15 * t) + p["acc_noise"] * rng.standard_normal(n)
        az = np.cos(th) + p["acc_noise"] * rng.standard_normal(n)
        th_acc = np.arctan2(ax, az); th_gyro = np.cumsum(gyro) * dt
        al = p["alpha"]; cf = np.zeros(n); kf = np.zeros(n); ekf = np.zeros(n); bk = np.zeros(n)
        cf[0] = th_acc[0]
        Qm = np.diag([p["q_angle"] * dt, p["q_bias"] * dt]); Fm = np.array([[1, -dt], [0, 1]])
        r_ang = (p["acc_noise"] + p["vib"]) ** 2
        x1 = np.array([th_acc[0], 0.0]); P1 = np.eye(2)
        x2 = x1.copy(); P2 = np.eye(2); Re = np.eye(2) * (p["acc_noise"] ** 2 + p["vib"] ** 2 / 2)
        kf[0] = ekf[0] = th_acc[0]
        for i in range(1, n):
            cf[i] = al * (cf[i - 1] + gyro[i] * dt) + (1 - al) * th_acc[i]
            # Kalman (doğrusal): ölçüm = ivmeden açı
            x1 = np.array([x1[0] + (gyro[i] - x1[1]) * dt, x1[1]]); P1 = Fm @ P1 @ Fm.T + Qm
            S = P1[0, 0] + r_ang; K = P1[:, 0] / S
            x1 = x1 + K * (th_acc[i] - x1[0]); P1 = (np.eye(2) - np.outer(K, [1, 0])) @ P1; kf[i] = x1[0]
            # EKF: ölçüm = [sin θ, cos θ]
            x2 = np.array([x2[0] + (gyro[i] - x2[1]) * dt, x2[1]]); P2 = Fm @ P2 @ Fm.T + Qm
            H = np.array([[np.cos(x2[0]), 0], [-np.sin(x2[0]), 0]]); S = H @ P2 @ H.T + Re
            K = P2 @ H.T @ np.linalg.inv(S); inn = np.array([ax[i], az[i]]) - np.array([np.sin(x2[0]), np.cos(x2[0])])
            x2 = x2 + K @ inn; P2 = (np.eye(2) - K @ H) @ P2; ekf[i] = x2[0]; bk[i] = x2[1]
        deg = np.degrees; w = n // 5  # ilk %20 yakınsama dışı
        est = {"ivmeden açı": th_acc, "jiroskop integrali": th_gyro, "tamamlayıcı": cf, "Kalman": kf, "EKF": ekf}
        rows = [[k, float(deg(rmse(v[w:], th[w:])))] for k, v in est.items()]
        return R.result(
            kpis=[R.kpi(f"RMSE {r[0]}", r[1], "°") for r in rows] + [R.kpi("EKF ofset kestirimi", float(deg(bk[-1])), "°/s")],
            charts=[R.line("Eğim kestirimleri (°)", t, {"gerçek": deg(th), **{k: deg(v) for k, v in est.items() if k != "jiroskop integrali"}}, "Zaman (s)", "°")],
            tables=[R.table("Kestirici hata (ilk %20 hariç)", ["Yöntem", "RMSE (°)"], rows)],
            notes=["Tek eksenli (eğim) IMU: durum [θ, jiroskop ofseti]; EKF ölçümü [sinθ, cosθ] (ivmeölçer g birimi). Sentetik veri."],
            data={"fused_angle_deg": deg(kf)[:20000]}, simulated=True)
    if tool == "redundancy":
        s = ctx.signal(p); tr, t, fs = s["v"], s["t"], s["fs"]
        try:
            sg = [float(x) for x in str(p["sigmas"]).split(",")][:3]
        except ValueError:
            raise ValueError("σ listesi sayı olmalı")
        if len(sg) != 3:
            raise ValueError("Üç sensör σ değeri gerekli")
        rng = np.random.default_rng(5); n = len(tr)
        S = np.array([tr + g * rng.standard_normal(n) for g in sg]); k0 = int(p["fault_at"] * n)
        if p["fault"] == "drift":
            S[2, k0:] += np.linspace(0, 1.0, n - k0)
        elif p["fault"] == "stuck":
            S[2, k0:] = S[2, k0]
        elif p["fault"] == "spike":
            S[2, k0:k0 + max(n // 20, 1)] += 2.0
        med = np.median(S, axis=0); w = max(int(0.1 * fs), 5)
        res = S - med; var = np.array([np.convolve(r ** 2, np.ones(w) / w, "same") for r in res]) + 1e-6
        W = (1 / var) / np.sum(1 / var, axis=0); fused = np.sum(W * S, axis=0)
        thr = 4 * 1.4826 * np.median(np.abs(res)) + 1e-9
        flags = (np.abs(res) > np.maximum(thr, 3 * np.sqrt(var).min(axis=0))) & (np.abs(res) > 0.3)
        vote = np.median(S, axis=0)
        rows = [[f"S{i + 1}", sg[i], rmse(S[i], tr), float(np.mean(W[i])), float(np.mean(flags[i]) * 100), float(W[i, -1])] for i in range(3)]
        rows.append(["ağırlıklı ort.", None, rmse(fused, tr), 1.0, None, None]); rows.append(["2oo3 medyan oy", None, rmse(vote, tr), None, None, None])
        sus = [i + 1 for i in range(3) if np.mean(flags[i]) > 0.05]
        return R.result(
            kpis=[R.kpi("RMSE ağırlıklı ortalama", rmse(fused, tr)), R.kpi("RMSE 2oo3 oylama", rmse(vote, tr)), R.kpi("RMSE en kötü sensör", max(r[2] for r in rows[:3])),
                  R.kpi("Şüpheli sensör", ", ".join(f"S{i}" for i in sus) or "yok", "", "warn" if sus else "ok")],
            charts=[R.line("Sensörler ve füzyon", t, {"S1": S[0], "S2": S[1], "S3": S[2], "füzyon": fused}, "Zaman (s)", s["unit"]),
                    R.line("Sensör güven ağırlıkları (ters-varyans)", t, {f"w{i + 1}": W[i] for i in range(3)}, "Zaman (s)", "")],
            tables=[R.table("Yedeklilik", ["Kanal", "σ", "RMSE (gerçeğe)", "Ort. ağırlık", "Aykırı %", "Son ağırlık"], rows)],
            notes=["Güven = medyana göre kayan pencere kalıntı varyansının tersi (normalize). Sentetik kanallar."], data={"fused": fused[:20000]}, simulated=True)
    if tool == "axes":
        sx = [ctx.signal(p, k) for k in ("source", "source2", "source3")]
        n = min(len(q["v"]) for q in sx); M = np.array([q["v"][:n] for q in sx]); t = sx[0]["t"][:n]
        mag = np.sqrt(np.sum(M ** 2, axis=0)); C = np.corrcoef(M)
        w, V = np.linalg.eigh(np.cov(M)); k = int(np.argmax(w)); rms = [D.rms(M[i]) for i in range(3)]
        return R.result(
            kpis=[R.kpi("RMS X", rms[0]), R.kpi("RMS Y", rms[1]), R.kpi("RMS Z", rms[2]), R.kpi("Bileşke RMS", D.rms(mag)),
                  R.kpi("Baskın eksen", "XYZ"[int(np.argmax(rms))]), R.kpi("PCA ana yön varyansı", float(w[k] / w.sum() * 100), "%")],
            charts=[R.line("Eksenler ve bileşke", t, {"X": M[0], "Y": M[1], "Z": M[2], "|v|": mag}, "Zaman (s)", sx[0]["unit"]),
                    R.heatmap("Eksenler arası korelasyon", ["X", "Y", "Z"], ["X", "Y", "Z"], C, "", "", "r")],
            tables=[R.table("PCA ana yönü", ["X", "Y", "Z"], [[float(v) for v in V[:, k]]])], simulated=any(q["simulated"] for q in sx))
    raise KeyError(tool)
