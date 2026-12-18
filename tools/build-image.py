#!/usr/bin/env python3
"""
build-image.py - сборка raw-образа flash 512 КБ для OS-808 (JieLi BR25, key 0x3496)
из новой прошивки AC696N_V160 (app.bin + ресурсы V160) и стокового дампа-шаблона.

Что берётся откуда:
  стоковый дамп (эталон, 524288 байт):
    0x01000..0x01FFF  vendor-блок (flash head / uboot, настройки платы, RESET=PA02_08_0)
    0x68FE0..0x69000  runtime-запись (32 байта, открытый текст)
    0x7E000..0x7F000  BTIF (BT MAC, открытый текст)
  новая сборка SDK:
    build/app.bin      программа (линкуется на 0x1E00100 -> off 0x100 от HDR0=0x2000)
    build/cfg_tool_os808.bin  пропатченный cfg_tool.bin (889 байт, имена OS-808)
  ресурсы V160 (расшифрованные блоки standard/jl_isd.bin, ключ 0xFFFF, фаза 0x1000):
    tone (0x8520), cfg_tool.bin (заголовок 0x399, данные подменяются),
    eq_cfg_hw.bin (0x49D)

Раскладка нового образа (HDR0 = 0x2000, как в стоке / SDK V160 с EOFFSET=1):
  0x00000..0x00FFF  FF
  0x01000..0x01FFF  vendor-блок из стока (не шифруется)
  0x02000..0x0209F  таблица заголовков (5 шт): app_area_head, app.bin, VM, PRCT, BTIF
  0x020A0..0x020FF  FF (зазор до app.bin off=0x100)
  0x02100..         app.bin (len из build/app.bin)
  ...               ресурсы: tone + cfg_tool.bin + eq_cfg_hw.bin (JLFS-блоки)
  ...               FF-зазор
  0x68FE0..0x69000  runtime-запись из стока (не шифруется)
  0x69000..0x7E000  VM (по умолчанию заливается FF - чистое состояние; --keep-vm - из стока)
  0x7E000..0x7F000  BTIF из стока (BT MAC)
  0x7F000..0x7FFFF  FF

Шифруется потоком от chip key 0x3496 только 0x2000..res_end (фаза 0 на 0x2000),
как в стоке и как делает make_custom_fw.py. Хвост после res_end - открытый текст.

Запуск (python из .venv репозитория):
  python tools\\build-image.py
  python tools\\build-image.py --keep-vm --out release\\test.bin

Скрипт ничего не пишет в чип. Он собирает файл и сам проверяет его (все hcrc/dcrc,
повторная расшифровка, побайтовая сверка областей), только потом сохраняет.
"""

import argparse
import hashlib
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent                 # os808-jl-uboot\tools
ROOT = HERE.parent                                     # os808-jl-uboot
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / 'fw-build' / 'ac696n-kit' / 'tools'))
from jlimg import crc16                                # noqa: E402
from os808_common import SDK                           # noqa: E402

FLASH_SIZE = 0x80000
HDR0 = 0x2000
VENDOR_START, VENDOR_END = 0x1000, 0x2000
RUNTIME_START, RUNTIME_END = 0x68FE0, 0x69000
VM_OFF, VM_SIZE = 0x69000, 0x15000
BTIF_OFF, BTIF_SIZE = 0x7E000, 0x1000
PRCT_OFF = 0x1000
PRCT_SIZE = VM_OFF - PRCT_OFF
CHIP_KEY = 0x3496
CRYPT_BASE = 0x2000
V160_KEY = 0xFFFF
V160_HDR0 = 0x1000
APP_OFF = 0x100                                        # .text слинкован на 0x1E00100

STOCK_SHA256 = '8E022D4C2A2C138EE1CD5B0DEED6CB7DF96ADADD5015995EDD0E056CD3E31332'

DEFAULT_STOCK = ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.bin'
DEFAULT_APP = ROOT / 'build' / 'app.bin'
DEFAULT_CFG = ROOT / 'build' / 'cfg_tool_os808.bin'
DEFAULT_V160 = SDK / 'cpu' / 'br25' / \
    'tools' / 'soundbox' / 'standard' / 'jl_isd.bin'
DEFAULT_OUT = ROOT / 'release' / 'os808-v160-rcsp.bin'


