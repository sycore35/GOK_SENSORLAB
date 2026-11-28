/*
 * GOK DAQ - ESP32 veri toplama firmware'i (GSL1 protokolü)
 *
 * Kart: ESP32-DevKitC-32 (Arduino-ESP32 çekirdeği 2.x veya 3.x, kart: "ESP32 Dev Module")
 * Protokol ve pin haritası: docs/GSL1_PROTOCOL_AND_PINMAP.md  (bu dosya o sözleşmeye uyar)
 *
 *  Piezo   : GPIO34 (ADC1_CH6), donanım zamanlayıcısı ile 5 kHz, 50'lik bloklar  ->  B,piezo,...
 *  ADS1115 : I2C 0x48 (SDA=21, SCL=22), kütüphanesiz ham register erişimi
 *            A1 hall (~200 Hz), A2 ntc (~10 Hz), A3 aux (~200 Hz)               ->  D,...
 *  MPU6050 : I2C 0x68 varsa ax/ay/az 200 Hz (yoksa başlıkta yer almaz)         ->  D,...
 *  Çıkış   : USB-seri 921600 baud (+ isteğe bağlı Wi-Fi UDP, WIFI_UDP=1)
 *  Komutlar: INFO | RATE <hz> | START | STOP   (satır sonu \n)
 *
 * Akış: zamanlayıcı kesmesi -> örnekleme görevi (ADC okur, blok doldurur) -> FreeRTOS kuyruğu
 *       -> loop() seri/UDP'ye yazar. Kuyruk dolarsa blok atılır ve kayıp sayacı artar (I,drop=<n>).
 */
#include <Arduino.h>
#include <Wire.h>
#include "esp_timer.h"

#define WIFI_UDP 0                       // 1 = verileri Wi-Fi UDP ile de gönder
#if WIFI_UDP
#include <WiFi.h>
#include <WiFiUdp.h>
static const char *WIFI_SSID = "AG_ADI";
static const char *WIFI_PASS = "SIFRE";
static const char *UDP_HOST  = "192.168.1.100";   // programın çalıştığı bilgisayar
static const uint16_t UDP_PORT = 5005;
static WiFiUDP udp;
static bool wifiOk = false;
#endif

// ---------------- Pinler ----------------
static const int PIN_SDA = 21, PIN_SCL = 22;
static const int PIN_PIEZO = 34;         // ADC1_CH6
static const int PIN_LED = 2;
// ADS1115 ALERT/RDY (GPIO4) kartta bağlıdır; bu sürüm OS bitini yoklar (kesme gerekmez).

// ---------------- Ayarlar ----------------
static const uint32_t BAUD = 921600;
static const char *BOARD_ID = "gok-daq-esp32";
static const char *FW_VER = "1.0";
static const int BLOCK = 50;             // blok başına piezo örneği
static const int QUEUE_LEN = 40;         // 40 blok = 0.4 s tampon (5 kHz'de)
static const uint32_t RATE_MIN = 100, RATE_MAX = 10000, RATE_DEFAULT = 5000;
static const uint32_t HEADER_PERIOD_MS = 5000;

static const float VMID = 1.65f;         // analog ön katman orta noktası
static const float PIEZO_GAIN = 11.0f;   // U3A kazancı
static const float HALL_V_PER_MT = 0.060f;   // DRV5055A1 @3.3 V
static const float AUX_SCALE = 4.3f;     // 33k/10k bölücü
static const float NTC_R0 = 10000.0f, NTC_BETA = 3950.0f, NTC_RREF = 10000.0f, VCC = 3.3f;

// ADS1115
static const uint8_t ADS_ADDR = 0x48;
static const uint16_t ADS_PGA_4V096 = 1 << 9;      // ±4.096 V, LSB = 125 uV
static const float ADS_LSB_V = 0.000125f;
static const uint32_t ADS_CONV_US = 1300;          // 860 SPS: ~1.16 ms + pay
// MPU6050
static const uint8_t MPU_ADDR = 0x68;

// ---------------- Genel durum ----------------
struct Block { uint32_t ts0; uint16_t mv[BLOCK]; };

static QueueHandle_t blockQ;
static TaskHandle_t samplerHandle;
static hw_timer_t *timer = nullptr;
static volatile uint32_t periodUs = 1000000UL / RATE_DEFAULT;
static volatile uint32_t rateHz = RATE_DEFAULT;   // DUZELTME: baslik fs'i 1e6/periodUs'ten (3000 Hz -> 3003) degil, gercek istenen hizdan yazilir
static volatile bool streaming = true;
static volatile bool rateChanged = false;
static volatile uint32_t dropCount = 0;
static uint32_t lastDropReported = 0;
static bool adsOk = false, mpuOk = false;
static uint32_t lastHeaderMs = 0, lastDropMs = 0;

