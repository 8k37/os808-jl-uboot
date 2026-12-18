"""Патч OS-808 v13: стабильный базис.

 1) TCFG_USER_BLE_ENABLE 1 -> 0 (убирает BLE-стек и возвращает SFC 64 МГц).
 2) Аудио как в v10: V160 tone, MP3 off, G729 on.
 3) board не трогаем: PB5=0 (усилитель), PC5=1 (LED).

Запуск:  python tools\\patch-v13.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'

c = CFG.read_bytes()
c2, n = re.subn(rb'(#define\s+TCFG_USER_BLE_ENABLE\s+)1', rb'\g<1>0', c)
print('cfg: TCFG_USER_BLE_ENABLE 1 -> 0' if n else 'cfg: BLE already 0 / not found')

# без BLE код RCSP (SMART_BOX_EN) не собирается -> выключаем и его (чистый классический BT)
c3, n2 = re.subn(rb'(#define\s+SMART_BOX_EN\s+)1', rb'\g<1>0', c2)
print('cfg: SMART_BOX_EN 1 -> 0' if n2 else 'cfg: SMART_BOX_EN already 0 / not found')

CFG.write_bytes(c3)
c2 = c3

# показать ключевые флаги
t = c2.decode('utf-8', 'replace')
for key in ('SMART_BOX_EN', 'TCFG_USER_BLE_ENABLE', 'TCFG_USER_BT_CLASSIC_ENABLE',
            'TCFG_DEC_MP3_ENABLE', 'TCFG_DEC_G729_ENABLE'):
    for line in t.splitlines():
        if line.strip().startswith('#define') and key in line:
            print('   ', line.strip())
            break
