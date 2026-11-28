"""25 — Statistical Analysis Studio."""
import numpy as np
from scipy import stats as st

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

MODULE = {
    "id": 25, "slug": "statistics", "name": "Statistical Analysis Studio", "tr": "İstatistiksel analiz stüdyosu",
    "category": "signal",
    "summary": "Tanımlayıcı istatistik, dağılım/test, korelasyon, Allan sapması, regresyon ve tekrarlanabilirlik (GRR).",
    "features": ["Descriptive Statistics", "Probability Density Function", "Cumulative Distribution Function",
                 "Histogram Analysis", "Normal Distribution", "Gaussian Distribution", "Skewness", "Kurtosis",
                 "Correlation Coefficient", "Covariance", "Autocorrelation", "Cross-correlation", "Allan Deviation",
                 "Stationarity Testing", "Normality Testing", "Outlier Detection", "Confidence Intervals",
                 "Regression Analysis", "Linear Regression", "Polynomial Regression", "Repeatability Statistics",
                 "Reproducibility Statistics", "Statistical Summary"],
    "tools": [
        {"id": "describe", "title": "Tanımlayıcı istatistik · güven aralıkları · özet", "params": [
            P.source(default="gen:white"), *P.gen(), P.num("conf", "Güven düzeyi", 95, 50, 99.9, "%")]},
        {"id": "tests", "title": "Normallik · durağanlık · aykırı değer", "params": [
            P.source(default="gen:white"), *P.gen(), P.int("segments", "Durağanlık segmenti", 8, 2, 50),
            P.num("k_iqr", "IQR katsayısı", 1.5, 0.5, 5)]},
        {"id": "distribution", "title": "Histogram · PDF · CDF · normal uyum", "params": [
            P.source(default="gen:white"), *P.gen(), P.int("bins", "Kutu sayısı", 40, 5, 300)]},
        {"id": "correlation", "title": "Korelasyon · kovaryans · özilinti · çapraz ilinti", "params": [
            P.source(default="gen:sine"), P.source("source2", "İkinci kaynak", "gen:square"), *P.gen(),
            P.num("max_lag", "Maks gecikme", 0.05, 0.001, 10, "s")]},
        {"id": "allan", "title": "Allan sapması", "params": [P.source(default="gen:white"), *P.gen()]},
        {"id": "regression", "title": "Doğrusal / polinom regresyon", "params": [
            P.source(default="gen:drift"), P.source("source2", "X kaynağı (x=kaynak ise)", "gen:sine"), *P.gen(),
            P.sel("x_axis", "X ekseni", [("time", "Zaman"), ("source2", "İkinci kaynak")], "time"),
            P.int("degree", "Derece", 1, 1, 8)]},
        {"id": "grr", "title": "Tekrarlanabilirlik / yeniden üretilebilirlik (GRR)", "params": [
            P.text("data", "Operatör: ölçümler (; ile ayır)",
                   "A: 10.02,10.05,10.01,10.04; B: 10.10,10.08,10.12,10.09; C: 10.03,10.06,10.02,10.05", True),
            P.num("tol", "Tolerans genişliği (opsiyonel)", 0.5, 0, 1e6)]},
    ],
}


