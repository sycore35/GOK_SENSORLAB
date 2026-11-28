"""17 — Protocol Analyzer (hex/bit metin girdisi üzerinde gerçek kod çözücüler)."""
import re
import struct

import numpy as np

from backend.suite.contract import P, R

PROTOS = [("uart", "UART"), ("rs232", "RS-232"), ("rs422", "RS-422"), ("rs485", "RS-485"), ("i2c", "I²C"), ("spi", "SPI"), ("can", "CAN"), ("canfd", "CAN FD"),
          ("lin", "LIN"), ("modbus_rtu", "Modbus RTU"), ("modbus_tcp", "Modbus TCP"), ("nmea", "NMEA"), ("j1939", "J1939"), ("sent", "SENT"), ("custom", "Custom Binary Protocol")]
FD_LEN = {9: 12, 10: 16, 11: 20, 12: 24, 13: 32, 14: 48, 15: 64}

def _mk_i2c(byts):
    pts = [(1, 1), (1, 1), (1, 0), (0, 0)]
    for by in byts:
        for b in [(by >> i) & 1 for i in range(7, -1, -1)] + [0]:
            pts += [(0, b), (1, b), (0, b)]
    pts += [(0, 0), (1, 0), (1, 1)]
    return "SCL:" + "".join(str(a) for a, _ in pts) + "\nSDA:" + "".join(str(b) for _, b in pts)


def _mk_spi(word=0xA5):
    bits = [(word >> i) & 1 for i in range(7, -1, -1)]
    return "CS:" + "0" * 19 + "1\nSCLK:0" + "10" * 8 + "000\nMOSI:0" + "".join(f"{b}{b}" for b in bits) + "00\nMISO:" + "0" * 20


_I2C, _SPI = _mk_i2c([0x90, 0x3A]), _mk_spi()
SAMPLE = {
    "modbus_rtu": "01 03 00 00 00 02 C4 0B\n01 03 04 00 0A 00 0B 9B F6\n01 83 02 C0 F1",
    "modbus_tcp": "00 01 00 00 00 06 01 03 00 00 00 02",
    "nmea": "$GPGGA,123519,4807.038,N,01131.000,E,1,08,0.9,545.4,M,46.9,M,,*47\n$GPRMC,123519,A,4807.038,N,01131.000,E,022.4,084.4,230394,003.1,W*6A",
    "can": "7DF#0201050000000000\n123#DEADBEEF",
    "j1939": "18FEF100#FFFFFFFFFFFFFFFF\n0CF00400#0000FF0000000000",
    "canfd": "123##1#112233445566778899AABBCC",
    "lin": "55 C1 01 02 3B",
    "uart": "0 10101010 1 0 01010101 1",
    "rs232": "1 01010101 0 1 10101010 0",
    "rs422": "0 10101010 1", "rs485": "0 11000011 1",
    "i2c": _I2C, "spi": _SPI,
    "sent": "56 15 14 17 12 20 18 13 25",
    "custom": "34 12 00 00 80 3F",
}

