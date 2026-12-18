"""Патч OS-808 v20: фикс краша при настройке EQ из мини-приложения (PILINK / RCSP).

ДИАГНОЗ (из разбора кода, 2026-12-17):
  Плата задаёт EQ_SECTION_MAX=20 (board_ac696x_btbox_cfg.h:544),
  а код smartbox-EQ рассчитан на 10 полос:
  1) function.c  common_function_attr_pre_fetch_all_eq_info_get:
        локальный буфер u8 eq_pre_fetch_info[1 + 20 + (1+10)*10] = 131 байт,
        но app_get_eq_all_info() при EQ_SECTION_MAX=20 пишет
        1 + 2*20 + 6*(1+20) + (1+20) = 188 байт
        => переполнение стека на ~57 байт => порча/сбой в случайный момент
           (когда приложение запрашивает "весь" EQ при входе в настройку).
  2) function.c  common_function_attr_eq_param_get:
        локальный буфер u8 eq_info[11],
        но app_get_eq_info() при EQ_SECTION_MAX=20 пишет
        1 + 1 + 20 = 22 байта => переполнение на 11 байт.
  3) smartbox_eq_setting.c  eq_get_setting_extra_handle():
        разыменование *((u16*)param) без проверки NULL;
        вызывается из smartbox_adv_get_and_fill_adv_info с param=NULL.
        (по текущей маске EQ там не используется, но подстрахуем).

ФИКС:
  - function.c: размер eq_pre_fetch_info[256] (вмещает 188)
  - function.c: размер eq_info[32] (вмещает 22)
  - smartbox_eq_setting.c: ранний return 0 при NULL param/setting_data

Все остальные правки (звук событий 0, BLE/RCSP, amp-pin, LED, чёрный ящик) — как v19.

Запуск:  python tools\\patch-v20.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

FUNC = SDK / r'apps\soundbox\smartbox\function.c'
EQST = SDK / r'apps\soundbox\smartbox\smartbox_setting\smartbox_eq_setting.c'
EQST_NEW_VER = False  # флаг, создан ли v20 в eq-файле


# ---------- 1. function.c: eq_pre_fetch_info[131] -> [256] ----------
b = FUNC.read_bytes()
old1 = b'u8 eq_pre_fetch_info[1  +  20  + (1 + 10) * 10] = {0}; // num + freq + all_gain_of_eq [max]'
new1 = b'u8 eq_pre_fetch_info[256] = {0}; /*OS808 v20: buf for EQ_SECTION_MAX=20 (188b) */'
if b'OS808 v20' in b:
    print('function.c: eq_pre_fetch_info уже увеличен')
elif old1 in b:
    b = b.replace(old1, new1, 1)
    print('function.c: eq_pre_fetch_info[131] -> [256]')
else:
    raise SystemExit('function.c: anchor1 (eq_pre_fetch_info) not found')

# ---------- 2. function.c: eq_info[11] -> [32] ----------
old2 = b'u8 eq_info[11] = {0};'
new2 = b'u8 eq_info[32] = {0}; /*OS808 v20: EQ_SECTION_MAX=20 (22b)*/'
if old2 in b:
    b = b.replace(old2, new2, 1)
    print('function.c: eq_info[11] -> [32]')
else:
    raise SystemExit('function.c: anchor2 (eq_info[11]) not found')
FUNC.write_bytes(b)

# ---------- 3. smartbox_eq_setting.c: защита от NULL ----------
b = EQST.read_bytes()
if b'OS808 v20' in b:
    EQST_NEW_VER = True
    print('smartbox_eq_setting.c: уже защищён (v20)')
else:
    old3 = (b'static int eq_get_setting_extra_handle(void *setting_data, void *param)\r\n'
            b'{\r\n'
            b'    u16 data_len = *((u16 *) param);\r\n')
    new3 = (b'static int eq_get_setting_extra_handle(void *setting_data, void *param)\r\n'
            b'{\r\n'
            b'    u16 data_len;\r\n'
            b'    if ((NULL == param) || (NULL == setting_data)) { /*OS808 v20*/ \r\n'
            b'        return 0;\r\n'
            b'    }\r\n'
            b'    data_len = *((u16 *) param);\r\n')
    if old3 in b:
        b = b.replace(old3, new3, 1)
        print('smartbox_eq_setting.c: защита от NULL param добавлена')
    else:
        raise SystemExit('smartbox_eq_setting.c: anchor3 not found')
    EQST.write_bytes(b)
    EQST_NEW_VER = True

print('OK: v20 applied (EQ buffers enlarged + NULL guard)')
