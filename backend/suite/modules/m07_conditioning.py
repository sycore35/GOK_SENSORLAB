"""07 — Signal Conditioning Studio. Köprü denklemleri, Callendar-Van Dusen, NIST ITS-90 K tipi, 4-20 mA, IEPE, yük yükselticisi."""
import math

import numpy as np
from scipy import optimize, signal as sps

from backend.suite.contract import P, R

# Callendar–Van Dusen (IEC 60751)
CVD_A, CVD_B, CVD_C = 3.9083e-3, -5.775e-7, -4.183e-12
# NIST ITS-90 K tipi: E(mV) = Σ c_i T^i  (+ a0·exp(a1 (T−a2)²) için T ≥ 0)
_K_NEG = [0.0, 3.9450128025e-2, 2.3622373598e-5, -3.2858906784e-7, -4.9904828777e-9, -6.7509059173e-11, -5.7410327428e-13,
          -3.1088872894e-15, -1.0451609365e-17, -1.9889266878e-20, -1.6322697486e-23]
_K_POS = [-1.7600413686e-2, 3.8921204975e-2, 1.8558770032e-5, -9.9457592874e-8, 3.1840945719e-10, -5.6072844889e-13,
          5.6075059059e-16, -3.2020720003e-19, 9.7151147152e-23, -1.2104721275e-26]
_K_EXP = (1.185976e-1, -1.183432e-4, 1.269686e2)

