"""Патч OS-808 v26: расширенный скан кнопок (17 пинов) для поиска vol-.

ПОЧЕМУ (по пользователю, 2026-12-17):
  «добавь запись всех нажатий что бы найти какой пин vol-».
  В логе v23 маска писалась по 9 пинам, и при нажатии vol- НИ один бит не менялся.
  В сток-бэкапе bak-os808-v1 кнопки были: power=PB1, prev(vol-)=PB0, next(vol+)=PB2 —
  т.е. потенциально проводка НЕ на DP/DM/PA2. Расширяем скан на все свободные пины.

ИЗМЕНЕНИЕ (board_ac696x_btbox.c):
  os808_scan_pins 9 -> 17: добавляем PB0,PB1,PB2,PB3 и PC0,PC1,PC2,PC3.
  Циклы os808_pin_mask и os808_debug_init: 9 -> 17.
  (RDEC/CTMU/touch/IR/SD/linein выключены — пины свободны.)

Запуск:  python tools\\patch-v26.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BM = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
t = BM.read_text(encoding='utf-8')

if 'OS808 v26' in t:
    print('board_ac696x_btbox.c: v26 уже применён')
    sys.exit(0)

# 1. массив пинов: 9 -> 17
old1 = """static const u32 os808_scan_pins[9] = {
    IO_PORTA_02, IO_PORT_DM, IO_PORT_DP, IO_PORTC_04, IO_PORTA_03,
    IO_PORTA_04, IO_PORTB_04, IO_PORTB_06, IO_PORTB_07,
};"""
new1 = """static const u32 os808_scan_pins[17] = { /*OS808 v26: +PB0..PB3, PC0..PC3 для поиска vol-*/
    IO_PORTA_02, IO_PORT_DM, IO_PORT_DP, IO_PORTC_04, IO_PORTA_03,
    IO_PORTA_04, IO_PORTB_04, IO_PORTB_06, IO_PORTB_07,
    IO_PORTB_00, IO_PORTB_01, IO_PORTB_02, IO_PORTB_03,
    IO_PORTC_00, IO_PORTC_01, IO_PORTC_02, IO_PORTC_03,
};"""
if old1 in t:
    t = t.replace(old1, new1, 1)
    print('v26: массив пинов 9->17')
else:
    raise SystemExit('v26: anchor1 (scan_pins) not found')

# 2. счётчик в os808_pin_mask
old2 = """    for (i = 0; i < 9; i++) {
        if (gpio_read(os808_scan_pins[i])) {
            m |= (1u << i);
        }
    }
    return m;"""
new2 = """    for (i = 0; i < 17; i++) { /*OS808 v26*/
        if (gpio_read(os808_scan_pins[i])) {
            m |= (1u << i);
        }
    }
    return m;"""
if old2 in t:
    t = t.replace(old2, new2, 1)
    print('v26: os808_pin_mask 9->17')
else:
    raise SystemExit('v26: anchor2 (pin_mask) not found')

# 3. цикл конфигурации в os808_debug_init
old3 = """    /* pin scan: input + pull-up (as in v10 - amp enable high on PB7/PB6 etc.) */
    for (i = 0; i < 9; i++) {
        gpio_set_die(os808_scan_pins[i], 1);
        gpio_set_pull_down(os808_scan_pins[i], 0);
        gpio_set_pull_up(os808_scan_pins[i], 1);
        gpio_set_direction(os808_scan_pins[i], 1);
    }"""
new3 = """    /* pin scan: input + pull-up (as in v10 - amp enable high on PB7/PB6 etc.) */
    for (i = 0; i < 17; i++) { /*OS808 v26*/
        gpio_set_die(os808_scan_pins[i], 1);
        gpio_set_pull_down(os808_scan_pins[i], 0);
        gpio_set_pull_up(os808_scan_pins[i], 1);
        gpio_set_direction(os808_scan_pins[i], 1);
    }"""
if old3 in t:
    t = t.replace(old3, new3, 1)
    print('v26: debug_init цикл 9->17')
else:
    raise SystemExit('v26: anchor3 (debug_init) not found')

BM.write_text(t, encoding='utf-8')

# 4. обновить декодер
RD = Path(__file__).resolve().parent / 'read-blackbox.py'
r = RD.read_text(encoding='utf-8')
oldr = "PIN_NAMES = ['PA2(power)', 'DM(vol+)', 'DP', 'PC4', 'PA3', 'PA4', 'PB4', 'PB6', 'PB7']"
newr = "PIN_NAMES = ['PA2(power)', 'DM(vol+)', 'DP', 'PC4', 'PA3', 'PA4', 'PB4', 'PB6', 'PB7',\n              'PB0(?vol-)', 'PB1(?power)', 'PB2(?vol+)', 'PB3', 'PC0', 'PC1', 'PC2', 'PC3'] /*OS808 v26*/"
if oldr in r and 'v26' not in r:
    r = r.replace(oldr, newr, 1)
    RD.write_text(r, encoding='utf-8')
    print('v26: декодер PIN_NAMES -> 17')
else:
    print('v26: декодер уже обновлён или якорь другой')

print('OK: v26 applied (scan 17 pins, USB/charge pins free)')
