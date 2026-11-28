"""m01-m19 ortak yardımcılar: seri paket üretimi/ayrıştırma, sanal UART bağlantı simülasyonu, yardımcı ölçümler."""
import numpy as np

_PARSER = None


def xor_cs(body: str) -> int:
    c = 0
    for ch in body.encode():
        c ^= ch
    return c


def make_packet(seq: int, ts_us: int, piezo: float, hall: float) -> bytes:
    """ESP32 'S2' çerçevesi (docs/SERIAL_PROTOCOL.md) + NMEA tarzı XOR sağlama '*HH' (bu modüllerin eklentisi)."""
    body = f"S2,{seq},{ts_us},{piezo:.1f},{hall:.1f}"
    return f"{body}*{xor_cs(body):02X}\n".encode()


def parse_packet(raw: bytes):
    """-> dict(seq, ts_us, piezo, hall, crc_ok) veya None. Ayrıştırma esp32_hall.ESP32HallSource._parse_line ile."""
    global _PARSER
    try:
        line = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return None
    crc_ok = None
    if "*" in line:
        body, cs = line.rsplit("*", 1)
        try:
            crc_ok = xor_cs(body) == int(cs, 16)
        except ValueError:
            crc_ok = False
        line = body
    if _PARSER is None:
        from backend.acquisition.esp32_hall import ESP32HallSource
        _PARSER = ESP32HallSource()
    d = _PARSER._parse_line(line)
    if not d:
        return None
    return {"seq": int(d["device_seq"]), "ts_us": int(d["device_ts_us"]), "piezo": d["raw_piezo_mv"],
            "hall": d["raw_hall_mv"], "crc_ok": crc_ok}


def typical_packet_bytes(seq=100000, ts_us=100000000) -> int:
    return len(make_packet(seq, ts_us, 1650.0, 2512.5))


def simulate_link(fs=1000.0, baud=460800, duration=2.0, buf_bytes=256, loss_p=0.0, corrupt_p=0.0, dup_p=0.0,
                  jitter_us=0.0, latency_us=0.0, seed=1, frame_bits=10, start_seq=0):
    """Sanal UART hattı: her 1/fs'de bir paket üretilir, hat baud/frame_bits bayt/s ile boşalır, TX tamponu
    buf_bytes'tan fazla dolarsa paket düşer (taşma). Ek olarak rastgele kayıp/bozulma/çift paket."""
    rng = np.random.default_rng(seed)
    rate = baud / frame_bits
    n = int(fs * duration)
    backlog, t_prev = 0.0, 0.0
    rx, dropped_buf, lat, usage = [], 0, [], []
    for i in range(n):
        t = i / fs
        backlog = max(0.0, backlog - (t - t_prev) * rate); t_prev = t
        ts = int(round(t * 1e6 + (rng.normal(0, jitter_us) if jitter_us else 0)))
        pkt = make_packet(start_seq + i, ts, 1650 + 500 * np.sin(2 * np.pi * 50 * t), 2512.5 + 20 * np.sin(2 * np.pi * 5 * t))
        if backlog + len(pkt) > buf_bytes:
            dropped_buf += 1; usage.append(backlog)
            continue
        backlog += len(pkt); usage.append(backlog)
        t_arr = t + backlog / rate + latency_us * 1e-6
        lat.append(backlog / rate)
        if rng.random() < loss_p:
            continue
        data = pkt
        if rng.random() < corrupt_p:
            b = bytearray(pkt); k = int(rng.integers(3, len(b) - 4)); b[k] = (b[k] + 1) % 256 or 65; data = bytes(b)
        rx.append((t_arr, data))
        if rng.random() < dup_p:
            rx.append((t_arr + 1e-4, data))
    return {"n_sent": n, "rx": rx, "dropped_buffer": dropped_buf, "pkt_bytes": len(pkt), "rate_Bps": rate,
            "latency_s": np.array(lat), "usage": np.array(usage)}


def analyze_rx(rx):
    """Alınan (t_arr, bayt) listesi -> alınan/kayıp/çift/CRC hatası/seq boşlukları."""
    seqs, crc_bad, bad_parse, arr, ts = [], 0, 0, [], []
    for t_arr, raw in rx:
        d = parse_packet(raw)
        if d is None:
            bad_parse += 1; continue
        if d["crc_ok"] is False:
            crc_bad += 1; continue
        seqs.append(d["seq"]); arr.append(t_arr); ts.append(d["ts_us"])
    seqs = np.array(seqs, dtype=int)
    seen, dups, last, gaps, missing = set(), 0, None, [], 0
    for s in seqs:
        if s in seen:
            dups += 1; continue
        seen.add(s)
        if last is not None and s > last + 1:
            gaps.append((int(last) + 1, int(s) - 1)); missing += int(s - last - 1)
        last = s if last is None else max(last, s)
    return {"received": len(seen), "dups": dups, "crc_bad": crc_bad, "bad_parse": bad_parse, "missing": missing,
            "gaps": gaps, "arr": np.array(arr), "ts_us": np.array(ts), "seqs": seqs}


def sig(ctx, p, key="source"):
    return ctx.signal(p, key)


def status_of(ok, warn=False):
    return "ok" if ok else ("warn" if warn else "alarm")
