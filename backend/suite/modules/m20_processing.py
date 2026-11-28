"""20 — Signal Processing Engine: metin zinciri ("detrend|lowpass:200|rms_window:0.05"), grafik, akış, kayıt."""
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules import _dsp2 as D

CHAIN_DEF = "detrend|lowpass:200|rms_window:0.05"
BLOCK_HELP = ("detrend, remove_mean, lowpass:fc[:n], highpass:fc[:n], bandpass:lo:hi[:n], notch:f[:Q], movavg:n, "
              "median:n, savgol:n[:p], rms_window:sn, abs, square, sqrt, scale:k, offset:k, gain_db:dB, diff, "
              "integrate, envelope, normalize, clip:lo:hi, decimate:n, expr:<formül x,t>")

MODULE = {
    "id": 20, "slug": "processing", "name": "Signal Processing Engine", "tr": "Sinyal işleme motoru",
    "category": "signal",
    "summary": "Metin tanımlı blok zinciri, paralel/çok kanallı/akış işleme, grafik yönlendirme ve zincir kaydı.",
    "features": ["Processing Pipeline", "Sequential Processing", "Parallel Processing", "Multi-channel Processing",
                 "Real-time Processing", "Offline Processing", "Processing Block Management",
                 "Input/Output Signal Routing", "Processing Graph", "Processing Chain Save/Load",
                 "Processing History", "Parameter Management", "Processing Performance Monitoring",
                 "hw:GPU Acceleration (CuPy/CUDA gerektirir)", "Custom Algorithm Integration",
                 "Processed Signal Generation"],
    "tools": [
        {"id": "run", "title": "Zinciri çalıştır (ardışık / çok kanallı)", "mutates": True,
         "params": [P.source(default="gen:mains"), P.source("source2", "İkinci kanal (çok kanallı)", "gen:sine"),
                    *P.gen(), P.text("chain", "Zincir (| ile ayır)", CHAIN_DEF),
                    P.text("vars", "Parametreler ($ad=değer,...)", "fc=200,w=0.05"),
                    P.bool("zero_phase", "Sıfır faz (çevrimdışı)", True),
                    P.bool("both", "İkinci kanalı da işle", False)]},
        {"id": "parallel", "title": "Paralel zincirler", "params": [
            P.source(default="gen:multitone"), *P.gen(),
            P.text("chains", "Zincirler (satır/; ile ayır)", "detrend|lowpass:100\ndetrend|highpass:100\nenvelope|lowpass:20", True)]},
        {"id": "graph", "title": "İşleme grafiği (G/Ç yönlendirme)", "params": [
            P.source(default="gen:am"), P.source("source2", "src2", "gen:sine"), *P.gen(),
            P.text("graph", "Düğümler (ad = girdi | blok ...)",
                   "env = src | detrend | envelope\nslow = env | lowpass:20\nhp = src2 | highpass:5", True)]},
        {"id": "stream", "title": "Gerçek zamanlı (parça parça, durumlu) işleme", "params": [
            P.source(default="gen:multitone"), *P.gen(),
            P.text("chain", "Nedensel zincir", "highpass:5|lowpass:200|notch:50|scale:2"),
            P.int("chunk", "Parça (örnek)", 128, 8, 8192)]},
        {"id": "chains", "title": "Zincir kaydı · geçmiş", "mutates": True, "params": [
            P.sel("action", "İşlem", [("list", "Listele"), ("save", "Kaydet"), ("load", "Yükle"),
                                      ("delete", "Sil"), ("history", "Geçmiş")], "list"),
            P.text("name", "Ad", "ornek"), P.text("chain", "Zincir", CHAIN_DEF)]},
    ],
}


def _num(a):
    try:
        return [float(x) for x in a]
    except ValueError:
        raise ValueError("Blok argümanları sayı olmalı")


def _filt(kind, a, fs, order_idx=1):
    o = int(a[order_idx]) if len(a) > order_idx else 4
    return sps.butter(o, a[0] if kind in ("low", "high") else a[:2], kind if kind in ("low", "high") else "bandpass",
                      fs=fs, output="sos")


def _apply_sos(sos, x, zp):
    return sps.sosfiltfilt(sos, x) if zp else sps.sosfilt(sos, x)


def _notch(a, fs):
    return sps.iirnotch(a[0], a[1] if len(a) > 1 else 30.0, fs=fs)