MODULE = {
    "id": 17, "slug": "protocols", "name": "Protocol Analyzer", "tr": "Protokol analizörü", "category": "live",
    "summary": "UART/RS-232/422/485, I²C, SPI, CAN/CAN FD/J1939, LIN, Modbus RTU/TCP, NMEA, SENT ve özel ikili protokoller için kod çözme, CRC/parite doğrulama.",
    "features": [*[n for _, n in PROTOS], "Frame Decoder", "Bit-level Analysis", "Frame Timeline", "Address Filtering", "Message Filtering",
                 "Request/Response Analysis", "CRC Verification", "Parity Verification", "Frame Comparison", "Protocol Statistics", "Packet Export",
                 "Protocol Replay", "Multi-protocol Correlation"],
    "tools": [
        {"id": "decode", "title": "Çerçeve kod çözücü, filtre, istatistik ve dışa aktarma",
         "params": [P.sel("protocol", "Protokol", PROTOS, "modbus_rtu"), P.text("frames", "Çerçeveler (satır başına bir; boşsa örnek)", "", True),
                    P.text("address", "Adres/ID filtresi (hex, boş=hepsi)", ""), P.text("message", "Mesaj filtresi (içerir)", ""),
                    P.int("data_bits", "UART veri biti", 8, 5, 9), P.sel("parity", "UART parite", [("N", "Yok"), ("E", "Çift"), ("O", "Tek")], "N"),
                    P.sel("lin_cs", "LIN sağlama", [("enhanced", "Enhanced"), ("classic", "Classic")], "enhanced"), P.text("custom_fmt", "Özel format (struct)", "<HHf")]},
        {"id": "waveform", "title": "Bit düzeyi analiz (UART / I²C / SPI örnek dizileri)",
         "params": [P.sel("protocol", "Protokol", [("uart", "UART"), ("i2c", "I²C"), ("spi", "SPI")], "i2c"), P.text("samples", "Örnek dizisi (satır: AD:0101...)", "", True),
                    P.num("baud", "UART baud / örnek hızı oranı", 1, 0.01, 1000), P.int("data_bits", "Veri biti", 8, 5, 9), P.sel("parity", "Parite", [("N", "Yok"), ("E", "Çift"), ("O", "Tek")], "N"),
                    P.int("cpol", "SPI CPOL", 0, 0, 1), P.int("cpha", "SPI CPHA", 0, 0, 1), P.int("bits_per_word", "SPI kelime biti", 8, 4, 32)]},
        {"id": "compare", "title": "Çerçeve karşılaştırma",
         "params": [P.text("frame_a", "Çerçeve A (hex)", "01 03 00 00 00 02 C4 0B"), P.text("frame_b", "Çerçeve B (hex)", "01 03 00 01 00 02 95 CB")]},
        {"id": "correlate", "title": "İstek/yanıt, çoklu protokol ilintisi ve yeniden oynatma",
         "params": [P.text("modbus", "Modbus RTU (zaman:hex satırları)", "0.000:01 03 00 00 00 02 C4 0B\n0.004:01 03 04 00 0A 00 0B 9B F6\n1.000:01 03 00 00 00 02 C4 0B", True),
                    P.text("can", "CAN (zaman:ID#veri)", "0.0035:123#0A0B\n0.9:123#0C0D\n1.003:123#0A0B", True), P.num("window_ms", "İlinti penceresi", 10, 0.1, 1000, "ms"),
                    P.num("replay_speed", "Yeniden oynatma hızı", 2, 0.1, 100)]},
    ],
}


# ------------------------------------------------------------------ yardımcı kodlar
def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def nmea_cs(body: str) -> int:
    c = 0
    for ch in body:
        c ^= ord(ch)
    return c


def crc15_can(bits):
    crc = 0
    for b in bits:
        nxt = b ^ ((crc >> 14) & 1); crc = (crc << 1) & 0x7FFF
        if nxt:
            crc ^= 0x4599
    return crc


def can_bits(ident, dlc, data, ext=False):
    """SOF + (ID + RTR + IDE + r0 + DLC + data) çerçevesi, CRC için; temel (11 bit) çerçeve."""
    bits = [0] + [(ident >> i) & 1 for i in range(10, -1, -1)] + [0, 0, 0] + [(dlc >> i) & 1 for i in range(3, -1, -1)]
    for by in data:
        bits += [(by >> i) & 1 for i in range(7, -1, -1)]
    return bits


def stuff(bits):
    out, run, last = [], 0, None
    for b in bits:
        out.append(b)
        run = run + 1 if b == last else 1; last = b
        if run == 5:
            out.append(1 - b); last = 1 - b; run = 1
    return out


def lin_pid(i):
    p0 = (i ^ (i >> 1) ^ (i >> 2) ^ (i >> 4)) & 1; p1 = (~((i >> 1) ^ (i >> 3) ^ (i >> 4) ^ (i >> 5))) & 1
    return (i & 0x3F) | (p0 << 6) | (p1 << 7)


