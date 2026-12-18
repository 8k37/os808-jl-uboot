#!/usr/bin/env python3
"""
decrypt-dump.py - расшифровка стокового дампа JieLi BR25 (OS-808) и разбор его карты.

Что делает:
  1. читает сырой дамп (как его отдаёт tools/stock-dump.py);
  2. расшифровывает keystream-ом от chip key ТОЛЬКО 0x2000..0x69000
     (0x0000-0x1FFF - открытый текст, 0x69000-0x80000 - VM/BTIF, тоже открытый);
  3. проверяет расшифровку по CRC заголовков таблицы размещения;
  4. печатает карту, VID/PID/MAC, таблицу имён cfg_tool.bin;
  5. пишет <dump>.dec.bin и его SHA256.

Разбор cfg_tool.bin (формат из ac696n-kit/README.md):
  u32 total_len (file-4)
  затем записи: u8 crc | u24 hdr (id=биты 0-11, len=биты 12-23) | data[len]
  crc = младший байт crc16(data)
  Записи: 606 кнопки (10 x KEY_OP), 524 аудио, 535 заряд, 536 низкое
  напряжение, 605 LED/тон, 101 имена, 102 MAC, 601 RF, 604 AEC, 537 MIC,
  602 TWS-код, 603 автоотключение, 607 LRC.

Дополнительно (ничего не пишется в чип, только собирается *.patched.bin):
  --name NEW                 новое BT-имя (1..32 ASCII, запись 101)
  --set-key N s,l,h,u,d,t    заменить кнопку N (0..9) в записи 606;
                             значения - коды действий (0..255, 255 = нет)
  --set-id ID=HEX            заменить данные записи ID (длина должна совпасть)
  --unset-key N              очистить кнопку N (все байты 0xFF)

Проверено на:
  dumps/stock-br25-os808_20261216_083623.bin
  SHA256 8E022D4C2A2C138EE1CD5B0DEED6CB7DF96ADADD5015995EDD0E056CD3E31332

Формат заголовка 32 байта:
  <u16 hcrc><u16 dcrc><u32 off><u32 size><u8 attr><u8 res><u16 idx><char name[16]>
  hcrc = crc16(следующие 30 байт заголовка)
  dcrc = crc16(содержимое области)
  flash code-областей = off + 0x2000 ; VM/BTIF лежат по off напрямую

Запуск:
  python tools\\decrypt-dump.py dumps\\<file>.bin [--name OS-809]
"""

import sys
import os
import struct
import hashlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'fw-build', 'ac696n-kit', 'tools'))
from jlimg import crc16          # тот же полином, что jl_crc16 в jltech.crc

CHIP_KEY = 0x3496          # key_of_image(dump) -> 0x3496, для BR25/OS-808
CRYPT_BASE = 0x2000        # фаза потока обнуляется на 0x2000 (проверено по CRC)
CRYPT_END = 0x69000        # дальше VM/BTIF - открытый текст
FLASH_SIZE = 0x80000       # 512 KB, flash id 0xCD6013

HDR0 = 0x2000              # таблица заголовков
HDR_MAX = 16

CFG_FLASH = 0x55858        # cfg_tool.bin во flash (off 0x53858 + 0x2000)
CFG_LEN = 0x390
NAME_REC0 = CFG_FLASH + 0x82    # [u8 флаг]
NAME_OFF0 = CFG_FLASH + 0x83    # первый байт активного имени
NAME_STRIDE = 0x21              # 33 = 1 флаг + 32 имя
NAME_SLOT = 32


def keystream_xor(buf, phase, key):
    """XOR keystream-ом. phase - байтовое смещение от точки обнуления фазы (0x2000)."""
    n = len(buf)
    for j in range(0, n, 32):
        k = (key ^ (((phase + j) & 0xFFFFFFFF) >> 2)) & 0xFFFF
        for i in range(min(32, n - j)):
            buf[j + i] ^= k & 0xFF
            k = ((k << 1) ^ (0x1021 if k & 0x8000 else 0)) & 0xFFFF


def decrypt_flash(raw):
    """0..0x2000 как есть, 0x2000..0x69000 xor, хвост как есть."""
    out = bytearray(raw)
    end = min(CRYPT_END, len(out))
    if end > CRYPT_BASE:
        seg = bytearray(out[CRYPT_BASE:end])
        keystream_xor(seg, 0, CHIP_KEY)
        out[CRYPT_BASE:end] = seg
    return out


