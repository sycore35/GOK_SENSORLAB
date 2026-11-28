/*
 * GOK DAQ - Arduino Uno / Nano veri toplama firmware'i (GSL1 protokolü, kütüphanesiz)
 *
 * Bağlantı (5 V ADC, 10 bit):
 *   A0 piezo (ön katman 2.5 V orta noktalı, kazanç 1), A1 hall (DRV5055 5 V: Vq=2.5 V, 100 mV/mT),
 *   A2 NTC 10k (10k referans 5V tarafında, NTC GND tarafında, B=3950), A3 aux 0-5 V
 *
 * Örnekleme: Timer1 CTC ile ~500 Hz (ISR yalnız bayrak kaldırır ve zaman damgası alır; ADC ana döngüde okunur).
 * Seri hız: 115200 baud = ~11.5 kB/s. Her örneği ayrı "D" satırı yapmak buna sığmaz (500 Hz x ~25 bayt),
 * bu yüzden piezo 10'luk "B" bloklarıyla (~4 kB/s), diğer kanallar 20 Hz'lik ortalamalarla "D" satırıyla gider.
 * Komutlar: INFO | RATE <hz 100..800> | START | STOP
 * Kayıp sayacı: I,drop=<n> (ISR bayrağı işlenmeden yenisi geldiyse örnek kaçmış demektir)
 */
#include <Arduino.h>

static const uint32_t BAUD = 115200;
static const char BOARD_ID[] = "gok-daq-uno";
static const char FW_VER[] = "1.0";

static const uint8_t PIN_PIEZO = A0, PIN_HALL = A1, PIN_NTC = A2, PIN_AUX = A3;
static const uint8_t PIN_LED = LED_BUILTIN;

static const float VREF = 5.0f;              // USB beslemede ~4.8-5.0 V; gerekirse ölçüp buraya yazın
static const float PIEZO_BIAS_V = 2.5f;      // piezo ön katman orta noktası
static const float PIEZO_GAIN = 1.0f;
static const float HALL_VQ = 2.5f, HALL_V_PER_MT = 0.100f;
static const float AUX_SCALE = 1.0f;
static const float NTC_R0 = 10000.0f, NTC_BETA = 3950.0f, NTC_RREF = 10000.0f;

static const uint8_t PBLOCK = 10;            // piezo blok uzunluğu
static const uint8_t SLOW_DIV = 25;          // 500 Hz / 25 = 20 Hz yavaş kanal çıkışı
static const uint32_t HEADER_PERIOD_MS = 5000;

static volatile bool tickFlag = false;
static volatile uint32_t tickUs = 0;
static volatile uint16_t overruns = 0;
static volatile uint16_t rateHz = 500;
static bool streaming = true;
static uint32_t periodUs = 2000;

static uint16_t sumHall = 0, sumNtc = 0, sumAux = 0;   // 25 x 1023 = 25575 < 65535
static uint8_t slowN = 0;
static float pBuf[PBLOCK];
static uint8_t pN = 0;
static uint32_t pTs0 = 0;
static uint32_t lastHeaderMs = 0;
static uint16_t lastDrop = 0;
static uint32_t lastDropMs = 0;

// DUZELTME: ust sinir 1000 -> 800 Hz. 115200 baud = 11.5 kB/s; 1000 Hz'de ~11.1 kB/s gerekir (Serial.print bloklar, surekli kayip).
static void setRate(uint16_t hz) {
  hz = constrain(hz, 100, 800);
  // DUZELTME: OCR1A tamsayi bolme hatasi (or. 300 Hz -> 300.3 Hz) baslik/dt'ye yansimiyordu; gercek periyot yazilir
  uint16_t ocr = (uint16_t)(250000UL / hz - 1);
  rateHz = (uint16_t)(250000UL / ((uint32_t)ocr + 1));
  periodUs = ((uint32_t)ocr + 1) * 4UL;               // 250 kHz sayac = 4 us/tik
  noInterrupts();
  TCCR1A = 0;
  TCCR1B = (1 << WGM12) | (1 << CS11) | (1 << CS10);   // CTC, ön bölücü 64 -> 250 kHz
  OCR1A = ocr;
  TCNT1 = 0;
  TIMSK1 = (1 << OCIE1A);
  interrupts();
  pN = 0; slowN = 0; sumHall = sumNtc = sumAux = 0;
}

ISR(TIMER1_COMPA_vect) {
  if (tickFlag) overruns++;      // önceki örnek henüz işlenmedi
  tickUs = micros();
  tickFlag = true;
}

// DUZELTME: 16-bit volatile AVR'de tek komutla okunmaz (ISR arada artirirsa yirtilir); kesme kapali oku
static uint16_t getOverruns() { noInterrupts(); uint16_t v = overruns; interrupts(); return v; }

