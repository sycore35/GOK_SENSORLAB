"""41 — Pressure & Flow Analysis."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, rms, step_info, tool

UNITS = {"Pa": 0.001, "kPa": 1.0, "bar": 100.0, "psi": 6.894757, "mmHg": 0.1333224}
UOPT = [(u, u) for u in UNITS]

MODULE = {
    "id": 41, "slug": "pressure", "name": "Pressure & Flow Analysis", "tr": "Basınç ve debi analizi",
    "category": "engineering",
    "summary": "Mutlak/etkin/fark basınç dönüşümleri, orifis debisi, basınç darbesi, pompa-kompresör ve kaçak testi.",
    "features": feats(
        "Pressure Acquisition; Absolute Pressure; Gauge Pressure; Differential Pressure; Vacuum Measurement; "
        "Flow Rate; Volume Flow; Fluid Velocity; Pressure Drop; Pressure-Time Analysis; Pressure Pulse Analysis; "
        "Pump Performance; Compressor Monitoring; Valve Response; Leakage Detection; Pressure Cycling; "
        "Flow Comparison; Pressure/Flow Correlation"),
    "tools": [
        tool("types", "Basınç türleri ve birim dönüşümü",
             [P.source(default="gen:dc"), *G(amp=250, noise=2, duration=1),
              P.sel("mode", "Okuma türü", [("absolute", "Mutlak"), ("gauge", "Etkin (gauge)"),
                                          ("differential", "Fark (kaynak2 ile)"), ("vacuum", "Vakum (etkin<0)")],
                    "gauge"),
              P.source("source2", "İkinci port (fark)", "gen:dc"), P.num("p_atm", "Atmosfer basıncı", 101.325, 50, 120, "kPa"),
              P.sel("unit_in", "Giriş birimi", UOPT, "kPa"), P.sel("unit_out", "Gösterim birimi", UOPT, "bar")]),
        tool("flow", "Orifis/venturi debisi (ΔP → Q, v)",
             [P.source(default="gen:dc"), *G(amp=20, noise=0.2, duration=2), P.num("D", "Boru çapı", 50, 5, 500, "mm"),
              P.num("d", "Orifis çapı", 25, 1, 400, "mm"), P.num("cd", "Boşaltım katsayısı Cd", 0.61, 0.5, 1.0),
              P.num("rho", "Yoğunluk", 998, 0.1, 20000, "kg/m³")]),
        tool("pulse", "Basınç-zaman, darbe ve çevrim analizi",
             [P.source(default="gen:pulse"), *G(freq=2, amp=300, offset=100, noise=2, fs=1000, duration=3),
              P.num("threshold_range", "Çevrim eşiği (tepe-çukur)", 100, 0.001, 1e6, "kPa")]),
        tool("machinery", "Pompa · kompresör · vana tepkisi",
             [P.sel("mode", "Mod", [("pump", "Pompa"), ("compressor", "Kompresör"), ("valve", "Vana yanıtı")], "pump"),
              P.num("p_in", "Emiş basıncı", 100, 1, 1e5, "kPa"), P.num("p_out", "Çıkış basıncı", 400, 1, 1e5, "kPa"),
              P.num("q", "Debi", 30, 0.001, 1e5, "L/min"), P.num("p_el", "Elektrik gücü", 400, 1, 1e6, "W"),
              P.num("t_in", "Emiş sıcaklığı", 293.15, 200, 500, "K"), P.num("kappa", "Adyabatik üs κ", 1.4, 1.0, 1.7),
              P.source(default="gen:step"), *G(fn=8, zeta=0.4, amp=100, noise=0.3, fs=500, duration=2)]),
        tool("leak_compare", "Kaçak testi · debi karşılaştırma · basınç/debi ilişkisi",
             [P.sel("mode", "Mod", [("leak", "Basınç düşümü kaçak testi"), ("compare", "Debi karşılaştırma")], "leak"),
              P.source(default="gen:drift"), *G(amp=-4, offset=500, noise=0.1, fs=100, duration=60),
              P.source("source2", "İkinci kaynak", "gen:sine"), P.num("volume", "Test hacmi", 5, 0.001, 1e5, "L"),
              P.num("limit", "Kaçak limiti", 0.2, 0, 1e6, "kPa·L/s")]),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "types":
        s = ctx.signal(p); f = UNITS[p["unit_in"]]; atm = float(p["p_atm"]); mode = p["mode"]
        x = s["v"] * f
        if mode == "absolute":
            pa = x
        elif mode == "gauge":
            pa = x + atm
        elif mode == "vacuum":
            pa = atm - np.abs(x)
        else:
            s2 = ctx.signal(p, "source2"); n = min(len(x), len(s2["v"]))
            x = x[:n] - s2["v"][:n] * f; pa = None
        u = UNITS[p["unit_out"]]; uo = p["unit_out"]
        if pa is None:
            rows = [["Fark ΔP", float(np.mean(x) / u), uo]]
            data = {"dp_kpa": float(np.mean(x))}
            y = x / u
        else:
            gauge = pa - atm; vac_pct = float(np.mean(np.clip((atm - pa) / atm * 100, 0, 100)))
            rows = [["Mutlak", float(np.mean(pa) / u), uo], ["Etkin", float(np.mean(gauge) / u), uo],
                    ["Vakum derinliği", float(np.mean(np.clip(atm - pa, 0, None)) / u), uo],
                    ["Vakum %", vac_pct, "%"]]
            data = {"abs_kpa": float(np.mean(pa)), "gauge_kpa": float(np.mean(gauge)), "vacuum_pct": vac_pct}
            y = pa / u
        return R.result(kpis=[R.kpi(r[0], r[1], r[2]) for r in rows[:4]],
                        charts=[R.line("Basınç", s["t"][:len(y)], {mode: y}, "t (s)", uo)],
                        tables=[R.table("Dönüşüm", ["Büyüklük", "Değer", "Birim"], rows)], data=data,
                        simulated=s["simulated"],
                        notes=["Sinyal giriş birimindeki basınç okuması olarak yorumlandı."])
    if tool_id == "flow":
        s = ctx.signal(p); dp = np.clip(s["v"], 0, None) * 1000.0  # kPa → Pa
        D = p["D"] / 1000; d = p["d"] / 1000
        if d >= D:
            raise ValueError("Orifis çapı boru çapından küçük olmalı.")
        beta = d / D; cd = p["cd"]; A2 = np.pi * d ** 2 / 4; A1 = np.pi * D ** 2 / 4
        q = cd * A2 * np.sqrt(2 * dp / (p["rho"] * (1 - beta ** 4)))     # m³/s (ISO 5167, sıkıştırılamaz)
        v = q / A1
        k = np.sqrt(1 - beta ** 4 * (1 - cd ** 2))
        loss = float(np.mean(dp)) * (k - cd * beta ** 2) / (k + cd * beta ** 2)
        vol = float(np.trapezoid(q, s["t"]))
        return R.result(
            kpis=[R.kpi("Ort. hacimsel debi", float(q.mean() * 60000), "L/min"),
                  R.kpi("Kütlesel debi", float(q.mean() * p["rho"]), "kg/s"),
                  R.kpi("Boru akış hızı", float(v.mean()), "m/s"), R.kpi("Kalıcı basınç kaybı", loss / 1000, "kPa"),
                  R.kpi("Toplam hacim", vol * 1000, "L")],
            charts=[R.line("Hacimsel debi", s["t"], {"Q (L/min)": q * 60000}, "t (s)", "L/min"),
                    R.line("Akış hızı", s["t"], {"v (m/s)": v}, "t (s)", "m/s")],
            data={"q_m3s": float(q.mean()), "v_ms": float(v.mean()), "beta": beta, "loss_pa": loss},
            simulated=s["simulated"], notes=["ISO 5167 basitleştirilmiş orifis denklemi; sıkıştırılamaz akışkan, genleşme faktörü ihmal."])
    if tool_id == "pulse":
        s = ctx.signal(p); v = s["v"]; fs = s["fs"]
        pk, _ = sps.find_peaks(v, prominence=p["threshold_range"] * 0.5)
        vl, _ = sps.find_peaks(-v, prominence=p["threshold_range"] * 0.5)
        n_cyc = min(len(pk), len(vl)) if len(pk) and len(vl) else 0
        ranges = [float(v[pk[i]] - v[vl[min(i, len(vl) - 1)]]) for i in range(len(pk))] if n_cyc else []
        big = [r for r in ranges if r >= p["threshold_range"]]
        per = float(np.mean(np.diff(s["t"][pk]))) if len(pk) > 1 else None
        slew = float(np.max(np.gradient(v, 1 / fs)))
        return R.result(
            kpis=[R.kpi("Maks basınç", float(v.max()), "kPa"), R.kpi("Min basınç", float(v.min()), "kPa"),
                  R.kpi("Tepe-tepe", float(np.ptp(v)), "kPa"), R.kpi("Darbe sayısı", len(pk)),
                  R.kpi("Eşiği aşan çevrim", len(big)), R.kpi("Darbe periyodu", per, "s"),
                  R.kpi("Maks artış hızı", slew, "kPa/s")],
            charts=[R.line("Basınç-zaman", s["t"], {"p": v}, "t (s)", "kPa")],
            tables=[R.table("Çevrim aralıkları", ["#", "Aralık (kPa)"], [[i + 1, r] for i, r in enumerate(ranges[:20])])],
            data={"pulses": int(len(pk)), "cycles": len(big), "period": per}, simulated=s["simulated"])
    if tool_id == "machinery":
        m = p["mode"]
        if m == "pump":
            dp = (p["p_out"] - p["p_in"]) * 1000; q = p["q"] / 60000
            hyd = dp * q; eta = hyd / p["p_el"]
            return R.result(kpis=[R.kpi("Hidrolik güç", hyd, "W"), R.kpi("Toplam verim", eta * 100, "%",
                                                                       "ok" if 0.3 < eta <= 1 else "warn"),
                                  R.kpi("Basma yüksekliği (su)", dp / (998 * 9.80665), "m")],
                            data={"hyd_w": hyd, "eta": eta}, notes=["η = ΔP·Q / P_elektrik"])
        if m == "compressor":
            pr = p["p_out"] / p["p_in"]; t2 = p["t_in"] * pr ** ((p["kappa"] - 1) / p["kappa"])
            return R.result(kpis=[R.kpi("Basınç oranı", pr), R.kpi("İzentropik çıkış sıc.", t2 - 273.15, "°C"),
                                  R.kpi("Sıkıştırma", "uyarı" if pr > 8 else "normal", "", "warn" if pr > 8 else "ok")],
                            data={"pr": pr, "t2_k": t2}, notes=["T₂ = T₁·PR^((κ-1)/κ) (ideal gaz, izentropik)."])
        s = ctx.signal(p); si = step_info(s["t"], s["v"])
        return R.result(kpis=[R.kpi("Ölü zaman (%10)", si["t10"], "s"), R.kpi("Yükselme 10–90", si["rise"], "s"),
                              R.kpi("Aşım", si["overshoot_pct"], "%"), R.kpi("Yerleşme (%2)", si["settling"], "s")],
                        charts=[R.line("Vana yanıtı", s["t"], {"y": s["v"]}, "t (s)")], data=si, simulated=s["simulated"])
    if tool_id == "leak_compare":
        s = ctx.signal(p); t, v = s["t"], s["v"]
        if p["mode"] == "leak":
            sl, ic = np.polyfit(t, v, 1)
            leak = abs(sl) * p["volume"]            # kPa·L/s
            ok = leak <= p["limit"]
            return R.result(kpis=[R.kpi("Basınç düşüm hızı", float(sl), "kPa/s"),
                                  R.kpi("Kaçak debisi", float(leak), "kPa·L/s", "ok" if ok else "alarm"),
                                  R.kpi("Sonuç", "GEÇTİ" if ok else "KALDI", "", "ok" if ok else "alarm")],
                            charts=[R.line("Basınç düşümü", t, {"ölçüm": v, "uyum": sl * t + ic}, "t (s)", "kPa")],
                            data={"slope": float(sl), "leak": float(leak), "ok": bool(ok)}, simulated=s["simulated"])
        s2 = ctx.signal(p, "source2"); n = min(len(v), len(s2["v"])); a, b = v[:n], s2["v"][:n]
        r = float(np.corrcoef(a, b)[0, 1]); xc = sps.correlate(a - a.mean(), b - b.mean(), "full")
        lag = int(np.argmax(xc) - (n - 1)) / s["fs"]
        return R.result(kpis=[R.kpi("Korelasyon r", r), R.kpi("Gecikme", lag, "s"),
                              R.kpi("Fark RMS", rms(a - b)), R.kpi("Ort. oran", float(a.mean() / b.mean()) if b.mean() else None)],
                        charts=[R.line("Karşılaştırma", t[:n], {"kaynak1": a, "kaynak2": b}, "t (s)")],
                        data={"r": r, "lag": lag}, simulated=True)
    raise KeyError(tool_id)
