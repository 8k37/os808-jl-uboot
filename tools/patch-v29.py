"""Патч OS-808 v29: возврат на G729 (.wtg) — стоковые звуки, перекодированные в G729.

Причина: MP3-декодер (v28) на этом чипе не заработал — «звуки реально не работают».
Возвращаем рабочий G729-путь, но содержимое тонов берём из стоковых mp3
(перекодировано в G729A: tools\\make-tone-stock.py -> build\\tone_stock_wtg.bin).

Меняет только декодеры:
  TCFG_DEC_MP3_ENABLE  -> DISABLE
  TCFG_DEC_G729_ENABLE -> ENABLE

Запуск: python tools\\patch-v29.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
t = CFG.read_text(encoding='utf-8')

if 'OS808 v29' in t:
    print('v29 уже применён')
    sys.exit(0)

t, k1 = re.subn(r'(#define TCFG_DEC_MP3_ENABLE\s+)ENABLE', r'\g<1>DISABLE', t)
t, k2 = re.subn(r'(#define TCFG_DEC_G729_ENABLE\s+)DISABLE', r'\g<1>ENABLE', t)
CFG.write_text(t, encoding='utf-8')
print('cfg: MP3 -> DISABLE (%d), G729 -> ENABLE (%d)' % (k1, k2))
print('OK: v29 применён')