def lin_checksum(pid, data, enhanced):
    s = pid if enhanced else 0
    for b in data:
        s += b
        if s > 255:
            s -= 255
    return (~s) & 0xFF


def hexb(s):
    t = re.sub(r"[^0-9A-Fa-f]", " ", s).split()
    try:
        return bytes(int(x, 16) for x in t)
    except ValueError:
        raise ValueError("Geçersiz hex baytı.")


def parity_ok(byte_bits, par_bit, kind):
    ones = sum(byte_bits) + par_bit
    return (ones % 2 == 0) if kind == "E" else (ones % 2 == 1)


# ------------------------------------------------------------------ kod çözücüler  -> (adres, özet, ayrıntı, durum)
def dec_modbus_rtu(raw):
    if len(raw) < 4:
        return "", "çok kısa", "", "HATA"
    ok = crc16_modbus(raw[:-2]) == int.from_bytes(raw[-2:], "little"); a, fn = raw[0], raw[1]; body = raw[2:-2]
    if fn & 0x80:
        s = f"İSTİSNA fn=0x{fn & 0x7F:02X} kod=0x{body[0]:02X}" if body else "İSTİSNA"
    elif fn in (3, 4) and len(body) == 4:
        s = f"İstek: okuma başlangıç={int.from_bytes(body[:2], 'big')} adet={int.from_bytes(body[2:], 'big')}"
    elif fn in (3, 4) and len(body) >= 1 and body[0] == len(body) - 1:
        s = "Yanıt: " + ", ".join(str(int.from_bytes(body[1 + i:3 + i], "big")) for i in range(0, body[0] - 1, 2))
    elif fn == 6 and len(body) == 4:
        s = f"Tek yazma reg={int.from_bytes(body[:2], 'big')} değer={int.from_bytes(body[2:], 'big')}"
    else:
        s = f"fn=0x{fn:02X} veri={body.hex(' ')}"
    return f"{a}", s, f"CRC16 {'OK' if ok else 'HATALI (beklenen ' + format(crc16_modbus(raw[:-2]), '04X') + ')'}", "OK" if ok else "CRC"


def dec_modbus_tcp(raw):
    if len(raw) < 8:
        return "", "çok kısa", "", "HATA"
    tid, pid, ln = struct.unpack(">HHH", raw[:6]); unit, fn = raw[6], raw[7]; ok = pid == 0 and ln == len(raw) - 6
    return f"{unit}", f"TID={tid} fn=0x{fn:02X} veri={raw[8:].hex(' ')}", f"MBAP uzunluk {'OK' if ok else 'UYUŞMUYOR (' + str(ln) + ' vs ' + str(len(raw) - 6) + ')'}", "OK" if ok else "UZUNLUK"


def dec_nmea(line):
    m = re.fullmatch(r"\$([^*]+)\*([0-9A-Fa-f]{2})", line.strip())
    if not m:
        return "", "NMEA biçimi değil", "", "HATA"
    body, cs = m.groups(); ok = nmea_cs(body) == int(cs, 16); f = body.split(",")
    s = f"{f[0]} " + ", ".join(f[1:6])
    return f[0][:2], s, f"XOR {'OK' if ok else 'HATALI (beklenen ' + format(nmea_cs(body), '02X') + ')'}", "OK" if ok else "SAĞLAMA"


