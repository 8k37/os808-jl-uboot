"""OS-808 v32:
  1) TCFG_AUDIO_DAC_CONNECT_MODE: DAC_OUTPUT_MONO_L -> DAC_OUTPUT_LR
     (пользователь: усилитель на плате висит на DACR; MONO_L = звук уходил в
      неподключённый левый канал -> тишина во всём, кроме, возможно, музыки);
  2) чёрный ящик:
     - пробы DAC на тиках 2..6 (0.30..0.90 c) - попадаем ВНУТРЬ power_on-тона
       (0.79 c по стоковому V160), а не в остаток после него;
     - в запись AUDIO добавлен wtone_volume (поле c) - видно громкость тона;
     - ADC на PB4 пишется каждые 4 тика (0.6 c) + по изменению >10 -
       это проверка vol- (PREV/VOL- = R15 9.1K на ADKEY -> PB4/ADC7);
     - OS808_REC_MAX 200 -> 240 (больше записей на цикл).

Запуск:  python tools\\patch-v32.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
BRD = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'


def sub_once(src, old, new, what):
    if old not in src:
        print('ВНИМАНИЕ: не найден шаблон: %s' % what)
        return src
    print('ok: %s' % what)
    return src.replace(old, new, 1)


# ---------- 1. DAC: MONO_L -> LR ----------
cfg = CFG.read_text(encoding='utf-8', errors='surrogateescape')
pat = re.compile(r'(#define\s+TCFG_AUDIO_DAC_CONNECT_MODE\s+)DAC_OUTPUT_MONO_L\b')
if pat.search(cfg):
    cfg = pat.sub(lambda m: m.group(1) + 'DAC_OUTPUT_LR', cfg, count=1)
    print('ok: TCFG_AUDIO_DAC_CONNECT_MODE = DAC_OUTPUT_LR')
else:
    m = re.search(r'#define\s+TCFG_AUDIO_DAC_CONNECT_MODE\s+(\S+)', cfg)
    print('DAC режим уже: %s' % (m.group(1) if m else '??'))
CFG.write_text(cfg, encoding='utf-8', errors='surrogateescape')

# ---------- 2. чёрный ящик ----------
src = BRD.read_text(encoding='utf-8', errors='surrogateescape')

src = sub_once(src,
               '#define OS808_REC_MAX    200',
               '#define OS808_REC_MAX    240',
               'OS808_REC_MAX 200 -> 240')

src = sub_once(src,
               '    if (os808_tick == 30 || os808_tick == 60 || os808_tick == 120) {\n'
               '        os808_probe();\n'
               '    }',
               '    /*OS808 v32: ранние пробы - внутрь power_on-тона (0.79 c)*/\n'
               '    if (os808_tick == 2 || os808_tick == 3 || os808_tick == 4 ||\n'
               '        os808_tick == 5 || os808_tick == 6 ||\n'
               '        os808_tick == 30 || os808_tick == 60 || os808_tick == 120) {\n'
               '        os808_probe();\n'
               '    }',
               'пробы DAC на тиках 2..6')

src = sub_once(src,
               '        os808_log_put(2, st, vol, 0, 0);\n'
               '        os808_last_state = st;\n'
               '        os808_last_vol = vol;\n'
               '    } else if (st != os808_last_state || vol != os808_last_vol) {\n'
               '        os808_log_put(2, st, vol, 0, 0);',
               '        os808_log_put(2, st, vol, app_var.wtone_volume, 0);\n'
               '        os808_last_state = st;\n'
               '        os808_last_vol = vol;\n'
               '    } else if (st != os808_last_state || vol != os808_last_vol) {\n'
               '        os808_log_put(2, st, vol, app_var.wtone_volume, 0);',
               'wtone_volume в запись AUDIO')

src = sub_once(src,
               '        if (os808_last_ad == 0xFFFF || ad + 20 < os808_last_ad || ad > os808_last_ad + 20) {\n'
               '            os808_last_ad = ad;\n'
               '            os808_log_put(5, 10, 0, 0, ad);\n'
               '        }',
               '        if (os808_last_ad == 0xFFFF || ad + 10 < os808_last_ad || ad > os808_last_ad + 10) {\n'
               '            os808_last_ad = ad;\n'
               '            os808_log_put(5, 10, 0, 0, ad);\n'
               '        }\n'
               '        /*OS808 v32: ещё и периодически, каждые 4 тика (0.6 c)*/\n'
               '        if ((os808_tick & 3) == 0) {\n'
               '            os808_log_put(5, 10, 0, 0, ad);\n'
               '        }',
               'ADC PB4: порог 10 + периодическая запись')

BRD.write_text(src, encoding='utf-8', errors='surrogateescape')

# ---------- контроль ----------
cfg = CFG.read_text(encoding='utf-8', errors='surrogateescape')
src = BRD.read_text(encoding='utf-8', errors='surrogateescape')
def show(txt, rx):
    m = re.search(rx, txt)
    print('  %-34s = %s' % (rx.split(r'\s+')[-1] if False else rx, m.group(1) if m else '??'))

print('\nконтроль:')
for key in ('TCFG_AUDIO_DAC_CONNECT_MODE', 'TCFG_POWER_ON_NEED_KEY',
            'TCFG_DEC_G729_ENABLE', 'TCFG_DEC_MP3_ENABLE',
            'TCFG_AUDIO_DAC_PA_PORT', 'TCFG_IOKEY_PREV_ONE_PORT'):
    m = re.search(r'#define\s+%s\s+(\S+)' % key, cfg)
    print('  %-32s = %s' % (key, m.group(1) if m else '??'))
print('  %-32s = %s' % ('OS808_REC_MAX',
                        re.search(r'#define OS808_REC_MAX\s+(\d+)', src).group(1)))