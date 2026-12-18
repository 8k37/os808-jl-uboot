"""Патч OS-808 v27: стоковые звуки (mp3), звонки off, выключение без reset.

Что делает:
 1. cfg.h: TCFG_DEC_MP3_ENABLE = ENABLE (стоковые тоны — mp3),
           TCFG_DEC_G729_ENABLE = DISABLE (wtg больше нет).
 2. cfg.h: USER_SUPPORT_PROFILE_HFP 1 -> 0  (за звонки отвечает HFP;
           A2DP/AVRCP остаются — музыка играет).
 3. user_cfg_new.c: get_tone_vol() больше не возвращает 0 — громкость
    событий снова = audio_cfg.tone_vol (SYS_DEFAULT_TONE_VOL=10, ~33%).
 4. power_off.c: poweroff_done() всегда power_set_soft_poweroff()
    (убираем ветку cpu_reset() при зарядке — она и давала "выкл и снова вкл").

Запуск: python tools\\patch-v27.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
UC = SDK / r'apps\soundbox\common\user_cfg_new.c'
PO = SDK / r'apps\soundbox\task_manager\power_off\power_off.c'

# ---------- 1. декодеры ----------
t = CFG.read_text(encoding='utf-8')
n_mp3 = n_g729 = 0
t, k = re.subn(r'(#define TCFG_DEC_MP3_ENABLE\s+)DISABLE', r'\g<1>ENABLE', t)
n_mp3 += k
t, k = re.subn(r'(#define TCFG_DEC_G729_ENABLE\s+)ENABLE', r'\g<1>DISABLE', t)
n_g729 += k
print('cfg: MP3 -> ENABLE (%d), G729 -> DISABLE (%d)' % (n_mp3, n_g729))

# ---------- 2. HFP off ----------
t, k = re.subn(r'(#define USER_SUPPORT_PROFILE_HFP\s+)1', r'\g<1>0', t)
print('cfg: HFP -> 0 (%d)' % k)
if 'USER_SUPPORT_PROFILE_A2DP   1' not in t and 'USER_SUPPORT_PROFILE_A2DP\t1' not in t:
    print('cfg: ВНИМАНИЕ, A2DP не 1')
else:
    print('cfg: A2DP = 1 (музыка остаётся)')
CFG.write_text(t, encoding='utf-8')

# ---------- 3. громкость событий ----------
u = UC.read_text(encoding='utf-8')
old = """u8 get_tone_vol(void)
{
    return 0; /*OS808_TONE_MUTE: event tones off (DGAIN=0)*/
#if 0
    if (!audio_cfg.tone_vol) {
        return (get_max_sys_vol());
    }
    if (audio_cfg.tone_vol > get_max_sys_vol()) {
        return (get_max_sys_vol());
    }

    return (audio_cfg.tone_vol);
#endif
}"""
new = """u8 get_tone_vol(void)
{
    /*OS808 v27: громкость событий снова рабочая (было принудительно 0)*/
    if (!audio_cfg.tone_vol) {
        return (get_max_sys_vol());
    }
    if (audio_cfg.tone_vol > get_max_sys_vol()) {
        return (get_max_sys_vol());
    }

    return (audio_cfg.tone_vol);
}"""
if old in u:
    u = u.replace(old, new, 1)
    UC.write_text(u, encoding='utf-8')
    print('user_cfg_new: get_tone_vol -> audio_cfg.tone_vol (звук событий включён)')
elif 'OS808 v27' in u:
    print('user_cfg_new: уже пропатчено')
else:
    raise SystemExit('user_cfg_new: не найден блок get_tone_vol')

# ---------- 4. poweroff без cpu_reset ----------
p = PO.read_text(encoding='utf-8')
old = """#if (TCFG_CHARGE_ENABLE && TCFG_CHARGE_POWERON_ENABLE)
    extern u8 get_charge_online_flag(void);
    if (get_charge_online_flag()) {
        cpu_reset();
    } else {
        power_set_soft_poweroff();
    }
#else
    power_set_soft_poweroff();
#endif"""
new = """    /*OS808 v27: всегда настоящее выключение, без cpu_reset() при 5В*/
    power_set_soft_poweroff();"""
if old in p:
    p = p.replace(old, new, 1)
    PO.write_text(p, encoding='utf-8')
    print('power_off: poweroff_done -> безусловный power_set_soft_poweroff()')
elif 'OS808 v27' in p:
    print('power_off: уже пропатчено')
else:
    raise SystemExit('power_off: не найден блок poweroff_done')

print('OK: v27 применён')