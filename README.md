<p align="center">
  <img src="docs/img/banner.png" alt="GOK_SENSORLAB" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white" alt="Python 3.11">
  <img src="https://img.shields.io/badge/FastAPI-WebSocket-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/tests-771%20passing-2ea44f" alt="771 tests passing">
  <img src="https://img.shields.io/badge/ESP32-Arduino%20C%2B%2B-E7352C?logo=espressif&logoColor=white" alt="ESP32">
  <img src="https://img.shields.io/badge/firmware-0%20uyar%C4%B1-555555?logo=arduino&logoColor=white" alt="Firmware 0 warnings">
  <img src="https://img.shields.io/badge/PCB-KiCad%2010-314CB0?logo=kicad&logoColor=white" alt="KiCad 10">
  <img src="https://img.shields.io/badge/license-MIT-yellow" alt="MIT license">
  <a href="https://www.linkedin.com/in/%C3%B6mer-i%C5%9Fcan-9a64b52b6/"><img src="https://img.shields.io/badge/LinkedIn-%C3%96mer%20%C4%B0%C5%9Fcan-0A66C2?logo=linkedin&logoColor=white" alt="LinkedIn"></a>
</p>

**GOK_SENSORLAB**, piezo, Hall, NTC, ivmeölçer ve 0–10 V sensörleri ölçen, uçtan uca kendi tasarladığım bir ölçüm sistemi.
Üç parçadan oluşuyor:
- KiCad'de çizdiğim **ESP32 DAQ kartı**,
- karta ait **firmware**,
- tarayıcıda çalışan **4 kanallı dijital osiloskop + datalogger** yazılımı.

Kart ile yazılım, kendi yazdığım **GSL1** seri protokolüyle konuşur; program kanal adını, birimini ve hızını kartın başlığından kendisi tanır.

> **EN:** GOK_SENSORLAB is an end-to-end sensor measurement system I designed:
> - an ESP32 data-acquisition board in KiCad (OPA2197 piezo preamp, 16-bit ADS1115, Hall, NTC, 0–10 V, I²C IMU, microSD),
> - firmware for ESP32 / Arduino / Raspberry Pi Pico,
> - a browser-based 4-channel triggered oscilloscope, multimeter, FFT analyzer and datalogger built with Python + FastAPI.

---

## Demo

**Piezo sensöre darbe.** NORMAL tetik, 1 ms/div. Darbenin ardından gelen 420 Hz'lik sönümlü salınım yakalanıyor; Vpp, Vrms, frekans ve periyot anlık ölçülüyor.

<p align="center"><img src="docs/img/demo-scope.gif" alt="Osiloskop: piezo darbesi" width="100%"></p>

## Neler var?

| | Ne yapıyor | Durum |
|---|---|---|
| **Osiloskop** | 4 kanal, V/div + ofset + AC/DC, 50 µs–5 s/div, kenar tetik (AUTO / NORMAL / SINGLE), AUTO SET, imleçler, kalıcılık, PNG/CSV | tarayıcıda canlı |
| **Otomatik ölçüm** | Vpp, Vrms, ortalama, maks/min, frekans, periyot, duty, yükselme süresi, tepe faktörü | her karede |
| **Multimetre** | Kanal başına büyük rakamlı gösterge: DC ortalama, RMS, tepe-tepe, frekans, min/maks ve kısa trend | |
| **FFT** | Hann / Hamming / Blackman / Flat-top, baskın frekans, 10 harmonikli THD, gürültü tabanı, ortalama, tepe tutma | THD testle doğrulandı |
| **Datalogger** | Süre sınırı olmadan kanal başına CSV, 0,1 s – 1 dk aralık ortalaması, trend, ZIP; SD karttaki `.GSL` dosyasını içe aktarma | kayıpsız (test) |
| **GOK DAQ ESP32 v1.0** | ESP32-DevKitC taşıyıcı kartı, 100×64 mm, 2 katman, 32 bileşen | KiCad, **0 ERC / 0 DRC hata**, %100 rotalama |
| **Firmware** | ESP32 DAQ (5 kHz, FreeRTOS, Wi-Fi UDP), Arduino Uno/Nano, ESP32 SD datalogger, Raspberry Pi Pico (MicroPython) | ESP32 ve Arduino: `--warnings all` ile **0 hata / 0 uyarı** |
| **Kart emülatörü** | Gerçek firmware çıktısını sahte seri portta (pty) üretir; kart olmadan bütün zincir denenir | uçtan uca test |

## Ekranlar

