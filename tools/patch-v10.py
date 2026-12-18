"""Патч OS-808 v10:
  1) key table (iokey_table.c, BT): power short=PP, long=POWEROFF; DM short=NEXT, long=VOL_UP;
     DP short=PREV, long=VOL_DOWN
  2) board_ac696x_btbox.c: amp PB5=0, LED PC5 blink, scan pins (vol- candidates), DAC probes in log.

Запуск:  python tools\\patch-v10.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
C = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
K = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\key_table\iokey_table.c'

# ---------- 1. key table ----------
kb = K.read_bytes()
# BT table row[0]: KEY_MUSIC_PP, KEY_CALL_HANG_UP, KEY_NULL, KEY_NULL, KEY_CALL_LAST_NO, KEY_NULL
pat = re.compile(rb'(\[0\] = \{\r?\n\s*)KEY_MUSIC_PP,(\s*)KEY_CALL_HANG_UP,(\s*)KEY_NULL,(\s*)KEY_NULL,(\s*)KEY_CALL_LAST_NO,(\s*)KEY_NULL')
m = pat.search(kb)
if not m:
    raise SystemExit('bt_key_io_table row[0] not found')
row0 = (m.group(1).replace(b'[0]', b'[0]') + b'KEY_MUSIC_PP,' + m.group(2) + b'KEY_POWEROFF,' +
        m.group(3) + b'KEY_POWEROFF_HOLD,' + m.group(4) + b'KEY_NULL,' + m.group(5) + b'KEY_NULL,' +
        m.group(6) + b'KEY_NULL')
kb = kb[:m.start()] + row0 + kb[m.end():]
K.write_bytes(kb)
print('iokey_table: power short=PP long=POWEROFF hold=POWEROFF_HOLD')

# ---------- 2. board block ----------
NEW = b'''/* ================= OS-808 v10: amp + LED + pin scan + DAC probes ================= */
#include "asm/br25.h"
#include "asm/dac.h"

extern u8  power_reset_src;
extern u8  app_audio_get_state(void);
extern u16 sys_timer_add(void *priv, void (*func)(void *priv), u32 msec);
extern int norflash_read(void *dev, void *buf, u32 len, u32 addr);
extern int norflash_write(void *dev, void *buf, u32 len, u32 addr);
extern int norflash_ioctl(void *dev, u32 cmd, u32 arg);
extern struct audio_dac_hdl dac_hdl;

#define OS808_LOG_ADDR   0x7F000u
#define OS808_LOG_END    (OS808_LOG_ADDR + 4096u)
#define OS808_LOG_MAGIC  0x4F383038u
#define OS808_ERASE_SECT 200
#define OS808_REC_MAX    250

/* record types:
 *  1 = boot      a = power_reset_src
 *  2 = audio     a = state, b = vol
 *  3 = pinscan   v = mask: b0 PA2(power), b1 DM(vol+), b2 DP, b3 PC4,
 *                            b4 PA3, b5 PA4, b6 PB4, b7 PB6, b8 PB7
 *  4 = heartbeat a = state, b = vol, v = tick
 *  5 = probe     a = id: 0 DAC_CON, 1 DAC_LEN|PNS<<16, 2 DAC_ADR, 3 DAC_VL0,
 *                          4 DAC_TM0, 5 dac_hdl(state|mute<<8|vol_l<<16|vol_r<<24),
 *                          6 dac_hdl(analog.inited|channel<<8|pd_ok<<16)
 */
struct os808_rec {
    u32 magic;
    u8  type;
    u8  a, b, c;
    u32 t;
    u32 v;
};

static const u32 os808_scan_pins[9] = {
    IO_PORTA_02, IO_PORT_DM, IO_PORT_DP, IO_PORTC_04, IO_PORTA_03,
    IO_PORTA_04, IO_PORTB_04, IO_PORTB_06, IO_PORTB_07,
};
static u32 os808_log_ptr;
static u16 os808_rec_cnt;
static u32 os808_tick;
static u32 os808_pin_last;
static u8  os808_last_state;
static u8  os808_last_vol;
static u8  os808_led;

static void os808_log_put(u8 type, u8 a, u8 b, u8 c, u32 v)
{
    struct os808_rec r;

    if (os808_rec_cnt >= OS808_REC_MAX) {
        return;
    }
    if (os808_log_ptr + sizeof(r) > OS808_LOG_END) {
        norflash_ioctl(NULL, OS808_ERASE_SECT, OS808_LOG_ADDR);
        os808_log_ptr = OS808_LOG_ADDR;
        os808_rec_cnt = 0;
    }
    r.magic = OS808_LOG_MAGIC;
    r.type = type;
    r.a = a;
    r.b = b;
    r.c = c;
    r.t = os808_tick;
    r.v = v;
    norflash_write(NULL, &r, sizeof(r), os808_log_ptr);
    os808_log_ptr += sizeof(r);
    os808_rec_cnt++;
}

static void os808_log_init(void)
{
    u32 m = 0;

    os808_log_ptr = OS808_LOG_ADDR;
    os808_rec_cnt = 0;
    norflash_read(NULL, &m, 4, OS808_LOG_ADDR);
    if (m != 0xFFFFFFFFu && m != OS808_LOG_MAGIC) {
        norflash_ioctl(NULL, OS808_ERASE_SECT, OS808_LOG_ADDR);
        m = 0xFFFFFFFFu;
    }
    while (os808_log_ptr + sizeof(struct os808_rec) <= OS808_LOG_END) {
        norflash_read(NULL, &m, 4, os808_log_ptr);
        if (m == 0xFFFFFFFFu) {
            break;
        }
        os808_log_ptr += sizeof(struct os808_rec);
    }
}

static u32 os808_pin_mask(void)
{
    int i;
    u32 m = 0;

    for (i = 0; i < 9; i++) {
        if (gpio_read(os808_scan_pins[i])) {
            m |= (1u << i);
        }
    }
    return m;
}

static void os808_debug_timer(void *priv)
{
    u8 st, vol;
    u32 m;

    os808_tick++;

    /* LED on PC5: blink (polarity independent) */
    os808_led ^= 1;
    gpio_set_output_value(IO_PORTC_05, os808_led);

    /* pin scan: log any change of candidate key pins */
    m = os808_pin_mask();
    if (m != os808_pin_last) {
        os808_log_put(3, 0, 0, 0, m);
        os808_pin_last = m;
    }

    st = app_audio_get_state();
    vol = app_var.music_volume;
    if (st != os808_last_state || vol != os808_last_vol) {
        os808_log_put(2, st, vol, 0, 0);
        os808_last_state = st;
        os808_last_vol = vol;
    }

    if ((os808_tick % 30) == 0) {
        u32 dv = dac_hdl.state | ((u32)dac_hdl.mute << 8) |
                 ((u32)dac_hdl.vol_l << 16) | ((u32)dac_hdl.vol_r << 24);
        u32 av = dac_hdl.analog.inited | ((u32)dac_hdl.channel << 8) |
                 ((dac_hdl.pd != 0) ? (1u << 16) : 0);
        os808_log_put(4, st, vol, 0, os808_tick);
        os808_log_put(5, 0, 0, 0, JL_AUDIO->DAC_CON);
        os808_log_put(5, 1, 0, 0, (u32)JL_AUDIO->DAC_LEN | ((u32)JL_AUDIO->DAC_PNS << 16));
        os808_log_put(5, 2, 0, 0, JL_AUDIO->DAC_ADR);
        os808_log_put(5, 3, 0, 0, JL_AUDIO->DAC_VL0);
        os808_log_put(5, 4, 0, 0, JL_AUDIO->DAC_TM0);
        os808_log_put(5, 5, 0, 0, dv);
        os808_log_put(5, 6, 0, 0, av);
    }
}

static void os808_debug_init(void)
{
    int i;

    /* amp (LTK5128D SD via MUTE): high = quiet, low = playback */
    gpio_set_die(IO_PORTB_05, 1);
    gpio_set_pull_up(IO_PORTB_05, 0);
    gpio_set_pull_down(IO_PORTB_05, 0);
    gpio_set_direction(IO_PORTB_05, 0);
    gpio_set_output_value(IO_PORTB_05, 0);

    /* LED on PC5 (output, blink) */
    gpio_set_die(IO_PORTC_05, 1);
    gpio_set_pull_up(IO_PORTC_05, 0);
    gpio_set_pull_down(IO_PORTC_05, 0);
    gpio_set_direction(IO_PORTC_05, 0);
    gpio_set_output_value(IO_PORTC_05, 1);
    os808_led = 1;

    /* scan pins: input + pull-up, no drive */
    for (i = 0; i < 9; i++) {
        gpio_set_die(os808_scan_pins[i], 1);
        gpio_set_pull_down(os808_scan_pins[i], 0);
        gpio_set_pull_up(os808_scan_pins[i], 1);
        gpio_set_direction(os808_scan_pins[i], 1);
    }
    gpio_set_dieh(IO_PORT_DP, 0);

    os808_pin_last = 0xFFFFFFFFu;
    os808_last_state = 0xFF;
    os808_last_vol = 0xFF;

    os808_log_init();
    os808_log_put(1, power_reset_src, (u8)sizeof(struct os808_rec), 0, 0);

    sys_timer_add(NULL, os808_debug_timer, 150);
}

'''

b = C.read_bytes()
start = b.find(b'/* ================= OS-808')
end = b.find(b'static void board_devices_init(void)')
if start <= 0 or end <= start:
    raise SystemExit('block not found (%d,%d)' % (start, end))
b = b[:start] + NEW + b[end:]
C.write_bytes(b)
print('board: v10 block written (amp PB5=0, LED PC5 blink, 9-pin scan, DAC probes)')
