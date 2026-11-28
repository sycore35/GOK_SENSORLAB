"""66 — Predictive Maintenance & Condition Monitoring."""
import numpy as np
from scipy import optimize, signal as sps, stats

from backend.suite.contract import P, R
from backend.suite.modules import _feat

MODULE = {
    "id": 66, "slug": "maintenance", "name": "Predictive Maintenance & Condition Monitoring",
    "tr": "Tahmine dayalı bakım", "category": "ai",
    "summary": "Titreşim/sıcaklık durum izleme, rulman ve motor tanısı, eğilim ve sürüklenme tespiti, kalan ömür (RUL) tahmini.",
    "features": ["Machine Condition Score", "Bearing Condition Monitoring", "Motor Health Monitoring",
                 "Vibration Trend Detection", "Temperature Trend Detection", "Sensor Drift Detection",
                 "Degradation Tracking", "Failure Indicator Monitoring", "Fault Pattern Recognition",
                 "Remaining Useful Life Estimation", "Maintenance Recommendation", "Maintenance History",
                 "Condition Monitoring Dashboard", "Anomaly Alerts", "Predictive Maintenance Report"],
    "tools": [
        {"id": "condition", "title": "Durum skoru, rulman ve motor tanısı",
         "params": [P.source(default="gen:rotating"), *P.gen(), P.num("baseline_rms", "Sağlıklı RMS", 0.77, 1e-6, 1e6),
                    P.num("run_freq", "Dönme frekansı 1X", 30, 0.1, 1000, "Hz"),
                    P.num("bpfo", "BPFO", 87, 1, 1000, "Hz")]},
        {"id": "trend", "title": "Eğilim, sürüklenme ve bozunum izleme",
         "params": [P.source(default="gen:thermal"), *P.gen(), P.sel("metric", "Ölçüt", [("mean", "Ortalama (sıcaklık/kayma)"), ("rms", "RMS (titreşim)")], "mean"),
                    P.int("windows", "Pencere", 20, 5, 200)]},
        {"id": "rul", "title": "Kalan faydalı ömür (üstel bozunum)",
         "params": [P.text("series", "Sağlık göstergesi (virgüllü; boş = sentetik)", ""),
                    P.num("dt", "Örnek aralığı", 1, 1e-6, 1e6, "gün"), P.num("threshold", "Arıza eşiği", 3, 1e-6, 1e9),
                    P.int("n", "Sentetik örnek", 60, 10, 1000), P.int("seed", "Tohum", 1, 0, 10 ** 6)]},
        {"id": "history", "title": "Bakım geçmişi", "mutates": True,
         "params": [P.sel("action", "İşlem", [("list", "Listele"), ("add", "Kayıt ekle")], "list"),
                    P.text("machine", "Makine", "Pompa-1"), P.text("action_text", "Yapılan iş", "Rulman yağlama"),
                    P.text("note", "Not", "")]},
        {"id": "dashboard", "title": "Durum panosu, alarmlar ve rapor",
         "params": [P.source(default="gen:rotating"), *P.gen(), P.num("baseline_rms", "Sağlıklı RMS", 0.77, 1e-6, 1e6),
                    P.num("run_freq", "Dönme frekansı 1X", 30, 0.1, 1000, "Hz"), P.num("bpfo", "BPFO", 87, 1, 1000, "Hz")]},
    ],
}


def _score(feat, baseline, warn=1.5, alarm=2.5):
    r = feat["rms"] / baseline
    s_r = float(np.clip(1 - (r - 1) / (alarm - 1), 0, 1)) if r > 1 else 1.0
    s_k = float(np.clip(1 - (feat["kurtosis"] - 3) / 6, 0, 1)); s_c = float(np.clip(1 - (feat["crest"] - 3) / 4, 0, 1))
    return 100 * (0.4 * s_r + 0.3 * s_k + 0.3 * s_c), r


def _amp_at(f, X, f0, tol=0.03):
    m = (f > f0 * (1 - tol)) & (f < f0 * (1 + tol))
    return float(X[m].max()) if m.any() else 0.0


