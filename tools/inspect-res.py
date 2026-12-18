"""Инспекция ресурсов: какие файлы внутри блока tone (V160), и сравнение cfg_tool.bin.

Использование:
    python tools\\inspect-res.py            # список тонов + diff cfg по ID
"""
import sys, importlib.util
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))

spec = importlib.util.spec_from_file_location('bi', ROOT / 'tools' / 'build-image.py')
bi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bi)


def parse_cfg(blk):
    total = int.from_bytes(blk[0:4], 'little')
    off, ents = 4, {}
    while off + 4 <= len(blk):
        crc = blk[off]
        raw = blk[off + 1] | (blk[off + 2] << 8) | (blk[off + 3] << 16)
        iid, ln = raw & 0xFFF, raw >> 12
        ents[iid] = bytes(blk[off + 4:off + 4 + ln])
        off += 4 + ln
    return ents


def main():
    blocks, res_start, res_end = bi.load_v160_resources(bi.DEFAULT_V160)
    tone_h, tone_blk = blocks['tone']
    print('tone-блок: %d байт, attr=0x%02X' % (len(tone_blk), tone_h['attr']))
    p, last = tone_h['off'], False
    files = []
    while not last:
        e = bi.hdr(tone_blk, p)
        data = bytes(tone_blk[e['off']:e['off'] + e['size']])
        files.append((e['name'], e['size'], e['attr'], data[:4].hex()))
        last = (e['idx'] == 1)
        p += 32
        if len(files) > 200:
            break
    print('файлов в tone: %d' % len(files))
    for n, size, attr, head in files:
        print('  %-24s %6d byte attr=0x%02X head=%s' % (n, size, attr, head))

    # cfg_tool diff: сток vs наш
    raw = (ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin').read_bytes()
    stock = parse_cfg(raw[0x55858:0x55858 + 912])
    ours = parse_cfg((ROOT / 'build' / 'cfg_tool_os808.bin').read_bytes())
    print('\ncfg_tool: сток %d ID, наш %d ID' % (len(stock), len(ours)))
    for iid in sorted(set(stock) | set(ours)):
        s, o = stock.get(iid), ours.get(iid)
        same = '==' if s == o else '!='
        print('  ID %-4d %s сток=%-30s наш=%s' % (
            iid, same,
            (s.hex() if s is not None else '(нет)')[:60],
            (o.hex() if o is not None else '(нет)')[:60]))


if __name__ == '__main__':
    main()