MODULE = {
    "id": 7, "slug": "conditioning", "name": "Signal Conditioning Studio", "tr": "Sinyal koşullandırma stüdyosu", "category": "hardware",
    "summary": "Offset/kazanç/sıfırlama zinciri, Wheatstone köprüleri, RTD (Callendar–Van Dusen), K tipi termokupl, 4–20 mA, IEPE ve yük yükselticisi.",
    "features": ["Offset Adjustment", "Gain Adjustment", "Zero Calibration", "Sensitivity Conversion", "Voltage Scaling",
                 "Current Scaling", "IEPE Configuration", "Charge Amplifier Configuration", "Wheatstone Bridge",
                 "Quarter Bridge", "Half Bridge", "Full Bridge", "Bridge Balancing", "Shunt Calibration",
                 "AC/DC Coupling", "Excitation Configuration", "Thermocouple Compensation", "RTD Configuration",
                 "2/3/4-wire RTD", "4–20 mA Conversion", "Anti-aliasing Filter Configuration", "Sensor Polarity",
                 "Electrical Input Validation"],
    "tools": [
        {"id": "chain", "title": "Koşullandırma zinciri (offset, kazanç, sıfırlama, birim)",
         "params": [P.source(), *P.gen(), P.num("offset", "Offset (giriş, V)", 0.1, -100, 100, "V"), P.num("gain", "Kazanç", 2, -1e4, 1e4),
                    P.bool("zero_cal", "Sıfır kalibrasyonu (ilk %10 ortalaması)", True), P.sel("coupling", "Bağlantı", [("DC", "DC"), ("AC", "AC")], "DC"),
                    P.num("ac_fc", "AC kesim", 1, 0.01, 1e4, "Hz"), P.sel("polarity", "Polarite", [("normal", "Normal"), ("inverted", "Ters")], "normal"),
                    P.num("sens", "Hassasiyet (V / birim)", 0.1, 1e-9, 1e6), P.text("unit", "Birim", "mT"),
                    P.num("r1", "Bölücü R1 (üst)", 10000, 0, 1e9, "Ω"), P.num("r2", "Bölücü R2 (alt)", 10000, 1, 1e9, "Ω"),
                    P.num("adc_vmin", "ADC min", 0, -100, 100, "V"), P.num("adc_vmax", "ADC max", 3.3, -100, 100, "V")]},
        {"id": "bridge", "title": "Wheatstone köprüsü, dengeleme ve şönt kalibrasyonu",
         "params": [P.sel("config", "Köprü", [("quarter", "Quarter Bridge"), ("half", "Half Bridge"), ("full", "Full Bridge")], "quarter"),
                    P.num("gf", "Gage faktörü", 2.1, 0.1, 10), P.num("strain_ue", "Gerinim", 1000, -1e5, 1e5, "µε"),
                    P.num("vex", "Uyarma", 5, 0.1, 30, "V"), P.num("r", "Kol direnci", 120, 10, 1e5, "Ω"),
                    P.num("unbalance_mv_v", "Başlangıç dengesizlik", 0.5, -50, 50, "mV/V"), P.num("rshunt", "Şönt direnci", 100000, 1e3, 1e9, "Ω"),
                    P.num("gain", "Enstrümantasyon kazancı", 100, 1, 1e5)]},
        {"id": "temperature", "title": "RTD (2/3/4 tel) ve K tipi termokupl",
         "params": [P.sel("sensor", "Sensör", [("rtd", "RTD PT100/PT1000"), ("tc", "K tipi termokupl")], "rtd"),
                    P.num("temp", "Gerçek sıcaklık", 100, -200, 1200, "°C"), P.num("r0", "R0", 100, 10, 2000, "Ω"),
                    P.sel("wires", "Tel sayısı", [("2", "2 tel"), ("3", "3 tel"), ("4", "4 tel")], "2"), P.num("rlead", "Tel direnci (her biri)", 0.5, 0, 50, "Ω"),
                    P.num("rlead_mismatch", "3 telde tel uyumsuzluğu", 0.02, 0, 5, "Ω"), P.num("iex", "RTD uyarma akımı", 1, 0.01, 10, "mA"),
                    P.num("diss", "Yayılım sabiti", 2.5, 0.1, 100, "mW/°C"), P.num("tcj", "Soğuk bağlantı sıcaklığı", 25, -20, 80, "°C"),
                    P.bool("compensate", "Soğuk bağlantı kompanzasyonu", True)]},
        {"id": "loop", "title": "4–20 mA, IEPE ve yük yükselticisi",
         "params": [P.sel("mode", "Mod", [("4-20", "4–20 mA"), ("iepe", "IEPE"), ("charge", "Yük yükselticisi")], "4-20"),
                    P.num("value", "Ölçülen değer (4–20: birim, IEPE: g tepe)", 50, -1e6, 1e6), P.num("lo", "Aralık alt", 0, -1e6, 1e6), P.num("hi", "Aralık üst", 100, -1e6, 1e6),
                    P.num("rshunt", "Şönt", 250, 1, 1e5, "Ω"), P.num("icc", "IEPE akım", 4, 2, 20, "mA"), P.num("vcomp", "IEPE uyum gerilimi", 24, 12, 30, "V"),
                    P.num("vbias", "IEPE yanlılık", 12, 8, 14, "V"), P.num("sens_mv_g", "IEPE hassasiyet", 100, 1, 1e4, "mV/g"),
                    P.num("cable_nf", "Kablo kapasitesi", 10, 0.1, 1000, "nF"), P.num("q_pc_g", "Yük hassasiyeti", 10, 0.1, 1e3, "pC/g"),
                    P.num("cf_pf", "Geri besleme Cf", 1000, 1, 1e5, "pF"), P.num("rf_mohm", "Geri besleme Rf", 100, 0.1, 1e5, "MΩ")]},
        {"id": "antialias", "title": "Anti-aliasing süzgeç yapılandırması",
         "params": [P.num("fs", "Örnekleme", 1000, 10, 1e7, "Hz"), P.num("fmax", "İlgili azami frekans", 200, 1, 1e6, "Hz"),
                    P.num("atten_db", "Gereken bastırma (fs−fmax'ta)", 40, 3, 120, "dB")]},
    ],
}


