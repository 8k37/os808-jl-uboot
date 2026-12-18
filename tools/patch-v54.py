# -*- coding: utf-8 -*-
"""OS808 v54: выключить чёрный ящик (не изнашивать flash).

`os808_log_put()` писал каждое событие 16-байтной записью прямо во flash
(сектор 0x7F000) через norflash_write, а по заполнении стирал сектор.
Диагностика закончена — оставляем код, но выключаем запись флагом
OS808_LOG_ON = 0 (включается обратно одной строкой).

Заодно `os808_log_init()` больше не читает и не стирает сектор лога.

Файл: apps/soundbox/board/br25/board_ac696x_btbox/board_ac696x_btbox.c
Запуск: python tools\\patch-v54.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

SRC = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
MARK = 'OS808_LOG_ON'

P1_OLD = '''#define OS808_REC_MAX    240
'''
P1_NEW = '''#define OS808_REC_MAX    240
#define OS808_LOG_ON     0      /*OS808 v54: чёрный ящик выключен - flash не трогаем*/
'''

P2_OLD = '''static void os808_log_put(u8 type, u8 a, u8 b, u8 c, u32 v)
{
    struct os808_rec r;

    if (!os808_log_ptr) {   /*OS808 v48: log not initialised yet - never write to 0*/
        return;
    }
'''
P2_NEW = '''static void os808_log_put(u8 type, u8 a, u8 b, u8 c, u32 v)
{
#if !OS808_LOG_ON
    /*OS808 v54: чёрный ящик выключен. Раньше каждое событие - это
      norflash_write 16 байт в сектор 0x7F000 (+ стирание сектора, когда
      он заполнялся), т.е. лишний износ flash. Для отладки поставить
      OS808_LOG_ON = 1 и пересобрать.*/
    (void)type;
    (void)a;
    (void)b;
    (void)c;
    (void)v;
#else
    struct os808_rec r;

    if (!os808_log_ptr) {   /*OS808 v48: log not initialised yet - never write to 0*/
        return;
    }
'''

P2_TAIL_OLD = '''    norflash_write(NULL, &r, sizeof(r), os808_log_ptr);
    os808_log_ptr += sizeof(r);
    os808_rec_cnt++;
}
'''
P2_TAIL_NEW = '''    norflash_write(NULL, &r, sizeof(r), os808_log_ptr);
    os808_log_ptr += sizeof(r);
    os808_rec_cnt++;
#endif
}
'''

P3_OLD = '''static void os808_log_init(void)
{
    u32 m = 0;
'''
P3_NEW = '''static void os808_log_init(void)
{
#if !OS808_LOG_ON
    /*OS808 v54: сектор лога не читаем и не стираем*/
    return;
#else
    u32 m = 0;
'''

P3_TAIL_OLD = '''        os808_log_ptr += sizeof(struct os808_rec);
    }
}
'''
P3_TAIL_NEW = '''        os808_log_ptr += sizeof(struct os808_rec);
    }
#endif
}
'''


def with_eol(text, eol):
    return text.replace('\n', eol)


def main():
    raw = SRC.open('rb').read().decode('utf-8')
    if MARK in raw:
        print('board .c: уже пропатчен (v54)')
        return
    eol = '\r\n' if '\r\n' in raw else '\n'
    t = raw.replace('\r\n', '\n')

    pairs = [
        ('OS808_REC_MAX', P1_OLD, P1_NEW),
        ('os808_log_put', P2_OLD, P2_NEW),
        ('log_put tail', P2_TAIL_OLD, P2_TAIL_NEW),
        ('os808_log_init', P3_OLD, P3_NEW),
        ('log_init tail', P3_TAIL_OLD, P3_TAIL_NEW),
    ]
    for name, old, new in pairs:
        n = t.count(old)
        if n != 1:
            raise SystemExit('%s: ожидалось 1 вхождение, найдено %d' % (name, n))
        t = t.replace(old, new, 1)

    SRC.write_bytes(t.replace('\n', eol).encode('utf-8'))
    print('board .c: OS808_LOG_ON = 0 (log_put / log_init выключены), EOL=%r' % eol)
    print('OK')


main()