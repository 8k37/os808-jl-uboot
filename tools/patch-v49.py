# -*- coding: utf-8 -*-
"""Патч OS-808 v49 (SDK):

  1) board_ac696x_btbox.c: PB5 (shutdown усилителя) выставляется в 1
     САМЫМ ПЕРВЫМ действием board_init(), до power_init/adc/cfg_file_parse.
     Раньше это происходило в board_devices_init() - к этому моменту усилитель
     уже успевал "щёлкнуть" (в v7/v8 с PB5=1 сразу щелчка не было).
  2) board_ac696x_btbox.c: zero_cross_detect = 1 (как во всех остальных
     board-файлах SDK). В стоке OS-808 поля не было, т.е. 0 - это просто
     дефолт старого SDK, а не осознанный выбор. Гасит переход ЦАП по нулю.
  3) board_ac696x_btbox.c: усилитель открывается не сразу по появлению
     звука, а через 3 x 40 мс = 120 мс. Владелец: "щелчок только при
     включении перед проигрыванием стартового звука" - это переход ЦАП
     при старте тона; пока усилитель закрыт, он проходит беззвучно.
  4) board_ac696x_btbox_cfg.h: USER_SUPPORT_PROFILE_HFP = 1 - чтобы
     телефон показывал заряд АКБ (HFP battery report). A2DP остаётся,
     звонки не нужны, но профиль HFP включён ради индикации заряда.
  5) bt.c: __set_disable_sco_flag(1) - HFP остаётся только для заряда,
     SCO (звонок) не поднимается, трубка остаётся на телефоне.

Запускать: python tools\\patch-v49.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BRD = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
BT = SDK / r'apps\soundbox\task_manager\bt\bt.c'

MARK = 'OS808 v49'


def rep(data: bytes, old: bytes, new: bytes, what: str) -> bytes:
    n = data.count(old)
    if n != 1:
        raise SystemExit(f'{what}: expected 1 occurrence, got {n}')
    return data.replace(old, new, 1)


d = BRD.read_bytes()
if MARK.encode() in d:
    print('board_ac696x_btbox.c: уже пропатчен')
else:
    # --- 1. zero_cross_detect = 1
    old = b'.zero_cross_detect = 0,                 // '
    if old not in d:
        raise SystemExit('zero_cross_detect anchor not found')
    i = d.find(old)
    j = d.find(b'\n', i)
    d = d[:i] + (b'.zero_cross_detect = 1,                 // OS808 v49: as all other SDK boards; '
                 b'old stock dac_data had no such field') + d[j:]

    # --- 2. ранняя инициализация PB5 + вызов в начале board_init()
    anchor = b'void board_init()\n{\n'
    early = (
        b'/*OS808 v49: drive the amp shutdown pin HIGH before anything else.\n'
        b'  GPIO defaults to Hi-Z, the amp board pulls SD down -> the amp is\n'
        b'  enabled for the first milliseconds and clicks at power-on.\n'
        b'  This must run before power_init()/adc_init()/cfg_file_parse().*/\n'
        b'static void os808_amp_early_init(void)\n'
        b'{\n'
        b'    gpio_set_die(IO_PORTB_05, 1);\n'
        b'    gpio_set_pull_up(IO_PORTB_05, 0);\n'
        b'    gpio_set_pull_down(IO_PORTB_05, 0);\n'
        b'    gpio_set_direction(IO_PORTB_05, 0);\n'
        b'    gpio_set_output_value(IO_PORTB_05, 1);\n'
        b'}\n'
        b'\n'
        b'void board_init()\n'
        b'{\n'
        b'    os808_amp_early_init(); /*OS808 v49: PB5 = shutdown ASAP*/\n'
        b'    board_power_init();\n'
    )
    d = rep(d, anchor, early, 'board_init early amp')

    # --- 3. задержка открытия усилителя (3 x 40 мс)
    d = rep(d,
            b'    static u8 amp_on;\n    static u8 idle_cnt;\n',
            b'    static u8 amp_on;\n    static u8 idle_cnt;\n    static u8 on_cnt;\n',
            'amp_update statics')

    d = rep(d,
            b'    if (st != APP_AUDIO_STATE_IDLE) {\n'
            b'        idle_cnt = 0;\n'
            b'        if (!amp_on) {\n'
            b'            amp_on = 1;\n',
            b'    if (st != APP_AUDIO_STATE_IDLE) {\n'
            b'        idle_cnt = 0;\n'
            b'        if (!amp_on) {\n'
            b'            /*OS808 v49: let the DAC power-up transient pass while\n'
            b'              the amp is still in shutdown (3 x 40 ms = 120 ms).\n'
            b'              Otherwise it is heard as a click right before the\n'
            b'              start-up tone.*/\n'
            b'            if (on_cnt < 3) {\n'
            b'                on_cnt++;\n'
            b'                return;\n'
            b'            }\n'
            b'            amp_on = 1;\n',
            'amp_update delay')

    d = rep(d,
            b'    } else {\n'
            b'        if (idle_cnt < 255) {\n',
            b'    } else {\n'
            b'        on_cnt = 0;\n'
            b'        if (idle_cnt < 255) {\n',
            'amp_update idle reset')

    BRD.write_bytes(d)
    print('board_ac696x_btbox.c: + early PB5, zero_cross=1, amp delay 120 ms')

# --- 4. HFP для заряда на телефоне
c = CFG.read_bytes()
old_cfg = b'#define USER_SUPPORT_PROFILE_HFP    0'
if old_cfg in c:
    c = c.replace(old_cfg, b'#define USER_SUPPORT_PROFILE_HFP    1   /*OS808 v49: HFP only for battery report*/', 1)
    CFG.write_bytes(c)
    print('board_ac696x_btbox_cfg.h: USER_SUPPORT_PROFILE_HFP = 1')
elif b'OS808 v49' in c:
    print('board_ac696x_btbox_cfg.h: уже пропатчен')
else:
    raise SystemExit('USER_SUPPORT_PROFILE_HFP anchor not found')

# --- 5. HFP только для заряда: запретить SCO (звонок остаётся на телефоне)
b = BT.read_bytes()
if b'OS808 v49' in b:
    print('bt.c: уже пропатчен')
else:
    old_bt = b'    __change_hci_class_type(BD_CLASS_LOUDSPEAKER);\r\n'
    n = b.count(old_bt)
    if n != 1:
        raise SystemExit(f'bt.c: COD anchor count = {n}')
    ins = (old_bt +
           b'\r\n'
           b'    /*OS808 v49: HFP is needed only for the battery report.\r\n'
           b'      Keep the call audio on the phone (no SCO link to the speaker).*/\r\n'
           b'    __set_disable_sco_flag(1);\r\n')
    b = b.replace(old_bt, ins, 1)
    BT.write_bytes(b)
    print('bt.c: + __set_disable_sco_flag(1)')

print('OK')