# ------------------------------------------------------------------ yardımcı fiziksel fonksiyonlar
def rtd_resistance(T, r0=100.0):
    T = np.asarray(T, float)
    pos = r0 * (1 + CVD_A * T + CVD_B * T ** 2)
    neg = r0 * (1 + CVD_A * T + CVD_B * T ** 2 + CVD_C * (T - 100) * T ** 3)
    return np.where(T >= 0, pos, neg)


def rtd_temperature(R_, r0=100.0):
    return float(optimize.brentq(lambda T: float(rtd_resistance(T, r0)) - R_, -250.0, 900.0))


def k_emf_mv(T):
    T = float(T)
    if not -270 <= T <= 1372:
        raise ValueError("K tipi polinom -270 … 1372 °C için geçerli.")
    if T < 0:
        return sum(c * T ** i for i, c in enumerate(_K_NEG))
    e = sum(c * T ** i for i, c in enumerate(_K_POS))
    return e + _K_EXP[0] * math.exp(_K_EXP[1] * (T - _K_EXP[2]) ** 2)


def k_temperature(emf_mv):
    return float(optimize.brentq(lambda T: k_emf_mv(T) - emf_mv, -270, 1372))


def bridge_ratio(config, x, nu=0.3):
    """Vo/Vex. x = GF·ε. quarter: x/(4+2x); half (iki aktif kol, zıt işaret): x/2; full: x."""
    if config == "quarter":
        return x / (4 + 2 * x)
    if config == "half":
        return x / 2
    return x


