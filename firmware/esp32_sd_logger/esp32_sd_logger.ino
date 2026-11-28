/*
 * GOK DAQ - ESP32 SD kart kaydedici (bilgisayarsız kayıt, GSL1 dosyası)
 *
 * Aynı kart (docs/GSL1_PROTOCOL_AND_PINMAP.md). SW1 (GPIO27) kaydı başlatır/durdurur.
 * Her kayıt SD kartta yeni bir dosyadır: LOG_0001.GSL, LOG_0002.GSL ...
 * Dosya GSL1 satırlarıdır (ilk satır başlık); programda "GSL dosyası içe aktar" ile açılır.
 *
 * Kaydedilen kanallar (10 Hz, tek "D" satırı):
 *   piezo (ADS A0), hall (A1), ntc (A2), aux (A3), varsa ax/ay/az (MPU6050),
 *   piezo_rms ve piezo_pk: GPIO34'ten 1 kHz örneklenen son 100 ms'nin RMS ve tepe değeri (V)
 * Zaman damgası kayıt başlangıcından itibaren mikrosaniyedir (32-bit; 71 dk sonra taşar, program düzeltir).
 * Kart RTC içermez: "I,start=" satırı DERLEME ZAMANINI yazar (gerçek kayıt saati değildir).
 * SD için SPI: CS=GPIO5, SCK=18, MISO=19, MOSI=23. LED (GPIO2): kayıtta 2 Hz yanıp söner,
 * beklemede kısa nabız, SD hatasında hızlı yanıp söner. Dosya her 1 s'de flush edilir.
 */
#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include <Wire.h>
#include "esp_timer.h"

static const int PIN_SDA = 21, PIN_SCL = 22, PIN_PIEZO = 34, PIN_LED = 2, PIN_BTN = 27, PIN_SD_CS = 5;
static const char *BOARD_ID = "gok-sd-esp32";
static const char *FW_VER = "1.0";

static const float VMID = 1.65f, PIEZO_GAIN = 11.0f, HALL_V_PER_MT = 0.060f, AUX_SCALE = 4.3f;
static const float NTC_R0 = 10000.0f, NTC_BETA = 3950.0f, NTC_RREF = 10000.0f, VCC = 3.3f;
static const uint8_t ADS_ADDR = 0x48, MPU_ADDR = 0x68;
static const float ADS_LSB_V = 0.000125f;           // ±4.096 V
static const uint32_t LOG_PERIOD_US = 100000;       // 10 Hz
static const uint32_t FLUSH_PERIOD_MS = 1000;

static bool adsOk = false, mpuOk = false, sdOk = false, recording = false;
static File logFile;
static char logName[24];
static uint32_t recStartUs = 0, nextLogUs = 0, lastFlushMs = 0;
static TaskHandle_t samplerHandle;
static hw_timer_t *timer = nullptr;

// 1 kHz piezo özeti (örnekleme görevi yazar, loop okur)
static portMUX_TYPE accMux = portMUX_INITIALIZER_UNLOCKED;
static float accSumSq = 0, accPk = 0;
static uint32_t accN = 0;

static void IRAM_ATTR onTimer() {
  BaseType_t w = pdFALSE;
  vTaskNotifyGiveFromISR(samplerHandle, &w);
  if (w) portYIELD_FROM_ISR();
}

static void samplerTask(void *) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    float v = ((float)analogReadMilliVolts(PIN_PIEZO) * 0.001f - VMID) / PIEZO_GAIN;
    portENTER_CRITICAL(&accMux);
    accSumSq += v * v; accN++;
    if (fabsf(v) > accPk) accPk = fabsf(v);
    portEXIT_CRITICAL(&accMux);
  }
}

static void startTimer1kHz() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  timer = timerBegin(1000000); timerAttachInterrupt(timer, &onTimer); timerAlarm(timer, 1000, true, 0);
#else
  timer = timerBegin(0, 80, true); timerAttachInterrupt(timer, &onTimer, true);
  timerAlarmWrite(timer, 1000, true); timerAlarmEnable(timer);
#endif
}

