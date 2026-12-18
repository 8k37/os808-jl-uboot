"""Патч OS-808 v23: подробный лог нажатий кнопок в чёрный ящик.

ЦЕЛЬ (по просьбе пользователя, 2026-12-17):
  «громкость не убавляется — это проблема кнопки», нужно записать в лог,
  чтобы по нажатиям найти, какая кнопка/контакт не работает (vol-, возможно vol+).

РАСКЛАДКА (осталась от конфига):
  PA2(power)  бит 0   - power
  DM          бит 1   - next / vol+ (длинное)
  DP          бит 2   - prev / vol- (длинное)   <-- интересует именно vol-
  и др. пины (PC4, PA3, PA4, PB4, PB6, PB7) - для ориентира
  Сопротивление: кнопка ONE_PORT_TO_LOW -> при нажатии пин уходит в 0
  (маска = 1 на HIGH, нажатие сбрасывает бит в 0).

ИЗМЕНЕНИЕ:
  Раньше маска пинов писалась только на tick 2 и 60 (один раз в ~9 с),
  короткие нажатия не попадали.
  Теперь: каждый тик (150 мс) сравниваем маску с последней;
  при изменении пишем record type 3 (PINS) и запоминаем новую маску.
  Так поймаем каждое нажатие/отпускание любой из 9 кнопочных линий.

Формат записи в декодере уже есть: type 3 -> PINS mask=... [names].
Декодер read-blackbox.py больше НИЧЕГО не требует (type 3 уже читается).

Файл: board_ac696x_btbox.c (UTF-8/CRLF, правим текстом).
Запуск:  python tools\\patch-v23.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BM = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
t = BM.read_text(encoding='utf-8')

if 'OS808 v23' in t:
    print('board_ac696x_btbox.c: v23 уже применён')
    sys.exit(0)

# 1. новая статическая переменная последней маски
old1 = "static u8  os808_last_state;\nstatic u8  os808_last_vol;\n"
new1 = "static u8  os808_last_state;\nstatic u8  os808_last_vol;\nstatic u32 os808_last_pin  = 0xFFFFFFFFu; /*OS808 v23*/\n"
if old1 in t:
    t = t.replace(old1, new1, 1)
    print('v23: переменная os808_last_pin добавлена')
else:
    raise SystemExit('v23: anchor1 (vars) not found')

# 2. логирование маски при каждом изменении вместо tick==2||tick==60
old2 = """    if (os808_tick == 2 || os808_tick == 60) {
        os808_log_put(3, 0, 0, 0, os808_pin_mask());
    }"""
new2 = """    if (os808_tick == 2 || os808_pin_mask() != os808_last_pin) {
        /*OS808 v23: log pins on every change (button presses) */
        os808_log_put(3, 0, 0, 0, os808_pin_mask());
        os808_last_pin = os808_pin_mask();
    }"""
if old2 in t:
    t = t.replace(old2, new2, 1)
    print('v23: логирование маски при изменении')
else:
    raise SystemExit('v23: anchor2 (pin log) not found')

# 3. инициализация os808_last_pin при старте, чтобы первая запись была всегда
old3 = """    os808_last_state = 0xFF;
    os808_last_vol = 0xFF;

    os808_log_init();"""
new3 = """    os808_last_state = 0xFF;
    os808_last_vol = 0xFF;
    os808_last_pin = 0xFFFFFFFFu; /*OS808 v23*/

    os808_log_init();"""
if old3 in t:
    t = t.replace(old3, new3, 1)
    print('v23: инициализация os808_last_pin')
else:
    raise SystemExit('v23: anchor3 (init) not found')

BM.write_text(t, encoding='utf-8')
print('OK: v23 applied (button-press pin log on every change)')
