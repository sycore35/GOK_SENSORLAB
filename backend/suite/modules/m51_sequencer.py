"""51 — Automated Test Sequencer (JSON adım yorumlayıcısı; sanal saat, sanal cihaz)."""
import json

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules._common3 import feats, html_table, peak_freq, rms, safe_expr, tool, write_html

MAX_STEPS = 3000
STEP_TYPES = {"set", "measure", "wait", "if", "loop", "while", "check", "command", "trigger", "stop", "try", "repeat_until"}

SAMPLE = {
    "name": "ornek_dizi", "timeout_s": 30,
    "steps": [
        {"type": "command", "device": "valve1", "cmd": "OPEN"},
        {"type": "wait", "seconds": 0.5},
        {"type": "loop", "count": 3, "var": "i", "steps": [
            {"type": "measure", "name": "a", "source": "gen:sine", "freq": 50, "amp": 1.0, "noise": 0.01, "duration": 0.5, "fs": 2000},
            {"type": "check", "name": "RMS limiti", "expr": "a_rms < 0.8 and a_rms > 0.6", "on_fail": "continue"}]},
        {"type": "if", "cond": "a_freq > 49 and a_freq < 51",
         "then": [{"type": "set", "var": "sonuc", "value": "1"}], "else": [{"type": "set", "var": "sonuc", "value": "0"}]},
        {"type": "check", "name": "Frekans", "expr": "sonuc == 1", "on_fail": "abort"},
        {"type": "command", "device": "valve1", "cmd": "CLOSE"}]}

MODULE = {
    "id": 51, "slug": "sequencer", "name": "Automated Test Sequencer", "tr": "Otomatik test dizilimi", "category": "automation",
    "summary": "JSON adım listesi yorumlayıcısı: ölçüm, bekleme, koşul, döngü, eşik, hata dalı, güvenli durdurma, rapor ve sürümleme.",
    "features": feats(
        "plan:Visual Test Sequence Editor; plan:Drag & Drop Steps; Start/Stop Actions; Measurement Actions; Wait/Delay; "
        "If/Else Conditions; Loops; Repetitions; Threshold-based Actions; Multi-channel Conditions; Trigger-based Actions; "
        "hw:Device Commands; Test Timeout; Error Handling; Failure Branches; Safe Stop; Automatic Report Generation; "
        "Test Sequence Save/Load; Test Sequence Versioning"),
    "tools": [
        tool("run", "Diziyi çalıştır",
             [P.text("name", "Kayıtlı dizi adı (boşsa metin)", ""), P.text("sequence", "Dizi (JSON)", json.dumps(SAMPLE, ensure_ascii=False, indent=1), True),
              P.bool("report", "Rapor yaz (HTML)", False)], mutates=True),
        tool("validate", "Diziyi doğrula (çalıştırmadan)", [P.text("sequence", "Dizi (JSON)", json.dumps(SAMPLE, ensure_ascii=False), True)]),
        tool("save", "Diziyi kaydet (otomatik sürüm)", [P.text("name", "Ad", "ornek_dizi"), P.text("sequence", "Dizi (JSON)", json.dumps(SAMPLE, ensure_ascii=False), True)], mutates=True),
        tool("load", "Kayıtlı dizileri ve sürümleri listele / yükle", [P.text("name", "Ad (boşsa liste)", ""), P.int("version", "Sürüm (0=son)", 0, 0, 10000)]),
    ],
}


class Abort(Exception):
    pass


