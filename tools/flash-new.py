#!/usr/bin/env python3
"""
flash-new.py - безопасная прошивка raw-образа OS-808 (JieLi BR25, 512 КБ) через UBOOT.

По умолчанию НИЧЕГО НЕ ПИШЕТ: проверяет образ, подключается к модулю в UBOOT,
читает текущий flash в бэкап, показывает отличия от образа (сектора 4K) и выходит.
Для реальной записи нужно явно добавить --write.

Порядок при --write:
  1) проверка образа офлайн (заголовки @0x2000, все hcrc/dcrc, цепочка JLFS, ключ 0x3496);
  2) подключение через проверенный Chip из jl_flasher.py (как stock-dump.py);
  3) проверка чипа: chip key == 0x3496, размер flash == 512 КБ;
  4) полный бэкап текущего flash в dumps\\before-flash_<дата>.bin (с SHA256);
     сверка, что vendor-блок (0x1000..0x2000) и BTIF (0x7E000..0x7F000) текущего
     flash совпадают с эталонным стоковым дампом - иначе СТОП;
  5) запись ТОЛЬКО изменившихся секторов 4K (erase + write, пустые FF-сектора
     только стираются);
  6) перечитывание всего flash и побайтовая сверка; при расхождении - перезапись
     плохих секторов и повторная сверка (не более 2 попыток);
  7) итог. Модуль остаётся в UBOOT; питание передёрнуть (или --reboot).

Запуск (python из .venv репозитория):
  python tools\\flash-new.py                  # только проверка и отчёт (без записи)
  python tools\\flash-new.py --write          # записать после бэкапа и проверок
  python tools\\flash-new.py --write --reboot # + перезапустить приложение после сверки
"""

import argparse
import hashlib
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FLASHER = ROOT / 'fw-build' / 'ac696n-kit' / 'flasher'
DUMPS = ROOT / 'dumps'
sys.path.insert(0, str(FLASHER))
sys.path.insert(0, str(ROOT / 'fw-build' / 'ac696n-kit' / 'tools'))

from jlimg import crc16                                # noqa: E402

FLASH_SIZE = 0x80000
SECTOR = 0x1000
HDR0 = 0x2000
CHIP_KEY = 0x3496
VENDOR_START, VENDOR_END = 0x1000, 0x2000
BTIF_OFF, BTIF_SIZE = 0x7E000, 0x1000
RUNTIME_START, RUNTIME_END = 0x68FE0, 0x69000

DEFAULT_IMAGE = ROOT / 'release' / 'os808-v160-rcsp.bin'
DEFAULT_STOCK = ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.bin'
STOCK_SHA256 = '8E022D4C2A2C138EE1CD5B0DEED6CB7DF96ADADD5015995EDD0E056CD3E31332'

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass


def ks_xor(buf, start, end, key, base):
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


