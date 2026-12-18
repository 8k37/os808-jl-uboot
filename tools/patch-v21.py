"""Патч OS-808 v21: ИСПРАВЛЕНИЕ логики выбора EQ-ответа в RCSP (был мой косяк из v20).

КОНТЕКСТ:
  eq_get_setting_extra_handle() выбирает: одиночная EQ (app_get_eq_info) или
  "вся" EQ (app_get_eq_all_info) — по `*((u16*)param) > sizeof(g_eq_setting_info)`
  (т.е. > 11 байт). Это предполaгало, что вызывающий для одиночной запрашивает
  буфер ровно 11, а для полной — большой.

  В v20 я увеличил буфер eq_info[11] -> [32] в common_function_attr_eq_param_get
  (function.c:315), но НЕ поправил порог в eq_get_setting_extra_handle:
    - сток: eq_info=11  -> 11 > 11 = false -> app_get_eq_info (22б в 11 => +11б OOB)
    - v20 : eq_info=32  -> 32 > 11 = true  -> app_get_eq_all_info (188б в 32 => +156б OOB!)
  => переполнение стека теперь происходит МГНОВЕННО при первом же запросе EQ_INFO
     от PILINK (пользователь: "теперь падает сразу при подключении").

ФИКС v21: порог выбора ветки = 64 байт (все одиночные EQ для EQ_SECTION_MAX=20
  укладываются в ~22 байта, полная — 188 байт):
    data_len > 64 -> app_get_eq_all_info (буфер 256 - вмещает 188)
    otherwise      -> app_get_eq_info     (буфер 32  - вмещает 22)

Все остальные правки (v15-v20) сохраняются.

Запуск:  python tools\\patch-v21.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

EQST = SDK / r'apps\soundbox\smartbox\smartbox_setting\smartbox_eq_setting.c'

b = EQST.read_bytes()
old = (b'    data_len = *((u16 *) param);\r\n'
       b'    if (data_len > sizeof(g_eq_setting_info)) {\r\n'
       b'        data_len = app_get_eq_all_info(setting_data);\r\n'
       b'    } else {\r\n'
       b'        data_len = app_get_eq_info(setting_data);\r\n'
       b'    }\r\n')
new = (b'    data_len = *((u16 *) param);\r\n'
       b'    /*OS808 v21: threshold 64: single EQ <= ~22b, full (20 sections) = 188b */\r\n'
       b'    if (data_len > 64) {\r\n'
       b'        data_len = app_get_eq_all_info(setting_data);\r\n'
       b'    } else {\r\n'
       b'        data_len = app_get_eq_info(setting_data);\r\n'
       b'    }\r\n')
if b'OS808 v21' in b:
    print('smartbox_eq_setting.c: v21 уже применён')
elif old in b:
    b = b.replace(old, new, 1)
    print('smartbox_eq_setting.c: порог выбора EQ-ветки исправлен (11 -> 64)')
else:
    raise SystemExit('anchor not found')
EQST.write_bytes(b)
print('OK: v21 applied')
