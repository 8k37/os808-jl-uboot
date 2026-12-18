"""Патч OS-808 v48 (SDK):

  1) bt.c: __change_hci_class_type(BD_CLASS_LOUDSPEAKER) - Windows должен
     видеть колонку (0x240414), а не "гарнитуру"; звук с ноута пойдёт в A2DP.
  2) smartbox_eq_setting.c: eq_opt_init читает MODE и DATA независимо
     (раньше без валидной DATA не восстанавливался даже пресетный режим),
     + лог в чёрный ящик type 13 (запись и чтение VM EQ).
  3) eq_config.c: os808_eq_reapply() - при старте звука заново накатывает
     таблицу текущего режима EQ на живой handle (handle создаётся позже
     загрузки, поэтому boot-восстановление могло не доезжать до DAC).
  4) board_ac696x_btbox.c: публичный os808_log() + вызов reapply при amp on.

Запускать: python tools\\patch-v48.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

BT = SDK / r'apps\soundbox\task_manager\bt\bt.c'
EQ = SDK / r'apps\soundbox\smartbox\smartbox_setting\smartbox_eq_setting.c'
EQC = SDK / r'cpu\br25\audio_effect\eq_config.c'
BRD = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'

MARK = b'OS808 v48'


def sub_once(data, pat, rep, what, flags=0):
    m = re.search(pat, data, flags)
    if not m:
        raise SystemExit('NOT FOUND: ' + what)
    if callable(rep):
        rep = rep(m)
    return data[:m.start()] + rep + data[m.end():]


# ---------------------------------------------------------------- 1. bt.c COD
b = BT.read_bytes()
if MARK in b:
    print('bt.c: уже пропатчен')
else:
    m = re.search(rb'[ \t]*__set_simple_pair_param\(3, 0, 2\);\r?\n', b)
    if not m:
        raise SystemExit('bt.c: __set_simple_pair_param not found')
    ins = (b'    /*OS808 v48: Windows/PC detect the device as a headset.\r\n'
           b'      Announce a loudspeaker class (0x240414) so the PC routes\r\n'
           b'      A2DP audio to the speaker.*/\r\n'
           b'    __change_hci_class_type(BD_CLASS_LOUDSPEAKER);\r\n')
    b = b[:m.end()] + ins + b[m.end():]
    BT.write_bytes(b)
    print('bt.c: + BD_CLASS_LOUDSPEAKER')

# ------------------------------------------- 2. smartbox_eq_setting.c (EQ VM)
s = EQ.read_bytes()
if MARK in s:
    print('smartbox_eq_setting.c: уже пропатчен')
else:
    # extern-хук лога
    s = sub_once(s,
                 rb'static u8 g_eq_setting_info\[11\] = \{0\};\r?\n',
                 (b'static u8 g_eq_setting_info[11] = {0};\r\n'
                  b'\r\n'
                  b'/*OS808 v48: blackbox log hook (board_ac696x_btbox.c) */\r\n'
                  b'extern void os808_log(u8 type, u8 a, u8 b, u8 c, u32 v);\r\n'),
                 'eq: g_eq_setting_info')

    new_update = (
        b'static void update_eq_vm_value(u8 *eq_setting)\r\n'
        b'{\r\n'
        b'    u8 status = *(((u8 *)eq_setting) + 1);\r\n'
        b'    int ret_mode;\r\n'
        b'    int ret_data = 0xFF; /* 0xFF = not attempted */\r\n'
        b'\r\n'
        b'    ret_mode = syscfg_write(CFG_RCSP_ADV_EQ_MODE_SETTING, eq_setting, 1);\r\n'
        b'\r\n'
        b'    /*OS808 v48: only custom mode has 10-band data */\r\n'
        b'    if (EQ_MODE_CUSTOM == (eq_setting[0] & 0x7F)) {\r\n'
        b'        if (eq_setting[0] >> 7) {\r\n'
        b'            status = eq_setting[2];\r\n'
        b'        }\r\n'
        b'        if (status != 0x7F) {\r\n'
        b'            ret_data = syscfg_write(CFG_RCSP_ADV_EQ_DATA_SETTING, &eq_setting[1], 10);\r\n'
        b'        }\r\n'
        b'    }\r\n'
        b'\r\n'
        b'    /*OS808 v48: log write results: a=sub1, b=mode byte, c=mode ret, v=data ret */\r\n'
        b'    os808_log(13, 1, eq_setting[0], (u8)ret_mode, (u32)(u8)ret_data);\r\n'
        b'}\r\n')
    s = sub_once(s,
                 rb'static void update_eq_vm_value\(u8 \*eq_setting\)\r?\n\{.*?\r?\n\}\r?\n',
                 new_update, 'eq: update_eq_vm_value', re.S)

    new_init = (
        b'static int eq_opt_init(void)\r\n'
        b'{\r\n'
        b'    u8 eq_setting_vm_info[11] = {0};\r\n'
        b'    u8 eq_setting_info[10] = {0};\r\n'
        b'    u8 eq_setting_mode = 0;\r\n'
        b'    /*OS808 v48: MODE and DATA are separate VM items; upstream restored\r\n'
        b'      only if BOTH were valid, so a preset EQ (DATA never written) was\r\n'
        b'      lost after reboot. Read MODE always, use DATA only if valid.*/\r\n'
        b'    u8 have_mode = smartbox_read_data_from_vm(CFG_RCSP_ADV_EQ_MODE_SETTING,\r\n'
        b'                                              &eq_setting_mode, sizeof(eq_setting_mode));\r\n'
        b'    u8 have_data = smartbox_read_data_from_vm(CFG_RCSP_ADV_EQ_DATA_SETTING,\r\n'
        b'                                              &eq_setting_info, sizeof(eq_setting_info));\r\n'
        b'\r\n'
        b'    /*OS808 v48: a=sub2, b=have_data, c=have_mode, v=mode|g0|g1|g2 */\r\n'
        b'    os808_log(13, 2, have_data, have_mode,\r\n'
        b'              ((u32)eq_setting_mode << 24) |\r\n'
        b'              ((u32)(u8)eq_setting_info[0] << 16) |\r\n'
        b'              ((u32)(u8)eq_setting_info[1] << 8) |\r\n'
        b'              (u32)(u8)eq_setting_info[2]);\r\n'
        b'\r\n'
        b'    if (!have_mode) {\r\n'
        b'        return 0;\r\n'
        b'    }\r\n'
        b'    eq_setting_vm_info[0] = eq_setting_mode;\r\n'
        b'    if (have_data) {\r\n'
        b'        memcpy(&eq_setting_vm_info[1], eq_setting_info, 10);\r\n'
        b'    }\r\n'
        b'    set_eq_setting(eq_setting_vm_info);\r\n'
        b'    deal_eq_setting(NULL, 0, 0);\r\n'
        b'    return 0;\r\n'
        b'}\r\n')
    s = sub_once(s,
                 rb'static int eq_opt_init\(void\)\r?\n\{.*?\r?\n\}\r?\n',
                 new_init, 'eq: eq_opt_init', re.S)
    EQ.write_bytes(s)
    print('smartbox_eq_setting.c: независимое чтение MODE/DATA + лог type 13')

# --------------------------------------------------- 3. eq_config.c reapply
c = EQC.read_bytes()
if ns := (MARK in c):
    print('eq_config.c: уже пропатчен')
else:
    c = sub_once(c,
                 rb'(#if defined\(TCFG_EQ_ENABLE\) && TCFG_EQ_ENABLE\r?\n)',
                 lambda m: m.group(1) + b'\r\nextern void os808_log(u8 type, u8 a, u8 b, u8 c, u32 v); /*OS808 v48*/\r\n',
                 'eqc: extern log')
    add = (
        b'\r\n'
        b'/*OS808 v48: the EQ handle is created when the stream starts, i.e. after\r\n'
        b'  the boot-time restore. Re-apply the table of the current mode to the\r\n'
        b'  live handle so the saved EQ actually reaches the DAC.*/\r\n'
        b'void os808_eq_reapply(void)\r\n'
        b'{\r\n'
        b'    EQ_MODE m = eq_mode_get_cur();\r\n'
        b'    eq_mode_set(m);\r\n'
        b'    /*OS808 v48: a=sub3, b=mode, c=gain0, v=gain1..gain4 */\r\n'
        b'    os808_log(13, 3, (u8)m, (u8)eq_mode_get_gain(m, 0),\r\n'
        b'              ((u32)(u8)eq_mode_get_gain(m, 1) << 24) |\r\n'
        b'              ((u32)(u8)eq_mode_get_gain(m, 2) << 16) |\r\n'
        b'              ((u32)(u8)eq_mode_get_gain(m, 3) << 8) |\r\n'
        b'              (u32)(u8)eq_mode_get_gain(m, 4));\r\n'
        b'}\r\n')
    c = sub_once(c, rb'__initcall\(eq_init\);\r?\n', b'__initcall(eq_init);\r\n' + add,
                 'eqc: __initcall(eq_init)')
    EQC.write_bytes(c)
    print('eq_config.c: + os808_eq_reapply()')

# ------------------------------------------- 4. board: os808_log + reapply
d = BRD.read_bytes()
if MARK in d:
    print('board_ac696x_btbox.c: уже пропатчен')
else:
    d = sub_once(d,
                 rb'(    norflash_write\(NULL, &r, sizeof\(r\), os808_log_ptr\);\n'
                 rb'    os808_log_ptr \+= sizeof\(r\);\n'
                 rb'    os808_rec_cnt\+\+;\n\}\n)',
                 lambda m: m.group(1) +
                 b'\n'
                 b'/*OS808 v48: public log hook for other modules*/\n'
                 b'void os808_log(u8 type, u8 a, u8 b, u8 c, u32 v)\n'
                 b'{\n'
                 b'    os808_log_put(type, a, b, c, v);\n'
                 b'}\n',
                 'board: os808_log wrapper')
    d = sub_once(d,
                 rb'(            gpio_set_output_value\(IO_PORTB_05, 0\);\n)',
                 lambda m: m.group(1) +
                 b'#if defined(TCFG_EQ_ENABLE) && TCFG_EQ_ENABLE\n'
                 b'            {   /*OS808 v48: re-apply saved EQ when sound starts*/\n'
                 b'                extern void os808_eq_reapply(void);\n'
                 b'                os808_eq_reapply();\n'
                 b'            }\n'
                 b'#endif\n',
                 'board: amp on reapply')
    BRD.write_bytes(d)
    print('board_ac696x_btbox.c: + os808_log() + reapply при amp on')

print('OK')