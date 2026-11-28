# esp32_sd_logger - bilgisayarsız kayıt

Aynı GOK DAQ kartı; microSD (SPI) ve SW1 düğmesi kullanılır.

| Sinyal | Pin |
|---|---|
| SD CS / SCK / MISO / MOSI | GPIO5 / 18 / 19 / 23 |
| SW1 (GND'ye, iç pull-up) | GPIO27 |
| LED | GPIO2 (kayıtta 2 Hz yanıp söner, beklemede kısa nabız, SD hatasında hızlı) |
| Piezo | GPIO34 (1 kHz RMS/tepe), ADS A0 (10 Hz) |
| ADS1115 / MPU6050 | GPIO21/22, 0x48 / 0x68 |

SW1 ile kayıt başlar/durur; her kayıt yeni dosya (`LOG_0001.GSL`, ...). İlk satır `#GSL1` başlığı, sonra `I,start=<derleme zamanı>` (kartta RTC yok, bu gerçek saat DEĞİL derleme zamanıdır) ve 10 Hz `D` satırları: `piezo, hall, ntc, aux, piezo_rms, piezo_pk` (+ `ax, ay, az`). Dosya her 1 s flush edilir; kartı kayıt dururken çıkarın. Dosyayı programda "GSL dosyası içe aktar" ile açın.

FAT32 biçimli kart kullanın. Ek kütüphane gerekmez (ESP32 çekirdeğinin `SD`, `SPI`, `Wire` kütüphaneleri).

## Yükleme
Arduino IDE: "esp32 by Espressif Systems" paketi, kart "ESP32 Dev Module". arduino-cli:
```
arduino-cli compile --fqbn esp32:esp32:esp32 firmware/esp32_sd_logger
arduino-cli upload -p /dev/cu.usbserial-XXXX --fqbn esp32:esp32:esp32 firmware/esp32_sd_logger
```
