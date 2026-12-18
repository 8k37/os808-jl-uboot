"""Патч board_ac696x_btbox.c: блок OS-808 v9 (amp=0 + black-box log in flash 0x7F000).

Логируется: причина ресета, ADC всех 15 каналов, уровни PA/PB/PC/PD, состояние аудио.
Запуск:  python tools\\patch-v9-log.py
Файл SDK в cp936/CRLF; вставляемый код - только ASCII.
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

P = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'

NEW = b'''/* ================= OS-808 v9: black box log in flash sector 0x7F000 ================ */
extern u8  power_reset_src;
extern u8  ad_get_key_value(void);
extern u8  app_audio_get_state(void);
extern u32 adc_get_value(u32 ch);
extern u32 adc_add_sample_ch(u32 ch);
extern u16 sys_timer_add(void *priv, void (*func)(void *priv), u32 msec);
extern int norflash_read(void *dev, void *buf, u32 len, u32 addr);
extern int norflash_write(void *dev, void *buf, u32 len, u32 addr);
extern int norflash_ioctl(void *dev, u32 cmd, u32 arg);

#define OS808_LOG_ADDR   0x7F000u
#define OS808_LOG_END    (OS808_LOG_ADDR + 4096u)
#define OS808_LOG_MAGIC  0x4F383038u        /* "O808" */
#define OS808_ERASE_SECT 200                /* IOCTL_ERASE_SECTOR */
#define OS808_REC_MAX    240

struct os808_rec {
    u32 magic;
    u8  type;      /* 1=boot 2=adc 3=gpio 4=audio 5=heartbeat */
    u8  a, b, c;
    u32 t;         /* ticks */
    u32 v;
};

static u32 os808_log_ptr;
static u16 os808_rec_cnt;
static u32 os808_tick;
static u32 os808_adc_last[15];
static u32 os808_gp_lo;    /* PA0..7, PB0..7, PC0..7, PD0..7 packed bits */
static u32 os808_gp_hi;    /* PA8..15, PB8..15, PC8..15 */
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

static void os808_debug_timer(void *priv)
{
    int i;
    u32 lo = 0, hi = 0;
    u8  st, vol;

    os808_tick++;

    /* all 15 ADC channels of BR25 */
    for (i = 0; i < 15; i++) {
        u32 v = adc_get_value((u32)i);
        u32 d = (v > os808_adc_last[i]) ? (v - os808_adc_last[i]) : (os808_adc_last[i] - v);
        if (d > 8) {
            os808_log_put(2, (u8)i, 0, 0, v);
            os808_adc_last[i] = v;
        }
    }

    /* all GPIOs, read only (no pull changes) */
    for (i = 0; i < 8; i++) {
        if (gpio_read(IO_PORTA_00 + i)) {
            lo |= (1u << i);
        }
        if (gpio_read(IO_PORTB_00 + i)) {
            lo |= (1u << (8 + i));
        }
        if (gpio_read(IO_PORTC_00 + i)) {
            lo |= (1u << (16 + i));
        }
        if (gpio_read(IO_PORTD_00 + i)) {
            lo |= (1u << (24 + i));
        }
    }
    for (i = 8; i < 16; i++) {
        if (gpio_read(IO_PORTA_00 + i)) {
            hi |= (1u << (i - 8));
        }
        if (gpio_read(IO_PORTB_00 + i)) {
            hi |= (1u << (8 + i - 8));
        }
        if (gpio_read(IO_PORTC_00 + i)) {
            hi |= (1u << (16 + i - 8));
        }
    }
    if (lo != os808_gp_lo || hi != os808_gp_hi) {
        os808_log_put(3, (u8)lo, (u8)(lo >> 8), (u8)(lo >> 16), lo | (hi << 28));
        os808_log_put(3, (u8)(lo >> 24), (u8)hi, (u8)(hi >> 8), hi >> 16);
        os808_gp_lo = lo;
        os808_gp_hi = hi;
    }

    st = app_audio_get_state();
    vol = app_var.music_volume;
    if (st != os808_last_state || vol != os808_last_vol) {
        os808_log_put(4, st, vol, ad_get_key_value(), 0);
        os808_last_state = st;
        os808_last_vol = vol;
    }

    if ((os808_tick % 50) == 0) {
        os808_log_put(5, st, vol, ad_get_key_value(), os808_tick);
    }
}

static void os808_debug_init(void)
{
    int i;

    /* OS-808 amp (HAA9808/LTK5128D SD pin): high = quiet, low = playback */
    gpio_set_die(IO_PORTB_05, 1);
    gpio_set_direction(IO_PORTB_05, 0);
    gpio_set_output_value(IO_PORTB_05, 0);

    for (i = 0; i < 15; i++) {
        adc_add_sample_ch((u32)i);
        os808_adc_last[i] = 0;
    }
    os808_gp_lo = 0;
    os808_gp_hi = 0;
    os808_last_state = 0xFF;
    os808_last_vol = 0xFF;

    os808_log_init();
    os808_log_put(1, power_reset_src, (u8)sizeof(struct os808_rec), 0, 0);

    sys_timer_add(NULL, os808_debug_timer, 150);
}

'''

b = P.read_bytes()
start = b.find(b'/* ================= OS-808 v9')
if start <= 0:
    start = b.find(b'/* ================= OS-808 v7')
end = b.find(b'static void board_devices_init(void)')
if start <= 0 or end <= start:
    raise SystemExit('не найден блок диагностики (%d, %d)' % (start, end))

b = b[:start] + NEW + b[end:]
P.write_bytes(b)
print('v9-патч применён: amp=0 (PB5 low) + black box 0x7F000, ADC 15 ch, GPIO PA/PB/PC/PD')
