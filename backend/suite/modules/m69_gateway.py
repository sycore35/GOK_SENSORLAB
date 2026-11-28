"""69 — Endüstriyel haberleşme geçidi: Modbus RTU/TCP çerçeveleri, 127.0.0.1 geri döngü, kanal eşleme."""
import importlib.util
import socket
import struct
import threading
import time

import numpy as np

from backend.suite.contract import P, R


def _has(m):
    try:
        return importlib.util.find_spec(m) is not None
    except Exception:
        return False


# ---------------------------------------------------------------- Modbus çerçeveleri
def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def pdu_request(fc, addr=0, qty=1, value=0, values=()):
    if fc in (1, 2, 3, 4):
        return struct.pack(">BHH", fc, addr, qty)
    if fc in (5, 6):
        return struct.pack(">BHH", fc, addr, 0xFF00 if (fc == 5 and value) else value & 0xFFFF)
    if fc == 16:
        vals = list(values) or [value]
        return struct.pack(">BHHB", fc, addr, len(vals), 2 * len(vals)) + b"".join(struct.pack(">H", v & 0xFFFF) for v in vals)
    raise ValueError(f"Desteklenmeyen fonksiyon kodu: {fc}")


def pdu_response_regs(fc, regs):
    return struct.pack(">BB", fc, 2 * len(regs)) + b"".join(struct.pack(">H", r & 0xFFFF) for r in regs)


def pdu_decode(pdu: bytes):
    fc = pdu[0]
    if fc & 0x80:
        return {"fc": fc & 0x7F, "exception": pdu[1]}
    if fc in (1, 2, 3, 4, 5, 6) and len(pdu) == 5:
        a, q = struct.unpack(">HH", pdu[1:5])
        return {"fc": fc, "addr": a, "qty" if fc < 5 else "value": q}
    if fc in (1, 2, 3, 4):
        n = pdu[1]
        raw = pdu[2:2 + n]
        if len(raw) != n:
            raise ValueError("PDU kısa")
        out = {"fc": fc, "bytes": n}
        if fc in (3, 4):
            out["regs"] = list(struct.unpack(f">{n // 2}H", raw))
        else:
            out["bits"] = [(raw[i // 8] >> (i % 8)) & 1 for i in range(8 * n)]
        return out
    if fc == 16 and len(pdu) >= 6:
        a, q = struct.unpack(">HH", pdu[1:5])
        return {"fc": fc, "addr": a, "qty": q}
    raise ValueError("PDU çözülemedi")


def rtu_encode(unit, pdu):
    body = bytes([unit]) + pdu
    return body + struct.pack("<H", crc16(body))


def rtu_decode(frame: bytes):
    if len(frame) < 4:
        raise ValueError("RTU çerçevesi kısa")
    if struct.unpack("<H", frame[-2:])[0] != crc16(frame[:-2]):
        raise ValueError("CRC hatası")
    return frame[0], frame[1:-2]


def tcp_encode(tid, unit, pdu):
    return struct.pack(">HHHB", tid, 0, len(pdu) + 1, unit) + pdu


def tcp_decode(frame: bytes):
    if len(frame) < 8:
        raise ValueError("MBAP kısa")
    tid, proto, ln, unit = struct.unpack(">HHHB", frame[:7])
    if proto != 0 or ln != len(frame) - 6:
        raise ValueError("MBAP uzunluk/protokol hatalı")
    return tid, unit, frame[7:]


def _hex(b):
    return " ".join(f"{x:02X}" for x in b)


# ---------------------------------------------------------------- geri döngü
def _recv_n(c, n):
    buf = b""
    while len(buf) < n:
        ch = c.recv(n - len(buf))
        if not ch:
            raise ConnectionError("bağlantı kapandı")
        buf += ch
    return buf


def modbus_tcp_loopback(regs, addr, qty, unit=1):
    """127.0.0.1'de tek istekli Modbus TCP sunucusu; istemci fc03 okur -> (okunan, rtt_ms)."""
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); srv.settimeout(2)
    port = srv.getsockname()[1]

    def serve():
        try:
            c, _ = srv.accept(); c.settimeout(2)
            hdr = _recv_n(c, 7); ln = struct.unpack(">H", hdr[4:6])[0]
            pdu = _recv_n(c, ln - 1)
            req = pdu_decode(pdu)
            out = regs[req["addr"]:req["addr"] + req["qty"]]
            c.sendall(tcp_encode(struct.unpack(">H", hdr[:2])[0], hdr[6], pdu_response_regs(3, out)))
            c.close()
        except Exception:
            pass
        finally:
            srv.close()
    th = threading.Thread(target=serve, daemon=True); th.start()
    t0 = time.perf_counter()
    with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
        c.settimeout(2)
        c.sendall(tcp_encode(7, unit, pdu_request(3, addr, qty)))
        hdr = _recv_n(c, 7); body = _recv_n(c, struct.unpack(">H", hdr[4:6])[0] - 1)
    rtt = (time.perf_counter() - t0) * 1000
    th.join(1)
    return pdu_decode(body)["regs"], rtt, port


def udp_loopback(payload: bytes):
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); srv.bind(("127.0.0.1", 0)); srv.settimeout(2)
    port = srv.getsockname()[1]
    cli = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); cli.settimeout(2)
    t0 = time.perf_counter()
    cli.sendto(payload, ("127.0.0.1", port))
    data, _ = srv.recvfrom(65535)
    rtt = (time.perf_counter() - t0) * 1000
    srv.close(); cli.close()
    return data, rtt, port


