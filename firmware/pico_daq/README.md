# pico_daq - Raspberry Pi Pico (MicroPython)

| Pin | Sinyal |
|---|---|
| GP26 (ADC0) | Piezo, 2 kHz blok |
| GP27 (ADC1) | Hall (DRV5055A1 @3.3 V) |
| GP28 (ADC2) | NTC 10 kΩ (referans 3V3 tarafında) |
| Dahili LED | nabız = akış |

Hall + NTC 50 Hz `D` satırı. ADC referansı 3.3 V; piezo/hall ön katmanı ESP32 kartıyla aynı varsayılır (1.65 V orta nokta). Zaman damgası RP2040 donanım sayacından (32-bit µs) alınır.

## Yükleme (Thonny)
1. Pico'ya MicroPython yazın (BOOTSEL ile bağlayıp .uf2 dosyasını kopyalayın, micropython.org/download/RPI_PICO).
2. Thonny: Araçlar > Seçenekler > Yorumlayıcı > "MicroPython (Raspberry Pi Pico)".
3. `main.py` dosyasını açın, Dosya > Farklı kaydet > "Raspberry Pi Pico" > `main.py`. Pico yeniden başlayınca otomatik çalışır.
4. Thonny'yi kapatın (port boşalsın), programda GOK DAQ kartı olarak Pico'nun portunu seçin.

`mpremote` ile: `mpremote cp firmware/pico_daq/main.py :main.py`