def _blk(name, args, x, fs, zp):
    """Tek blok -> x veya (x, fs)."""
    t = np.arange(len(x)) / fs
    if name in ("detrend",):
        return sps.detrend(x)
    if name == "remove_mean":
        return x - x.mean()
    if name == "lowpass":
        return _apply_sos(_filt("low", _num(args), fs), x, zp)
    if name == "highpass":
        return _apply_sos(_filt("high", _num(args), fs), x, zp)
    if name == "bandpass":
        return _apply_sos(_filt("band", _num(args), fs, 2), x, zp)
    if name == "notch":
        b, a = _notch(_num(args), fs)
        return sps.filtfilt(b, a, x) if zp else sps.lfilter(b, a, x)
    if name == "movavg":
        return D.signal_funcs(fs)["movavg"](x, _num(args)[0])
    if name == "median":
        n = int(_num(args)[0]) | 1
        return sps.medfilt(x, n)
    if name == "savgol":
        a = _num(args)
        return sps.savgol_filter(x, int(a[0]) | 1, int(a[1]) if len(a) > 1 else 2)
    if name == "rms_window":
        return D.signal_funcs(fs)["rms_win"](x, _num(args)[0])
    if name == "abs":
        return np.abs(x)
    if name == "square":
        return x ** 2
    if name == "sqrt":
        return np.sqrt(np.abs(x))
    if name == "scale":
        return x * _num(args)[0]
    if name == "offset":
        return x + _num(args)[0]
    if name == "gain_db":
        return x * 10 ** (_num(args)[0] / 20)
    if name == "diff":
        return np.gradient(x) * fs
    if name == "integrate":
        return np.cumsum(x) / fs
    if name == "envelope":
        return D.envelope(x)
    if name == "normalize":
        return (x - x.mean()) / (x.std() or 1.0)
    if name == "clip":
        a = _num(args)
        return np.clip(x, a[0], a[1])
    if name == "decimate":
        q = int(_num(args)[0])
        return sps.decimate(x, q, zero_phase=True), fs / q
    if name == "expr":  # özel algoritma: güvenli formül, değişkenler x, t
        return np.asarray(D.safe_eval(":".join(args), {"x": x, "t": t}, {**D.math_funcs(), **D.signal_funcs(fs)}), float) \
            * np.ones(len(x))
    raise ValueError(f"Bilinmeyen blok: {name}. Kullanılabilir: {BLOCK_HELP}")


def parse_chain(text, vars_text=""):
    for kv in str(vars_text or "").split(","):
        if "=" in kv:
            k, v = kv.split("=", 1)
            text = text.replace("$" + k.strip(), v.strip())
    blocks = []
    for part in str(text).split("|"):
        part = part.strip()
        if not part:
            continue
        name, *args = part.split(":")
        blocks.append((name.strip().lower(), [a.strip() for a in args], part))
    if not blocks:
        raise ValueError("Zincir boş")
    return blocks


def run_chain(x, fs, blocks, zp=True):
    """Sıralı işleme -> (y, fs, [(blok, ms, rms_çıkış)])."""
    x = np.asarray(x, float); times = []
    for name, args, txt in blocks:
        t0 = time.perf_counter()
        try:
            r = _blk(name, args, x, fs, zp)
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(f"Blok '{txt}' hatası: {e}")
        x, fs = (r if isinstance(r, tuple) else (r, fs))
        times.append([txt, round((time.perf_counter() - t0) * 1000, 3), D.rms(x)])
    return x, fs, times


def _chart(title, t, d, fs_of=None):
    return R.line(title, t, d, "Zaman (s)", "")