MODULE = {
    "id": 69, "slug": "gateway", "name": "Industrial Communication Gateway", "tr": "Endüstriyel haberleşme",
    "category": "integrations",
    "summary": "Modbus RTU/TCP çerçeve kodlama-çözme, 127.0.0.1 TCP/UDP geri döngü testi, kanal ve zaman damgası eşleme.",
    "features": ["Modbus RTU", "Modbus TCP",
                 "OPC UA Client" if _has("asyncua") else "hw:OPC UA Client",
                 "hw:OPC UA Server", "MQTT" if _has("paho") else "hw:MQTT", "TCP Socket", "UDP Socket",
                 "plan:WebSocket", "plan:REST API", "plan:HTTP Data Sources", "hw:Serial-to-Network Gateway",
                 "hw:PLC Data Integration", "hw:SCADA Data Integration", "plan:Device Discovery", "Tag Browsing",
                 "plan:Data Subscription", "plan:Data Publishing", "Channel Mapping", "Timestamp Mapping",
                 "Connection Monitoring", "plan:Data Logging", "Communication Diagnostics", "Gateway Configuration",
                 "hw:External Data Acquisition", "plan:External Data Export"],
    "tools": [
        {"id": "frames", "title": "Modbus çerçeve kodla / çöz",
         "params": [P.sel("protocol", "Protokol", [("rtu", "Modbus RTU"), ("tcp", "Modbus TCP")], "rtu"),
                    P.int("unit", "Birim (slave)", 1, 1, 247), P.int("function", "Fonksiyon kodu", 3, 1, 16),
                    P.int("address", "Adres", 0, 0, 65535), P.int("quantity", "Adet", 10, 1, 125),
                    P.int("value", "Değer (fc 5/6)", 0, 0, 65535), P.int("tid", "İşlem no (TCP)", 1, 0, 65535)]},
        {"id": "loopback", "title": "127.0.0.1 geri döngü testi",
         "params": [P.sel("transport", "Taşıma", [("modbus_tcp", "Modbus TCP"), ("udp", "UDP")], "modbus_tcp"),
                    P.source(), *P.gen(), P.int("quantity", "Kayıtçı sayısı", 8, 1, 100)]},
        {"id": "mapping", "title": "Kanal / zaman damgası eşleme",
         "params": [P.source(), *P.gen(), P.text("tag", "Etiket", "ch1"), P.int("base", "Taban adres", 100, 0, 65000),
                    P.num("scale", "Ölçek (birim/sayım)", 0.001, 1e-9, 1e9), P.num("offset", "Ofset", 0),
                    P.int("count", "Örnek sayısı", 8, 1, 64)]},
        {"id": "config", "title": "Geçit yapılandırması kaydet", "mutates": True,
         "params": [P.text("name", "Ad", "geçit1"), P.sel("protocol", "Protokol",
                    [("modbus_tcp", "Modbus TCP"), ("modbus_rtu", "Modbus RTU"), ("udp", "UDP"), ("tcp", "TCP")], "modbus_tcp"),
                    P.text("host", "Ana makine / seri port", "127.0.0.1"), P.int("port", "Port", 502, 1, 65535),
                    P.int("unit", "Birim", 1, 1, 247)]},
    ],
}