// ---------------- Çıkış (seri + isteğe bağlı UDP) ----------------
// DUZELTME: dropCount hem sampler gorevinden (oncelik 5) hem loop()'tan artirilir; okuma-degistirme-yazma
// bolunebildiginden sayac sessizce kayip yapiyordu. Atomik artirim kullanilir.
static inline void addDrop(uint32_t k) { __atomic_fetch_add(&dropCount, k, __ATOMIC_RELAXED); }

static void emit(const char *buf, size_t n) {
  if (Serial.availableForWrite() >= (int)n) Serial.write((const uint8_t *)buf, n);
  else if (buf[0] == 'B') addDrop(BLOCK);          // seri tampon dolu: blok atıldı
  else Serial.write((const uint8_t *)buf, n);          // kısa D/I/E satırı: yazmayı bekle
#if WIFI_UDP
  if (wifiOk && udp.beginPacket(UDP_HOST, UDP_PORT)) { udp.write((const uint8_t *)buf, n); udp.endPacket(); }
#endif
}

static void emitf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void emitf(const char *fmt, ...) {
  char b[160];
  va_list ap; va_start(ap, fmt);
  int n = vsnprintf(b, sizeof b, fmt, ap);
  va_end(ap);
  if (n > 0) emit(b, min((size_t)n, sizeof b - 1));
}

static inline uint32_t nowUs() { return (uint32_t)esp_timer_get_time(); }

static void sendHeader() {
  char h[240];
  int n = snprintf(h, sizeof h, "#GSL1 board=%s fw=%s ch=piezo:V:%lu", BOARD_ID, FW_VER, (unsigned long)rateHz);
  if (adsOk) n += snprintf(h + n, sizeof h - n, ",hall:mT:200,ntc:degC:10,aux:V:200");
  if (mpuOk) n += snprintf(h + n, sizeof h - n, ",ax:g:200,ay:g:200,az:g:200");
  n += snprintf(h + n, sizeof h - n, "\n");
  emit(h, n);
  emitf("I,drop=%lu\n", (unsigned long)dropCount);
  lastDropReported = dropCount;
}

// ---------------- Zamanlayıcı ve örnekleme görevi ----------------
static void IRAM_ATTR onTimer() {
  BaseType_t woken = pdFALSE;
  vTaskNotifyGiveFromISR(samplerHandle, &woken);
  if (woken) portYIELD_FROM_ISR();
}

static void timerStart(uint32_t us) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  if (!timer) { timer = timerBegin(1000000); timerAttachInterrupt(timer, &onTimer); }
  timerAlarm(timer, us, true, 0);
#else
  if (!timer) { timer = timerBegin(0, 80, true); timerAttachInterrupt(timer, &onTimer, true); }
  timerAlarmWrite(timer, us, true);
  timerAlarmEnable(timer);
#endif
}

static void samplerTask(void *) {
  Block blk;
  int idx = 0;
  uint16_t last = 0;
  for (;;) {
    uint32_t n = ulTaskNotifyTake(pdTRUE, portMAX_DELAY);   // n > 1: görev gecikti, kesme(ler) kaçtı
    if (rateChanged) { idx = 0; rateChanged = false; }
    if (!streaming) { idx = 0; continue; }
    uint32_t t = nowUs();
    last = (uint16_t)analogReadMilliVolts(PIN_PIEZO);
    if (n > 1) addDrop(n - 1);                          // kaçan örnekler son değerle doldurulur (zaman düzgün kalır)
    for (uint32_t k = 0; k < n; k++) {
      if (idx == 0) blk.ts0 = t - (n - 1 - k) * periodUs;
      blk.mv[idx++] = last;
      if (idx == BLOCK) {
        idx = 0;
        if (xQueueSend(blockQ, &blk, 0) != pdTRUE) addDrop(BLOCK);   // kuyruk dolu
      }
    }
  }
}

static void applyRate(uint32_t hz) {
  hz = constrain(hz, RATE_MIN, RATE_MAX);
  periodUs = 1000000UL / hz;
  rateHz = hz;
  rateChanged = true;
  timerStart(periodUs);
}

// ---------------- I2C yardımcıları ----------------
static bool i2cWriteReg16(uint8_t addr, uint8_t reg, uint16_t v) {
  Wire.beginTransmission(addr);
  Wire.write(reg); Wire.write(v >> 8); Wire.write(v & 0xFF);
  return Wire.endTransmission() == 0;
}
static bool i2cReadReg16(uint8_t addr, uint8_t reg, uint16_t &v) {
  Wire.beginTransmission(addr); Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)addr, 2) != 2) return false;
  v = (uint16_t)Wire.read() << 8; v |= Wire.read();
  return true;
}

