"""Патч OS-808 v14: диагностика звука (BLE off, аудио как v10).

 1) audio_config.h: SYS_DEFAULT_TONE_VOL 12 -> 10 (как в рабочем v10).
 2) board_ac696x_btbox.c: amp PB5=0 + LED PC5=1 + минимальный чёрный ящик:
    запись во flash только по событиям (boot, смена audio state/volume,
    снимки DAC на тиках 30/60/120). SYS_DEFAULT_TONE_VOL=10.
 3) cfg не трогаем: BLE=0, SMART_BOX=0, MP3 off, G729 on.

Запуск:  python tools\\patch-v14.py
"""
import re
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

C = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
AC = SDK / r'cpu\br25\audio_config.h'

# ---------- 1. tone volume back to 10 ----------
a = AC.read_bytes()
a2, n = re.subn(rb'(#define SYS_DEFAULT_TONE_VOL\s+)12', rb'\g<1>10', a)
AC.write_bytes(a2)
print('audio_config: SYS_DEFAULT_TONE_VOL 12 -> 10' if n else 'audio_config: tone vol already 10/not found')

# ---------- 2. board block ----------
NEW = b'''/* ================= OS-808 v14: amp + LED + minimal blackbox ================= */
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
#define OS808_REC_MAX    200

/* record types:
 *  1 = boot      a = power_reset_src
 *  2 = audio     a = state, b = music_vol, c = wtone_vol, v = opid_sync
 *  3 = tick      a = state, b = music_vol, c = wtone_vol, v = tick
 *  5 = probe     a = id: 0 DAC_CON, 1 DAC_LEN|PNS<<16, 2 DAC_ADR,
 *                          3 dac_hdl(state|mute<<8|vol_l<<16|vol_r<<24),
 *                          4 dac_hdl(analog.inited|channel<<8|pd_ok<<16),
 *                          5 app_var(play_tone|tone_status<<8|wtone_vol<<16)
 */
struct os808_rec {
    u32 magic;
    u8  type;
    u8  a, b, c;
    u32 t;
    u32 v;
};

static u32 os808_log_ptr;
static u16 os808_rec_cnt;
static u32 os808_tick;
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

static void os808_probe(void)
{
    u32 dv = dac_hdl.state | ((u32)dac_hdl.mute << 8) |
             ((u32)dac_hdl.vol_l << 16) | ((u32)dac_hdl.vol_r << 24);
    u32 av = dac_hdl.analog.inited | ((u32)dac_hdl.channel << 8) |
             ((dac_hdl.pd != 0) ? (1u << 16) : 0);

    os808_log_put(5, 0, 0, 0, JL_AUDIO->DAC_CON);
    os808_log_put(5, 1, 0, 0, (u32)JL_AUDIO->DAC_LEN | ((u32)JL_AUDIO->DAC_PNS << 16));
    os808_log_put(5, 2, 0, 0, JL_AUDIO->DAC_ADR);
    os808_log_put(5, 3, 0, 0, dv);
    os808_log_put(5, 4, 0, 0, av);
}

static void os808_debug_timer(void *priv)
{
    u8 st, vol;

    os808_tick++;

    /* LED on PC5: blink (shows timer alive) */
    os808_led ^= 1;
    gpio_set_output_value(IO_PORTC_05, os808_led);

    st = app_audio_get_state();
    vol = app_var.music_volume;

    if (os808_tick == 1) {
        os808_log_put(2, st, vol, app_var.wtone_volume, (u32)app_var.opid_play_vol_sync);
        os808_last_state = st;
        os808_last_vol = vol;
    } else if (st != os808_last_state || vol != os808_last_vol) {
        os808_log_put(2, st, vol, app_var.wtone_volume, (u32)app_var.opid_play_vol_sync);
        os808_last_state = st;
        os808_last_vol = vol;
    }

    if (os808_tick == 30 || os808_tick == 60 || os808_tick == 120) {
        os808_log_put(3, st, vol, app_var.wtone_volume, os808_tick);
        os808_probe();
    }
}

static void os808_debug_init(void)
{
    /* amp (LTK5128D SD via MUTE): high = quiet, low = playback */
    gpio_set_die(IO_PORTB_05, 1);
    gpio_set_pull_up(IO_PORTB_05, 0);
    gpio_set_pull_down(IO_PORTB_05, 0);
    gpio_set_direction(IO_PORTB_05, 0);
    gpio_set_output_value(IO_PORTB_05, 0);

    /* LED = PC5 (pin 1), active high */
    gpio_set_die(IO_PORTC_05, 1);
    gpio_set_pull_up(IO_PORTC_05, 0);
    gpio_set_pull_down(IO_PORTC_05, 0);
    gpio_set_direction(IO_PORTC_05, 0);
    gpio_set_output_value(IO_PORTC_05, 1);
    os808_led = 1;

    os808_last_state = 0xFF;
    os808_last_vol = 0xFF;

    os808_log_init();
    os808_log_put(1, power_reset_src, 0, 0, 0);

    sys_timer_add(NULL, os808_debug_timer, 150);
}

'''

b = C.read_bytes()
start = b.find(b'/* ================= OS-808')
end = b.find(b'static void board_devices_init(void)')
if start <= 0 or end <= start:
    raise SystemExit('block not found (%d,%d)' % (start, end))
b = b[:start] + NEW + b[end:]
b = b.replace(b'os808_amp_init();', b'os808_debug_init();', 1)
C.write_bytes(b)
print('board: v14 block written (amp PB5=0, LED PC5, minimal blackbox)')
