# -*- coding: utf-8 -*-
"""Патч OS-808 v50 (SDK): звонок остаётся на телефоне, HFP — только заряд.

Проблема v49: HFP включён ради заряда, SCO запрещён
(`__set_disable_sco_flag(1)`), но Android всё равно выбирает колонку для
звука звонка — в итоге не слышно ни в телефоне, ни в колонке.

Решение: HFP держим только в покое (для battery report). Как только начинается
входящий/исходящий/активный звонок — отключаем HFP (`USER_CTRL_HFP_DISCONNECT`),
телефон возвращает звук себе. Через 1 с после отбоя HFP подключаем обратно
(`USER_CTRL_HFP_CMD_BEGIN`), заряд снова виден.

Файл `bt_event_fun.c` — UTF-8 + CRLF, патчим байтово (якоря с \\r\\n).

Запуск: python tools\\patch-v50.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BT_EV = SDK / r'apps\soundbox\task_manager\bt\bt_event_fun.c'
MARK = b'OS808 v50'


def rep(data: bytes, old: bytes, new: bytes, what: str) -> bytes:
    n = data.count(old)
    if n != 1:
        raise SystemExit(f'{what}: expected 1 occurrence, got {n}')
    return data.replace(old, new, 1)


d = BT_EV.read_bytes()
if MARK in d:
    print('bt_event_fun.c: уже пропатчен')
else:
    helpers = (
        b'/*OS808 v50: HFP is enabled only for the battery report (v49).\r\n'
        b'  While a call rings/is active we drop HFP so the phone keeps the\r\n'
        b'  call audio on itself (SCO is disabled anyway). 1 s after hangup\r\n'
        b'  HFP is reconnected and the battery icon comes back.*/\r\n'
        b'extern void os808_log(u8 type, u8 a, u8 b, u8 c, u32 v);\r\n'
        b'static u16 os808_hfp_timer;\r\n'
        b'\r\n'
        b'static void os808_hfp_restore(void *priv)\r\n'
        b'{\r\n'
        b'    os808_hfp_timer = 0;\r\n'
        b'    user_send_cmd_prepare(USER_CTRL_HFP_CMD_BEGIN, 0, NULL);\r\n'
        b'    os808_log(14, 5, 0, 0, get_call_status());\r\n'
        b'}\r\n'
        b'\r\n'
        b'static void os808_call_hfp_off(u8 ev)\r\n'
        b'{\r\n'
        b'    if (os808_hfp_timer) {\r\n'
        b'        sys_timeout_del(os808_hfp_timer);\r\n'
        b'        os808_hfp_timer = 0;\r\n'
        b'    }\r\n'
        b'    user_send_cmd_prepare(USER_CTRL_HFP_DISCONNECT, 0, NULL);\r\n'
        b'    os808_log(14, ev, 0, 0, get_call_status());\r\n'
        b'}\r\n'
        b'\r\n'
        b'void bt_status_phone_income(struct bt_event *bt)\r\n'
        b'{\r\n'
        b'    os808_call_hfp_off(1); /*OS808 v50: call stays on the phone*/\r\n'
    )
    anchor = (b'void bt_status_phone_income(struct bt_event *bt)\r\n'
              b'{\r\n'
              b'\r\n')
    d = rep(d, anchor, helpers + b'\r\n', 'income + helpers')

    d = rep(d,
            b'void bt_status_phone_out(struct bt_event *bt)\r\n{\r\n',
            b'void bt_status_phone_out(struct bt_event *bt)\r\n{\r\n'
            b'    os808_call_hfp_off(2); /*OS808 v50: call stays on the phone*/\r\n',
            'phone_out')

    d = rep(d,
            b'void bt_status_phone_active(struct bt_event *bt)\r\n{\r\n',
            b'void bt_status_phone_active(struct bt_event *bt)\r\n{\r\n'
            b'    os808_call_hfp_off(3); /*OS808 v50: call stays on the phone*/\r\n',
            'phone_active')

    d = rep(d,
            b'void bt_status_phone_hangup(struct bt_event *bt)\r\n{\r\n',
            b'void bt_status_phone_hangup(struct bt_event *bt)\r\n{\r\n'
            b'    /*OS808 v50: bring HFP back for the battery report*/\r\n'
            b'    os808_log(14, 4, 0, 0, get_call_status());\r\n'
            b'    if (!os808_hfp_timer) {\r\n'
            b'        os808_hfp_timer = sys_timeout_add(NULL, os808_hfp_restore, 1000);\r\n'
            b'    }\r\n',
            'phone_hangup')

    BT_EV.write_bytes(d)
    print('bt_event_fun.c: + HFP off on call, restore 1 s after hangup')

print('OK')