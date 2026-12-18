# -*- coding: utf-8 -*-
"""Вытащить стоковый tone-блок OS-808 (mp3 событий) из расшифрованного дампа.

Стоковый блок лежит сразу за app.bin по адресу 0x2000 + size(app_area_head).
В нём index.idx (TIDX) и настоящие mp3: power_on.mp3, bt_conn.mp3 и т.д.
Результат: build/tone_stock_mp3.bin — его можно отдать build-image.py --tone.

Запуск:
    python tools\\extract-stock-tone.py
    python tools\\extract-stock-tone.py --dump dumps\\other.dec.bin --out build\\tone.bin
"""
import argparse
import hashlib
import importlib.util
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))

spec = importlib.util.spec_from_file_location('bi', ROOT / 'tools' / 'build-image.py')
bi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bi)

DEFAULT_DUMP = ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin'
DEFAULT_OUT = ROOT / 'build' / 'tone_stock_mp3.bin'


def main():
    ap = argparse.ArgumentParser(description='Извлечение стокового tone-блока (mp3)')
    ap.add_argument('--dump', default=str(DEFAULT_DUMP), help='расшифрованный дамп стока (*.dec.bin)')
    ap.add_argument('--out', default=str(DEFAULT_OUT), help='куда записать tone-блок')
    args = ap.parse_args()

    dump = Path(args.dump)
    if not dump.is_file():
        raise SystemExit('нет файла: %s (сначала tools\\decrypt-dump.py <сток>.bin)' % dump)
    d = dump.read_bytes()

    h = bi.hdr(d, 0x2000)
    res_start = 0x2000 + h['size']
    if d[res_start:res_start + 4] == b'\xff' * 4:
        raise SystemExit('по 0x%05X пусто — это не расшифрованный дамп?' % res_start)
    th = bi.hdr(d, res_start)
    block = bytes(d[res_start:res_start + th['size']])

    print('дамп      : %s' % dump)
    print('app       : 0x%05X..0x%05X (size 0x%X)' % (0x2000, res_start, h['size']))
    print('tone-блок : 0x%05X..0x%05X (size 0x%X, attr 0x%02X)' % (
        res_start, res_start + th['size'], th['size'], th['attr']))

    # список файлов внутри блока (заголовки JLFS по 32 байта)
    p, files, last = th['off'], [], False
    while not last:
        e = bi.hdr(block, p)
        files.append((e['name'], e['size'], bytes(block[e['off']:e['off'] + 4])))
        last = (e['idx'] == 1)
        p += 32
        if len(files) > 300:
            raise SystemExit('слишком много файлов — не тот блок')
    print('файлов    : %d' % len(files))
    mp3 = sum(1 for n, s, _ in files if n.lower().endswith('.mp3'))
    for n, s, head in files:
        print('  %-20s %7d  %s' % (n, s, head.hex()))
    print('mp3       : %d' % mp3)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(block)
    print('записан   : %s (%d байт)' % (out, len(block)))
    print('SHA256    : %s' % hashlib.sha256(block).hexdigest().upper())
    print('\nсборка с ним:')
    print('  python tools\\build-image.py --app build\\app.bin --tone %s --out release\\os808-v160-rcsp-v50.bin --force' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())