def check_image(path):
    """Офлайн-проверка образа. Возвращает (data, res_end, [сообщения]) или бросает SystemExit."""
    data = Path(path).read_bytes()
    msgs = []
    if len(data) != FLASH_SIZE:
        raise SystemExit('образ: размер %d != 0x%X' % (len(data), FLASH_SIZE))
    dec = bytearray(data)

    # расшифровать только 0x2000.. и узнать res_end по заголовкам/цепочке JLFS
    # сначала пробуем расшифровать максимально возможный диапазон до runtime-записи
    ks_xor(dec, HDR0, RUNTIME_START, CHIP_KEY, HDR0)
    hs = []
    for i, nm in enumerate(('app_area_head', 'app.bin', 'VM', 'PRCT', 'BTIF')):
        h = hdr(dec, HDR0 + 0x20 * i)
        if not h['hcrc_ok'] or h['name'] != nm:
            raise SystemExit('образ: плохой заголовок %s @0x%X' % (nm, HDR0 + 0x20 * i))
        hs.append(h)
    h_area, h_app, h_vm, h_prct, h_btif = hs
    if h_area['off'] != 0x1E00100 or h_app['off'] != 0x100:
        raise SystemExit('образ: неожиданные off (area=0x%X app=0x%X)' % (h_area['off'], h_app['off']))
    res_start = HDR0 + h_area['size']
    if crc16(bytes(dec[HDR0 + h_app['off']:HDR0 + h_app['off'] + h_app['size']])) != h_app['dcrc']:
        raise SystemExit('образ: dcrc app.bin не сходится')
    if crc16(bytes(dec[HDR0 + 0x20:HDR0 + h_area['size']])) != h_area['dcrc']:
        raise SystemExit('образ: dcrc app_area_head не сходится')
    msgs.append('app.bin %d байт (0x%X..0x%X), dcrc OK' % (
        h_app['size'], HDR0 + h_app['off'], HDR0 + h_app['off'] + h_app['size']))
    p = res_start
    blks = []
    while True:
        h = hdr(dec, p)
        if not h['hcrc_ok'] or h['off'] != 0x20 or h['size'] < 0x20 or p + h['size'] > RUNTIME_START:
            raise SystemExit('образ: плохой JLFS-блок на 0x%X' % p)
        body = bytes(dec[p + h['off']:p + h['size']])
        if crc16(body) != h['dcrc']:
            raise SystemExit('образ: dcrc JLFS-блока %r не сходится' % h['name'])
        blks.append(h['name'])
        p += h['size']
        if h['idx'] == 1:
            break
        if len(blks) > 8:
            raise SystemExit('образ: слишком много JLFS-блоков')
    res_end = p
    if blks != ['tone', 'cfg_tool.bin', 'eq_cfg_hw.bin']:
        raise SystemExit('образ: неожиданный набор ресурсов: %r' % blks)
    msgs.append('ресурсы 0x%X..0x%X: %s (все hcrc/dcrc OK)' % (res_start, res_end, ', '.join(blks)))

    # пересчитать расшифровку ТОЧНО в диапазоне 0x2000..res_end (как на железе)
    dec2 = bytearray(data)
    ks_xor(dec2, HDR0, res_end, CHIP_KEY, HDR0)
    if crc16(bytes(dec2[HDR0 + 0x20:HDR0 + h_area['size']])) != h_area['dcrc']:
        raise SystemExit('образ: dcrc app_area_head не сходится при расшифровке только до res_end')
    if any(b != 0xFF for b in dec2[res_end:RUNTIME_START]):
        raise SystemExit('образ: зазор после ресурсов не FF')
    if h_vm['off'] != 0x69000 or h_vm['size'] != 0x15000:
        raise SystemExit('образ: неожиданные поля VM')
    if h_prct['off'] != 0x1000 or h_prct['size'] != 0x68000:
        raise SystemExit('образ: неожиданные поля PRCT')
    if h_btif['off'] != BTIF_OFF or h_btif['size'] != BTIF_SIZE or h_btif['idx'] != 1:
        raise SystemExit('образ: неожиданные поля BTIF')
    msgs.append('app_area_head size 0x%X (0x%X..0x%X), VM 0x69000+0x15000, PRCT, BTIF OK' % (
        h_area['size'], res_start, res_start))
    # найти блок cfg_tool.bin и проверить имя OS-808
    q = res_start
    while q < res_end:
        h = hdr(dec2, q)
        if h['name'] == 'cfg_tool.bin':
            body = bytes(dec2[q + 0x20:q + h['size']])
            if b'OS-808' not in body:
                raise SystemExit('образ: в cfg_tool.bin нет имени OS-808')
            break
        q += h['size']
    return data, res_start, res_end, msgs


