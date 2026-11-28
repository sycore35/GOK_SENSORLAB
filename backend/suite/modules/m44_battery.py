"""44 — Battery & Energy Storage Analyzer."""
import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import data_dir, feats, html_table, nums, svg_line, theil, tool, write_html

# NMC/Li-ion tipik OCV–SOC tablosu (hücre başına V) — kaba referans, sensöre özgü değildir
SOC_PTS = np.array([0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100.0])
OCV_PTS = np.array([3.00, 3.30, 3.45, 3.57, 3.64, 3.70, 3.78, 3.86, 3.95, 4.05, 4.13, 4.20])


def ocv(soc):
    return np.interp(soc, SOC_PTS, OCV_PTS)


def soc_from_ocv(v):
    return np.interp(v, OCV_PTS, SOC_PTS)


def simulate(cap_ah, i_a, r_mohm, dt=10.0, charge=False, soc0=None):
    """Sabit akım testi: Coulomb sayımı ile SOC, V = OCV(SOC) ∓ I·R."""
    soc = soc0 if soc0 is not None else (0.0 if charge else 100.0)
    t, v, c, s = [0.0], [], [0.0], [soc]
    sgn = 1 if charge else -1
    q = 0.0; n = 0
    while n < 200000:
        vv = float(ocv(soc)) + sgn * i_a * r_mohm / 1000
        v.append(vv)
        if (not charge and soc <= 0) or (charge and soc >= 100):
            break
        dq = i_a * dt / 3600; q += dq; soc += sgn * dq / cap_ah * 100; n += 1
        t.append(t[-1] + dt); c.append(q); s.append(soc)
    v = np.array(v); t = np.array(t[:len(v)]); c = np.array(c[:len(v)]); s = np.array(s[:len(v)])
    return t, v, c, s


