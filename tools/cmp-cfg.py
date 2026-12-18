"""Сравнение cfg_tool.bin стока и V160 (по ID).

Сток: dumps/stock-br25-os808_*.dec.bin, блок cfg_tool.bin по адресу из ресурс-таблицы
      (см. docs/DUMP-ANALYSIS.md).
V160: fw-build/sdks/ac696x/SDK/... jl_isd.bin -> блок cfg_tool.bin.
Наш:  build/cfg_tool_os808.bin.

Формат: u32 size-4, далее записи [crc u8][id u8][len u8][data...].
"""
import sys, struct
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parent.parent

STOCK_CFG_OFF = 0x55858
STOCK_CFG_LEN = 912


def parse(b):
    out = {}
    p = 4
    while p + 3 <= len(b):
        crc, cid, ln = b[p], b[p + 1], b[p + 2]
        data = b[p + 3:p + 3 + ln]
        if len(data) != ln:
            break
        out[cid] = data
        p += 3 + ln
    return out


def load(path):
    return parse(Path(path).read_bytes())


def main():
    stock = load(ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin')
    # перечитать сток по правильному смещению блока
    raw = (ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin').read_bytes()
    stock = parse(raw[STOCK_CFG_OFF:STOCK_CFG_OFF + STOCK_CFG_LEN])

    v160_path = sorted((ROOT / 'fw-build').rglob('jl_isd.bin'))
    ours = load(ROOT / 'build' / 'cfg_tool_os808.bin')

    print('сток: %d ID, V160-наш: %d ID' % (len(stock), len(ours)))
    ids = sorted(set(stock) | set(ours))
    for cid in ids:
        s = stock.get(cid)
        o = ours.get(cid)
        mark = ' ' if s == o else '*'
        if s == o:
            print('%s %3d  %-24s == %s' % (mark, cid, s.hex() if s else '-', ''))
        else:
            print('%s %3d  сток=%-26s наш=%s' % (mark, cid, s.hex() if s else '(нет)', o.hex() if o else '(нет)'))


if __name__ == '__main__':
    main()