def run(tool, p, ctx):
    if tool == "run":
        s = ctx.signal(p)
        blocks = parse_chain(p["chain"], p["vars"])
        y, fs2, times = run_chain(s["v"], s["fs"], blocks, bool(p["zero_phase"]))
        tot = sum(r[1] for r in times)
        charts = [R.line("Giriş ve işlenmiş sinyal", s["t"], {"giriş": s["v"]}, "Zaman (s)", s["unit"])]
        charts[0] = R.line("Kanal 1: giriş / çıkış", np.arange(len(s["v"])) / s["fs"],
                           {"giriş": s["v"], "çıkış": np.interp(np.arange(len(s["v"])) / s["fs"],
                                                                np.arange(len(y)) / fs2, y)}, "Zaman (s)", s["unit"])
        tabs = [R.table("Blok başına süre", ["Blok", "Süre (ms)", "Çıkış RMS"], times)]
        sim = s["simulated"]
        if p["both"]:
            s2 = ctx.signal(p, "source2")
            y2, fs3, t2 = run_chain(s2["v"], s2["fs"], blocks, bool(p["zero_phase"]))
            charts.append(R.line("Kanal 2: giriş / çıkış", np.arange(len(s2["v"])) / s2["fs"],
                                 {"giriş": s2["v"], "çıkış": np.interp(np.arange(len(s2["v"])) / s2["fs"],
                                                                       np.arange(len(y2)) / fs3, y2)},
                                 "Zaman (s)", s2["unit"]))
            tabs.append(R.table("Kanal 2 blok süreleri", ["Blok", "Süre (ms)", "Çıkış RMS"], t2))
            tot += sum(r[1] for r in t2); sim = sim or s2["simulated"]
        ctx.store("proc_history").add({"chain": p["chain"], "vars": p["vars"], "source": p["source"],
                                       "total_ms": round(tot, 3), "blocks": len(blocks)})
        return R.result(kpis=[R.kpi("Blok sayısı", len(blocks)), R.kpi("Toplam süre", round(tot, 3), "ms"),
                              R.kpi("Giriş RMS", D.rms(s["v"]), s["unit"]), R.kpi("Çıkış RMS", D.rms(y)),
                              R.kpi("Çıkış fs", fs2, "Hz")], charts=charts, tables=tabs,
                        notes=["Sıfır faz seçiliyse filtreler ileri-geri uygulanır (çevrimdışı)."],
                        data={"processed": y[:20000]}, simulated=sim)
    if tool == "parallel":
        s = ctx.signal(p)
        lines = [c.strip() for c in str(p["chains"]).replace(";", "\n").split("\n") if c.strip()]
        if not lines:
            raise ValueError("En az bir zincir gerekli")

        def one(txt):
            t0 = time.perf_counter()
            y, fs2, _ = run_chain(s["v"], s["fs"], parse_chain(txt))
            return y, fs2, (time.perf_counter() - t0) * 1000
        with ThreadPoolExecutor(max_workers=min(4, len(lines))) as ex:
            res = list(ex.map(one, lines))
        t = np.arange(len(s["v"])) / s["fs"]
        ser = {f"Z{i + 1}": np.interp(t, np.arange(len(y)) / f2, y) for i, (y, f2, _) in enumerate(res)}
        return R.result(
            kpis=[R.kpi("Zincir sayısı", len(lines)), R.kpi("En yavaş zincir", round(max(r[2] for r in res), 2), "ms")],
            charts=[R.line("Paralel çıkışlar", t, ser, "Zaman (s)", s["unit"])],
            tables=[R.table("Zincirler", ["#", "Zincir", "Süre (ms)", "RMS"],
                            [[i + 1, c, round(r[2], 2), D.rms(r[0])] for i, (c, r) in enumerate(zip(lines, res))])],
            simulated=s["simulated"])
    if tool == "graph":
        s1, s2 = ctx.signal(p), ctx.signal(p, "source2")
        nodes = {"src": (s1["v"], s1["fs"]), "src2": (s2["v"], s2["fs"])}
        rows, ser = [], {}
        for ln in [l.strip() for l in str(p["graph"]).replace(";", "\n").split("\n") if l.strip()]:
            if "=" not in ln:
                raise ValueError(f"Düğüm 'ad = girdi | blok' biçiminde olmalı: {ln}")
            name, rhs = [x.strip() for x in ln.split("=", 1)]
            parts = [x.strip() for x in rhs.split("|")]
            inp = parts[0]
            if inp not in nodes:
                raise ValueError(f"Düğüm '{name}': bilinmeyen girdi '{inp}' (src, src2 veya önceki düğüm)")
            x0, f0 = nodes[inp]
            if len(parts) > 1:
                y, f1, tm = run_chain(x0, f0, parse_chain("|".join(parts[1:])))
            else:
                y, f1, tm = x0, f0, [["-", 0.0, 0.0]]
            nodes[name] = (y, f1)
            rows.append([name, inp, "|".join(parts[1:]) or "(doğrudan)", round(sum(r[1] for r in tm), 3), D.rms(y), f1])
            ser[name] = np.interp(np.arange(len(s1["v"])) / s1["fs"], np.arange(len(y)) / f1, y)
        return R.result(kpis=[R.kpi("Düğüm sayısı", len(rows)), R.kpi("Toplam süre", round(sum(r[3] for r in rows), 2), "ms")],
                        charts=[R.line("Düğüm çıkışları", np.arange(len(s1["v"])) / s1["fs"], ser, "Zaman (s)", "")],
                        tables=[R.table("İşleme grafiği", ["Düğüm", "Girdi", "Zincir", "Süre (ms)", "RMS", "fs"], rows)],
                        simulated=True)
    if tool == "stream":
        s = ctx.signal(p)
        x, fs = s["v"], s["fs"]
        blocks = parse_chain(p["chain"])
        stages = []
        for name, args, txt in blocks:
            a = _num(args) if args else []
            if name in ("lowpass", "highpass"):
                stages.append(("sos", _filt("low" if name == "lowpass" else "high", a, fs)))
            elif name == "bandpass":
                stages.append(("sos", _filt("band", a, fs, 2)))
            elif name == "notch":
                stages.append(("ba",) + tuple(_notch(a, fs)))
            elif name == "movavg":
                n = max(int(a[0]), 1); stages.append(("ba", np.ones(n) / n, [1.0]))
            elif name == "scale":
                stages.append(("gain", a[0]))
            elif name == "abs":
                stages.append(("abs",))
            else:
                raise ValueError(f"'{name}' blok gerçek zamanlı (nedensel) kipte desteklenmiyor")
        zi = [None] * len(stages); out = []; lat = []
        ch = int(p["chunk"])
        for i in range(0, len(x), ch):
            c = x[i:i + ch]; t0 = time.perf_counter()
            for k, st in enumerate(stages):
                if st[0] == "sos":
                    if zi[k] is None:
                        zi[k] = np.zeros((st[1].shape[0], 2))
                    c, zi[k] = sps.sosfilt(st[1], c, zi=zi[k])
                elif st[0] == "ba":
                    if zi[k] is None:
                        zi[k] = np.zeros(max(len(st[1]), len(st[2])) - 1)
                    c, zi[k] = sps.lfilter(st[1], st[2], c, zi=zi[k])
                elif st[0] == "gain":
                    c = c * st[1]
                else:
                    c = np.abs(c)
            lat.append((time.perf_counter() - t0) * 1000); out.append(c)
        y_rt = np.concatenate(out)
        y_off = x.copy()
        for st in stages:
            y_off = (sps.sosfilt(st[1], y_off) if st[0] == "sos" else sps.lfilter(st[1], st[2], y_off) if st[0] == "ba"
                     else y_off * st[1] if st[0] == "gain" else np.abs(y_off))
        err = float(np.max(np.abs(y_rt - y_off)))
        return R.result(
            kpis=[R.kpi("Parça sayısı", len(lat)), R.kpi("Ort. parça gecikmesi", round(float(np.mean(lat)), 4), "ms"),
                  R.kpi("Gerçek zamanlı ≡ çevrimdışı hata", err, s["unit"], "ok" if err < 1e-9 else "warn"),
                  R.kpi("Gerçek zaman payı", round(float(np.mean(lat)) / (ch / fs * 1000), 4), "×")],
            charts=[R.line("Akış çıkışı", s["t"], {"giriş": x, "çıkış": y_rt}, "Zaman (s)", s["unit"])],
            notes=["Filtre durumları parçalar arasında taşınır; sonuç tek seferlik nedensel işleme ile aynıdır."],
            simulated=s["simulated"])
    if tool == "chains":
        st = ctx.store("proc_chains"); a = p["action"]
        if a == "save":
            parse_chain(p["chain"])
            old = next((r for r in st.all() if r.get("name") == p["name"]), None)
            if old:
                st.update(old["id"], {"chain": p["chain"]})
            else:
                st.add({"name": p["name"], "chain": p["chain"]})
            return R.result(notes=[f"'{p['name']}' kaydedildi."], kpis=[R.kpi("Kayıtlı zincir", len(st.all()))])
        if a == "load":
            r = next((r for r in st.all() if r.get("name") == p["name"]), None)
            if not r:
                raise ValueError(f"Kayıtlı zincir yok: {p['name']}")
            return R.result(notes=[f"{r['name']}: {r['chain']}"], data={"chain": r["chain"]})
        if a == "delete":
            r = next((r for r in st.all() if r.get("name") == p["name"]), None)
            ok = bool(r) and st.delete(r["id"])
            return R.result(notes=["Silindi." if ok else "Kayıt bulunamadı."])
        if a == "history":
            rows = ctx.store("proc_history").all()[-50:]
            return R.result(kpis=[R.kpi("Çalıştırma sayısı", len(rows))],
                            tables=[R.table("İşleme geçmişi", ["Zaman", "Zincir", "Kaynak", "Süre (ms)"],
                                            [[r["created"], r["chain"], r["source"], r["total_ms"]] for r in rows])],
                            notes=[] if rows else ["Henüz geçmiş yok."])
        rows = st.all()
        return R.result(kpis=[R.kpi("Kayıtlı zincir", len(rows))],
                        tables=[R.table("Kayıtlı zincirler", ["Ad", "Zincir"], [[r["name"], r["chain"]] for r in rows])],
                        notes=["Blok kataloğu: " + BLOCK_HELP])
    raise KeyError(tool)
