"""Donanım yöneticisi: ayrıştırıcılar, sahte seri port, sürücü yokken zarif hata."""
import sys
import time
import numpy as np
import pytest

from backend.lab import hardware as hw
from backend.lab.hardware import HardwareManager, parse_esp32_line, parse_ads1115_line


class FakeSerial:
    def __init__(self, data: bytes = b""):
        self.buf = bytearray(data)
        self.closed = False

    def feed(self, b: bytes): self.buf += b

    def read(self, n):
        if self.closed:
            raise OSError("closed")
        out, self.buf = bytes(self.buf[:n]), self.buf[n:]
        return out

    def close(self): self.closed = True


def wait_poll(dev, n, timeout=2.0):
    got = {}
    t0 = time.time()
    while time.time() - t0 < timeout:
        for cid, (t, v) in dev.poll(time.time()).items():
            a = got.setdefault(cid, [[], []]); a[0] += list(t); a[1] += list(v)
        if got and all(len(a[0]) >= n for a in got.values()):
            break
        time.sleep(0.01)
    return {k: (np.array(a[0]), np.array(a[1])) for k, a in got.items()}


@pytest.mark.parametrize("line,expected", [
    ("S,12,1500000,2048,512.5", (1.5, [512.5])),
    ("T,2000000,1.5,2.5", (2.0, [1.5, 2.5])),
    ("1650.0, 2512.5", (None, [1650.0, 2512.5])),
    ("  3.25 ", (None, [3.25])),
])
def test_parse_esp32_valid(line, expected):
    assert parse_esp32_line(line) == expected


@pytest.mark.parametrize("line", ["", "#PIEZO_SCOPE,1,1000", "S,1,2", "hello", "T,abc,1", "1,2,x"])
def test_parse_esp32_invalid(line):
    assert parse_esp32_line(line) is None


def test_parse_ads1115_counts_to_mv():
    ts, v = parse_ads1115_line("ADS,1000000,16384,-16384,0,32767", 4.096)
    assert ts == 1.0
    assert v[0] == pytest.approx(2048.0) and v[1] == pytest.approx(-2048.0) and v[2] == 0
    assert v[3] == pytest.approx(4095.875)                      # 32767 * 0.125 mV
    ts, v = parse_ads1115_line("ADS,0,16384", 0.256)
    assert v[0] == pytest.approx(128.0)                         # PGA ±0.256 V: LSB = 7.8125 µV
    assert parse_ads1115_line("ADS,0,40000") is None and parse_ads1115_line("S,1,2,3") is None


def test_esp32_serial_device_preserves_device_timestamps_and_counts_bad_lines():
    ser = FakeSerial()
    m = HardwareManager(serial_factory=lambda p, b, t: ser)
    r = m.connect("esp32", {"port": "/dev/fake", "columns": "piezo"})
    assert r["success"] and m.get("esp32").status == "connected"
    lines = "".join(f"S,{i},{1000000 + i * 1000},0,{i * 0.5}\n" for i in range(50)) + "garbage\n#komut\n"
    ser.feed(lines.encode())
    data = wait_poll(m.get("esp32"), 50)
    t, v = data["esp32.piezo"]
    assert len(t) == 50 and np.allclose(np.diff(t), 0.001, atol=1e-6)    # cihaz saati korunur (jitter yok)
    assert v[10] == pytest.approx(5.0)
    for _ in range(200):
        if m.get("esp32").bad_lines:
            break
        time.sleep(0.01)
    assert m.get("esp32").bad_lines == 1                # '#' yorum satırı sayılmaz
    assert m.disconnect("esp32")["device"]["status"] == "disconnected" and ser.closed


def test_esp32_handles_partial_lines_across_reads():
    ser = FakeSerial()
    m = HardwareManager(serial_factory=lambda p, b, t: ser)
    m.connect("esp32", {"port": "x", "columns": "a,b"})
    ser.feed(b"1.5,2"); time.sleep(0.05); ser.feed(b".5\n3,4\n")
    d = wait_poll(m.get("esp32"), 2)
    assert list(d["esp32.a"][1]) == [1.5, 3.0] and list(d["esp32.b"][1]) == [2.5, 4.0]
    m.disconnect("esp32")


def test_ads1115_device_selects_channels_and_scales():
    ser = FakeSerial()
    m = HardwareManager(serial_factory=lambda p, b, t: ser)
    r = m.connect("ads1115", {"port": "x", "pga_range_v": "2.048", "adc_channels": [0, 2]})
    assert r["success"]
    ser.feed(b"".join(f"ADS,{i * 1163},{i},{i * 2},{i * 3},0\n".encode() for i in range(1, 11)))
    d = wait_poll(m.get("ads1115"), 10)
    assert set(d) == {"ads1115.a0", "ads1115.a2"}
    lsb = 2.048 * 1000 / 32768
    assert d["ads1115.a2"][1][2] == pytest.approx(9 * lsb) and d["ads1115.a0"][1][2] == pytest.approx(3 * lsb)
    m.disconnect("ads1115")


def test_ads1115_rejects_bad_config():
    m = HardwareManager()
    assert not m.connect("ads1115", {"port": "x", "pga_range_v": "9.9"})["success"]
    assert not m.connect("ads1115", {"port": "x", "adc_channels": [7]})["success"]


