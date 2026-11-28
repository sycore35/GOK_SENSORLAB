"""26 — Transient & Event Analyzer."""
import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

EV = [P.num("k_sigma", "Eşik (k·σ̂ zarf)", 6, 2, 50), P.num("gap_ms", "Birleştirme boşluğu", 20, 1, 1000, "ms"),
      P.num("hp_hz", "Yüksek geçiren", 20, 0, 5e4, "Hz")]

MODULE = {
    "id": 26, "slug": "transient", "name": "Transient & Event Analyzer", "tr": "Geçici olay analizörü",
    "category": "signal",
    "summary": "Zarf eşikli olay/darbe algılama, bölütleme, çınlama-sönüm, tekrarlı darbe ve olay karşılaştırma.",
    "features": ["Transient Detection", "Impulse Detection", "Shock Pulse Detection", "Event Start/End Detection",
                 "Event Segmentation", "Pulse Width Analysis", "Rise/Fall Time", "Ringing Analysis",
                 "Damping Estimation", "Decay Analysis", "Repeated Impact Detection", "Event Counting",
                 "Event-to-Event Comparison", "Automatic Peak Extraction", "Event Timeline", "Event Classification",
                 "Event Statistics"],
    "tools": [
        {"id": "events", "title": "Olay bul · bölütle · sınıfla · istatistik", "params": [
            P.source(default="gen:impact"), *D.gen_params(noise=0.01, fs=2000, duration=2.5), *EV]},
        {"id": "ringing", "title": "Çınlama · sönüm · şok darbe göstergesi", "params": [
            P.source(default="gen:impact"), *D.gen_params(noise=0.01, fs=2000, duration=2.5), *EV,
            P.int("index", "Olay no", 1, 1, 500)]},
        {"id": "compare", "title": "Olaydan olaya karşılaştırma", "params": [
            P.source(default="gen:impact"), *D.gen_params(noise=0.02, fs=2000, duration=2.5), *EV,
            P.num("win_ms", "Pencere", 60, 5, 2000, "ms")]},
    ],
}


def _find(x, fs, p):
    ev, env = D.find_events(x, fs, p["k_sigma"], p["gap_ms"] / 1000, p["hp_hz"])
    if not ev:
        raise ValueError("Olay bulunamadı (eşiği düşürün veya sinyali kontrol edin)")
    return ev, env


def classify(dur, fring, cycles):
    if dur < 0.005:
        return "Şok darbesi"
    if cycles >= 5:
        return "Çınlamalı darbe"
    return "Geçici"


