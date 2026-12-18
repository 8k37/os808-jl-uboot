/*
 * JieLi BR25 / AC69xx — вход в UBOOT (USB download mode) с ESP32-C3 SuperMini
 *
 * CLK  GPIO4 -> DP  (D+ чипа)   <- клок ключа
 * DATA GPIO5 -> DM  (D- чипа)   <- данные ключа
 * GND        -> GND платы
 *
 * Красный (VBUS) от кабеля НЕ подключать.
 *
 * ======================= ЧТО ГОВОРИТ МАНУАЛ =======================
 * (fw-build/ac696n-kit/flasher/uboot_tool/docs/how-to-enter-uboot.md)
 *
 * 1) Ключ 0x16EF проверяется Boot ROM ТОЛЬКО ПРИ ЗАГРУЗКЕ чипа.
 *    Значит: колонку надо передёрнуть по питанию, пока ключ идёт.
 *
 * 2) Ключ шлётся НЕПРЕРЫВНО, пока чип не подтвердит.
 *
 * 3) ACK = чип притягивает ОБЕ линии (D+ и D-) к земле на 1-2 мс.
 *    Только ПОСЛЕ ack он поднимает D+ своим 1.5k и начинает считать SOF
 *    от хоста (замер частоты кварца).
 *
 * 4) Донгл во время посылки ключа ОТКЛЮЧАЕТ хост от чипа (USB-switch),
 *    и подключает его только после ack. Если хост висит на линиях всё
 *    время, его 15k-подтяжки вниз и SE0 мешают приёму ключа.
 *
 * 5) BR23 и новее (наш BR25) в принудительном режиме делают замер SOF
 *    всего ~3 раза. Значит после ack надо быстро подключить USB к ПК.
 *
 * ==================== ДВА РЕЖИМА РАБОТЫ ====================
 * Скетч сам определяет по уровням при старте, висит ли хост на линиях:
 *
 *   РЕЖИМ A "host" — кабель ПК подключён к D+/D- (на линиях 15k вниз).
 *       baseline при INPUT_PULLUP = обе LOW. ACK детектится как D+ HIGH
 *       (появилась подтяжка 1.5k чипа). Это то, что дало диск раньше.
 *
 *   РЕЖИМ B "alone" — кабель ПК к линиям НЕ подключён (только ESP32).
 *       baseline при INPUT_PULLUP = обе HIGH (ничего не тянет).
 *       ACK детектится как ОБЕ LOW на двух подряд проверках — это чип
 *       притянул их к земле. Дальше надо СРАЗУ воткнуть USB в ПК.
 *
 * Команда 'm' в serial — принудительно переключить режим A/B.
 *
 * LED (GPIO8, активный низкий):
 *   быстрое мигание — идёт ключ;
 *   ровный свет     — ACK, чип в UBOOT.
 *
 * Команды serial (115200): 'p' пауза/продолжить, 's' состояние, 'm' режим.
 *
 * Тайминги бита: ~19.3 мкс (клок low ~9.6, high ~9.7).
 */

#include <Arduino.h>

static const uint8_t CLK_PIN  = 4;   // -> DP (D+) клок
static const uint8_t DATA_PIN = 5;   // -> DM (D-) данные
static const uint8_t BOOT_BTN = 9;   // встроенная кнопка BOOT у SuperMini
static const uint8_t LED_PIN  = 8;   // синий светодиод платы, активный низкий

// 0x16EF = 0001011011101111, старший бит первым
static const uint8_t PATTERN[16] = {
  0, 0, 0, 1, 0, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 1
};

static const uint16_t ACK_GAP_US  = 2000;  // пауза на отпущенных линиях
static const uint32_t ACK_LOST_MS = 300;   // D+ внизу дольше -> снова ключ
static const uint16_t LED_EVERY   = 96;    // переключать LED раз в N кадров

enum AckMode { ACK_BY_DPLUS, ACK_BY_BOTH_LOW };

