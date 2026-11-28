"""39 — Electrical & Power Quality Analyzer."""
import numpy as np

from backend.suite.contract import P, R


def _g(freq=50.0, fs=10000.0, dur=0.2):
    return [P.num("freq", "Şebeke frekansı", freq, 1, 1000, "Hz"), P.num("fs", "Örnekleme", fs, 1000, 1e6, "Hz"),
            P.num("duration", "Süre", dur, 0.05, 5, "s")]


MODULE = {
    "id": 39, "slug": "power", "name": "Electrical & Power Quality Analyzer", "tr": "Elektriksel ölçüm analizörü",
    "category": "engineering",
    "summary": "V/I kanallarından RMS, güç, PF, enerji; 3 faz, harmonik/THD/TDD ve IEC 61000-4-30 sag/swell olayları.",
    "features": ["AC Voltage", "DC Voltage", "AC Current", "DC Current", "Voltage RMS", "Current RMS", "Frequency",
                 "Phase Angle", "Active Power", "Reactive Power", "Apparent Power", "Power Factor",
                 "Energy Measurement", "Efficiency", "Three-Phase Analysis", "Phase Imbalance", "Harmonic Analysis",
                 "THD", "TDD", "Interharmonics", "Voltage Sag", "Voltage Swell", "Voltage Transient",
                 "Frequency Deviation", "plan:Flicker", "Power Quality Events", "Harmonic Spectrum",
                 "Phasor Diagram", "Power Vector Diagram"],
    "tools": [
        {"id": "measure", "title": "Tek faz ölçüm (V kanalı + I kanalı)",
         "params": [P.source(default="gen:sine"), P.source("source2", "Akım kaynağı", "gen:sine"), *P.gen(),
                    P.num("v_scale", "V ölçek (V/birim)", 311, 0, 1e6), P.num("i_scale", "I ölçek (A/birim)", 10, 0, 1e6),
                    P.num("lag_deg", "Akım gecikmesi (sentetik)", 30, -180, 180, "°"),
                    P.num("p_out", "Çıkış gücü (verim için)", 1500, 0, 1e9, "W")]},
        {"id": "threephase", "title": "Üç faz analizi · dengesizlik · fazör ve güç vektörü",
         "params": [P.num("vrms", "Faz gerilimi", 230, 1, 1e5, "V"), P.num("irms", "Faz akımı", 10, 0, 1e5, "A"),
                    P.num("phi", "Faz açısı φ", 30, -90, 90, "°"), P.num("imb", "B fazı gerilim düşüşü", 5, 0, 50, "%"),
                    *_g()]},
        {"id": "harmonics", "title": "Harmonik · THD · TDD · ara harmonik",
         "params": [P.num("v_pct", "V 3/5/7. harmonik", 3, 0, 50, "%"), P.num("i_pct", "I 3/5/7. harmonik", 25, 0, 100, "%"),
                    P.num("interh_pct", "Ara harmonik (75 Hz)", 1, 0, 20, "%"),
                    P.num("i_load", "Talep akımı I_L", 10, 0.1, 1e5, "A"), *_g()]},
        {"id": "events", "title": "Sag / swell / geçici gerilim / frekans sapması",
         "params": [P.num("un", "Nominal gerilim", 230, 1, 1e5, "V"), P.num("sag", "Sag derinliği", 40, 0, 100, "%"),
                    P.num("swell", "Swell yüksekliği", 15, 0, 50, "%"), P.num("spike", "Geçici tepe (Vpk)", 400, 0, 1e5, "V"),
                    P.num("f_actual", "Gerçek frekans", 50.2, 40, 70, "Hz"),
                    *[x for x in _g(50.0, 10000.0, 1.0) if x["name"] != "freq"]]},
    ],
}


def _phasor(x, w, t):
    return (2 / len(x)) * np.sum(x * np.exp(-1j * w * t)) * 1j  # sin tabanlı: tepe karmaşık genlik


