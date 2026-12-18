"""Снимок конфигурации прошивки OS-808 в текстовый файл (для diff между версиями).

Берёт board_ac696x_btbox_cfg.h, вытаскивает все #define (с раскрытием многострочных)
и сортирует. Пишет docs/config-current.txt.

Запуск:  python tools\\dump-config.py
"""
import re
import sys
from datetime import datetime
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
BRD = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
KT = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\key_table'
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'docs' / 'config-current.txt'

text = CFG.read_text(encoding='utf-8', errors='replace')
# склеиваем строки с продолжением '\'
text = text.replace('\\\r\n', ' ').replace('\\\n', ' ')

defines = []
for line in text.splitlines():
    m = re.match(r'\s*#\s*define\s+([A-Za-z_][A-Za-z0-9_]*)\s*(.*)$', line)
    if m:
        defines.append((m.group(1), ' '.join(m.group(2).split())))

lines = []
lines.append('# Снимок конфигурации OS-808 (автосгенерировано tools/dump-config.py)')
lines.append('# дата      : %s' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
lines.append('# источник  : SDK\\%s' % CFG.relative_to(SDK))
lines.append('# всего #define: %d' % len(defines))
lines.append('')

# важные настройки сверху - по имени
IMPORTANT = [
    'TCFG_APP_BT_EN', 'TCFG_APP_MUSIC_EN', 'TCFG_APP_LINEIN_EN', 'TCFG_APP_FM_EN',
    'TCFG_APP_PC_EN', 'TCFG_APP_RECORD_EN', 'TCFG_APP_RTC_EN', 'TCFG_APP_SPDIF_EN',
    'TCFG_AUDIO_DAC_ENABLE', 'TCFG_AUDIO_DAC_CONNECT_MODE', 'TCFG_AUDIO_DAC_LDO_VOLT',
    'TCFG_AUDIO_DAC_PA_PORT', 'SYS_VOL_TYPE', 'SYS_DIGVOL_GROUP_EN',
    'SYS_MAX_VOL', 'SYS_DEFAULT_VOL', 'SYS_DEFAULT_TONE_VOL',
    'APP_AUDIO_STATE_WTONE_BY_MUSIC', 'TONE_MODE_DEFAULE_VOLUME',
    'TCFG_DEC_MP3_ENABLE', 'TCFG_DEC_G729_ENABLE', 'TCFG_DEC_WTGV2_ENABLE',
    'TCFG_DEC_AAC_ENABLE', 'TCFG_DEC_SBC_ENABLE', 'TCFG_DEC_MSBC_ENABLE',
    'TCFG_DEC2TWS_ENABLE', 'TCFG_TONE2TWS_ENABLE',
    'TCFG_HFP_ENABLE', 'TCFG_A2DP_ENABLE',
    'TCFG_EQ_ENABLE', 'TCFG_EQ_SECTION_MAX', 'TCFG_EQ_DIVIDE_ENABLE',
    'TCFG_POWER_ON_NEED_KEY', 'TCFG_AUTO_SHUT_DOWN_TIME', 'TCFG_CHARGE_ENABLE',
    'TCFG_CHARGE_POWERON_ENABLE', 'TCFG_CHARGE_OFF_POWERON_NE',
    'TCFG_LOWPOWER_LOWPOWER_SEL', 'TCFG_SYS_LVD_EN',
    'TCFG_IOKEY_ENABLE', 'TCFG_IOKEY_POWER_ONE_PORT',
    'TCFG_IOKEY_PREV_ONE_PORT', 'TCFG_IOKEY_NEXT_ONE_PORT',
    'TCFG_ADKEY_ENABLE', 'TCFG_ADKEY_PORT', 'TCFG_ADKEY_AD_CHANNEL',
    'TCFG_ADKEY_EXTERN_UP_ENABLE',
    'TCFG_NORFLASH_DEV_ENABLE', 'TCFG_NOR_FS', 'TCFG_NOR_FAT',
    'TCFG_UI_ENABLE', 'TCFG_PWMLED_ENABLE',
]
by_name = dict(defines)
lines.append('## важные настройки')
for k in IMPORTANT:
    if k in by_name:
        lines.append('%-42s = %s' % (k, by_name[k]))
# громкость задаётся в audio_config.h - добавляем оттуда
AUDIO_CFG = SDK / r'cpu\br25\audio_config.h'
extra = {}
if AUDIO_CFG.exists():
    atxt = AUDIO_CFG.read_text(encoding='utf-8', errors='replace').replace('\\\r\n', ' ').replace('\\\n', ' ')
    for line in atxt.splitlines():
        m = re.match(r'\s*#\s*define\s+(SYS_[A-Z_]*VOL[A-Z_]*|MAX_ANA_VOL|MAX_DIG_VOL|MAX_COM_VOL|MAX_DIG_GR_VOL)\s+(.*)$', line)
        if m:
            extra[m.group(1)] = ' '.join(m.group(2).split())

lines.append('')
lines.append('## громкость (cpu/br25/audio_config.h)')
for k in sorted(extra):
    lines.append('%-42s = %s' % (k, extra[k]))

lines.append('')
lines.append('## все #define (%d)' % len(defines))
for k, v in sorted(defines, key=lambda x: x[0].lower()):
    lines.append('%-42s = %s' % (k, v))

# ключевые таблицы - краткий отпечаток
lines.append('')
lines.append('## key_table (iokey: строки таблицы BT)')
iokey = (KT / 'iokey_table.c').read_text(encoding='utf-8', errors='replace')
inside = False
for line in iokey.splitlines():
    if 'bt_key_io_table' in line:
        inside = True
    if inside:
        lines.append('    ' + line.rstrip())
    if inside and '};' in line:
        break

lines.append('')
lines.append('## adkey ladder (пороги АЦП считаются из R_UP)')
R_UP = re.search(r'#define\s+R_UP\s+(\d+)', text)
r_up = int(R_UP.group(1)) if R_UP else 0
for i in range(10):
    m = re.search(r'#define\s+TCFG_ADKEY_AD%d\s+\(([^)]*)\)' % i, text)
    raw = m.group(1) if m else '?'
    try:
        val = eval(raw, {}, {'R_UP': r_up})
        val = int(val)
    except Exception:
        val = None
    lines.append('AD%d: %-40s -> %s' % (i, ' '.join(raw.split()),
                                          ('%d' % val) if val is not None else raw))

OUT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print('записан %s (%d строк)' % (OUT, len(lines)))