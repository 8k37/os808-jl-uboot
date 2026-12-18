"""Патч OS-808 v28: проверка аналоговой кнопки vol- (ADKEY на PB4 / ADC7).

Почему: по схеме AC6965A (V5.1) кнопки PREV/VOL-, PP, NEXT/VOL+ висят на общей
цепи ADKEY -> вывод 15 (PB4, ADC7) через резисторы (PREV/VOL- = 9.1K, PP = 15K,
NEXT/VOL+ = 24K, подтяжка 22K на 3.3В). То есть vol- — АНАЛОГОВАЯ (резисторная)
кнопка: при нажатии на PB4 ~0.97 В, и цифровой вход читает это как "1".
Поэтому цифровой скан (v23/v26) её не видел.

Что делает:
  1. Возвращает цифровой скан к 9 реальным выводам корпуса
     (PA2, DM, DP, PC4, PA3, PA4, PB4, PB6, PB7) — PB0..PB3/PC0..PC3 в этой
     упаковке (24 pin) отсутствуют, они только засоряли маску.
  2. Добавляет чтение ADC канала PB4 (AD_CH_PB4) в чёрный ящик:
     тип 5 (PROBE), id=10 = AD_PB4, при изменении более чем на 20.
  3. `adc_add_sample_ch(AD_CH_PB4)` при инициализации.

Запуск: python tools\\patch-v28.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BM = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
t = BM.read_text(encoding='utf-8')

if 'OS808 v28' in t:
    print('v28 уже применён')
    sys.exit(0)

# 1. include для АЦП
old = '#include "app_power_manage.h"\n'
new = '#include "app_power_manage.h"\n#include "asm/adc_api.h" /*OS808 v28: ADC для ADKEY vol-*/\n'
if old in t:
    t = t.replace(old, new, 1)
else:
    raise SystemExit('v28: якорь include не найден')

# 2. цифровой скан — только 9 реальных выводов
old = """static const u32 os808_scan_pins[17] = { /*OS808 v26: +PB0..PB3, PC0..PC3 для поиска vol-*/
    IO_PORTA_02, IO_PORT_DM, IO_PORT_DP, IO_PORTC_04, IO_PORTA_03,
    IO_PORTA_04, IO_PORTB_04, IO_PORTB_06, IO_PORTB_07,
    IO_PORTB_00, IO_PORTB_01, IO_PORTB_02, IO_PORTB_03,
    IO_PORTC_00, IO_PORTC_01, IO_PORTC_02, IO_PORTC_03,
};"""
new = """static const u32 os808_scan_pins[9] = { /*OS808 v28: 9 реальных выводов корпуса*/
    IO_PORTA_02, IO_PORT_DM, IO_PORT_DP, IO_PORTC_04, IO_PORTA_03,
    IO_PORTA_04, IO_PORTB_04, IO_PORTB_06, IO_PORTB_07,
};"""
if old in t:
    t = t.replace(old, new, 1)
    print('v28: скан -> 9 выводов')
else:
    raise SystemExit('v28: якорь scan_pins не найден')

t = t.replace("""    for (i = 0; i < 17; i++) { /*OS808 v26*/
        if (gpio_read(os808_scan_pins[i])) {""",
"""    for (i = 0; i < 9; i++) { /*OS808 v28*/
        if (gpio_read(os808_scan_pins[i])) {""", 1)

t = t.replace("""    for (i = 0; i < 17; i++) { /*OS808 v26*/
        gpio_set_die(os808_scan_pins[i], 1);""",
"""    for (i = 0; i < 9; i++) { /*OS808 v28*/
        gpio_set_die(os808_scan_pins[i], 1);""", 1)

# 3. ADC: добавить канал в опрос
old = """    gpio_set_dieh(IO_PORT_DP, 0);

    os808_last_state = 0xFF;"""
new = """    gpio_set_dieh(IO_PORT_DP, 0);

    adc_add_sample_ch(AD_CH_PB4); /*OS808 v28: ADKEY (vol-) на PB4/ADC7*/

    os808_last_state = 0xFF;"""
if old in t:
    t = t.replace(old, new, 1)
    print('v28: adc_add_sample_ch(AD_CH_PB4)')
else:
    raise SystemExit('v28: якорь adc init не найден')

# 4. чтение ADC в таймере (перед закрывающей скобкой os808_debug_timer)
old = """    /*OS808 v25: LED — мигает без спаривания (WAITINT_CONN), горит при соединении/спаривании*/"""
new = """    /*OS808 v28: аналоговая кнопка vol- (ADKEY на PB4) — пишем в лог изменение АЦП*/
    {
        static u16 os808_last_ad = 0xFFFF;
        u16 ad = (u16)adc_get_value(AD_CH_PB4);
        if (os808_last_ad == 0xFFFF || ad + 20 < os808_last_ad || ad > os808_last_ad + 20) {
            os808_last_ad = ad;
            os808_log_put(5, 10, 0, 0, ad);
        }
    }

    /*OS808 v25: LED — мигает без спаривания (WAITINT_CONN), горит при соединении/спаривании*/"""
if old in t:
    t = t.replace(old, new, 1)
    print('v28: чтение ADC в таймере')
else:
    raise SystemExit('v28: якорь таймера не найден')

BM.write_text(t, encoding='utf-8')
print('OK: v28 применён (AD_CH_PB4 в чёрный ящик)')