def dec_can(line, fd=False):
    m = re.fullmatch(r"([0-9A-Fa-f]+)#{1,2}([0-9A-Fa-f]?)#?([0-9A-Fa-f]*)", line.strip()) if not fd else None
    if fd:
        m2 = re.fullmatch(r"([0-9A-Fa-f]+)##([0-9A-Fa-f])#?([0-9A-Fa-f]*)", line.strip())
        if not m2:
            return "", "CAN FD biçimi: ID##bayraklar#veri", "", "HATA"
        ident = int(m2.group(1), 16); fl = int(m2.group(2), 16); data = bytes.fromhex(m2.group(3)) if len(m2.group(3)) % 2 == 0 else b""
        dlc = len(data) if len(data) <= 8 else min((k for k, v in FD_LEN.items() if v >= len(data)), default=15)
        return f"{ident:X}", f"FD len={len(data)} DLC={dlc} BRS={fl & 1} ESI={(fl >> 1) & 1} veri={data.hex(' ')}", "CRC17/21: plan (hesaplanmadı)", "OK" if len(data) <= 64 else "UZUNLUK"
    ln = line.strip()
    if "#" not in ln:
        return "", "CAN biçimi: ID#veri", "", "HATA"
    i, d = ln.split("#", 1); d = d.lstrip("R")
    try:
        ident = int(i, 16); data = bytes.fromhex(d)
    except ValueError:
        return "", "hex hatalı", "", "HATA"
    if len(data) > 8:
        return f"{ident:X}", "klasik CAN en çok 8 bayt", "", "UZUNLUK"
    ext = len(i) > 3
    if ext:
        return f"{ident:X}", f"29-bit ID, DLC={len(data)}, veri={data.hex(' ')}", "CRC15: genişletilmiş çerçeve için hesaplanmadı", "OK"
    bits = can_bits(ident, len(data), data); crc = crc15_can(bits); sb = len(stuff(bits + [(crc >> k) & 1 for k in range(14, -1, -1)]))
    return f"{ident:X}", f"ID=0x{ident:03X} DLC={len(data)} veri={data.hex(' ')}", f"CRC15=0x{crc:04X}; bit-doldurmalı ≈ {sb + 10 + 3} bit (CRC delim/ACK/EOF/IFS dahil)", "OK"


def dec_j1939(line):
    ln = line.strip(); i, _, d = ln.partition("#")
    try:
        ident = int(i, 16); data = bytes.fromhex(d)
    except ValueError:
        return "", "J1939 biçimi: 29-bit-ID#veri", "", "HATA"
    pri = (ident >> 26) & 7; edp = (ident >> 25) & 1; dp = (ident >> 24) & 1; pf = (ident >> 16) & 0xFF; ps = (ident >> 8) & 0xFF; sa = ident & 0xFF
    pgn = (edp << 17) | (dp << 16) | (pf << 8) | (ps if pf >= 240 else 0); kind = "PDU2 (yayın)" if pf >= 240 else f"PDU1 (hedef={ps})"
    return f"{sa:02X}", f"PGN={pgn} (0x{pgn:05X}) öncelik={pri} SA=0x{sa:02X} {kind} veri={data.hex(' ')}", "", "OK"


def dec_lin(raw, enhanced):
    if len(raw) < 4:
        return "", "çok kısa", "", "HATA"
    off = 1 if raw[0] == 0x55 else 2 if raw[1] == 0x55 else None
    if off is None:
        return "", "senkron 0x55 yok", "", "HATA"
    pid = raw[off]; fid = pid & 0x3F; data = raw[off + 1:-1]; cs = raw[-1]
    pok = lin_pid(fid) == pid; exp = lin_checksum(pid if fid < 0x3C else 0, data, enhanced and fid < 0x3C)
    ok = exp == cs
    return f"{fid:02X}", f"ID=0x{fid:02X} veri={data.hex(' ')}", f"PID parite {'OK' if pok else 'HATALI'}; sağlama {'OK' if ok else 'HATALI (beklenen ' + format(exp, '02X') + ')'}", "OK" if pok and ok else "SAĞLAMA"


