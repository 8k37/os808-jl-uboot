# -*- coding: utf-8 -*-
"""Патч OS-808 v51 (SDK): включаем MP3-декодер и играем стоковые mp3-тоны.

Сток OS-808 держит в ресурсах mp3-файлы событий (power_on.mp3, bt_conn.mp3 и
т.д.), а V160-сборка — .wtg (G729). Чтобы вернуть стоковые звуки:

  1. `TCFG_DEC_MP3_ENABLE` -> ENABLE (cfg.h:823): подтягивает `mp3_decoder`
     в `sdk_used_list.c` и `AUDIO_CODING_MP3` в `file_input_coding_more`
     (`audio_dec_file.c`). Таблица расширений `decode.c` уже знает "mp3".
  2. `TCFG_DEC_G729_ENABLE` -> DISABLE: .wtg-тонов больше нет, декодер не нужен
     (экономит код, нужен запас под mp3-блок 75408 байт).
  3. Образ собирается с `--tone build\\tone_stock_mp3.bin`
     (см. `tools\\extract-stock-tone.py`).

Файлы SDK — CRLF; правим байтово, чтобы не сломать переводы строк.

Запуск: python tools\\patch-v51.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
MARK = b'OS808 v51'


def rep(data: bytes, old: bytes, new: bytes, what: str) -> bytes:
    n = data.count(old)
    if n != 1:
        raise SystemExit(f'{what}: expected 1 occurrence, got {n}')
    return data.replace(old, new, 1)


d = CFG.read_bytes()
if MARK in d:
    print('cfg.h: уже пропатчен')
else:
    d = rep(d,
            b'#define TCFG_DEC_MP3_ENABLE\t\t\t\t\tDISABLE\r\n',
            b'#define TCFG_DEC_MP3_ENABLE\t\t\t\t\tENABLE   /*OS808 v51: stock mp3 tones*/\r\n',
            'TCFG_DEC_MP3_ENABLE')

    d = rep(d,
            b'#define TCFG_DEC_G729_ENABLE                ENABLE\r\n',
            b'#define TCFG_DEC_G729_ENABLE                DISABLE  /*OS808 v51: wtg tones dropped*/\r\n',
            'TCFG_DEC_G729_ENABLE')

    CFG.write_bytes(d)
    print('cfg.h: MP3 decode = ENABLE, G729 = DISABLE')

print('OK')