def encrypt_flash(dec):
    """Обратная операция (XOR симметричен). Реализуем отдельно ради ясности."""
    return decrypt_flash(dec)


def hdr(dec, p):
    hc, dc, off, size, attr, res, idx = struct.unpack_from('<HHIIBBH', dec, p)
    name = dec[p + 0x10:p + 0x20].split(b'\x00')[0].decode('latin1', 'replace')
    return dict(p=p, hcrc=hc, dcrc=dc, off=off, size=size, attr=attr,
                res=res, idx=idx, name=name,
                hcrc_ok=(crc16(dec[p + 2:p + 32]) == hc))


def find_hdr0(raw):
    """Найти таблицу заголовков: перебор ключа по crc16 первого заголовка."""
    for base in (0x2000, 0x1000):
        for key in range(0x10000):
            b = bytearray(raw[base:base + 32])
            if len(b) < 32:
                continue
            keystream_xor(b, 0, key)
            if struct.unpack_from('<H', b, 0)[0] == crc16(b[2:32]):
                if b[0x10:0x1D] == b'app_area_head'[:13]:
                    return base, key
    return None, None


def flash_off_of(h, dec):
    """Адрес содержимого области во flash и признак 'crc считается'."""
    name = h['name']
    if name in ('app.bin', 'cfg_tool.bin'):
        return h['off'] + CRYPT_BASE, True
    if name in ('VM', 'PRCT', 'BTIF'):
        return h['off'], False
    return None, False


def print_map(dec):
    print('=== таблица размещения @0x%04X ===' % HDR0)
    print('заголовок: <u16 hcrc><u16 dcrc><u32 off><u32 size><u8 attr><u8 res><u16 idx><16 name>')
    print()
    print('%-14s %-10s %-10s %-9s %-10s %-11s %s' % (
        'имя', 'off', 'size', 'flash', 'attr/res', 'dcrc', 'статус'))
    hs = []
    p = HDR0
    for _ in range(HDR_MAX):
        h = hdr(dec, p)
        if not h['hcrc_ok']:
            break
        hs.append(h)
        fo, counted = flash_off_of(h, dec)
        if fo is None:
            fstr, status, dgot = '-', 'спец-запись', '-'
        elif fo + h['size'] > len(dec):
            fstr, status, dgot = '0x%06X' % fo, 'вне образа', '-'
        else:
            dgot = crc16(dec[fo:fo + h['size']])
            fstr = '0x%06X' % fo
            if not counted:
                status = 'dcrc не считается'
            elif dgot == h['dcrc']:
                status = 'dcrc OK'
            else:
                status = 'DCRC MISMATCH'
        print('%-14s 0x%06X   0x%06X    %-9s 0x%02X/0x%02X   %04X %s  %s' % (
            h['name'], h['off'], h['size'], fstr, h['attr'], h['res'],
            h['dcrc'], ('(=0x%04X)' % dgot) if isinstance(dgot, int) else '', status))
        p += 0x20
    print()
    return hs


def check(dec, hs):
    """Проверить все dcrc, которые загрузчик реально проверяет."""
    print('=== проверка целостности (как её видит загрузчик) ===')
    ok_all = True
    for h in hs:
        fo, counted = flash_off_of(h, dec)
        if fo is None or not counted or fo + h['size'] > len(dec):
            continue
        got = crc16(dec[fo:fo + h['size']])
        ok = got == h['dcrc']
        ok_all = ok_all and ok
        print('  %-13s flash 0x%06X..0x%06X  crc16=0x%04X  dcrc=0x%04X  %s' % (
            h['name'], fo, fo + h['size'], got, h['dcrc'], 'OK' if ok else 'FAIL'))
    # app_area_head: dcrc покрывает 0x2020 .. HDR0+size
    area = next((h for h in hs if h['name'] == 'app_area_head'), None)
    if area:
        end = HDR0 + area['size']
        got = crc16(dec[HDR0 + 0x20:end])
        ok = got == area['dcrc']
        ok_all = ok_all and ok
        print('  %-13s flash 0x%06X..0x%06X  crc16=0x%04X  dcrc=0x%04X  %s' % (
            'app_area_head', HDR0 + 0x20, end, got, area['dcrc'], 'OK' if ok else 'FAIL'))
    print('  итог: %s' % ('всё сходится' if ok_all else 'ЕСТЬ РАСХОЖДЕНИЯ'))
    print()
    return ok_all