class Runner:
    def __init__(self, ctx, timeout):
        self.ctx = ctx; self.vars = {}; self.log = []; self.t = 0.0; self.n = 0; self.timeout = timeout
        self.checks = []; self.devices = {}; self.status = "TAMAM"

    def emit(self, kind, msg, ok=None):
        self.log.append([round(self.t, 3), kind, msg, "" if ok is None else ("GEÇTİ" if ok else "KALDI")])

    def ev(self, expr):
        return safe_expr(expr)(**{k: v for k, v in self.vars.items()})

    def tick(self, dt):
        self.t += dt
        if self.t > self.timeout:
            raise Abort(f"Test zaman aşımı ({self.timeout} s sanal süre)")

    def run_steps(self, steps):
        for s in steps:
            self.n += 1
            if self.n > MAX_STEPS:
                raise Abort("Adım sınırı aşıldı (sonsuz döngü koruması)")
            self.step(s)

    def measure(self, s):
        src = s.get("source", "gen:sine")
        prm = {k: s[k] for k in ("freq", "amp", "noise", "fs", "duration", "offset", "seed") if k in s}
        sg = self.ctx.signal({"source": src, **prm}); v = sg["v"]
        pf = peak_freq(v, sg["fs"])
        try:
            r = self.ctx.call("fft", "spectrum", {"source": src, **prm, "scale": "lin"})
            pf = float(r["kpis"][0]["value"] or pf)
        except Exception:
            pass
        n = s.get("name", "m"); met = {"rms": rms(v - np.mean(v)), "mean": float(np.mean(v)), "peak": float(np.max(np.abs(v))),
                                      "pp": float(np.ptp(v)), "freq": pf}
        for k, x in met.items():
            self.vars[f"{n}_{k}"] = x
        self.vars[n] = met[s.get("metric", "rms")]
        self.tick(float(sg["t"][-1]) if len(sg["t"]) else 0)
        self.emit("ölçüm", f"{n}: rms={met['rms']:.4g} f={pf:.4g} Hz" + (" (sentetik)" if sg["simulated"] else ""))

    def step(self, s):
        t = s.get("type")
        if t not in STEP_TYPES:
            raise ValueError(f"Bilinmeyen adım türü: {t}")
        if t == "set":
            self.vars[s["var"]] = float(self.ev(str(s["value"]))); self.emit("atama", f"{s['var']} = {self.vars[s['var']]}")
        elif t == "measure":
            self.measure(s)
        elif t == "wait":
            self.tick(float(s.get("seconds", 0))); self.emit("bekle", f"{s.get('seconds', 0)} s (sanal)")
        elif t == "if":
            c = bool(self.ev(s["cond"])); self.emit("koşul", f"{s['cond']} → {c}")
            self.run_steps(s.get("then", []) if c else s.get("else", []))
        elif t == "loop":
            for i in range(int(s.get("count", 1))):
                self.vars[s.get("var", "i")] = i; self.run_steps(s.get("steps", []))
        elif t in ("while", "repeat_until"):
            for _ in range(int(s.get("max", 100))):
                c = bool(self.ev(s["cond"]))
                if (t == "while" and not c) or (t == "repeat_until" and c and _ > 0):
                    break
                self.run_steps(s.get("steps", []))
            else:
                raise Abort("Döngü üst sınırına ulaşıldı")
        elif t == "check":
            ok = bool(self.ev(s["expr"])); self.checks.append((s.get("name", s["expr"]), ok)); self.emit("kontrol", f"{s.get('name', '')}: {s['expr']}", ok)
            if not ok:
                self.status = "KALDI"
                if s.get("on_fail") == "abort":
                    raise Abort(f"Kontrol başarısız: {s.get('name', s['expr'])}")
                if s.get("fail_steps"):
                    self.run_steps(s["fail_steps"])
        elif t == "command":
            self.devices[s["device"]] = s["cmd"]; self.emit("komut", f"{s['device']} ← {s['cmd']} (sanal cihaz)")
        elif t == "trigger":
            sg = self.ctx.signal({"source": s.get("source", "gen:square"), **{k: s[k] for k in ("freq", "amp", "fs", "duration") if k in s}})
            idx = np.where(sg["v"] >= float(s.get("level", 0.5)))[0]
            if not len(idx):
                raise Abort("Tetik oluşmadı (zaman aşımı)")
            self.vars["trigger_t"] = float(sg["t"][idx[0]]); self.tick(self.vars["trigger_t"]); self.emit("tetik", f"t={self.vars['trigger_t']:.4f} s")
        elif t == "stop":
            raise Abort("Kullanıcı durdurma adımı")
        elif t == "try":
            try:
                self.run_steps(s.get("steps", []))
            except (ValueError, ZeroDivisionError) as e:
                self.emit("hata", str(e)); self.status = "HATA→DAL"; self.run_steps(s.get("on_error", []))


def parse(text):
    try:
        d = json.loads(text)
    except ValueError as e:
        raise ValueError(f"Dizi JSON değil: {e}")
    if isinstance(d, list):
        d = {"name": "adsiz", "steps": d}
    if not isinstance(d, dict) or not isinstance(d.get("steps"), list):
        raise ValueError("Dizi {'steps': [...]} biçiminde olmalı.")
    return d


def check_steps(steps, errs, path="steps"):
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or s.get("type") not in STEP_TYPES:
            errs.append(f"{path}[{i}]: geçersiz adım türü"); continue
        t = s["type"]
        for k in ("cond", "expr", "value"):
            if k in s and t in ("if", "while", "repeat_until", "check", "set"):
                try:
                    safe_expr(str(s[k]))
                except ValueError as e:
                    errs.append(f"{path}[{i}].{k}: {e}")
        if t == "set" and "var" not in s:
            errs.append(f"{path}[{i}]: 'var' eksik")
        if t == "command" and not ("device" in s and "cmd" in s):
            errs.append(f"{path}[{i}]: 'device' ve 'cmd' gerekli")
        for k in ("steps", "then", "else", "on_error", "fail_steps"):
            if isinstance(s.get(k), list):
                check_steps(s[k], errs, f"{path}[{i}].{k}")