static void sendHeader() {
  Serial.print(F("#GSL1 board=")); Serial.print(BOARD_ID);
  Serial.print(F(" fw=")); Serial.print(FW_VER);
  Serial.print(F(" ch=piezo:V:")); Serial.print(rateHz);
  Serial.print(F(",hall:mT:")); Serial.print(rateHz / SLOW_DIV);
  Serial.print(F(",ntc:degC:")); Serial.print(rateHz / SLOW_DIV);
  Serial.print(F(",aux:V:")); Serial.println(rateHz / SLOW_DIV);
  Serial.print(F("I,drop=")); Serial.println(getOverruns());
}

static void printFloat(float v, uint8_t dec) {
  char b[14];
  dtostrf(v, 1, dec, b);       // AVR'de snprintf %f yok
  Serial.print(b);
}

static float ntcCelsius(float vin) {
  if (vin < 0.05f || vin > VREF - 0.05f) return NAN;
  float r = NTC_RREF * vin / (VREF - vin);
  return 1.0f / (1.0f / 298.15f + log(r / NTC_R0) / NTC_BETA) - 273.15f;
}

static void emitPiezoBlock() {
  Serial.print(F("B,piezo,")); Serial.print(pTs0);
  Serial.print(','); Serial.print(periodUs);
  for (uint8_t i = 0; i < PBLOCK; i++) { Serial.print(','); printFloat(pBuf[i], 3); }
  Serial.println();
}

static void emitSlow(uint32_t ts) {
  const float k = VREF / 1023.0f / SLOW_DIV;
  float vh = sumHall * k, vn = sumNtc * k, va = sumAux * k;
  Serial.print(F("D,")); Serial.print(ts);
  Serial.print(F(",hall=")); printFloat((vh - HALL_VQ) / HALL_V_PER_MT, 3);
  float t = ntcCelsius(vn);
  if (!isnan(t)) { Serial.print(F(",ntc=")); printFloat(t, 2); }
  Serial.print(F(",aux=")); printFloat(va * AUX_SCALE, 3);
  Serial.println();
}

static void sample() {
  noInterrupts(); uint32_t ts = tickUs; tickFlag = false; interrupts();
  uint16_t a0 = analogRead(PIN_PIEZO);
  uint16_t a1 = analogRead(PIN_HALL);
  uint16_t a2 = analogRead(PIN_NTC);
  uint16_t a3 = analogRead(PIN_AUX);
  if (pN == 0) pTs0 = ts;
  pBuf[pN++] = (a0 * (VREF / 1023.0f) - PIEZO_BIAS_V) / PIEZO_GAIN;
  sumHall += a1; sumNtc += a2; sumAux += a3;
  if (pN == PBLOCK) { emitPiezoBlock(); pN = 0; }
  if (++slowN == SLOW_DIV) { emitSlow(ts); slowN = 0; sumHall = sumNtc = sumAux = 0; }
}

static void handleCommand(char *s) {
  for (char *p = s; *p; p++) *p = toupper((unsigned char)*p);
  if (!strcmp(s, "INFO")) sendHeader();
  else if (!strcmp(s, "START")) { streaming = true; Serial.println(F("I,start")); }
  else if (!strcmp(s, "STOP")) { streaming = false; Serial.println(F("I,stop")); }
  else if (!strncmp(s, "RATE ", 5) && s[5] >= '0' && s[5] <= '9') { setRate(atoi(s + 5)); sendHeader(); }   // DUZELTME: sayisal olmayan hiz reddedilir
  else { Serial.print(F("E,bilinmeyen komut: ")); Serial.println(s); }
}

static void pollSerial() {
  static char buf[20]; static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') { if (n) { buf[n] = 0; handleCommand(buf); n = 0; } }
    else if (n < sizeof buf - 1) buf[n++] = c;
  }
}

void setup() {
  pinMode(PIN_LED, OUTPUT);
  Serial.begin(BAUD);
  setRate(500);
  sendHeader();
}

void loop() {
  pollSerial();
  if (tickFlag) {
    if (streaming) sample(); else tickFlag = false;
  }
  uint32_t ms = millis();
  if (ms - lastHeaderMs >= HEADER_PERIOD_MS) { lastHeaderMs = ms; sendHeader(); lastDrop = getOverruns(); }
  else if (getOverruns() != lastDrop && ms - lastDropMs >= 1000) { lastDropMs = ms; lastDrop = getOverruns(); Serial.print(F("I,drop=")); Serial.println(lastDrop); }
  digitalWrite(PIN_LED, streaming ? ((ms % 1000) < 80) : HIGH);
}