def ks_xor(buf, start, end, key, base):
    """XOR потоком keystream'а JieLi: блоки по 32 байта, фаза 0 на адресе base."""
    for a in range(start, end, 32):
        k = (key ^ (((a - base) & 0xFFFFFFFF) >> 2)) & 0xFFFF
        for i in range(a, min(end, a + 32)):
            buf[i] ^= k & 0xFF
            k = ((k << 1) ^ (0x1021 if k & 0x8000 else 0)) & 0xFFFF


def hdr(d, p):
    hc, dc, off, size, attr, res, idx = struct.unpack_from('<HHIIBBH', d, p)
    name = bytes(d[p + 16:p + 32]).split(b'\x00')[0].decode('latin1', 'replace')
    return dict(p=p, hcrc=hc, dcrc=dc, off=off, size=size, attr=attr,
                res=res, idx=idx, name=name,
                hcrc_ok=(crc16(bytes(d[p + 2:p + 32])) == hc))


def fix_hcrc(h):
    """Пересчитать hcrc 32-байтного заголовка h (bytearray)."""
    struct.pack_into('<H', h, 0, crc16(bytes(h[2:32])))


def make_hdr(template, off=None, size=None, dcrc=None, attr=None, res=None, idx=None):
    h = bytearray(template)
    if off is not None:
        struct.pack_into('<I', h, 4, off)
    if size is not None:
        struct.pack_into('<I', h, 8, size)
    if attr is not None:
        h[12] = attr
    if res is not None:
        h[13] = res
    if idx is not None:
        struct.pack_into('<H', h, 14, idx)
    if dcrc is not None:
        struct.pack_into('<H', h, 2, dcrc)
    fix_hcrc(h)
    return bytes(h)


def cfg_check(blk, what):
    """Проверить формат cfg_tool.bin (u32 size-4 + записи crc|id:len|data)."""
    if len(blk) < 8:
        raise SystemExit('%s: cfg_tool.bin короче 8 байт' % what)
    total = struct.unpack_from('<I', blk, 0)[0]
    if total != len(blk) - 4:
        raise SystemExit('%s: u32 в начале %d != размер-4 %d' % (what, total, len(blk) - 4))
    off, ents = 4, {}
    while off + 4 <= len(blk):
        crc = blk[off]
        raw = blk[off + 1] | (blk[off + 2] << 8) | (blk[off + 3] << 16)
        iid, ln = raw & 0xFFF, raw >> 12
        data = bytes(blk[off + 4:off + 4 + ln])
        if len(data) != ln:
            raise SystemExit('%s: обрыв записи id=0x%X' % (what, iid))
        if (crc16(data) & 0xFF) != crc:
            raise SystemExit('%s: неверный crc записи id=0x%X' % (what, iid))
        ents[iid] = data
        off += 4 + ln
    if off != len(blk):
        raise SystemExit('%s: разобрано 0x%X из 0x%X' % (what, off, len(blk)))
    if 101 not in ents or b'OS-808' not in ents[101][:33]:
        raise SystemExit('%s: в записи 101 нет имени OS-808' % what)
    if 103 not in ents or not ents[103].startswith(b'OS-808'):
        raise SystemExit('%s: в записи 103 нет BLE-имени OS-808' % what)
    return ents


def validate_jlfs_block(blk, what, is_dir=False):
    """Проверить верхнеуровневый JLFS-блок (32-байтный заголовок + данные)."""
    h = hdr(blk, 0)
    if not h['hcrc_ok'] or h['off'] != 0x20 or h['size'] != len(blk):
        raise SystemExit('%s: плохой заголовок JLFS-блока: %r' % (what, h))
    if crc16(bytes(blk[h['off']:h['size']])) != h['dcrc']:
        raise SystemExit('%s: dcrc JLFS-блока не сходится' % what)
    if is_dir:
        p, last = h['off'], False
        while not last:
            e = hdr(blk, p)
            if not e['hcrc_ok']:
                raise SystemExit('%s: плохая запись каталога на 0x%X' % (what, p))
            data = bytes(blk[e['off']:e['off'] + e['size']])
            if len(data) != e['size'] or crc16(data) != e['dcrc']:
                raise SystemExit('%s: плохие данные %r' % (what, e['name']))
            last = (e['idx'] == 1)
            p += 32
    return h