def allan(x, fs, ms=None):
    c = np.concatenate([[0.0], np.cumsum(x)]); N = len(x)
    ms = ms if ms is not None else np.unique(np.geomspace(1, max(N // 4, 2), 25).astype(int))
    out = []
    for m in ms:
        y = (c[m:] - c[:-m]) / m
        d = y[m:] - y[:-m]
        if len(d) < 2:
            break
        out.append((m / fs, float(np.sqrt(0.5 * np.mean(d ** 2)))))
    return np.array(out)


def run(tool, p, ctx):
    if tool == "grr":
        groups = {}
        for part in str(p["data"]).replace("\n", ";").split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                try:
                    groups[k.strip()] = np.array([float(z) for z in v.split(",") if z.strip()])
                except ValueError:
                    raise ValueError(f"Sayısal olmayan ölçüm: {part}")
        if len(groups) < 2 or any(len(v) < 2 for v in groups.values()):
            raise ValueError("En az 2 operatör ve operatör başına ≥2 ölçüm gerekli")
        n = np.mean([len(v) for v in groups.values()]); k = len(groups)
        allv = np.concatenate(list(groups.values())); gm = allv.mean()
        msw = sum(np.sum((v - v.mean()) ** 2) for v in groups.values()) / (len(allv) - k)
        msb = sum(len(v) * (v.mean() - gm) ** 2 for v in groups.values()) / (k - 1)
        rep = float(np.sqrt(msw)); rpd = float(np.sqrt(max((msb - msw) / n, 0.0))); grr = float(np.hypot(rep, rpd))
        F = msb / msw if msw > 0 else np.inf; pv = float(1 - st.f.cdf(F, k - 1, len(allv) - k)) if np.isfinite(F) else 0.0
        kp = [R.kpi("Tekrarlanabilirlik σ (cihaz)", rep), R.kpi("Yeniden üretilebilirlik σ (operatör)", rpd),
              R.kpi("GRR σ", grr), R.kpi("Operatörler arası fark (ANOVA p)", pv, "", "warn" if pv < 0.05 else "ok")]
        if p["tol"] > 0:
            kp.append(R.kpi("%GRR (6σ/tol)", 100 * 6 * grr / p["tol"], "%", "ok" if 6 * grr / p["tol"] < .1 else
                            "warn" if 6 * grr / p["tol"] < .3 else "alarm"))
        return R.result(kpis=kp, charts=[R.bar("Operatör ortalamaları", list(groups), [v.mean() for v in groups.values()], "Operatör", "Ort.")],
                        tables=[R.table("Operatör özeti", ["Operatör", "n", "Ortalama", "Std"],
                                        [[a, len(v), float(v.mean()), float(v.std(ddof=1))] for a, v in groups.items()])],
                        notes=["Tek yönlü ANOVA yöntemiyle varyans bileşenleri (MSW, MSB); %GRR: <%10 iyi, <%30 şartlı."])
    s = ctx.signal(p); x, fs, t = s["v"], s["fs"], s["t"]; u = s["unit"]; sim = s["simulated"]
    N = len(x)
    if tool == "describe":
        m, sd = float(x.mean()), float(x.std(ddof=1)); a = 1 - p["conf"] / 100
        tc = st.t.ppf(1 - a / 2, N - 1); ci = (m - tc * sd / np.sqrt(N), m + tc * sd / np.sqrt(N))
        cs = (sd * np.sqrt((N - 1) / st.chi2.ppf(1 - a / 2, N - 1)), sd * np.sqrt((N - 1) / st.chi2.ppf(a / 2, N - 1)))
        q = np.percentile(x, [0, 5, 25, 50, 75, 95, 100])
        rows = [["n", N], ["Ortalama", m], ["Std (n−1)", sd], ["Varyans", sd ** 2], ["Çarpıklık", float(st.skew(x))],
                ["Basıklık (fazla)", float(st.kurtosis(x))], ["Min", q[0]], ["P5", q[1]], ["Q1", q[2]], ["Medyan", q[3]],
                ["Q3", q[4]], ["P95", q[5]], ["Maks", q[6]], [f"Ortalama %{p['conf']:g} GA alt", ci[0]],
                [f"Ortalama %{p['conf']:g} GA üst", ci[1]], [f"Std %{p['conf']:g} GA alt", cs[0]], [f"Std %{p['conf']:g} GA üst", cs[1]],
                ["Standart hata", sd / np.sqrt(N)]]
        return R.result(kpis=[R.kpi("Ortalama", m, u), R.kpi("Std", sd, u), R.kpi("Çarpıklık", float(st.skew(x))),
                              R.kpi("Basıklık (fazla)", float(st.kurtosis(x))),
                              R.kpi("Ortalama GA yarı genişlik", float(tc * sd / np.sqrt(N)), u)],
                        tables=[R.table("İstatistiksel özet", ["Gösterge", "Değer"], rows)],
                        charts=[R.line("Sinyal", t, {"x": x}, "Zaman (s)", u)], simulated=sim)
    if tool == "tests":
        sub = x[:: max(N // 500, 1)][:500]
        sw, psw = st.shapiro(sub); dk, pdk = st.normaltest(x)
        seg = np.array_split(x, int(p["segments"]))
        F, pm = st.f_oneway(*seg); L, pv = st.levene(*seg)
        slope = st.linregress(t, x)
        q1, q3 = np.percentile(x, [25, 75]); iqr = q3 - q1
        o_iqr = int(np.sum((x < q1 - p["k_iqr"] * iqr) | (x > q3 + p["k_iqr"] * iqr)))
        o_3s = int(np.sum(np.abs(x - x.mean()) > 3 * x.std()))
        mad = np.median(np.abs(x - np.median(x))) * 1.4826 or 1e-12
        o_mad = int(np.sum(np.abs(x - np.median(x)) / mad > 3.5))
        stat = pm > 0.01 and pv > 0.01
        rows = [["Normallik: Shapiro-Wilk (≤500 örnek)", float(sw), float(psw), "normal" if psw > 0.05 else "normal değil"],
                ["Normallik: D'Agostino K²", float(dk), float(pdk), "normal" if pdk > 0.05 else "normal değil"],
                ["Durağanlık: segment ortalamaları (ANOVA)", float(F), float(pm), "sabit" if pm > 0.01 else "değişiyor"],
                ["Durağanlık: segment varyansları (Levene)", float(L), float(pv), "sabit" if pv > 0.01 else "değişiyor"],
                ["Trend eğimi", float(slope.slope), float(slope.pvalue), "trend var" if slope.pvalue < 0.01 else "trend yok"]]
        return R.result(kpis=[R.kpi("Normal (Shapiro p)", float(psw), "", "ok" if psw > .05 else "warn"),
                              R.kpi("Durağan (zayıf anlamda)", "evet" if stat else "hayır", "", "ok" if stat else "warn"),
                              R.kpi("Aykırı değer (IQR)", o_iqr), R.kpi("Aykırı değer (3σ)", o_3s), R.kpi("Aykırı değer (MAD)", o_mad)],
                        tables=[R.table("Hipotez testleri", ["Test", "İstatistik", "p", "Karar"], rows)],
                        charts=[R.line("Sinyal", t, {"x": x}, "Zaman (s)", u)], simulated=sim)
    if tool == "distribution":
        h, e = np.histogram(x, bins=int(p["bins"]), density=True); c = 0.5 * (e[1:] + e[:-1])
        m, sd = x.mean(), x.std(ddof=1)
        xs = np.sort(x); ecdf = np.arange(1, N + 1) / N
        ks = st.kstest((x - m) / sd, "norm")
        return R.result(kpis=[R.kpi("Ortalama (μ)", float(m), u), R.kpi("Std (σ)", float(sd), u), R.kpi("KS D (normal)", float(ks.statistic)),
                              R.kpi("KS p", float(ks.pvalue), "", "ok" if ks.pvalue > .05 else "warn"),
                              R.kpi("±1σ içinde", float(np.mean(np.abs(x - m) < sd) * 100), "%"),
                              R.kpi("±3σ içinde", float(np.mean(np.abs(x - m) < 3 * sd) * 100), "%")],
                        charts=[R.line("Histogram yoğunluğu ve normal PDF", c, {"histogram": h, "normal PDF": st.norm.pdf(c, m, sd)},
                                       u, "yoğunluk"),
                                R.line("Ampirik CDF ve normal CDF", xs, {"ampirik": ecdf, "normal": st.norm.cdf(xs, m, sd)}, u, "olasılık")],
                        notes=["Gaussian ≡ normal dağılım: μ, σ örnekten tahmin edilir."], simulated=sim)
    if tool == "correlation":
        s2 = ctx.signal(p, "source2"); y = s2["v"]; n = min(N, len(y)); a, b = x[:n], y[:n]
        r = float(np.corrcoef(a, b)[0, 1]); cov = float(np.cov(a, b)[0, 1])
        ac = np.correlate(a - a.mean(), a - a.mean(), "full")[n - 1:] / np.sum((a - a.mean()) ** 2)
        xc = np.correlate(b - b.mean(), a - a.mean(), "full") / (np.std(a) * np.std(b) * n)
        lags = np.arange(-n + 1, n) / fs; m = np.abs(lags) <= p["max_lag"]; kx = int(np.argmax(np.abs(xc[m])))
        lm = int(min(p["max_lag"] * fs, n - 1))
        return R.result(kpis=[R.kpi("Pearson r", r), R.kpi("Kovaryans", cov), R.kpi("Çapraz ilinti tepe", float(xc[m][kx])),
                              R.kpi("Tepe gecikmesi", float(lags[m][kx]), "s")],
                        charts=[R.line("Özilinti (kaynak 1)", np.arange(lm) / fs, {"R(τ)": ac[:lm]}, "τ (s)", ""),
                                R.line("Çapraz ilinti", lags[m], {"Rxy(τ)": xc[m]}, "τ (s)", "")],
                        notes=["Gecikme > 0: ikinci sinyal ilkine göre geç."], simulated=sim or s2["simulated"])
    if tool == "allan":
        a = allan(x - 0, fs)
        if len(a) < 3:
            raise ValueError("Allan sapması için çok kısa kayıt")
        slope = float(np.polyfit(np.log10(a[:, 0]), np.log10(a[:, 1]), 1)[0]); k = int(np.argmin(a[:, 1]))
        return R.result(kpis=[R.kpi("Minimum Allan sapması", float(a[k, 1]), u), R.kpi("τ (minimum)", float(a[k, 0]), "s"),
                              R.kpi("log-log eğim", slope, "", None)],
                        charts=[R.line("Allan sapması σ_y(τ)", a[:, 0], {"σ_y": a[:, 1]}, "τ (s)", u, logx=True, logy=True)],
                        notes=["Eğim −1/2 ≈ beyaz gürültü, 0 ≈ titreşim (flicker) tabanı, +1/2 ≈ rastgele yürüyüş, +1 ≈ sürüklenme."],
                        simulated=sim)
    if tool == "regression":
        if p["x_axis"] == "time":
            xv, xl = t, "t (s)"
        else:
            s2 = ctx.signal(p, "source2"); n = min(N, len(s2["v"])); xv, x, xl = s2["v"][:n], x[:n], "x (kaynak 2)"
        d = int(p["degree"])
        if len(xv) <= d + 2:
            raise ValueError("Regresyon için yeterli örnek yok")
        c, cov = np.polyfit(xv, x, d, cov=True); fit = np.polyval(c, xv); res = x - fit
        ss = float(np.sum(res ** 2)); r2 = 1 - ss / float(np.sum((x - x.mean()) ** 2)); se = np.sqrt(np.diag(cov))
        tc = st.t.ppf(0.975, len(x) - d - 1)
        rows = [[f"x^{d - i}", float(c[i]), float(se[i]), float(c[i] - tc * se[i]), float(c[i] + tc * se[i])] for i in range(d + 1)]
        return R.result(kpis=[R.kpi("R²", float(r2)), R.kpi("Kalıntı σ", float(np.sqrt(ss / (len(x) - d - 1))), u),
                              R.kpi("Derece", d), R.kpi("Eğim/baş katsayı", float(c[0]))],
                        charts=[R.line("Veri ve regresyon", xv, {"veri": x, "uyum": fit}, xl, u, kind="scatter" if p["x_axis"] != "time" else "line")],
                        tables=[R.table("Katsayılar (%95 GA)", ["Terim", "Değer", "SE", "Alt", "Üst"], rows)], simulated=sim)
    raise KeyError(tool)
