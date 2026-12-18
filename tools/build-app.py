#!/usr/bin/env python3
"""
build-app.py - сборка build/app.bin из sdk.elf (AC696N_V160, BR25).

Повторяет то, что делает SDK-шный cpu\\br25\\tools\\download.bat, но БЕЗ запуска
download.bat (он в конце вызывает isd_download и лезет в чип):
  llvm-objcopy -O binary -j <section> sdk.elf <name>.bin
  remove_tailing_zeros -i <name>o.bin -o <name>.bin -mark ff   (для overlay_*)
  copy /b text.bin+data.bin+data_code.bin+aec.bin+wav.bin+ape.bin+flac.bin+
          m4a.bin+amr.bin+dts.bin+fm.bin+mp3.bin+wma.bin app.bin

Запуск:
  python tools\\build-app.py
  python tools\\build-app.py --elf <SDK>\\cpu\\br25\\tools\\sdk.elf --out build\\app.bin --force
"""

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from os808_common import SDK, TOOLCHAIN
HERE = Path(__file__).resolve().parent                 # os808-jl-uboot\tools
ROOT = HERE.parent                                     # os808-jl-uboot
DEFAULT_ELF = SDK / r'cpu\br25\tools\sdk.elf'
DEFAULT_OUT = ROOT / 'build' / 'app.bin'
OBJCOPY = TOOLCHAIN / r'bin\llvm-objcopy.exe'
REMOVE_TZ = SDK / r'cpu\br25\tools\remove_tailing_zeros.exe'

# порядок как в download.bat: (имя в download.bat, секция ELF, обрабатывать remove_tailing_zeros)
PARTS = [
    ('text',      '.text',          False),
    ('data',      '.data',          False),
    ('data_code', '.data_code',     False),
    ('aec',       '.overlay_aec',   True),
    ('wav',       '.overlay_wav',   True),
    ('ape',       '.overlay_ape',   True),
    ('flac',      '.overlay_flac',  True),
    ('m4a',       '.overlay_m4a',   True),
    ('amr',       '.overlay_amr',   True),
    ('dts',       '.overlay_dts',   True),
    ('fm',        '.overlay_fm',    True),
    ('mp3',       '.overlay_mp3',   True),
    ('wma',       '.overlay_wma',   True),
]


def run(cmd, cwd):
    r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit('команда упала (%d): %s\n%s\n%s' % (
            r.returncode, ' '.join(map(str, cmd)), r.stdout, r.stderr))
    return r


def main():
    ap = argparse.ArgumentParser(description='Сборка app.bin из sdk.elf (без прошивки)')
    ap.add_argument('--elf', default=str(DEFAULT_ELF))
    ap.add_argument('--out', default=str(DEFAULT_OUT))
    ap.add_argument('--force', action='store_true', help='перезаписать выходной файл')
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

    elf = Path(args.elf).resolve()
    out = Path(args.out).resolve()
    if not elf.exists():
        raise SystemExit('нет ELF: %s' % elf)
    if out.exists() and not args.force:
        raise SystemExit('файл %s уже существует - укажи --force' % out)
    for tool in (OBJCOPY, REMOVE_TZ):
        if not tool.exists():
            raise SystemExit('нет инструмента: %s' % tool)

    total = bytearray()
    report = []
    with tempfile.TemporaryDirectory(prefix='os808-app-') as td:
        tdir = Path(td)
        # инструменты JieLi не понимают кириллицу в путях - копируем ELF в ASCII-временную папку
        elf_copy = tdir / 'sdk.elf'
        shutil.copyfile(elf, elf_copy)
        for name, sec, trim in PARTS:
            raw = tdir / (name + '_raw.bin')
            run([str(OBJCOPY), '-O', 'binary', '-j', sec, str(elf_copy), str(raw)], tdir)
            if trim:
                dst = tdir / (name + '.bin')
                run([str(REMOVE_TZ), '-i', str(raw), '-o', str(dst), '-mark', 'ff'], tdir)
                data = dst.read_bytes()
            else:
                data = raw.read_bytes()
            report.append((name, sec, len(data)))
            total += data

    sha = hashlib.sha256(bytes(total)).hexdigest().upper()
    print('sdk.elf : %s' % elf)
    for name, sec, ln in report:
        print('  %-10s %-16s %8d байт (0x%X)' % (name, sec, ln, ln))
    print('app.bin : %d байт (0x%X)' % (len(total), len(total)))
    print('SHA256  : %s' % sha)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(bytes(total))
    print('записан : %s' % out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
