# GOK SensorScope — GSL1 seri protokolü ve kart pin haritası

Bu belge yazılım, firmware ve donanımın **ortak sözleşmesidir**. Üçü de buna uyar.

## 1. GSL1 protokolü (ASCII, satır sonu `\n`)

Bütün kartlar (ESP32 DAQ, Arduino, Pico, SD logger dosyası) aynı satırları üretir. Program kanalları başlıktan otomatik tanır.

| Satır | Biçim | Örnek |
|---|---|---|
| Başlık | `#GSL1 board=<id> fw=<sürüm> ch=<ad>:<birim>:<fs_hz>[,...]` | `#GSL1 board=gok-daq-esp32 fw=1.0 ch=piezo:V:5000,hall:mT:200,ntc:degC:10,aux:V:200,ax:g:200,ay:g:200,az:g:200` |
| Tek örnek (yavaş kanallar) | `D,<ts_us>,<ad>=<değer>[,<ad>=<değer>...]` | `D,1234567,ntc=24.81,hall=-0.42` |
| Blok (hızlı kanal) | `B,<ad>,<ts0_us>,<dt_us>,<v1>,<v2>,...` (en çok 100 değer) | `B,piezo,1234000,200,0.0123,0.0131,...` |
| Bilgi / hata | `I,<metin>` / `E,<metin>` | `E,ADS1115 yok` |

- `ts_us`: kartın kendi mikrosaniye sayacı (`micros()` / `esp_timer_get_time()`); 32-bit taşma olabilir — alıcı taşmayı düzeltir.
- Başlık açılışta ve **her 5 s'de bir** tekrar gönderilir (program akışın ortasında bağlansa da kanalları öğrenir).
- Birimler ASCII yazılır: `V`, `mV`, `mT`, `degC`, `g`, `dps`, `bar`, `Pa`, `A`, `%RH`. Program `degC` → `°C` gösterir.
- Değerler fiziksel birimdedir (firmware kalibrasyonu/ölçeklemeyi yapar). Ham ADC istenirse birim `raw`.
- PC → kart komutları (isteğe bağlı, satır): `INFO` (başlığı hemen gönder), `RATE <hz>` (hızlı kanal), `START`, `STOP`.
- Bant genişliği: 460800 baud ≈ 46 kB/s. 5 kHz piezo bloğu ≈ 35 kB/s; yavaş kanallar ≈ 5 kB/s. ESP32 varsayılanı **921600 baud** (pay bırakır), Arduino **115200**, Pico USB-CDC (baud önemsiz).

## 2. GOK-DAQ-ESP32 kartı pin haritası (ESP32-DevKitC-32, 38 pin)

| Sinyal | ESP32 pini | Kart üzerinde | Not |
|---|---|---|---|
| I²C SDA | GPIO21 | ADS1115 + J5 (I²C sensör, 4 pin) | 4.7 kΩ pull-up 3V3 |
| I²C SCL | GPIO22 | ADS1115 + J5 | 4.7 kΩ pull-up 3V3 |
| ADS1115 ALERT/RDY | GPIO4 | U2 pin ALRT | dönüşüm hazır kesmesi |
| Piezo hızlı ADC | GPIO34 (ADC1_CH6) | U3A OPA2197 çıkışı → 100 Ω/10 nF | 5 kHz örnekleme |
| AUX hızlı ADC | GPIO35 (ADC1_CH7) | AUX bölücü çıkışı | 0–10 V girişi → 0–2.33 V (÷4.3) |
| microSD CS | GPIO5 | J6 microSD | SPI |
| microSD SCK / MISO / MOSI | GPIO18 / GPIO19 / GPIO23 | J6 | SPI (VSPI) |
| Durum LED | GPIO2 | D1 (+ DevKit LED) | 1 kΩ |
| Kullanıcı butonu | GPIO27 | SW1 → GND | iç pull-up |

**ADS1115 (U2, adres 0x48, ADDR→GND, VDD 3V3):**

| ADS girişi | Sinyal | Ölçek (firmware) |
|---|---|---|
| A0 | Piezo yükselteç çıkışı (VMID=1.65 V merkezli) | V = (Vin − 1.65) / G, G = 11 → piezo gerilimi |
| A1 | Hall DRV5055A1 çıkışı (J2: 3V3/GND/OUT) | B[mT] = (Vin − 1.65) / 0.060 (3.3 V'ta 60 mV/mT) |
| A2 | NTC 10 kΩ (B=3950) – 10 kΩ referans bölücü (J3) | Steinhart–Hart / Beta |
| A3 | AUX 0–10 V girişi (J4): 33 kΩ / 10 kΩ bölücü + BAT54S kenetleme | V = Vin × 4.3 |

**Analog ön katman:**
- VMID: 2×100 kΩ bölücü + 1 µF, U3B (OPA2197 ikinci yarı) gerilim izleyici → 1.65 V.
- Piezo (J1, 2 pin): 1 kΩ seri + BAT54S kenetleme (GND/3V3) + 10 MΩ öngerilim (tamponlu VMID_BUF) → U3A evirmeyen yükselteç, G = 1 + 100k/10k = 11, geri besleme 100 kΩ ∥ 100 pF (≈16 kHz kutup).
- Çıkış: 100 Ω + 10 nF (anti-aliasing ≈ 160 kHz) → GPIO34 ve ADS A0.
- I²C sensör başlığı J5 (3V3, GND, SDA, SCL): MPU6050 / ADXL345 ivmeölçer (ax, ay, az).
- Güç: DevKit USB 5V; kart 3V3'ü DevKit'in 3V3 pininden alır. 3V3'te 10 µF + her IC'de 100 nF.

## 3. Firmware kanal adları (bütün kartlarda aynı)

| Kanal | Birim | ESP32 DAQ | Arduino Uno/Nano | Pico | SD logger |
|---|---|---|---|---|---|
| piezo | V | GPIO34, 5 kHz blok | A0, ~500 Hz | GP26 (ADC0), 2 kHz blok | ADS A0 |
| hall | mT | ADS A1 | A1 (DRV5055 5 V: 100 mV/mT, Vq=2.5 V) | GP27 | ADS A1 |
| ntc | degC | ADS A2 | A2 | GP28 | ADS A2 |
| aux | V | ADS A3 / GPIO35 | A3 | — | ADS A3 |
| ax, ay, az | g | J5 MPU6050 (varsa) | — | — | J5 |