// ---- I2C / ADS1115 (bloklayan okuma: 10 Hz'de sorun değil) ----
static bool wr16(uint8_t a, uint8_t r, uint16_t v) {
  Wire.beginTransmission(a); Wire.write(r); Wire.write(v >> 8); Wire.write(v & 0xFF);
  return Wire.endTransmission() == 0;
}
static bool rd16(uint8_t a, uint8_t r, uint16_t &v) {
  Wire.beginTransmission(a); Wire.write(r);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom((int)a, 2) != 2) return false;
  v = (uint16_t)Wire.read() << 8; v |= Wire.read(); return true;
}
static bool present(uint8_t a) { Wire.beginTransmission(a); return Wire.endTransmission() == 0; }

static bool adsMeasure(int ch, float &volts) {
  uint16_t cfg = 0x8000 | ((uint16_t)(4 + ch) << 12) | (1 << 9) | 0x0100 | (7 << 5) | 0x0003;
  if (!wr16(ADS_ADDR, 0x01, cfg)) return false;
  uint32_t t0 = micros();
  uint16_t c;
  do {
    delayMicroseconds(200);
    if (rd16(ADS_ADDR, 0x01, c) && (c & 0x8000)) {
      uint16_t raw;
      if (!rd16(ADS_ADDR, 0x00, raw)) return false;
      volts = (int16_t)raw * ADS_LSB_V; return true;
    }
  } while (micros() - t0 < 10000);
  return false;
}

static float ntcCelsius(float vin) {
  if (vin < 0.02f || vin > VCC - 0.02f) return NAN;
  float r = NTC_RREF * vin / (VCC - vin);
  return 1.0f / (1.0f / 298.15f + logf(r / NTC_R0) / NTC_BETA) - 273.15f;
}

// ---- Derleme zamanı -> "YYYY-MM-DD HH:MM:SS" ----
static void compileTime(char *out, size_t n) {
  static const char *mon = "JanFebMarAprMayJunJulAugSepOctNovDec";
  char m[4] = {__DATE__[0], __DATE__[1], __DATE__[2], 0};
  int mi = (strstr(mon, m) - mon) / 3 + 1;
  snprintf(out, n, "%.4s-%02d-%02d %s", __DATE__ + 7, mi, atoi(__DATE__ + 4), __TIME__);
}

static void writeHeader() {
  char ct[48]; compileTime(ct, sizeof ct);
  logFile.printf("#GSL1 board=%s fw=%s ch=piezo:V:10,hall:mT:10,ntc:degC:10,aux:V:10,piezo_rms:V:10,piezo_pk:V:10", BOARD_ID, FW_VER);
  if (mpuOk) logFile.print(",ax:g:10,ay:g:10,az:g:10");
  logFile.printf("\nI,start=%s\n", ct);
}

static bool openNewLog() {
  bool free = false;
  for (int i = 1; i <= 9999 && !free; i++) {
    snprintf(logName, sizeof logName, "/LOG_%04d.GSL", i);
    free = !SD.exists(logName);
  }
  if (!free) return false;      // DUZELTME: 9999 dosya dolunca eskiden LOG_9999'un USTUNE ekleniyordu (veri karisiyordu)
  logFile = SD.open(logName, FILE_WRITE);
  if (!logFile) return false;
  writeHeader();
  return true;
}

static void startRecording() {
  if (!sdOk && !(sdOk = SD.begin(PIN_SD_CS))) { Serial.println("E,SD kart yok"); return; }
  if (!openNewLog()) { Serial.println("E,dosya acilamadi"); sdOk = false; SD.end(); return; }
  recStartUs = (uint32_t)esp_timer_get_time();
  nextLogUs = recStartUs + LOG_PERIOD_US;
  lastFlushMs = millis();
  portENTER_CRITICAL(&accMux); accSumSq = accPk = 0; accN = 0; portEXIT_CRITICAL(&accMux);
  recording = true;
  Serial.printf("I,kayit basladi %s\n", logName);
}

static void stopRecording() {
  recording = false;
  logFile.flush(); logFile.close();
  Serial.printf("I,kayit bitti %s\n", logName);
}

