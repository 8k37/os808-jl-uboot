"""Патч OS-808 v18: жёсткое отключение звука событий на уровне драйвера WTONE.

Контекст (из чёрного ящика v17):
  - В одной из сессий пойман tone с реальным звуком: dac state=2, vol_l=10,
    DAC_VL0=0x4000 (DGAIN=16384 => звук есть!). Громкость 10 = SYS_DEFAULT_TONE_VOL.
  => части тонов громкость прилетает не через get_tone_vol(), а через
     app_var.wtone_volume (инициализируется = audio_cfg.tone_vol = 10 в
     cfg_file_parse, user_cfg_new.c:450), и DAC ставится по нему.
  => патча v17 (get_tone_vol()->0 + WTONE_BY_MUSIC=0) НЕДОСТАТОЧНО для всех путей.

Решение v18 (гарантированно): в cpu/br25/audio_common/app_audio.c принудительно
обнуляем громкость тон-состояния в ОБЕИХ функциях записи:
  - app_audio_set_volume():        case APP_AUDIO_STATE_WTONE -> volume=0
  - app_audio_set_volume_each_channel(): case APP_AUDIO_STATE_WTONE -> tl=tr=0
Тогда audio_vol_set() получает gain=0 -> DGAIN=0 -> полная тишина (см. v17-лог).
Колбэки/декодирование тонов продолжают работать (стейт-машина не ломается).

Сохранены правки v17: get_tone_vol()->0, WTONE_BY_MUSIC=0, TCFG_MAX_VOL_PROMPT=0.

Запуск:  python tools\\patch-v18.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

AUD = SDK / r'cpu\br25\audio_common\app_audio.c'

# ---------- 1. app_audio_set_volume(): case APP_AUDIO_STATE_WTONE -> 0 ----------
b = AUD.read_bytes()
old1 = (b'\r\n#if SYS_DIGVOL_GROUP_EN\r\n        digvol_type = "tone_tone";\r\n'
        b'#endif/*SYS_DIGVOL_GROUP_EN*/\r\n'
        b'\r\n#if TONE_MODE_DEFAULE_VOLUME != 0')
new1 = (b'\r\n#if SYS_DIGVOL_GROUP_EN\r\n        digvol_type = "tone_tone";\r\n'
        b'#endif/*SYS_DIGVOL_GROUP_EN*/\r\n'
        b'        app_var.wtone_volume = 0;   /*OS808: event tones off (force)*/\r\n'
        b'        volume = 0;\r\n'
        b'        break;\r\n'
        b'\r\n#if TONE_MODE_DEFAULE_VOLUME != 0')
if b'OS808: event tones off (force)' in b:
    print('app_audio: WTONE already forced to 0')
elif old1 in b:
    b = b.replace(old1, new1, 1)
    print('app_audio: app_audio_set_volume WTONE -> volume 0')
else:
    raise SystemExit('app_audio: anchor1 not found')

# ---------- 2. app_audio_set_volume_each_channel(): WTONE -> 0 ----------
old2 = (b'\r\n#if SYS_DIGVOL_GROUP_EN\r\n        digvol_type = "tone_tone";\r\n'
        b'#endif\r\n'
        b'\r\n\r\n#if (TONE_MODE_DEFAULE_VOLUME != 0)')
new2 = (b'\r\n#if SYS_DIGVOL_GROUP_EN\r\n        digvol_type = "tone_tone";\r\n'
        b'#endif\r\n'
        b'        app_var.wtone_volume = 0;   /*OS808: event tones off (force)*/\r\n'
        b'        app_var.wtone_volume_r = 0;\r\n'
        b'        volume_l = volume_r = 0;\r\n'
        b'        break;\r\n'
        b'\r\n\r\n#if (TONE_MODE_DEFAULE_VOLUME != 0)')
if old2 in b:
    b = b.replace(old2, new2, 1)
    print('app_audio: app_audio_set_volume_each_channel WTONE -> 0')
else:
    raise SystemExit('app_audio: anchor2 not found')

AUD.write_bytes(b)
print('OK: v18 applied (force WTONE volume 0 in both set functions)')
