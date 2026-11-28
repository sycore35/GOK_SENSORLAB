# GÖK SENSORLAB — Seri Haberleşme Protokolü Belgesi

> [!IMPORTANT] Gerçek Firmware Doğrulama Durumu
> Proje deposunda şu an fiziksel ESP32 kartı üzerine yüklenmiş nihai bir firmware kaynak kodu (`.ino` / `.cpp`) yer almamaktadır.
> Bu nedenle seri protokol **"mevcut firmware ile %100 doğrulanmış" kabul edilemez**.
> Masaüstü yazılımındaki `UniversalSensorParser` motoru, donanımdan soyutlanmış (hardware-agnostic) çalışacak şekilde tasarlanmış olup sahada kullanılabilecek 5 farklı popüler veri biçimini tanıyabilmektedir. Bu belge, ESP32 firmware geliştiricisinin uyması gereken sözleşmeyi (data contract) tanımlar.

Bu belge, ESP32 mikrodenetleyicisi ile GÖK SENSORLAB yazılımı arasındaki USB-Seri (UART) protokollerini tanımlar.

Yazılım bünyesindeki `UniversalSensorParser` motoru, gelen veriyi otomatik olarak analiz eder ve aşağıdaki 5 formattan herhangi birini hiçbir ayar değiştirmeden anında tanır.

---

## 1. Desteklenen 5 Seri Veri Formatı

### Mod 1: Basit Çift Değer CSV (En Hızlı Başlangıç)
Mikrodenetleyici kodunda karmaşık çerçeve yazmaya gerek duymadan anında veri aktarımı sağlar.

**Örnek Satır:**
```
1650.0, 2512.5\n
```
- **Sütun 1:** `piezo_mv` (Piezoelektrik gerilimi, mV)
- **Sütun 2:** `hall_raw_mv` (Hall sensörü ham gerilimi, mV)

**Örnek Arduino/ESP32 Kodu:**
```cpp
void loop() {
    float piezo = analogReadMilliVolts(34);
    float hall = readADS1115(); // mV
    Serial.print(piezo, 1);
    Serial.print(",");
    Serial.println(hall, 1);
    delay(1);
}
```

---

### Mod 2: Zamanlı Üçlü CSV (Jitter Korumalı)
İşletim sistemi USB tampon gecikmelerini (serial latency jitter) önlemek amacıyla mikrodenetleyicinin kendi `millis()` zamanlayıcısını içerir.

**Örnek Satır:**
```
1042, 1650.0, 2512.5\n
```
- **Sütun 1:** `ts_ms` (Cihaz zaman damgası, milisaniye)
- **Sütun 2:** `piezo_mv`
- **Sütun 3:** `hall_raw_mv`

---

### Mod 3: Çift Kanal Çerçevesi (S2) — Standart Endüstriyel Protokol
Mikrosaniyelik zaman damgası ve paket sıra numarası (sequence) ile paket kaybı takibi yapar.

**Örnek Satır:**
```
S2,42,153000,1650.0,2512.5\n
```
- **Alan 1:** `S2` (Protokol başlığı)
- **Alan 2:** `42` (Paket sıra numarası, 0–65535 döngüsel)
- **Alan 3:** `153000` (ESP32 `micros()` zaman damgası)
- **Alan 4:** `1650.0` (Piezo gerilimi, mV)
- **Alan 5:** `2512.5` (Hall gerilimi, mV)

---

### Mod 4: Geriye Dönük Uyumlu Çerçeve (S)
Mevcut tek kanallı piezo DAQ yazılımlarının birim testlerini bozmadan 6. sütun olarak manyetik alanı ekleyen formattır.

**Örnek Satır:**
```
S,42,153000,1024,1650.0,2512.5\n
```
- **Alan 1:** `S`
- **Alan 2:** `seq`
- **Alan 3:** `ts_us`
- **Alan 4:** `adc_raw`
- **Alan 5:** `piezo_mv`
- **Alan 6:** `hall_raw_mv`

---

### Mod 5: Esnek JSON Satırı
Sıcaklık veya durum bayrakları gibi ek sensörler eklendiğinde sütun sırası bağımlılığını ortadan kaldırır.

**Örnek Satır:**
```json
{"hall": 2512.5, "piezo": 1650.0, "seq": 42}
```

---

### Mod 6: Tekil Hall Gerilimi
Yalnızca Hall sensörü okunduğunda doğrudan sayıyı veya anahtarlı ifadeyi kabul eder.

**Örnek Satırlar:**
```
2512.5\n
HALL:2512.5\n
H:2512.5\n
```

---

## 2. Seri Port Parametreleri
- **Varsayılan Baud Rate:** 115200 (Yüksek hızlı veri akışı için 460800 veya 921600 önerilir).
- **Veri Bitleri:** 8
- **Eşlik (Parity):** Yok (None)
- **Durdurma Biti (Stop bit):** 1
- **Satır Sonu:** `\n` veya `\r\n`