def print_identity(raw):
    print('=== идентификация ===')
    print('0x0000..0x0FFF : %s' % (
        'пусто (0xFF)' if all(b == 0xFF for b in raw[0:0x1000]) else 'не пусто'))
    print('0x1000..0x101F : %s' % ' '.join('%02x' % b for b in raw[0x1000:0x1020]))
    print('  magic @0x1000 : 0x%08X  (vendor-блок, НЕ заголовок области)' %
          struct.unpack_from('<I', raw, 0x1000)[0])
    print('  VID  @0x1004  : %r' % raw[0x1004:0x1008].split(b'\x00')[0])
    print('  PID  @0x1010  : %r' % raw[0x1010:0x1020].rstrip(b'\xff\x00'))
    print('0x1020..0x1F6B : высокоэнтропийные данные (не расшифровываются потоком 0x2000)')
    print('0x1F6C..0x1FBF : теги открытым текстом: %r' % raw[0x1F6C:0x1FC0])
    mac = raw[0x7E000:0x7E00A]
    print('BTIF @0x7E000  : %s' % ' '.join('%02x' % b for b in mac))
    if mac[:4] == bytes.fromhex('77666000'):
        print('  BT MAC       : %s  (LE, %s)' % (
            ' '.join('%02x' % b for b in mac[4:10]),
            ':'.join('%02x' % b for b in reversed(mac[4:10]))))
    print('VM   @0x69000  : %s (сигнатура)' % ' '.join('%02x' % b for b in raw[0x69000:0x69004]))
    print()


CFG_ID_NAMES = {
    101: 'CFG_BT_NAME  (20 x [флаг+32])',
    102: 'CFG_BT_MAC_ADDR',
    103: 'CFG_BLE_NAME',
    104: 'CFG_BLE_MAC_ADDR',
    524: 'CFG_AUDIO_ID  (sw,max,default,tone)',
    535: 'CFG_CHARGE_ID (sw,poweron,full_v,full_c,charge_c)',
    536: 'CFG_LOWPOWER_V_ID (warning u16, poweroff u16)',
    537: 'CFG_MIC_TYPE_ID (type,pull_up,ldo)',
    601: 'CFG_BT_RF_POWER_ID',
    602: 'CFG_TWS_PAIR_CODE_ID (u16)',
    603: 'CFG_AUTO_OFF_TIME_ID (мин)',
    604: 'CFG_AEC_ID',
    605: 'CFG_UI_TONE_STATUS_ID (sw + 14 LED + 14 тон)',
    606: 'CFG_KEY_MSG_ID (10 x KEY_OP)',
    607: 'CFG_LRC_ID',
    615: 'CFG_BLE_RF_POWER_ID',
    1023: 'версия (0x3FF)',
}

KEY_FIELDS = ('short', 'long', 'hold', 'up', 'double', 'triple')
STATUS_FIELDS = ('charge_start', 'charge_full', 'power_on', 'power_off', 'lowpower',
                 'max_vol', 'phone_in', 'phone_out', 'phone_activ', 'bt_init_ok',
                 'bt_connect_ok', 'bt_disconnect', 'tws_connect_ok', 'tws_disconnect')


def cfg_parse(blk):
    """Разобрать cfg_tool.bin. Возвращает (entries, total, msgs)."""
    msgs = []
    if len(blk) < 8:
        return [], 0, ['файл короче 8 байт']
    total = struct.unpack_from('<I', blk, 0)[0]
    if total != len(blk) - 4:
        msgs.append('u32 в начале %d != размер-4 %d' % (total, len(blk) - 4))
    ent = []
    off = 4
    while off + 4 <= len(blk):
        crc = blk[off]
        h = blk[off + 1] | (blk[off + 2] << 8) | (blk[off + 3] << 16)
        iid, ln = h & 0xFFF, h >> 12
        data = bytes(blk[off + 4:off + 4 + ln])
        if len(data) != ln:
            msgs.append('обрыв записи на +0x%X (id=0x%X len=%d)' % (off, iid, ln))
            break
        got = crc16(data) & 0xFF
        if got != crc:
            msgs.append('crc записи id=0x%X: %02X != %02X' % (iid, crc, got))
        ent.append(dict(off=off, crc=crc, id=iid, len=ln, data=data))
        off += 4 + ln
    if off != len(blk):
        msgs.append('разобрано до +0x%X, а файл 0x%X' % (off, len(blk)))
    return ent, total, msgs