def _diagnose(v, fs, run_freq, bpfo, ratio=1.0):
    x = v - v.mean(); X = np.abs(np.fft.rfft(x * np.hanning(len(x)))) * 4 / len(x); f = np.fft.rfftfreq(len(x), 1 / fs)
    orders = [_amp_at(f, X, run_freq * k) for k in (1, 2, 3)]
    sos = sps.butter(4, max(min(fs / 8, fs * 0.45 - 1), 1), "high", fs=fs, output="sos")
    env = np.abs(sps.hilbert(sps.sosfiltfilt(sos, x))); env -= env.mean()
    E = np.abs(np.fft.rfft(env * np.hanning(len(env)))); fe = np.fft.rfftfreq(len(env), 1 / fs)
    band = (fe > 5) & (fe < fs / 4); floor = float(np.median(E[band]) + 1e-30)
    bp = _amp_at(fe, E, bpfo, 0.03) / floor
    faults = []
    sig = orders[0] > 0.2 * float(X.max())      # 1X belirgin değilse mertebe kuralları uygulanmaz
    if sig and orders[1] / orders[0] > 0.5:
        faults.append(("Hizalama kusuru (2X/1X yüksek)", orders[1] / orders[0]))
    elif sig and ratio > 1.5 and orders[1] / orders[0] < 0.5 and orders[2] / orders[0] < 0.3:
        faults.append(("Dengesizlik şüphesi (1X baskın)", 1.0))
    if sig and orders[2] / orders[0] > 0.5:
        faults.append(("Gevşeklik şüphesi (3X/1X yüksek)", orders[2] / orders[0]))
    if bp > 6:
        faults.append(("Rulman dış bilezik kusuru (BPFO zarf tepesi)", bp))
    return orders, bp, faults, (fe[band], E[band])


def _recommend(score, faults):
    if score < 40 or any("Rulman" in f[0] for f in faults):
        rec = ["Planlı duruş: rulmanı inceleyin/değiştirin, titreşimi 1 hafta içinde yeniden ölçün."]
    elif score < 70 or faults:
        rec = ["Bir sonraki bakımda inceleme planlayın; ölçüm sıklığını artırın."]
    else:
        rec = ["Normal çalışma: rutin izlemeye devam."]
    return rec + [f"Tespit: {f[0]}" for f in faults]


def _condition(p, s):
    feat = _feat.features(s["v"], s["fs"]); score, ratio = _score(feat, p["baseline_rms"])
    orders, bp, faults, env = _diagnose(s["v"], s["fs"], p["run_freq"], p["bpfo"], ratio)
    return feat, score, ratio, orders, bp, faults, env


def _status(score):
    return "ok" if score >= 70 else "warn" if score >= 40 else "alarm"


def mann_kendall(y):
    n = len(y); s = sum(np.sign(y[j] - y[i]) for i in range(n - 1) for j in range(i + 1, n))
    var = n * (n - 1) * (2 * n + 5) / 18; z = (s - np.sign(s)) / np.sqrt(var) if s else 0.0
    return float(s), float(z), float(2 * (1 - stats.norm.cdf(abs(z))))


def fit_rul(t, y, thr):
    """y = c + a·exp(b·t) uydur; eşik kesişimi. Başarısızsa doğrusal. -> (model, t_cross | None, rmse)."""
    T = t[-1] - t[0] + 1e-12
    try:
        f = lambda tt, a, b, c: c + a * np.exp(b * (tt - t[0]))
        (a, b, c), _ = optimize.curve_fit(f, t, y, p0=[max((y[-1] - y[0]) / (np.exp(3.0) - 1), 1e-9), 3.0 / T, y[0]],
                                          bounds=([0, 1e-9, -np.inf], [np.inf, 50.0 / T, np.inf]), maxfev=4000)
        rmse = float(np.sqrt(np.mean((f(t, a, b, c) - y) ** 2)))
        tc = t[0] + np.log((thr - c) / a) / b if thr > c else t[0]
        return {"type": "üstel", "a": float(a), "b": float(b), "c": float(c), "f": lambda tt: f(tt, a, b, c)}, float(tc), rmse
    except Exception:
        k, b0 = np.polyfit(t, y, 1); g = lambda tt: b0 + k * tt
        rmse = float(np.sqrt(np.mean((g(t) - y) ** 2)))
        return {"type": "doğrusal", "k": float(k), "f": g}, (float((thr - b0) / k) if k > 0 else None), rmse


