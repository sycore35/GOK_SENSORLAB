"""15 — Signal Generator Studio."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R

KINDS = [("sine", "Sine Wave"), ("square", "Square Wave"), ("triangle", "Triangle Wave"), ("sawtooth", "Sawtooth"), ("pulse", "Pulse"), ("ramp", "Ramp"),
         ("dc", "DC"), ("white", "White Noise"), ("pink", "Pink Noise"), ("gaussian", "Gaussian Noise"), ("impulse", "Impulse"), ("chirp", "Chirp"),
         ("sweep", "Sweep"), ("arbitrary", "Arbitrary Waveform")]

MODULE = {
    "id": 15, "slug": "generator", "name": "Signal Generator Studio", "tr": "Sinyal üreteci stüdyosu", "category": "live",
    "summary": "14 dalga biçimi, frekans/genlik/ofset/faz/görev, sweep, burst, darbe dizisi, çok tonlu, özel dalga içe aktarma ve çıkış limiti izleme.",
    "features": ["Sine Wave", "Square Wave", "Triangle Wave", "Sawtooth", "Pulse", "Ramp", "DC", "White Noise", "Pink Noise", "Gaussian Noise",
                 "Impulse", "Chirp", "Sweep", "Arbitrary Waveform", "Frequency", "Amplitude", "Offset", "Phase", "Duty Cycle", "Sample Rate",
                 "Sweep Range", "Sweep Duration", "Burst Generation", "Pulse Train", "Multi-tone Generation", "Custom Waveform Import",
                 "Signal Sequence", "Channel Synchronization", "Signal Preview", "Output Limit Monitoring"],
    "tools": [
        {"id": "generate", "title": "Dalga biçimi üret ve önizle",
         "params": [P.sel("kind", "Tür", KINDS, "sine"), P.num("freq", "Frekans", 50, 0.01, 1e5, "Hz"), P.num("amp", "Genlik", 1, 0, 1e3, "V"),
                    P.num("offset", "Ofset", 0, -1e3, 1e3, "V"), P.num("phase", "Faz", 0, -360, 360, "°"), P.num("duty", "Görev oranı", 50, 0.1, 99.9, "%"),
                    P.num("fs", "Örnekleme", 10000, 10, 1e6, "Hz"), P.num("duration", "Süre", 0.1, 0.001, 10, "s"),
                    P.num("f_start", "Sweep başlangıç", 10, 0.01, 1e5, "Hz"), P.num("f_stop", "Sweep bitiş", 500, 0.01, 1e5, "Hz"),
                    P.sel("sweep_type", "Sweep tipi", [("linear", "Doğrusal"), ("logarithmic", "Logaritmik")], "linear"),
                    P.text("points", "Keyfi dalga (virgüllü örnekler)", "0,1,0.5,-0.5,-1,0"), P.num("limit", "Çıkış limiti (±)", 5, 0.01, 1e3, "V")]},
        {"id": "burst", "title": "Burst ve darbe dizisi",
         "params": [P.num("freq", "Taşıyıcı frekansı", 200, 0.1, 1e5, "Hz"), P.int("cycles", "Burst çevrimi", 5, 1, 1000), P.num("period", "Burst periyodu", 0.1, 0.001, 10, "s"),
                    P.num("amp", "Genlik", 1, 0, 100, "V"), P.num("fs", "Örnekleme", 10000, 100, 1e6, "Hz"), P.num("duration", "Süre", 0.4, 0.01, 10, "s"),
                    P.sel("mode", "Mod", [("burst", "Sinüs burst"), ("pulse_train", "Darbe dizisi")], "burst"), P.num("pulse_w", "Darbe genişliği", 0.002, 1e-6, 1, "s")]},
        {"id": "multitone", "title": "Çok tonlu üretim ve sinyal dizisi",
         "params": [P.text("tones", "Tonlar (frekans:genlik;...)", "50:1;120:0.5;333:0.25"), P.text("sequence", "Dizi (tür:frekans:genlik:süre_s;...)", "sine:50:1:0.05;square:100:1:0.05;dc:0:0.5:0.02"),
                    P.num("fs", "Örnekleme", 10000, 100, 1e6, "Hz"), P.num("duration", "Çok-ton süresi", 0.2, 0.01, 10, "s"), P.num("limit", "Çıkış limiti (±)", 5, 0.01, 1e3, "V")]},
        {"id": "channels", "title": "Kanal senkronizasyonu ve özel dalga içe aktarma",
         "params": [P.num("freq", "Frekans", 50, 0.1, 1e4, "Hz"), P.num("phase2", "CH2 faz farkı", 90, -360, 360, "°"), P.num("fs", "Örnekleme", 10000, 100, 1e6, "Hz"),
                    P.num("duration", "Süre", 0.1, 0.01, 5, "s"), P.text("csv", "İçe aktarılacak dalga (csv: t,v veya yalnız v)", "0,0\n0.001,1\n0.002,0\n0.003,-1\n0.004,0"),
                    P.bool("use_csv", "CH2 = içe aktarılan dalga (yeniden örneklenir)", False)]},
    ],
}


def waveform(kind, t, f, amp, off, ph_deg, duty, fs, f0=10.0, f1=500.0, sweep="linear", points=None, seed=1):
    rng = np.random.default_rng(seed); n = len(t); w = 2 * np.pi * f * t + np.deg2rad(ph_deg); d = duty / 100.0
    if kind == "sine":
        y = np.sin(w)
    elif kind == "square":
        y = sps.square(w, duty=d)
    elif kind == "triangle":
        y = sps.sawtooth(w, 0.5)
    elif kind == "sawtooth":
        y = sps.sawtooth(w, 1.0)
    elif kind == "pulse":
        y = (sps.square(w, duty=d) > 0).astype(float)
    elif kind == "ramp":
        y = 2 * ((t * f + ph_deg / 360) % 1.0) - 1 if f > 0 else np.linspace(-1, 1, n)
    elif kind == "dc":
        y = np.ones(n)
    elif kind == "white":
        y = rng.uniform(-1, 1, n)
    elif kind == "gaussian":
        y = np.clip(rng.standard_normal(n) / 3, -1, 1)
    elif kind == "pink":
        x = np.fft.rfft(rng.standard_normal(n)); fr = np.fft.rfftfreq(n, 1 / fs); fr[0] = fr[1] if n > 1 else 1
        y = np.fft.irfft(x / np.sqrt(fr), n); y = y / (np.max(np.abs(y)) or 1)
    elif kind == "impulse":
        y = np.zeros(n); y[int(np.clip(ph_deg / 360 * n, 0, n - 1)) if ph_deg else 0] = 1.0
    elif kind in ("chirp", "sweep"):
        y = sps.chirp(t, f0, t[-1] if n > 1 else 1, f1, method=sweep if kind == "sweep" else "linear")
    elif kind == "arbitrary":
        pts = np.asarray(points, float)
        if len(pts) < 2:
            raise ValueError("Keyfi dalga için en az 2 nokta gerekir.")
        ph = (t * f + ph_deg / 360) % 1.0; y = np.interp(ph * (len(pts) - 1), np.arange(len(pts)), pts)
        y = y / (np.max(np.abs(y)) or 1)
    else:
        raise ValueError(f"Bilinmeyen tür: {kind}")
    return amp * y + off


def check_limit(y, limit):
    over = float(np.mean(np.abs(y) > limit)) * 100
    return over


def run(tool, p, ctx):
    if tool == "generate":
        n = int(p["fs"] * p["duration"])
        if n < 4:
            raise ValueError("Süre·örnekleme çok küçük.")
        if p["f_stop"] >= p["fs"] / 2 and p["kind"] in ("chirp", "sweep"):
            raise ValueError("Sweep bitiş frekansı fs/2'nin altında olmalı.")
        t = np.arange(n) / p["fs"]
        try:
            pts = [float(x) for x in str(p["points"]).split(",") if x.strip()]
        except ValueError:
            raise ValueError("Keyfi dalga noktaları sayı olmalı.")
        y = waveform(p["kind"], t, p["freq"], p["amp"], p["offset"], p["phase"], p["duty"], p["fs"], p["f_start"], p["f_stop"], p["sweep_type"], pts)
        over = check_limit(y, p["limit"]); yc = np.clip(y, -p["limit"], p["limit"])
        return R.result(kpis=[R.kpi("Tepe-tepe", float(y.max() - y.min()), "V"), R.kpi("RMS", float(np.sqrt(np.mean(y ** 2))), "V"), R.kpi("Ortalama", float(y.mean()), "V"),
                              R.kpi("Örnek", n), R.kpi("Çıkış limiti aşımı", over, "%", "ok" if over == 0 else "alarm")],
                        charts=[R.line("Önizleme", t, {"ideal": y, "limitli çıkış": yc}, "t (s)", "V")],
                        notes=["Sweep: " + (f"{p['f_start']}→{p['f_stop']} Hz, {p['duration']} s, {p['sweep_type']}" if p["kind"] in ("chirp", "sweep") else "yalnız Chirp/Sweep türlerinde kullanılır"),
                               "Üretim sayısal önizlemedir; fiziksel analog çıkış bir DAC gerektirir."], simulated=True)
    if tool == "burst":
        n = int(p["fs"] * p["duration"]); t = np.arange(n) / p["fs"]; ph = np.mod(t, p["period"])
        if p["mode"] == "burst":
            on = ph < p["cycles"] / p["freq"]; y = p["amp"] * np.sin(2 * np.pi * p["freq"] * ph) * on
        else:
            y = p["amp"] * (ph < p["pulse_w"]).astype(float)
        nb = int(np.sum(np.diff(on.astype(int)) == 1) if p["mode"] == "burst" else np.sum(np.diff((ph < p["pulse_w"]).astype(int)) == 1))
        return R.result(kpis=[R.kpi("Burst/darbe sayısı", nb + 1 if y[0] != 0 else nb), R.kpi("Görev oranı", float(np.mean(y != 0)) * 100, "%"), R.kpi("Tepe", float(np.abs(y).max()), "V")],
                        charts=[R.line("Burst / darbe dizisi", t, {"v": y}, "t (s)", "V")], simulated=True)
    if tool == "multitone":
        n = int(p["fs"] * p["duration"]); t = np.arange(n) / p["fs"]; y = np.zeros(n)
        try:
            tones = [tuple(float(x) for x in s.split(":")) for s in str(p["tones"]).split(";") if s.strip()]
            seq = [s.split(":") for s in str(p["sequence"]).split(";") if s.strip()]
        except ValueError:
            raise ValueError("Ton biçimi frekans:genlik olmalı.")
        for f, a in tones:
            if f >= p["fs"] / 2:
                raise ValueError(f"{f} Hz, fs/2 üstünde.")
            y += a * np.sin(2 * np.pi * f * t)
        parts = []
        for k, f, a, d in seq:
            tt = np.arange(int(float(d) * p["fs"])) / p["fs"]; parts.append(waveform(k, tt, float(f), float(a), 0, 0, 50, p["fs"]))
        ys = np.concatenate(parts) if parts else np.zeros(1)
        ts = np.arange(len(ys)) / p["fs"]
        return R.result(kpis=[R.kpi("Ton sayısı", len(tones)), R.kpi("Çok-ton tepe", float(np.abs(y).max()), "V", "ok" if np.abs(y).max() <= p["limit"] else "alarm"),
                              R.kpi("Dizi süresi", float(len(ys) / p["fs"]), "s"), R.kpi("Dizi adımı", len(seq))],
                        charts=[R.line("Çok tonlu", t, {"v": y}, "t (s)", "V"), R.line("Sinyal dizisi", ts, {"v": ys}, "t (s)", "V")], simulated=True)
    if tool == "channels":
        n = int(p["fs"] * p["duration"]); t = np.arange(n) / p["fs"]
        a = np.sin(2 * np.pi * p["freq"] * t)
        if p["use_csv"]:
            rows = []
            for ln in str(p["csv"]).strip().splitlines():
                parts = [x for x in ln.replace(";", ",").split(",") if x.strip()]
                try:
                    rows.append([float(x) for x in parts])
                except ValueError:
                    raise ValueError(f"CSV satırı sayı olmalı: {ln!r}")
            if len(rows) < 2:
                raise ValueError("İçe aktarma için en az 2 satır gerekir.")
            arr = np.array(rows)
            if arr.shape[1] >= 2:
                ti, vi = arr[:, 0], arr[:, 1]
            else:
                vi = arr[:, 0]; ti = np.arange(len(vi)) / p["fs"]
            b = np.interp(t, ti - ti[0], vi, right=0.0)
        else:
            b = np.sin(2 * np.pi * p["freq"] * t + np.deg2rad(p["phase2"]))
        lag = np.argmax(np.correlate(b, a, "full")) - (n - 1)
        return R.result(kpis=[R.kpi("Ortak örnek ızgarası", p["fs"], "Hz"), R.kpi("CH2−CH1 gecikme", lag / p["fs"] * 1e3, "ms"), R.kpi("Örnek", n)],
                        charts=[R.line("Senkron kanallar", t, {"CH1": a, "CH2": b}, "t (s)", "V")],
                        notes=["İki kanal aynı örnek ızgarasında üretilir (örnek-hizalı)."], simulated=True)
    raise KeyError(tool)
