"""Патч OS-808 v17: звук событий = ВЫКЛ (тишина), музыка не затрагивается.

Почему v16-патч не сработал:
  - Тоны играются напрямую из tone_table (tone_play_by_path / bt_tone_play_index),
    а не через status_config, который мы правили.
  - И главное: в board_cfg.h стоит APP_AUDIO_STATE_WTONE_BY_MUSIC (1) ->
    в app_audio_set_volume() для APP_AUDIO_STATE_WTONE громкость берётся
    из МУЗЫКИ (app_var.music_volume), поэтому SYS_DEFAULT_TONE_VOL на тоны
    не влиял и они звучали так же громко, как музыка.

Что делаем (безопасно, колбэки и переходы состояний не ломаются):
  1) board_ac696x_btbox_cfg.h: APP_AUDIO_STATE_WTONE_BY_MUSIC (1) -> (0).
  2) cpu/br25/audio_config.h: TCFG_MAX_VOL_PROMPT 1 -> 0 (без "бип макс.громкости").
  3) user_cfg_new.c: get_tone_vol() -> return 0.
     В audio_vol_set(): при gain==0 драйвер пишет DGAIN=0 => полная тишина.
     Тон при этом "проигрывается" (декодер, колбэки, смена состояний работают).

Откат: вернуть 1/(1)/убрать return 0.

Запуск:  python tools\\patch-v17.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
ACFG = SDK / r'cpu\br25\audio_config.h'
UCFG = SDK / r'apps\soundbox\common\user_cfg_new.c'

# ---------- 1. WTONE_BY_MUSIC 1 -> 0 ----------
b = CFG.read_bytes()
old = b'#define APP_AUDIO_STATE_WTONE_BY_MUSIC      (1)'
new = b'#define APP_AUDIO_STATE_WTONE_BY_MUSIC      (0)   /*OS808: tone_vol not music*/'
if old in b:
    b = b.replace(old, new, 1)
    print('cfg : WTONE_BY_MUSIC (1) -> (0)')
elif new in b:
    print('cfg : WTONE_BY_MUSIC already (0)')
else:
    raise SystemExit('cfg: WTONE_BY_MUSIC line not found')
CFG.write_bytes(b)

# ---------- 2. TCFG_MAX_VOL_PROMPT 1 -> 0 (в ветке #else) ----------
b = ACFG.read_bytes()
old = b'#else\r\n#define TCFG_MAX_VOL_PROMPT\t\t\t\t\t\t 1\r\n#endif'
new = b'#else\r\n#define TCFG_MAX_VOL_PROMPT\t\t\t\t\t\t 0   /*OS808: no max-vol beep*/\r\n#endif'
if old in b:
    b = b.replace(old, new, 1)
    print('audio_config: TCFG_MAX_VOL_PROMPT 1 -> 0')
elif b'OS808: no max-vol beep' in b:
    print('audio_config: already patched')
else:
    raise SystemExit('audio_config: TCFG_MAX_VOL_PROMPT block not found')
ACFG.write_bytes(b)

# ---------- 3. get_tone_vol() -> 0 ----------
b = UCFG.read_bytes()
head = (b'u8 get_tone_vol(void)\r\n{\r\n    if (!audio_cfg.tone_vol) {')
head_new = (b'u8 get_tone_vol(void)\r\n{\r\n'
            b'    return 0; /*OS808_TONE_MUTE: event tones off (DGAIN=0)*/\r\n'
            b'#if 0\r\n'
            b'    if (!audio_cfg.tone_vol) {')
tail = b'    return (audio_cfg.tone_vol);\r\n}\r\n#endif'
tail_new = b'    return (audio_cfg.tone_vol);\r\n#endif\r\n}\r\n#endif'
if b'OS808_TONE_MUTE' in b:
    print('user_cfg: get_tone_vol already muted')
else:
    if head not in b or b.count(tail) < 1:
        raise SystemExit('user_cfg: get_tone_vol anchors not found')
    b = b.replace(head, head_new, 1)
    b = b.replace(tail, tail_new, 1)
    print('user_cfg: get_tone_vol() -> 0 (event tones silent)')
UCFG.write_bytes(b)

print('OK: v17 tone settings applied')
