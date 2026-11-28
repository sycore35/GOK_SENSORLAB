"""21 — Digital Filter Studio."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

FAMILIES = [("butter", "Butterworth"), ("cheby1", "Chebyshev Tip I"), ("cheby2", "Chebyshev Tip II"),
            ("ellip", "Eliptik (Cauer)"), ("bessel", "Bessel"), ("fir", "FIR (pencere yöntemi)"),
            ("movavg", "Hareketli ortalama"), ("gaussian", "Gaussian"), ("savgol", "Savitzky-Golay"),
            ("median", "Medyan"), ("notch", "Çentik (notch)")]
KINDS = [("lowpass", "Alçak geçiren"), ("highpass", "Yüksek geçiren"), ("bandpass", "Bant geçiren"),
         ("bandstop", "Bant durduran")]
IIR = ("butter", "cheby1", "cheby2", "ellip", "bessel")

PRESETS = {
    "dc_block": ("DC bloklayıcı (0.5 Hz)", dict(family="butter", kind="highpass", fc=0.5, order=2)),
    "antialias": ("Anti-alias (0.4·fs, Butterworth 6)", dict(family="butter", kind="lowpass", fc=None, order=6)),
    "notch50": ("50 Hz çentik", dict(family="notch", kind="bandstop", fc=50.0)),
    "vib": ("Titreşim bandı 10–800 Hz", dict(family="butter", kind="bandpass", fc=10.0, fc2=800.0, order=4)),
    "smooth": ("Düzleştirme (Savitzky-Golay 21/3)", dict(family="savgol", numtaps=21, order=3)),
    "despike": ("Dürtü temizleme (Medyan 7)", dict(family="median", numtaps=7)),
}

DESIGN_PARAMS = [P.sel("family", "Süzgeç ailesi", FAMILIES, "butter"), P.sel("kind", "Tür", KINDS, "lowpass"),
                 P.num("fc", "Kesim frekansı (f1)", 100, 0.001, 5e5, "Hz"),
                 P.num("fc2", "Üst kesim (f2, bant türleri)", 300, 0.001, 5e5, "Hz"),
                 P.int("order", "Derece / Q / poly", 4, 1, 12),
                 P.num("ripple", "Bant içi dalgalanma (Rp)", 1.0, 0.01, 6, "dB"),
                 P.num("stop_db", "Durdurma zayıflaması (Rs)", 40, 10, 120, "dB"),
                 P.int("numtaps", "FIR/pencere uzunluğu", 63, 3, 1001),
                 P.num("q", "Çentik Q", 30, 1, 500), P.num("fs", "Örnekleme", 2000, 10, 1e6, "Hz")]

MODULE = {
    "id": 21, "slug": "filters", "name": "Digital Filter Studio", "tr": "Sayısal süzgeç stüdyosu",
    "category": "signal",
    "summary": "IIR/FIR/medyan/SG/adaptif süzgeç tasarımı, frekans-faz-grup gecikmesi-dürtü-basamak yanıtları ve karşılaştırma.",
    "features": ["Moving Average", "FIR Filter", "IIR Filter", "Butterworth", "Chebyshev Type I", "Chebyshev Type II",
                 "Elliptic Filter", "Bessel Filter", "Gaussian Filter", "Median Filter", "Savitzky-Golay",
                 "Low-pass", "High-pass", "Band-pass", "Band-stop", "Notch Filter", "Adaptive Filtering",
                 "Cutoff Frequency", "Passband", "Stopband", "Filter Order", "Ripple", "Attenuation",
                 "Filter Coefficient Calculation", "Frequency Response Plot", "Impulse Response", "Step Response",
                 "Phase Response", "Group Delay", "Zero-phase Filtering", "Real-time Filtering",
                 "Filter Comparison", "Filter Presets"],
    "tools": [
        {"id": "design", "title": "Tasarım · yanıtlar · katsayılar", "params": DESIGN_PARAMS},
        {"id": "apply", "title": "Sinyale uygula (sıfır faz / gerçek zamanlı)",
         "params": [P.source(default="gen:mains"), *D.gen_params(noise=0.1, fs=2000), *DESIGN_PARAMS[:9],
                    P.bool("zero_phase", "Sıfır faz (ileri-geri)", True),
                    P.bool("realtime", "Gerçek zamanlı (parça parça nedensel)", False)]},
        {"id": "compare", "title": "Süzgeç karşılaştırma", "params": [
            P.text("families", "Aileler", "butter,cheby1,cheby2,ellip,bessel"), *DESIGN_PARAMS[1:]]},
        {"id": "adaptive", "title": "Uyarlamalı (NLMS) girişim giderme", "params": [
            P.source(default="gen:sine"), *D.gen_params(freq=7, noise=0.05, fs=2000),
            P.num("f_int", "Girişim frekansı", 50, 1, 900, "Hz"), P.num("a_int", "Girişim genliği", 1.0, 0, 100),
            P.int("taps", "Tap sayısı", 8, 2, 64), P.num("mu", "Adım (μ)", 0.02, 0.001, 1.0)]},
        {"id": "presets", "title": "Hazır süzgeç ayarları", "params": [
            P.source(default="gen:mains"), *D.gen_params(noise=0.1, fs=2000),
            P.sel("preset", "Ayar", [(k, v[0]) for k, v in PRESETS.items()], "notch50")]},
    ],
}


def design(p, fam=None):
    fam = fam or p["family"]; kind = p["kind"]; fs = float(p["fs"]); fc = float(p["fc"]); fc2 = float(p["fc2"])
    n = int(p["order"]); L = int(p["numtaps"]); nyq = fs / 2
    if fam == "notch":
        kind = "bandstop"
    two = kind in ("bandpass", "bandstop") and fam != "notch"
    if two and not 0 < fc < fc2 < nyq:
        raise ValueError(f"0 < f1 < f2 < Nyquist ({nyq:g} Hz) olmalı")
    if not 0 < fc < nyq:
        raise ValueError(f"Kesim frekansı 0 < f < Nyquist ({nyq:g} Hz) olmalı")
    wn = [fc, fc2] if two else fc
    d = {"fam": fam, "kind": kind, "fs": fs, "fc": fc, "fc2": fc2 if two else None, "sos": None, "b": None, "a": None,
         "nonlinear": False, "note": ""}
    if fam in IIR:
        d["sos"] = sps.iirfilter(n, wn, rp=p["ripple"], rs=p["stop_db"], btype=kind, ftype=fam, fs=fs, output="sos")
    elif fam == "fir":
        L = L if kind in ("lowpass", "bandpass") else L | 1
        d["b"] = sps.firwin(L, wn, pass_zero=kind in ("lowpass", "bandstop"), fs=fs, window="hamming"); d["a"] = [1.0]
    elif fam == "notch":
        d["b"], d["a"] = sps.iirnotch(fc, float(p["q"]), fs=fs)
    elif fam == "movavg":
        d["b"] = np.ones(L) / L; d["a"] = [1.0]; d["kind"] = "lowpass"
        d["note"] = "Hareketli ortalama: uzunluk = 'FIR/pencere uzunluğu'; yalnız alçak geçiren."
    elif fam == "gaussian":
        d["b"] = sps.windows.gaussian(L, std=L / 6.0); d["b"] /= d["b"].sum(); d["a"] = [1.0]; d["kind"] = "lowpass"
        d["note"] = "Gaussian çekirdek σ = uzunluk/6."
    elif fam == "savgol":
        L = L | 1; d["b"] = sps.savgol_coeffs(L, min(n, L - 1)); d["a"] = [1.0]; d["kind"] = "lowpass"
        d["note"] = "Savitzky-Golay: pencere = uzunluk, polinom derecesi = Derece."
    elif fam == "median":
        d["nonlinear"] = True; d["win"] = L | 1; d["note"] = "Medyan süzgeç doğrusal değildir; frekans yanıtı tanımsız."
    else:
        raise ValueError(f"Bilinmeyen aile: {fam}")
    return d


def freq_resp(d, f):
    if d["sos"] is not None:
        return sps.sosfreqz(d["sos"], worN=f, fs=d["fs"])[1]
    return sps.freqz(d["b"], d["a"], worN=f, fs=d["fs"])[1]


def tfilt(d, x, zi=None):
    if d["sos"] is not None:
        return sps.sosfilt(d["sos"], x) if zi is None else sps.sosfilt(d["sos"], x, zi=zi)
    return sps.lfilter(d["b"], d["a"], x) if zi is None else sps.lfilter(d["b"], d["a"], x, zi=zi)


def metrics(d, f, h):
    g = 20 * np.log10(np.maximum(np.abs(h), 1e-12))
    k, fc, fc2, nyq = d["kind"], d["fc"], d["fc2"] or d["fc"], d["fs"] / 2
    if d["fam"] == "notch":
        k = "notch"
    pas = {"lowpass": f <= 0.8 * fc, "highpass": f >= 1.25 * fc, "bandpass": (f >= 1.25 * fc) & (f <= 0.8 * fc2),
           "bandstop": (f <= 0.8 * fc) | (f >= 1.25 * fc2), "notch": (f <= 0.5 * fc) | (f >= 1.5 * fc)}[k]
    stp = {"lowpass": f >= 1.5 * fc, "highpass": f <= fc / 1.5, "bandpass": (f <= fc / 1.5) | (f >= 1.5 * fc2),
           "bandstop": (f >= 1.1 * fc) & (f <= 0.9 * fc2), "notch": np.abs(f - fc) <= 0.02 * fc + (f[1] - f[0])}[k]
    ref = g[pas].max() if pas.any() else g.max()
    ripple = float(g[pas].max() - g[pas].min()) if pas.any() else 0.0
    att = float(ref - g[stp].max()) if stp.any() else None
    c3 = None
    if k == "lowpass":
        idx = np.where(g < ref - 3.0103)[0]; c3 = float(f[idx[0]]) if len(idx) else None
    elif k == "highpass":
        idx = np.where(g < ref - 3.0103)[0]; c3 = float(f[idx[-1]]) if len(idx) else None
    return {"ref_db": float(ref), "ripple_db": ripple, "atten_db": att, "fc3": c3}


def group_delay_s(h, f):
    ph = np.unwrap(np.angle(h))
    w = 2 * np.pi * f
    return -np.gradient(ph, w)


def _row_coeffs(d):
    if d["sos"] is not None:
        return R.table("SOS katsayıları (b0 b1 b2 a0 a1 a2)", ["Bölüm", "b0", "b1", "b2", "a0", "a1", "a2"],
                       [[i + 1, *[float(v) for v in s]] for i, s in enumerate(d["sos"])])
    if d["b"] is not None:
        b = np.asarray(d["b"]); a = np.asarray(d["a"])
        rows = [["b", i, float(v)] for i, v in enumerate(b[:60])] + [["a", i, float(v)] for i, v in enumerate(a[:60])]
        return R.table("Katsayılar (b = pay, a = payda)", ["Dizi", "İndeks", "Değer"], rows)
    return None


def run(tool, p, ctx):
    if tool == "design":
        d = design(p)
        if d["nonlinear"]:
            raise ValueError("Medyan süzgeç için frekans yanıtı yoktur; 'Sinyale uygula' aracını kullanın.")
        fs = d["fs"]; f = np.linspace(0, fs / 2, 600)[1:]
        h = freq_resp(d, f); m = metrics(d, f, h)
        gd = group_delay_s(h, f)
        n_t = int(min(512, max(64, fs * 0.15)))
        imp = np.zeros(n_t); imp[0] = 1
        ir = tfilt(d, imp); st = tfilt(d, np.ones(n_t)); tt = np.arange(n_t) / fs
        stable = bool(np.all(np.abs(np.roots(np.poly1d(d["a"]).coeffs)) < 1)) if d["sos"] is None else \
            bool(all(np.all(np.abs(np.roots(s[3:])) < 1) for s in d["sos"]))
        order = len(d["sos"]) * 2 if d["sos"] is not None else len(d["b"]) - 1
        kp = [R.kpi("Derece / uzunluk", order), R.kpi("Ölçülen −3 dB frekansı", m["fc3"], "Hz"),
              R.kpi("Bant içi dalgalanma", m["ripple_db"], "dB"), R.kpi("Durdurma zayıflaması", m["atten_db"], "dB"),
              R.kpi("Kararlı", "evet" if stable else "HAYIR", "", "ok" if stable else "alarm"),
              R.kpi("Grup gecikmesi (≈DC)", float(gd[0] * 1000), "ms")]
        return R.result(
            kpis=kp,
            charts=[R.line("Genlik yanıtı", f, {"dB": 20 * np.log10(np.maximum(np.abs(h), 1e-12))}, "Hz", "dB"),
                    R.line("Faz yanıtı", f, {"derece": np.degrees(np.unwrap(np.angle(h)))}, "Hz", "°"),
                    R.line("Grup gecikmesi", f, {"ms": gd * 1000}, "Hz", "ms"),
                    R.line("Dürtü yanıtı", tt, {"h[n]": ir}, "s", "", kind="line"),
                    R.line("Basamak yanıtı", tt, {"s[n]": st}, "s", "")],
            tables=[t for t in [_row_coeffs(d)] if t], notes=[d["note"]] if d["note"] else [], simulated=True)
    if tool == "apply" or tool == "presets":
        if tool == "presets":
            lab, ov = PRESETS[p["preset"]]
            q = {**{x["name"]: x["default"] for x in DESIGN_PARAMS}, **ov, "fs": p["fs"]}
            if q["fc"] is None:
                q["fc"] = 0.4 * p["fs"]
            q["fc2"] = min(q["fc2"], 0.45 * p["fs"]) if ov.get("fc2") else q["fc2"]
            q["zero_phase"] = True; q["realtime"] = False; p = {**p, **q}
        s = ctx.signal(p); x, fs = s["v"], s["fs"]
        d = design({**p, "fs": fs})
        if d["nonlinear"]:
            y = sps.medfilt(x, d["win"])
        elif p["realtime"]:
            ch = 128; zi = None; out = []
            zi = np.zeros((d["sos"].shape[0], 2)) if d["sos"] is not None else np.zeros(max(len(d["b"]), len(d["a"])) - 1)
            for i in range(0, len(x), ch):
                c, zi = tfilt(d, x[i:i + ch], zi); out.append(c)
            y = np.concatenate(out)
        elif p["zero_phase"]:
            y = sps.sosfiltfilt(d["sos"], x) if d["sos"] is not None else sps.filtfilt(d["b"], d["a"], x)
        else:
            y = tfilt(d, x)
        nr = D.rms(x - y)
        kp = [R.kpi("Giriş RMS", D.rms(x), s["unit"]), R.kpi("Çıkış RMS", D.rms(y), s["unit"]),
              R.kpi("Giriş−çıkış RMS", nr, s["unit"]),
              R.kpi("Mod", "medyan" if d["nonlinear"] else "gerçek zamanlı" if p["realtime"] else
                    "sıfır faz" if p["zero_phase"] else "nedensel")]
        if p["realtime"] and not d["nonlinear"]:
            kp.append(R.kpi("Gerçek zamanlı ≡ tek seferlik hata", float(np.max(np.abs(y - tfilt(d, x)))), "", "ok"))
        charts = [R.line("Süzgeç girişi / çıkışı", s["t"], {"giriş": x, "çıkış": y}, "Zaman (s)", s["unit"])]
        if not d["nonlinear"]:
            f = np.linspace(0, fs / 2, 400)[1:]
            charts.append(R.line("Genlik yanıtı", f, {"dB": 20 * np.log10(np.maximum(np.abs(freq_resp(d, f)), 1e-12))}, "Hz", "dB"))
        return R.result(kpis=kp, charts=charts, notes=([PRESETS[p["preset"]][0]] if tool == "presets" else []) +
                        ([d["note"]] if d["note"] else []), simulated=s["simulated"])
    if tool == "compare":
        fams = [x.strip() for x in str(p["families"]).split(",") if x.strip() and x.strip() != "median"]
        if not fams:
            raise ValueError("En az bir ailesi gerekli")
        fs = float(p["fs"]); f = np.linspace(0, fs / 2, 600)[1:]
        mag, gd, rows = {}, {}, []
        nt = int(min(512, fs * 0.2))
        for fm in fams:
            d = design(p, fm)
            h = freq_resp(d, f); mt = metrics(d, f, h)
            g = group_delay_s(h, f); st = tfilt(d, np.ones(nt))
            mag[fm] = 20 * np.log10(np.maximum(np.abs(h), 1e-12)); gd[fm] = g * 1000
            os = float((st.max() / st[-1] - 1) * 100) if abs(st[-1]) > 1e-6 else None
            rows.append([fm, mt["fc3"], mt["ripple_db"], mt["atten_db"], float(g[0] * 1000), os])
        return R.result(
            kpis=[R.kpi("Karşılaştırılan süzgeç", len(rows))],
            charts=[R.line("Genlik yanıtları", f, mag, "Hz", "dB"), R.line("Grup gecikmeleri", f, gd, "Hz", "ms")],
            tables=[R.table("Karşılaştırma", ["Aile", "−3 dB (Hz)", "Bant içi dalg. (dB)", "Zayıflama (dB)",
                                              "Grup gec. DC (ms)", "Basamak aşımı (%)"], rows)],
            notes=["Aynı derece/kesim için: Bessel en düz grup gecikmesi, Eliptik en dik geçiş."], simulated=True)
    if tool == "adaptive":
        s = ctx.signal(p); x, fs = s["v"], s["fs"]
        t = s["t"]
        if p["f_int"] >= fs / 2:
            raise ValueError("Girişim frekansı Nyquist'in altında olmalı")
        interf = p["a_int"] * np.sin(2 * np.pi * p["f_int"] * t + 0.7)
        d_in = x + interf; ref = np.sin(2 * np.pi * p["f_int"] * t)
        M = int(p["taps"]); w = np.zeros(M); e = np.zeros(len(x)); mu = float(p["mu"])
        for n in range(len(x)):
            u = ref[max(0, n - M + 1):n + 1][::-1]
            u = np.pad(u, (0, M - len(u)))
            e[n] = d_in[n] - w @ u
            w += mu * e[n] * u / (1e-9 + u @ u)
        h2 = len(x) // 2
        before, after = D.rms(d_in[h2:] - x[h2:]), D.rms(e[h2:] - x[h2:])
        return R.result(kpis=[R.kpi("Girişim RMS (önce)", before, s["unit"]), R.kpi("Kalıntı RMS (sonra)", after, s["unit"]),
                              R.kpi("Bastırma", float(20 * np.log10(before / max(after, 1e-12))), "dB")],
                        charts=[R.line("Uyarlamalı süzgeç", t, {"girişimli": d_in, "temizlenmiş": e, "gerçek": x},
                                       "Zaman (s)", s["unit"])],
                        notes=["NLMS: referans = girişim frekansında sinüs; gecikme hattı M tap."], simulated=True)
    raise KeyError(tool)
