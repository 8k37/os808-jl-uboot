"""Сборка tone-блока OS-808 из СТОКОВЫХ mp3 (без перекодирования).

Стоковые звуки OS-808 в дампе — mp3 (8-24 кГц моно, 8-16 кбит/с).
Кладём их в tone-блок как есть, но только те, что реально играются
(в этой прошивке включён только BT-режим, TWS/музыка/FM/linein/PC/RTC — off).
`index.idx` фильтруем под тот же набор имён (прошивка его не читает:
строки "TIDX" нет ни в app.bin, ни в библиотеках — это каталог для ПК-тулов).

Запуск:
    python tools\\make-tone-stock-mp3.py [--out build\\tone_stock_mp3.bin]
"""
import argparse
import importlib.util
import struct
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
STOCK = ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin'
DEFAULT_OUT = ROOT / 'build' / 'tone_stock_mp3.bin'

# Что играется в этой прошивке (см. cpu/br25/audio_dec/tone_player.c tone_index[]):
# power_on/power_off/bt/bt_conn/bt_dconn/low_power/ring/vol_max + vol_mute.
# Не берём: digits 0-9, music, fm, linein, usb, tws*, am, sw — соответствующие
# режимы выключены (TCFG_APP_* = 0), и они не влезают в бюджет flash.
KEEP = ['bt', 'bt_conn', 'bt_dconn', 'low_power', 'power_off',
        'power_on', 'ring', 'vol_max', 'vol_mute']


def load_bi():
    spec = importlib.util.spec_from_file_location('bi', ROOT / 'tools' / 'build-image.py')
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    return bi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    args = ap.parse_args()
    bi = load_bi()

    d = STOCK.read_bytes()
    area = bi.hdr(d, 0x2000)
    res = 0x2000 + area['size']
    th = bi.hdr(d, res)
    if not th['hcrc_ok'] or th['name'] != 'tone':
        raise SystemExit('нет tone-блока в стоковом дампе')
    root = bytes(d[res:res + 32])
    tone = d[res:res + th['size']]

    # --- все файлы стокового tone-блока ---
    files = {}
    order = []
    p = 0x20
    while True:
        e = bi.hdr(tone, p)
        if not e['hcrc_ok']:
            raise SystemExit('stock tone: bad hcrc @0x%X' % p)
        data = bytes(tone[e['off']:e['off'] + e['size']])
        if bi.crc16(data) != e['dcrc']:
            raise SystemExit('stock tone: bad dcrc %s' % e['name'])
        stem = 'index.idx' if e['name'] == 'index.idx' else e['name'].rsplit('.', 1)[0]
        files[stem] = (bytes(tone[p:p + 32]), e['name'], data)
        order.append(stem)
        p += 32
        if e['idx'] == 1:
            break

    # --- index.idx оставляем стоковым, как есть ---
    # （内 names部分 — китайские алиасы: usb模式/对箱开始连接/静音; прошивка его
    #  не читает — в app.bin и библиотеках нет строки "TIDX", это каталог ПК-тулов.
    #  Поэтому не пересобираем и не ломаем кодировку.)
    idx_data = files['index.idx'][2]
    kept = [s for s in order if s in KEEP]
    missing = [k for k in KEEP if k not in files]
    if missing:
        print('в стоке нет: %s' % ', '.join(missing))
    print('index.idx: оставлен стоковый (%d байт)' % len(idx_data))

    # --- сборка JLFS-блока ---
    ents = [('index.idx', idx_data)]
    for stem in kept:
        ents.append((files[stem][1], files[stem][2]))

    N = len(ents)
    off = 0x20 + N * 32
    hdrs, blobs, total_files = [], [], 0
    for i, (name, data) in enumerate(ents):
        if name == 'index.idx':
            h = bytearray(files['index.idx'][0])
            struct.pack_into('<I', h, 8, len(data))
        else:
            stem = name.rsplit('.', 1)[0]
            h = bytearray(files[stem][0])
        struct.pack_into('<I', h, 4, off)
        struct.pack_into('<H', h, 14, 1 if i == N - 1 else 0)
        bi.fix_hcrc(h)
        hdrs.append(bytes(h))
        blobs.append(data)
        off += len(data)
        total_files += len(data)

    total = off
    block = bytearray(root)
    for h in hdrs:
        block += h
    for b in blobs:
        block += b
    assert len(block) == total
    r = bytearray(root)
    struct.pack_into('<I', r, 4, 0x20)
    struct.pack_into('<I', r, 8, total)
    struct.pack_into('<H', r, 2, bi.crc16(bytes(block[0x20:])))
    bi.fix_hcrc(r)
    block[0:32] = r

    bi.validate_jlfs_block(bytes(block), 'tone_stock_mp3', is_dir=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(bytes(block))
    print('файлы: %s' % ', '.join(n for n, _ in ents))
    print('звуки %d байт, блок %d байт -> %s' % (total_files, len(block), out))


if __name__ == '__main__':
    main()