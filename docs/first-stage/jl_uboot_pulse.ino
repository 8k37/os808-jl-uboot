/*
 * JL (JieLi) AC69xx — вход в UBOOT (download mode)
 *
 * Найдено реверсом программатора AC6905 (radioskot.ru / christian-kramer):
 * последовательность 0001011011101111, биты выставляются по спаду клока.
 *
 * Тайминги (мкс):
 *   бит "0"      : 19.33
 *   бит "1"      : 19.21
 *   клок low     : 9.625
 *   клок high    : 9.667
 *   после 16 бит : клок high 11.21, low ~7, затем повтор
 *
 * Подключение:
 *   CLK_PIN  -> DP  (D+ чипа)
 *   DATA_PIN -> DM  (D- чипа)
 *   GND      -> GND платы
 *   (ПК USB D+/D- подключены к тем же DP/DM параллельно)
 *
 * Питание колонки передёргивать при работающем скетче.
 * Ожидаемый результат в диспетчере: "BR17/BR21 UBOOT ... USB Device".
 */

const uint8_t CLK_PIN  = 3;   // -> DP
const uint8_t DATA_PIN = 2;   // -> DM

// 16 бит, старший бит первым, как в захваченной посылке
const uint8_t PATTERN[16] = {0,0,0,1,0,1,1,0,1,1,1,0,1,1,1,1};

// Поправки на накладные расходы Arduino (значения из рабочего скетча)
static inline void waitUs(uint16_t us) {
  uint32_t t = micros();
  while ((uint32_t)(micros() - t) < us) { /* spin */ }
}

void sendFrame() {
  for (uint8_t i = 0; i < 16; i++) {
    digitalWrite(DATA_PIN, PATTERN[i]);
    waitUs(1);                 // данные меняются чуть раньше спада клока
    digitalWrite(CLK_PIN, LOW);
    waitUs(9);                 // ~9.6 мкс low
    digitalWrite(CLK_PIN, HIGH);
    waitUs(10);                // ~9.7 мкс high
  }
  // завершающая пауза кадра
  waitUs(11);
  digitalWrite(CLK_PIN, LOW);
  waitUs(7);
  digitalWrite(CLK_PIN, HIGH);
}

void setup() {
  pinMode(CLK_PIN, OUTPUT);
  pinMode(DATA_PIN, OUTPUT);
  digitalWrite(CLK_PIN, HIGH);
  digitalWrite(DATA_PIN, LOW);
  Serial.begin(115200);
  Serial.println(F("JL uboot pulse: press reset of the speaker now"));
}

void loop() {
  sendFrame();
  delay(200);                  // кадры идут пачками, питание можно дёргать в любой момент
}