def _freq_fft(v, fs):
    a = np.abs(np.fft.rfft((v - v.mean()) * np.hanning(len(v))))
    k = int(np.argmax(a[1:]) + 1)
    if 1 <= k < len(a) - 1:
        l, c, r = np.log(a[k - 1] + 1e-30), np.log(a[k] + 1e-30), np.log(a[k + 1] + 1e-30)
        k = k + 0.5 * (l - r) / (l - 2 * c + r)
    return float(k * fs / len(v))


def _three(vrms, irms, f, phi, imb, fs, dur):
    n = int(round(max(1, round(f * dur)) * fs / f)); t = np.arange(n) / fs; w = 2 * np.pi * f
    sh = np.array([0, -120, 120]) * np.pi / 180
    g = np.array([1, 1 - imb / 100, 1.0])
    v = np.array([np.sqrt(2) * vrms * g[k] * np.sin(w * t + sh[k]) for k in range(3)])
    i = np.array([np.sqrt(2) * irms * np.sin(w * t + sh[k] - np.radians(phi)) for k in range(3)])
    return t, w, v, i


def _hc_rms(v, N):
    h = N // 2
    return np.array([np.sqrt(np.mean(v[k:k + N] ** 2)) for k in range(0, len(v) - N + 1, h)]), h


def _group(mask):
    out, s = [], None
    for k, m in enumerate(list(mask) + [False]):
        if m and s is None:
            s = k
        if not m and s is not None:
            out.append((s, k - 1)); s = None
    return out