// ---------------- ADS1115 (tek atış, durum makinesi) ----------------
// reg 0x01 yapılandırma: OS | MUX | PGA | MODE=1 (tek atış) | DR=111 (860 SPS) | COMP_QUE=11 (kapalı)
static bool adsStart(int ch) {
  uint16_t cfg = 0x8000 | ((uint16_t)(4 + ch) << 12) | ADS_PGA_4V096 | 0x0100 | (7 << 5) | 0x0003;
  return i2cWriteReg16(ADS_ADDR, 0x01, cfg);
}
static bool adsRead(float &volts) {
  uint16_t cfg;
  if (!i2cReadReg16(ADS_ADDR, 0x01, cfg) || !(cfg & 0x8000)) return false;   // dönüşüm bitmedi
  uint16_t raw;
  if (!i2cReadReg16(ADS_ADDR, 0x00, raw)) return false;
  volts = (int16_t)raw * ADS_LSB_V;
  return true;
}

struct AdsChan { int mux; const char *name; uint32_t periodUs; uint32_t nextUs; };
static AdsChan adsCh[] = {
  {1, "hall", 5000, 0}, {3, "aux", 5000, 0}, {2, "ntc", 100000, 0},
};
static const int N_ADS = sizeof adsCh / sizeof adsCh[0];
static int adsBusy = -1;
static uint32_t adsStartUs = 0;

static float ntcCelsius(float vin) {
  if (vin < 0.02f || vin > VCC - 0.02f) return NAN;          // açık devre / kısa devre
  float r = NTC_RREF * vin / (VCC - vin);                     // NTC GND tarafında, referans 3V3 tarafında
  return 1.0f / (1.0f / 298.15f + logf(r / NTC_R0) / NTC_BETA) - 273.15f;
}

static void adsStep() {
  uint32_t now = nowUs();
  if (adsBusy < 0) {
    int pick = -1; int32_t best = 0;
    for (int i = 0; i < N_ADS; i++) {                          // vadesi gelen en geç kalmış kanal
      int32_t late = (int32_t)(now - adsCh[i].nextUs);
      if (late >= 0 && (pick < 0 || late > best)) { pick = i; best = late; }
    }
    if (pick < 0) return;
    if (adsStart(adsCh[pick].mux)) { adsBusy = pick; adsStartUs = now; }
    else adsCh[pick].nextUs = now + adsCh[pick].periodUs;
    return;
  }
  if ((uint32_t)(now - adsStartUs) < ADS_CONV_US) return;
  float v;
  if (!adsRead(v)) {
    if ((uint32_t)(now - adsStartUs) > 20000) { adsCh[adsBusy].nextUs = now + adsCh[adsBusy].periodUs; adsBusy = -1; }
    return;
  }
  AdsChan &c = adsCh[adsBusy];
  uint32_t ts = adsStartUs + ADS_CONV_US / 2;
  float out;
  if (c.mux == 1) out = (v - VMID) / HALL_V_PER_MT;
  else if (c.mux == 2) out = ntcCelsius(v);
  else out = v * AUX_SCALE;
  if (!isnan(out)) emitf("D,%lu,%s=%.4f\n", (unsigned long)ts, c.name, out);
  c.nextUs += c.periodUs;
  if ((int32_t)(now - c.nextUs) > (int32_t)c.periodUs * 4) c.nextUs = now + c.periodUs;   // çok geride: yeniden hizala
  adsBusy = -1;
}

// ---------------- MPU6050 ----------------
static uint32_t mpuNextUs = 0;
static void mpuStep() {
  uint32_t now = nowUs();
  if ((int32_t)(now - mpuNextUs) < 0) return;
  mpuNextUs += 5000;
  if ((int32_t)(now - mpuNextUs) > 20000) mpuNextUs = now + 5000;
  Wire.beginTransmission(MPU_ADDR); Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0 || Wire.requestFrom((int)MPU_ADDR, 6) != 6) return;
  int16_t a[3];
  for (int i = 0; i < 3; i++) { a[i] = (int16_t)(Wire.read() << 8); a[i] |= Wire.read(); }
  const float k = 1.0f / 8192.0f;                              // ±4 g aralığı
  emitf("D,%lu,ax=%.4f,ay=%.4f,az=%.4f\n", (unsigned long)now, a[0] * k, a[1] * k, a[2] * k);
}

static bool i2cPresent(uint8_t addr) { Wire.beginTransmission(addr); return Wire.endTransmission() == 0; }

