# -*- coding: utf-8 -*-
"""Очистка проекта: оставить только текущую сборку (v54) и стоковые материалы.

Что остаётся:
  release/os808-v160-rcsp-v54.bin          - последняя прошивка
  build/app.bin                            - app от v54
  build/tone_os808_mp3_v52.bin             - tone-блок, из которого собран v54
  build/tone_stock_mp3.bin                 - стоковые тоны (источник для make-tone-block)
  build/cfg_tool_os808.bin                 - DEFAULT_CFG для build-image.py
  build/tone-stock/                        - распакованные стоковые тоны
  dumps/stock-br25-os808_20261216_083623.bin       - СТОК (DEFAULT_STOCK)
  dumps/stock-br25-os808_20261216_083623.dec.bin   - сток расшифрованный (cmp-cfg)
  dumps/before-flash_20261218_014603.bin           - последний бэкап (v53)

Всё остальное (старые образы, старые бэкапы, логи, черновики) сначала
складывается в zip ВНЕ проекта, потом удаляется из проекта.

Запуск:  python tools\\cleanup-project.py [--apply]
Без --apply только показывает, что будет удалено.
"""
import sys
import time
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_DIR = ROOT.parent.parent / 'os808-archive'   # вне проекта: <Documents>\os808-archive

KEEP = {
    'build/app.bin',
    'build/tone_os808_mp3_v52.bin',
    'build/tone_stock_mp3.bin',
    'build/cfg_tool_os808.bin',
    'dumps/stock-br25-os808_20261216_083623.bin',
    'dumps/stock-br25-os808_20261216_083623.dec.bin',
}
KEEP_DIRS = ('build/tone-stock',)


def _latest(pattern, folder):
    """Самый свежий файл по маске: сортировка по номеру версии / метке времени."""
    import re

    def key(p):
        m = re.search(r'-v(\d+)\.bin$', p.name)
        if m:
            return (0, int(m.group(1)))
        m = re.search(r'(\d{8}_\d{6})', p.name)
        if m:
            return (1, int(m.group(1)))
        return (2, os_name_key(p))

    def os_name_key(p):
        return ''.join(ch for ch in p.name if ch.isdigit())

    files = sorted((ROOT / folder).glob(pattern), key=key)
    return files[-1] if files else None


def keep_extra():
    """Текущая сборка и последний бэкап определяются автоматически,
    поэтому скрипт можно гонять после каждой прошивки."""
    extra = set()
    rel_bin = _latest('os808-v160-rcsp-v*.bin', 'release')
    if rel_bin:
        extra.add(rel(rel_bin))
    bak = _latest('before-flash_*.bin', 'dumps')
    if bak:
        extra.add(rel(bak))
    return extra


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def collect():
    out = []
    keep = set(KEEP) | keep_extra()
    for sub in ('release', 'build', 'dumps'):
        base = ROOT / sub
        if not base.is_dir():
            continue
        for p in sorted(base.rglob('*')):
            if not p.is_file():
                continue
            r = rel(p)
            if r in keep:
                continue
            if any(r.startswith(d + '/') for d in KEEP_DIRS):
                continue
            out.append(p)
    return out


def main():
    apply = '--apply' in sys.argv
    files = collect()
    total = sum(p.stat().st_size for p in files)
    print('К удалению: %d файлов, %.1f МБ' % (len(files), total / 1e6))
    for p in files[:12]:
        print('   ', rel(p))
    if len(files) > 12:
        print('    ... и ещё %d' % (len(files) - 12))

    if not apply:
        print('\n(пробный прогон; для удаления добавить --apply)')
        return

    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d_%H%M%S')
    zip_path = ARCHIVE_DIR / ('os808-old-builds_%s.zip' % stamp)
    print('\nархив: %s' % zip_path)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in files:
            z.write(p, rel(p))
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        n = len(z.namelist())
    if bad:
        raise SystemExit('архив битый: %s' % bad)
    print('проверка архива: %d записей, OK, %.1f МБ' % (n, zip_path.stat().st_size / 1e6))

    removed = 0
    for p in files:
        try:
            p.unlink()
            removed += 1
        except Exception as e:
            print('НЕ УДАЛЁН %s: %s' % (rel(p), e))
    print('удалено: %d файлов (%.1f МБ)' % (removed, total / 1e6))

    print('\nОсталось:')
    for p in sorted(ROOT.rglob('*')):
        if p.is_file() and p.relative_to(ROOT).parts[0] in ('release', 'build', 'dumps'):
            print('   %-60s %9d' % (rel(p), p.stat().st_size))


main()