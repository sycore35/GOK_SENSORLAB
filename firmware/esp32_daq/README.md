# esp32_daq - GOK DAQ kartı (ESP32-DevKitC)

| Sinyal | Pin |
|---|---|
| Piezo (yükselteç çıkışı) | GPIO34 (ADC1_CH6), 5 kHz |
| ADS1115 SDA / SCL | GPIO21 / GPIO22 (adres 0x48) |
| ADS1115 ALERT/RDY | GPIO4 (kartta bağlı; kod OS bitini yoklar) |
| ADS A1 / A2 / A3 | hall / NTC / aux |
| MPU6050 (isteğe bağlı) | J5, adres 0x68 |
| Durum LED / | GPIO2 (nabız = akış, sürekli = durdu, hızlı yanıp sönme = ADS1115 yok) |

Kanallar: `piezo` (V, 5 kHz, B blok), `hall` (mT), `ntc` (degC), `aux` (V) ~200/10/200 Hz, varsa `ax/ay/az` (g, 200 Hz). Kayıp: `I,drop=<n>`. Wi-Fi UDP için dosyada `#define WIFI_UDP 1` ve SSID/şifre/hedef IP sabitlerini düzenleyin; programda "Ağ akışı (UDP)" ile dinleyin.

NTC bölücü varsayımı: 10 kΩ referans 3V3 tarafında, NTC GND tarafında. Ters ise `ntcCelsius()` formülünü değiştirin.

## Yükleme
**Arduino IDE:** Kart yöneticisinden "esp32 by Espressif Systems" (2.x veya 3.x) kurun, kart "ESP32 Dev Module", `esp32_daq.ino` dosyasını açıp Yükle. Ek kütüphane gerekmez. İzleme/seri hız: 921600.

**arduino-cli:**
```
arduino-cli core install esp32:esp32
arduino-cli compile --fqbn esp32:esp32:esp32 firmware/esp32_daq
arduino-cli upload -p /dev/cu.usbserial-XXXX --fqbn esp32:esp32:esp32 firmware/esp32_daq
```