def run(tool, p, ctx):
    if tool == "frames":
        fc, unit = int(p["function"]), int(p["unit"])
        pdu = pdu_request(fc, int(p["address"]), int(p["quantity"]), int(p["value"]))
        if p["protocol"] == "rtu":
            fr = rtu_encode(unit, pdu); u2, pdu2 = rtu_decode(fr); extra = f"CRC16 = {fr[-2]:02X} {fr[-1]:02X}"
        else:
            fr = tcp_encode(int(p["tid"]), unit, pdu); _, u2, pdu2 = tcp_decode(fr); extra = f"MBAP uzunluk = {len(pdu) + 1}"
        dec = pdu_decode(pdu2)
        ok = u2 == unit and pdu2 == pdu
        return R.result(kpis=[R.kpi("Çerçeve", _hex(fr)), R.kpi("Bayt", len(fr)), R.kpi("Gidiş-dönüş", "tamam" if ok else "hata", "", "ok" if ok else "alarm")],
                        tables=[R.table("Çözülen alanlar", ["Alan", "Değer"], [["birim", u2], *[[k, str(v)] for k, v in dec.items()]])],
                        notes=[extra])
    if tool == "loopback":
        s = ctx.signal(p)
        q = int(p["quantity"]); v = s["v"][:q]
        regs = [int(x) & 0xFFFF for x in np.round(np.asarray(v) * 1000).astype(int)]
        if p["transport"] == "udp":
            data, rtt, port = udp_loopback(struct.pack(f">{len(regs)}H", *regs))
            got = list(struct.unpack(f">{len(data) // 2}H", data))
        else:
            got, rtt, port = modbus_tcp_loopback(regs, 0, len(regs))
        ok = got == regs
        return R.result(kpis=[R.kpi("Doğrulama", "tamam" if ok else "hata", "", "ok" if ok else "alarm"),
                              R.kpi("Gidiş-dönüş gecikmesi", round(rtt, 3), "ms"), R.kpi("Port", port)],
                        tables=[R.table("Kayıtçılar", ["#", "Gönderilen", "Alınan"],
                                        [[i, a, b] for i, (a, b) in enumerate(zip(regs, got))])],
                        notes=["Yalnız 127.0.0.1; dış ağ bağlantısı yapılmaz."], simulated=s["simulated"])
    if tool == "mapping":
        s = ctx.signal(p)
        n = int(p["count"]); v = np.asarray(s["v"][:n], float)
        raw = np.clip(np.round((v - float(p["offset"])) / float(p["scale"])), -32768, 32767).astype(int)
        ts = int(time.time())
        rows = [[f"{p['tag']}[{i}]", int(p["base"]) + i, int(r), float(x)] for i, (r, x) in enumerate(zip(raw, v))]
        rows.append([f"{p['tag']}.timestamp", int(p["base"]) + n, f"{(ts >> 16) & 0xFFFF}:{ts & 0xFFFF}", ts])
        return R.result(kpis=[R.kpi("Eşlenen kayıtçı", n + 2)],
                        tables=[R.table("Etiket -> kayıtçı", ["Etiket", "Adres", "Ham (int16)", "Mühendislik"], rows)],
                        notes=["Zaman damgası iki 16 bit kayıtçıya (yüksek:düşük) UNIX saniyesi olarak yazılır."],
                        simulated=s["simulated"])
    if tool == "config":
        st = ctx.store("gateway_configs")
        row = st.add({k: p[k] for k in ("name", "protocol", "host", "port", "unit")})
        rows = [[r["name"], r["protocol"], r["host"], r["port"], r["unit"]] for r in st.all()]
        return R.result(kpis=[R.kpi("Kaydedildi", row["id"])],
                        tables=[R.table("Yapılandırmalar", ["Ad", "Protokol", "Host", "Port", "Birim"], rows)],
                        notes=["Kayıt yalnızca yapılandırmadır; bu modül dış hostlara bağlanmaz."])
    raise KeyError(tool)
