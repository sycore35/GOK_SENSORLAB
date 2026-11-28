"""31 — Vibration Analysis Studio (ISO 10816/20816 şiddet bölgeleri, frekans alanında entegrasyon)."""
import numpy as np
from scipy import stats as st

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D
from backend.suite.modules.m22_fft import amp_spectrum

G = 9.80665
CLASSES = {  # sınıf: (A/B, B/C, C/D) hız RMS sınırları mm/s (ISO 10816-1 / 20816-1 tipik tablo)
    "I": (0.71, 1.8, 4.5), "II": (1.12, 2.8, 7.1), "III": (1.8, 4.5, 11.2), "IV": (2.8, 7.1, 18.0)}
CLS = P.sel("cls", "Makine sınıfı (ISO 10816)", [("I", "I – küçük (≤15 kW)"), ("II", "II – orta (15–75 kW)"),
                                                 ("III", "III – büyük, rijit zemin"), ("IV", "IV – büyük, esnek zemin")], "II")
ACC = [P.sel("unit_in", "İvme birimi", [("m/s2", "m/s²"), ("g", "g")], "m/s2"), P.num("f_lo", "Alt sınır", 10, 0.5, 5000, "Hz"),
       P.num("f_hi", "Üst sınır", 1000, 10, 20000, "Hz")]

MODULE = {
    "id": 31, "slug": "vibration", "name": "Vibration Analysis Studio", "tr": "Titreşim analiz stüdyosu", "category": "engineering",
    "summary": "İvme→hız→yer değiştirme (frekans alanında), toplam titreşim, ISO 10816 şiddet bölgesi, zarf analizi ve alarm limitleri.",
    "features": ["Acceleration Analysis", "Velocity Analysis", "Displacement Analysis", "Overall Vibration RMS", "Peak Acceleration",
                 "Peak Velocity", "Peak Displacement", "Vibration Spectrum", "Vibration Trend", "Frequency Band Analysis",
                 "Vibration Severity", "Crest Factor", "Envelope Analysis", "Vibration Alarm Limits", "Multi-axis Vibration",
                 "Vibration History", "Vibration Report"],
    "tools": [
        {"id": "overall", "title": "Toplam titreşim · şiddet · alarm · rapor", "params": [
            P.source(default="gen:rotating"), *D.gen_params(amp=3, noise=0.05, fs=5000, duration=2), *ACC, CLS,
            P.num("warn", "Uyarı limiti (hız RMS)", 4.5, 0.01, 100, "mm/s"), P.num("alarm", "Alarm limiti (hız RMS)", 7.1, 0.01, 100, "mm/s")]},
        {"id": "spectrum", "title": "Titreşim spektrumu · bant analizi", "params": [
            P.source(default="gen:rotating"), *D.gen_params(amp=3, noise=0.05, fs=5000, duration=2), *ACC,
            P.sel("qty", "Büyüklük", [("acc", "İvme"), ("vel", "Hız"), ("disp", "Yer değiştirme")], "vel"),
            P.text("bands", "Bantlar (Hz)", "10-100,100-500,500-1000")]},
        {"id": "envelope", "title": "Zarf analizi (yüksek frekans demodülasyonu)", "params": [
            P.source(default="gen:bearing"), *D.gen_params(amp=1, noise=0.05, fs=5000, duration=2),
            P.num("b_lo", "Bant alt", 800, 10, 20000, "Hz"), P.num("b_hi", "Bant üst", 2200, 20, 20000, "Hz"), P.num("f_max", "Zarf spektrumu üst", 400, 20, 5000, "Hz")]},
        {"id": "axes", "title": "Çok eksenli titreşim", "params": [
            P.source("source", "X", "gen:rotating"), P.source("source2", "Y", "gen:sine"), P.source("source3", "Z", "gen:multitone"),
            *D.gen_params(amp=3, noise=0.05, fs=5000, duration=2), *ACC, CLS]},
        {"id": "history", "title": "Titreşim geçmişi (kayıt/trend)", "mutates": True, "params": [
            P.sel("action", "İşlem", [("list", "Listele"), ("add", "Ölçüm ekle"), ("clear", "Temizle")], "list"),
            P.text("machine", "Makine", "Pompa-1"), P.source(default="gen:rotating"), *D.gen_params(amp=3, noise=0.05, fs=5000, duration=2), *ACC, CLS]},
    ],
}