def dec_sent(line):
    t = [int(x) for x in line.split()]
    if len(t) < 9:
        return "", "SENT: sync + durum + 6 veri + CRC nibble (≥ 9 sayı) gerekir", "", "HATA"
    nib = t[-8:] if all(0 <= x <= 15 for x in t[-8:]) else [(x - 12) for x in t[-8:]]
    if not all(0 <= x <= 15 for x in nib):
        return "", "nibble 0-15 olmalı", "", "HATA"
    st, data, crc = nib[0], nib[1:7], nib[7]
    c = 5
    for x in data:
        c ^= x
        for _ in range(4):
            c = ((c << 1) ^ 0x1D) & 0x1F if c & 8 else (c << 1) & 0x1F
        c &= 0xF
    return "", f"durum=0x{st:X} veri nibble={data} değer1={data[0] << 8 | data[1] << 4 | data[2]} değer2={data[3] << 8 | data[4] << 4 | data[5]}", \
        f"CRC4 alınan={crc:X} hesaplanan={c:X} (yaklaşık J2716 algoritması; doğrulanmadı)", "OK" if c == crc else "CRC"


def dec_custom(raw, fmt):
    try:
        n = struct.calcsize(fmt)
        if len(raw) < n:
            return "", f"{n} bayt bekleniyordu, {len(raw)} var", "", "UZUNLUK"
        return "", ", ".join(str(round(x, 6) if isinstance(x, float) else x) for x in struct.unpack(fmt, raw[:n])), f"format {fmt}, {n} bayt", "OK"
    except struct.error as e:
        raise ValueError(f"Geçersiz struct formatı: {e}")


def uart_bits(bits, nbits, parity, invert=False):
    b = [int(c) for c in bits if c in "01"]
    if invert:
        b = [1 - x for x in b]
    out, i, per = [], 0, nbits + 1 + (0 if parity == "N" else 1) + 1
    while i < len(b):
        if b[i] == 0 and i + per <= len(b) + 0:
            d = b[i + 1:i + 1 + nbits]; pos = i + 1 + nbits; pb = None; pok = None
            if len(d) < nbits:
                break
            if parity != "N":
                pb = b[pos]; pos += 1; pok = parity_ok(d, pb, parity)
            stop = b[pos] if pos < len(b) else None
            val = sum(x << k for k, x in enumerate(d))
            out.append({"val": val, "pok": pok, "stop_ok": stop == 1, "start": i}); i = pos + 1
        else:
            i += 1
    return out


def dec_uart(line, nbits, parity, invert=False):
    fr = uart_bits(line, nbits, parity, invert)
    if not fr:
        return "", "çerçeve yok", "", "HATA"
    s = " ".join(f"{f['val']:02X}" for f in fr); asc = "".join(chr(f["val"]) if 32 <= f["val"] < 127 else "." for f in fr)
    bad = [i for i, f in enumerate(fr) if f["pok"] is False or not f["stop_ok"]]
    return "", f"{s}  '{asc}'", f"parite {'—' if parity == 'N' else ('OK' if all(f['pok'] for f in fr) else 'HATALI')}; stop {'OK' if all(f['stop_ok'] for f in fr) else 'HATALI'}", "OK" if not bad else "PARİTE/STOP"


def decode_line(proto, line, o):
    line = line.strip()
    if proto == "modbus_rtu":
        return dec_modbus_rtu(hexb(line))
    if proto == "modbus_tcp":
        return dec_modbus_tcp(hexb(line))
    if proto == "nmea":
        return dec_nmea(line)
    if proto == "can":
        return dec_can(line)
    if proto == "canfd":
        return dec_can(line, True)
    if proto == "j1939":
        return dec_j1939(line)
    if proto == "lin":
        return dec_lin(hexb(line), o["lin_cs"] == "enhanced")
    if proto == "sent":
        return dec_sent(line)
    if proto == "custom":
        return dec_custom(hexb(line), o["custom_fmt"])
    if proto in ("uart", "rs232", "rs422", "rs485"):
        return dec_uart(line, int(o["data_bits"]), o["parity"], proto == "rs232")
    raise ValueError(f"Bilinmeyen protokol: {proto}")


