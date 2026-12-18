"""OS-808 v31:
  1) TCFG_POWER_ON_NEED_KEY 0 -> 1 (при POR без удержания power сразу soft poweroff,
     т.е. "включается только по кнопке");
  2) tone-блок в образе - ШТАТНЫЙ из V160 (build-image.py БЕЗ --tone),
     проверяем гипотезу "дело не в данных тонов, а в тракте".

Запуск:  python tools\\patch-v31.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'

text = CFG.read_bytes().decode('utf-8', 'surrogateescape')

# ---- 1. power on только по кнопке ----
pat = re.compile(r'(#define\s+TCFG_POWER_ON_NEED_KEY\s+)(\d+)')
m = pat.search(text)
if not m:
    raise SystemExit('не найден TCFG_POWER_ON_NEED_KEY')
old = m.group(2)
text = pat.sub(lambda mm: mm.group(1) + '1', text, count=1)
print('TCFG_POWER_ON_NEED_KEY: %s -> 1' % old)

CFG.write_bytes(text.encode('utf-8', 'surrogateescape'))

# ---- контроль ----
chk = CFG.read_bytes().decode('utf-8', 'surrogateescape')
for key in ('TCFG_POWER_ON_NEED_KEY', 'TCFG_CHARGE_POWERON_ENABLE',
            'TCFG_CHARGE_OFF_POWERON_NE', 'TCFG_DEC_G729_ENABLE',
            'TCFG_DEC_MP3_ENABLE', 'TCFG_AUDIO_DAC_CONNECT_MODE'):
    mm = re.search(r'#define\s+%s\s+(\S+)' % key, chk)
    print('  %-30s = %s' % (key, mm.group(1) if mm else '??'))