| Osiloskop | Multimetre |
|---|---|
| ![Osiloskop](docs/screenshots/scope.png) | ![Multimetre](docs/screenshots/multimeter.png) |
| **FFT spektrum** | **Datalogger** |
| ![FFT](docs/screenshots/fft.png) | ![Datalogger](docs/screenshots/datalogger.png) |
| **Bağlantı** | **Osiloskop (English)** |
| ![Bağlantı](docs/screenshots/sources.png) | ![English UI](docs/screenshots/scope_en.png) |

<p align="center"><img src="docs/screenshots/hardware.png" alt="Donanım ve Kodlar sayfası" width="100%"></p>

## Donanım

<p>
  <img src="hardware/gok_daq_esp32/images/3d_iso.png" width="49%" alt="GOK DAQ ESP32 3B">
  <img src="hardware/gok_daq_esp32/images/3d_top.png" width="49%" alt="GOK DAQ ESP32 üst görünüm">
</p>

```
 Piezo ──1k + BAT54S──► OPA2197 (G = 11) ──100 Ω/10 nF──► ESP32 GPIO34 (5 kS/s) ─┐
                                    └──────────────────► ADS1115 A0              │
 Hall DRV5055 ─────────────────────────────────────────► ADS1115 A1 (16-bit)      ├─► GSL1 ─► USB / Wi-Fi ─► GOK_SENSORLAB
 NTC 10k (B 3950) ─────────────────────────────────────► ADS1115 A2               │
 0–10 V ──33k/10k + BAT54S────────────────────────────► ADS1115 A3 / GPIO35       │
 MPU6050 (I²C) · microSD (SPI) · LED · buton ─────────────────────────────────────┘
```

| Sinyal | ESP32 | Sinyal | ESP32 |
|---|---|---|---|
| I²C SDA / SCL | GPIO21 / 22 | Piezo hızlı ADC | GPIO34 |
| ADS1115 ALERT | GPIO4 | AUX hızlı ADC | GPIO35 |
| microSD CS / SCK / MISO / MOSI | 5 / 18 / 19 / 23 | LED / buton | GPIO2 / GPIO27 |

Dosyalar:
- [Şema PDF](hardware/gok_daq_esp32/gok_daq_esp32_schematic.pdf) · [KiCad projesi](hardware/gok_daq_esp32/kicad) · [Kart README](hardware/gok_daq_esp32/README.md)
- [Gerber](hardware/gok_daq_esp32/fab/gok_daq_esp32_gerbers.zip) · [BOM](hardware/gok_daq_esp32/fab/gok_daq_esp32_bom.csv) · [STEP](hardware/gok_daq_esp32/fab/gok_daq_esp32.step)
- [Protokol ve pin haritası](docs/GSL1_PROTOCOL_AND_PINMAP.md)

> Kart henüz üretilmedi; tasarım KiCad ERC/DRC ve otomatik yönlendirme düzeyinde doğrulandı.

## Hızlı başlangıç

Python 3.10+ yeterli.

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Ardından http://127.0.0.1:8000 adresini açın. Hazır başlatıcılar: `Start.command` (macOS, çift tık), `START.BAT` (Windows), `./start.sh` (Linux/macOS).

**Bağlantı** ekranında **GOK DAQ kartı**'nı seçin ve kartın portunu (`/dev/cu.usbserial-…` veya `COM3`) bağlayın.

```bash
python tools/gsl_emulator.py              # kart yokken: sahte seri port açar, firmware çıktısını taklit eder
python -m pytest -q                       # 771 test
arduino-cli compile --upload -p /dev/cu.usbserial-0001 --fqbn esp32:esp32:esp32 firmware/esp32_daq
```

## Ayrıntılar

<details>
<summary><b>GSL1 protokolü</b></summary>

Bütün kartlar aynı satırları üretir; program kanalları başlıktan otomatik tanır.

```text
#GSL1 board=gok-daq-esp32 fw=1.0 ch=piezo:V:5000,hall:mT:200,ntc:degC:10,aux:V:200
D,1234567,ntc=24.81,hall=-0.42            ← tek örnek (yavaş kanallar)
B,piezo,1234000,200,0.0123,0.0131,...     ← blok: ts0 µs, dt µs, değerler (hızlı kanal)
I,drop=0   /   E,ADS1115 yok              ← bilgi / hata
```

- Başlık açılışta ve 5 s'de bir tekrarlanır; program akışın ortasında bağlansa da kanalları öğrenir.
- 32-bit µs sayacının taşması ve kartın yeniden başlaması alıcıda düzeltilir; zaman ekseni geriye gitmez.
- PC'den karta gönderilebilen komutlar: `INFO`, `RATE <hz>`, `START`, `STOP`.

</details>

<details>
<summary><b>Firmware ve derleme</b></summary>