def load_v160_resources(path):
    """Расшифровать V160 jl_isd.bin (ключ 0xFFFF, фаза 0x1000) и достать 3 блока ресурсов."""
    raw = Path(path).read_bytes()
    j = bytearray(raw)
    if len(j) < 0x2000:
        raise SystemExit('V160 jl_isd.bin слишком мал')
    ks_xor(j, V160_HDR0, len(j), V160_KEY, V160_HDR0)
    area = hdr(j, V160_HDR0)
    app = hdr(j, V160_HDR0 + 0x20)
    if not area['hcrc_ok'] or area['name'] != 'app_area_head':
        raise SystemExit('V160: нет app_area_head')
    if not app['hcrc_ok'] or app['name'] != 'app.bin':
        raise SystemExit('V160: нет app.bin')
    if crc16(bytes(j[V160_HDR0 + app['off']:V160_HDR0 + app['off'] + app['size']])) != app['dcrc']:
        raise SystemExit('V160: dcrc app.bin не сходится')
    if crc16(bytes(j[V160_HDR0 + 0x20:V160_HDR0 + area['size']])) != area['dcrc']:
        raise SystemExit('V160: dcrc app_area_head не сходится')
    res_start = V160_HDR0 + area['size']
    p, blocks = res_start, {}
    while True:
        h = hdr(j, p)
        if not h['hcrc_ok'] or h['size'] < 0x20 or p + h['size'] > len(j):
            raise SystemExit('V160: битый блок ресурсов на 0x%X' % p)
        blk = bytes(j[p:p + h['size']])
        blocks[h['name']] = (h, blk)
        p += h['size']
        if h['idx'] == 1:
            break
        if len(blocks) > 8:
            raise SystemExit('V160: слишком много блоков ресурсов')
    res_end = p
    if res_end > len(j):
        raise SystemExit('V160: ресурсы выходят за файл')
    # хвост после ресурсов в исходном файле не зашифрован и должен быть FF
    # (в расшифрованной копии j он уже испорчен потоком - проверяем raw)
    if any(b != 0xFF for b in raw[res_end:len(raw)]):
        raise SystemExit('V160: хвост после ресурсов не FF')
    return blocks, res_start, res_end


