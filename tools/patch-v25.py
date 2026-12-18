"""ПаTch OS-808 v25: индикация LED (мигание без спаривания / горит при соединении).

ЦЕЛЬ (по пользователю, 2026-12-17):
  «светодиод просто горит, должен мигать при включенной без спаривания,
   в режиме спаривания гореть».
  Раньше os808_debug_init() в board_ac696x_btbox.c жёстко держал PC5=1 (LED горит).

ЛОГИКА (упрощённая, адекватная стоку):
  - статус чипа BT (get_bt_connect_status()):
      BT_STATUS_WAITINT_CONN  -> не соединено (ждём сопряжения) -> LED МИГАЕТ
      остальные (ищет/авто-回连/соединено/играет)               -> LED ГОРИТ
  - мигание: переключение PC5 каждые 6 тиков (тик=150мс => период ~900мс).

ИЗМЕНЕНИЯ (board_ac696x_btbox.c, UTF-8/CRLF, правим текстом):
  1. #include "btstack/avctp_user.h" (enum BT_STATUS_*, extern get_bt_connect_status)
  2. статическая переменная os808_led_blink
  3. в os808_debug_timer(): блок LED (мигание/горение по BT-статусу)
  (инициализация PC5 в os808_debug_init остаётся — пин настроен как выход)

Запуск:  python tools\\patch-v25.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BM = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
t = BM.read_text(encoding='utf-8')

if 'OS808 v25' in t:
    print('board_ac696x_btbox.c: v25 уже применён')
    sys.exit(0)

# 1. include avctp_user.h (после app_power_manage.h)
old1 = '#include "app_power_manage.h"\n'
new1 = '#include "app_power_manage.h"\n#include "btstack/avctp_user.h" /*OS808 v25: BT status for LED*/\n'
if old1 in t:
    t = t.replace(old1, new1, 1)
    print('v25: include avctp_user.h')
else:
    raise SystemExit('v25: anchor1 (include) not found')

# 2. переменная мигания
old2 = 'static u32 os808_last_pin  = 0xFFFFFFFFu; /*OS808 v23*/\n'
new2 = 'static u32 os808_last_pin  = 0xFFFFFFFFu; /*OS808 v23*/\nstatic u8  os808_led_blink;            /*OS808 v25: LED blink phase*/\n'
if old2 in t:
    t = t.replace(old2, new2, 1)
    print('v25: os808_led_blink added')
else:
    raise SystemExit('v25: anchor2 (var) not found')

# 3. блок LED в таймере (перед закрывающей скобкой os808_debug_timer)
old3 = """    if (os808_tick % 60 == 0) {
        os808_log_put(7, st, (JL_CLOCK->SYS_DIV >> 12) & 0x7, 0, os808_tick);
    }
}"""
new3 = """    if (os808_tick % 60 == 0) {
        os808_log_put(7, st, (JL_CLOCK->SYS_DIV >> 12) & 0x7, 0, os808_tick);
    }

    /*OS808 v25: LED — мигает без спаривания (WAITINT_CONN), горит при соединении/спаривании*/
    if (os808_tick % 6 == 0) {
        u8 bst = get_bt_connect_status();
        if (bst == BT_STATUS_WAITINT_CONN) {
            os808_led_blink ^= 1;
            gpio_set_output_value(IO_PORTC_05, os808_led_blink);
        } else {
            gpio_set_output_value(IO_PORTC_05, 1);
        }
    }
}"""
if old3 in t:
    t = t.replace(old3, new3, 1)
    print('v25: LED blink block in timer')
else:
    raise SystemExit('v25: anchor3 (timer) not found')

BM.write_text(t, encoding='utf-8')
print('OK: v25 applied (LED blink on no-pairing / solid on paired)')
