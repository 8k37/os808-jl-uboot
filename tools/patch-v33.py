"""OS-808 v33 (переписано: старые шаблоны без кириллицы, файл нормализуется в LF).

  1) TCFG_CHARGE_ENABLE: ENABLE -> DISABLE  (уже применено первым прогоном).
     Встроенный зарядник BR25 висит на пине 16 = LDO_IN = PB5 = MUTE усилителя;
     его компараторы LDO5V/LVCMP могут перехватывать пин -> усилитель замутен.
  2) PB4 (ADKEY): без внутренней подтяжки, DIE=0 (как в штатном adkey.c).
  3) Пробы: PB5 (OUT/DIR/DIE/PU/PD/read), DACVDD/VOUTL/VOUTR через adc_sample,
     ADC PB4, gain/trim DAC. Убраны LEN/ADR/TM0/SYS_DIV/CLK ради бюджета записей.

Запуск:  python tools\\patch-v33.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
BRD = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'


def rep(src, rx, new, what, flags=0):
    s2, n = re.subn(rx, new, src, count=1, flags=flags)
    print(('ok: ' if n else 'ВНИМАНИЕ, не найдено: ') + what)
    return s2


# ---------- 1. зарядка ----------
cfg = CFG.read_bytes().decode('utf-8', 'surrogateescape')
cfg = rep(cfg, r'(#define\s+TCFG_CHARGE_ENABLE\s+)ENABLE_THIS_MOUDLE',
          r'\1DISABLE_THIS_MOUDLE', 'TCFG_CHARGE_ENABLE -> DISABLE')
CFG.write_bytes(cfg.encode('utf-8', 'surrogateescape'))

# ---------- 2/3. board ----------
raw = BRD.read_bytes().decode('utf-8', 'surrogateescape')
src = raw.replace('\r\n', '\n')

# 2a. подтяжка PB4
src = rep(src,
          r'        gpio_set_pull_up\(os808_scan_pins\[i\], 1\);',
          '        gpio_set_pull_up(os808_scan_pins[i],\n'
          '                         (os808_scan_pins[i] == IO_PORTB_04) ? 0 : 1);',
          'PB4: без внутренней подтяжки')

# 2b. после цикла - PB4 как аналоговый вход
src = rep(src,
          r'(    for \(i = 0; i < 9; i\+\+\) \{[^\n]*\n'
          r'(?:        gpio_[^\n]*\n)+'
          r'    \}\n)'
          r'(    gpio_set_dieh\(IO_PORT_DP, 0\);)',
          lambda m: m.group(1) +
          '    /*OS808 v33: PB4 = analog ADKEY input, as stock adkey.c*/\n'
          '    gpio_set_die(IO_PORTB_04, 0);\n'
          '    gpio_set_pull_up(IO_PORTB_04, 0);\n'
          '    gpio_set_pull_down(IO_PORTB_04, 0);\n'
          '    gpio_set_direction(IO_PORTB_04, 1);\n'
          + m.group(2),
          'PB4: DIE=0, вход')

# 3a. новый probe
new_probe = '''static void os808_probe(void)
{
    u32 dv = dac_hdl.state | ((u32)dac_hdl.mute << 8) |
             ((u32)dac_hdl.vol_l << 16) | ((u32)dac_hdl.vol_r << 24);
    u32 av = dac_hdl.analog.inited | ((u32)dac_hdl.channel << 8) |
             ((dac_hdl.pd != 0) ? (1u << 16) : 0);
    /*OS808 v33: real state of PB5 (MUTE)*/
    u32 pb = ((JL_PORTB->OUT >> 5) & 1) | (((JL_PORTB->DIR >> 5) & 1) << 1) |
             (((JL_PORTB->DIE >> 5) & 1) << 2) | (((JL_PORTB->PU >> 5) & 1) << 3) |
             (((JL_PORTB->PD >> 5) & 1) << 4) |
             ((u32)(gpio_read(IO_PORTB_05) != 0) << 5);
    u32 ad = (u32)adc_sample(AD_CH_PB4) | ((u32)adc_get_value(AD_CH_PB4) << 16);
    u32 gn = dac_hdl.gain_l | ((u32)dac_hdl.gain_r << 8) |
             ((u32)(dac_hdl.trim.left & 0xFF) << 16) |
             ((u32)(dac_hdl.trim.right & 0xFF) << 24);

    os808_log_put(5, 0, 0, 0, JL_AUDIO->DAC_CON);
    os808_log_put(5, 3, 0, 0, JL_AUDIO->DAC_VL0);
    os808_log_put(5, 5, 0, 0, dv);
    os808_log_put(5, 6, 0, 0, av);
    os808_log_put(5, 11, 0, 0, pb);
    os808_log_put(5, 12, 0, 0, adc_sample(AD_CH_DACVDD));
    os808_log_put(5, 13, 0, 0, adc_sample(AD_CH_VOUTL));
    os808_log_put(5, 14, 0, 0, adc_sample(AD_CH_VOUTR));
    os808_log_put(5, 15, 0, 0, ad);
    os808_log_put(5, 16, 0, 0, gn);
}
'''
src = rep(src,
          r'static void os808_probe\(void\)\n\{.*?\n\}\n',
          new_probe, 'новый os808_probe', flags=re.S)

# 3b. ADC PB4 реже
src = rep(src, r'if \(\(os808_tick & 3\) == 0\)', 'if ((os808_tick & 7) == 0)',
          'ADC PB4: каждые 8 тиков')

# 3c. тики проб
src = rep(src,
          r'    if \(os808_tick == 2 \|\| os808_tick == 3 \|\| os808_tick == 4 \|\|\n'
          r'        os808_tick == 5 \|\| os808_tick == 6 \|\|\n'
          r'        os808_tick == 30 \|\| os808_tick == 60 \|\| os808_tick == 120\) \{',
          '    if (os808_tick == 3 || os808_tick == 4 || os808_tick == 5 ||\n'
          '        os808_tick == 6 || os808_tick == 30) {',
          'пробы: тики 3..6 и 30')

BRD.write_bytes(src.encode('utf-8', 'surrogateescape'))

# ---------- контроль ----------
cfg = CFG.read_bytes().decode('utf-8', 'surrogateescape')
src = BRD.read_bytes().decode('utf-8', 'surrogateescape').replace('\r\n', '\n')
for k in ('TCFG_CHARGE_ENABLE', 'TCFG_CHARGE_POWERON_ENABLE',
          'TCFG_AUDIO_DAC_CONNECT_MODE', 'TCFG_DEC_G729_ENABLE'):
    m = re.search(r'#define\s+%s\s+(\S+)' % k, cfg)
    print('  %-30s = %s' % (k, m.group(1) if m else '??'))
for s in ('gpio_set_die(IO_PORTB_04, 0)',
          'AD_CH_DACVDD', 'JL_PORTB->OUT', 'os808_tick & 7'):
    print('  %-30s : %s' % (s, 'да' if s in src else 'НЕТ'))