def cfg_build(entries):
    """Собрать cfg_tool.bin обратно (crc каждой записи пересчитывается)."""
    out = bytearray()
    for e in entries:
        h = (e['id'] & 0xFFF) | ((len(e['data']) & 0xFFF) << 12)
        out += bytes([crc16(e['data']) & 0xFF, h & 0xFF, (h >> 8) & 0xFF, (h >> 16) & 0xFF])
        out += e['data']
    return struct.pack('<I', len(out)) + bytes(out)


def cfg_print_entry(e):
    d = e['data']
    print('  +0x%03X  id=0x%03X (%3d)  len=%3d  crc=%02X  %s' % (
        e['off'], e['id'], e['id'], len(d), e['crc'], CFG_ID_NAMES.get(e['id'], '')))
    if e['id'] == 101:
        for r in range(0, min(660, len(d)), 33):
            flag = d[r]
            nm = d[r + 1:r + 33].split(b'\x00')[0].decode('latin1', 'replace')
            if nm:
                print('        [%2d] флаг=%02X %r%s' % (
                    r // 33, flag, nm, '   <== активное' if flag == 1 else ''))
        return
    if e['id'] == 606:
        for r in range(0, len(d) - 5, 6):
            row = d[r:r + 6]
            if all(b == 0xFF for b in row):
                continue
            print('        КНОПКА[%d]: %s' % (r // 6,
                  ' '.join('%s=%d' % (KEY_FIELDS[i], row[i]) for i in range(6))))
        return
    if e['id'] == 524 and len(d) == 4:
        print('        sw=%d  max_vol=%d  default_vol=%d  tone_vol=%d' % tuple(d))
        return
    if e['id'] == 535 and len(d) == 5:
        print('        sw=%d poweron_en=%d full_v=%d full_c=%d charge_c=%d' % tuple(d))
        return
    if e['id'] == 536 and len(d) == 4:
        w, p = struct.unpack('<HH', d)
        print('        warning=%d  poweroff=%d' % (w, p))
        return
    if e['id'] == 537 and len(d) == 3:
        print('        type=%d  pull_up=%d  ldo_lev=%d' % tuple(d))
        return
    if e['id'] == 605 and len(d) == 29:
        print('        sw=%d' % d[0])
        print('        LED : %s' % ' '.join('%s=%d' % (STATUS_FIELDS[i], d[1 + i]) for i in range(14)))
        print('        ТОН : %s' % ' '.join('%s=%d' % (STATUS_FIELDS[i], d[15 + i]) for i in range(14)))
        return
    if e['id'] == 607 and len(d) == 9:
        v = struct.unpack('<4HB', d)
        print('        lrc_ws_inc=%d lrc_ws_init=%d btosc_ws_inc=%d btosc_ws_init=%d mode=%d' % v)
        return
    if e['id'] == 1023:
        print('        %r' % d.split(b'\x00')[0])
        return
    if len(d) <= 24:
        print('        %s' % ' '.join('%02X' % b for b in d))


def print_cfg(dec):
    print('=== cfg_tool.bin @flash 0x%X (len 0x%X) ===' % (CFG_FLASH, CFG_LEN))
    blk = dec[CFG_FLASH:CFG_FLASH + CFG_LEN]
    ent, total, msgs = cfg_parse(blk)
    print('u32 size=%d (0x%X), записей: %d' % (total, total, len(ent)))
    for m in msgs:
        print('  ! ' + m)
    for e in ent:
        cfg_print_entry(e)
    print()
    return ent


def patch_cfg(raw, fn, what='cfg_tool.bin изменён'):
    """Применить fn(entries) к cfg_tool.bin и собрать проверенный образ.

    Длина файла обязана сохраниться (иначе сдвинутся адреса остальных
    областей). Возвращает (bytes, ok, msgs).
    """
    msgs = []
    dec = decrypt_flash(raw)
    blk = dec[CFG_FLASH:CFG_FLASH + CFG_LEN]
    ent, _, perr = cfg_parse(blk)
    if perr:
        return None, False, perr + ['cfg_tool.bin не разобран - правка отменена']
    new = fn(ent)
    if new is None:
        return None, False, ['правка не задана']
    what = getattr(fn, 'msg', what)
    nblk = cfg_build(ent)
    if len(nblk) != len(blk):
        return None, False, ['новая длина cfg_tool.bin %d != %d' % (len(nblk), len(blk))]
    dec[CFG_FLASH:CFG_FLASH + CFG_LEN] = nblk
    msgs.append(what)

    cfg_h = [h for h in (hdr(dec, HDR0 + 0x20 * i) for i in range(HDR_MAX))
             if h['name'] == 'cfg_tool.bin' and h['hcrc_ok']]
    if not cfg_h:
        return None, False, msgs + ['не найден заголовок cfg_tool.bin']
    cp = cfg_h[0]['p']
    struct.pack_into('<H', dec, cp + 2, crc16(dec[CFG_FLASH:CFG_FLASH + CFG_LEN]))
    struct.pack_into('<H', dec, cp, crc16(dec[cp + 2:cp + 32]))

    area = hdr(dec, HDR0)
    end = HDR0 + area['size']
    struct.pack_into('<H', dec, HDR0 + 2, crc16(dec[HDR0 + 0x20:end]))
    struct.pack_into('<H', dec, HDR0, crc16(dec[HDR0 + 2:HDR0 + 0x20]))
    msgs.append('пересчитаны CRC: записи cfg, cfg dcrc/hcrc, app_area_head dcrc/hcrc')

    enc = encrypt_flash(dec)

    v = decrypt_flash(enc)
    p = HDR0
    for _ in range(HDR_MAX):
        h = hdr(v, p)
        if not h['hcrc_ok']:
            break
        if h['name'] == 'app.bin':
            if crc16(v[h['off'] + CRYPT_BASE:h['off'] + CRYPT_BASE + h['size']]) != h['dcrc']:
                return None, False, msgs + ['FAIL: dcrc app.bin']
        if h['name'] == 'cfg_tool.bin':
            if crc16(v[CFG_FLASH:CFG_FLASH + CFG_LEN]) != h['dcrc']:
                return None, False, msgs + ['FAIL: dcrc cfg_tool.bin']
        p += 0x20
    a = hdr(v, HDR0)
    if crc16(v[HDR0 + 0x20:HDR0 + a['size']]) != a['dcrc']:
        return None, False, msgs + ['FAIL: dcrc app_area_head']
    ent2, _, err2 = cfg_parse(v[CFG_FLASH:CFG_FLASH + CFG_LEN])
    if err2:
        return None, False, msgs + err2 + ['FAIL: cfg_tool.bin после сборки не читается']

    diff = [i for i in range(len(raw)) if enc[i] != raw[i]]
    grp, s, pr = [], diff[0], diff[0]
    for i in diff[1:]:
        if i != pr + 1:
            grp.append((s, pr))
            s = i
        pr = i
    grp.append((s, pr))
    msgs.append('байт отличается от дампа: %d %s' % (
        len(diff), ['0x%X-0x%X' % g for g in grp]))
    return bytes(enc), True, msgs


def patch_name(raw, newname):
    if not (1 <= len(newname) <= NAME_SLOT):
        return None, False, ['имя должно быть 1..%d байт' % NAME_SLOT]
    try:
        nb = newname.encode('ascii')
    except UnicodeEncodeError:
        return None, False, ['имя должно быть ASCII']

    def fn(ent):
        e = next((e for e in ent if e['id'] == 101), None)
        if e is None:
            return None
        d = bytearray(e['data'])
        old = d[1:33].split(b'\x00')[0].decode('latin1')
        d[1:33] = nb + b'\x00' * (NAME_SLOT - len(nb))
        e['data'] = bytes(d)
        fn.msg = 'имя %r -> %r (запись 101, +0x%X)' % (old, newname, e['off'] + 5)
        return e

    res = patch_cfg(raw, fn)
    return res


def patch_key(raw, idx, values):
    if not (0 <= idx < 10):
        return None, False, ['номер кнопки 0..9']
    if len(values) != 6 or any(not (0 <= v <= 255) for v in values):
        return None, False, ['нужно 6 значений 0..255']

    def fn(ent):
        e = next((e for e in ent if e['id'] == 606), None)
        if e is None:
            return None
        d = bytearray(e['data'])
        if len(d) < (idx + 1) * 6:
            return None
        d[idx * 6:(idx + 1) * 6] = bytes(values)
        e['data'] = bytes(d)
        fn.msg = 'кнопка[%d] = %s (запись 606, +0x%X)' % (idx, values, e['off'] + 5 + idx * 6)
        return e

    return patch_cfg(raw, fn)


def patch_id(raw, iid, data):
    def fn(ent):
        e = next((e for e in ent if e['id'] == iid), None)
        if e is None:
            fn.msg = 'в cfg_tool.bin нет записи 0x%03X' % iid
            return None
        if len(data) != len(e['data']):
            fn.msg = 'длина записи 0x%03X = %d, передано %d' % (iid, len(e['data']), len(data))
            return None
        fn.msg = 'запись 0x%03X: %s -> %s' % (iid, e['data'].hex(' '), data.hex(' '))
        e['data'] = data
        return e

    if not (0 <= iid < 0x1000):
        return None, False, ['ID должен быть 0..0xFFF']
    return patch_cfg(raw, fn)


def main():
    args = [a for a in sys.argv[1:]]
    if not args:
        print(__doc__)
        return 1

    newname = None
    keyedit = None
    idedit = None
    todo = None

    if '--name' in args:
        i = args.index('--name')
        newname = args[i + 1]
        todo = 'name'
        del args[i:i + 2]
    if '--set-key' in args:
        i = args.index('--set-key')
        idx = int(args[i + 1])
        vals = [int(x, 0) for x in args[i + 2].split(',')]
        keyedit = (idx, vals)
        todo = 'key'
        del args[i:i + 3]
    if '--unset-key' in args:
        i = args.index('--unset-key')
        keyedit = (int(args[i + 1]), [0xFF] * 6)
        todo = 'key'
        del args[i:i + 2]
    if '--set-id' in args:
        i = args.index('--set-id')
        k, v = args[i + 1].split('=', 1)
        idedit = (int(k, 0), bytes.fromhex(v))
        todo = 'id'
        del args[i:i + 2]

    path = args[0]

    raw = open(path, 'rb').read()
    print('файл    : %s' % path)
    print('размер  : %d (0x%X)' % (len(raw), len(raw)))
    print('SHA256  : %s' % hashlib.sha256(raw).hexdigest().upper())
    if len(raw) != FLASH_SIZE:
        print('ВНИМАНИЕ: ожидался 0x%X байт' % FLASH_SIZE)
    print()

    dec = decrypt_flash(raw)

    # --- поиск ключа и базы таблицы (для контроля) ---
    base, key = find_hdr0(raw)
    print('=== параметры образа ===')
    print('  база таблицы заголовков : 0x%04X' % (base or 0))
    print('  chip key (найден)       : 0x%04X' % (key or 0))
    print('  chip key (ожидается)    : 0x%04X' % CHIP_KEY)
    print('  расшифрован диапазон    : 0x%05X..0x%05X' % (CRYPT_BASE, CRYPT_END))
    print()

    hs = print_map(dec)
    ok = check(dec, hs)
    print_identity(raw)
    print_cfg(dec)

    out = os.path.splitext(path)[0] + '.dec.bin'
    open(out, 'wb').write(bytes(dec))
    print('расшифрованный образ   : %s' % out)
    print('SHA256 dec             : %s' % hashlib.sha256(bytes(dec)).hexdigest().upper())
    print()

    if todo:
        print('=== правка ===')
        if todo == 'name':
            patched, pok, msgs = patch_name(raw, newname)
        elif todo == 'key':
            patched, pok, msgs = patch_key(raw, keyedit[0], keyedit[1])
        else:
            patched, pok, msgs = patch_id(raw, idedit[0], idedit[1])
        for m in msgs:
            print('  ' + m)
        if not pok:
            print('  ПАТЧ НЕ СОБРАН, ничего не записано.')
            return 3
        pout = os.path.splitext(path)[0] + '.patched.bin'
        open(pout, 'wb').write(patched)
        print('  образ собран и проверен: %s' % pout)
        print('  SHA256 patched         : %s' % hashlib.sha256(patched).hexdigest().upper())
        print('  В чип ничего не записано - запись только вручную, после бэкапа.')
        print()
        # печатаем cfg из собранного образа: что реально записалось
        print('=== cfg_tool.bin в собранном образе ===')
        print_cfg(decrypt_flash(patched))

    print('итог: %s' % ('образ разобран, расшифровка верна' if ok else 'ПРОВЕРЬТЕ РАСХОЖДЕНИЯ'))
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