def test_serial_open_failure_is_graceful():
    def boom(*a): raise FileNotFoundError("[Errno 2] No such file or directory: '/dev/ttyNONE'")
    m = HardwareManager(serial_factory=boom)
    r = m.connect("esp32", {"port": "/dev/ttyNONE"})
    assert r["success"] is False and "açılamadı" in r["message"] and r["device"]["status"] == "error"
    r = m.connect("esp32", {})
    assert r["success"] is False and "port" in r["message"].lower()


def test_real_pyserial_missing_port_is_graceful():
    m = HardwareManager()                  # gerçek pyserial, var olmayan port
    r = m.connect("esp32", {"port": "/dev/tty.DOES_NOT_EXIST"})
    assert r["success"] is False and r["device"]["status"] == "error"


def test_nidaq_without_driver_fails_with_clear_message():
    m = HardwareManager()
    r = m.connect("nidaq", {"device_name": "Dev1", "channel_name": "ai0"})
    assert r["success"] is False and r["device"]["status"] == "error"
    assert len(r["message"]) > 20
    if sys.platform == "darwin":
        assert "macOS" in r["message"]


def test_manager_unknown_device_and_status_listing():
    m = HardwareManager()
    with pytest.raises(KeyError):
        m.connect("yok")
    assert {d["id"] for d in m.status()} == {"virtual", "esp32", "ads1115", "nidaq", "arduino", "stm32", "pico",
                                             "datalogger", "modbus", "network", "gokdaq"}


def test_virtual_device_connect_disconnect_cycle():
    m = HardwareManager()
    assert m.connect("virtual", {"now": 10.0})["device"]["status"] == "connected"
    d = m.get("virtual")
    assert len(d.poll(11.0)["virtual.piezo"][0]) == 5001 and d.describe()["simulated"] is True
    m.disconnect("virtual")
    assert d.poll(12.0) == {} and d.status == "disconnected"


# ---------------------------------------------------------------- genel cihazlar (Arduino, datalogger, Modbus, ağ)
from backend.lab.hardware import (parse_generic_line, modbus_crc16, modbus_read_request,  # noqa: E402
                                  modbus_parse_response)


def test_generic_line_formats():
    assert parse_generic_line("1.5,2.5") == (None, [1.5, 2.5], None)
    assert parse_generic_line("1.5;2.5\t3") == (None, [1.5, 2.5, 3.0], None)
    assert parse_generic_line("temp:23.4 hum:45") == (None, [23.4, 45.0], ["temp", "hum"])
    assert parse_generic_line("1500,7.0", "ms") == (1.5, [7.0], None)
    assert parse_generic_line("T,2000000,1,2")[:2] == (2.0, [1.0, 2.0])
    assert parse_generic_line("abc") is None and parse_generic_line("# yorum") is None


def test_arduino_plotter_names_units_and_scaling():
    ser = FakeSerial()
    m = HardwareManager(serial_factory=lambda p, b, t: ser)
    r = m.connect("arduino", {"port": "/dev/fake", "columns": "temp", "units": "°C", "gain": "0.5", "offset": "1"})
    assert r["success"] and m.get("arduino").default_baud == 115200
    ser.feed(b"".join(b"temp:%d hum:40\n" % i for i in range(20)))
    data = wait_poll(m.get("arduino"), 20)
    assert data["arduino.temp"][1][4] == pytest.approx(4 * 0.5 + 1)
    assert "arduino.hum" in data
    defs = {d["id"]: d for d in m.get("arduino").channel_defs()}
    assert defs["arduino.temp"]["unit"] == "°C" and not defs["arduino.temp"]["simulated"]
    m.disconnect("arduino")


def test_modbus_frames():
    assert modbus_read_request(1, 3, 0, 10).hex() == "01030000000ac5cd"
    body = bytes([1, 3, 4, 0x01, 0x2C, 0xFF, 0x38])
    frame = body + modbus_crc16(body).to_bytes(2, "little")
    assert modbus_parse_response(frame, 1, 3, 2) == [300, 65336]
    assert modbus_parse_response(frame, 1, 3, 2, signed=True) == [300, -200]
    with pytest.raises(ValueError):
        modbus_parse_response(frame[:-1] + b"\x00", 1, 3, 2)


def test_network_and_modbus_validation_messages():
    m = HardwareManager()
    assert not m.connect("network", {"proto": "tcp", "host": "", "net_port": 0})["success"]
    assert not m.connect("modbus", {"port": "/dev/x", "slave": 0})["success"]
    assert not m.connect("arduino", {})["success"]          # port seçilmeden bağlanmaz


def test_network_udp_listener_receives_lines():
    import socket
    m = HardwareManager()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
    r = m.connect("network", {"proto": "udp", "host": "127.0.0.1", "net_port": port, "columns": "a,b"})
    assert r["success"], r["message"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx:
        for i in range(5):
            tx.sendto(b"%d,%d" % (i, 2 * i), ("127.0.0.1", port))
    data = wait_poll(m.get("network"), 5)
    assert list(data["network.b"][1][:5]) == [0, 2, 4, 6, 8]
    m.disconnect("network")
