r"""Патч OS-808 v12: откат аудио к рабочему v10 (V160 wtg-тоны, без MP3), LED=PC5 on."""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

C = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'

# 1. board: add LED PC5 init into os808_amp_init
b = C.read_bytes()
if b'gpio_set_output_value(IO_PORTC_05, 1)' not in b:
    old = b'    gpio_set_output_value(IO_PORTB_05, 0);\r\n}'
    if old not in b:
        old = b'    gpio_set_output_value(IO_PORTB_05, 0);\n}'
    new = (b'    gpio_set_output_value(IO_PORTB_05, 0);\n\n'
           b'    /* LED = PC5 (pin 1), active high */\n'
           b'    gpio_set_die(IO_PORTC_05, 1);\n'
           b'    gpio_set_pull_up(IO_PORTC_05, 0);\n'
           b'    gpio_set_pull_down(IO_PORTC_05, 0);\n'
           b'    gpio_set_direction(IO_PORTC_05, 0);\n'
           b'    gpio_set_output_value(IO_PORTC_05, 1);\n}')
    if old not in b:
        raise SystemExit('board: anchor not found')
    b = b.replace(old, new, 1)
    C.write_bytes(b)
    print('board: LED PC5=1 added')
else:
    print('board: PC5 already present')

# 2. cfg: MP3 DISABLE, G729 ENABLE (as v10)
c = CFG.read_bytes()
import re
c, n1 = re.subn(rb'(#define TCFG_DEC_MP3_ENABLE\s+)ENABLE', rb'\g<1>DISABLE', c)
c, n2 = re.subn(rb'(#define TCFG_DEC_G729_ENABLE\s+)DISABLE', rb'\g<1>ENABLE', c)
CFG.write_bytes(c)
print('cfg: MP3->%s, G729->%s' % ('DISABLE' if n1 else 'unchanged', 'ENABLE' if n2 else 'unchanged'))