def run(tool, p, ctx):
    s = ctx.signal(p); x, fs, t = s["v"], s["fs"], s["t"]; u = s["unit"]; sim = s["simulated"]
    ev, env = _find(x, fs, p)
    xc = x - np.median(x)
    if tool == "events":
        rows, pk_t, pk_v = [], [], []
        for k, (i0, i1, ip) in enumerate(ev):
            seg = xc[i0:i1 + 1]; dur = (i1 - i0 + 1) / fs
            fr = D.peak_freq(seg - seg.mean(), fs, 1.0) if len(seg) > 16 else 0.0
            cyc = dur * fr
            pv = float(np.max(np.abs(seg)))
            rows.append([k + 1, float(t[i0]), float(t[i1]), dur, float(t[ip]), pv, float((ip - i0) / fs), float(np.sum(seg ** 2) / fs),
                         fr, classify(dur, fr, cyc)])
            pk_t.append(t[ip]); pk_v.append(pv)
        tp = np.array(pk_t); iv = np.diff(tp)
        cv = float(iv.std() / iv.mean()) if len(iv) > 1 else None
        rep = bool(len(iv) >= 2 and cv is not None and cv < 0.2)
        classes = {}
        for r in rows:
            classes[r[-1]] = classes.get(r[-1], 0) + 1
        return R.result(
            kpis=[R.kpi("Olay sayısı", len(ev)), R.kpi("Olay hızı", len(ev) / (len(x) / fs), "1/s"),
                  R.kpi("Ort. aralık", float(iv.mean()) if len(iv) else None, "s"), R.kpi("Aralık CV", cv),
                  R.kpi("Tekrarlı darbe", "evet" if rep else "hayır", "", "warn" if rep else "ok"),
                  R.kpi("Maks tepe", float(max(pk_v)), u)],
            charts=[R.line("Zarf ve olay tepe noktaları", t, {"|x| zarf": env}, "Zaman (s)", u),
                    R.line("Olay zaman çizelgesi (tepe genliği)", pk_t, {"tepe": pk_v}, "Zaman (s)", u, kind="scatter")],
            tables=[R.table("Olaylar", ["#", "Başlangıç", "Bitiş", "Süre (s)", "Tepe zamanı", "Tepe", "Yükselme (s)", "Enerji", "Çınlama f (Hz)", "Sınıf"], rows),
                    R.table("Sınıf sayıları", ["Sınıf", "Adet"], [[k, v] for k, v in classes.items()])],
            notes=["Başlangıç/bitiş: zarf, (medyan+½·eşik) seviyesini geçince; kısa boşluklar birleştirilir."], simulated=sim)
    if tool == "ringing":
        k = min(int(p["index"]), len(ev)) - 1
        i0, i1, ip = ev[k]
        end = ev[k + 1][0] if k + 1 < len(ev) else len(x)
        seg = xc[ip:end]; e = env[ip:end]; tt = np.arange(len(seg)) / fs
        fit = D.fit_decay(tt, e)
        if not fit:
            raise ValueError("Sönüm uyumu için yeterli örnek yok")
        sg, A, r2 = fit; fn = D.peak_freq(seg, fs, 1.0); zeta = D.zeta_from_sigma(sg, fn)
        hp = D.bandpass(x, fs, max(fs * 0.1, 5), fs * 0.45) if fs > 40 else x
        he = D.envelope(hp); carpet = float(np.median(he)); peak = float(np.max(np.abs(hp)))
        return R.result(
            kpis=[R.kpi("Çınlama frekansı", fn, "Hz"), R.kpi("Sönüm oranı ζ", zeta), R.kpi("Sönüm σ", sg, "1/s"),
                  R.kpi("Zaman sabiti", 1 / sg, "s"), R.kpi("Logaritmik azalım δ", float(2 * np.pi * zeta / np.sqrt(max(1 - zeta ** 2, 1e-9)))),
                  R.kpi("Şok darbe tepe (dBm)", float(20 * np.log10(peak + 1e-12)), "dB"),
                  R.kpi("Halı seviyesi (dBc)", float(20 * np.log10(carpet + 1e-12)), "dB")],
            charts=[R.line(f"Olay {k + 1}: sinyal ve zarf uyumu", tt, {"x": seg, "zarf": e, "üstel uyum": A * np.exp(-sg * tt)}, "Zaman (s)", u)],
            notes=["Şok darbe göstergesi: üst bantta tepe/halı (dB re 1 birim) — SPM-benzeri vekil; kalibrasyonlu dBsv değildir."],
            simulated=sim)
    if tool == "compare":
        w = int(p["win_ms"] / 1000 * fs); segs = []
        for (i0, _, _) in ev:  # başlangıca hizala (tepe, faz kayması yüzünden kararsız olabilir)
            if i0 - w // 10 >= 0 and i0 + w <= len(x):
                segs.append(xc[i0 - w // 10:i0 + w])
        if len(segs) < 2:
            raise ValueError("Karşılaştırma için en az 2 tam olay gerekli")
        S = np.array(segs); S = S / (np.linalg.norm(S, axis=1, keepdims=True) + 1e-30)
        M = S @ S.T
        pk = [float(np.max(np.abs(sg))) for sg in segs]
        rows = [[i + 1, float(M[0, i]), pk[i], pk[i] / pk[0]] for i in range(len(segs))]
        lab = np.arange(1, len(segs) + 1)
        return R.result(kpis=[R.kpi("Karşılaştırılan olay", len(segs)), R.kpi("Min benzerlik (NCC)", float(M.min())),
                              R.kpi("Tepe değişimi (maks/min)", max(pk) / min(pk))],
                        charts=[R.heatmap("Olaylar arası NCC", lab, lab, M, "Olay", "Olay", "NCC")],
                        tables=[R.table("Olay 1'e göre", ["#", "NCC", "Tepe", "Tepe oranı"], rows)], simulated=sim)
    raise KeyError(tool)
