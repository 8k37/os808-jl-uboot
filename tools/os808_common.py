# -*- coding: utf-8 -*-
"""Общие пути OS-808 без абсолютных путей и имён пользователя.

По умолчанию всё берётся из репозитория:
  SDK        fw-build/sdks/ac696x/SDK          (переопределяется переменной JLSDK)
  TOOLCHAIN  fw-build/ac696n-kit/toolchain/JL/pi32 (переопределяется JL_TOOLCHAIN)
  DUMPS      dumps/
  BUILD      build/
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DUMPS = ROOT / 'dumps'
BUILD = ROOT / 'build'
FW_KIT = ROOT / 'fw-build' / 'ac696n-kit'
SDK = Path(os.environ.get('JLSDK') or (ROOT / 'fw-build' / 'sdks' / 'ac696x' / 'SDK'))
TOOLCHAIN = Path(os.environ.get('JL_TOOLCHAIN') or
                 (FW_KIT / 'toolchain' / 'JL' / 'pi32'))


def find_stock(dec=False, required=True):
    """Последний стоковый дамп OS-808 в dumps/ (сырой или *.dec.bin)."""
    if dec:
        files = sorted(p for p in DUMPS.glob('stock-*.dec.bin') if p.is_file())
    else:
        files = sorted(p for p in DUMPS.glob('stock-*.bin')
                       if p.is_file() and not p.name.endswith('.dec.bin'))
    if not files:
        if not required:
            return None
        if dec:
            raise SystemExit('не найден расшифрованный сток: dumps/stock-*.dec.bin '
                             '(сними tools/stock-dump.py и расшифруй tools/decrypt-dump.py)')
        raise SystemExit('не найден стоковый дамп: dumps/stock-*.bin '
                         '(сними tools/stock-dump.py)')
    return files[-1]


def require_sdk():
    if not SDK.is_dir():
        raise SystemExit('SDK не найден: %s\n'
                         'выполни tools/setup-fw-build.ps1 или задай JLSDK' % SDK)
    return SDK
