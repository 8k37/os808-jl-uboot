"""Сборка tone-блока OS-808 из СТОКОВЫХ звуков (stock mp3 -> G729 .wtg).

Зачем: в образе сейчас тоны из донорского SDK V160 (роботные "бипы").
Стоковые звуки OS-808 — mp3, но MP3-декодер +21 КБ и не влезает/падал.
Наш декодер умеет G729 (расширение .wtg), поиск тонов идёт по имени
`tone/<name>.*`, поэтому просто кладём в блок те же имена, но с данными
"стоковый mp3, перекодированный в G729A".

Пайплайн:
  stock mp3 --ffmpeg--> pcm s16le 8k mono --libg729a.dll--> 10-байтные кадры

Сохраняем порядок/имена/index.idx блока V160 (index.idx — только список имён,
хэши от имён, данные файлов в нём не участвуют). Файлы, которых нет в стоке
(paired, record, rtc, pc), остаются из V160.

Запуск:
    python tools\\make-tone-stock.py [--ffmpeg PATH] [--out build\\tone_stock_wtg.bin]
"""
import argparse
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
STOCK = ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin'
CONV = ROOT / 'toneconv'
WORK = ROOT / 'build' / 'tone-stock'
DEFAULT_OUT = ROOT / 'build' / 'tone_stock_wtg.bin'

sys.path.insert(0, str(CONV))


def load_bi():
    spec = importlib.util.spec_from_file_location('bi', ROOT / 'tools' / 'build-image.py')
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    return bi


def stock_tone_files(bi):
    """Все файлы tone-блока из стокового дампа: {имя_без_расширения: bytes}."""
    d = STOCK.read_bytes()
    area = bi.hdr(d, 0x2000)
    res = 0x2000 + area['size']
    th = bi.hdr(d, res)
    if not th['hcrc_ok'] or th['name'] != 'tone':
        raise SystemExit('нет tone-блока в стоковом дампе')
    tone = d[res:res + th['size']]
    out = {}
    p = 0x20
    while True:
        e = bi.hdr(tone, p)
        if not e['hcrc_ok']:
            raise SystemExit('stock tone: bad hcrc @0x%X' % p)
        data = bytes(tone[e['off']:e['off'] + e['size']])
        if bi.crc16(data) != e['dcrc']:
            raise SystemExit('stock tone: bad dcrc %s' % e['name'])
        stem, dot, ext = e['name'].rpartition('.')
        if stem == 'index':
            p += 32
            if e['idx'] == 1:
                break
            continue
        out[stem if dot else e['name']] = (e['name'], data)
        p += 32
        if e['idx'] == 1:
            break
    return out


