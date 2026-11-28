"""Sensör tohum veritabanı (m05). Değerler üretici veri sayfalarından tipik/azami değerlerdir; ürün sürümüne göre doğrulayın.
sens: V başına fiziksel birim katsayısı (linear=True ise  x = (V - v0) / sens)."""
CATEGORIES = ["Piezoelectric", "Hall Effect", "Accelerometer", "Gyroscope", "IMU", "Temperature", "Pressure", "Force",
              "Load Cell", "Strain Gauge", "Displacement", "Proximity", "Position", "Current", "Voltage", "Humidity",
              "Gas", "Flow", "Acoustic", "Light", "Magnetic Field"]


def S(id, brand, model, cat, principle, rng, sens, res, acc, lin, bw, f_res, top, conn, out, unit, linear=False, v0=0.0, k=None, sens_v=None, note=""):
    return {"id": id, "brand": brand, "model": model, "category": cat, "principle": principle, "range": rng,
            "sensitivity": sens, "resolution": res, "accuracy": acc, "linearity": lin, "freq_response": bw,
            "resonance_hz": f_res, "op_temp": top, "connection": conn, "output": out, "unit": unit, "linear": linear,
            "v0": v0, "sens_v": sens_v, "note": note}


SENSORS = [
    S("piezo_disk27", "Genel", "Piezo seramik disk 27 mm (PZT)", "Piezoelectric", "Piezoelektrik yük üretimi (PZT-5)", "darbe/titreşim, ≤ ±30 V (korumalı)",
      "yük çıkışlı (tipik ~ 20 nF kapasite)", "yükselticiye bağlı", "—", "—", "≈ 100 Hz … 20 kHz (yük yükseltici ile)", 4600, "-20 … +70 °C",
      "2 tel (BNC/ lehim)", "Yük / yüksek empedanslı gerilim", "V"),
    S("drv5055z1", "Texas Instruments", "DRV5055Z1", "Hall Effect", "Lineer Hall etkisi", "±21 mT (Vcc = 5 V)", "100 mV/mT (5 V)", "gürültü ≈ 0.07 mT_rms (BW 20 kHz)",
      "±2.5 % (tipik)", "±1 %", "20 kHz", None, "-40 … +125 °C", "3 pin (VCC/GND/OUT)", "Analog ratiometrik, Vq = 2.5 V", "mT", True, 2.5, sens_v=0.100),
    S("adxl345", "Analog Devices", "ADXL345", "Accelerometer", "MEMS kapasitif", "±2/4/8/16 g", "3.9 mg/LSB (tam çözünürlük, 13 bit)", "13 bit (±16 g)", "±%1 duyarlılık hatası (tipik)",
      "—", "0.1 … 3200 Hz ODR (BW = ODR/2)", None, "-40 … +85 °C", "I²C / SPI (2.0-3.6 V)", "Dijital", "g"),
    S("mpu6050_gyro", "TDK InvenSense", "MPU-6050 (jiroskop)", "Gyroscope", "MEMS Coriolis", "±250/500/1000/2000 °/s", "131 LSB/(°/s) (±250)", "16 bit", "±%3 (tipik)",
      "±%0.2", "5 … 256 Hz (DLPF)", None, "-40 … +85 °C", "I²C", "Dijital", "°/s"),
    S("mpu6050_imu", "TDK InvenSense", "MPU-6050 (6 eksen IMU)", "IMU", "MEMS ivmeölçer + jiroskop", "±2…16 g, ±250…2000 °/s", "16384 LSB/g (±2 g)", "16 bit", "±%3 (tipik)",
      "±%0.5", "5 … 260 Hz (DLPF)", None, "-40 … +85 °C", "I²C", "Dijital", "g, °/s"),
    S("pt100", "Genel (IEC 60751)", "PT100 sınıf A", "Temperature", "Platin direnç (α = 0.00385 /°C)", "-200 … +600 °C", "≈ 0.385 Ω/°C (0 °C yakını)", "arayüze bağlı", "±(0.15 + 0.002·|T|) °C",
      "—", "ısıl zaman sabiti 1-10 s", None, "-200 … +600 °C", "2/3/4 tel", "Direnç (100 Ω @ 0 °C)", "°C"),
    S("tc_k", "Genel (IEC 60584)", "K tipi termokupl (Ni-Cr / Ni-Al)", "Temperature", "Seebeck etkisi", "-200 … +1260 °C (sınıf 1: -40…1000)", "≈ 41 µV/°C", "arayüze bağlı", "±1.5 °C veya ±%0.4 (sınıf 1)",
      "—", "ısıl zaman sabiti 0.1-5 s", None, "-270 … +1372 °C (tel)", "2 tel (soğuk bağlantı kompanzasyonu)", "mV", "°C"),
    S("ds18b20", "Analog Devices (Maxim)", "DS18B20", "Temperature", "Yarı iletken, 1-Wire", "-55 … +125 °C", "0.0625 °C (12 bit)", "12 bit", "±0.5 °C (-10…+85 °C)", "—", "dönüşüm ≤ 750 ms", None,
      "-55 … +125 °C", "1-Wire", "Dijital", "°C"),
    S("bmp280", "Bosch", "BMP280", "Pressure", "Piezorezistif MEMS", "300 … 1100 hPa", "0.16 Pa (ultra yüksek çözünürlük)", "20 bit", "±1 hPa (mutlak)", "—", "ODR ≤ 157 Hz", None,
      "-40 … +85 °C", "I²C / SPI", "Dijital", "hPa"),
    S("mpx5700ap", "NXP", "MPX5700AP", "Pressure", "Piezorezistif, yükselticili", "15 … 700 kPa", "6.4 mV/kPa", "analog", "±%2.5 (0-85 °C)", "±%0.25", "yanıt ≈ 1 ms", None,
      "-40 … +125 °C", "3 pin", "Analog 0.2 … 4.7 V", "kPa", True, 0.2 - 6.4e-3 * 15, sens_v=0.0064),
    S("fsr402", "Interlink", "FSR 402", "Force", "Kuvvete duyarlı direnç", "0.2 … 20 N", "doğrusal değil", "—", "±%10-25", "yok (log-log)", "yanıt ≈ 2 ms", None, "-30 … +70 °C", "2 pin", "Direnç", "N"),
    S("lc5kg", "Genel", "Yük hücresi 5 kg + HX711", "Load Cell", "Gerinim ölçerli köprü (1.0 mV/V)", "0 … 5 kg", "1.0 ± 0.15 mV/V (tipik)", "24 bit (HX711)", "±%0.05 FS", "±%0.05 FS", "HX711: 10/80 SPS", None,
      "-10 … +40 °C", "4 tel köprü", "mV/V", "kg"),
    S("sg120", "Genel", "Folyo gerinim ölçer 120 Ω (GF ≈ 2.1)", "Strain Gauge", "Direnç değişimi ΔR/R = GF·ε", "±%0.2-0.5 gerinim (≈ 2000-5000 µε)", "GF ≈ 2.1", "köprü/yükselticiye bağlı", "GF ±%1", "±%0.1", "DC … > 100 kHz", None,
      "-30 … +80 °C", "2 tel / köprü", "Direnç", "µε"),
    S("vl53l0x", "STMicroelectronics", "VL53L0X", "Displacement", "Işık uçuş süresi (ToF)", "30 … 1200 mm", "1 mm", "1 mm", "±3 % (tipik)", "—", "≤ 50 Hz", None, "-20 … +70 °C", "I²C", "Dijital", "mm"),
    S("lj12a3", "Genel", "LJ12A3-4-Z/BX", "Proximity", "Endüktif yakınlık (metal)", "0 … 4 mm algılama", "—", "—", "±%10 algılama mesafesi", "—", "anahtarlama ≈ 0.5 kHz", None, "-25 … +70 °C",
      "3 tel (6-36 V DC, NPN)", "Dijital anahtar", "mm"),
    S("as5600", "ams-OSRAM", "AS5600", "Position", "Manyetik açısal kodlayıcı (Hall)", "0 … 360°", "0.0879° (12 bit)", "12 bit", "tipik INL ±1.5°", "—", "ODR ≈ 150 Hz (hızlı mod)", None, "-40 … +125 °C",
      "I²C / analog", "Dijital veya analog", "°"),
    S("acs712_5b", "Allegro", "ACS712ELCTR-05B", "Current", "Hall etkisi akım sensörü", "±5 A", "185 mV/A", "gürültü ≈ 21 mV_pp", "±%1.5", "±%1", "80 kHz", None, "-40 … +85 °C", "3 pin", "Analog, Vq = 2.5 V", "A", True, 2.5,
      sens_v=0.185),
    S("ina219", "Texas Instruments", "INA219", "Voltage", "Şönt/yol gerilimi ΔΣ", "0 … 26 V (yol), ±320 mV (şönt)", "4 mV/LSB (yol), 10 µV/LSB (şönt)", "12 bit", "±%0.5 (tipik)", "—", "ODR ≤ 1 kHz", None,
      "-40 … +125 °C", "I²C", "Dijital", "V"),
    S("dht22", "Aosong", "DHT22 (AM2302)", "Humidity", "Kapasitif polimer", "0 … 100 %RH", "0.1 %RH", "16 bit", "±2 %RH (tipik), ±5 %RH (azami)", "—", "örnekleme ≤ 0.5 Hz", None, "-40 … +80 °C",
      "tek tel", "Dijital", "%RH"),
    S("mq135", "Hanwei", "MQ-135", "Gas", "SnO₂ yarı iletken", "10 … 1000 ppm (NH₃, benzen, CO₂ ...)", "log-log, kalibrasyon gerekir", "analog", "kalibrasyon şart", "yok", "ısınma > 24 s", None, "-10 … +45 °C",
      "4 pin (heater 5 V)", "Analog direnç", "ppm"),
    S("yfs201", "Genel", "YF-S201", "Flow", "Hall türbin", "1 … 30 L/dk", "f ≈ 7.5·Q (Hz, Q L/dk) = 450 darbe/L", "—", "±%10", "—", "darbe çıkışı", None, "-25 … +80 °C", "3 tel", "Darbe", "L/dk"),
    S("inmp441", "TDK InvenSense", "INMP441", "Acoustic", "MEMS mikrofon (I²S)", "AOP 120 dB SPL", "-26 dBFS @ 94 dB SPL", "24 bit", "±1 dB (hassasiyet)", "—", "60 Hz … 15 kHz", None, "-40 … +85 °C", "I²S", "Dijital", "dB SPL"),
    S("bh1750", "ROHM", "BH1750FVI", "Light", "Fotodiyot + ADC", "1 … 65535 lx", "1 lx (H-mod)", "16 bit", "±%20", "—", "ölçüm 120-180 ms", None, "-40 … +85 °C", "I²C", "Dijital", "lx"),
    S("hmc5883l", "Honeywell", "HMC5883L", "Magnetic Field", "Anizotropik manyetorezistif", "±1.3 … ±8.1 Gauss", "0.92 mG/LSB (±1.3 Ga)", "12 bit", "±%1-2 (yön ~ 1-2°)", "—", "≤ 160 Hz", None, "-30 … +85 °C", "I²C", "Dijital", "Gauss"),
]
SENSOR_BY_ID = {s["id"]: s for s in SENSORS}
