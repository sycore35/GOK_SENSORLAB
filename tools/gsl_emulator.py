#!/usr/bin/env python3
"""
GOK DAQ kartı emülatörü (donanım yokken tüm zinciri denemek için).
Sahte bir seri port (pty) açar ve ESP32 DAQ firmware'inin GSL1 çıktısını gerçek zamanlı üretir.
Kullanım:  python tools/gsl_emulator.py [--rate 5000] [--seconds 0]
Sonra programda "GOK DAQ kartı" cihazını yazdırılan port ile bağlayın.
"""
import argparse
import math
import os
import random
import select
import time
import tty

BOARD = "gok-daq-esp32"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rate", type=int, default=5000, help="piezo hızı (Hz, varsayılan 5000)")
    ap.add_argument("--seconds", type=float, default=0, help="süre (0 = sonsuz)")
    ap.add_argument("--t0-us", type=int, default=0, help="başlangıç mikrosaniye sayacı (taşma denemesi için 4294960000 gibi)")
    a = ap.parse_args()
    master, slave = os.openpty()
    tty.setraw(slave)
    os.set_blocking(master, False)
    print(f"Bu portu programda GOK DAQ kartı olarak seçin: {os.ttyname(slave)}", flush=True)

    block, dt_us = 50, round(1e6 / a.rate)
    header = (f"#GSL1 board={BOARD} fw=1.0 ch=piezo:V:{a.rate},hall:mT:200,ntc:degC:10,aux:V:200,"
              f"ax:g:200,ay:g:200,az:g:200\n")
    dropped = 0
    running = True
    rng = random.Random(1)

    def send(s: str):
        nonlocal dropped
        try:
            os.write(master, s.encode())
        except (BlockingIOError, OSError):
            dropped += 1                      # okuyucu yok / yavaş: firmware'deki gibi at ve say

    clock = lambda: (a.t0_us + int((time.monotonic() - t_begin) * 1e6)) & 0xFFFFFFFF
    t_begin = time.monotonic()
    send(header)
    next_hdr, n_blk, n_slow, impacts = 5.0, 0, 0, [0.4]
    cmd = b""
    try:
        while a.seconds <= 0 or time.monotonic() - t_begin < a.seconds:
            now = time.monotonic() - t_begin
            if select.select([master], [], [], 0)[0]:
                try:
                    cmd += os.read(master, 256)
                except OSError:
                    pass
                while b"\n" in cmd:
                    line, cmd = cmd.split(b"\n", 1)
                    c = line.decode(errors="ignore").strip().upper()
                    if c == "INFO":
                        send(header)
                    elif c == "START":
                        running = True
                    elif c == "STOP":
                        running = False
            if now >= next_hdr:
                send(header); send(f"I,drop={dropped}\n"); next_hdr += 5.0
            # piezo blokları: örnek zamanı gerçek zamanı geçmeyecek şekilde üretilir
            while running and (n_blk + 1) * block / a.rate <= now:
                t0 = n_blk * block / a.rate
                vals = []
                for i in range(block):
                    ts = t0 + i / a.rate
                    if ts > impacts[-1] + 1.5:
                        impacts.append(ts + rng.uniform(0, 0.6))
                    v = rng.gauss(0, 0.004)
                    for im in impacts[-2:]:
                        if ts >= im:
                            u = ts - im
                            v += 0.8 * math.exp(-u / 0.012) * math.sin(2 * math.pi * 420 * u)
                    vals.append(f"{v:.4f}")
                send(f"B,piezo,{(a.t0_us + round(t0 * 1e6)) & 0xFFFFFFFF},{dt_us},{','.join(vals)}\n")
                n_blk += 1
            while running and n_slow / 200 <= now:       # 200 Hz hall/aux/ivme, 10 Hz ntc
                ts = n_slow / 200
                ts_us = (a.t0_us + round(ts * 1e6)) & 0xFFFFFFFF
                hall = 3.0 * math.sin(2 * math.pi * 1.0 * ts) + rng.gauss(0, 0.05)
                aux = 5.0 + 0.5 * math.sin(2 * math.pi * 0.2 * ts) + rng.gauss(0, 0.01)
                ax, ay = 0.02 * math.sin(2 * math.pi * 3 * ts) + rng.gauss(0, 0.005), rng.gauss(0, 0.005)
                az = 1.0 + rng.gauss(0, 0.005)
                s = f"D,{ts_us},hall={hall:.3f},aux={aux:.3f},ax={ax:.4f},ay={ay:.4f},az={az:.4f}"
                if n_slow % 20 == 0:
                    s += f",ntc={24.0 + 0.8 * math.sin(ts / 30) + rng.gauss(0, 0.02):.2f}"
                send(s + "\n")
                n_slow += 1
            time.sleep(0.004)
    except KeyboardInterrupt:
        pass
    print(f"Bitti. Atılan satır: {dropped}")


if __name__ == "__main__":
    main()