def run(tool_id, p, ctx):
    if tool_id == "validate":
        d = parse(p["sequence"]); errs = []; check_steps(d["steps"], errs)
        return R.result(kpis=[R.kpi("Üst düzey adım", len(d["steps"])), R.kpi("Hata", len(errs), "", "alarm" if errs else "ok")],
                        tables=[R.table("Sorunlar", ["Açıklama"], [[e] for e in errs])] if errs else [], data={"errors": errs},
                        notes=["Doğrulama geçti."] if not errs else [])
    if tool_id in ("save", "load"):
        st = ctx.store("sequences"); rows = st.all()
        if tool_id == "save":
            d = parse(p["sequence"]); errs = []; check_steps(d["steps"], errs)
            if errs:
                raise ValueError("Dizi geçersiz: " + "; ".join(errs[:3]))
            ver = 1 + max([r["version"] for r in rows if r["name"] == p["name"]] or [0])
            st.add({"name": p["name"], "version": ver, "sequence": d})
            return R.result(kpis=[R.kpi("Ad", p["name"]), R.kpi("Sürüm", ver)], data={"version": ver})
        if not p["name"]:
            names = sorted({r["name"] for r in rows})
            return R.result(kpis=[R.kpi("Kayıtlı dizi", len(names))], tables=[R.table("Diziler", ["Ad", "Son sürüm", "Sürüm sayısı"],
                            [[n, max(r["version"] for r in rows if r["name"] == n), sum(r["name"] == n for r in rows)] for n in names])], data={"n": len(names)})
        c = [r for r in rows if r["name"] == p["name"] and (not p["version"] or r["version"] == p["version"])]
        if not c:
            raise ValueError("Dizi/sürüm bulunamadı.")
        r = max(c, key=lambda x: x["version"])
        return R.result(kpis=[R.kpi("Sürüm", r["version"])], notes=[json.dumps(r["sequence"], ensure_ascii=False)], data={"sequence": r["sequence"], "version": r["version"]})
    if tool_id == "run":
        if p["name"]:
            c = [r for r in ctx.store("sequences").all() if r["name"] == p["name"]]
            if not c:
                raise ValueError("Kayıtlı dizi bulunamadı.")
            d = max(c, key=lambda x: x["version"])["sequence"]
        else:
            d = parse(p["sequence"])
        errs = []; check_steps(d["steps"], errs)
        if errs:
            raise ValueError("Dizi geçersiz: " + "; ".join(errs[:3]))
        rn = Runner(ctx, float(d.get("timeout_s", 60)))
        try:
            rn.run_steps(d["steps"])
        except Abort as e:
            rn.status = "DURDURULDU" if "durdurma" in str(e) else "İPTAL"; rn.emit("iptal", str(e))
            for dev in rn.devices:                # güvenli durdurma: sanal çıkışlar güvenli konuma
                rn.devices[dev] = "SAFE"
            rn.emit("güvenli durdurma", "tüm sanal cihazlar güvenli konuma alındı")
        except (ValueError, ZeroDivisionError) as e:
            rn.status = "HATA"; rn.emit("hata", str(e))
        n_ok = sum(1 for _, ok in rn.checks if ok)
        ctx.store("sequencer_runs").add({"name": d.get("name"), "status": rn.status, "checks": len(rn.checks), "passed": n_ok, "virtual_s": rn.t})
        res = R.result(kpis=[R.kpi("Durum", rn.status, "", "ok" if rn.status == "TAMAM" else "alarm"), R.kpi("Kontrol", f"{n_ok}/{len(rn.checks)}"),
                             R.kpi("Sanal süre", rn.t, "s"), R.kpi("Adım", rn.n)],
                       tables=[R.table("Yürütme günlüğü", ["t (s)", "Tür", "Ayrıntı", "Sonuç"], rn.log), R.table("Değişkenler", ["Ad", "Değer"], [[k, v] for k, v in rn.vars.items()])],
                       data={"status": rn.status, "checks": rn.checks, "vars": rn.vars, "devices": rn.devices, "steps": rn.n}, simulated=True,
                       notes=["Zaman sanaldır (bekleme gerçek süre harcamaz). Cihaz komutları sanal cihaza gider; fiziksel cihaz sürücüsü yok."])
        if p["report"]:
            body = html_table(["t", "Tür", "Ayrıntı", "Sonuç"], rn.log) + f"<p>Durum: {rn.status}</p>"
            path = write_html("reports", "sequence_" + str(d.get("name", "x")), f"Test Dizisi Raporu: {d.get('name')}", body)
            res["notes"].append(f"Rapor yazıldı: {path}")
        return res
    raise KeyError(tool_id)
