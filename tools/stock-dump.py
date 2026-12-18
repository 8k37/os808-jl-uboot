"""
stock-dump.py - полный СТОКОВЫЙ дамп flash чипа JieLi BR25 (OS-808).

Не содержит своей реализации протокола: берёт проверенный класс Chip из
fw-build/ac696n-kit/flasher/jl_flasher.py (он же использует оригинальный
jl-uboot-tool). Это важно, потому что самодельные варианты уже дважды
ломались на деталях (размер блока загрузки лоадера, переоткрытие
дескриптора после mem_jump).

Порядок работы:
  1) ждёт том с прошивкой загрузчика (INQUIRY -> BR25 UBOOT1.00);
  2) если это UBOOT1.00, заливает br25loader.bin в RAM блоками по 512
     байт и прыгает в него (arg 0x0001 = SPI NOR) - как в jl_flasher.py;
  3) читает flash ID, из него размер (1 << (id & 0xFF));
  4) читает весь flash, пишет файл, считает SHA256 и число байт != 0xFF;
  5) с --verify перечитывает flash и сравнивает байт в байт.

Скрипт НИЧЕГО не пишет в flash: только команды чтения.

Запуск (python из .venv репозитория):
    python tools\\stock-dump.py
    python tools\\stock-dump.py --verify
    python tools\\stock-dump.py --out dumps\\other.bin --size 0x40000
"""

import sys, os, time, hashlib, argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent                    # os808-jl-uboot\tools
ROOT = HERE.parent                                        # os808-jl-uboot
FLASHER = ROOT / 'fw-build' / 'ac696n-kit' / 'flasher'
DUMPS = ROOT / 'dumps'

if not (FLASHER / 'jl_flasher.py').is_file():
    print('не найден jl_flasher.py: %s' % FLASHER)
    sys.exit(2)

sys.path.insert(0, str(FLASHER))

try:
    import jl_flasher as F
except Exception as e:
    print('не удалось импортировать jl_flasher: %s' % e)
    print('проверь пакеты: pyyaml, tqdm, crcmod, pycryptodomex')
    sys.exit(2)


def default_name():
    DUMPS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d_%H%M%S')
    return DUMPS / ('stock-br25-os808_%s.bin' % stamp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=None, help='куда писать (по умолчанию dumps\\stock-br25-os808_<дата>.bin)')
    ap.add_argument('--size', default=None, help='размер в байтах, 0x40000 и т.п.; иначе из flash ID')
    ap.add_argument('--verify', action='store_true', help='перечитать и сравнить байт в байт')
    ap.add_argument('--wait', type=int, default=180, help='сколько секунд ждать появления загрузчика')
    args = ap.parse_args()

    out = Path(args.out) if args.out else default_name()

    print('ожидаю модуль в режиме UBOOT (до %d с)...' % args.wait)
    print('если не находит: нажми BOOT на ESP32 и передёрни питание колонки')
    t0 = time.time()
    devs = []
    while time.time() - t0 < args.wait:
        devs = F.find_jl_devices()
        if devs:
            break
        print('\r  ждём %3d с ' % int(time.time() - t0), end='', flush=True)
        time.sleep(1)
    print()
    if not devs:
        print('загрузчик не появился за %d с' % args.wait)
        return 4
    for d in devs:
        print('найден: %s' % d['name'])

    chip = F.Chip()
    if not chip.connect():
        print('модуль не подключился')
        return 4

    try:
        print('')
        print('чип:        %s (%s)' % (chip.chip, chip.series))
        print('flash id:   0x%06X' % (chip.flash_id or 0))
        print('chip key:   %s' % (('0x%04X' % chip.key) if chip.key is not None else 'неизвестен'))

        if args.size:
            size = int(args.size, 0)
        else:
            size = chip.flash_size
        if not size:
            print('размер flash неизвестен - укажи --size')
            return 5
        print('размер:     0x%X (%d байт)' % (size, size))
        print('')

        t0 = time.time()
        data = chip.read(0, size, 'Стоковый дамп')
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)

        sha = hashlib.sha256(data).hexdigest().upper()
        nonff = sum(1 for b in data if b != 0xFF)

        print('')
        print('файл:       %s' % out)
        print('размер:     %d байт (%.1f с)' % (len(data), time.time() - t0))
        print('sha256:     %s' % sha)
        print('не 0xFF:    %d байт' % nonff)

        if len(data) != size:
            print('ОШИБКА: прочитано %d вместо %d байт' % (len(data), size))
            return 6
        if nonff < 1024:
            print('ВНИМАНИЕ: дамп почти пустой (всё 0xFF), что-то не так')
            return 3

        if args.verify:
            print('')
            back = chip.read(0, size, 'Проверка')
            if bytes(back) != bytes(data):
                bad = [i for i in range(size) if back[i] != data[i]]
                print('ОШИБКА: расхождение в %d байтах, первый по 0x%X' % (len(bad), bad[0]))
                return 7
            print('проверка:   совпадает байт в байт')

        print('')
        print('ГОТОВО. Стоковый дамп сохранён. В flash ничего не записано.')
        return 0
    finally:
        chip.close()


if __name__ == '__main__':
    sys.exit(main())
