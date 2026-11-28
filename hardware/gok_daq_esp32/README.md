# GOK DAQ ESP32 v1.0 — sensör veri toplama taşıyıcı kartı

ESP32-DevKitC-32 (38 pin) üzerine oturan 2 katmanlı, 100 × 64 mm kart. Piezo, Hall, NTC ve 0–10 V analog girişlerini
ADS1115 (16 bit) ve ESP32'nin hızlı ADC'si ile okur; I²C sensör ve microSD modülü başlıkları vardır.
Tasarım sözleşmesi: `../../docs/GSL1_PROTOCOL_AND_PINMAP.md` §2.

## Blok şema

- **Piezo ön katmanı:** J1 → 1 kΩ seri + BAT54S (D2) kenetleme (GND/3V3) → U3A OPA2197 evirmeyen yükselteç, G = 1 + 100k/10k = 11,
  geri besleme 100 kΩ ∥ 100 pF; 10 MΩ ile VMID'ye öngerilim → çıkış 100 Ω + 10 nF → GPIO34 ve ADS1115 A0.
- **VMID (1.65 V):** 2×100 kΩ bölücü + 1 µF, U3B (aynı OPA2197'nin ikinci yarısı) gerilim izleyici. 10 MΩ öngerilim ve 10 kΩ referans ucu
  düşük empedanslı tampon çıkışına (VMID_BUF) bağlıdır.
- **AUX 0–10 V (J4):** 33 kΩ / 10 kΩ bölücü + BAT54S (D3) → GPIO35 ve ADS A3 (V = Vin × 4.3).
- **NTC (J3):** 10 kΩ referans (3V3) + harici 10 kΩ NTC → ADS A2. **Hall (J2):** 3V3/GND/OUT → ADS A1.
- **I²C:** ADS1115 (0x48, ADDR→GND), 4.7 kΩ pull-up ×2, J5 sensör başlığı. ALERT/RDY → GPIO4.
- **Diğer:** J6 microSD modül başlığı (SPI), D1 durum LED (GPIO2, 1 kΩ), SW1 kullanıcı butonu (GPIO27→GND), 3V3'te 10 µF + her IC'de 100 nF.
- Güç: DevKit USB 5V'u → DevKit 3V3 pini; kart yalnız 3V3 ve GND'yi kullanır (5V pini bağlanmadı).

## Pin haritası

| Sinyal | ESP32 | Kart |
|---|---|---|
| I²C SDA / SCL | GPIO21 / GPIO22 | U2, J5, pull-up |
| ADS ALERT/RDY | GPIO4 | U2 pin 2 |
| Piezo hızlı ADC | GPIO34 | U3A çıkışı (R5/C5 sonrası) |
| AUX hızlı ADC | GPIO35 | AUX bölücü çıkışı |
| SD CS / SCK / MISO / MOSI | GPIO5 / 18 / 19 / 23 | J6 pin 3/4/5/6 (pin1 3V3, pin2 GND) |
| Durum LED | GPIO2 | D1 + R13 |
| Buton | GPIO27 | SW1 → GND |

| ADS1115 | Sinyal | Konnektör |
|---|---|---|
| A0 | Piezo yükselteç çıkışı | — |
| A1 | Hall OUT | J2 (3V3/GND/OUT) |
| A2 | NTC bölücü | J3 (NTC/GND) |
| A3 | AUX bölücü | J4 (AUX/GND) |

Konnektörler: J1 PIEZO (5.08 mm vida klemensi, 2p), J2 HALL (3p), J3 NTC (2p), J4 AUX 0-10V (5.08 mm klemens, 2p), J5 I2C (4p), J6 SD (6p); 2.54 mm başlıklar.

## BOM özeti (toplam 32 parça kalemi / 25 satır, `fab/gok_daq_esp32_bom.csv`)

| Adet | Parça | Değer | Paket |
|---|---|---|---|
| 1 | U1 ESP32-DevKitC-32 | — | 2×19 pin, 25.4 mm aralık |
| 1 | U2 ADS1115IDGS | — | MSOP-10 |
| 1 | U3 OPA2197 | — | SOIC-8 |
| 2 | D2, D3 BAT54S | — | SOT-23 |
| 1 | D1 LED | kırmızı | 5 mm THT |
| 1 | SW1 | 6 mm buton | THT |
| 9 | R | 100, 1k×2, 4.7k×2, 10k×3, 33k, 100k×3, 10M | 0805 (toplam 13 direnç) |
| 6 | C | 100nF×2, 10µF, 100pF, 10nF, 1µF | 0805 |
| 2 + 4 | J1, J4 / J2, J3, J5, J6 | klemens 5.08 / başlık 2.54 | THT |

Not: ESP32 kartı için yerleşik dişi soket (2×19, 2.54 mm) ayrıca alınmalıdır; footprint yalnızca delik/pad geometrisidir.
Üç adet M3 montaj deliği (H1–H3, 3.2 mm) BOM dışıdır.

## Doğrulama durumu (dürüst)

- **ERC:** 0 hata, 0 uyarı.
- **Rotalama:** %100 (açık bağlantı yok), 2 katman, GND dökümü her iki yüzde.
- **DRC (şematik eşlik dahil):** 0 hata, 27 uyarı: 4 silkscreen uyarısı (kenar/üst üste/bakır üstü) ve 23 `net_conflict` —
  ESP32 modülünün kullanılmayan pinleri bağlantısızdır (şematikte net yok), zararsızdır.
- Kural: iz 0.2 mm, açıklık 0.15 mm (MSOP-10 pad aralığı için), via 0.8/0.4 mm — JLCPCB 2 katman sınırları içinde.
- Sınırlar: devre SPICE ile bu kartta ayrıca simüle edilmedi; kart henüz üretilip denenmedi. Dördüncü montaj deliği (sol) analog
  bölgede yer olmadığı için yok. Şematik, bloklar arası bağlantıları net etiketleriyle gösterir.

## JLCPCB sipariş adımları

1. jlcpcb.com → Order Now → `fab/gok_daq_esp32_gerbers.zip` yükle.
2. 2 katman, 1.6 mm, HASL (veya ENIG), 100 × 64 mm; adet seçimi.
3. İsteğe bağlı SMD montaj: `fab/gok_daq_esp32_bom.csv` ve `fab/gok_daq_esp32_cpl.csv` yükle; LCSC parça numaralarını
   eşleştir (BOM'da MPN sütunu boştur, elle doldurulmalı). THT parçaları (ESP32 soketi, klemens, başlık, buton, LED) elle lehimlenir.
4. Gerber önizlemesinde silkscreen "GOK DAQ ESP32 v1.0" ve konnektör etiketlerini kontrol et, siparişi ver.

## Montaj ve test sırası

1. SMD pasifler, BAT54S, ardından U2 (MSOP) ve U3 (SOIC); lehim sonrası 3V3–GND kısa devre ölçümü.
2. THT: ESP32 dişi soketleri, klemens/başlıklar, buton, LED.
3. DevKit'i takmadan 3V3 beslemesiyle VMID = 1.65 V (U3B çıkışı) ve U3A çıkışı ≈ 1.65 V (girişsiz) kontrol et.
4. DevKit'i tak; I²C taraması 0x48'i göstermeli; A1–A3 okumaları, GPIO34/35 ADC, LED ve buton testi.
5. J1'e piezo bağla, 5 kHz bloklarla genlik/ölçek (V = (Vin − 1.65)/11) doğrula; AUX'a bilinen gerilim ver (V = Vin × 4.3).
6. microSD modülünü J6'ya tak (CS=GPIO5) ve yazma testi yap.

## Dosyalar

`gok_daq_esp32_schematic.pdf/.svg`, `images/` (3D üst/alt/iso PNG, PCB üst/alt SVG), `fab/` (Gerber ZIP, BOM, CPL, STEP),
`kicad/` (proje, `Piezo` yerel kütüphanesi, erc.json, drc.json). Arayüz için `../manifest.json`.
