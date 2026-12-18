"""Патч OS-808 v22: приложение PILINK ожидает 10-бандовый EQ, принудительно
отдаём ему 10-band формат в RCSP-ответах, НЕ трогая внутренний аудио-EQ (20-band).

КОНТЕКСТ (2026-12-17):
  - v21 починил переполнения EQ-буферов: чип стабилен (0 сбросов, лог v21).
  - НО PILINK стал вылетать СРАЗУ при подключении: он рассчитан на 10-бандовый
    EQ (сток показывал «прямой, 10 бандов»), а плата задаёт EQ_SECTION_MAX=20:
      * app_get_eq_info()      -> 22 байта, формат «многосекционный» (num=20)   -> PILINK падает
      * app_get_eq_all_info()  -> 188 байт, num=20                                -> PILINK падает
  - Внутренний аудио-EQ остаётся 20-полосным (EQ_SECTION_MAX трогать нельзя:
    sdk_ld.c:62 резервирует память EQ_SECTION_NUM=EQ_SECTION_MAX+MIC под DSP).

ФИКС (RCSP-слой, только формат ответа):
  - app_get_eq_info():  всегда формат 10-band: mode + gain[10]  = 11 байт
  - app_get_eq_all_info(): всегда формат 10-band: num=10, freq[10], 6*(1+10), custom(1+10) = 98 байт
         (без бита 0x80, custom читается из g_eq_setting_info[i+1])
  - eq_setting_info_deal(): применяет пользовательский custom только к 10 секциям
         (для совместимости с присылаемым PILINK 10-band сетом).

Буферы function.c (eq_info[32], eq_pre_fetch_info[256]) уже вмещают (11/98) - не трогаем.
Порог выбора ветки eq_get_setting_extra_handle = 64 уже корректен (32<=64 -> single, 256>64 -> all).

Файл UTF-8, правим текстом (без байтовых якорей с кириллицей/азиатскими комментариями).

Запуск:  python tools\\patch-v22.py
"""

import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

EQST = SDK / r'apps\soundbox\smartbox\smartbox_setting\smartbox_eq_setting.c'
t = EQST.read_text(encoding='utf-8')

if 'OS808 v22' in t:
    print('smartbox_eq_setting.c: v22 уже применён')
    sys.exit(0)

# ---------- 1. app_get_eq_info: всегда 10-band ----------
old1 = """static u8 app_get_eq_info(u8 *get_eq_info)
{
    u16 i;
    get_eq_info[0] = eq_mode_get_cur();
    u8 data_len = 1;

    if (10 == EQ_SECTION_MAX) {
        // 10段eq : mode + gain[10byte]
        for (i = 0; i < 10; i++) {
            get_eq_info[data_len] = eq_mode_get_gain(get_eq_info[0], i);
            data_len++;
        }
    } else {
        // 多段eq : mode + num + value(freq[2byte] + gain[1byte])
        get_eq_info[1] = EQ_SECTION_MAX;
        data_len++;
        for (i = 0; i < EQ_SECTION_MAX; i++) {
            get_eq_info[data_len] = eq_mode_get_gain(get_eq_info[0], i);
            data_len++;
        }
        get_eq_info[0] |= (1 << 7);
    }
    return data_len;
}"""
new1 = """static u8 app_get_eq_info(u8 *get_eq_info)
{
    u16 i;
    get_eq_info[0] = eq_mode_get_cur();
    u8 data_len = 1;

    /*OS808 v22: always 10-band for PILINK app compatibility*/
    for (i = 0; i < 10; i++) {
        get_eq_info[data_len] = eq_mode_get_gain(get_eq_info[0], i);
        data_len++;
    }
    return data_len;
}"""
if old1 in t:
    t = t.replace(old1, new1, 1)
    print('app_get_eq_info: -> 10-band (11 bytes)')
else:
    raise SystemExit('v22: anchor1 (app_get_eq_info) not found')

