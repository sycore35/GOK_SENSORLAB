# arduino_daq - Arduino Uno / Nano

| Pin | Sinyal |
|---|---|
| A0 | Piezo (ön katman 2.5 V orta noktalı, kazanç 1) |
| A1 | Hall DRV5055 (5 V: Vq = 2.5 V, 100 mV/mT) |
| A2 | NTC 10 kΩ (10 kΩ referans 5V tarafında, NTC GND tarafında) |
| A3 | Aux 0-5 V |
| D13 | LED |

Timer1 CTC ile ~500 Hz örnekleme (100-800 Hz `RATE`; 115200 baud 1000 Hz'i taşıyamaz). 115200 baud'a tek tek `D` satırı sığmadığı için piezo 10'luk `B` bloklarıyla, hall/ntc/aux 20 Hz ortalamayla `D` satırıyla gider. ADC referansı 5 V varsayılır (`VREF` sabiti). Kütüphane gerekmez.

## Yükleme
**Arduino IDE:** kart "Arduino Uno" (veya Nano), `arduino_daq.ino` dosyasını açıp Yükle.

**arduino-cli:**
```
arduino-cli core install arduino:avr
arduino-cli compile --fqbn arduino:avr:uno firmware/arduino_daq
arduino-cli upload -p /dev/cu.usbmodemXXXX --fqbn arduino:avr:uno firmware/arduino_daq
```
(Nano için `arduino:avr:nano`, eski bootloader ise `arduino:avr:nano:cpu=atmega328old`.)
