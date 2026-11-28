"""54 — Hardware Output & Control Studio (yalnız SANAL çıkışlar, güvenlik kilidi ve sanal tesiste PID)."""
import numpy as np
from scipy import signal as sps

from backend.suite.contract import P, R
from backend.suite.modules._common3 import feats, step_info, tool

# kanal: (alt, üst, güvenli değer, birim, kilit gerektirir)
CH = {"DO1": (0, 1, 0, "", False), "DO2": (0, 1, 0, "", False), "AO1": (0, 10, 0, "V", False), "AO2": (0, 10, 0, "V", False),
      "PWM1": (0, 100, 0, "%", False), "RELAY1": (0, 1, 0, "", True), "VALVE1": (0, 100, 0, "%", True), "MOTOR1": (0, 3000, 0, "dev/dak", True)}
PLANTS = {"motor": ("Motor hız (dev/dak / V)", 250.0, 0.5), "valve": ("Vana konumu (% / %)", 1.0, 2.0), "actuator": ("Eyleyici (mm / V)", 5.0, 0.3), "thermal": ("Isıtıcı (°C / %)", 0.8, 20.0)}

MODULE = {
    "id": 54, "slug": "outputs", "name": "Hardware Output & Control Studio", "tr": "Donanım çıkış ve kontrol stüdyosu", "category": "automation",
    "summary": "Sanal çıkış bankası (limit + güvenlik kilidi + durum günlüğü), PWM/darbe/tarama/DAC dalga biçimleri ve sanal tesiste PID.",
    "features": feats(
        "hw:Digital Output; hw:Analog Output; PWM; hw:DAC; hw:Relay Control; Pulse Generation; Frequency Sweep Output; "
        "hw:External Trigger Output; Synchronized Output; hw:Actuator Control; Motor Setpoints; Valve Control; "
        "Output Monitoring; Output Limits; Safety Interlocks; Output State Logging; Basic PID Control"),
    "tools": [
        tool("command", "Sanal çıkışa komut (limit + kilit)",
             [P.sel("channel", "Kanal", [(k, k) for k in CH], "AO1"), P.num("value", "Değer", 5.0, -1e6, 1e6), P.bool("estop", "Acil durdurma aktif", False),
              P.bool("interlock_ok", "Güvenlik kilidi sağlandı", True)], mutates=True),
        tool("state", "Çıkış izleme ve durum günlüğü", [P.int("limit", "Günlük satırı", 20, 1, 500)]),
        tool("waveform", "Dalga biçimi çıkışı: PWM · darbe · tarama · DAC · eşzamanlı · tetik",
             [P.sel("kind", "Tür", [("pwm", "PWM"), ("pulse", "Darbe"), ("sweep", "Frekans taraması"), ("dac", "DAC niceleme"), ("sync", "Eşzamanlı (faz farklı)"), ("trigger", "Harici tetik")], "pwm"),
              P.num("freq", "Frekans", 100, 0.1, 1e4, "Hz"), P.num("duty", "Görev oranı", 30, 0, 100, "%"), P.num("f2", "Tarama bitiş frekansı", 500, 1, 1e4, "Hz"),
              P.int("bits", "DAC bit", 8, 2, 16), P.num("vref", "DAC referans", 3.3, 0.1, 30, "V"), P.num("phase", "Faz farkı", 90, 0, 360, "°"), P.num("delay_ms", "Tetik gecikmesi", 5, 0, 1000, "ms")]),
        tool("pid", "PID: birinci derece sanal tesis simülasyonu",
             [P.sel("plant", "Tesis", [(k, v[0]) for k, v in PLANTS.items()], "motor"), P.num("kp", "Kp", 0.02, 0, 1e4), P.num("ki", "Ki", 0.1, 0, 1e4), P.num("kd", "Kd", 0.0, 0, 1e4),
              P.num("setpoint", "Hedef", 1000, -1e6, 1e6), P.num("u_max", "Çıkış üst sınırı", 10, 0.01, 1e6), P.num("duration", "Süre", 5, 0.1, 60, "s")]),
    ],
}


