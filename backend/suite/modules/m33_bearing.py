"""33 — Bearing & Gearbox Diagnostics."""
import numpy as np
from scipy import stats as st

from backend.suite import signals
from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D
from backend.suite.modules.m22_fft import amp_spectrum

GEO = [P.int("nb", "Bilye/makara sayısı", 9, 3, 60), P.num("d", "Bilye çapı", 7.94, 0.5, 200, "mm"),
       P.num("pitch", "Hatve çapı", 39.04, 5, 1000, "mm"), P.num("angle", "Temas açısı", 0, 0, 60, "°"),
       P.num("rpm", "Mil devri", 1500, 30, 60000, "rpm")]
BAND = [P.num("b_lo", "Zarf bandı alt", 800, 10, 20000, "Hz"), P.num("b_hi", "Zarf bandı üst", 2200, 20, 20000, "Hz")]

MODULE = {
    "id": 33, "slug": "bearing", "name": "Bearing & Gearbox Diagnostics", "tr": "Rulman ve dişli kutusu teşhisi",
    "category": "engineering",
    "summary": "Rulman arıza frekansları, zarf analizi ve sınıflandırma, dişli GMF/yan bant/FM4, durum göstergeleri ve eğilim.",
    "features": ["BPFO", "BPFI", "BSF", "FTF", "Bearing Frequency Calculator", "Envelope Detection", "Bearing Defect Frequency Tracking",
                 "Bearing Condition Indicators", "Lubrication Condition Analysis", "Gear Mesh Frequency", "Gear Sideband Analysis",
                 "Tooth Damage Detection", "Gearbox Vibration", "Gearbox Frequency Analysis", "Gearbox Condition Monitoring",
                 "Fault Frequency Library", "RPM-based Fault Analysis", "Defect Trend", "Fault Classification", "Maintenance Indicators"],
    "tools": [
        {"id": "freqs", "title": "Rulman arıza frekansı hesaplayıcı · kütüphane", "params": [*GEO]},
        {"id": "diagnose", "title": "Zarf analizi · arıza sınıflandırma · göstergeler", "params": [
            P.source(default="gen:bearing"), *D.gen_params(amp=1, noise=0.05, fs=5000, duration=2), *GEO, *BAND,
            P.sel("fault", "Sentetik arıza", [("bpfo", "Dış bilezik (BPFO)"), ("bpfi", "İç bilezik (BPFI)"), ("none", "Yok")], "bpfo")]},
        {"id": "gearbox", "title": "Dişli: GMF · yan bantlar · FM4 · diş hasarı", "params": [
            P.num("rpm", "Giriş mili devri", 1500, 30, 60000, "rpm"), P.int("teeth", "Diş sayısı", 20, 5, 200),
            P.num("severity", "Hasar şiddeti (modülasyon)", 0.3, 0, 1.5), P.num("fs", "Örnekleme", 5000, 500, 100000, "Hz"),
            P.num("duration", "Süre", 2, 0.5, 20, "s")]},
        {"id": "tracking", "title": "Devire bağlı arıza frekansı izleme", "params": [
            *GEO[:4], P.text("rpms", "Devirler (rpm)", "900,1200,1500,1800"), *BAND, P.num("amp", "Arıza genliği", 1, 0.1, 10)]},
        {"id": "condition", "title": "Durum göstergeleri · yağlama · eğilim · bakım", "params": [
            P.int("n", "Ölçüm sayısı", 12, 4, 40), P.num("growth", "Arıza büyüme oranı", 0.3, 0.01, 2), P.num("lube", "Yağlama bozulması (HF kazancı/ölçüm)", 0.0, 0, 1),
            P.num("k_warn", "Basıklık uyarı", 4, 3, 20), P.num("k_alarm", "Basıklık alarm", 8, 4, 50)]},
    ],
}


def fault_freqs(nb, d, pitch, ang, rpm):
    fr = rpm / 60; c = d / pitch * np.cos(np.radians(ang))
    return {"fr": fr, "BPFO": nb / 2 * fr * (1 - c), "BPFI": nb / 2 * fr * (1 + c), "BSF": pitch / (2 * d) * fr * (1 - c * c), "FTF": fr / 2 * (1 - c)}