// ---------------- Piezo bloklarını yaz ----------------
static void drainBlocks() {
  static Block b;
  char line[BLOCK * 9 + 64];
  for (int guard = 0; guard < 8 && xQueueReceive(blockQ, &b, 0) == pdTRUE; guard++) {
    int n = snprintf(line, sizeof line, "B,piezo,%lu,%lu", (unsigned long)b.ts0, (unsigned long)periodUs);
    for (int i = 0; i < BLOCK; i++) {
      float v = ((float)b.mv[i] * 0.001f - VMID) / PIEZO_GAIN;
      n += snprintf(line + n, sizeof line - n, ",%.4f", v);
    }
    line[n++] = '\n';
    emit(line, n);
  }
}

// ---------------- Komutlar ----------------
static void handleCommand(char *s) {
  for (char *p = s; *p; p++) *p = toupper((unsigned char)*p);   // DUZELTME: isaretli char ile toupper tanimsiz davranis
  if (!strcmp(s, "INFO")) sendHeader();
  else if (!strcmp(s, "START")) { streaming = true; rateChanged = true; emitf("I,start\n"); }
  else if (!strcmp(s, "STOP")) { streaming = false; emitf("I,stop\n"); }
  else if (!strncmp(s, "RATE ", 5)) {
    // DUZELTME: "RATE abc" eskiden 0 -> RATE_MIN'e sessizce dusuyordu; gecersiz sayi artik reddedilir (aralik applyRate'te kisilir)
    char *e; unsigned long hz = strtoul(s + 5, &e, 10);
    if (e == s + 5 || *e) emitf("E,gecersiz hiz\n");
    else { applyRate(hz); sendHeader(); }
  }
  else emitf("E,bilinmeyen komut: %s\n", s);
}

static void pollSerial() {
  static char buf[32]; static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (n) { buf[n] = 0; handleCommand(buf); n = 0; } }
    else if (n < sizeof buf - 1) buf[n++] = c;
  }
}

static void updateLed() {
  uint32_t ms = millis();
  bool on;
  if (!adsOk) on = (ms / 100) % 2;                 // hızlı yanıp sönme: ADS1115 yok
  else if (!streaming) on = true;                  // sürekli yanık: durduruldu
  else on = (ms % 1000) < 80;                      // kısa nabız: akış sürüyor
  digitalWrite(PIN_LED, on);
}

void setup() {
  pinMode(PIN_LED, OUTPUT);
  Serial.setTxBufferSize(8192);
  Serial.begin(BAUD);
  delay(200);
  analogReadResolution(12);
  analogSetPinAttenuation(PIN_PIEZO, ADC_11db);
  Wire.begin(PIN_SDA, PIN_SCL);
  Wire.setClock(400000);
  adsOk = i2cPresent(ADS_ADDR);
  if (!adsOk) emitf("E,ADS1115 yok\n");
  mpuOk = i2cPresent(MPU_ADDR);
  if (mpuOk) {
    i2cWriteReg16(MPU_ADDR, 0x6B, 0x0000);                               // uyandır
    Wire.beginTransmission(MPU_ADDR); Wire.write(0x1C); Wire.write(0x08); Wire.endTransmission();   // ±4 g
  }
#if WIFI_UDP
  WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID, WIFI_PASS);
  for (int i = 0; i < 100 && WiFi.status() != WL_CONNECTED; i++) delay(100);
  wifiOk = WiFi.status() == WL_CONNECTED;
  if (!wifiOk) emitf("E,Wi-Fi baglanamadi\n");
#endif
  blockQ = xQueueCreate(QUEUE_LEN, sizeof(Block));
  xTaskCreatePinnedToCore(samplerTask, "sampler", 4096, nullptr, 5, &samplerHandle, 1);
  applyRate(RATE_DEFAULT);
  uint32_t t = nowUs();
  for (int i = 0; i < N_ADS; i++) adsCh[i].nextUs = t + 10000;
  mpuNextUs = t + 10000;
  sendHeader();
  lastHeaderMs = millis();
}

void loop() {
  pollSerial();
  drainBlocks();
  if (streaming) {
    if (adsOk) adsStep();
    if (mpuOk) mpuStep();
  }
  uint32_t ms = millis();
  if (ms - lastHeaderMs >= HEADER_PERIOD_MS) { lastHeaderMs = ms; sendHeader(); }
  else if (dropCount != lastDropReported && ms - lastDropMs >= 1000) {
    lastDropMs = ms; lastDropReported = dropCount; emitf("I,drop=%lu\n", (unsigned long)dropCount);
  }
  updateLed();
  yield();
}