def main():
    ap = argparse.ArgumentParser(description='Сборка raw-образа OS-808 (BR25, 512 КБ)')
    ap.add_argument('--stock', default=str(DEFAULT_STOCK), help='эталонный стоковый дамп')
    ap.add_argument('--app', default=str(DEFAULT_APP), help='новый app.bin из SDK V160')
    ap.add_argument('--cfg', default=str(DEFAULT_CFG), help='пропатченный cfg_tool.bin')
    ap.add_argument('--v160', default=str(DEFAULT_V160), help='standard/jl_isd.bin V160')
    ap.add_argument('--tone', default=None, help='внешний tone-блок (JLFS) вместо V160')
    ap.add_argument('--out', default=str(DEFAULT_OUT), help='куда сохранить образ')
    ap.add_argument('--keep-vm', action='store_true',
                    help='оставить VM из стока (по умолчанию VM заливается FF)')
    ap.add_argument('--skip-stock-sha', action='store_true',
                    help='не проверять SHA256 стокового дампа')
    ap.add_argument('--force', action='store_true', help='перезаписать выходной файл')
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

    print('=== 1. Входные данные ===')
    stock = Path(args.stock).read_bytes()
    sha_stock = hashlib.sha256(stock).hexdigest().upper()
    print('сток   : %s' % args.stock)
    print('         %d байт, SHA256 %s' % (len(stock), sha_stock))
    if len(stock) != FLASH_SIZE:
        raise SystemExit('стоковый дамп должен быть %d байт, а не %d' % (FLASH_SIZE, len(stock)))
    if not args.skip_stock_sha and sha_stock != STOCK_SHA256:
        raise SystemExit('SHA256 стока не совпадает с эталоном %s' % STOCK_SHA256)
    if any(b != 0xFF for b in stock[0:VENDOR_START]):
        raise SystemExit('сток: 0x0..0x1000 не FF - неожиданная раскладка')
    if any(b != 0xFF for b in stock[0x7F000:FLASH_SIZE]):
        raise SystemExit('сток: хвост 0x7F000..0x80000 не FF - неожиданная раскладка')

    app = Path(args.app).read_bytes()
    print('app.bin: %s' % args.app)
    print('         %d байт (0x%X)' % (len(app), len(app)))
    if len(app) < 0x1000:
        raise SystemExit('app.bin подозрительно мал')

    cfg = Path(args.cfg).read_bytes()
    print('cfg    : %s  %d байт' % (args.cfg, len(cfg)))
    cfg_check(cfg, 'cfg_tool_os808.bin')

    print('\n=== 2. Ресурсы V160 ===')
    blocks, v_res_start, v_res_end = load_v160_resources(args.v160)
    for name in ('tone', 'cfg_tool.bin', 'eq_cfg_hw.bin'):
        if name not in blocks:
            raise SystemExit('V160: нет блока %s' % name)
    tone_h, tone_blk = blocks['tone']
    if args.tone:
        tone_blk = Path(args.tone).read_bytes()
        tone_h = hdr(tone_blk, 0)
    cfg_h, cfg_blk = blocks['cfg_tool.bin']
    eq_h, eq_blk = blocks['eq_cfg_hw.bin']
    validate_jlfs_block(tone_blk, 'V160 tone', is_dir=True)
    validate_jlfs_block(cfg_blk, 'V160 cfg_tool.bin')
    validate_jlfs_block(eq_blk, 'V160 eq_cfg_hw.bin')
    print('V160 jl_isd.bin: ресурсы 0x%X..0x%X, хвост FF' % (v_res_start, v_res_end))
    print('  tone          0x%X байт (attr 0x%02X)' % (len(tone_blk), tone_h['attr']))
    print('  cfg_tool.bin  0x%X байт (заголовок), данные 0x%X байт' % (
        len(cfg_blk), cfg_h['size'] - cfg_h['off']))
    print('  eq_cfg_hw.bin 0x%X байт' % len(eq_blk))

    # новый cfg_tool.bin в оболочке JLFS-блока V160
    need = cfg_h['size'] - cfg_h['off']
    if len(cfg) != need:
        raise SystemExit('cfg_tool_os808.bin: %d байт, а в блоке V160 ожидается %d' % (len(cfg), need))
    new_cfg_hdr = bytearray(cfg_blk[:32])
    struct.pack_into('<H', new_cfg_hdr, 2, crc16(cfg))
    fix_hcrc(new_cfg_hdr)
    new_cfg_blk = bytes(new_cfg_hdr) + cfg
    validate_jlfs_block(new_cfg_blk, 'новый cfg_tool.bin')

    # берём шаблоны заголовков таблицы из V160 (attr/res/idx как в V160)
    v = bytearray(Path(args.v160).read_bytes())
    ks_xor(v, V160_HDR0, V160_HDR0 + 0xA0, V160_KEY, V160_HDR0)
    t_area = bytes(v[V160_HDR0 + 0x00:V160_HDR0 + 0x20])
    t_app = bytes(v[V160_HDR0 + 0x20:V160_HDR0 + 0x40])
    t_vm = bytes(v[V160_HDR0 + 0x40:V160_HDR0 + 0x60])
    t_prct = bytes(v[V160_HDR0 + 0x60:V160_HDR0 + 0x80])
    t_btif = bytes(v[V160_HDR0 + 0x80:V160_HDR0 + 0xA0])

    print('\n=== 3. Раскладка ===')
    area_size = APP_OFF + len(app)
    res_start = HDR0 + area_size
    res = tone_blk + new_cfg_blk + eq_blk
    res_end = res_start + len(res)
    print('HDR0=%#x  app.bin off=%#x -> flash %#x..%#x (%d байт)' % (
        HDR0, APP_OFF, HDR0 + APP_OFF, HDR0 + APP_OFF + len(app), len(app)))
    print('app_area_head size=%#x (flash %#x..%#x)' % (area_size, HDR0, res_start))
    print('ресурсы flash %#x..%#x (%d байт): tone@%#x cfg@%#x eq@%#x' % (
        res_start, res_end, len(res), res_start, res_start + len(tone_blk),
        res_start + len(tone_blk) + len(new_cfg_blk)))
    if res_end > RUNTIME_START:
        raise SystemExit('НЕ ВЛЕЗАЕТ: ресурсы кончаются на 0x%X, а runtime-запись на 0x%X (перебор %d байт)' % (
            res_end, RUNTIME_START, res_end - RUNTIME_START))
    print('FF-зазор %#x..%#x (%d байт)' % (res_end, RUNTIME_START, RUNTIME_START - res_end))
    print('runtime %#x..%#x (из стока), VM %#x..%#x (%s), BTIF %#x..%#x (из стока)' % (
        RUNTIME_START, RUNTIME_END, VM_OFF, VM_OFF + VM_SIZE,
        'из стока' if args.keep_vm else 'FF, чистая', BTIF_OFF, BTIF_OFF + BTIF_SIZE))

    img = bytearray(b'\xff' * FLASH_SIZE)

    # заголовки (пока без app_area_head - его dcrc считается по уже записанному)
    h_app = make_hdr(t_app, off=APP_OFF, size=len(app), dcrc=crc16(app))
    h_vm = make_hdr(t_vm, off=VM_OFF, size=VM_SIZE, dcrc=0xFFFF)
    h_prct = make_hdr(t_prct, off=PRCT_OFF, size=PRCT_SIZE, dcrc=0xFFFF)
    h_btif = make_hdr(t_btif, off=BTIF_OFF, size=BTIF_SIZE, dcrc=0xFFFF, idx=1)
    img[HDR0 + 0x20:HDR0 + 0xA0] = h_app + h_vm + h_prct + h_btif

    # программа и ресурсы
    img[HDR0 + APP_OFF:HDR0 + APP_OFF + len(app)] = app
    img[res_start:res_end] = res

    # app_area_head: dcrc по 0x2020..HDR0+size; off = CPU-адрес app.bin
    area_dcrc = crc16(bytes(img[HDR0 + 0x20:HDR0 + area_size]))
    h_area = make_hdr(t_area, off=0x1E00000 + APP_OFF, size=area_size, dcrc=area_dcrc)
    img[HDR0:HDR0 + 0x20] = h_area

    # неизменяемые области из стока
    img[VENDOR_START:VENDOR_END] = stock[VENDOR_START:VENDOR_END]
    img[RUNTIME_START:RUNTIME_END] = stock[RUNTIME_START:RUNTIME_END]
    img[BTIF_OFF:BTIF_OFF + BTIF_SIZE] = stock[BTIF_OFF:BTIF_OFF + BTIF_SIZE]
    if args.keep_vm:
        img[VM_OFF:VM_OFF + VM_SIZE] = stock[VM_OFF:VM_OFF + VM_SIZE]

    # шифрование только 0x2000..res_end
    ks_xor(img, CRYPT_BASE, res_end, CHIP_KEY, CRYPT_BASE)

    print('\n=== 4. Самопроверка (повторная расшифровка) ===')
    dec = bytearray(img)
    ks_xor(dec, CRYPT_BASE, res_end, CHIP_KEY, CRYPT_BASE)

    names = ('app_area_head', 'app.bin', 'VM', 'PRCT', 'BTIF')
    hs = []
    for i, nm in enumerate(names):
        h = hdr(dec, HDR0 + 0x20 * i)
        ok = h['hcrc_ok'] and h['name'] == nm
        print('  %-14s @0x%04X  hcrc=%s  off=0x%08X size=0x%06X attr=0x%02X res=0x%02X' % (
            h['name'], h['p'], 'OK' if h['hcrc_ok'] else 'FAIL', h['off'], h['size'], h['attr'], h['res']))
        if not ok:
            raise SystemExit('СБОЙ: заголовок %s не сошёлся' % nm)
        hs.append(h)
    h_area_d, h_app_d, h_vm_d, h_prct_d, h_btif_d = hs

    if crc16(bytes(dec[HDR0 + h_app_d['off']:HDR0 + h_app_d['off'] + h_app_d['size']])) != h_app_d['dcrc']:
        raise SystemExit('СБОЙ: dcrc app.bin')
    if crc16(bytes(dec[HDR0 + 0x20:HDR0 + h_area_d['size']])) != h_area_d['dcrc']:
        raise SystemExit('СБОЙ: dcrc app_area_head')
    if bytes(dec[HDR0 + h_app_d['off']:HDR0 + h_app_d['off'] + h_app_d['size']]) != app:
        raise SystemExit('СБОЙ: app.bin в образе не совпадает с build/app.bin')
    if h_area_d['off'] != 0x1E00000 + APP_OFF or h_app_d['off'] != APP_OFF:
        raise SystemExit('СБОЙ: адреса app.bin/app_area_head не те')
    if h_vm_d['off'] != VM_OFF or h_vm_d['size'] != VM_SIZE:
        raise SystemExit('СБОЙ: поля VM')
    if h_prct_d['off'] != PRCT_OFF or h_prct_d['size'] != PRCT_SIZE:
        raise SystemExit('СБОЙ: поля PRCT')
    if h_btif_d['off'] != BTIF_OFF or h_btif_d['size'] != BTIF_SIZE or h_btif_d['idx'] != 1:
        raise SystemExit('СБОЙ: поля BTIF')
    print('  dcrc app.bin (0x%04X) и app_area_head (0x%04X): OK' % (
        h_app_d['dcrc'], h_area_d['dcrc']))

    if bytes(dec[res_start:res_end]) != res:
        raise SystemExit('СБОЙ: ресурсы в образе не совпадают с собранными')
    # ресурсы в расшифрованном виде - проверить все три блока
    p = res_start
    for what in ('tone', 'cfg_tool.bin', 'eq_cfg_hw.bin'):
        h = hdr(dec, p)
        validate_jlfs_block(bytes(dec[p:p + h['size']]), 'образ: ' + what,
                            is_dir=(what == 'tone'))
        print('  JLFS %-14s @flash 0x%05X size 0x%05X attr 0x%02X: OK' % (
            h['name'], p, h['size'], h['attr']))
        if what == 'cfg_tool.bin':
            got_cfg = bytes(dec[p + 0x20:p + h['size']])
            if got_cfg != cfg:
                raise SystemExit('СБОЙ: cfg_tool.bin в образе не совпадает')
            cfg_check(got_cfg, 'образ: cfg_tool.bin')
            print('    cfg_tool.bin: %d байт, имена OS-808, crc записей OK' % len(got_cfg))
        p += h['size']
    if p != res_end:
        raise SystemExit('СБОЙ: конец ресурсов 0x%X != 0x%X' % (p, res_end))

    # неизменяемые области
    if bytes(dec[0:VENDOR_START]) != stock[0:VENDOR_START]:
        raise SystemExit('СБОЙ: 0x0..0x1000')
    if bytes(dec[VENDOR_START:VENDOR_END]) != stock[VENDOR_START:VENDOR_END]:
        raise SystemExit('СБОЙ: vendor-блок')
    if bytes(dec[RUNTIME_START:RUNTIME_END]) != stock[RUNTIME_START:RUNTIME_END]:
        raise SystemExit('СБОЙ: runtime-запись')
    if bytes(dec[BTIF_OFF:BTIF_OFF + BTIF_SIZE]) != stock[BTIF_OFF:BTIF_OFF + BTIF_SIZE]:
        raise SystemExit('СБОЙ: BTIF')
    if any(b != 0xFF for b in dec[res_end:RUNTIME_START]):
        raise SystemExit('СБОЙ: FF-зазор после ресурсов')
    if any(b != 0xFF for b in dec[BTIF_OFF + BTIF_SIZE:FLASH_SIZE]):
        raise SystemExit('СБОЙ: хвост после BTIF')
    if args.keep_vm:
        if bytes(dec[VM_OFF:VM_OFF + VM_SIZE]) != stock[VM_OFF:VM_OFF + VM_SIZE]:
            raise SystemExit('СБОЙ: VM (keep-vm)')
    elif any(b != 0xFF for b in dec[VM_OFF:VM_OFF + VM_SIZE]):
        raise SystemExit('СБОЙ: VM не FF')
    print('  неизменяемые области (vendor/runtime/BTIF/зазоры) и VM: OK')

    # сводка изменённых секторов относительно стока
    diff_sec = [a for a in range(0, FLASH_SIZE, 0x1000)
                if img[a:a + 0x1000] != stock[a:a + 0x1000]]
    same_sec = [a for a in range(0, FLASH_SIZE, 0x1000)
                if img[a:a + 0x1000] == stock[a:a + 0x1000]]
    print('\n=== 5. Отличия от стока ===')
    print('  изменённых секторов 4K: %d из %d' % (len(diff_sec), FLASH_SIZE // 0x1000))
    ranges = []
    for a in diff_sec:
        if ranges and a == ranges[-1][1]:
            ranges[-1][1] = a + 0x1000
        else:
            ranges.append([a, a + 0x1000])
    print('  диапазоны: ' + ', '.join('0x%05X..0x%05X' % (a, b) for a, b in ranges))
    print('  не трогаются: ' + ', '.join('0x%05X..0x%05X' % (a, a + 0x1000) for a in same_sec))

    sha = hashlib.sha256(bytes(img)).hexdigest().upper()
    print('\n=== 6. Результат ===')
    print('  размер : %d байт' % len(img))
    print('  SHA256 : %s' % sha)
    out = Path(args.out)
    if out.exists() and not args.force:
        # всё равно сохраняем рядом с уникальным именем? нет: просим --force
        raise SystemExit('файл %s уже существует - укажи --force или другой --out' % out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(bytes(img))
    print('  записан: %s' % out)
    print('\nГОТОВО. Образ собран и проверен, в чип ничего не записано.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