def run(tool, p, ctx):
    if tool == "measure":
        s = ctx.signal(p); s2 = ctx.signal(p, "source2"); fs = s["fs"]
        n = min(len(s["v"]), len(s2["v"]))
        v = np.asarray(s["v"][:n]) * float(p["v_scale"]); i = np.asarray(s2["v"][:n]) * float(p["i_scale"])
        f0 = _freq_fft(v, fs)
        if str(p["source2"]).startswith("gen:") and float(p["lag_deg"]):
            tau = float(p["lag_deg"]) / 360 / f0
            i = np.fft.irfft(np.fft.rfft(i) * np.exp(-2j * np.pi * np.fft.rfftfreq(n, 1 / fs) * tau), n)
        win = np.hanning(n); k = int(round(f0 * n / fs))
        V = np.fft.rfft((v - v.mean()) * win)[k]; I = np.fft.rfft((i - i.mean()) * win)[k]
        phase = float(np.degrees(np.angle(V * np.conj(I))))
        vr = float(np.sqrt(np.mean((v - v.mean()) ** 2))); ir = float(np.sqrt(np.mean((i - i.mean()) ** 2)))
        pw = float(np.mean(v * i)); S = float(np.sqrt(np.mean(v ** 2) * np.mean(i ** 2))); Q = float(np.sqrt(max(S ** 2 - pw ** 2, 0)))
        dur = n / fs; eff = float(p["p_out"]) / pw * 100 if pw > 0 else None
        return R.result(
            kpis=[R.kpi("V AC RMS", vr, "V"), R.kpi("V DC", float(v.mean()), "V"), R.kpi("I AC RMS", ir, "A"),
                  R.kpi("I DC", float(i.mean()), "A"), R.kpi("Frekans", f0, "Hz"), R.kpi("Faz açısı", phase, "°"),
                  R.kpi("Aktif güç P", pw, "W"), R.kpi("Reaktif güç Q", Q, "var"), R.kpi("Görünür güç S", S, "VA"),
                  R.kpi("Güç faktörü", pw / S if S else None), R.kpi("Enerji", pw * dur / 3600, "Wh"),
                  R.kpi("Verim", eff, "%")],
            charts=[R.line("V ve I dalga biçimi", s["t"][:n][:int(fs / f0 * 3)],
                           {"V (V)": v[:int(fs / f0 * 3)], "I (A)": i[:int(fs / f0 * 3)]}, "s", "")],
            notes=["Q = √(S²−P²) (işaretsiz); faz açısı + = akım geride."], simulated=s["simulated"] or s2["simulated"])
    if tool == "threephase":
        f = float(p["freq"]); t, w, v, i = _three(float(p["vrms"]), float(p["irms"]), f, float(p["phi"]), float(p["imb"]),
                                                  float(p["fs"]), float(p["duration"]))
        names = "ABC"
        Pk = [float(np.mean(v[k] * i[k])) for k in range(3)]
        Sk = [float(np.sqrt(np.mean(v[k] ** 2) * np.mean(i[k] ** 2))) for k in range(3)]
        Qk = [float(np.sqrt(max(Sk[k] ** 2 - Pk[k] ** 2, 0))) for k in range(3)]
        Vp = np.array([_phasor(v[k], w, t) / np.sqrt(2) for k in range(3)]); Ip = np.array([_phasor(i[k], w, t) / np.sqrt(2) for k in range(3)])
        a = np.exp(2j * np.pi / 3)
        V1 = abs(Vp[0] + a * Vp[1] + a * a * Vp[2]) / 3; V2 = abs(Vp[0] + a * a * Vp[1] + a * Vp[2]) / 3
        imbal = float(V2 / V1 * 100); Pt, Qt, St = sum(Pk), sum(Qk), sum(Sk)
        pol = lambda z: ([0, z[0].real, 0, z[1].real, 0, z[2].real], [0, z[0].imag, 0, z[1].imag, 0, z[2].imag])
        xv, yv = pol(Vp); xi, yi = pol(Ip)
        return R.result(
            kpis=[R.kpi("P toplam", Pt, "W"), R.kpi("Q toplam", Qt, "var"), R.kpi("S toplam", St, "VA"),
                  R.kpi("Güç faktörü", Pt / St if St else None),
                  R.kpi("Gerilim dengesizliği (V2/V1)", imbal, "%", "ok" if imbal < 2 else "warn"),
                  R.kpi("V1 (pozitif)", float(V1), "V"), R.kpi("V2 (negatif)", float(V2), "V")],
            charts=[R.line("Gerilim fazörleri (Re/Im)", xv, {"V": yv}, "Re (V)", "Im (V)"),
                    R.line("Akım fazörleri (Re/Im)", xi, {"I": yi}, "Re (A)", "Im (A)"),
                    R.line("Güç vektörü (P–Q)", [0, Pt], {"S": [0, Qt]}, "P (W)", "Q (var)")],
            tables=[R.table("Faz bazlı", ["Faz", "Vrms", "Irms", "P (W)", "Q (var)", "S (VA)"],
                            [[names[k], float(abs(Vp[k])), float(abs(Ip[k])), Pk[k], Qk[k], Sk[k]] for k in range(3)])],
            notes=["Dengesizlik simetrik bileşenlerden (Fortescue)."], simulated=True)
    if tool == "harmonics":
        f = float(p["freq"]); fs = float(p["fs"]); n = int(round(max(1, round(f * float(p["duration"]))) * fs / f))
        t = np.arange(n) / fs; w = 2 * np.pi * f
        def build(A, pct):
            x = A * np.sin(w * t)
            for h in (3, 5, 7):
                x += A * pct / 100 * np.sin(h * w * t)
            return x + A * float(p["interh_pct"]) / 100 * np.sin(2 * np.pi * 1.5 * f * t)
        out = {}
        for nm, A in (("V", 230 * np.sqrt(2)), ("I", float(p["i_load"]) * np.sqrt(2))):
            x = build(A, float(p["v_pct"] if nm == "V" else p["i_pct"]))
            a = 2 * np.abs(np.fft.rfft(x)) / n; fr = np.fft.rfftfreq(n, 1 / fs)
            kf = int(round(f * n / fs)); hs = [a[kf * h] for h in range(1, min(26, len(a) // kf))]
            out[nm] = (fr, a, hs, kf)
        fr, a, hs, kf = out["I"]; fv, av, hv, _ = out["V"]
        thd_i = float(np.sqrt(sum(h * h for h in hs[1:])) / hs[0] * 100); thd_v = float(np.sqrt(sum(h * h for h in hv[1:])) / hv[0] * 100)
        tdd = float(np.sqrt(sum(h * h for h in hs[1:])) / (float(p["i_load"]) * np.sqrt(2)) * 100)
        ih = [float(np.sqrt(np.sum(a[k * kf + 1:(k + 1) * kf] ** 2))) for k in range(1, 5) if (k + 1) * kf < len(a)]
        m = fr <= 25 * f
        return R.result(
            kpis=[R.kpi("THD V", thd_v, "%", "ok" if thd_v < 8 else "warn"), R.kpi("THD I", thd_i, "%"),
                  R.kpi("TDD", tdd, "%"), R.kpi("Ara harmonik grup (1–2)", ih[0] / hs[0] * 100 if ih else None, "% I1")],
            charts=[R.line("Akım harmonik spektrumu", fr[m], {"I (A tepe)": a[m]}, "Hz", "A", kind="bar" if False else "line"),
                    R.bar("Harmonik genlikleri (I)", [f"H{h}" for h in range(1, len(hs) + 1)], hs, "", "A")],
            tables=[R.table("Harmonikler", ["n", "Hz", "I (A)", "V (V)"],
                            [[h, f * h, float(hs[h - 1]), float(hv[h - 1])] for h in range(1, len(hs) + 1)])],
            notes=["THD = √ΣIh²/I1 (h=2..25); TDD = aynı pay / I_L (talep akımı)."], simulated=True)
    if tool == "events":
        fs = float(p["fs"]); f = float(p["f_actual"]); nom = 50.0 if abs(f - 50) < abs(f - 60) else 60.0
        n = int(fs * float(p["duration"])); t = np.arange(n) / fs; Un = float(p["un"])
        v = np.sqrt(2) * Un * np.sin(2 * np.pi * f * t)
        gain = np.ones(n)
        gain[(t >= .3) & (t < .5)] = 1 - float(p["sag"]) / 100
        gain[(t >= .7) & (t < .8)] = 1 + float(p["swell"]) / 100
        k = np.ones(11) / 11; gain = np.convolve(np.pad(gain, 5, mode="edge"), k, "valid")
        v = v * gain
        sp = int(.9 * fs)
        if float(p["spike"]) > 0 and sp + 3 < n:
            v[sp:sp + 3] += float(p["spike"])
        N = int(round(fs / nom)); rms, h = _hc_rms(v, N); th = (np.arange(len(rms)) * h) / fs
        pu = rms / Un; events = []
        for typ, mask in (("Kesinti", pu < 0.1), ("Sag", (pu >= 0.1) & (pu < 0.9)), ("Swell", pu > 1.1)):
            for a0, a1 in _group(mask):
                events.append([typ, float(th[a0]), float((a1 - a0 + 1) * h / fs), float((pu[a0:a1 + 1].min() if typ != "Swell" else pu[a0:a1 + 1].max()) * 100)])
        d2 = np.abs(np.diff(v, 2)); fl = d2 > 0.8 * np.sqrt(2) * Un; tr = _group(np.convolve(fl, np.ones(21), 'same') > 0)
        for a0, a1 in tr:
            events.append(["Geçici", float(t[a0 + 1]), float((a1 - a0 + 1) / fs), float(d2[a0:a1 + 1].max())])
        events.sort(key=lambda e: e[1])
        fm = _freq_fft(v[:int(fs * 0.25)], fs)
        return R.result(
            kpis=[R.kpi("Sag sayısı", sum(e[0] == "Sag" for e in events)), R.kpi("Swell sayısı", sum(e[0] == "Swell" for e in events)),
                  R.kpi("Geçici sayısı", sum(e[0] == "Geçici" for e in events)),
                  R.kpi("Frekans sapması", fm - nom, "Hz", "ok" if abs(fm - nom) < 0.5 else "warn"),
                  R.kpi("En düşük Urms(½)", float(rms.min() / Un * 100), "% Un")],
            charts=[R.line("Urms(½ periyot) / Un", th, {"%": pu * 100}, "s", "% Un", kind="step")],
            tables=[R.table("Güç kalitesi olayları", ["Tür", "Başlangıç (s)", "Süre (s)", "Değer (% Un | V)"], events)],
            notes=["Eşikler IEC 61000-4-30: sag <%90, swell >%110, kesinti <%10; Urms(½) yarım periyot adımıyla.",
                   "Sentetik olay enjeksiyonu; flicker (IEC 61000-4-15) uygulanmadı."], simulated=True)
    raise KeyError(tool)
