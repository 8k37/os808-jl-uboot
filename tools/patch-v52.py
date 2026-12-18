# -*- coding: utf-8 -*-
"""OS808 v52: mp3-буфер декодера вне overlay-области.

ПРИЧИНА РЕБУТА ПРИ ПОДКЛЮЧЕНИИ ТЕЛЕФОНА (v51, mp3-тоны):

    .overlay_mp3  VMA = 0x00018CEC          <- та же, что .overlay_aec
      mp3_mem     0x18CF0 .. 0x1CBD4  (16100 б)  <- пул mp3-декодера
    .overlay_aec  VMA = 0x00018CEC
      cvsd-код    0x18CEC .. 0x18FF2  (774 б, копируется из flash по требованию)
      bd_base     0x18FFC .. 0x1A060  (BT stack base)
      acl_tx_pool 0x1A060 .. 0x1B060
      acl_rx_pool 0x1B060 .. 0x1DA60
      profile_*   0x1DAA0 .. 0x1E68C

Все члены OVERLAY делят один и тот же адрес (в этом и смысл overlay: код
подгружается по требованию). Но mp3_mem — не код, его никто не
перезагружает: это рабочий буфер декодера. В итоге mp3-декодер писал
прямо в RAM BT-стека. На старте это незаметно (BT ещё не инициализован,
bt_conn-тон играет), а в момент подключения телефона звучит bt_conn.mp3 ->
затирается живое состояние стека -> щелчок и сброс.

Стоковые тоны были G729 (.wtg), mp3-декодер не работал, поэтому
раньше конфликта не было.

Решение: перенести .mp3_mem/.mp3_ctrl_mem/.mp3pick_* в собственную
секцию .mp3_ram сразу после overlay (перед кучей). Места хватает:
куча 78916 б, буфер занимает 16164 б.

config_mp3_dec_use_malloc тут не поможет: в этой сборке символ
config_mp3_dec_use_malloc вообще не линкуется (lib_media_config.c
не даёт данных, декодер всегда берёт статический пул).

Файлы SDK — CRLF/ASCII, патчим байтово.
Запуск: python tools\\patch-v52.py
"""
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

LD = SDK / r'cpu\br25\sdk_ld.c'
MARK = b'OS808 v52'

OLD_POOL = (b'\t\t\t*(.mp3_mem)\r\n'
            b'\t\t\t*(.mp3_ctrl_mem)\r\n'
            b'\t\t\t*(.mp3pick_mem)\r\n'
            b'\t\t\t*(.mp3pick_ctrl_mem)\r\n')

NEW_POOL = b'\t\t\t/* OS808 v52: mp3 pool moved out of overlay, see .mp3_ram below */\r\n'

ANCHOR = b'\tdata_code_limit_end = .;\r\n'
NEW_SECTION = (b'\r\n'
               b'\t/* OS808 v52: mp3 decoder static RAM. Must NOT live in OVERLAY:\r\n'
               b'\t   .overlay_mp3 shares VMA 0x18CEC with .overlay_aec, where the BT\r\n'
               b'\t   stack keeps bd_base / acl_tx_pool / acl_rx_pool / profile pools.\r\n'
               b'\t   mp3 pool is not reloaded like overlay code, it is a plain work\r\n'
               b'\t   buffer, so it was overwriting live BT RAM (crash on connect). */\r\n'
               b'\t.mp3_ram overlay_end (NOLOAD) :\r\n'
               b'\t{\r\n'
               b'\t\t. = ALIGN(4);\r\n'
               b'\t\t*(.mp3_mem)\r\n'
               b'\t\t*(.mp3_ctrl_mem)\r\n'
               b'\t\t*(.mp3pick_mem)\r\n'
               b'\t\t*(.mp3pick_ctrl_mem)\r\n'
               b'\t} > ram0\r\n'
               b'\t. = ADDR(.mp3_ram) + SIZEOF(.mp3_ram);\r\n'
               b'\r\n')

# уже вставленный блок (первая версия патча без явного адреса) -> исправленный
BAD_OPEN = b'\t.mp3_ram (NOLOAD) :\r\n'
GOOD_OPEN = b'\t.mp3_ram overlay_end (NOLOAD) :\r\n'
BAD_TAIL = b'\t} > ram0\r\n\r\n\tdata_code_limit_end = .;\r\n'
GOOD_TAIL = (b'\t} > ram0\r\n'
             b'\t. = ADDR(.mp3_ram) + SIZEOF(.mp3_ram);\r\n'
             b'\r\n\tdata_code_limit_end = .;\r\n')


def main():
    d = LD.read_bytes()
    if MARK in d:
        # уже пропатчен: чиним вариант без явного адреса секции
        if BAD_OPEN in d:
            if d.count(BAD_OPEN) != 1:
                raise SystemExit('BAD_OPEN: multiple hits')
            d = d.replace(BAD_OPEN, GOOD_OPEN, 1)
        if BAD_TAIL in d:
            if d.count(BAD_TAIL) != 1:
                raise SystemExit('BAD_TAIL: multiple hits')
            d = d.replace(BAD_TAIL, GOOD_TAIL, 1)
        LD.write_bytes(d)
        print('sdk_ld.c: патч v52 уже есть, адрес .mp3_ram приведён к overlay_end')
        return
    n = d.count(OLD_POOL)
    if n != 1:
        raise SystemExit('OLD_POOL: expected 1 occurrence, got %d' % n)
    d = d.replace(OLD_POOL, NEW_POOL, 1)

    n = d.count(ANCHOR)
    if n != 1:
        raise SystemExit('ANCHOR: expected 1 occurrence, got %d' % n)
    d = d.replace(ANCHOR, NEW_SECTION + ANCHOR, 1)

    LD.write_bytes(d)
    print('sdk_ld.c: .mp3_mem/.mp3_ctrl_mem/.mp3pick_* -> new .mp3_ram section')
    print('OK')


main()