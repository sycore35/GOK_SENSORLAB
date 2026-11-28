# GOK SensorLab firmware

Dört kart, tek protokol: **GSL1** (ASCII satırlar; bkz. `../docs/GSL1_PROTOCOL_AND_PINMAP.md`). Program kanalları `#GSL1` başlığından otomatik tanır; kartı **"GOK DAQ kartı (GSL1, otomatik)"** cihazıyla bağlayın.

| Klasör | Kart | Dil | Piezo | Yavaş kanallar | Baud |
|---|---|---|---|---|---|
| `esp32_daq/` | ESP32-DevKitC (GOK DAQ kartı) | C++ (Arduino) | 5 kHz blok (GPIO34) | ADS1115 hall/ntc/aux, MPU6050 | 921600 |
| `arduino_daq/` | Arduino Uno / Nano | C++ (Arduino) | ~500 Hz blok (A0) | A1 hall, A2 ntc, A3 aux (20 Hz) | 115200 |
| `esp32_sd_logger/` | ESP32 + microSD | C++ (Arduino) | 1 kHz RMS/tepe özeti | 10 Hz, dosyaya | (SD) |
| `pico_daq/` | Raspberry Pi Pico | MicroPython | 2 kHz blok (GP26) | 50 Hz hall + ntc | USB-CDC |

Satır türleri: `#GSL1 board=.. fw=.. ch=ad:birim:fs,..` (başlık, 5 sn'de bir), `D,ts_us,ad=değer,..` (tek örnek), `B,ad,ts0_us,dt_us,v1,v2,..` (blok), `I,..` / `E,..` (bilgi/hata). Komutlar: `INFO`, `RATE <hz>`, `START`, `STOP`.

SD logger dosyaları (`LOG_0001.GSL`) programdaki GSL içe aktarma (`POST /api/gsl/import`) ile deney olarak açılır. Donanım yokken denemek için: `python tools/gsl_emulator.py`.

**Dürüstlük notu:** Bu kodlar gerçek karta yüklenerek denenmemiştir; derleme ve saha doğrulaması kullanıcıya aittir. Ölçek katsayıları (piezo kazancı 11, hall 60 mV/mT, NTC bölücü yönü) pin haritası belgesindeki devreye göre yazılmıştır; kendi kartınızdaki değerleri dosya başındaki sabitlerden düzeltin.
