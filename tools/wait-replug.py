# -*- coding: utf-8 -*-
"""Ждёт, пока JL-модуль ОТКЛЮЧИТСЯ от USB, а потом снова ПОДКЛЮЧИТСЯ.

Нужен, чтобы снять лог ПОСЛЕ того, как приложение отработает и пользователь
нажмёт кнопки, а не сразу после прошивки (когда чип ещё висит в UBOOT).

Код возврата 0 — модуль снова на месте, можно дампить.
"""
import sys
import time
from pathlib import Path

FL = Path(__file__).resolve().parent.parent / 'fw-build' / 'ac696n-kit' / 'flasher'
sys.path.insert(0, str(FL))
sys.path.insert(0, str(FL / 'uboot_tool'))

from jldevfind import find_jl_devices  # noqa: E402


def present():
    try:
        return len(find_jl_devices()) > 0
    except Exception:
        return False


def main():
    print('шаг 1: ждём отключения модуля...')
    # ждём, чтобы модуль ИСЧЕЗ
    t0 = time.time()
    while time.time() - t0 < 300:
        if not present():
            print('модуль отключён (%.0f c)' % (time.time() - t0))
            break
        time.sleep(1)
    else:
        print('модуль так и не отключился — продолжаю ждать подключения')

    print('шаг 2: ждём подключения модуля...')
    t0 = time.time()
    while time.time() - t0 < 900:
        if present():
            print('модуль подключён (%.0f c)' % (time.time() - t0))
            return 0
        time.sleep(1)
    print('модуль не появился за 900 с')
    return 1


if __name__ == '__main__':
    sys.exit(main())