static void logSample() {
  uint32_t ts = (uint32_t)esp_timer_get_time() - recStartUs;
  float v;
  char line[200]; int n = snprintf(line, sizeof line, "D,%lu", (unsigned long)ts);
  if (adsOk) {
    if (adsMeasure(0, v)) n += snprintf(line + n, sizeof line - n, ",piezo=%.4f", (v - VMID) / PIEZO_GAIN);
    if (adsMeasure(1, v)) n += snprintf(line + n, sizeof line - n, ",hall=%.4f", (v - VMID) / HALL_V_PER_MT);
    if (adsMeasure(2, v)) { float t = ntcCelsius(v); if (!isnan(t)) n += snprintf(line + n, sizeof line - n, ",ntc=%.2f", t); }
    if (adsMeasure(3, v)) n += snprintf(line + n, sizeof line - n, ",aux=%.4f", v * AUX_SCALE);
  }
  if (mpuOk) {
    Wire.beginTransmission(MPU_ADDR); Wire.write(0x3B);
    if (Wire.endTransmission(false) == 0 && Wire.requestFrom((int)MPU_ADDR, 6) == 6) {
      int16_t a[3];
      for (int i = 0; i < 3; i++) { a[i] = (int16_t)(Wire.read() << 8); a[i] |= Wire.read(); }
      n += snprintf(line + n, sizeof line - n, ",ax=%.4f,ay=%.4f,az=%.4f", a[0] / 8192.0f, a[1] / 8192.0f, a[2] / 8192.0f);
    }
  }
  float ss, pk; uint32_t cnt;
  portENTER_CRITICAL(&accMux); ss = accSumSq; pk = accPk; cnt = accN; accSumSq = accPk = 0; accN = 0; portEXIT_CRITICAL(&accMux);
  if (cnt) n += snprintf(line + n, sizeof line - n, ",piezo_rms=%.5f,piezo_pk=%.5f", sqrtf(ss / cnt), pk);
  if (n > (int)sizeof line - 2) n = sizeof line - 2;      // DUZELTME: snprintf kesilirse n tampon disina cikip line[n++] tasiyordu
  line[n++] = '\n';
  if (logFile.write((const uint8_t *)line, n) != (size_t)n) {       // SD dolu / kart çıkarıldı
    Serial.println("E,SD yazma hatasi"); recording = false; sdOk = false; logFile.close(); SD.end();   // SD.end: sonraki SD.begin temiz baslasin
  }
}

static bool buttonPressed() {
  static bool last = true; static uint32_t tChange = 0;
  bool now = digitalRead(PIN_BTN);
  if (now != last && millis() - tChange > 50) {
    tChange = millis(); last = now;
    return !now;                       // düşen kenar = basıldı
  }
  return false;
}

static void updateLed() {
  uint32_t ms = millis();
  bool on;
  if (!sdOk) on = (ms / 100) % 2;                  // SD hatası / kart yok: hızlı
  else if (recording) on = (ms / 250) % 2;         // kayıt: 2 Hz
  else on = (ms % 2000) < 60;                      // bekleme: kısa nabız
  digitalWrite(PIN_LED, on);
}

void setup() {
  pinMode(PIN_LED, OUTPUT);
  pinMode(PIN_BTN, INPUT_PULLUP);
  Serial.begin(115200);
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_PIEZO, ADC_11db);
  Wire.begin(PIN_SDA, PIN_SCL); Wire.setClock(400000);
  adsOk = present(ADS_ADDR);
  mpuOk = present(MPU_ADDR);
  if (mpuOk) { wr16(MPU_ADDR, 0x6B, 0); Wire.beginTransmission(MPU_ADDR); Wire.write(0x1C); Wire.write(0x08); Wire.endTransmission(); }
  sdOk = SD.begin(PIN_SD_CS);
  Serial.printf("I,SD=%s ADS1115=%s MPU6050=%s\n", sdOk ? "var" : "YOK", adsOk ? "var" : "YOK", mpuOk ? "var" : "YOK");
  xTaskCreatePinnedToCore(samplerTask, "piezo1k", 4096, nullptr, 5, &samplerHandle, 1);
  startTimer1kHz();
}

void loop() {
  if (buttonPressed()) { if (recording) stopRecording(); else startRecording(); }
  if (recording) {
    uint32_t now = (uint32_t)esp_timer_get_time();
    if ((int32_t)(now - nextLogUs) >= 0) {
      nextLogUs += LOG_PERIOD_US;
      if ((int32_t)(now - nextLogUs) > (int32_t)LOG_PERIOD_US * 5) nextLogUs = now + LOG_PERIOD_US;   // SD gecikmesi: yeniden hizala
      logSample();
    }
    if (recording && millis() - lastFlushMs >= FLUSH_PERIOD_MS) { lastFlushMs = millis(); logFile.flush(); }
  }
  updateLed();
  delay(1);
}