def _rul(p):
    txt = str(p["series"]).strip(); sim = not txt; dt = float(p["dt"])
    if sim:
        rng = np.random.default_rng(int(p["seed"])); n = int(p["n"]); tt = np.arange(n) * dt
        y = 1.0 + 0.1 * np.exp(0.05 * tt / dt) + 0.02 * rng.standard_normal(n)
    else:
        try:
            y = np.array([float(x) for x in txt.replace(";", ",").split(",") if x.strip()])
        except ValueError:
            raise ValueError("Seri sayılardan oluşmalı (virgülle ayrılmış).")
        if len(y) < 8:
            raise ValueError("En az 8 örnek gerekli.")
        tt = np.arange(len(y)) * dt
    model, tc, rmse = fit_rul(tt, y, float(p["threshold"]))
    rul = None if tc is None else max(tc - tt[-1], 0.0)
    return tt, y, model, tc, rul, rmse, sim


def run(tool, p, ctx):
    if tool in ("condition", "dashboard"):
        s = ctx.signal(p); feat, score, ratio, orders, bp, faults, env = _condition(p, s)
        st = _status(score); rec = _recommend(score, faults)
        kp = [R.kpi("Makine durum skoru", score, "/100", st), R.kpi("RMS / sağlıklı", ratio, "", "alarm" if ratio > 2.5 else "warn" if ratio > 1.5 else "ok"),
              R.kpi("Basıklık", feat["kurtosis"]), R.kpi("Tepe faktörü", feat["crest"]),
              R.kpi("BPFO zarf oranı", bp, "×", "alarm" if bp > 6 else "ok")]
        tables = [R.table("Failure göstergeleri", ["Gösterge", "Değer", "Uyarı eşiği", "Durum"],
                          [["RMS oranı", ratio, 1.5, "ALARM" if ratio > 2.5 else "UYARI" if ratio > 1.5 else "OK"],
                           ["Basıklık", feat["kurtosis"], 6, "UYARI" if feat["kurtosis"] > 6 else "OK"],
                           ["Tepe faktörü", feat["crest"], 5, "UYARI" if feat["crest"] > 5 else "OK"],
                           ["BPFO zarf oranı", bp, 6, "ALARM" if bp > 6 else "OK"]]),
                  R.table("Dönme mertebeleri", ["Mertebe", "Frekans (Hz)", "Genlik"], [[f"{k}X", p["run_freq"] * k, orders[k - 1]] for k in (1, 2, 3)])]
        charts = [R.line("Zarf spektrumu", env[0], {"zarf": env[1]}, "Hz", "")]
        if tool == "condition":
            return R.result(kpis=kp, charts=charts, tables=tables, notes=rec, simulated=s["simulated"])
        alerts = [[a[0], a[1], a[2]] for a in [["RMS", ratio, "ALARM"] if ratio > 2.5 else ["RMS", ratio, "UYARI"] if ratio > 1.5 else None,
                                                ["Basıklık", feat["kurtosis"], "UYARI"] if feat["kurtosis"] > 6 else None,
                                                ["BPFO", bp, "ALARM"] if bp > 6 else None, *[[f[0], f[1], "UYARI"] for f in faults if "Rulman" not in f[0]]] if a]
        hist = ctx.store("maintenance_history").all()[-5:]
        report = [f"Bakım raporu — {s['name']}", f"Durum skoru {score:.0f}/100 ({st}).", *rec,
                  f"Son bakım kayıtları: {len(hist)}" + (f", sonuncusu: {hist[-1].get('action_text', '')}" if hist else ".")]
        return R.result(kpis=kp, charts=charts, tables=[*tables, R.table("Anomali alarmları", ["Kaynak", "Değer", "Seviye"], alerts),
                                                       R.table("Son bakımlar", ["Tarih", "Makine", "İş"], [[h.get("created"), h.get("machine"), h.get("action_text")] for h in hist])],
                        notes=[*rec, "— Rapor —", *report], data={"report": "\n".join(report), "alerts": alerts}, simulated=s["simulated"])
    if tool == "trend":
        s = ctx.signal(p); v = s["v"]; nw = int(p["windows"]); m = len(v) // nw
        if m < 4:
            raise ValueError("Pencere başına yeterli örnek yok.")
        W = v[:nw * m].reshape(nw, m); y = W.mean(1) if p["metric"] == "mean" else np.sqrt(np.mean((W - W.mean(1, keepdims=True)) ** 2, 1))
        tw = s["t"][np.arange(nw) * m] + m / 2 / s["fs"]; slope, icpt, r, _, _ = stats.linregress(tw, y)
        S, z, pv = mann_kendall(y); sd0 = np.std(y[: max(nw // 3, 3)]) + 1e-12
        cs = np.cumsum(y - y[: max(nw // 3, 3)].mean()); drift = bool(pv < 0.05 and abs(y[-1] - y[0]) > 3 * sd0)
        deg = (y[-1] - y[0]) / (abs(y[0]) + 1e-12) * 100
        return R.result(
            kpis=[R.kpi("Eğim", slope, f"{s['unit']}/s"), R.kpi("Mann-Kendall p", pv, "", "alarm" if drift else "ok"),
                  R.kpi("Toplam değişim", deg, "%"), R.kpi("Sürüklenme", "VAR" if drift else "yok", "", "alarm" if drift else "ok")],
            charts=[R.line("Pencere ölçütü", tw, {"ölçüt": y, "doğrusal uyum": icpt + slope * tw}, "s", s["unit"]),
                    R.line("CUSUM", tw, {"CUSUM": cs}, "s", "")],
            notes=["Anlamlı monoton eğilim: bozunum/sürüklenme." if drift else "Anlamlı eğilim yok."], simulated=s["simulated"])
    if tool == "rul":
        tt, y, model, tc, rul, rmse, sim = _rul(p)
        ext = np.linspace(tt[0], max(tt[-1] * 1.5, (tc or tt[-1]) * 1.05), 200)
        return R.result(
            kpis=[R.kpi("Kalan ömür (RUL)", rul, "gün", "alarm" if rul is not None and rul < 10 * float(p["dt"]) else "ok"),
                  R.kpi("Model", model["type"]), R.kpi("Uyum RMSE", rmse), R.kpi("Eşik kesişimi", tc)],
            charts=[R.line("Bozunum ve ekstrapolasyon", ext, {"model": model["f"](ext), "eşik": np.full_like(ext, float(p["threshold"]))}, "zaman (gün)", "gösterge"),
                    R.line("Ölçüm", tt, {"ölçüm": y}, "zaman (gün)", "gösterge", kind="scatter")],
            notes=["Eşik kesişimi yok (bozunum yok ya da eşiğin altında)." if rul is None else f"Üstel uyum c + a·exp(b·t); eşik {p['threshold']} kesişimine kalan süre.",
                   "Sentetik üstel bozunum (simüle)." if sim else "Kullanıcı verisi."],
            data={"rul": rul, "t_cross": tc, "model": {k: v for k, v in model.items() if k != "f"}}, simulated=sim)
    if tool == "history":
        st = ctx.store("maintenance_history")
        if p["action"] == "add":
            if not str(p["machine"]).strip():
                raise ValueError("Makine adı boş olamaz.")
            st.add({"machine": p["machine"], "action_text": p["action_text"], "note": p["note"]})
        rows = st.all()
        return R.result(kpis=[R.kpi("Kayıt sayısı", len(rows))],
                        tables=[R.table("Bakım geçmişi", ["Tarih", "Makine", "İş", "Not"],
                                        [[r.get("created"), r.get("machine"), r.get("action_text"), r.get("note")] for r in rows])])
    raise KeyError(tool)