| Kod | Kart (FQBN) | Flash | RAM |
|---|---|---|---|
| [`esp32_daq`](firmware/esp32_daq) | `esp32:esp32:esp32` (çekirdek 4.0.0) | 332 KB (%25) | 25 KB (%7) |
| `esp32_daq` + Wi-Fi UDP | `esp32:esp32:esp32` | 998 KB (%76) | — |
| [`esp32_sd_logger`](firmware/esp32_sd_logger) | `esp32:esp32:esp32` | 387 KB (%29) | 25 KB (%7) |
| [`arduino_daq`](firmware/arduino_daq) | `arduino:avr:uno` / `nano` | 7,3 KB (%23 / %24) | 322 B (%15) |
| [`pico_daq`](firmware/pico_daq) | MicroPython | sözdizimi denetimi | — |

- **ESP32:** donanım zamanlayıcısı ve FreeRTOS kuyruğu ile 5 kHz piezo blokları; ADS1115'e kütüphanesiz, doğrudan register erişimi; kayıp örnek sayacı.
- **Arduino:** Timer1 CTC; gerçek örnekleme periyodu başlıkta yazılır; hız sınırı 115200 baud bütçesine göre.
- **SD datalogger:** buton ile başlat/durdur, `LOG_0001.GSL` dosyası, saniyede bir diske yazma.
- **Pico:** kesmede bellek ayırmayan MicroPython; tek ADC, kesmelere karşı korunarak paylaşılır.

Kodlar uygulamanın **Donanım & Kodlar** sayfasında da var: renklendirilmiş, kopyalanabilir ve ZIP olarak indirilebilir.

</details>

<details>
<summary><b>Proje yapısı</b></summary>

```
backend/
  main.py             FastAPI uygulaması, WebSocket, statik dosyalar
  lab/hardware.py     cihaz katmanı: GOK DAQ (GSL1), ESP32, Arduino, STM32, Pico, datalogger, Modbus RTU, TCP/UDP, NI-DAQ
  lab/engine.py       edinim motoru, halka tamponlar     lab/dsp.py   FFT, PSD, filtreler
  lab/recorder.py     süre sınırsız datalogger            firmware_api.py   firmware listesi, GSL içe aktarma
  suite/              Gelişmiş analiz: 70 mühendislik modülü (titreşim, rulman, güç kalitesi, belirsizlik…)
frontend/js/          scope.js · instruments.js · hwcode.js · sources.js · i18n.js (TR/EN)
firmware/             esp32_daq · arduino_daq · esp32_sd_logger · pico_daq
hardware/gok_daq_esp32/   şema, PCB görselleri, Gerber, BOM, STEP, KiCad projesi
tools/                gsl_emulator.py · make_readme_media.py · screenshots.sh · collect_i18n.py
docs/  tests/
```

</details>

<details>
<summary><b>Testler</b></summary>

771 test (`python -m pytest -q`):
- **GSL1 akışı:** ayrıştırıcı, 32-bit taşma, kartın yeniden başlaması, B blok zaman damgaları, gerçek pty üzerinden emülatör.
- **Firmware–program uyumu:** her firmware'in ürettiği satır biçimi programın ayrıştırıcısıyla karşılaştırılır.
- **Datalogger:** 60 s'lik tamponu aşan kayıt kayıpsız tamamlanıyor; aralık ortalamasında tekrar yok.
- **Sayısal doğruluk:** FFT harmonik genlikleri ve THD, A-ağırlığı, rainflow, Pt100 dönüşümü, Modbus CRC.

</details>

## Sınırlar

- **Kart üretilmedi, firmware gerçek kartta çalıştırılmadı.** Firmware derleniyor; yazılım tarafı, firmware çıktısını taklit eden emülatörle uçtan uca test edildi.
- **Derleme kapsamı:** ESP32 kodu yalnızca ESP32 çekirdeği 4.0.0 ile derlendi. Pico kodu yalnızca sözdizimi denetiminden geçti.
- **BOM eksikleri:** ESP32 DevKitC'nin oturacağı dişi header soketleri BOM'da yok. Montajlı sipariş vermeden önce BOM'a üretici parça numaraları (MPN/LCSC) eklenmeli.
- **Ağ:** Sunucu yalnızca `127.0.0.1` üzerinde dinler.

## Geliştirici

**Ömer İşcan** · Elektronik Teknolojisi · [LinkedIn](https://www.linkedin.com/in/%C3%B6mer-i%C5%9Fcan-9a64b52b6/) · [GitHub](https://github.com/sycore35)

## Lisans

MIT, bkz. [LICENSE](LICENSE).
