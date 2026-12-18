# -*- coding: utf-8 -*-
"""Собрать компактный tone-блок OS-808 из стоковых mp3 (только нужные события).

Стоковый блок (75408 байт) не влезает в образ вместе с mp3-декодером:
ресурсы должны закончиться до 0x68FE0, а бюджет tone-блока ~35 КБ.
Поэтому берём из стока только те звуки, которые прошивка реально играет,
и пересобираем блок с нуля:

  * 32-байтные заголовки файлов JLFS (off/size/dcrc/hcrc) — пересчитываются;
  * index.idx (TIDX, таблица названий тонов) — обрезается до выбранных файлов,
    названия и 2-байтные метки берутся из стока как есть;
  * данные файлов не меняются (mp3 как есть, dcrc = crc16 данных);
  * выравнивание данных 16 байт, промежутки FF — как в стоке.

Запуск:
    python tools\\make-tone-block.py
    python tools\\make-tone-block.py --keep power_on power_off bt_conn bt_dconn low_power vol_max vol_mute
    python tools\\make-tone-block.py --list
"""
import argparse
import hashlib
import importlib.util
import struct
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))

spec = importlib.util.spec_from_file_location('bi', ROOT / 'tools' / 'build-image.py')
bi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bi)

SRC = ROOT / 'build' / 'tone_stock_mp3.bin'
OUT = ROOT / 'build' / 'tone_os808_mp3.bin'

# что прошивка реально играет (btbox, без TWS/USB/linein/fm/цифр)
DEFAULT_KEEP = [
    'power_on',    # включение
    'power_off',   # выключение
    'bt',          # переход в BT
    'bt_conn',     # подключение
    'bt_dconn',    # отключение
    'low_power',   # низкий заряд
    'vol_max',     # максимум громкости
    'vol_mute',    # mute
    'ring',        # входящий (inband)
    'music',       # режим музыки
]
ALIGN = 16


def parse(blk):
    """Разобрать блок: заголовок, список файлов, index.idx."""
    bh = bi.hdr(blk, 0)
    bh['raw'] = blk[0:32]
    files, p, last = [], bh['off'], False
    while not last:
        h = bi.hdr(blk, p)
        h['hdr_off'] = p
        h['raw'] = blk[p:p + 32]
        h['data'] = blk[h['off']:h['off'] + h['size']]
        last = (h['idx'] == 1)
        files.append(h)
        p += 32
    idx = [f for f in files if f['name'].lower().endswith('.idx')][0]
    # index.idx: TIDX + 8 байт версии + u32 count + записи
    d = idx['data']
    cnt = struct.unpack_from('<I', d, 12)[0]
    q, entries = 16, []
    for _ in range(cnt):
        crc2 = d[q:q + 2]
        ln, no = d[q + 2], d[q + 3]
        end = d.index(0, q + 4)
        name = d[q + 4:end]
        entries.append(dict(crc2=crc2, ln=ln, no=no, name=name))
        q = end + 1
    return bh, [f for f in files if f is not idx], idx, entries


def build(bh, files, idx, entries, keep):
    names = [f['name'] for f in files]
    for k in keep:
        if k + '.mp3' not in names:
            raise SystemExit('нет файла %s.mp3, есть: %s' % (k, ', '.join(names)))

    sel = [f for f in files if f['name'][:-4] in keep]
    order = {f['name']: i for i, f in enumerate(files)}

    total = 32 * (1 + len(sel) + 1)   # блок + файлы + index.idx
    # index.idx
    ent = [entries[order[f['name']]] for f in sel]
    body = bytearray(b'TIDX' + idx['data'][4:12])
    body += struct.pack('<I', len(ent))
    for i, e in enumerate(ent, 1):
        body += e['crc2'] + bytes([len(e['name']) + 5, i]) + e['name'] + b'\x00'
    idx_size = len(body)

    # раскладка: заголовки, index.idx, файлы по 16 байт
    pos = 32 * (1 + len(sel) + 1)
    idx_off = pos
    pos += idx_size
    pos = (pos + ALIGN - 1) // ALIGN * ALIGN
    plan, offs = [], []
    for f in sel:
        offs.append(pos)
        pos += f['size']
        pos = (pos + ALIGN - 1) // ALIGN * ALIGN
    total = pos

    out = bytearray(b'\xff' * total)
    # заголовок блока
    hb = bytearray(bh['raw'])
    struct.pack_into('<I', hb, 4, 32)
    struct.pack_into('<I', hb, 8, total)
    out[0:32] = hb
    # заголовки файлов (index.idx идёт первым, как в стоке) + данные
    for i, (f, off) in enumerate(zip(sel, offs)):
        h = bytearray(f['raw'])
        struct.pack_into('<H', h, 2, bi.crc16(f['data']))
        struct.pack_into('<I', h, 4, off)
        struct.pack_into('<I', h, 8, f['size'])
        struct.pack_into('<H', h, 14, 1 if i == len(sel) - 1 else 0)
        bi.fix_hcrc(h)
        out[64 + 32 * i:64 + 32 * (i + 1)] = h
        out[off:off + f['size']] = f['data']
    # index.idx
    hi = bytearray(idx['raw'])
    struct.pack_into('<H', hi, 2, bi.crc16(bytes(body)))
    struct.pack_into('<I', hi, 4, idx_off)
    struct.pack_into('<I', hi, 8, idx_size)
    struct.pack_into('<H', hi, 14, 0)
    bi.fix_hcrc(hi)
    out[32:64] = hi
    out[idx_off:idx_off + idx_size] = body
    # dcrc блока
    hb2 = bytearray(out[0:32])
    struct.pack_into('<H', hb2, 2, bi.crc16(bytes(out[32:])))
    bi.fix_hcrc(hb2)
    out[0:32] = hb2
    return bytes(out), sel, total


def main():
    ap = argparse.ArgumentParser(description='Компактный tone-блок OS-808 (mp3)')
    ap.add_argument('--src', default=str(SRC))
    ap.add_argument('--out', default=str(OUT))
    ap.add_argument('--keep', nargs='*', default=DEFAULT_KEEP)
    ap.add_argument('--list', action='store_true', help='только показать содержимое')
    args = ap.parse_args()

    blk = Path(args.src).read_bytes()
    bh, files, idx, entries = parse(blk)
    print('источник : %s (%d байт)' % (args.src, len(blk)))
    print('файлов   : %d, записей index.idx: %d' % (len(files), len(entries)))
    if args.list:
        for f in files:
            print('  %-14s %7d  %s' % (f['name'], f['size'],
                                       'keep' if f['name'][:-4] in args.keep else '-'))
        return 0

    out, sel, total = build(bh, files, idx, entries, args.keep)
    print('\nвзято    : %d файлов, %d байт' % (len(sel), total))
    for f in sel:
        print('  %-14s %7d' % (f['name'], f['size']))
    if total > 35144:
        print('\nВНИМАНИЕ: %d > 35144 — образ не влезет, сократи --keep' % total)

    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(out)
    print('\nзаписан  : %s (%d байт)' % (p, len(out)))
    print('SHA256   : %s' % hashlib.sha256(out).hexdigest().upper())
    print('\nсборка:')
    print('  python tools\\build-image.py --app build\\app.bin --tone %s '
          '--out release\\os808-v160-rcsp-v51.bin --force' % args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())