static bool     acked      = false;
static bool     paused     = false;
static uint32_t frames     = 0;
static uint32_t ackCount   = 0;
static uint32_t lastReport = 0;
static uint32_t dplusDownSince = 0;
static AckMode  mode       = ACK_BY_DPLUS;

static inline void waitUs(uint32_t us) {
  uint32_t start = micros();
  while ((uint32_t)(micros() - start) < us) { }
}

static inline void ledOn()  { digitalWrite(LED_PIN, LOW);  }
static inline void ledOff() { digitalWrite(LED_PIN, HIGH); }

static void driveLines() {
  pinMode(CLK_PIN, OUTPUT);
  pinMode(DATA_PIN, OUTPUT);
  digitalWrite(CLK_PIN, HIGH);
  digitalWrite(DATA_PIN, LOW);
}

static void linesHighZ() {
  pinMode(CLK_PIN, INPUT);
  pinMode(DATA_PIN, INPUT);
}

static void sendFrame() {
  for (uint8_t i = 0; i < 16; i++) {
    digitalWrite(DATA_PIN, PATTERN[i]);
    waitUs(1);
    digitalWrite(CLK_PIN, LOW);
    waitUs(9);
    digitalWrite(CLK_PIN, HIGH);
    waitUs(10);
  }
  // завершающая пауза кадра
  waitUs(11);
  digitalWrite(CLK_PIN, LOW);
  waitUs(7);
  digitalWrite(CLK_PIN, HIGH);
}

// Прочитать линии с подтяжками: бит1 = D+, бит0 = D-.
// HIGH = линию никто не тянет вниз.
static uint8_t readPulledUp() {
  pinMode(CLK_PIN, INPUT_PULLUP);
  pinMode(DATA_PIN, INPUT_PULLUP);
  waitUs(500);
  uint8_t lv = (digitalRead(CLK_PIN) == HIGH ? 2 : 0) |
               (digitalRead(DATA_PIN) == HIGH ? 1 : 0);
  linesHighZ();
  return lv;
}

// Определить режим по baseline: если обе линии при подтяжке внизу —
// на шине висит хост (15k pulldowns). Иначе хост не подключён.
static AckMode detectMode() {
  uint8_t a = readPulledUp();
  waitUs(2000);
  uint8_t b = readPulledUp();
  bool bothLow = ((a & 3) == 0) && ((b & 3) == 0);
  return bothLow ? ACK_BY_DPLUS : ACK_BY_BOTH_LOW;
}

static const char* modeName(AckMode m) {
  return (m == ACK_BY_DPLUS) ? "A/host" : "B/alone";
}

// Кадр + проверка ack. true = чип ответил.
static bool frameAndCheck() {
  driveLines();
  noInterrupts();
  sendFrame();
  interrupts();

  bool up = false;

  if (mode == ACK_BY_DPLUS) {
    // Режим A: хост на шине держит D+ внизу; чип после ack поднимает D+.
    pinMode(CLK_PIN, INPUT);
    pinMode(DATA_PIN, INPUT);
    waitUs(ACK_GAP_US);
    up = digitalRead(CLK_PIN) == HIGH;
    if (up) {
      waitUs(800);
      up = digitalRead(CLK_PIN) == HIGH;
    }
    return up;
  }

  // Режим B: хост не подключён. Пустые линии = HIGH (наши подтяжки).
  // ACK = чип притянул ОБЕ к земле. Подтверждаем второй проверкой.
  pinMode(CLK_PIN, INPUT_PULLUP);
  pinMode(DATA_PIN, INPUT_PULLUP);
  waitUs(ACK_GAP_US);
  bool lo1 = (digitalRead(CLK_PIN) == LOW) && (digitalRead(DATA_PIN) == LOW);
  if (!lo1) return false;
  waitUs(1200);
  bool lo2 = (digitalRead(CLK_PIN) == LOW) && (digitalRead(DATA_PIN) == LOW);
  return lo2;
}

