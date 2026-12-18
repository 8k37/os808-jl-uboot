"""Патч OS-808 v11:
  1) board_ac696x_btbox.c: убрать весь debug-лог, оставить только amp PB5=0.
  2) audio_config.h: SYS_DEFAULT_TONE_VOL = 12 (40% от макс. 30).
  3) board cfg: MP3-декодер ENABLE (стоковые события - mp3), G729 DISABLE.
  4) build/tone_stock.bin: tone-блок из стокового дампа (mp3-события), без
     неиспользуемых режимов (music/fm/usb/linein/tws/am/sw).
  5) build-image.py: опция --tone <file> для подмены tone-блока.

Запуск:  python tools\patch-v11.py
"""
import re
import struct
import sys
from pathlib import Path

from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
C = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
CFG = SDK / r'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h'
AC = SDK / r'cpu\br25\audio_config.h'
BI = ROOT / 'tools' / 'build-image.py'
STOCK = ROOT / 'dumps' / 'stock-br25-os808_20261216_083623.dec.bin'
TONE_OUT = ROOT / 'build' / 'tone_stock.bin'

# ---------- 0. helpers from build-image ----------
import importlib.util
spec = importlib.util.spec_from_file_location('bi', BI)
bi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bi)

# ---------- 1. board: remove debug block, keep amp init ----------
b = C.read_bytes()
start = b.find(b'/* ================= OS-808')
end = b.find(b'static void board_devices_init(void)')
if start > 0 and end > start:
    AMP = (b'/* ================= OS-808 v11: amplifier enable ================= */\n'
           b'static void os808_amp_init(void)\n'
           b'{\n'
           b'    /* LTK5128D SD (MUTE) = PB5: high = quiet, low = playback */\n'
           b'    gpio_set_die(IO_PORTB_05, 1);\n'
           b'    gpio_set_pull_up(IO_PORTB_05, 0);\n'
           b'    gpio_set_pull_down(IO_PORTB_05, 0);\n'
           b'    gpio_set_direction(IO_PORTB_05, 0);\n'
           b'    gpio_set_output_value(IO_PORTB_05, 0);\n'
           b'}\n\n')
    b = b[:start] + AMP + b[end:]
    C.write_bytes(b)
    print('board: debug block removed, amp init PB5=0 kept')
else:
    print('board: debug block not found (already clean?)')

b = C.read_bytes()
if b'os808_debug_init();' in b:
    b = b.replace(b'os808_debug_init();', b'os808_amp_init();')
    C.write_bytes(b)
    print('board: call os808_debug_init -> os808_amp_init')

# ---------- 2. tone volume 40% (max 30 -> 12) ----------
a = AC.read_bytes()
a2, n = re.subn(rb'(#define SYS_DEFAULT_TONE_VOL\s+)10(//)', rb'\g<1>12\g<2>', a)
if n:
    AC.write_bytes(a2)
    print('audio_config: SYS_DEFAULT_TONE_VOL 10 -> 12 (40% of 30)')
else:
    print('audio_config: SYS_DEFAULT_TONE_VOL already patched?')

# ---------- 3. decoders: MP3 on, G729 off ----------
c = CFG.read_bytes()
c2, n1 = re.subn(rb'(#define TCFG_DEC_MP3_ENABLE\s+)DISABLE', rb'\g<1>ENABLE', c)
c3, n2 = re.subn(rb'(#define TCFG_DEC_G729_ENABLE\s+)ENABLE', rb'\g<1>DISABLE', c2)
CFG.write_bytes(c3)
print('cfg: MP3 %s, G729 %s' % ('ENABLE' if n1 else 'unchanged', 'DISABLE' if n2 else 'unchanged'))

# ---------- 4. stock tone block ----------
d = STOCK.read_bytes()
HDR0 = 0x2000
area = bi.hdr(d, HDR0)
res_start = HDR0 + area['size']
th = bi.hdr(d, res_start)
if not th['hcrc_ok'] or th['name'] != 'tone':
    raise SystemExit('stock: no tone block at 0x%X' % res_start)
