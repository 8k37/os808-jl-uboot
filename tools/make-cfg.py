# -*- coding: utf-8 -*-
"""Сборка build/cfg_tool_os808.bin из штатного cfg_tool.bin V160.

Берёт cfg_tool.bin из ресурсов V160 (jl_isd.bin), меняет только имена:
  ID 101 - имена устройств (20 записей: OS-808, OS-808-2 .. OS-808-20);
  ID 103 - BLE-имя (OS-808).
Остальные записи (эквалайзер, громкости, ADC и т.д.) остаются штатными V160.
Пересчитывает crc записей. Результат - вход build-image.py --cfg.

Запуск:
    python tools\\make-cfg.py
    python tools\\make-cfg.py --name "MY-BOX" --out build\\cfg_tool_my.bin
"""
import argparse
import importlib.util
import struct
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))


def load_bi():
    spec = importlib.util.spec_from_file_location('bi', ROOT / 'tools' / 'build-image.py')
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    return bi


def parse_entries(blk):
    """cfg_tool.bin: u32 size-4, далее записи [crc u8][id:12|len:12 u24][data]."""
    if struct.unpack_from('<I', blk, 0)[0] != len(blk) - 4:
        raise SystemExit('cfg_tool.bin: неверный размер в заголовке')
    p, ents = 4, []
    while p + 4 <= len(blk):
        raw = blk[p + 1] | (blk[p + 2] << 8) | (blk[p + 3] << 16)
        iid, ln = raw & 0xFFF, raw >> 12
        if p + 4 + ln > len(blk):
            raise SystemExit('cfg_tool.bin: обрыв записи id=0x%X' % iid)
        ents.append((iid, bytes(blk[p + 4:p + 4 + ln])))
        p += 4 + ln
    if p != len(blk):
        raise SystemExit('cfg_tool.bin: разобрано 0x%X из 0x%X' % (p, len(blk)))
    return ents


def main():
    ap = argparse.ArgumentParser(description='cfg_tool.bin OS-808 из ресурсов V160')
    ap.add_argument('--name', default='OS-808', help='базовое имя (1..32 ASCII)')
    ap.add_argument('--count', type=int, default=20, help='сколько имён в ID 101')
    ap.add_argument('--v160', default=None, help='jl_isd.bin из SDK (по умолчанию стандартный V160)')
    ap.add_argument('--out', default=str(ROOT / 'build' / 'cfg_tool_os808.bin'))
    args = ap.parse_args()

    bi = load_bi()
    name = args.name.encode('ascii')
    if not 1 <= len(name) <= 32:
        raise SystemExit('имя должно быть 1..32 ASCII-символов')
    if not 1 <= args.count <= 20:
        raise SystemExit('--count: 1..20 (ID 101 в V160 допускает 20 имён)')

    v160 = Path(args.v160) if args.v160 else bi.DEFAULT_V160
    if not v160.is_file():
        raise SystemExit('нет jl_isd.bin: %s (укажи --v160 или задай JLSDK)' % v160)
    blocks, _, _ = bi.load_v160_resources(v160)
    if 'cfg_tool.bin' not in blocks:
        raise SystemExit('в %s нет блока cfg_tool.bin' % v160)
    h, blk = blocks['cfg_tool.bin']
    src = blk[h['off']:h['size']]

    ents = parse_entries(src)
    if 101 not in dict(ents) or 103 not in dict(ents):
        raise SystemExit('в cfg_tool.bin V160 нет записей 101/103')

    names = [name] + [name + b'-' + str(i).encode('ascii') for i in range(2, args.count + 1)]
    for n in names:
        if len(n) > 32:
            raise SystemExit('имя не влезает в 32 байта: %r' % n)
    # ID 101: count записей по 33 байта ([flag][name 32]), первая с flag=1
    recs = [bytes([1 if i == 0 else 0]) + n.ljust(32, b'\x00') for i, n in enumerate(names)]
    new101 = b''.join(recs) + b'\x00' * 33 * (20 - args.count)
    d101 = dict(ents)[101]
    if len(new101) != len(d101):
        raise SystemExit('ID 101: размер %d != %d в V160' % (len(new101), len(d101)))
    new103 = name.ljust(len(dict(ents)[103]), b'\x00')

    out = bytearray()
    for iid, data in ents:
        if iid == 101:
            data = new101
        elif iid == 103:
            data = new103
        crc = bi.crc16(data) & 0xFF
        out += bytes([crc]) + ((len(data) << 12) | iid).to_bytes(3, 'little') + data
    res = struct.pack('<I', len(out)) + bytes(out)

    # самопроверка тем же валидатором, что у build-image.py
    if name == b'OS-808':
        bi.cfg_check(res, 'cfg_tool_os808.bin')
    else:
        parse_entries(res)  # формат; своё имя cfg_check не пропустит намеренно

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(res)
    import hashlib
    print('записано: %s  %d байт  SHA256 %s' % (
        out_path, len(res), hashlib.sha256(res).hexdigest().upper()))
    print('имена (ID 101): %s' % ', '.join(n.decode('ascii') for n in names))


if __name__ == '__main__':
    main()
