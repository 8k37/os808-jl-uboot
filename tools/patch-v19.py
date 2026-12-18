"""Патч OS-808 v19: диагностика ребутов + сердцебиение (набор поверх v15).

Цель - по свежему чёрному ящику понять причину watchdog-сбросов (0x04) при BLE:
  1) Логировать тактовые регистры SFC/SYS в PROBE (id 7=SYS_DIV, 8=CLK_CON1, 9=CLK_CON2)
     - увидим, какой делитель SFC_CLK_DIV при BLE (гипотеза: завышена частота flash).
  2) Сердцебиение: each 60 тиков (9 c) писать type=7 (счётчик/состояние) - по разрыву
     в логе поймём, на каком моменте виснет перед сбросом.

Всё остальное как v18 (звук событий 0, BLE/RCSP вкл, amp pin-scan, LED ровно).

Запуск:  python tools\\patch-v19.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

C = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'

NEW = b'''/* ================= OS-808 v19: amp(pin-scan) + LED steady + blackbox + clk ============ */
#include "asm/br25.h"
#include "asm/dac.h"
#include "asm/clock_hw.h"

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
static u8  os808_last_state;
static u8  os808_last_vol;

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

static void os808_probe(void)
{
    u32 dv = dac_hdl.state | ((u32)dac_hdl.mute << 8) |
             ((u32)dac_hdl.vol_l << 16) | ((u32)dac_hdl.vol_r << 24);
    u32 av = dac_hdl.analog.inited | ((u32)dac_hdl.channel << 8) |
             ((dac_hdl.pd != 0) ? (1u << 16) : 0);

    os808_log_put(5, 0, 0, 0, JL_AUDIO->DAC_CON);
    os808_log_put(5, 1, 0, 0, (u32)JL_AUDIO->DAC_LEN | ((u32)JL_AUDIO->DAC_PNS << 16));
    os808_log_put(5, 2, 0, 0, JL_AUDIO->DAC_ADR);
    os808_log_put(5, 3, 0, 0, JL_AUDIO->DAC_VL0);
    os808_log_put(5, 4, 0, 0, JL_AUDIO->DAC_TM0);
    os808_log_put(5, 5, 0, 0, dv);
    os808_log_put(5, 6, 0, 0, av);
    os808_log_put(5, 7, 0, 0, JL_CLOCK->SYS_DIV);
    os808_log_put(5, 8, 0, 0, JL_CLOCK->CLK_CON1);
    os808_log_put(5, 9, 0, 0, JL_CLOCK->CLK_CON2);
}

static void os808_debug_timer(void *priv)
{
    u8 st, vol;

    os808_tick++;

    st = app_audio_get_state();
    vol = app_var.music_volume;

    if (os808_tick == 1) {
        os808_log_put(2, st, vol, 0, 0);
        os808_last_state = st;
        os808_last_vol = vol;
    } else if (st != os808_last_state || vol != os808_last_vol) {
        os808_log_put(2, st, vol, 0, 0);
        os808_last_state = st;
        os808_last_vol = vol;
    }

    if (os808_tick == 2 || os808_tick == 60) {
        os808_log_put(3, 0, 0, 0, os808_pin_mask());
    }

    if (os808_tick == 30 || os808_tick == 60 || os808_tick == 120) {
        os808_probe();
    }

    if (os808_tick % 60 == 0) {
        os808_log_put(7, st, (JL_CLOCK->SYS_DIV >> 12) & 0x7, 0, os808_tick);
    }
}

static void os808_debug_init(void)
{
    int i;

    /* amp MUTE = PB5 (pin 16): low = playback */
    gpio_set_die(IO_PORTB_05, 1);
    gpio_set_pull_up(IO_PORTB_05, 0);
    gpio_set_pull_down(IO_PORTB_05, 0);
    gpio_set_direction(IO_PORTB_05, 0);
    gpio_set_output_value(IO_PORTB_05, 0);

    /* LED = PC5 (pin 1), active high, steady ON */
    gpio_set_die(IO_PORTC_05, 1);
    gpio_set_pull_up(IO_PORTC_05, 0);
    gpio_set_pull_down(IO_PORTC_05, 0);
    gpio_set_direction(IO_PORTC_05, 0);
    gpio_set_output_value(IO_PORTC_05, 1);

    /* pin scan: input + pull-up (as in v10 - amp enable high on PB7/PB6 etc.) */
    for (i = 0; i < 9; i++) {
        gpio_set_die(os808_scan_pins[i], 1);
        gpio_set_pull_down(os808_scan_pins[i], 0);
        gpio_set_pull_up(os808_scan_pins[i], 1);
        gpio_set_direction(os808_scan_pins[i], 1);
    }
    gpio_set_dieh(IO_PORT_DP, 0);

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
C.write_bytes(b)
print('board: v19 block written (heartbeat + clock regs in PROBE)')