tone = d[res_start:res_start + th['size']]

DROP = {'music.mp3', 'fm.mp3', 'usb.mp3', 'linein.mp3', 'tws.mp3',
        'tws_conn.mp3', 'tws_dconn.mp3', 'am.mp3', 'sw.mp3',
        '0.mp3', '1.mp3', '2.mp3', '3.mp3', '4.mp3', '5.mp3',
        '6.mp3', '7.mp3', '8.mp3', '9.mp3'}

ENTS = []
p = 0x20
while True:
    e = bi.hdr(tone, p)
    if not e['hcrc_ok']:
        raise SystemExit('stock tone: bad hcrc at 0x%X' % p)
    data = bytes(tone[e['off']:e['off'] + e['size']])
    if len(data) != e['size'] or bi.crc16(data) != e['dcrc']:
        raise SystemExit('stock tone: bad dcrc %r' % e['name'])
    if e['name'] not in DROP:
        ENTS.append((bytes(tone[p:p + 32]), data))
    p += 32
    if e['idx'] == 1:
        break

N = len(ENTS)
hdr_area = 0x20 + N * 32
off = hdr_area
hdrs = []
blobs = []
for i, (h, data) in enumerate(ENTS):
    nh = bytearray(h)
    struct.pack_into('<I', nh, 4, off)
    struct.pack_into('<I', nh, 8, len(data))
    struct.pack_into('<H', nh, 14, 1 if i == N - 1 else 0)
    bi.fix_hcrc(nh)
    hdrs.append(bytes(nh))
    blobs.append(data)
    off += len(data)

total = off
root = bytearray(tone[0:32])
struct.pack_into('<I', root, 8, total)
payload_len = total - 0x20
struct.pack_into('<H', root, 2, bi.crc16(bytes(root) + b''.join(hdrs) + b''.join(blobs)) if False else 0)
# соберём блок и посчитаем dcrc корректно
block = bytearray()
block += bytes(root)
for h in hdrs:
    block += h
for blob in blobs:
    block += blob
assert len(block) == total
rootdcrc = bi.crc16(bytes(block[0x20:]))
root2 = bytearray(tone[0:32])
struct.pack_into('<I', root2, 4, 0x20)
struct.pack_into('<I', root2, 8, total)
struct.pack_into('<H', root2, 2, rootdcrc)
bi.fix_hcrc(root2)
block[0:32] = root2

TONE_OUT.parent.mkdir(parents=True, exist_ok=True)
TONE_OUT.write_bytes(block)
bi.validate_jlfs_block(bytes(block), 'stock tone (trimmed)', is_dir=True)
kept = [bi.hdr(bytes(block), 0x20 + i * 32)['name'] for i in range(N)]
print('tone: %d файлов, %d байт -> %s' % (N, len(block), TONE_OUT))
print('      оставлены:', ', '.join(kept))

# ---------- 5. build-image.py: --tone ----------
t = BI.read_text(encoding='utf-8')
if '--tone' not in t:
    t = t.replace(
        "    ap.add_argument('--out', default=str(DEFAULT_OUT), help='куда сохранить образ')",
        "    ap.add_argument('--tone', default=None, help='внешний tone-блок (JLFS) вместо V160')\n"
        "    ap.add_argument('--out', default=str(DEFAULT_OUT), help='куда сохранить образ')")
    t = t.replace(
        "    tone_h, tone_blk = blocks['tone']\n",
        "    tone_h, tone_blk = blocks['tone']\n"
        "    if args.tone:\n"
        "        tone_blk = Path(args.tone).read_bytes()\n"
        "        tone_h = hdr(tone_blk, 0)\n")
    BI.write_text(t, encoding='utf-8')
    print('build-image.py: --tone option added')
else:
    print('build-image.py: --tone already present')