void setup() {
  pinMode(BOOT_BTN, INPUT_PULLUP);
  pinMode(LED_PIN, OUTPUT);
  ledOff();
  linesHighZ();

  Serial.begin(115200);
  delay(300);

  mode = detectMode();

  Serial.println();
  Serial.println(F("JieLi BR25/AC69xx UBOOT key - ESP32-C3 SuperMini"));
  Serial.println(F("CLK=GPIO4 -> D+, DATA=GPIO5 -> D-, GND common"));
  Serial.printf("detected mode: %s\n", modeName(mode));
  if (mode == ACK_BY_DPLUS) {
    Serial.println(F("Host is on the bus (both lines low). ACK = D+ goes HIGH."));
  } else {
    Serial.println(F("No host on the bus. ACK = both lines pulled LOW by chip."));
    Serial.println(F("After LED goes steady: PLUG THE USB INTO THE PC IMMEDIATELY."));
  }
  Serial.println(F("Power-cycle the speaker while the LED blinks fast."));
  Serial.println(F("Serial: 'p' pause, 's' state, 'm' switch mode."));
}

void loop() {
  while (Serial.available()) {
    int c = Serial.read();
    if (c == 'p' || c == 'P') {
      paused = !paused;
      if (paused) linesHighZ();
      Serial.printf("paused=%d\n", paused ? 1 : 0);
    } else if (c == 's' || c == 'S') {
      uint8_t lv = readPulledUp();
      Serial.printf("state=%s mode=%s frames=%lu acks=%lu lvl=D+%d D-%d\n",
                    acked ? "acked" : (paused ? "paused" : "keying"),
                    modeName(mode), (unsigned long)frames, (unsigned long)ackCount,
                    (lv & 2) ? 1 : 0, (lv & 1) ? 1 : 0);
    } else if (c == 'm' || c == 'M') {
      mode = (mode == ACK_BY_DPLUS) ? ACK_BY_BOTH_LOW : ACK_BY_DPLUS;
      Serial.printf("mode -> %s\n", modeName(mode));
    }
  }

  if (digitalRead(BOOT_BTN) == LOW) {
    paused = !paused;
    if (paused) linesHighZ();
    Serial.printf("BOOT: paused=%d\n", paused ? 1 : 0);
    delay(250);
  }

  if (paused) {
    linesHighZ();
    ledOff();
    delay(20);
    return;
  }

  // --- ACK уже был: линии в тишине, следим, что чип не потерялся ---
  if (acked) {
    linesHighZ();
    ledOn();

    if (digitalRead(CLK_PIN) == LOW) {
      if (!dplusDownSince) dplusDownSince = millis();
      if (millis() - dplusDownSince > ACK_LOST_MS) {
        acked = false;
        dplusDownSince = 0;
        frames = 0;
        Serial.println(F("D+ lost: chip left UBOOT, keying again."));
      }
    } else {
      dplusDownSince = 0;
    }

    delay(20);
    return;
  }

  // --- посылка ключа ---
  if (frameAndCheck()) {
    acked = true;
    ackCount++;
    linesHighZ();
    ledOn();
    Serial.printf("*** ACK #%lu after %lu frames: chip in UBOOT ***\n",
                  (unsigned long)ackCount, (unsigned long)frames);
    if (mode == ACK_BY_BOTH_LOW) {
      Serial.println(F("PLUG THE USB CABLE INTO THE PC NOW (3 SOF tries only)."));
    } else {
      Serial.println(F("Lines high-Z. LED steady. Do not touch the wires."));
    }
    return;
  }

  frames++;

  if ((frames % LED_EVERY) == 0) {
    digitalWrite(LED_PIN, !digitalRead(LED_PIN));
  }

  if (millis() - lastReport > 5000) {
    lastReport = millis();
    uint8_t lv = readPulledUp();
    Serial.printf("keying frames=%lu acks=%lu mode=%s lvl=D+%d D-%d\n",
                  (unsigned long)frames, (unsigned long)ackCount,
                  modeName(mode), (lv & 2) ? 1 : 0, (lv & 1) ? 1 : 0);
  }
}
