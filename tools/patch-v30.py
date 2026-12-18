"""Патч OS-808 v30: пробуждение по кнопке power (PA2) + звуки G729 из стока.

Проблема (со слов пользователя): «после подачи питания она вкл» — то есть
выключить кнопкой можно, а разбудить кнопкой нельзя, колонка оживает только
когда передёрнуть питание.

Причина найдена в коде:
  - `board_power_wakeup_init()` (ранняя инициализация) настраивает источник
    пробуждения из `wk_param`, а там `port0.iomap = IO_PORTA_06` — вывода PA6
    в 24-pin корпусе нет. Кнопка power у нас на PA2
    (`TCFG_IOKEY_POWER_ONE_PORT`).
  - `board_set_soft_poweroff()` гасит подтяжки на всём порту A, включая PA2,
    поэтому линия кнопки после выключения висит в воздухе.

Что делает:
 1. `port0.iomap`: IO_PORTA_06 -> IO_PORTA_02 (реальная кнопка power).
 2. `board_set_soft_poweroff()` и `sleep_enter_callback()`: явно поднимают
    подтяжку PA2 и включают цифровой вход (DIE) — кнопка сможет разбудить чип.

Запуск: python tools\\patch-v30.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BM = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
t = BM.read_text(encoding='utf-8')

if 'OS808 v30' in t:
    print('v30 уже применён')
    sys.exit(0)

# ---------- 1. источник пробуждения: PA6 -> PA2 ----------
old = """    .iomap      = IO_PORTA_06,                             //唤醒口选择"""
new = """    .iomap      = IO_PORTA_02,                             //唤醒口选择 /*OS808 v30: было PA6 (нет в 24-pin), кнопка power = PA2*/"""
if old not in t:
    raise SystemExit('v30: якорь port0.iomap не найден')
t = t.replace(old, new, 1)
print('v30: wakeup port PA6 -> PA2')

# ---------- 2. подтяжка PA2 при уходе в soft poweroff ----------
old = """    VDDIOW_VOL_SEL(power_param.vddiow_lev);
#if (TCFG_SD0_ENABLE || TCFG_SD1_ENABLE)
	sdpg_config(0);
#endif

    //dac_power_off();
}"""
new = """    /*OS808 v30: PA2 (power) — подтяжка вверх и цифровой вход,
      иначе линия висит в воздухе и кнопка не может разбудить чип*/
    gpio_set_pull_down(IO_PORTA_02, 0);
    gpio_set_pull_up(IO_PORTA_02, 1);
    gpio_set_direction(IO_PORTA_02, 1);
    gpio_set_die(IO_PORTA_02, 1);
    gpio_set_dieh(IO_PORTA_02, 1);

    VDDIOW_VOL_SEL(power_param.vddiow_lev);
#if (TCFG_SD0_ENABLE || TCFG_SD1_ENABLE)
	sdpg_config(0);
#endif

    //dac_power_off();
}"""
if old not in t:
    raise SystemExit('v30: якорь board_set_soft_poweroff не найден')
t = t.replace(old, new, 1)
print('v30: board_set_soft_poweroff -> подтяжка PA2')

# ---------- 3. то же для обычного сна (сниф) ----------
old = """    } else {
        key_wakeup_enable();
        gpio_set_pull_up(IO_PORTA_03, 0);"""
new = """    } else {
        key_wakeup_enable();
        /*OS808 v30: кнопка power (PA2) должна остаться подтянутой и в сне*/
        gpio_set_pull_down(IO_PORTA_02, 0);
        gpio_set_pull_up(IO_PORTA_02, 1);
        gpio_set_direction(IO_PORTA_02, 1);
        gpio_set_die(IO_PORTA_02, 1);
        gpio_set_dieh(IO_PORTA_02, 1);
        gpio_set_pull_up(IO_PORTA_03, 0);"""
if old not in t:
    raise SystemExit('v30: якорь sleep_enter_callback не найден')
t = t.replace(old, new, 1)
print('v30: sleep_enter_callback -> подтяжка PA2')

BM.write_text(t, encoding='utf-8')
print('OK: v30 применён')