def mp3_to_g729(ffmpeg, mp3_path, out_wtg):
    cmd = [ffmpeg, '-v', 'error', '-i', str(mp3_path),
           '-f', 's16le', '-acodec', 'pcm_s16le', '-ac', '1', '-ar', '8000',
           '-af', 'volume=-1dB', '-']
    pcm = subprocess.run(cmd, capture_output=True)
    if pcm.returncode != 0:
        raise SystemExit('ffmpeg failed: %s' % pcm.stderr.decode('utf-8', 'replace')[:300])
    pcm = pcm.stdout
    import g729a
    g729a.g729a_lib_path = str(CONV / 'libg729a.dll')
    enc = g729a.G729Aencoder()
    out = bytearray()
    for i in range(0, len(pcm), 160):
        fr = pcm[i:i + 160]
        if len(fr) < 160:
            fr = fr + b'\x00' * (160 - len(fr))
        out += enc.process(bytearray(fr))
    out_wtg.write_bytes(bytes(out))
    return len(pcm), len(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ffmpeg', default='ffmpeg', help='путь к ffmpeg (по умолчанию — из PATH)')
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    args = ap.parse_args()

    ff = shutil.which(args.ffmpeg) if os.sep not in args.ffmpeg and '/' not in args.ffmpeg else None
    ffmpeg = Path(ff or args.ffmpeg)
    if not ffmpeg.exists():
        raise SystemExit('нет ffmpeg: %s' % ffmpeg)

    bi = load_bi()
    WORK.mkdir(parents=True, exist_ok=True)

    stock = stock_tone_files(bi)
    print('сток: %d файлов (%s)' % (len(stock), ', '.join(sorted(stock))))

    blocks, _, _ = bi.load_v160_resources(bi.DEFAULT_V160)
    tone_h, v160 = blocks['tone']

    # --- разобрать блок V160 в список (заголовок32, имя, данные) ---
    ents = []
    p = 0x20
    while True:
        e = bi.hdr(v160, p)
        data = bytes(v160[e['off']:e['off'] + e['size']])
        ents.append([bytes(v160[p:p + 32]), e['name'], data])
        p += 32
        if e['idx'] == 1:
            break
    print('V160: %d файлов, %d байт' % (len(ents), len(v160)))

    # --- конвертировать всё, что есть в стоке ---
    total_mp3 = total_wtg = 0
    replaced = []
    for ent in ents:
        name = ent[1]
        stem = name.rsplit('.', 1)[0]
        if stem not in stock:
            continue
        sname, sdata = stock[stem]
        mp3_path = WORK / sname
        mp3_path.write_bytes(sdata)
        wtg_path = WORK / (stem + '.wtg')
        n_pcm, n_wtg = mp3_to_g729(ffmpeg, mp3_path, wtg_path)
        ent[2] = wtg_path.read_bytes()
        total_mp3 += len(sdata)
        total_wtg += len(ent[2])
        replaced.append('%s: %d mp3 -> %d wtg (%.2f s)' % (stem, len(sdata), n_wtg, n_pcm / 16000))
    print('сконвертировано %d файлов, mp3 %d -> wtg %d байт' % (len(replaced), total_mp3, total_wtg))
    for r in replaced:
        print('  ', r)

    # --- добавить звуки, которых нет в V160, но которые прошивка ищет ---
    # tone_index[] -> tone/vol_max.* (IDEX_TONE_MAX_VOL). В V160 его нет,
    # поэтому "максимальная громкость" сейчас играет встроенный синус.
    have = {e[1].rsplit('.', 1)[0] for e in ents}
    tpl = next(e[0] for e in ents if e[1].startswith('bt.'))
    for extra in ('vol_max',):
        if extra in have or extra not in stock:
            continue
        sname, sdata = stock[extra]
        mp3_path = WORK / sname
        mp3_path.write_bytes(sdata)
        wtg_path = WORK / (extra + '.wtg')
        n_pcm, n_wtg = mp3_to_g729(ffmpeg, mp3_path, wtg_path)
        h = bytearray(tpl)
        h[16:32] = (extra + '.wtg').encode().ljust(16, b'\x00')[:16]
        ents.append([bytes(h), extra + '.wtg', wtg_path.read_bytes()])
        total_mp3 += len(sdata)
        total_wtg += n_wtg
        print('  + %s: %d mp3 -> %d wtg (%.2f s) — не было в V160' % (extra, len(sdata), n_wtg, n_pcm / 16000))

    # --- пересобрать JLFS-блок (порядок и имена как в V160) ---
    N = len(ents)
    off = 0x20 + N * 32
    hdrs, blobs = [], []
    for i, (h, name, data) in enumerate(ents):
        nh = bytearray(h)
        struct.pack_into('<I', nh, 4, off)
        struct.pack_into('<I', nh, 8, len(data))
        struct.pack_into('<H', nh, 2, bi.crc16(data))
        struct.pack_into('<H', nh, 14, 1 if i == N - 1 else 0)
        bi.fix_hcrc(nh)
        hdrs.append(bytes(nh))
        blobs.append(data)
        off += len(data)

    total = off
    block = bytearray(v160[0:32])  # корневой заголовок (имя tone, attr и т.п.)
    for h in hdrs:
        block += h
    for b in blobs:
        block += b
    assert len(block) == total
    root = bytearray(v160[0:32])
    struct.pack_into('<I', root, 4, 0x20)
    struct.pack_into('<I', root, 8, total)
    struct.pack_into('<H', root, 2, bi.crc16(bytes(block[0x20:])))
    bi.fix_hcrc(root)
    block[0:32] = root

    bi.validate_jlfs_block(bytes(block), 'tone_stock_wtg', is_dir=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(bytes(block))
    print('OK: tone-блок %d байт -> %s' % (len(block), out))


if __name__ == '__main__':
    main()