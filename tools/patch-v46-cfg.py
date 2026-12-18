# -*- coding: utf-8 -*-
"""OS808 v46: правки board_ac696x_btbox_cfg.h (TWS-ветка не трогается)."""
from pathlib import Path

from os808_common import SDK
p = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
b = p.read_bytes()

# 1) audio-out EQ (bass/treble)
old = b'#define TCFG_AUDIO_OUT_EQ_ENABLE\t\t\t\t0 \t  //'
new = b'#define TCFG_AUDIO_OUT_EQ_ENABLE\t\t\t\t1 \t  //'
assert b.count(old) == 1, b.count(old)
b = b.replace(old, new)

# 2) TCFG_BD_NUM: меняем ВТОРОЕ вхождение (ветка #else, без TWS) на 2
bd = b'#define TCFG_BD_NUM\t\t\t\t\t\t    1   //'
i1 = b.find(bd)
i2 = b.find(bd, i1 + 1)
assert i1 > 0 and i2 > i1, (i1, i2)
b = b[:i2] + b'#define TCFG_BD_NUM\t\t\t\t\t\t    2   //' + b[i2 + len(bd):]

p.write_bytes(b)
print('ok')