def quantities(s, p):
    a = np.asarray(s["v"], float) * (G if p["unit_in"] == "g" else 1.0)
    fs = s["fs"]; hi = min(p["f_hi"], fs / 2 * 0.98)
    v = D.integrate_fd(a, fs, p["f_lo"], hi, 1) * 1000   # mm/s
    d = D.integrate_fd(a, fs, p["f_lo"], hi, 2) * 1e6    # µm
    a = D.integrate_fd(a, fs, p["f_lo"], hi, 0) if False else a
    return a, v, d


def zone(vrms, cls):
    b = CLASSES[cls]
    return "A" if vrms < b[0] else "B" if vrms < b[1] else "C" if vrms < b[2] else "D"


ZST = {"A": "ok", "B": "ok", "C": "warn", "D": "alarm"}


def run(tool, p, ctx):
    if tool == "history":
        st_ = ctx.store("vib_history")
        if p["action"] == "add":
            s = ctx.signal(p); a, v, d = quantities(s, p)
            st_.add({"machine": p["machine"], "vel_rms": D.rms(v), "acc_rms": D.rms(a), "zone": zone(D.rms(v), p["cls"]), "cls": p["cls"]})
        elif p["action"] == "clear":
            for r in st_.all():
                st_.delete(r["id"])
        rows = [r for r in st_.all() if r["machine"] == p["machine"]] if p["action"] != "list" else st_.all()
        ch = [R.line("Hız RMS geçmişi", list(range(1, len(rows) + 1)), {"mm/s": [r["vel_rms"] for r in rows]}, "ölçüm #", "mm/s")] if rows else []
        return R.result(kpis=[R.kpi("Kayıt", len(rows))], charts=ch,
                        tables=[R.table("Titreşim geçmişi", ["Zaman", "Makine", "Hız RMS (mm/s)", "İvme RMS (m/s²)", "Bölge"],
                                        [[r["created"], r["machine"], r["vel_rms"], r["acc_rms"], r["zone"]] for r in rows])],
                        notes=[] if rows else ["Geçmiş boş; 'Ölçüm ekle'."])
    if tool == "axes":
        S = [ctx.signal(p, k) for k in ("source", "source2", "source3")]; rows, vr = [], []
        for nm, s in zip("XYZ", S):
            a, v, d = quantities(s, p); r = D.rms(v); vr.append(r)
            rows.append([nm, D.rms(a), r, D.rms(d), float(np.max(np.abs(a))), zone(r, p["cls"])])
        res = float(np.sqrt(np.sum(np.square(vr))))
        return R.result(kpis=[R.kpi(f"Hız RMS {r[0]}", r[2], "mm/s", ZST[r[5]]) for r in rows] + [R.kpi("Bileşke hız RMS", res, "mm/s", ZST[zone(max(vr), p["cls"])]),
                                                                                              R.kpi("En kötü eksen", rows[int(np.argmax(vr))][0])],
                        charts=[R.bar("Eksen hız RMS", ["X", "Y", "Z"], vr, "Eksen", "mm/s")],
                        tables=[R.table("Eksen özeti", ["Eksen", "İvme RMS (m/s²)", "Hız RMS (mm/s)", "Yer değ. RMS (µm)", "İvme tepe (m/s²)", "Bölge"], rows)],
                        simulated=any(s["simulated"] for s in S))
    s = ctx.signal(p); fs = s["fs"]; sim = s["simulated"]
    if tool == "envelope":
        hi = min(p["b_hi"], fs / 2 * 0.98)
        xb = D.bandpass(s["v"], fs, p["b_lo"], hi); e = D.envelope(xb); f, a, _ = amp_spectrum(e, fs, "hann")
        m = (f > 1) & (f <= p["f_max"]); fm, am = f[m], a[m]
        from scipy.signal import find_peaks
        idx, _ = find_peaks(am, height=am.max() * 0.2, distance=3); idx = idx[np.argsort(am[idx])[::-1][:8]]
        return R.result(kpis=[R.kpi("Zarf RMS", D.rms(e - e.mean())), R.kpi("Zarf basıklığı", float(st.kurtosis(xb, fisher=False))),
                              R.kpi("Zarf spektrumu tepe frekansı", float(fm[idx[0]]) if len(idx) else None, "Hz"),
                              R.kpi("Bant tepe faktörü", float(np.max(np.abs(xb)) / D.rms(xb)))],
                        charts=[R.line("Zarf spektrumu", fm, {"genlik": am}, "Hz", s["unit"]), R.line("Zarf (zaman)", s["t"], {"zarf": e}, "Zaman (s)", s["unit"])],
                        tables=[R.table("Zarf spektrumu tepeleri", ["Frekans (Hz)", "Genlik"], [[float(fm[i]), float(am[i])] for i in idx])],
                        notes=[f"Band-geçiren {p['b_lo']:g}–{hi:g} Hz → Hilbert zarfı → FFT."], simulated=sim)
    a, v, d = quantities(s, p); rv = D.rms(v)
    if tool == "spectrum":
        q = {"acc": a, "vel": v, "disp": d}[p["qty"]]; unit = {"acc": "m/s²", "vel": "mm/s", "disp": "µm"}[p["qty"]]
        f, am, _ = amp_spectrum(q, fs, "hann")
        rows = []
        for lo, hi in D.parse_bands(p["bands"]):
            rows.append([f"{lo:g}-{hi:g}", D.band_rms(q, fs, lo, hi)])
        pk = int(np.argmax(am[1:])) + 1
        return R.result(kpis=[R.kpi("Baskın frekans", float(f[pk]), "Hz"), R.kpi("Baskın genlik (tepe)", float(am[pk]), unit)],
                        charts=[R.line(f"{p['qty']} spektrumu", f, {unit: am}, "Hz", unit, logy=False),
                                R.bar("Bant RMS", [r[0] for r in rows], [r[1] for r in rows], "Hz", unit)],
                        tables=[R.table("Frekans bandı analizi", ["Bant (Hz)", f"RMS ({unit})"], rows)], simulated=sim)
    # overall
    w = max(int(0.1 * fs), 16); nw = len(v) // w
    tr = [D.rms(v[i * w:(i + 1) * w]) for i in range(nw)]; z = zone(rv, p["cls"])
    stt = "alarm" if rv >= p["alarm"] else "warn" if rv >= p["warn"] else "ok"
    b = CLASSES[p["cls"]]
    rows = [["İvme RMS", D.rms(a), "m/s²"], ["İvme RMS", D.rms(a) / G, "g"], ["Tepe ivme", float(np.max(np.abs(a))), "m/s²"],
            ["Hız RMS", rv, "mm/s"], ["Tepe hız", float(np.max(np.abs(v))), "mm/s"], ["Yer değ. RMS", D.rms(d), "µm"],
            ["Tepe yer değ. (maks |x|)", float(np.max(np.abs(d))), "µm"], ["Tepeden tepeye yer değ.", float(np.ptp(d)), "µm"],
            ["Tepe faktörü (ivme)", float(np.max(np.abs(a)) / D.rms(a)), ""],
            [f"Sınıf {p['cls']} sınırları A/B, B/C, C/D", f"{b[0]} / {b[1]} / {b[2]}", "mm/s"], ["Bölge", z, ""]]
    return R.result(
        kpis=[R.kpi("Toplam hız RMS", rv, "mm/s", stt), R.kpi("Şiddet bölgesi", z, "", ZST[z]), R.kpi("İvme RMS", D.rms(a), "m/s²"),
              R.kpi("Tepe ivme", float(np.max(np.abs(a))), "m/s²"), R.kpi("Tepe hız", float(np.max(np.abs(v))), "mm/s"),
              R.kpi("Tepe yer değiştirme", float(np.max(np.abs(d))), "µm"), R.kpi("Tepe faktörü", float(np.max(np.abs(a)) / D.rms(a)))],
        charts=[R.line("İvme · hız · yer değiştirme", s["t"], {"ivme (m/s²)": a, "hız (mm/s)": v, "yer değ. (µm)": d}, "Zaman (s)", ""),
                R.line("Hız RMS eğilimi (0.1 s pencere)", np.arange(nw) * w / fs, {"mm/s": tr, "uyarı": [p["warn"]] * nw, "alarm": [p["alarm"]] * nw}, "Zaman (s)", "mm/s")],
        tables=[R.table("Titreşim raporu", ["Büyüklük", "Değer", "Birim"], rows)],
        notes=[f"Entegrasyon frekans alanında ({p['f_lo']:g}–{min(p['f_hi'], fs / 2):g} Hz bandı). Bölge sınırları ISO 10816-1/20816-1 tipik sınıf tablosu; makineye özel standartla doğrulayın."],
        simulated=sim)