def run(tool, p, ctx):
    if tool == "decode":
        proto = p["protocol"]
        if proto in ("i2c", "spi"):      # örnek dizisi protokolleri bit düzeyi araca yönlenir
            return run("waveform", {"protocol": proto, "samples": p["frames"], "baud": 1, "data_bits": 8, "parity": "N", "cpol": 0, "cpha": 0, "bits_per_word": 8}, ctx)
        txt = str(p["frames"]).strip() or SAMPLE[proto]; rows = []
        for i, ln in enumerate(l for l in txt.splitlines() if l.strip()):
            a, s, d, st = decode_line(proto, ln, p)
            rows.append([i + 1, ln.strip()[:60], a, s, d, st])
        flt = [r for r in rows if (not p["address"] or r[2].upper() == str(p["address"]).upper().lstrip("0X").lstrip("0") or r[2].upper() == str(p["address"]).upper())
               and (not p["message"] or str(p["message"]).lower() in r[3].lower())]
        bad = sum(r[5] != "OK" for r in flt)
        cnt = {}
        for r in flt:
            cnt[r[5]] = cnt.get(r[5], 0) + 1
        csv = "no,çerçeve,adres,özet,doğrulama,durum\n" + "\n".join(",".join('"' + str(x).replace('"', "'") + '"' for x in r) for r in flt)
        return R.result(kpis=[R.kpi("Çerçeve", len(rows)), R.kpi("Filtreden geçen", len(flt)), R.kpi("Hatalı", bad, "", "ok" if bad == 0 else "alarm")],
                        charts=[R.bar("Durum dağılımı", list(cnt), list(cnt.values()), "", "adet")] if cnt else [],
                        tables=[R.table("Çözülen çerçeveler", ["#", "Ham", "Adres/ID", "Çözüm", "Doğrulama (CRC/parite)", "Durum"], flt)],
                        data={"csv": csv}, notes=["Girdi boşsa protokol örneği çözülür. Dışa aktarma 'data.csv' alanındadır.",
                                                  "SENT CRC4 ve CAN FD CRC17/21 doğrulanmış değildir (not: plan)."] if proto in ("sent", "canfd") else ["Girdi boşsa protokol örneği çözülür; dışa aktarma 'data.csv' alanındadır."])
    if tool == "waveform":
        proto = p["protocol"]; txt = str(p["samples"]).strip() or SAMPLE[proto]
        lines = dict((l.split(":", 1)[0].strip().upper(), l.split(":", 1)[1].strip()) for l in txt.splitlines() if ":" in l) if proto != "uart" else {}
        if proto == "uart":
            fr = uart_bits(txt, int(p["data_bits"]), p["parity"]); per = int(p["data_bits"]) + 2 + (p["parity"] != "N")
            rows = [[i + 1, f["start"], f"0x{f['val']:02X}", format(f["val"], "08b"), "" if f["pok"] is None else ("OK" if f["pok"] else "HATALI"), "OK" if f["stop_ok"] else "HATALI"] for i, f in enumerate(fr)]
            ev = [[f["start"] / p["baud"], f"0x{f['val']:02X}"] for f in fr]
            return R.result(kpis=[R.kpi("Çerçeve", len(fr)), R.kpi("Çerçeve uzunluğu", per, "bit")], tables=[R.table("UART bit düzeyi", ["#", "Başlangıç bit", "Değer", "İkili (LSB-önce çözülmüş)", "Parite", "Stop"], rows)],
                            charts=[R.line("Bit akışı", np.arange(len([c for c in txt if c in '01'])), {"hat": [int(c) for c in txt if c in "01"]}, "bit", "", kind="step")], simulated=True)
        if proto == "i2c":
            scl = [int(c) for c in lines.get("SCL", "") if c in "01"]; sda = [int(c) for c in lines.get("SDA", "") if c in "01"]
            n = min(len(scl), len(sda))
            if n < 10:
                raise ValueError("I²C için SCL: ve SDA: satırları (≥ 10 örnek) gerekir.")
            ev, cur, bits, state = [], None, [], "idle"
            for k in range(1, n):
                if scl[k] and scl[k - 1] and sda[k - 1] and not sda[k]:
                    if state != "idle":
                        ev.append(("Sr", None))
                    ev.append(("S", None)); state = "active"; bits = []
                elif scl[k] and scl[k - 1] and not sda[k - 1] and sda[k]:
                    ev.append(("P", None)); state = "idle"; bits = []
                elif state == "active" and scl[k] and not scl[k - 1]:
                    bits.append(sda[k])
                    if len(bits) == 9:
                        byte = sum(b << (7 - i) for i, b in enumerate(bits[:8])); ev.append(("B", (byte, bits[8]))); bits = []
            rows, first = [], True
            for kind, v in ev:
                if kind in ("S", "Sr"):
                    rows.append([kind, "", "", ""]); first = True
                elif kind == "P":
                    rows.append(["P", "", "", ""])
                else:
                    byte, nack = v
                    rows.append(["ADRES" if first else "VERİ", f"0x{byte >> 1:02X} {'R' if byte & 1 else 'W'}" if first else f"0x{byte:02X}", "NACK" if nack else "ACK", format(byte, "08b")]); first = False
            return R.result(kpis=[R.kpi("Bayt", sum(r[0] in ("ADRES", "VERİ") for r in rows)), R.kpi("NACK", sum(r[2] == "NACK" for r in rows), "", "ok")],
                            tables=[R.table("I²C kod çözme", ["Tür", "Değer", "ACK", "Bitler"], rows)],
                            charts=[R.line("SCL / SDA", np.arange(n), {"SCL": scl[:n], "SDA": [x + 2 for x in sda[:n]]}, "örnek", "", kind="step")], simulated=True)
        cs, sk, mo, mi = (lines.get(k, "") for k in ("CS", "SCLK", "MOSI", "MISO"))
        arrs = [[int(c) for c in x if c in "01"] for x in (cs, sk, mo, mi)]; n = min(len(a) for a in arrs)
        if n < 8 or not arrs[1]:
            raise ValueError("SPI için CS:, SCLK:, MOSI:, MISO: satırları gerekir.")
        cs_, sk_, mo_, mi_ = (a[:n] for a in arrs); cpol, cpha = int(p["cpol"]), int(p["cpha"])
        samp_edge = (cpol == cpha)          # mod 0/3: yükselen kenar
        wo, wi, words = [], [], []
        for k in range(1, n):
            if cs_[k] == 0:
                rise = sk_[k] > sk_[k - 1]; fall = sk_[k] < sk_[k - 1]
                if (rise if samp_edge else fall):
                    wo.append(mo_[k]); wi.append(mi_[k])
                    if len(wo) == int(p["bits_per_word"]):
                        words.append((sum(b << (len(wo) - 1 - i) for i, b in enumerate(wo)), sum(b << (len(wi) - 1 - i) for i, b in enumerate(wi)))); wo, wi = [], []
            else:
                wo, wi = [], []
        return R.result(kpis=[R.kpi("Kelime", len(words)), R.kpi("SPI modu", cpol * 2 + cpha)],
                        tables=[R.table("SPI kod çözme (MSB önce)", ["#", "MOSI", "MISO"], [[i + 1, f"0x{a:0{(int(p['bits_per_word']) + 3) // 4}X}", f"0x{b:0{(int(p['bits_per_word']) + 3) // 4}X}"] for i, (a, b) in enumerate(words)])],
                        charts=[R.line("SPI sinyalleri", np.arange(n), {"CS": cs_, "SCLK": [x + 2 for x in sk_], "MOSI": [x + 4 for x in mo_], "MISO": [x + 6 for x in mi_]}, "örnek", "", kind="step")], simulated=True)
    if tool == "compare":
        a, b = hexb(p["frame_a"]), hexb(p["frame_b"]); n = max(len(a), len(b)); rows = []
        for i in range(n):
            x = a[i] if i < len(a) else None; y = b[i] if i < len(b) else None
            diff = "" if x == y else ("uzunluk" if x is None or y is None else f"{bin(x ^ y).count('1')} bit")
            rows.append([i, "—" if x is None else f"{x:02X}", "—" if y is None else f"{y:02X}", "—" if None in (x, y) else format(x ^ y, "08b"), diff])
        crc = lambda r: format(crc16_modbus(r[:-2]), "04X") + (" ✓" if len(r) > 3 and crc16_modbus(r[:-2]) == int.from_bytes(r[-2:], "little") else " ✗") if len(r) >= 3 else "—"
        hd = sum(bin(a[i] ^ b[i]).count("1") for i in range(min(len(a), len(b))))
        return R.result(kpis=[R.kpi("Farklı bayt", sum(1 for r in rows if r[4]), "", "warn" if any(r[4] for r in rows) else "ok"), R.kpi("Hamming mesafesi", hd, "bit"),
                              R.kpi("A CRC16 (Modbus)", crc(a)), R.kpi("B CRC16 (Modbus)", crc(b))],
                        tables=[R.table("Bayt bayt karşılaştırma", ["Ofset", "A", "B", "A⊕B", "Fark"], rows)])
    if tool == "correlate":
        def parse(txt, kind):
            out = []
            for ln in str(txt).strip().splitlines():
                if not ln.strip():
                    continue
                t, _, f = ln.partition(":")
                try:
                    out.append((float(t), f.strip()))
                except ValueError:
                    raise ValueError(f"Satır zaman:çerçeve biçiminde olmalı: {ln!r}")
            return out
        mb, cn = parse(p["modbus"], "m"), parse(p["can"], "c")
        pairs, rows, i = [], [], 0
        reqs = [(t, f) for t, f in mb if len(hexb(f)) == 8 and hexb(f)[1] in (3, 4, 6)]
        for t, f in mb:
            rw = hexb(f); is_req = len(rw) == 8 and rw[1] in (3, 4, 6) and not (rw[1] == 3 and len(rw) > 8)
            if not is_req:
                for rt, rf in reversed([x for x in reqs if x[0] < t]):
                    q = hexb(rf)
                    if q[0] == rw[0] and (q[1] == (rw[1] & 0x7F)):
                        pairs.append((rt, t, q[0], q[1], (t - rt) * 1e3, "İSTİSNA" if rw[1] & 0x80 else "yanıt")); break
        for rt, t, a, fn, lat, k in pairs:
            near = [(ct, cf) for ct, cf in cn if abs(ct - t) * 1e3 <= p["window_ms"]]
            rows.append([f"{rt:.4f}", f"{t:.4f}", f"{a}/0x{fn:02X}", f"{lat:.2f}", k, "; ".join(f"{cf}@{ct:.4f}" for ct, cf in near) or "—"])
        ev = sorted([(t, "Modbus", f) for t, f in mb] + [(t, "CAN", f) for t, f in cn])
        rp = [[round(t / p["replay_speed"], 4), pr, f] for t, pr, f in ev]
        return R.result(kpis=[R.kpi("İstek/yanıt çifti", len(pairs)), R.kpi("Ort. yanıt süresi", float(np.mean([x[4] for x in pairs])) if pairs else None, "ms"),
                              R.kpi("İlintili CAN", sum(r[5] != "—" for r in rows))],
                        tables=[R.table("İstek/yanıt + CAN ilintisi", ["İstek t", "Yanıt t", "Adres/fn", "Gecikme (ms)", "Tür", "Pencere içi CAN"], rows),
                                R.table(f"Yeniden oynatma zaman çizelgesi (×{p['replay_speed']})", ["Oynatma t (s)", "Protokol", "Çerçeve"], rp)],
                        charts=[R.line("Çerçeve zaman çizelgesi", [e[0] for e in ev], {"olay": [1 if e[1] == "Modbus" else 2 for e in ev]}, "t (s)", "1=Modbus 2=CAN", kind="scatter")],
                        notes=["Yeniden oynatma bir zaman çizelgesi üretir; fiziksel hatta geri gönderme donanım gerektirir."], simulated=True)
    raise KeyError(tool)