def run(tool, p, ctx):
    if tool == "chain":
        s = ctx.signal(p); v = np.asarray(s["v"], float); fs = s["fs"]
        div = p["r2"] / (p["r1"] + p["r2"])
        x = (v + p["offset"]) * div                            # bölücü: giriş V -> ADC V (Voltage Scaling)
        if p["polarity"] == "inverted":
            x = -x
        x = x * p["gain"]
        if p["coupling"] == "AC":
            sos = sps.butter(1, p["ac_fc"], "highpass", fs=fs, output="sos"); x = sps.sosfilt(sos, x)
        if p["zero_cal"]:
            x = x - np.mean(x[:max(1, len(x) // 10)])
        lo, hi = p["adc_vmin"], p["adc_vmax"]
        sat = float(np.mean((x <= lo) | (x >= hi))) * 100
        y = np.clip(x, lo, hi)
        phys = y / p["sens"]
        return R.result(
            kpis=[R.kpi("ADC girişi min/maks", f"{y.min():.3f} / {y.max():.3f}", "V"), R.kpi("Doygunluk", sat, "%", "ok" if sat == 0 else "alarm"),
                  R.kpi("Bölme oranı", div), R.kpi("Fiziksel RMS", float(np.sqrt(np.mean(phys ** 2))), p["unit"]),
                  R.kpi("Giriş geçerliliği", "ADC aralığında" if sat == 0 else "AŞIM", "", "ok" if sat == 0 else "alarm")],
            charts=[R.line("Koşullandırma öncesi/sonrası", s["t"], {"giriş (V)": v, "ADC girişi (V)": y, f"fiziksel ({p['unit']})": phys}, "t (s)", "")],
            notes=["Sıfır kalibrasyonu ilk %10 ortalamasını çıkarır; AC bağlantı 1. derece yüksek geçiren süzgeçtir."], simulated=s["simulated"])
    if tool == "bridge":
        x = p["gf"] * p["strain_ue"] * 1e-6
        ratio = bridge_ratio(p["config"], x)
        vo = ratio * p["vex"]
        eps = np.linspace(-abs(p["strain_ue"]) * 2 - 1, abs(p["strain_ue"]) * 2 + 1, 101)
        curve = bridge_ratio(p["config"], p["gf"] * eps * 1e-6) * p["vex"] * 1e3
        lin = {"quarter": x / 4, "half": x / 2, "full": x}[p["config"]]
        nl = (lin - ratio) / lin * 100 if lin else 0.0
        trim = 4 * p["unbalance_mv_v"] * 1e-3 * p["r"]           # çeyrek köprüde ΔR ≈ 4·r·(Vo/Vex)
        r_par = p["r"] * p["rshunt"] / (p["r"] + p["rshunt"])
        eps_shunt = p["r"] / ((p["r"] + p["rshunt"]) * p["gf"]) * 1e6
        return R.result(
            kpis=[R.kpi("Köprü çıkışı", vo * 1e3, "mV"), R.kpi("Oran", ratio * 1e3, "mV/V"), R.kpi("Doğrusalsızlık", nl, "%"),
                  R.kpi("Kazançlı çıkış", vo * p["gain"], "V"), R.kpi("Denge için ΔR", trim, "Ω"),
                  R.kpi("Şönt kalibrasyon eşdeğeri", eps_shunt, "µε")],
            charts=[R.line("Köprü çıkışı", eps, {"Vo (mV)": curve}, "Gerinim (µε)", "mV")],
            tables=[R.table("Şönt kalibrasyonu", ["R", "Rşönt", "R∥Rşönt", "ΔR", "Eşdeğer gerinim (µε)"],
                            [[p["r"], p["rshunt"], r_par, r_par - p["r"], eps_shunt]])],
            notes=["Çeyrek: Vo/Vex = x/(4+2x); yarım (zıt işaretli iki aktif kol) x/2; tam x, x = GF·ε.",
                   "Şönt: ε_eşdeğer = R/((R+Rs)·GF)."])
    if tool == "temperature":
        if p["sensor"] == "rtd":
            R_true = float(rtd_resistance(p["temp"], p["r0"]))
            n = int(p["wires"])
            extra = {2: 2 * p["rlead"], 3: p["rlead_mismatch"], 4: 0.0}[n]
            T_meas = rtd_temperature(R_true + extra, p["r0"])
            P_mw = (p["iex"] * 1e-3) ** 2 * R_true * 1e3; heat = P_mw / p["diss"]
            return R.result(
                kpis=[R.kpi("RTD direnci", R_true, "Ω"), R.kpi(f"{n} telde okunan", T_meas, "°C"), R.kpi("Tel hatası", T_meas - p["temp"], "°C", "ok" if abs(T_meas - p["temp"]) < 0.1 else "warn"),
                      R.kpi("Kendi ısınma", heat, "°C")],
                charts=[R.line("R(T) Callendar–Van Dusen", np.linspace(-200, 600, 161), {"R (Ω)": rtd_resistance(np.linspace(-200, 600, 161), p["r0"])}, "°C", "Ω")],
                notes=["2 telde 2·R_tel doğrudan eklenir; 3 telde yalnız uyumsuzluk kalır; 4 telde etkisiz."], simulated=True)
        emf = k_emf_mv(p["temp"]); cj = k_emf_mv(p["tcj"]); meas = emf - cj
        t_comp = k_temperature(meas + cj) if p["compensate"] else k_temperature(meas)
        return R.result(
            kpis=[R.kpi("Sıcak uç EMK", emf, "mV"), R.kpi("Soğuk bağlantı EMK", cj, "mV"), R.kpi("Ölçülen gerilim", meas, "mV"),
                  R.kpi("Hesaplanan sıcaklık", t_comp, "°C", "ok" if abs(t_comp - p["temp"]) < 0.05 else "warn")],
            charts=[R.line("K tipi EMK (NIST ITS-90)", np.linspace(-200, 1300, 151), {"mV": [k_emf_mv(t) for t in np.linspace(-200, 1300, 151)]}, "°C", "mV")],
            notes=["Kompanzasyon: T = T90⁻¹(E_ölçülen + E(T_soğuk)). Kapatılırsa hata ≈ T_soğuk kadardır."], simulated=True)
    if tool == "loop":
        m = p["mode"]
        if m == "4-20":
            if p["hi"] == p["lo"]:
                raise ValueError("Aralık üst/alt eşit olamaz.")
            i = 4 + 16 * (p["value"] - p["lo"]) / (p["hi"] - p["lo"])
            st = "ARIZA (açık devre / düşük)" if i < 3.6 else ("ARIZA (yüksek)" if i > 21 else "normal")
            return R.result(kpis=[R.kpi("Döngü akımı", i, "mA", "ok" if st == "normal" else "alarm"), R.kpi("Şönt gerilimi", i * p["rshunt"] * 1e-3, "V"),
                                  R.kpi("Durum (NAMUR NE43)", st)],
                            charts=[R.line("Akım–değer", [p["lo"], p["hi"]], {"mA": [4, 20]}, "Değer", "mA")],
                            notes=["Akım ölçeklemesi I = 4 + 16·(x−lo)/(hi−lo); NE43: < 3.6 mA veya > 21 mA arıza."], simulated=True)
        if m == "iepe":
            vac = p["value"] * p["sens_mv_g"] * 1e-3
            head = p["vcomp"] - p["vbias"] - vac
            fmax = p["icc"] * 1e-3 / (2 * math.pi * p["cable_nf"] * 1e-9 * max(vac, 1e-9))
            return R.result(kpis=[R.kpi("AC tepe gerilimi", vac, "V"), R.kpi("Uyum payı", head, "V", "ok" if head > 1 else "alarm"),
                                  R.kpi("Kablo sınırlı azami frekans", fmax, "Hz"), R.kpi("Yanlılık", p["vbias"], "V")],
                            notes=["IEPE: sabit akım kaynağı (2-20 mA) ve 8-14 V yanlılık. f_max = I/(2π·C·V_tepe)."], simulated=True)
        q = p["q_pc_g"] * p["value"]; vout = -q / p["cf_pf"]
        fc = 1 / (2 * math.pi * p["rf_mohm"] * 1e6 * p["cf_pf"] * 1e-12)
        return R.result(kpis=[R.kpi("Yük", q, "pC"), R.kpi("Çıkış", vout, "V"), R.kpi("Kazanç", 1 / p["cf_pf"] * 1e3, "mV/pC"),
                              R.kpi("Alt kesim frekansı", fc, "Hz")],
                        notes=["V_out = −Q/C_f; alt kesim f_c = 1/(2π R_f C_f)."], simulated=True)
    if tool == "antialias":
        fs, fm, A = p["fs"], p["fmax"], p["atten_db"]
        if fm >= fs / 2:
            raise ValueError("fmax < fs/2 olmalı.")
        f_alias = fs - fm
        n, wn = sps.buttord(2 * math.pi * fm, 2 * math.pi * f_alias, 3.0, A, analog=True)
        n = int(n)
        b, a = sps.butter(n, wn, "low", analog=True); fh = np.logspace(np.log10(fm / 10), np.log10(fs), 200); w, h = sps.freqs(b, a, 2 * math.pi * fh)
        rc = 1 / (2 * math.pi * wn)
        att = -20 * np.log10(abs(sps.freqs(b, a, [2 * math.pi * f_alias])[1][0]))
        return R.result(kpis=[R.kpi("Gereken derece", n), R.kpi("Kesim (−3 dB)", wn / (2 * math.pi), "Hz"),
                              R.kpi(f"{f_alias:.0f} Hz'te bastırma", att, "dB", "ok" if att >= A else "alarm"),
                              R.kpi("Tek kutuplu RC için R·C", rc, "s")],
                        charts=[R.line("Butterworth genlik", fh, {"dB": 20 * np.log10(abs(h))}, "Hz", "dB", logx=True)],
                        notes=["Hesap analog Butterworth (scipy.signal.buttord) ile ; fs−fmax'ta istenen bastırma sağlanır."], simulated=True)
    raise KeyError(tool)
