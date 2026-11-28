"""16 — Serial Communication Monitor (sanal bayt akışı; ayrıştırıcı: backend/acquisition/esp32_hall.py)."""
import re

import numpy as np

from backend.suite.contract import P, R
from backend.suite.modules import _daq

BAUDS = [9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600, 1000000, 2000000]
TYPE_RE = {"int": r"[-+]?\d+", "float": r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", "hex": r"[0-9A-Fa-f]+", "str": r"[^,\*\r\n]*"}

MODULE = {
    "id": 16, "slug": "serial", "name": "Serial Communication Monitor", "tr": "Seri haberleşme monitörü", "category": "live",
    "summary": "COM port keşfi, baud/8N1 yapılandırma, ham/ASCII/HEX/ikili görüntüleyiciler, paket sayacı, sıra no, sağlama, zamanlama, kayıp tahmini ve özel ayrıştırıcı.",
    "features": ["COM Port Discovery", "Baud Rate Selection", "hw:UART Monitoring", "8N1 / Custom Serial Configuration", "Raw Byte Viewer",
                 "ASCII Viewer", "HEX Viewer", "Binary Viewer", "Packet Viewer", "Packet Counter", "Sequence Number Monitoring", "CRC Status",
                 "Packet Timing", "Packet Loss Estimation", "hw:Connection Status", "Reconnection", "Communication Log", "RX/TX Statistics",
                 "Serial Latency", "Communication Throughput", "Custom Packet Parser"],
    "tools": [
        {"id": "monitor", "title": "Sanal UART akışı: görüntüleyiciler ve istatistik",
         "params": [P.sel("view", "Görünüm", [("ascii", "ASCII"), ("hex", "HEX"), ("binary", "Binary"), ("raw", "Raw bayt"), ("packet", "Packet")], "ascii"),
                    P.sel("baud", "Baud", [(str(b), str(b)) for b in BAUDS], "460800"), P.int("data_bits", "Veri biti", 8, 5, 9), P.sel("parity", "Parite", [("N", "Yok"), ("E", "Çift"), ("O", "Tek")], "N"),
                    P.sel("stop", "Stop biti", [("1", "1"), ("2", "2")], "1"), P.num("fs", "Paket hızı", 500, 1, 5000, "Hz"), P.num("duration", "Süre", 1, 0.1, 5, "s"),
                    P.num("loss_pct", "Hat kaybı", 0.5, 0, 50, "%"), P.num("crc_pct", "Bozuk paket", 0.3, 0, 20, "%"), P.int("rows", "Gösterilecek satır", 12, 1, 200),
                    P.int("tx_bytes", "Gönderilen (TX) bayt", 20, 0, 100000)]},
        {"id": "ports", "title": "COM port keşfi ve baud seçimi",
         "params": [P.int("data_bits", "Veri biti", 8, 5, 9), P.sel("parity", "Parite", [("N", "Yok"), ("E", "Çift"), ("O", "Tek")], "N"), P.sel("stop", "Stop biti", [("1", "1"), ("2", "2")], "1"),
                    P.int("pkt_bytes", "Paket baytı", 37, 1, 4096)]},
        {"id": "parser", "title": "Özel paket ayrıştırıcı",
         "params": [P.text("template", "Şablon", "S2,{seq:int},{ts:int},{piezo:float},{hall:float}*{cs:hex}"),
                    P.text("text", "Ham satırlar", "S2,1,1000,1650.0,2512.5*5A\nS2,2,2000,1651.2,2512.9*00\nS2,x,3000,1,2\nS2,3,3000,1652.0,2513.1*4F", True),
                    P.bool("check_xor", "XOR sağlamayı doğrula", True)]},
        {"id": "log", "title": "İletişim günlüğü, yeniden bağlanma ve verim",
         "params": [P.num("duration", "Süre", 5, 1, 60, "s"), P.num("drop_at", "Bağlantı kopma anı", 2, 0, 60, "s"), P.num("drop_len", "Kopukluk süresi", 1, 0, 30, "s"),
                    P.num("backoff_s", "İlk yeniden deneme", 0.25, 0.01, 10, "s"), P.int("baud", "Baud", 115200, 1200, 4000000), P.num("fs", "Paket hızı", 100, 1, 2000, "Hz")]},
    ],
}


def frame_bits(data_bits, parity, stop):
    return 1 + int(data_bits) + (0 if parity == "N" else 1) + int(stop)


def compile_template(tpl):
    names, rx, pos = [], "", 0
    for m in re.finditer(r"\{(\w+):(int|float|hex|str)\}", tpl):
        rx += re.escape(tpl[pos:m.start()]) + f"(?P<{m.group(1)}>{TYPE_RE[m.group(2)]})"; names.append((m.group(1), m.group(2))); pos = m.end()
    rx += re.escape(tpl[pos:])
    if not names:
        raise ValueError("Şablonda en az bir {ad:tür} alanı olmalı (int, float, hex, str).")
    return re.compile("^" + rx + "$"), names


def _view(raw, kind, n):
    out = []
    for i in range(0, min(len(raw), n * 16), 16):
        ch = raw[i:i + 16]
        if kind == "hex":
            out.append([i, " ".join(f"{b:02X}" for b in ch)])
        elif kind == "binary":
            out.append([i, " ".join(f"{b:08b}" for b in ch[:6])])
        elif kind == "raw":
            out.append([i, str(list(ch))])
        else:
            out.append([i, "".join(chr(b) if 32 <= b < 127 else "." for b in ch)])
    return out[:n]


def run(tool, p, ctx):
    if tool == "monitor":
        baud = int(p["baud"]); fb = frame_bits(p["data_bits"], p["parity"], p["stop"])
        lk = _daq.simulate_link(p["fs"], baud, p["duration"], 512, p["loss_pct"] / 100, p["crc_pct"] / 100, 0.0, frame_bits=fb, seed=4)
        a = _daq.analyze_rx(lk["rx"]); raw = b"".join(r for _, r in lk["rx"][:400])
        lost = lk["n_sent"] - a["received"]; arr = np.diff(a["arr"]) if len(a["arr"]) > 2 else np.array([0.0])
        total_b = sum(len(r) for _, r in lk["rx"]); rate = baud / fb
        if p["view"] == "packet":
            rows = []
            for _, r in lk["rx"][:int(p["rows"])]:
                d = _daq.parse_packet(r)
                rows.append([d["seq"], d["ts_us"], d["piezo"], d["hall"], {True: "OK", False: "HATALI", None: "yok"}[d["crc_ok"]]] if d else ["?", "", "", "", "AYRIŞTIRILAMADI"])
            tb = R.table("Packet Viewer", ["seq", "ts_us", "piezo mV", "hall mV", "sağlama"], rows)
        else:
            tb = R.table({"ascii": "ASCII", "hex": "HEX", "binary": "Binary", "raw": "Raw"}[p["view"]] + " görüntüleyici", ["ofset", "veri"], _view(raw, p["view"], int(p["rows"])))
        return R.result(
            kpis=[R.kpi("Bağlantı", "sanal hat açık", "", "ok"), R.kpi("Çerçeve", f"{p['data_bits']}{p['parity']}{p['stop']}", f"{fb} bit/bayt"), R.kpi("Bayt hızı", rate, "B/s"),
                  R.kpi("Paket (geçerli)", a["received"]), R.kpi("Sıra no boşluğu", a["missing"], "", "ok" if not a["missing"] else "warn"),
                  R.kpi("CRC (sağlama) hatası", a["crc_bad"], "", "ok" if not a["crc_bad"] else "alarm"), R.kpi("Kayıp tahmini", 100 * lost / lk["n_sent"], "%"),
                  R.kpi("Paket aralığı", f"{arr.mean() * 1e3:.3f} ± {arr.std() * 1e3:.3f}", "ms"), R.kpi("RX", total_b, "B"), R.kpi("TX", int(p["tx_bytes"]), "B"),
                  R.kpi("Gecikme (kuyruk)", float(lk["latency_s"].mean() * 1e3) if len(lk["latency_s"]) else 0, "ms"),
                  R.kpi("Verim", total_b / p["duration"], "B/s", "ok" if total_b / p["duration"] <= rate else "alarm")],
            tables=[tb], notes=["Veri sanal bir ESP32 'S2' akışıdır (docs/SERIAL_PROTOCOL.md); gerçek COM portunu izlemek donanım gerektirir."], simulated=True)
    if tool == "ports":
        from backend.acquisition.esp32_hall import ESP32HallSource
        try:
            ports = ESP32HallSource.list_available_ports()
        except Exception:
            ports = []
        fb = frame_bits(p["data_bits"], p["parity"], p["stop"])
        rows = [[b, b / fb, b / fb / p["pkt_bytes"], "evet" if b / fb / p["pkt_bytes"] >= 1000 else "hayır"] for b in BAUDS]
        return R.result(kpis=[R.kpi("Bulunan port", len(ports)), R.kpi("Çerçeve bit sayısı", fb)],
                        tables=[R.table("COM portlar", ["Port", "Açıklama", "HWID"], [[x.get("port") or x.get("device"), x.get("description", ""), x.get("hardware_id", "")] for x in ports]),
                                R.table(f"Baud seçimi (paket {p['pkt_bytes']} B)", ["Baud", "Bayt/s", "Azami paket/s", "1 kHz'e yeter"], rows)],
                        notes=["Port yoksa tablo boştur (cihaz bağlı değil)."])
    if tool == "parser":
        rx, names = compile_template(str(p["template"])); rows, bad, xor_bad = [], 0, 0
        for ln in str(p["text"]).splitlines():
            ln = ln.strip()
            if not ln:
                continue
            m = rx.match(ln)
            if not m:
                bad += 1; rows.append([ln, "UYUŞMADI"] + [""] * (len(names))); continue
            vals = []
            for n, t in names:
                s = m.group(n); vals.append(int(s) if t == "int" else float(s) if t == "float" else int(s, 16) if t == "hex" else s)
            note = "ok"
            if p["check_xor"] and "*" in ln:
                body, cs = ln.rsplit("*", 1)
                try:
                    if _daq.xor_cs(body) != int(cs, 16):
                        note = "SAĞLAMA HATALI"; xor_bad += 1
                except ValueError:
                    note = "SAĞLAMA BİÇİMİ"; xor_bad += 1
            rows.append([ln, note] + vals)
        return R.result(kpis=[R.kpi("Satır", len(rows)), R.kpi("Ayrışan", len(rows) - bad), R.kpi("Uyuşmayan", bad, "", "ok" if not bad else "warn"), R.kpi("Sağlama hatası", xor_bad, "", "ok" if not xor_bad else "alarm")],
                        tables=[R.table("Ayrıştırılan paketler", ["Satır", "Durum"] + [n for n, _ in names], rows)])
    if tool == "log":
        fs, dur = p["fs"], p["duration"]; n = int(fs * dur); ev = [[0.0, "bağlandı"]]; rx = np.zeros(int(dur * 10) + 1)
        t_ok = lambda t: not (p["drop_at"] <= t < p["drop_at"] + p["drop_len"])
        for i in range(n):
            t = i / fs
            if t_ok(t):
                rx[int(t * 10)] += _daq.typical_packet_bytes()
        if p["drop_len"] > 0 and p["drop_at"] < dur:
            ev.append([p["drop_at"], "bağlantı koptu (zaman aşımı)"]); t = p["drop_at"]; w = p["backoff_s"]; k = 0
            while t < p["drop_at"] + p["drop_len"]:
                t += w; k += 1; ev.append([round(t, 3), f"yeniden bağlanma denemesi #{k} ({w:.2f} s sonra)"]); w *= 2
            ev.append([round(t, 3), "yeniden bağlandı"])
        total = float(rx.sum()); rate = p["baud"] / 10
        return R.result(kpis=[R.kpi("Olay", len(ev)), R.kpi("Alınan bayt", total, "B"), R.kpi("Ortalama verim", total / dur, "B/s"), R.kpi("Hat kapasitesi", rate, "B/s")],
                        charts=[R.line("RX hızı (100 ms pencere)", np.arange(len(rx)) / 10, {"bayt/100ms": rx}, "t (s)", "B", kind="step")],
                        tables=[R.table("İletişim günlüğü", ["t (s)", "Olay"], ev)],
                        notes=["Yeniden bağlanma üstel geri çekilmeli sanal simülasyondur; gerçek port yeniden açma donanımla doğrulanmalıdır."], simulated=True)
    raise KeyError(tool)
