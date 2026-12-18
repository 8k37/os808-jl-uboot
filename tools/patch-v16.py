"""Патч OS-808 v16: включить RCSP/BLE поверх рабочей аудио-базы v15 + выключить звук событий.

  1) board_ac696x_btbox_cfg.h: SMART_BOX_EN 0->1, TCFG_USER_BLE_ENABLE 0->1 (RCSP с телефона).
  2) board_ac696x_btbox.c: все событийные тоны (power_on/off, lowpower, max_vol,
     bt_init/conn/disconn, tws_conn/disconn) -> IDEX_TONE_NONE (звук событий выкл, «пока»).
  3) Аудио-блок v15 (PB5=0, скан 9 пинов=вкл усилителя, LED PC5 ровно) НЕ трогаем.

Запуск:  python tools\\patch-v16.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

C = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'

# ---------- 1. RCSP / BLE ----------
c = CFG.read_bytes()
c, n1 = re.subn(rb'(#define\s+SMART_BOX_EN\s+)0', rb'\g<1>1', c)
c, n2 = re.subn(rb'(#define\s+TCFG_USER_BLE_ENABLE\s+)0', rb'\g<1>1', c)
CFG.write_bytes(c)
print('cfg: SMART_BOX_EN -> %s, TCFG_USER_BLE_ENABLE -> %s'
      % ('1' if n1 else 'unchanged', '1' if n2 else 'unchanged'))

# ---------- 2. event tones off ----------
b = C.read_bytes()
TONE_EVENTS = [
    b'IDEX_TONE_POWER_ON', b'IDEX_TONE_POWER_OFF', b'IDEX_TONE_LOW_POWER',
    b'IDEX_TONE_MAX_VOL', b'IDEX_TONE_BT_MODE', b'IDEX_TONE_BT_CONN',
    b'IDEX_TONE_BT_DISCONN', b'IDEX_TONE_TWS_CONN', b'IDEX_TONE_TWS_DISCONN',
]
cnt = 0
for t in TONE_EVENTS:
    cnt += b.count(t)
    b = b.replace(t, b'IDEX_TONE_NONE')
C.write_bytes(b)
print('board: event tones -> IDEX_TONE_NONE (%d замен)' % cnt)
