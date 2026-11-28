"""
GOK DAQ - Raspberry Pi Pico (MicroPython) veri toplama, GSL1 protokolü.

Bağlantı: GP26 (ADC0) piezo, GP27 (ADC1) hall, GP28 (ADC2) NTC. ADC 3.3 V, 12 bit (read_u16 ile 16 bit ölçekli).
Ön katman ESP32 kartıyla aynı varsayılır: piezo 1.65 V orta noktalı, kazanç 11; hall DRV5055A1 @3.3 V (60 mV/mT);
NTC 10k (B=3950) GND tarafında, 10k referans 3V3 tarafında.
Piezo: Timer ile 2 kHz, 50'lik "B" blokları. Hall + NTC: 50 Hz "D" satırı. Çıkış USB-CDC (sys.stdout).
Komutlar (satır): INFO | RATE <hz 100..4000> | START | STOP
Yükleme: Thonny ile bu dosyayı Pico'ya "main.py" olarak kaydedin (bkz. README.md).
"""
import sys
import time
import micropython
from machine import ADC, Pin, Timer, disable_irq, enable_irq
from time import ticks_us
from math import log
import array

micropython.alloc_emergency_exception_buf(100)

BOARD_ID = "gok-daq-pico"
FW_VER = "1.0"
BLOCK = 50
SLOW_HZ = 50
VMID, PIEZO_GAIN, HALL_V_PER_MT, VCC = 1.65, 11.0, 0.060, 3.3
NTC_R0, NTC_BETA, NTC_RREF = 10000.0, 3950.0, 10000.0
HEADER_PERIOD_MS = 5000

adc_piezo, adc_hall, adc_ntc = ADC(26), ADC(27), ADC(28)
try:
    led = Pin("LED", Pin.OUT)          # Pico W
except Exception:
    led = Pin(25, Pin.OUT)

# DUZELTME: ISR icinde mem32[...] / 32-bit deger 2**30'u asinca "buyuk tamsayi" olur ve HEAP AYIRIR
# (~18 dk sonra ISR'de bellek ayirma -> MemoryError / takilma). ISR'de yalniz ticks_us() (30-bit, kucuk int,
# ayirmasiz) kullanilir; 32-bit zaman damgasina ana donguda ts32() ile genisletilir (ayirma serbest).
M30 = 0x3FFFFFFF
try:                                   # RP2040 donanım zamanlayıcısı alt 32 bit (µs), 2**32'de taşar
    from machine import mem32
    mem32[0x40054028]
    def now_us():
        return mem32[0x40054028]
except Exception:
    def now_us():
        return time.ticks_us() & 0xFFFFFFFF


def ts32(t30):
    """ISR'de alinan 30-bit ticks_us degerini 32-bit cihaz saatine cevirir (fark < 2**30 us = 17 dk olmali)."""
    cur = now_us()
    return (cur - ((cur - t30) & M30)) & 0xFFFFFFFF

rate_hz = 2000
streaming = True
buf = [array.array("H", [0] * BLOCK), array.array("H", [0] * BLOCK)]
ts0 = [0, 0]          # ISR'de 30-bit ticks_us; yazarken ts32() ile genisletilir
fill = 0          # üzerinde yazılan tampon
idx = 0           # tampondaki konum
full = [False, False]   # tampon dolu bayrakları (ISR kurar, ana döngü temizler; ISR'de bellek ayrılmaz)
drops = 0
slow_due = False
slow_ts = 0


def piezo_isr(t):
    global idx, fill, drops
    if not streaming:
        return
    if idx == 0:
        ts0[fill] = ticks_us()
    buf[fill][idx] = adc_piezo.read_u16()
    idx += 1
    if idx == BLOCK:
        other = 1 - fill
        if full[other]:                # okuyucu yetişemedi: bloğu at
            drops += BLOCK
        else:
            full[fill] = True
            fill = other
        idx = 0


def slow_isr(t):
    global slow_due, slow_ts
    slow_ts = ticks_us()
    slow_due = True


def ntc_celsius(v):
    if v < 0.02 or v > VCC - 0.02:
        return None
    r = NTC_RREF * v / (VCC - v)
    return 1.0 / (1.0 / 298.15 + log(r / NTC_R0) / NTC_BETA) - 273.15


def send_header():
    sys.stdout.write("#GSL1 board=%s fw=%s ch=piezo:V:%d,hall:mT:%d,ntc:degC:%d\n" % (BOARD_ID, FW_VER, rate_hz, SLOW_HZ, SLOW_HZ))
    sys.stdout.write("I,drop=%d\n" % drops)


def flush_blocks():
    for i in (0, 1):
        if not full[i]:
            continue
        dt = 1000000 // rate_hz
        vals = ",".join("%.4f" % ((x * (VCC / 65535) - VMID) / PIEZO_GAIN) for x in buf[i])
        sys.stdout.write("B,piezo,%d,%d,%s\n" % (ts32(ts0[i]), dt, vals))
        full[i] = False


def flush_slow():
    global slow_due
    slow_due = False
    # DUZELTME: RP2040'ta tek ADC var; piezo zamanlayici kesmesi bu okumalarin arasina girip girisi (mux) degistiriyordu
    # -> hall/ntc yerine piezo okunabiliyordu. Okuma sirasinda kesmeler kapatilir (3 okuma ~ birkac us).
    irq = disable_irq()
    h_raw = adc_hall.read_u16()
    n_raw = adc_ntc.read_u16()
    enable_irq(irq)
    hall = (h_raw * (VCC / 65535) - VMID) / HALL_V_PER_MT
    t = ntc_celsius(n_raw * (VCC / 65535))
    s = "D,%d,hall=%.3f" % (ts32(slow_ts), hall)
    if t is not None:
        s += ",ntc=%.2f" % t
    sys.stdout.write(s + "\n")


tim_p = Timer()
tim_s = Timer()


def start_timers():
    global idx, fill
    idx = 0
    full[0] = full[1] = False
    tim_p.init(freq=rate_hz, mode=Timer.PERIODIC, callback=piezo_isr)
    tim_s.init(freq=SLOW_HZ, mode=Timer.PERIODIC, callback=slow_isr)


def command(c):
    global rate_hz, streaming
    c = c.strip().upper()
    if c == "INFO":
        send_header()
    elif c == "START":
        streaming = True
        sys.stdout.write("I,start\n")
    elif c == "STOP":
        streaming = False
        sys.stdout.write("I,stop\n")
    elif c.startswith("RATE "):
        try:
            rate_hz = max(100, min(4000, int(c[5:])))
        except ValueError:
            sys.stdout.write("E,gecersiz hiz\n")
            return
        start_timers()
        send_header()
    elif c:
        sys.stdout.write("E,bilinmeyen komut: %s\n" % c)


def main():
    import select
    poller = select.poll()
    poller.register(sys.stdin, select.POLLIN)
    line = ""
    last_hdr = time.ticks_ms()
    last_drop = 0
    start_timers()
    send_header()
    while True:
        while poller.poll(0):
            ch = sys.stdin.read(1)
            if ch in ("\n", "\r"):
                command(line)
                line = ""
            elif len(line) < 32:
                line += ch
        if full[0] or full[1]:
            flush_blocks()
        if slow_due and streaming:
            flush_slow()
        now = time.ticks_ms()
        if time.ticks_diff(now, last_hdr) >= HEADER_PERIOD_MS:
            last_hdr = now
            send_header()
            last_drop = drops
        elif drops != last_drop and now % 1000 < 5:
            last_drop = drops
            sys.stdout.write("I,drop=%d\n" % drops)
        led.value(((now % 1000) < 80) if streaming else 1)


main()
