"""23 — Spectrogram & Wavelet Studio."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D
from backend.suite.modules.m22_fft import amp_spectrum

WIN = [("hann", "Hann"), ("hamming", "Hamming"), ("blackman", "Blackman"), ("boxcar", "Dikdörtgen")]

MODULE = {
    "id": 23, "slug": "timefreq", "name": "Spectrogram & Wavelet Studio", "tr": "Spektrogram ve dalgacık stüdyosu",
    "category": "signal", "view": "spektrogram",
    "summary": "STFT spektrogram, şelale spektrum, Morlet CWT, DWT/dalgacık paketi, dalgacık gürültü giderme.",
    "features": ["Short-Time Fourier Transform (STFT)", "Spectrogram", "Waterfall Spectrum",
                 "Continuous Wavelet Transform", "Discrete Wavelet Transform", "Wavelet Packet Decomposition",
                 "Multi-resolution Analysis", "Time-Frequency Analysis", "Frequency Tracking",
                 "Transient Frequency Detection", "Wavelet Denoising", "Wavelet Comparison",
                 "Time-Frequency Cursor", "plan:Custom Color Maps (R.heatmap renk haritası seçimi yok)",
                 "Spectrogram Export", "2D/3D Spectral Visualization"],
    "tools": [
        {"id": "stft", "title": "STFT spektrogramı · izleme · imleç · dışa aktarım", "params": [
            P.source(default="gen:chirp"), *D.gen_params(fs=2000, duration=2), P.int("nperseg", "Pencere (örnek)", 256, 16, 4096),
            P.num("overlap", "Örtüşme", 0.75, 0, 0.95), P.sel("window", "Pencere", WIN, "hann"),
            P.num("cursor_t", "İmleç zamanı", 1.0, 0, 600, "s"), P.num("cursor_f", "İmleç frekansı", 250, 0, 1e6, "Hz"),
            P.bool("export", "CSV dışa aktar (data.csv)", False)]},
        {"id": "waterfall", "title": "Şelale spektrumu (3B yığın)", "params": [
            P.source(default="gen:chirp"), *D.gen_params(fs=2000, duration=2), P.int("nperseg", "Pencere", 512, 32, 4096),
            P.int("frames", "Kare sayısı", 10, 2, 40), P.num("offset_db", "Kare ofseti", 15, 0, 100, "dB")]},
        {"id": "cwt", "title": "Sürekli dalgacık dönüşümü (Morlet)", "params": [
            P.source(default="gen:chirp"), *D.gen_params(fs=2000, duration=1), P.num("fmin", "Min frekans", 10, 0.1, 1e5, "Hz"),
            P.num("fmax", "Maks frekans", 800, 1, 1e5, "Hz"), P.int("nfreq", "Frekans sayısı", 48, 8, 120),
            P.num("w0", "Morlet ω0", 6, 3, 12)]},
        {"id": "dwt", "title": "DWT çok çözünürlüklü analiz · dalgacık paketi", "params": [
            P.source(default="gen:multitone"), *D.gen_params(fs=2000, duration=2), P.sel("wavelet", "Dalgacık", D.WAVELETS, "db4"),
            P.int("level", "Seviye", 5, 1, 8), P.sel("mode", "Mod", [("mra", "Çok çözünürlüklü (MRA)"),
                                                                    ("wp", "Dalgacık paketi")], "mra")]},
        {"id": "denoise", "title": "Dalgacık gürültü giderme · dalgacık karşılaştırma", "params": [
            P.source(default="gen:sine"), *D.gen_params(noise=0.4, fs=2000, duration=2),
            P.text("wavelets", "Dalgacıklar", "haar,db2,db4"), P.int("level", "Seviye", 4, 1, 8),
            P.sel("thr_mode", "Eşikleme", [("soft", "Yumuşak"), ("hard", "Sert")], "hard")]},
    ],
}


def _stft(x, fs, nper, ov, win):
    nper = int(min(nper, len(x)))
    f, t, Z = sps.stft(x - np.mean(x), fs=fs, window=win, nperseg=nper, noverlap=int(nper * ov), boundary=None,
                       padded=False)
    return f, t, 2 * np.abs(Z)


def run(tool, p, ctx):
    s = ctx.signal(p); x, fs = s["v"], s["fs"]
    sim = s["simulated"]
    if tool == "stft":
        f, t, A = _stft(x, fs, p["nperseg"], p["overlap"], p["window"])
        db = 20 * np.log10(A + 1e-12)
        ridge = f[np.argmax(A[1:], axis=0) + 1]
        ci, cj = int(np.argmin(np.abs(t - p["cursor_t"]))), int(np.argmin(np.abs(f - p["cursor_f"])))
        flux = np.r_[0, np.sum(np.maximum(np.diff(A, axis=1), 0), axis=0)]
        z = (flux - flux.mean()) / (flux.std() + 1e-12)
        ev = np.where(z > 3)[0]
        rows = [[float(t[i]), float(ridge[i]), float(z[i])] for i in ev[:20]]
        data = {}
        if p["export"]:
            fi = np.linspace(0, len(f) - 1, min(len(f), 120)).astype(int); ti = np.linspace(0, len(t) - 1, min(len(t), 120)).astype(int)
            lines = ["f\\t," + ",".join(f"{t[j]:.4f}" for j in ti)] + \
                    [f"{f[i]:.3f}," + ",".join(f"{A[i, j]:.5g}" for j in ti) for i in fi]
            data["csv"] = "\n".join(lines)
        return R.result(
            kpis=[R.kpi("Frekans çözünürlüğü", float(f[1] - f[0]), "Hz"), R.kpi("Zaman adımı", float(t[1] - t[0]), "s"),
                  R.kpi("İmleç genliği", float(A[cj, ci]), s["unit"]), R.kpi("İmleçte baskın frekans", float(ridge[ci]), "Hz"),
                  R.kpi("Zirve izi aralığı", f"{ridge.min():.0f}–{ridge.max():.0f}", "Hz"),
                  R.kpi("Geçici frekans olayı", len(ev), "kare")],
            charts=[R.heatmap("Spektrogram", t, f, db, "Zaman (s)", "Frekans (Hz)", "dB"),
                    R.line("Frekans izleme (zirve izi)", t, {"zirve frekansı": ridge}, "Zaman (s)", "Hz", kind="scatter")],
            tables=[R.table("Geçici frekans olayları (spektral akı z>3)", ["Zaman (s)", "Baskın frekans (Hz)", "z"], rows)],
            notes=["Genlik kalibreli: A genlikli sinüs → A. İmleç: en yakın (t,f) hücresi."], data=data, simulated=sim)
    if tool == "waterfall":
        nper = int(min(p["nperseg"], len(x) // 2))
        seg = max((len(x) - nper) // max(p["frames"] - 1, 1), 1)
        series, f = {}, None
        for k in range(p["frames"]):
            i = k * seg
            if i + nper > len(x):
                break
            f, a, _ = amp_spectrum(x[i:i + nper], fs, "hann")
            series[f"t={i / fs:.2f}s"] = 20 * np.log10(a + 1e-9) + k * p["offset_db"]
        return R.result(kpis=[R.kpi("Kare", len(series)), R.kpi("Frekans çözünürlüğü", float(f[1] - f[0]), "Hz")],
                        charts=[R.line("Şelale spektrumu (dB, ofsetli)", f, series, "Hz", "dB")], simulated=sim)
    if tool == "cwt":
        fmax = min(p["fmax"], fs / 2 * 0.95)
        if p["fmin"] >= fmax:
            raise ValueError("Min frekans < maks frekans olmalı")
        fr = np.geomspace(p["fmin"], fmax, int(p["nfreq"]))
        W = D.cwt_morlet(x, fs, fr, p["w0"])
        ridge = fr[np.argmax(W, axis=0)]
        k = int(np.unravel_index(np.argmax(W), W.shape)[0])
        return R.result(
            kpis=[R.kpi("En güçlü ölçek frekansı", float(fr[k]), "Hz"), R.kpi("Maks |W|", float(W.max()), s["unit"]),
                  R.kpi("Frekans sayısı", len(fr))],
            charts=[R.heatmap("Ölçekgram |CWT|", s["t"], fr, W, "Zaman (s)", "Frekans (Hz)", "genlik"),
                    R.line("Çıkarılan sırt", s["t"], {"Hz": ridge}, "Zaman (s)", "Hz")],
            notes=["Genlik kalibreli Morlet (frekans alanı evrişimi); kenarlarda koni etkisi vardır."], simulated=sim)
    if tool == "dwt":
        lv = int(p["level"]); a, ds = D.wavedec(x, p["wavelet"], lv)
        rec = D.waverec(a, ds, p["wavelet"]); n = len(rec)
        err = float(np.max(np.abs(rec - x[:n])))
        if p["mode"] == "wp":
            lv = min(lv, 6)
            nodes = D.wavelet_packet(x[:len(x) // 2 ** lv * 2 ** lv], p["wavelet"], lv)
            e = np.array([np.sum(nd ** 2) for nd in nodes]); e = 100 * e / e.sum(); bw = fs / 2 / len(nodes)
            labs = [f"{i * bw:.0f}-{(i + 1) * bw:.0f}" for i in range(len(nodes))]
            return R.result(kpis=[R.kpi("Düğüm sayısı", len(nodes)), R.kpi("Düğüm bant genişliği", bw, "Hz"),
                                  R.kpi("Baskın bant", labs[int(np.argmax(e))], "Hz")],
                            charts=[R.bar("Dalgacık paketi enerjisi (frekans sırasıyla)", labs, e, "Bant (Hz)", "% enerji")],
                            simulated=sim)
        e = np.array([np.sum(d ** 2) for d in ds] + [np.sum(a ** 2)]); tot = e.sum()
        rows = [[f"D{j + 1}", f"{fs / 2 ** (j + 2):.1f}–{fs / 2 ** (j + 1):.1f}", float(100 * e[j] / tot)] for j in range(lv)] + \
               [[f"A{lv}", f"0–{fs / 2 ** (lv + 1):.1f}", float(100 * e[-1] / tot)]]
        return R.result(kpis=[R.kpi("Mükemmel geri çatım hatası", err, s["unit"], "ok" if err < 1e-9 else "warn"),
                              R.kpi("Baskın seviye", rows[int(np.argmax(e))][0])],
                        charts=[R.bar("MRA enerji dağılımı", [r[0] for r in rows], [r[2] for r in rows], "Seviye", "% enerji")],
                        tables=[R.table("Çok çözünürlüklü analiz", ["Seviye", "Bant (Hz)", "Enerji %"], rows)],
                        notes=["Ortogonal periyodik DWT (kendi filtre bankası; PyWavelets gerekmez)."], simulated=sim)
    if tool == "denoise":
        lv = int(p["level"]); names = [w.strip() for w in str(p["wavelets"]).split(",") if w.strip()]
        clean = None
        if str(p["source"]).startswith("gen:"):
            clean = ctx.signal({**p, "noise": 0})["v"]
        rows, best, outs = [], None, {}
        for w in names:
            a, ds = D.wavedec(x, w, lv)
            sig = np.median(np.abs(ds[0])) / 0.6745
            thr = sig * np.sqrt(2 * np.log(len(x)))
            if p["thr_mode"] == "soft":
                ds2 = [np.sign(d) * np.maximum(np.abs(d) - thr, 0) for d in ds]
            else:
                ds2 = [d * (np.abs(d) > thr) for d in ds]
            y = D.waverec(a, ds2, w); n = len(y)
            allc = np.sort(np.concatenate([np.abs(a), *[np.abs(d) for d in ds]]))[::-1]
            compact = float(np.sum(allc[:max(1, len(allc) // 20)] ** 2) / np.sum(allc ** 2) * 100)
            snr0 = snr1 = None
            if clean is not None:
                snr0 = float(10 * np.log10(np.sum(clean[:n] ** 2) / np.sum((x[:n] - clean[:n]) ** 2)))
                snr1 = float(10 * np.log10(np.sum(clean[:n] ** 2) / np.sum((y - clean[:n]) ** 2)))
            rows.append([w, float(sig), float(thr), snr0, snr1, None if snr1 is None else snr1 - snr0, compact])
            outs[w] = y
            if snr1 is not None and (best is None or snr1 > best[1]):
                best = (w, snr1)
        t = s["t"]; n = min(len(v) for v in outs.values())
        ser = {"gürültülü": x[:n], **{k: v[:n] for k, v in outs.items()}}
        if clean is not None:
            ser["temiz"] = clean[:n]
        return R.result(kpis=[R.kpi("En iyi dalgacık", best[0] if best else "-"),
                              R.kpi("SNR kazancı", round(max((r[5] for r in rows if r[5] is not None), default=0), 2), "dB")],
                        charts=[R.line("Dalgacık gürültü giderme", t[:n], ser, "Zaman (s)", s["unit"])],
                        tables=[R.table("Dalgacık karşılaştırma", ["Dalgacık", "σ̂ gürültü", "Eşik", "SNR önce (dB)",
                                                                   "SNR sonra (dB)", "Kazanç (dB)", "Üst %5 katsayı enerjisi %"], rows)],
                        notes=["Evrensel eşik σ√(2 ln N), σ = MAD(D1)/0.6745. Canlı kaynakta temiz referans olmadığından SNR hesaplanmaz."],
                        simulated=sim)
    raise KeyError(tool)