def run(tool_id, p, ctx):
    if tool_id == "command":
        lo, hi, safe, u, need_il = CH[p["channel"]]; st = ctx.store("output_log"); val = float(p["value"]); status = "UYGULANDI"; note = []
        if p["estop"] and val != safe:
            val = safe; status = "REDDEDİLDİ (acil durdurma → güvenli değer)"
        elif need_il and not p["interlock_ok"] and val != safe:
            val = safe; status = "REDDEDİLDİ (güvenlik kilidi)"
        else:
            c = min(max(val, lo), hi)
            if c != val:
                status = "KIRPILDI (çıkış limiti)"; note.append(f"{val} → {c}")
            val = c
        st.add({"channel": p["channel"], "value": val, "unit": u, "status": status})
        return R.result(kpis=[R.kpi("Kanal", p["channel"]), R.kpi("Çıkış değeri", val, u), R.kpi("Durum", status, "", "ok" if status == "UYGULANDI" else "warn")],
                        data={"value": val, "status": status}, simulated=True,
                        notes=note + ["Sanal çıkış: fiziksel DO/AO/röle sürülmez (DAQ çıkış sürücüsü gerektirir)."])
    if tool_id == "state":
        rows = ctx.store("output_log").all(); cur = {}
        for r in rows:
            cur[r["channel"]] = r
        return R.result(kpis=[R.kpi("Günlük kaydı", len(rows)), R.kpi("Aktif kanal", len(cur))],
                        tables=[R.table("Mevcut çıkış durumu", ["Kanal", "Değer", "Birim", "Son durum", "Zaman"], [[k, v["value"], v["unit"], v["status"], v["created"]] for k, v in cur.items()]),
                                R.table("Durum günlüğü", ["Zaman", "Kanal", "Değer", "Durum"], [[r["created"], r["channel"], r["value"], r["status"]] for r in rows[-int(p["limit"]):]]),
                                R.table("Limitler ve kilitler", ["Kanal", "Alt", "Üst", "Güvenli", "Kilit"], [[k, v[0], v[1], v[2], "evet" if v[4] else "hayır"] for k, v in CH.items()])],
                        data={"n": len(rows)}, simulated=True)
    if tool_id == "waveform":
        k = p["kind"]; fs = 20000.0; t = np.arange(int(fs * 0.1)) / fs; f = p["freq"]
        pw = lambda ph: (((f * t + ph / 360) % 1) < p["duty"] / 100).astype(float) * 3.3
        if k == "pwm":
            y = pw(0); kp = [R.kpi("Görev oranı (ölçülen)", float(y.mean() / 3.3 * 100), "%"), R.kpi("Ortalama gerilim", float(y.mean()), "V")]; data = {"duty": float(y.mean() / 3.3 * 100)}
        elif k == "pulse":
            w = p["duty"] / 100 / f; y = ((t >= 0.01) & (t < 0.01 + w)).astype(float) * 3.3; kp = [R.kpi("Darbe genişliği", float(y.sum() / fs * 1000 / 3.3), "ms")]; data = {"width_ms": float(y.sum() / fs * 1000 / 3.3)}
        elif k == "sweep":
            y = sps.chirp(t, f, t[-1], p["f2"]); kp = [R.kpi("Başlangıç/bitiş", f"{f} → {p['f2']} Hz")]; data = {"f1": f, "f2": p["f2"]}
        elif k == "dac":
            x = 1.5 * np.sin(2 * np.pi * f * t) + 1.65; lsb = p["vref"] / (2 ** p["bits"]); y = np.clip(np.round(x / lsb), 0, 2 ** p["bits"] - 1) * lsb
            e = y - x; snr = 10 * np.log10(np.mean((x - 1.65) ** 2) / np.mean(e ** 2)); kp = [R.kpi("LSB", float(lsb * 1000), "mV"), R.kpi("SNR (ölçülen)", float(snr), "dB"), R.kpi("SNR (6.02N+1.76 kuramsal, tam skala)", 6.02 * p["bits"] + 1.76, "dB")]
            data = {"lsb": float(lsb), "snr": float(snr)}
        elif k == "sync":
            a = pw(0); b = pw(p["phase"]); ca = np.where(np.diff(a) > 0)[0]; cb = np.where(np.diff(b) > 0)[0]
            dly = [(c - ca[ca < c][-1]) / fs for c in cb if (ca < c).any()]; ph = float(np.mean(dly) * f * 360) if dly else None
            y = a; kp = [R.kpi("Ölçülen faz farkı", ph, "°")]; data = {"phase": ph}
            return R.result(kpis=kp, charts=[R.line("Eşzamanlı çıkışlar", t, {"A": a, "B": b + 4}, "t (s)", "V", "step")], data=data, simulated=True)
        else:
            y = ((t >= p["delay_ms"] / 1000) & (t < p["delay_ms"] / 1000 + 0.001)).astype(float) * 5; i = int(np.argmax(y > 0)); kp = [R.kpi("Tetik gecikmesi", float(t[i] * 1000), "ms")]; data = {"delay_ms": float(t[i] * 1000)}
        return R.result(kpis=kp, charts=[R.line(f"Çıkış: {k}", t, {"V": y}, "t (s)", "V", "step" if k in ("pwm", "pulse", "trigger") else "line")], data=data, simulated=True,
                        notes=["Dalga biçimi yazılımda hesaplanır; fiziksel çıkış için DAQ/DAC donanımı gerekir."])
    if tool_id == "pid":
        name, K, tau = PLANTS[p["plant"]]; dt = 0.001; n = int(p["duration"] / dt); y = 0.0; integ = 0.0; prev = 0.0; ys = []; us = []
        for i in range(n):
            e = p["setpoint"] - y; d = (e - prev) / dt if i else 0.0
            u_raw = p["kp"] * e + p["ki"] * integ + p["kd"] * d; u = min(max(u_raw, 0.0), p["u_max"])
            if u == u_raw or (u_raw > p["u_max"] and e < 0) or (u_raw < 0 and e > 0):   # koşullu integrasyon (anti-windup)
                integ += e * dt
            y += dt * (K * u - y) / tau; prev = e; ys.append(y); us.append(u)
        t = np.arange(n) * dt; ys = np.array(ys)
        try:
            si = step_info(t, ys)
        except ValueError:
            si = {"overshoot_pct": 0.0, "settling": None, "rise": None}
        sse = float(p["setpoint"] - ys[-1])
        return R.result(kpis=[R.kpi("Aşım", si["overshoot_pct"], "%"), R.kpi("Yükselme (10–90)", si["rise"], "s"), R.kpi("Yerleşme (%2)", si["settling"], "s"), R.kpi("Kalıcı hal hatası", sse)],
                        charts=[R.line("Tesis çıkışı", t, {"y": ys, "hedef": np.full(n, p["setpoint"])}, "t (s)"), R.line("Denetleyici çıkışı", t, {"u": np.array(us)}, "t (s)")],
                        data={"sse": sse, "overshoot": si["overshoot_pct"], "final": float(ys[-1])}, simulated=True,
                        notes=[f"Tesis: {name}, K={K}, τ={tau} s (birinci derece). Gerçek vana/motor için donanım geri beslemesi gerekir."])
    raise KeyError(tool_id)
