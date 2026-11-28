"""53 — Acceptance & Limit Testing."""
import numpy as np
from scipy import stats as sst

from backend.suite.contract import P, R
from backend.suite.modules._common3 import G, feats, nums, peak_freq, rms, rows_of, safe_expr, tool


def segments(mask, t):
    """Boolean maske -> [(başlangıç, bitiş, süre)] olay zaman çizelgesi."""
    out = []; i = 0; n = len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j + 1 < n and mask[j + 1]:
                j += 1
            out.append((float(t[i]), float(t[j]), float(t[j] - t[i])))
            i = j + 1
        else:
            i += 1
    return out


def k_tolerance(n, cover, conf):
    """Tek yönlü normal tolerans faktörü (noncentral t)."""
    return float(sst.nct.ppf(conf, n - 1, sst.norm.ppf(cover) * np.sqrt(n)) / np.sqrt(n))


MODULE = {
    "id": 53, "slug": "acceptance", "name": "Acceptance & Limit Testing", "tr": "Kabul ve limit testi", "category": "automation",
    "summary": "Min/maks, tolerans bandı, RMS/tepe/frekans/faz limitleri, dalga maskesi, istatistiksel kabul ve numune karşılaştırma.",
    "features": feats(
        "Minimum/Maximum Limits; Tolerance Bands; RMS Limits; Peak Limits; Frequency Limits; Phase Limits; "
        "Waveform Mask Testing; Multi-channel Conditions; Statistical Acceptance; Automated Pass/Fail; "
        "Out-of-range Detection; Failure Event Timeline; Acceptance History; Product/Specimen Comparison"),
    "tools": [
        tool("limits", "Limit testi: min/maks · tolerans · RMS · tepe · frekans · faz",
             [P.source(default="gen:sine"), P.source("source2", "Faz referansı", "gen:sine"), *G(freq=50, amp=1, noise=0.02, fs=2000, duration=2),
              P.num("vmin", "Minimum", -1.2, -1e9, 1e9), P.num("vmax", "Maksimum", 1.2, -1e9, 1e9), P.num("rms_max", "RMS üst limit", 0.8, 0, 1e9),
              P.num("peak_max", "Tepe üst limit", 1.2, 0, 1e9), P.num("f_lo", "Frekans alt", 45, 0, 1e6, "Hz"), P.num("f_hi", "Frekans üst", 55, 0, 1e6, "Hz"),
              P.num("nominal", "Nominal ortalama", 0.0, -1e9, 1e9), P.num("tol", "Tolerans (±)", 0.1, 0, 1e9), P.num("phase2", "2. kaynak faz", 10, -180, 180, "°"),
              P.num("phase_lim", "Faz limiti (±)", 15, 0, 180, "°")]),
        tool("mask", "Dalga biçimi / spektrum maskesi",
             [P.sel("domain", "Alan", [("time", "Zaman"), ("spectrum", "Spektrum (genlik)")], "time"), P.source(default="gen:sine"), *G(freq=50, amp=1, noise=0.02, fs=2000, duration=2),
              P.text("mask", "Maske satırları (x, üst, alt)", "0,1.2,-1.2\n2,1.2,-1.2", True)]),
        tool("statistical", "İstatistiksel kabul (tolerans aralığı)",
             [P.text("values", "Örnek değerler", "10.02 10.05 9.98 10.01 10.04 9.99 10.03 10.00 10.02 10.01 9.97 10.06"), P.num("lsl", "LSL", 9.8, -1e9, 1e9), P.num("usl", "USL", 10.2, -1e9, 1e9),
              P.num("cover", "Kapsanacak oran", 0.99, 0.5, 0.99999), P.num("conf", "Güven", 0.95, 0.5, 0.99999)]),
        tool("multichannel", "Çok kanallı koşul (a ve b kanalı)",
             [P.source(default="gen:sine"), P.source("source2", "b kanalı", "gen:square"), *G(freq=50, amp=1, noise=0.02, fs=2000, duration=1),
              P.text("cond", "Koşul", "a_rms < 1 and b_rms < 1.2 and abs(a_rms - b_rms) < 0.5")]),
        tool("history", "Kabul geçmişi · numune karşılaştırma",
             [P.sel("action", "İşlem", [("list", "Listele / karşılaştır"), ("add", "Ekle")], "list"), P.text("specimen", "Numune", "N-001"), P.num("rms", "RMS", 0.71, 0, 1e9),
              P.num("peak", "Tepe", 1.0, 0, 1e9), P.bool("passed", "Geçti", True)], mutates=True),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "limits":
        s = ctx.signal(p); v, t, fs = s["v"], s["t"], s["fs"]; r = rms(v); pk = float(np.max(np.abs(v))); f = peak_freq(v, fs)
        s2 = ctx.signal({**p, "phase": p["phase2"]}, "source2"); n = min(len(v), len(s2["v"])); k = int(round(f * n / fs))
        ph = float(np.degrees(np.angle(np.fft.rfft(s2["v"][:n])[k] / np.fft.rfft(v[:n])[k])))
        mean = float(v.mean())
        out = (v < p["vmin"]) | (v > p["vmax"]); tl = segments(out, t)
        checks = [("Minimum", float(v.min()) >= p["vmin"], f"{v.min():.4g} ≥ {p['vmin']}"), ("Maksimum", float(v.max()) <= p["vmax"], f"{v.max():.4g} ≤ {p['vmax']}"),
                  ("RMS", r <= p["rms_max"], f"{r:.4g} ≤ {p['rms_max']}"), ("Tepe", pk <= p["peak_max"], f"{pk:.4g} ≤ {p['peak_max']}"),
                  ("Frekans bandı", p["f_lo"] <= f <= p["f_hi"], f"{f:.3f} Hz"), ("Tolerans bandı (ortalama)", abs(mean - p["nominal"]) <= p["tol"], f"{mean:.4g}"),
                  ("Faz", abs(ph) <= p["phase_lim"], f"{ph:.2f}°")]
        ok = all(c[1] for c in checks)
        return R.result(kpis=[R.kpi("Genel sonuç", "GEÇTİ" if ok else "KALDI", "", "ok" if ok else "alarm"), R.kpi("RMS", r), R.kpi("Tepe", pk), R.kpi("Frekans", f, "Hz"),
                              R.kpi("Limit dışı olay", len(tl), "", "alarm" if tl else "ok"), R.kpi("Faz (2. kaynak − 1.)", ph, "°")],
                        charts=[R.line("Sinyal ve limitler", t, {"sinyal": v, "maks": np.full(len(t), p["vmax"]), "min": np.full(len(t), p["vmin"])}, "t (s)")],
                        tables=[R.table("Geç/Kal", ["Ölçüt", "Sonuç", "Değer"], [[c[0], "GEÇTİ" if c[1] else "KALDI", c[2]] for c in checks]),
                                R.table("Hata olay zaman çizelgesi", ["Başlangıç (s)", "Bitiş (s)", "Süre (s)"], [list(x) for x in tl])],
                        data={"ok": bool(ok), "events": len(tl), "checks": {c[0]: bool(c[1]) for c in checks}, "phase": ph}, simulated=s["simulated"])
    if tool_id == "mask":
        s = ctx.signal(p); rows = rows_of(p["mask"], 3, 2); mx = np.array([r[0] for r in rows]); up = np.array([r[1] for r in rows]); lo = np.array([r[2] for r in rows])
        if p["domain"] == "time":
            x, y = s["t"], s["v"]
        else:
            w = np.hanning(len(s["v"])); y = 2 * np.abs(np.fft.rfft((s["v"] - s["v"].mean()) * w)) / w.sum(); x = np.fft.rfftfreq(len(s["v"]), 1 / s["fs"])
        U = np.interp(x, mx, up); L = np.interp(x, mx, lo); bad = (y > U) | (y < L); margin = float(np.min(np.minimum(U - y, y - L)))
        return R.result(kpis=[R.kpi("Sonuç", "GEÇTİ" if not bad.any() else "KALDI", "", "ok" if not bad.any() else "alarm"), R.kpi("İhlal noktası", int(bad.sum())),
                              R.kpi("Min. marj", margin)],
                        charts=[R.line("Maske testi", x, {"sinyal": y, "üst": U, "alt": L}, "t (s)" if p["domain"] == "time" else "f (Hz)")],
                        tables=[R.table("İhlaller", ["Başlangıç", "Bitiş", "Süre"], [list(a) for a in segments(bad, x)][:20])], data={"violations": int(bad.sum()), "margin": margin}, simulated=s["simulated"])
    if tool_id == "statistical":
        x = np.array(nums(p["values"])); n = len(x)
        if n < 3:
            raise ValueError("En az 3 örnek gerekir.")
        m, sd = float(x.mean()), float(x.std(ddof=1)); k = k_tolerance(n, p["cover"], p["conf"])
        lo, hi = m - k * sd, m + k * sd; ok = lo >= p["lsl"] and hi <= p["usl"]
        return R.result(kpis=[R.kpi("Ortalama", m), R.kpi("s", sd), R.kpi("Tolerans faktörü k", k), R.kpi("Tolerans aralığı", f"[{lo:.4f}, {hi:.4f}]"),
                              R.kpi("Karar", "KABUL" if ok else "RED", "", "ok" if ok else "alarm"), R.kpi("Cpk", min(p["usl"] - m, m - p["lsl"]) / (3 * sd))],
                        data={"k": k, "lo": lo, "hi": hi, "accept": bool(ok)}, notes=[f"Normal dağılım varsayımıyla %{p['conf'] * 100:.0f} güvenle popülasyonun %{p['cover'] * 100:.1f}'ini kapsayan aralık spesifikasyon içinde olmalı."])
    if tool_id == "multichannel":
        a = ctx.signal(p); b = ctx.signal(p, "source2"); env = {}
        for nm, s in (("a", a), ("b", b)):
            env.update({f"{nm}_rms": rms(s["v"]), f"{nm}_peak": float(np.max(np.abs(s["v"]))), f"{nm}_mean": float(s["v"].mean()), f"{nm}_freq": peak_freq(s["v"], s["fs"])})
        ok = bool(safe_expr(p["cond"])(**env))
        return R.result(kpis=[R.kpi("Koşul", "SAĞLANDI" if ok else "SAĞLANMADI", "", "ok" if ok else "alarm")], tables=[R.table("Kanal değişkenleri", ["Ad", "Değer"], [[k, v] for k, v in env.items()])],
                        data={"ok": ok, "vars": env}, simulated=True)
    if tool_id == "history":
        st = ctx.store("acceptance_history")
        if p["action"] == "add":
            st.add({"specimen": p["specimen"], "rms": p["rms"], "peak": p["peak"], "passed": bool(p["passed"])})
        rows = st.all()
        if not rows:
            return R.result(kpis=[R.kpi("Kayıt", 0)], notes=["Geçmiş boş."], data={"n": 0})
        r = np.array([x["rms"] for x in rows]); z = (r - r.mean()) / (r.std() or 1)
        return R.result(kpis=[R.kpi("Kayıt", len(rows)), R.kpi("Geçme oranı", sum(x["passed"] for x in rows) / len(rows) * 100, "%")],
                        tables=[R.table("Numune karşılaştırma", ["Zaman", "Numune", "RMS", "Tepe", "Sonuç", "RMS z-skoru"],
                                        [[x["created"], x["specimen"], x["rms"], x["peak"], "GEÇTİ" if x["passed"] else "KALDI", float(zz)] for x, zz in zip(rows, z)])],
                        data={"n": len(rows)})
    raise KeyError(tool_id)