MODULE = {
    "id": 44, "slug": "battery", "name": "Battery & Energy Storage Analyzer", "tr": "Batarya ve enerji depolama analizörü",
    "category": "engineering",
    "summary": "Coulomb sayımı, OCV-SOC, ΔV/ΔI iç direnç, hücre dengesi, çevrim ömrü ve bozunma trendi.",
    "features": feats(
        "Battery Voltage; Charge/Discharge Testing; Capacity Calculation; Internal Resistance Estimation; "
        "Charge Curve; Discharge Curve; Cell Comparison; Cell Voltage Balance; Battery Temperature; "
        "Cycle Life Tracking; State of Charge Estimation; Energy Efficiency; Voltage Drop; "
        "Battery Degradation Trend; Battery Test Report"),
    "tools": [
        tool("test", "Şarj/deşarj testi (sanal hücre) · kapasite · enerji · verim",
             [P.num("cap", "Nominal kapasite", 2.0, 0.01, 1000, "Ah"), P.num("i_dis", "Deşarj akımı", 1.0, 0.01, 500, "A"),
              P.num("i_chg", "Şarj akımı", 1.0, 0.01, 500, "A"), P.num("r_mohm", "İç direnç", 60, 1, 2000, "mΩ")]),
        tool("resistance", "İç direnç (ΔV/ΔI) ve gerilim düşümü",
             [P.num("v_rest", "Boşta gerilim", 3.90, 2.5, 4.3, "V"), P.num("v_load", "Yük altında gerilim", 3.84, 2.5, 4.3, "V"),
              P.num("i_load", "Yük akımı", 1.0, 0.01, 500, "A"), P.num("i_rest", "Önceki akım", 0.0, 0, 500, "A")]),
        tool("soc", "Şarj durumu: OCV ve Coulomb sayımı",
             [P.num("v_ocv", "Boşta gerilim", 3.78, 2.5, 4.3, "V"), P.num("soc0", "Başlangıç SOC", 80, 0, 100, "%"),
              P.num("i_avg", "Ort. deşarj akımı", 1.0, 0, 500, "A"), P.num("hours", "Süre", 0.5, 0, 100, "h"),
              P.num("cap", "Kapasite", 2.0, 0.01, 1000, "Ah")]),
        tool("cells", "Hücre karşılaştırma · denge · sıcaklık",
             [P.text("volts", "Hücre gerilimleri (V)", "3.95 3.96 3.91 3.97 3.94 3.88"),
              P.text("temps", "Hücre sıcaklıkları (°C)", "27 28 31 28 27 35"), P.num("tol_mv", "Denge toleransı", 20, 1, 500, "mV"),
              P.num("t_max", "Sıcaklık sınırı", 45, 0, 120, "°C")]),
        tool("life", "Çevrim ömrü · bozunma trendi · test raporu",
             [P.sel("action", "İşlem", [("trend", "Trend"), ("add", "Çevrim kaydı ekle"), ("report", "Rapor yaz"), ("reset", "Sıfırla")], "trend"),
              P.num("capacity", "Ölçülen kapasite", 1.95, 0.001, 1000, "Ah"), P.num("nominal", "Nominal kapasite", 2.0, 0.001, 1000, "Ah")],
             mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "test":
        td, vd, cd, sd = simulate(p["cap"], p["i_dis"], p["r_mohm"])
        tc, vc, cc, sc = simulate(p["cap"], p["i_chg"], p["r_mohm"], charge=True)
        e_d = float(np.trapezoid(vd[:len(cd)] * p["i_dis"], td) / 3600); e_c = float(np.trapezoid(vc[:len(cc)] * p["i_chg"], tc) / 3600)
        qd, qc = float(cd[-1]), float(cc[-1])
        return R.result(
            kpis=[R.kpi("Deşarj kapasitesi (Coulomb)", qd, "Ah"), R.kpi("Şarj kapasitesi", qc, "Ah"),
                  R.kpi("Coulomb verimi", qd / qc * 100 if qc else None, "%"), R.kpi("Enerji verimi", e_d / e_c * 100 if e_c else None, "%"),
                  R.kpi("Deşarj enerjisi", e_d, "Wh"), R.kpi("Gerilim düşümü (I·R)", p["i_dis"] * p["r_mohm"] / 1000, "V")],
            charts=[R.line("Deşarj eğrisi", cd, {"V": vd[:len(cd)]}, "Kapasite (Ah)", "V"),
                    R.line("Şarj eğrisi", cc, {"V": vc[:len(cc)]}, "Kapasite (Ah)", "V"),
                    R.line("SOC (deşarj)", td / 3600, {"SOC": sd}, "t (h)", "%")],
            data={"q_dis": qd, "q_chg": qc, "e_dis": e_d, "e_chg": e_c}, simulated=True,
            notes=["Sanal hücre modeli: OCV(SOC) tablosu − I·R. Gerçek batarya testi için akım/gerilim kanalı ve test cihazı gerekir."])
    if tool_id == "resistance":
        di = p["i_load"] - p["i_rest"]
        if di == 0:
            raise ValueError("ΔI sıfır olamaz.")
        r = (p["v_rest"] - p["v_load"]) / di
        return R.result(kpis=[R.kpi("İç direnç ΔV/ΔI", r * 1000, "mΩ"), R.kpi("Gerilim düşümü", p["v_rest"] - p["v_load"], "V"),
                              R.kpi("Güç kaybı", di ** 2 * r, "W")], data={"r_ohm": r})
    if tool_id == "soc":
        s_ocv = float(soc_from_ocv(p["v_ocv"])); s_cc = p["soc0"] - p["i_avg"] * p["hours"] / p["cap"] * 100
        return R.result(kpis=[R.kpi("SOC (OCV tablosu)", s_ocv, "%"), R.kpi("SOC (Coulomb)", max(0.0, s_cc), "%"),
                              R.kpi("Fark", s_ocv - s_cc, "%")],
                        charts=[R.line("OCV–SOC", SOC_PTS, {"OCV": OCV_PTS}, "SOC (%)", "V")],
                        data={"soc_ocv": s_ocv, "soc_cc": s_cc}, notes=["OCV tablosu tipik NMC hücre içindir; kimya/sıcaklık değişirse yeniden çıkarılmalı."])
    if tool_id == "cells":
        v = np.array(nums(p["volts"])); t = np.array(nums(p["temps"]))
        if len(v) < 2:
            raise ValueError("En az iki hücre gerilimi girin.")
        spread = float(np.ptp(v) * 1000); bad = np.abs(v - v.mean()) * 1000 > p["tol_mv"]
        hot = t > p["t_max"] if len(t) else np.array([])
        return R.result(kpis=[R.kpi("Gerilim yayılımı", spread, "mV", "ok" if spread <= p["tol_mv"] else "alarm"),
                              R.kpi("Ortalama", float(v.mean()), "V"), R.kpi("Dengelenecek hücre", int(bad.sum())),
                              R.kpi("Maks sıcaklık", float(t.max()) if len(t) else None, "°C", "alarm" if hot.any() else "ok")],
                        charts=[R.bar("Hücre gerilimleri", [f"H{i + 1}" for i in range(len(v))], v, "", "V")],
                        tables=[R.table("Hücreler", ["Hücre", "V", "Δ ort. (mV)", "Denge", "T °C"],
                                        [[i + 1, float(v[i]), float((v[i] - v.mean()) * 1000), "dengele" if bad[i] else "ok",
                                          float(t[i]) if i < len(t) else None] for i in range(len(v))])],
                        data={"spread_mv": spread, "unbalanced": int(bad.sum())})
    if tool_id == "life":
        st = ctx.store("battery_cycles"); a = p["action"]
        if a == "add":
            st.add({"capacity": p["capacity"], "nominal": p["nominal"]})
        elif a == "reset":
            for r in st.all():
                st.delete(r["id"])
        rows = st.all()
        if len(rows) < 2:
            return R.result(kpis=[R.kpi("Kayıtlı çevrim", len(rows))], notes=["Trend için en az 2 çevrim kaydı ekleyin."], data={"n": len(rows)})
        cap = np.array([r["capacity"] for r in rows]); nom = rows[0]["nominal"]; n = np.arange(1, len(cap) + 1)
        soh = cap / nom * 100; sl, ic = np.polyfit(n, soh, 1)
        to80 = (80 - ic) / sl if sl < 0 else None
        res = R.result(kpis=[R.kpi("Son SOH", float(soh[-1]), "%", "ok" if soh[-1] > 80 else "alarm"), R.kpi("Bozunma", float(sl), "%/çevrim"),
                             R.kpi("%80'e kalan çevrim", float(to80 - n[-1]) if to80 else None)],
                       charts=[R.line("Kapasite bozunması", n, {"SOH %": soh, "doğrusal": sl * n + ic}, "Çevrim", "%")],
                       data={"soh": float(soh[-1]), "slope": float(sl), "n": int(len(cap))})
        if a == "report":
            path = write_html("reports", "battery_report", "Batarya Test Raporu",
                              html_table(["Çevrim", "Kapasite Ah", "SOH %"], [[int(i), float(c), round(float(s), 2)] for i, c, s in zip(n, cap, soh)])
                              + svg_line(n, {"SOH": soh}, "SOH"))
            res["notes"].append(f"Rapor yazıldı: {path}")
        return res
    raise KeyError(tool_id)