def env_spec(x, fs, lo, hi, fmax=600):
    e = D.envelope(D.bandpass(x, fs, lo, min(hi, fs / 2 * 0.98))); f, a, _ = amp_spectrum(e, fs, "hann"); m = f <= fmax
    return f[m], a[m]


def peak_near(f, a, f0, tol=0.03):
    m = (f > f0 * (1 - tol)) & (f < f0 * (1 + tol))
    if not m.any():
        return 0.0, 0.0
    ref = np.median(a[(f > f0 * 0.7) & (f < f0 * 1.3)]) + 1e-12
    return float(a[m].max()), float(a[m].max() / ref)


def run(tool, p, ctx):
    if tool == "freqs":
        ff = fault_freqs(p["nb"], p["d"], p["pitch"], p["angle"], p["rpm"]); fr = ff["fr"]
        rows = [[k, ff[k] / fr, ff[k], ff[k] * 2] for k in ("BPFO", "BPFI", "BSF", "FTF")]
        lib = [["6205 (Nb=9, d=7.94, D=39.04, 0°)"] + [fault_freqs(9, 7.94, 39.04, 0, 1500)[k] / 25 for k in ("BPFO", "BPFI", "BSF", "FTF")],
               ["Pratik kural (Nb bilye)", "≈0.4·Nb", "≈0.6·Nb", "-", "≈0.4"]]
        return R.result(kpis=[R.kpi(k, ff[k], "Hz") for k in ("BPFO", "BPFI", "BSF", "FTF")] + [R.kpi("Mil frekansı 1X", fr, "Hz")],
                        charts=[R.bar("Arıza frekansları", [r[0] for r in rows], [r[2] for r in rows], "", "Hz")],
                        tables=[R.table("Arıza frekansları", ["Tür", "Order (×1X)", "Frekans (Hz)", "2× (Hz)"], rows),
                                R.table("Arıza frekansı kütüphanesi (order)", ["Rulman", "BPFO", "BPFI", "BSF", "FTF"], lib)],
                        notes=["Hesap: BPFO=Nb/2·fr(1−d/D·cosα), BPFI=Nb/2·fr(1+d/D·cosα), BSF=D/2d·fr(1−(d/D·cosα)²), FTF=fr/2(1−d/D·cosα). Geometriyi üretici kataloğundan doğrulayın."])
    if tool == "diagnose":
        ff = fault_freqs(p["nb"], p["d"], p["pitch"], p["angle"], p["rpm"])
        key = {"bpfo": "BPFO", "bpfi": "BPFI"}.get(p["fault"])
        q = {**p, "bpfo": ff[key] if key else 1e-3 + 1e5, "rpm": p["rpm"], "fres": min(1666.0, p["fs"] / 3)}
        s = ctx.signal(q); x, fs = s["v"], s["fs"]
        if p["fault"] == "none" and s["simulated"]:
            x = x * 0 + np.random.default_rng(1).standard_normal(len(x)) * p["noise"] + 0.2 * p["amp"] * np.sin(2 * np.pi * ff["fr"] * s["t"])
        f, a = env_spec(x, fs, p["b_lo"], p["b_hi"])
        rows, best = [], ("yok", 0)
        for k in ("BPFO", "BPFI", "BSF", "FTF"):
            amp, snr = peak_near(f, a, ff[k]); _, snr2 = peak_near(f, a, 2 * ff[k])
            rows.append([k, ff[k], amp, snr, snr2])
            if k != "FTF" and snr > best[1]:
                best = (k, snr)
        verdict = best[0] if best[1] > 5 else "arıza işareti yok"
        xb = D.bandpass(x, fs, p["b_lo"], min(p["b_hi"], fs / 2 * 0.98)); kurt = float(st.kurtosis(xb, fisher=False))
        lvl = "alarm" if best[1] > 10 else "warn" if best[1] > 5 else "ok"
        return R.result(kpis=[R.kpi("Sınıflandırma", verdict, "", lvl), R.kpi("En yüksek SNR", best[1]), R.kpi("RMS", D.rms(x), s["unit"]),
                              R.kpi("Basıklık (bant)", kurt), R.kpi("Tepe faktörü", float(np.max(np.abs(x)) / D.rms(x))),
                              R.kpi("Bakım göstergesi", {"alarm": "Planlı değişim", "warn": "İzle / sıklaştır", "ok": "Normal"}[lvl])],
                        charts=[R.line("Zarf spektrumu", f, {"genlik": a}, "Hz", s["unit"])],
                        tables=[R.table("Arıza frekansı tepeleri (zarf spektrumu)", ["Tür", "Beklenen (Hz)", "Genlik", "SNR 1×", "SNR 2×"], rows)],
                        notes=["SNR = tepe / yerel medyan (±%30); >5 belirgin. Arıza, yalnız sentetik kaynakta geometri frekansından enjekte edilir."], simulated=s["simulated"])
    if tool == "gearbox":
        fs = float(p["fs"]); t = np.arange(int(fs * p["duration"])) / fs; fr = p["rpm"] / 60; gmf = p["teeth"] * fr
        if gmf * 2.2 > fs / 2:
            raise ValueError("Örnekleme GMF'nin 2. harmoniği için yetersiz")
        m = p["severity"]; rng = np.random.default_rng(4)
        x = np.sin(2 * np.pi * gmf * t) * (1 + m * np.cos(2 * np.pi * fr * t + 0.4)) + 0.3 * np.sin(2 * np.pi * 2 * gmf * t) + 0.05 * rng.standard_normal(len(t))
        f, a, _ = amp_spectrum(x, fs, "hann"); df = f[1]
        def amp_at(fq):
            k = int(round(fq / df)); return float(a[max(k - 2, 0):k + 3].max())
        g = amp_at(gmf); rows = [["GMF", gmf, g]]; sb = 0
        for k in (1, 2, 3):
            for sgn in (-1, 1):
                v = amp_at(gmf + sgn * k * fr); sb += v; rows.append([f"GMF{'+' if sgn > 0 else '−'}{k}·fr", gmf + sgn * k * fr, v])
        rows.append(["2·GMF", 2 * gmf, amp_at(2 * gmf)])
        ser = sb / g; X = np.fft.rfft(x); ff_ = np.fft.rfftfreq(len(x), 1 / fs); mask = np.zeros(len(ff_), bool)
        for h in (1, 2):
            for k in (-1, 0, 1):
                mask |= np.abs(ff_ - (h * gmf + k * fr)) < 2.5 * df
        dres = np.fft.irfft(np.where(mask, 0, X), len(x)); fm4 = float(len(dres) * np.sum(dres ** 4) / np.sum(dres ** 2) ** 2)
        lvl = "alarm" if ser > 0.8 else "warn" if ser > 0.3 else "ok"
        return R.result(kpis=[R.kpi("Dişli ağ frekansı (GMF)", gmf, "Hz"), R.kpi("Yan bant oranı (SER)", ser, "", lvl), R.kpi("FM4 (artık sinyal basıklığı)", fm4),
                              R.kpi("Diş hasarı", "şüpheli" if lvl != "ok" else "yok", "", lvl), R.kpi("Mil frekansı", fr, "Hz")],
                        charts=[R.line("Dişli spektrumu", f, {"genlik": a}, "Hz", "", max_points=3000)],
                        tables=[R.table("GMF ve yan bantlar", ["Bileşen", "Frekans (Hz)", "Genlik"], rows)],
                        notes=["Sentetik tek kademe: GMF = diş sayısı × mil frekansı; hasar → mil frekansında genlik modülasyonu → yan bantlar. FM4 normal dişlide ≈3."], simulated=True)
    if tool == "tracking":
        rpms = [float(z) for z in str(p["rpms"]).split(",") if z.strip()]
        if not rpms:
            raise ValueError("Devir listesi boş")
        rows = []
        for r in rpms:
            ff = fault_freqs(p["nb"], p["d"], p["pitch"], p["angle"], r)
            _, x, fs = (lambda tt: tt)(signals.generate("bearing", {"bpfo": ff["BPFO"], "rpm": r, "amp": p["amp"], "fs": 5000, "duration": 2, "noise": 0.05}))
            f, a = env_spec(x, fs, p["b_lo"], p["b_hi"]); m = (f > ff["BPFO"] * 0.9) & (f < ff["BPFO"] * 1.1); fm = float(f[m][np.argmax(a[m])])
            rows.append([r, ff["BPFO"], fm, float((fm - ff["BPFO"]) / ff["BPFO"] * 100)])
        return R.result(kpis=[R.kpi("Ort. izleme hatası", float(np.mean([abs(q[3]) for q in rows])), "%")],
                        charts=[R.line("BPFO izleme", [q[0] for q in rows], {"beklenen": [q[1] for q in rows], "ölçülen": [q[2] for q in rows]}, "rpm", "Hz", kind="scatter")],
                        tables=[R.table("Devir – BPFO", ["rpm", "Beklenen (Hz)", "Ölçülen (Hz)", "Hata %"], rows)], simulated=True)
    # condition
    n = int(p["n"]); rows = []; rng_seed = 20; k_idx = []
    for i in range(n):
        amp = 0.02 * np.exp(p["growth"] * i)
        t, x, fs = signals.generate("bearing", {"bpfo": 87.0, "rpm": 1500, "amp": amp, "fs": 5000, "duration": 1, "noise": 0.03, "seed": rng_seed + i})
        x = x + 0.0  # yağlama bozulması: geniş bantlı yüksek frekans gürültüsü
        if p["lube"] > 0:
            x = x + p["lube"] * i * 0.02 * np.random.default_rng(100 + i).standard_normal(len(x))
        xb = D.bandpass(x, fs, 800, 2200); f, a = env_spec(x, fs, 800, 2200); _, snr = peak_near(f, a, 87.0)
        hf = D.band_rms(x, fs, 1500, 2400); lf = D.band_rms(x, fs, 10, 500)
        rows.append([i + 1, D.rms(x), float(st.kurtosis(xb, fisher=False)), snr, hf / (lf + 1e-12)])
    A = np.array(rows); hf0 = A[0, 4]; lube_idx = A[:, 4] / hf0
    last = A[-1]; lvl = "alarm" if last[2] > p["k_alarm"] else "warn" if last[2] > p["k_warn"] else "ok"
    eta = None
    if A[-1, 3] > A[0, 3] * 1.5:
        c = np.polyfit(np.arange(n), np.log(A[:, 3] + 1e-9), 1)
        if c[0] > 0:
            eta = max(float((np.log(10 * A[0, 3] + 1e-9) - c[1]) / c[0] - (n - 1)), 0.0)
    lub = "olası yağlama sorunu" if lube_idx[-1] > 1.5 and last[2] < p["k_warn"] else "normal"
    return R.result(kpis=[R.kpi("Son basıklık", float(last[2]), "", lvl), R.kpi("Son zarf SNR", float(last[3])), R.kpi("Yağlama indeksi (HF/LF, ilkine oran)", float(lube_idx[-1]), "", "warn" if lub != "normal" else "ok"),
                          R.kpi("Yağlama", lub), R.kpi("10× SNR'ye kalan ölçüm (eğilim)", eta), R.kpi("Bakım", {"alarm": "Planlı değişim", "warn": "İzle", "ok": "Normal"}[lvl])],
                    charts=[R.line("Arıza eğilimi", A[:, 0], {"basıklık": A[:, 2], "zarf SNR": A[:, 3], "RMS×10": A[:, 1] * 10}, "ölçüm #", "")],
                    tables=[R.table("Ölçüm geçmişi", ["#", "RMS", "Basıklık", "Zarf SNR (BPFO)", "HF/LF"], rows)],
                    notes=["Sentetik ilerleyen BPFO arızası (üstel). Yağlama: yüksek frekans bandı enerjisi artarken basıklık düşükse ('lube' > 0) işaretlenir (sezgisel)."], simulated=True)