def main():
    ap = argparse.ArgumentParser(description='Прошивка raw-образа OS-808 (BR25, 512 КБ)')
    ap.add_argument('--image', default=str(DEFAULT_IMAGE))
    ap.add_argument('--stock', default=str(DEFAULT_STOCK), help='эталонный сток (сверка vendor/BTIF)')
    ap.add_argument('--write', action='store_true', help='реально писать во flash (без флага - только чтение)')
    ap.add_argument('--reboot', action='store_true', help='после успешной сверки запустить приложение (run_app)')
    ap.add_argument('--wait', type=int, default=120, help='сколько секунд ждать модуль в UBOOT')
    args = ap.parse_args()

    print('=== 1. Проверка образа (офлайн) ===')
    img, res_start, res_end, msgs = check_image(args.image)
    for m in msgs:
        print('  ' + m)
    sha_img = hashlib.sha256(img).hexdigest().upper()
    print('  файл   : %s' % args.image)
    print('  SHA256 : %s' % sha_img)
    ref = Path(args.stock).read_bytes()
    if len(ref) != FLASH_SIZE:
        raise SystemExit('эталонный сток: неверный размер %d' % len(ref))
    if hashlib.sha256(ref).hexdigest().upper() != STOCK_SHA256:
        print('  ВНИМАНИЕ: SHA256 эталонного стока не совпадает с ожидаемым')
    changed_static = [a for a in range(0, FLASH_SIZE, SECTOR)
                      if img[a:a + SECTOR] != ref[a:a + SECTOR]]
    print('  отличий от эталонного стока: %d секторов 4K' % len(changed_static))

    print('\n=== 2. Подключение к модулю в UBOOT ===')
    try:
        import jl_flasher as F
    except Exception as e:
        print('не удалось импортировать jl_flasher: %s' % e)
        return 2
    t0, devs = time.time(), []
    while time.time() - t0 < args.wait:
        devs = F.find_jl_devices()
        if devs:
            break
        print('\r  ждём модуль %3d с ' % int(time.time() - t0), end='', flush=True)
        time.sleep(1)
    print()
    if not devs:
        print('модуль в UBOOT не найден за %d с' % args.wait)
        return 4
    for d in devs:
        print('  найден: %s' % d['name'])
    chip = F.Chip()
    if not chip.connect():
        print('модуль не подключился')
        return 4
    try:
        print('  чип: %s (%s), flash id 0x%06X, размер %s, chip key 0x%04X' % (
            chip.chip, chip.series, chip.flash_id or 0,
            ('0x%X' % chip.flash_size) if chip.flash_size else '?',
            chip.key if chip.key is not None else 0))
        if chip.key != CHIP_KEY:
            print('СТОП: chip key 0x%04X != 0x%04X - этот образ не для этого чипа' % (chip.key or 0, CHIP_KEY))
            return 5
        if chip.flash_size != FLASH_SIZE:
            print('СТОП: размер flash %s != 512 КБ' % chip.flash_size)
            return 5

        print('\n=== 3. Бэкап текущего flash и сверка ===')
        cur = chip.read(0, FLASH_SIZE, 'Чтение текущего flash')
        if len(cur) != FLASH_SIZE:
            print('СТОП: прочитано %d байт' % len(cur))
            return 6
        DUMPS.mkdir(parents=True, exist_ok=True)
        bpath = DUMPS / ('before-flash_%s.bin' % time.strftime('%Y%m%d_%H%M%S'))
        bpath.write_bytes(bytes(cur))
        print('  бэкап сохранён: %s' % bpath)
        print('  SHA256 бэкапа : %s' % hashlib.sha256(cur).hexdigest().upper())
        if bytes(cur[VENDOR_START:VENDOR_END]) != bytes(ref[VENDOR_START:VENDOR_END]):
            print('СТОП: vendor-блок в модуле отличается от эталонного стока - не трогаем')
            return 7
        if bytes(cur[BTIF_OFF:BTIF_OFF + BTIF_SIZE]) != bytes(ref[BTIF_OFF:BTIF_OFF + BTIF_SIZE]):
            print('СТОП: BTIF (MAC) в модуле отличается от эталонного стока - не трогаем')
            return 7
        if bytes(cur) == bytes(ref):
            print('  текущий flash совпадает с эталонным стоком')
        else:
            nd = [a for a in range(0, FLASH_SIZE, SECTOR) if bytes(cur[a:a + SECTOR]) != bytes(ref[a:a + SECTOR])]
            print('  текущий flash отличается от эталонного стока в %d секторах: %s' % (
                len(nd), ', '.join('0x%05X' % a for a in nd[:12]) + (' ...' if len(nd) > 12 else '')))
            # важно: если отличаются не только VM/runtime - всё равно пишем по разнице cur vs image,
            # но предупреждаем
            other = [a for a in nd if not (0x69000 <= a < 0x7E000)]
            if other:
                print('  ВНИМАНИЕ: отличия вне VM: %s' % ', '.join('0x%05X' % a for a in other[:8]))

        changed = [a for a in range(0, FLASH_SIZE, SECTOR)
                   if bytes(img[a:a + SECTOR]) != bytes(cur[a:a + SECTOR])]
        print('\n=== 4. План записи ===')
        print('  секторов к записи: %d из %d' % (len(changed), FLASH_SIZE // SECTOR))
        if changed:
            rr = []
            for a in changed:
                if rr and a == rr[-1][1]:
                    rr[-1][1] = a + SECTOR
                else:
                    rr.append([a, a + SECTOR])
            print('  диапазоны: ' + ', '.join('0x%05X..0x%05X' % (a, b) for a, b in rr))
            print('  только стирание (FF): %d' % sum(
                1 for a in changed if img[a:a + SECTOR] == b'\xff' * SECTOR))
        else:
            print('  модуль уже совпадает с образом - писать нечего')

        if not args.write:
            print('\nРЕЖИМ ПРОВЕРКИ (без --write): во flash ничего не записано.')
            return 0
        if not changed:
            print('\nНЕЧЕГО ПИСАТЬ. Выход.')
            return 0

        print('\n=== 5. Запись ===')
        t1 = time.time()
        for i, a in enumerate(changed, 1):
            chip.ldr.flash_erase_sector(a)
            blk = bytes(img[a:a + SECTOR])
            if blk != b'\xff' * SECTOR:
                chip.write(a, blk)
            if i % 10 == 0 or i == len(changed):
                print('  записано %d/%d секторов (0x%05X)' % (i, len(changed), a), flush=True)
        print('  запись заняла %.1f с' % (time.time() - t1))

        print('\n=== 6. Сверка всего flash ===')
        ok = False
        for attempt in (1, 2):
            back = chip.read(0, FLASH_SIZE, 'Сверка')
            bad = [a for a in range(0, FLASH_SIZE, SECTOR)
                   if bytes(back[a:a + SECTOR]) != bytes(img[a:a + SECTOR])]
            if not bad:
                ok = True
                break
            print('  попытка %d: расхождение в %d секторах: %s' % (
                attempt, len(bad), ', '.join('0x%05X' % a for a in bad[:8])))
            if attempt == 1:
                print('  перезаписываю плохие сектора...')
                for a in bad:
                    chip.ldr.flash_erase_sector(a)
                    blk = bytes(img[a:a + SECTOR])
                    if blk != b'\xff' * SECTOR:
                        chip.write(a, blk)
        if not ok:
            print('\nСВЕРКА НЕ ПРОШЛА. НЕ ОТКЛЮЧАЙ модуль; повтори прошивку или восстанови бэкап:')
            print('  %s' % bpath)
            return 8
        print('  весь flash совпал с образом байт в байт')
        print('\n=== 7. Итог ===')
        print('  ПРОШИТО И ПРОВЕРЕНО: %s' % args.image)
        print('  бэкап до прошивки: %s' % bpath)
        print('  SHA256 прошитого: %s' % sha_img)

        if args.reboot:
            print('\n=== 8. Перезапуск приложения ===')
            try:
                chip.ldr.run_app(1)
                print('  команда запуска отправлена (модуль выйдет из UBOOT)')
            except Exception as e:
                print('  не удалось отправить run_app: %s (передёрни питание вручную)' % e)
        else:
            print('  Модуль остаётся в UBOOT. Передёрни питание (или отключи/подключи питание),')
            print('  чтобы запустить новую прошивку.')
        return 0
    finally:
        chip.close()


if __name__ == '__main__':
    sys.exit(main())