# ---------- 2. app_get_eq_all_info: всегда 10-band ----------
old2 = """static u8 app_get_eq_all_info(u8 *get_eq_info)
{
    u16 i;
    u8 mode = EQ_MODE_NORMAL;
    get_eq_info[0] = EQ_SECTION_MAX;
    u8 data_len = 1;
    // get freq
    for (i = 0; i < EQ_SECTION_MAX; i++) {
        u16 eq_freq = (u16)(eq_mode_get_freq(mode, i) & ((u16) - 1));
        eq_freq = ((((u8 *)&eq_freq)[0] << 8)  + ((u8 *)&eq_freq)[1]);
        memcpy(get_eq_info + data_len, &eq_freq, sizeof(eq_freq));
        data_len += 2;
    }
    // get gain
    for (; mode < EQ_MODE_CUSTOM; mode++) {
        get_eq_info[data_len] = mode;
        if (10 != EQ_SECTION_MAX) {
            get_eq_info[data_len] |= (1 << 7);
        }
        data_len++;
        for (i = 0; i < EQ_SECTION_MAX; i++) {
            u8 eq_gain = eq_mode_get_gain(mode, i);
            get_eq_info[data_len] = eq_gain;
            data_len++;
        }
    }
    // get custom
    get_eq_info[data_len] = EQ_MODE_CUSTOM;
    if (10 != EQ_SECTION_MAX) {
        get_eq_info[data_len] |= (1 << 7);
    }
    data_len++;
    for (i = 0; i < EQ_SECTION_MAX; i++) {
        if (10 == EQ_SECTION_MAX) {
            get_eq_info[data_len] = g_eq_setting_info[i + 1];
        } else {
            get_eq_info[data_len] = g_eq_setting_info[i + 2];
        }
        data_len++;
    }

    return data_len;
}"""
new2 = """static u8 app_get_eq_all_info(u8 *get_eq_info)
{
    u16 i;
    u8 mode = EQ_MODE_NORMAL;
    get_eq_info[0] = 10; /*OS808 v22: always 10-band for PILINK*/
    u8 data_len = 1;
    // get freq (10 bands)
    for (i = 0; i < 10; i++) {
        u16 eq_freq = (u16)(eq_mode_get_freq(mode, i) & ((u16) - 1));
        eq_freq = ((((u8 *)&eq_freq)[0] << 8)  + ((u8 *)&eq_freq)[1]);
        memcpy(get_eq_info + data_len, &eq_freq, sizeof(eq_freq));
        data_len += 2;
    }
    // get gain (6 presets, 10 bands)
    for (; mode < EQ_MODE_CUSTOM; mode++) {
        get_eq_info[data_len] = mode;
        data_len++;
        for (i = 0; i < 10; i++) {
            u8 eq_gain = eq_mode_get_gain(mode, i);
            get_eq_info[data_len] = eq_gain;
            data_len++;
        }
    }
    // get custom (10 bands)
    get_eq_info[data_len] = EQ_MODE_CUSTOM;
    data_len++;
    for (i = 0; i < 10; i++) {
        get_eq_info[data_len] = g_eq_setting_info[i + 1];
        data_len++;
    }

    return data_len;
}"""
if old2 in t:
    t = t.replace(old2, new2, 1)
    print('app_get_eq_all_info: -> 10-band (98 bytes)')
else:
    raise SystemExit('v22: anchor2 (app_get_eq_all_info) not found')

# ---------- 3. eq_setting_info_deal: custom применяем к 10 секциям ----------
old3 = """        if (EQ_MODE_CUSTOM == mode) {
            if (status != 0x7F)\t{
                u8 i;
                for (i = 0; i < EQ_SECTION_MAX; i++) {"""
new3 = """        if (EQ_MODE_CUSTOM == mode) {
            if (status != 0x7F)\t{
                u8 i;
                for (i = 0; i < 10; i++) { /*OS808 v22: apply 10 bands (PILINK)*/"""
if old3 in t:
    t = t.replace(old3, new3, 1)
    print('eq_setting_info_deal: custom apply -> 10 sections')
else:
    raise SystemExit('v22: anchor3 (eq_setting_info_deal) not found')

EQST.write_text(t, encoding='utf-8')
print('OK: v22 applied (RCSP EQ fake 10-band, audio EQ unchanged)')
