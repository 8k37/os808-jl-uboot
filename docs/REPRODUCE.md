# OS-808: как повторить всё с нуля

Практическое руководство: от чистой Windows и стоковой колонки до прошитой
кастомной версии, бэкапа, отката и диагностики.
Дополняет `docs/FINAL.md` (итоговая сводка) и `docs/CONFIG.md` (что
настроено).

**Состояние на 18.12.2026 (v54):** прошита **v54**
(`release/os808-v160-rcsp-v54.bin`, SHA256 `630B96FA…`) — чёрный ящик
выключен (`OS808_LOG_ON 0`). Полностью подтверждена владельцем **v52** (BT,
тоны, EQ, bass/treble, кнопки, два телефона, заряд на телефоне, звонок в
телефоне, без сброса при подключении). v53 — анти-поп при включении, v54 —
логирование выключено; обе прошиты, результат проверки владельцем ещё не
зафиксирован.

---

## 0. TL;DR — весь цикл одной страницей

```powershell
# переменные (команды выполняются в PowerShell из корня клона репозитория)
$R   = (Get-Location).Path                       # корень репозитория
$SDK = "$R\fw-build\sdks\ac696x\SDK"             # SDK AC696N_V160
$TC  = "$R\fw-build\ac696n-kit\toolchain\JL\pi32"  # тулчейн JieLi
$py  = "$R\.venv\Scripts\python.exe"
$env:JLSDK = $SDK
$env:JL_TOOLCHAIN = $TC

# 0) патчи исходников SDK (на чистом SDK — все по порядку, §4:
#    tools\apply-patches.ps1; уже пропатченный до v54 SDK пропускает)
& "$R\tools\apply-patches.ps1"

# 1) после правки ЛЮБОГО .h — снести объектники
Get-ChildItem "$SDK\objs" -Recurse -Filter *.o | Remove-Item -Force

# 2) сборка SDK
$env:PATH = "$TC\bin;$SDK\tools\utils;$SDK\cpu\br25\tools;" + $env:PATH
Set-Location $SDK
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" pre_build
Remove-Item cpu\br25\tools\sdk.elf -ErrorAction SilentlyContinue
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" cpu/br25/tools/sdk.elf -j8

# 3) app.bin + образ 512 КБ (актуальный tone-блок v52, VM из стока)
& $py "$R\tools\build-app.py" --force
& $py "$R\tools\build-image.py" --app "$R\build\app.bin" --tone "$R\build\tone_os808_mp3_v52.bin" --out "$R\release\os808-v160-rcsp-vNN.bin" --keep-vm --force

# 4) прошивка (колонка должна быть в UBOOT и подключена по USB)
& $py "$R\tools\flash-new.py" --image "$R\release\os808-v160-rcsp-vNN.bin" --write --wait 180

# 5) ПОСЛЕ ПРОШИВКИ: передёрнуть питание вручную (USB не помогает)

# 6) снять лог чёрного ящика (без --write = только чтение + бэкап)
#    ВНИМАНИЕ: с v54 запись лога выключена (OS808_LOG_ON 0) — как включить, §6
& $py "$R\tools\flash-new.py" --wait 90
& $py "$R\tools\read-blackbox.py" "$R\dumps\before-flash_<дата>.bin"
```

> На чистом клоне сначала нужны `.venv`, `fw-build/` и стоковый дамп своей
> колонки — это §2.1. Без них шаги 0–3 не запустятся.

---

## 1. Железо и доступ к чипу

| Что | Значение |
|---|---|
| SoC | JieLi **BR25 = AC696N**, arch pi32v2, chip key **0x3496** |
| Flash | 512 КБ (524288), ID CD6013 |
| Корпус | **AC6965A, QFN24** (`docs/AC6965A_diagram_EN.pdf`) |
| Плата | OS-808 / `HS-BY-F10_V2.0` |
| Усилитель | LTK5128D (U1/U3), pin 1 = SD (shutdown), он же **MUTE** |
| UART | **нет** — диагностика только flash/BT/LED |
| Зарядка | отдельная микросхема (встроенный зарядник BR25 выключен) |

**Правила, которые нельзя нарушать:**

1. **Не жечь chip key.** Работаем только с образом под `0x3496`.
2. **Не писать во flash без бэкапа.** `flash-new.py --write` сам снимает
   `dumps\before-flash_<дата>.bin` и сверяет vendor-блок и BTIF (MAC) с эталоном;
   если они отличаются — отказывается писать.
3. Vendor-блок `0x1000..0x1FFF` и BTIF `0x7E000..0x7F000` не трогаем.
4. Reset-loop не смертелен: чип всё равно виден в UBOOT, откат образом работает.

**Вход в UBOOT.** Чип поднимается как USB-устройство, если на `DP`/`DM` подать
импульс при включении (Arduino `jl_uboot_pulse.ino`, ESP32-C3 `esp32c3-jl-uboot/`
GPIO4→DP, GPIO5→DM, GND→GND). Кабель: зелёный→DP, белый→DM, чёрный→GND,
VBUS не подключать. Подробности — `docs/first-stage/README.md`,
`docs/first-stage/QUICKSTART.md`, `docs/UBOOT-AND-DUMP.md`.

---

## 2. Рабочее окружение

| Компонент | Путь / версия |
|---|---|
| Проект | корень клона репозитория (`$R`) |
| SDK | `$SDK` = `fw-build\sdks\ac696x\SDK` (AC696N_V160) или путь из `%JLSDK%` |
| Toolchain | `$TC` = `fw-build\ac696n-kit\toolchain\JL\pi32` (`%JL_TOOLCHAIN%`), бинарники в `bin` (LLVM 4.0.1: `llvm-objcopy`, f59/f95 ar/ld) |
| make | `fw-build\ac696n-kit\toolchain\make\mingw32-make.exe` (GNU Make 4.4.1) |
| Python | `$py` = `.venv\Scripts\python.exe` (Python 3.10+; проверено на 3.14.8) |
| Python-пакеты | `requirements.txt`: `pyyaml`, `tqdm`, `crcmod`, `pycryptodomex` |
| Флешер | `fw-build\ac696n-kit\flasher` (`jl_flasher.py`) + `fw-build\ac696n-kit\tools\jlimg.py` |
| Сток | свой дамп `dumps\stock-br25-os808_<дата>.bin` и его расшифровка `.dec.bin` |

Проверка окружения:

```powershell
& $py -c "import yaml,tqdm,crcmod; from Cryptodome.Cipher import AES; print('ok')"
Test-Path "$TC\bin\llvm-objcopy.exe"
Test-Path "$SDK\cpu\br25\tools\sdk.elf"
```

Python из System32/Store **не подходит** — нужен именно venv из корня
репозитория (в нём стоят пакеты флешера). Кириллица в путях: `build-app.py` сам
копирует ELF в ASCII-временную папку, но команды лучше запускать из `$SDK`/`$R`,
а не из путей с пробелами.

### 2.1 Подготовка с нуля (чего нет в репозитории)

В git не входят SDK, тулчейн, флешер, стоковый дамп и собранные файлы. Один раз
после клона нужно сделать так:

**1. Python-окружение** (из корня репозитория):

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**2. SDK и тулчейн в `fw-build/`** (каталог в `.gitignore`):

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\setup-fw-build.ps1
```

Скрипт делает sparse-клон (нужен `git` в `PATH`):

| Папка | Источник | Что берётся |
|---|---|---|
| `fw-build\sdks\ac696x\SDK` | [swl746584785/AC6966-LOCK](https://github.com/swl746584785/AC6966-LOCK) | SDK AC696N_V160 (`apps`, `cpu`, `include_lib`, `tools`, `Makefile`) |
| `fw-build\ac696n-kit` | [kaustuv90/JieLi-AC696N-Custom-Firmware](https://github.com/kaustuv90/JieLi-AC696N-Custom-Firmware) | `toolchain\` (JieLi pi32 + `make`), `flasher\` (`jl_flasher.py`), `tools\` (`jlimg.py`), `docs\` |

Можно скачать вручную в те же папки. Свой путь к SDK/тулчейну задаётся
переменными `JLSDK` / `JL_TOOLCHAIN` (их читают `tools\*.py`), но `flasher` и
`tools\jlimg.py` скрипты ищут в `fw-build\ac696n-kit\`.

**3. Стоковый дамп своей колонки** (эталон для vendor/BTIF/VM и источник тонов):

```powershell
# колонка в UBOOT (вход — docs\UBOOT-AND-DUMP.md)
& $py "$R\tools\stock-dump.py" --wait 170 --verify    # -> dumps\stock-br25-os808_<дата>.bin
& $py "$R\tools\decrypt-dump.py" "$R\dumps\stock-br25-os808_<дата>.bin"
# -> dumps\stock-br25-os808_<дата>.dec.bin
```

Эталонный дамп автора (`dumps\stock-br25-os808_20261216_083623.bin`, SHA256
`8E022D4C…`) в репозиторий не входит. У другого экземпляра колонки отличается
BT MAC в BTIF, поэтому полный SHA256 дампа не совпадёт — при сборке из своего
стока передавайте `--stock <свой дамп> --skip-stock-sha` (§3.3).

**4. Tone-блок и `cfg_tool.bin`** (из своего стока и SDK):

```powershell
# полный стоковый tone-блок (75408 б, 28 mp3) -> build\tone_stock_mp3.bin
& $py "$R\tools\extract-stock-tone.py" --dump "$R\dumps\stock-br25-os808_<дата>.dec.bin"
# компактный блок v52 (7 файлов, 23968 б) -> build\tone_os808_mp3_v52.bin
& $py "$R\tools\make-tone-block.py" --keep power_on power_off bt_conn bt_dconn low_power vol_max vol_mute `
    --out "$R\build\tone_os808_mp3_v52.bin"
# cfg_tool.bin с именем OS-808 (889 б) -> build\cfg_tool_os808.bin
& $py "$R\tools\make-cfg.py"
```

**5. Патчи SDK** — все скрипты `tools\patch-vNN.py` по возрастанию номера
(только на чистый SDK):

```powershell
& "$R\tools\apply-patches.ps1"     # на SDK с меткой v54 ничего не делает
```

После этого — §3 «Сборка». Если стоковый дамп другой (не эталонный), команда
`build-image.py` в §3.3 дополняется `--stock "$R\dumps\stock-...bin" --skip-stock-sha`.

---

## 3. Сборка

Порядок жёсткий: **SDK → app.bin → образ**. Образ собирается из `app.bin` +
штатных ресурсов V160 (`standard/jl_isd.bin`: tone-блок, `cfg_tool.bin`,
`eq_cfg_hw.bin`).

### 3.1 SDK

```powershell
$env:PATH = "$TC\bin;$SDK\tools\utils;$SDK\cpu\br25\tools;" + $env:PATH
Set-Location $SDK
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" pre_build
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" cpu/br25/tools/sdk.elf -j8
```

- Инкрементальная сборка после правки **только `.c`** работает нормально.
- **Make не отслеживает зависимости от `.h`.** После правки любого заголовка
  (`*_cfg.h`, `*.h`) удалить `$SDK\objs\**\*.o` (476 файлов), иначе
  получите старый объектник и «ничего не изменилось».
- **`sdk.ld` генерируется из `cpu/br25/sdk_ld.c` только в `pre_build`**
  (`cc -D__LD__ -E -P cpu/br25/sdk_ld.c -o cpu/br25/sdk.ld`). После правки
  `sdk_ld.c`: `make pre_build` → удалить `cpu/br25/tools/sdk.elf` →
  `make cpu/br25/tools/sdk.elf -j8`, иначе линкуется старый `sdk.ld`.
- **`cpu/br25/sdk_used_list.used` тоже обновляется в `pre_build`.** После
  правки `.h`, включающей/выключающей модуль (`TCFG_DEC_MP3_ENABLE` и т.п.),
  без `make pre_build` нужный символ (например `mp3_decoder`) не попадёт в
  ELF — признак: `app.bin` почти не изменился (см. §8.1).
- `-j8` иногда гоняет гонку на общих файлах — при странной ошибке повторить
  сборку без `-j` или ещё раз с `-j8`.
- Долгая сборка (~5–15 мин с нуля) — запускать в фоне и не поллить.

### 3.2 app.bin

```powershell
& $py "$R\tools\build-app.py" --force
```

Скрипт повторяет `cpu\br25\tools\download.bat`: `llvm-objcopy` по секциям
(`.text .data .data_code` + overlay aec/wav/ape/flac/m4a/amr/dts/fm/mp3/wma),
`remove_tailing_zeros` для overlay, склейка в `build\app.bin`.
Ориентир: **v54 — 383778 б (0x5DB22)**; v52 — 384354 б (0x5DD62, правка
раскладки RAM дала +0 к `.text` в v52, далее v53/v54 меняли код).

### 3.3 Образ

```powershell
& $py "$R\tools\build-image.py" --app "$R\build\app.bin" --tone "$R\build\tone_os808_mp3_v52.bin" `
    --out "$R\release\os808-v160-rcsp-v54.bin" --keep-vm --force
```

- `--force` нужен, если файл уже есть (иначе «уже существует»).
- `--keep-vm` — оставить VM из стока/текущего (по умолчанию VM заливается FF,
  т.е. все настройки/сопряжения сбрасываются).
- `--tone <файл>` — подменить tone-блок. **Актуально:**
  `build\tone_os808_mp3_v52.bin` (7 mp3, 23968 б, §8.1). Без `--tone` берётся
  штатный V160-блок `.wtg` — для v51+ это не то, что нужно.
- `--cfg <файл>` — `cfg_tool.bin` с именем OS-808 (по умолчанию
  `build\cfg_tool_os808.bin`, делается `tools\make-cfg.py`).
- `--stock <файл>` — эталонный стоковый дамп (по умолчанию
  `dumps\stock-br25-os808_20261216_083623.bin` из §2.1).
- `--skip-stock-sha` — нужен, если ваш стоковый дамп не совпадает по SHA256 с
  эталонным (другой экземпляр колонки → другой BT MAC в BTIF). Для эталонного
  дампа автора не нужен; остальные проверки образа выполняются всегда.

### 3.4 Что получается

| Артефакт | Путь | Размер |
|---|---|---|
| ELF | `$SDK\cpu\br25\tools\sdk.elf` | — |
| app | `$R\build\app.bin` | v54: 383778 б |
| tone-блок | `$R\build\tone_os808_mp3_v52.bin` | 23968 б |
| образ | `$R\release\os808-v160-rcsp-vNN.bin` | ровно 524288 |

Карта образа:

```
0x00000..0x00FFF  FF
0x01000..0x01FFF  vendor-блок (из стока, не трогаем)
0x02000..0x0209F  заголовки размещения (app_area_head, app.bin, VM, PRCT, BTIF)
0x02100..         app.bin
...               ресурсы: tone + cfg_tool.bin + eq_cfg_hw.bin (JLFS)
0x68FE0..0x69000  runtime-параметры (из стока)
0x69000..0x7E000  VM (по умолчанию FF)
0x7E000..0x7F000  BTIF = BT MAC (из стока, не трогаем)
0x7F000..0x7FFFF  чёрный ящик (при прошивке стирается)
```

---

## 4. Патчи SDK (как мы это делаем)

Все изменения — **байтовые скрипты** `tools\patch-vNN.py`, а не правка файлов
редактором. Причины:

- часть файлов SDK в **GBK + CRLF** (`bt.c`, `smartbox_eq_setting.c`,
  `eq_config.c`) — текстовый редактор ломает кодировку/переводы строк;
- скрипт ставит метку `OS808 vNN`; часть скриптов повторный запуск
  распознаёт, но не все — старые патчи поверх нового SDK запускать нельзя
  (они перезаписывают блоки своими версиями). Для всего цикла сразу —
  `tools\apply-patches.ps1` на чистом SDK;
- скрипт проверяет, что якорь встречается **ровно один раз** — защита от
  «пропатчил не ту строку».

Шаблон:

```python
import sys
from pathlib import Path
from os808_common import SDK
sys.stdout.reconfigure(encoding='utf-8')

F = SDK / r'...\file.c'
MARK = b'OS808 vNN'

def rep(data, old, new, what):
    n = data.count(old)
    if n != 1:
        raise SystemExit(f'{what}: expected 1 occurrence, got {n}')
    return data.replace(old, new, 1)

d = F.read_bytes()
if MARK in d:
    print('уже пропатчен')
else:
    d = rep(d, b'...anchor...', b'...new...', 'what')
    F.write_bytes(d)
```

Правила:

- Для CRLF-файлов якорь и вставка — с `\r\n` (иначе `count == 0`).
- Для UTF-8 файлов доски (`board_ac696x_btbox.c`) — обычный `\n`, кириллица
  в комментариях допустима.
- Менять `EQ_SECTION_MAX` (20) **нельзя** — 10-полосный эквалайзер эмулируется
  в RCSP-слое.
- Не «улучшать» попутно: один патч = одна проверяемая гипотеза.

Ключевые файлы:

| Файл | Что там |
|---|---|
| `apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c` | `dac_data`, `board_init`, `os808_*` (таймеры, усилитель, лог) |
| `...\board_ac696x_btbox_cfg.h` | все `TCFG_*`: DAC, ключи, BLE/HFP/A2DP/SPP, `TCFG_BD_NUM` |
| `...\key_table\iokey_table.c` | таблица IOKEY (power/next/prev) |
| `apps\soundbox\task_manager\bt\bt.c` | `bt_function_select_init()`, COD, `__set_disable_sco_flag` |
| `apps\soundbox\smartbox\smartbox_eq_setting.c` | `eq_opt_init`, EQ из VM |
| `cpu\br25\audio_effect\eq_config.c` | `os808_eq_reapply()` |
| `apps\soundbox\smartbox\config.c` | `bt_3th_type_dev_select(RCSP_BLE)`, канал RCSP |
| `apps\soundbox\smartbox\bt_manage\bt_trans_data\le_smartbox_adv.c` | BLE-реклама, имя = `bt_get_local_name()` (EDR!) |
| `apps\soundbox\common\user_cfg_new.c` | `edr_name` (CFG 101), `ble_name` (CFG 103) |

---

## 5. Прошивка, бэкап, откат

### 5.1 Подготовка

1. Колонка подключена по USB (DP/DM) и **в UBOOT**.
2. Проверить, что устройство видно:

```powershell
& $py -c "import sys; sys.path.insert(0, r'$R\fw-build\ac696n-kit\flasher'); import jl_flasher as F; print(F.find_jl_devices())"
```

### 5.2 Только чтение (бэкап + лог)

```powershell
& $py "$R\tools\flash-new.py" --wait 90
```

Пишет `dumps\before-flash_<YYYYMMDD_HHMMSS>.bin`, печатает SHA256, отличия от
эталонного стока по секторам. Во flash **ничего не пишет**. Последний снятый
бэкап: `dumps\before-flash_20261218_014603.bin` (состояние v53).

### 5.3 Запись

```powershell
& $py "$R\tools\flash-new.py" --image "$R\release\os808-v160-rcsp-v54.bin" --write --wait 180
```

Что делает: проверяет образ офлайн → ждёт UBOOT → проверяет chip key/size →
снимает бэкап → сверяет vendor/BTIF с эталоном → стирает и пишет только
изменившиеся 4K-сектора → читает обратно и сверяет.

**После `--write`:**

- устройство **остаётся в UBOOT**; `--reboot`/`run_app` на этой машине падает
  (`WinError 121`);
- **передёрнуть питание вручную** (кнопка POWER или аккумулятор);
- сектор `0x7F000` (чёрный ящик) при прошивке стирается, если отличается от
  образа (в образе он `FF`) — лог предыдущей версии надо снять **до**
  прошивки; в v54 запись лога выключена, новых записей не будет;
- VM (`0x69000..0x7E000`) по умолчанию заливается FF: после прошивки сбрасываются
  EQ/громкость/сопряжения. Чтобы сохранить настройки — `build-image.py --keep-vm`.

### 5.4 Откат

```powershell
# откатить на предыдущий образ (файл из архива, см. 5.5)
& $py "$R\tools\flash-new.py" --image "$R\release\os808-v160-rcsp-v53.bin" --write --wait 180

# либо восстановить полный дамп (осторожно: перезапишет и VM/BTIF)
& $py "$R\tools\flash-new.py" --image "$R\dumps\before-flash_20261218_014603.bin" --write --wait 180
```

После чистки проекта (`tools\cleanup-project.py --apply`, см. 5.5) в `release\`
остаётся только последний образ (**v54**), а старые образы и бэкапы лежат в
внешнем архиве `os808-old-builds_20261218_094642.zip`
(46.8 МБ, 218 файлов). Последний бэкап `dumps\before-flash_20261218_014603.bin`
(состояние v53) оставлен в проекте.

| Версия | Файл (в архиве) | SHA256 образа |
|---|---|---|
| v48 | `release\os808-v160-rcsp-v48.bin` | `3BD57128…` |
| v50 | `release\os808-v160-rcsp-v50.bin` | `FCA422227EEC48B42FA6B9F58AB35DD93CC9DE81765451703D6C0269F9664DF1` |
| v51 | `release\os808-v160-rcsp-v51.bin` | `0C767811…` |
| v52 | `release\os808-v160-rcsp-v52.bin` | `1926652D4F6182B2D7E7817CECFDF6390BC62D45F762BFF5C02B31F146A8CF7E` — **подтверждена владельцем** |
| v53 | `release\os808-v160-rcsp-v53.bin` | `8F8DF8C0…` |
| v54 | `release\os808-v160-rcsp-v54.bin` (в проекте) | `630B96FA…` |

### 5.5 Чистка проекта (старые сборки)

```powershell
& $py "$R\tools\cleanup-project.py"           # показать, что уйдёт
& $py "$R\tools\cleanup-project.py" --apply   # в zip + удалить
```

Оставляет только: последний `release\os808-v160-rcsp-v<N>.bin` (берётся сам),
`build\app.bin`, tone-блок, `cfg_tool_os808.bin`, `build\tone-stock\`, сток
(`dumps\stock-br25-os808_*.bin` + `.dec.bin`) и последний
`dumps\before-flash_*.bin`. Всё остальное сначала пакуется во внешний архив
`os808-old-builds_<дата>.zip`
(проверка архива встроена), и только потом удаляется.

---

## 6. Чёрный ящик (единственная диагностика без UART)

- Живёт в секторе flash **`0x7F000..0x80000`**, до ~240 записей по **16 байт**.
- Формат (little-endian): `magic u32 0x4F383038` (байты `38 30 38 4F`)
  `| type u8 | a u8 | b u8 | c u8 | tick u32 | value u32`.
- `tick` — единицы по **150 мс** (40-мс таймер пишет не каждый тик).
- Запись кольцевая; при прошивке сектор стирается (в образе он `FF`).

| type | Что | Поля |
|---|---|---|
| 1 | boot | a = `power_reset_src` |
| 2 | audio | a = состояние (0 idle,1 music,2 call,3 tone,4 linein), b = music vol, c = wtone vol |
| 3 | pinscan | маска пинов |
| 5 | probe | a = id (DAC-регистры, dac_hdl, ADC PB4) |
| 7 | heartbeat | состояние/громкость/тик |
| 10 | KEYS | a = `io_get_key_value()` (0 power, 1 prev/vol−, 2 next/vol+, 0xFF нет) |
| 11 | PORTD | сырые регистры PORTD (только чтение!) |
| 12 | AMP | a = 1 вкл / 0 выкл, b = тики тишины |
| 13 | EQ | 1 WRITE (b mode, c ret MODE, v ret DATA), 2 INIT, 3 APPLY |
| 14 | CALL | a = 1 INCOME / 2 OUT / 3 ACTIVE / 4 HANGUP / 5 HFP RECONNECT, v = `get_call_status()` |

**С v54 запись выключена** (`#define OS808_LOG_ON 0` в `board_ac696x_btbox.c`,
патч `tools\patch-v54.py`): `os808_log_put()` — пустышка, `os808_log_init()`
сразу выходит, сектор не читается и не стирается; новых записей в `0x7F000`
нет. Лог v53 сохранён в бэкапе `dumps\before-flash_20261218_014603.bin`.
Чтобы снова снимать логи: поставить `OS808_LOG_ON 1` в
`board_ac696x_btbox.c`, пересобрать (`make pre_build` → удалить `sdk.elf` →
`make cpu/br25/tools/sdk.elf -j8` → `build-app.py --force` → `build-image.py ...`)
и прошить.

Чтение:

```powershell
& $py "$R\tools\read-blackbox.py" "$R\dumps\before-flash_20261218_014603.bin"
```

Как снять свежий лог: включить колонку, воспроизвести сценарий (нажать кнопки,
запустить музыку, подождать), затем `flash-new.py --wait 90` (без `--write`) —
дамп с логом окажется в `dumps\`, разобрать `read-blackbox.py`.
Для щелчка полезны `type 12` (когда открылся усилитель) и `type 2`/`type 13`
(когда пошёл звук/EQ), для звонка — `type 14`.

---

## 7. Выясненные факты (не переоткрывать заново)

### 7.1 Звук и усилитель

- Выход — **моно, ПРАВЫЙ канал**; в прошивке `TCFG_AUDIO_DAC_CONNECT_MODE =
  DAC_OUTPUT_LR` (усилитель висит на DACR).
- **MUTE = PB5, полярность: `1` = shutdown (тишина), `0` = усилитель включён.**
  Подтяжки на плате нет, поэтому PB5 обязан явно выдавать уровень (Hi-Z нельзя).
- Фоновое шипение в тишине — сам LTK5128D. v47/v48 гасят его: PB5=1 после
  ~1.2 с без звука (`os808_amp_update()` в 40-мс таймере).
- Щелчок при включении — переход ЦАП/усилителя на живом сигнале стартового
  тона. v49: PB5=1 самым первым действием `board_init()`, `zero_cross_detect=1`,
  задержка открытия усилителя 3×40 мс. **v53 (анти-поп):** при появлении звука
  `app_audio_mute(AUDIO_MUTE_DEFAULT)` → `PB5=0` → через 80 мс (2×40)
  `app_audio_mute(AUDIO_UNMUTE_DEFAULT)`; при уходе в тишину ЦАП глушится до
  `PB5=1`. Если щелчок слышен в момент подачи питания (до любого звука) — это
  железо: PB5 в Hi-Z до старта прошивки, нужна подтяжка SD у LTK5128D.
- `power_on`/`power_off`/`bt_*` тоны = `IDEX_TONE_NONE`: при загрузке тонов нет,
  значит щелчок не от тона.

### 7.2 Кнопки

| Кнопка | Порт | Короткое | Долгое |
|---|---|---|---|
| power | PA2 (LOW) | `KEY_MUSIC_PP` | `KEY_POWEROFF` |
| NEXT/vol+ | DM (LOW) | `KEY_MUSIC_NEXT` | `KEY_VOL_UP` |
| PREV/vol− | **PA0** (LOW) | **`KEY_MUSIC_PREV`** | `KEY_VOL_DOWN` |

- `TCFG_ADKEY_ENABLE` выключен; ADKEY на PB4 не работает (нет резисторной
  лестницы на реальной плате).
- **PORTD — не кнопки.** `DIR=FFE4`, PD1/PD2 дёргаются сами; `gpio_set_*` на
  PORTD роняет приложение (v42). PORTD можно только читать.
- `vol−` короткое = **предыдущий трек**, длинное = громкость вниз (v46).

### 7.3 Bluetooth

- `TCFG_BD_NUM=2` — два телефона одновременно, `a2dp_mutual_support=1`.
- COD: `__change_hci_class_type(BD_CLASS_LOUDSPEAKER)` (0x240414) — ноут и
  телефон видят «колонку».
- A2DP включён, HFP выключен (v27–v48). v49 включает HFP **только ради заряда**
  и ставит `__set_disable_sco_flag(1)`, чтобы звонок оставался на телефоне.
  v50: `bt_event_fun.c` при INCOME/OUT/ACTIVE отключает HFP
  (`USER_CTRL_HFP_DISCONNECT`), через 1 с после HANGUP возвращает
  (`USER_CTRL_HFP_CMD_BEGIN`) — звук звонка остаётся в телефоне, заряд после
  отбоя снова виден.
- **Два устройства в списке BT** — это classic (A2DP) + BLE-реклама RCSP.
  BLE нужен для приложения (EQ). Имя BLE берётся из EDR-имени
  (`le_smartbox_adv.c: bt_get_local_name()`), поэтому оба пункта называются
  одинаково. Убрать второй пункт = выключить BLE и перевести RCSP на SPP
  (`bt_3th_type_dev_select(RCSP_SPP)`, `USER_SUPPORT_PROFILE_SPP=1`) — не
  проверялось.
- **Заряд АКБ:** на ПК виден через BLE BAS; на телефоне classic-аудио даёт заряд
  только через HFP (`AT+IPHONEACCEV`/`AT+XAPL`) — отсюда v49.

### 7.4 EQ / bass / treble

- `TCFG_AUDIO_OUT_EQ_ENABLE=1` — bass/treble как RCSP-атрибут
  `ATTR_TYPE_HIGH_LOW_VOL` (9), файл `smartbox_high_low_vol_setting.c`.
- EQ-настройки: syscfg **19** bass/treble, **20** EQ MODE, **21** EQ DATA
  (10 байт). Имена: **101** BT, **103** BLE.
- Причина сброса EQ (исправлено в v48): `eq_opt_init()` требовал валидными ОБА
  элемента (MODE+DATA), а пресет пишет только MODE; плюс handle EQ создаётся
  позже загрузки — добавлен `os808_eq_reapply()` при старте звука.
- `EQ_FILE_CP_TO_CUSTOM=0`; `EQ_SECTION_MAX=20` не менять.

### 7.5 Питание

- `TCFG_POWER_ON_NEED_KEY=1`: без удержания power ~0.7 с чип уходит в
  `power_set_soft_poweroff()`.
- `TCFG_CHARGE_ENABLE=DISABLE` (зарядка отдельной микросхемой; встроенный
  зарядник BR25 сидит на PB5 = MUTE).
- Пробуждение: PA2 (в схеме PA6, которого нет в корпусе).

---

## 8. Чеклист приёмки после прошивки

1. Включение: **нет щелчка** до стартового звука и на нём (v49 + v53).
2. Стартовый звук есть, дальше тишина без шипения (усилитель гаснет ~1.2 с).
3. BT-имя прежнее, в списке **«колонка/Speakers»**, а не «наушники».
4. Телефон: A2DP-звук, громкость/трек/пауза; `vol−` короткое = трек назад,
   длинное = громкость вниз; `vol+` наоборот.
5. Bass/treble и EQ (кастом + пресеты) **сохраняются после перезагрузки**.
6. Два телефона подключаются и переключаются.
7. Заряд АКБ виден на телефоне (v49+, HFP) и на ПК (BLE).
8. Звонок при входящем **не уходит в колонку** (v49/v50, SCO запрещён, HFP
   отключается на звонке).
9. LED: мигает в ожидании, горит при связи.
10. Выключение: без щелчка, уходит в soft poweroff.
11. v54: после прошивки и передёрга питания колонка стартует и работает как
    v52/v53; новых записей в секторе `0x7F000` нет (лог выключен).

---

## 8.1 Тоны: компактный блок из стоковых mp3 (v51/v52)

```powershell
# 1) вытащить полный стоковый tone-блок (75408 б, 28 mp3) из расшифрованного стока
& $py "$R\tools\extract-stock-tone.py"         # -> build\tone_stock_mp3.bin

# 2) собрать компактный блок v52: 7 событий, 23968 б
& $py "$R\tools\make-tone-block.py" --keep power_on power_off bt_conn bt_dconn low_power vol_max vol_mute `
    --out "$R\build\tone_os808_mp3_v52.bin"
& $py "$R\tools\make-tone-block.py" --list     # что есть в стоке

# 3) включить mp3-декодер и выключить G729 (однократно, v51) + pre_build
& $py "$R\tools\patch-v51.py"
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" pre_build   # обновляет sdk_used_list.used
Remove-Item cpu\br25\tools\sdk.elf -ErrorAction SilentlyContinue
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" cpu/br25/tools/sdk.elf -j8

# 4) app.bin и образ с этим tone-блоком
& $py "$R\tools\build-app.py" --force
& $py "$R\tools\build-image.py" --app "$R\build\app.bin" --tone "$R\build\tone_os808_mp3_v52.bin" `
    --out "$R\release\os808-v160-rcsp-vNN.bin" --keep-vm --force
```

`build\tone_os808_mp3_v52.bin`: 7 файлов, 23968 б, SHA256 `4CE2F881…`
(`power_on` 5328, `power_off` 2448, `bt_conn` 1800, `bt_dconn` 1008, `vol_max`
1494, `vol_mute` 846, `low_power` 10614). Сборка воспроизводима: команда из п.2
даёт тот же SHA256. `--keep` по умолчанию у `make-tone-block.py` — 10 файлов
(34752 б, как в v51: ещё `bt`, `music`, `ring`); для v52 эти три убраны.

Если `build-image.py` пишет «НЕ ВЛЕЗАЕТ: ресурсы кончаются на …» — сократить
`--keep` (первым делом `low_power`, 10614 б) или снять ID3-теги с
`low_power.mp3`/`vol_max.mp3`/`vol_mute.mp3`.

## 8.2 Грабли mp3-тонов: буфер декодера нельзя держать в overlay (v52)

Симптом v51: `power_on.mp3` играет, при подключении телефона — щелчок и сброс
(играет `bt_conn.mp3`). Воспроизводится 1:1, лечится только правкой линковки.

Причина — в карте линковки `cpu/br25/tools/sdk.map`:

```
.overlay_mp3  VMA 0x18CEC   mp3_mem 0x18CF0..0x1CBD4 (16100 б, пул из libmedia.a)
.overlay_aec  VMA 0x18CEC   bd_base 0x18FFC, acl_tx_pool 0x1A060, acl_rx_pool 0x1B060
```

Все члены `OVERLAY` линкуются по одному адресу (это нормально: `overlay_load_code()`
копирует только код до `o_*_end`). Но `mp3_mem` — не код, а рабочий буфер,
он пишется напрямую → затирает RAM BT-стека.

Лечение (`tools/patch-v52.py`, правит `cpu/br25/sdk_ld.c`):

```
.mp3_ram overlay_end (NOLOAD) :
{
    . = ALIGN(4);
    *(.mp3_mem) *(.mp3_ctrl_mem) *(.mp3pick_mem) *(.mp3pick_ctrl_mem)
} > ram0
. = ADDR(.mp3_ram) + SIZEOF(.mp3_ram);
```

и убрать эти четыре строки из `.overlay_mp3`. После сборки проверить по `sdk.map`:

```
overlay_end 0x1E69C | mp3_mem 0x1E69C..0x22580 | _HEAP_BEGIN 0x225BC
```

Порядок сборки обязателен: `cpu/br25/sdk.ld` **генерируется** правилом
`pre_build` (`cc -D__LD__ -E -P cpu/br25/sdk_ld.c -o cpu/br25/sdk.ld`), поэтому
после правки `sdk_ld.c`: `make pre_build` → удалить `sdk.elf` → линковать.
Если этого не сделать, линкуется старый `sdk.ld` и в карте остаётся прежняя
раскладка (симптом сохраняется).

`config_mp3_dec_use_malloc` в этой сборке не работает: символ не линкуется
(в `sdk.map` его нет), декодер всегда берёт статический пул.

---

## 9. Типовые проблемы

| Симптом | Причина | Что делать |
|---|---|---|
| `make` не видит компилятор | не выставлен `PATH` | `PATH += $TC\bin;$SDK\tools\utils;$SDK\cpu\br25\tools` |
| Собралось, но поведение старое | правили `.h`, остались `.o` | удалить `$SDK\objs\**\*.o`, пересобрать |
| Собралось, но пропал декодер/модуль (`mp3_decoder` и т.п.) | не обновлён `sdk_used_list.used` | `make pre_build` → удалить `sdk.elf` → линковать (признак: `app.bin` почти не изменился) |
| Старая карта RAM после правки `sdk_ld.c` | линкуется старый `sdk.ld` | `make pre_build` → удалить `sdk.elf` → `make cpu/br25/tools/sdk.elf -j8` |
| Сброс/щелчок при подключении телефона на mp3-тонах | mp3-пул в overlay | v52+: `patch-v52.py` (`.mp3_ram` вне overlay), проверить `sdk.map` |
| `build-image.py`: «уже существует» | выходной файл есть | `--force` |
| `build-image.py`: «НЕ ВЛЕЗАЕТ» | tone-блок не помещается до `0x68FE0` | сократить `--keep`, собрать блок с `--tone build\tone_os808_mp3_v52.bin` |
| `flash-new.py`: «модуль в UBOOT не найден» | нет импульса/кабеля/питания | проверить DP/DM, передёрнуть питание, `--wait 180` |
| `WinError 121` после `--write` | `run_app` не проходит | не использовать `--reboot`, передёрнуть питание вручную |
| После прошивки нет звука/ресет-петля | плохой образ | откат на `release\os808-v160-rcsp-v54.bin`, проверенный v52 из архива или полный бэкап из `dumps\` |
| Приложение не видит колонку | BLE выключен/имя | `TCFG_USER_BLE_ENABLE=1`, RCSP_BLE |
| EQ сбрасывается | старый `eq_opt_init` | v48+ (`os808_eq_reapply`) |
| Заряд 0% | АЦП VBAT / HFP | проверить `get_vbat_percent()`, v49+ HFP |
| `--help` у скриптов падает | скрипты без argparse | смотреть docstring в начале файла |

---

## 10. Где что лежит

```
os808-jl-uboot/
  docs/FINAL.md          — итоговая сводка (актуально на v54)
  docs/REPRODUCE.md      — этот файл (как повторить)
  docs/CONFIG.md         — что настроено (пины, TCFG, патчи по версиям)
  docs/config-current.txt— машинный снимок всех #define (tools\dump-config.py)
  docs/UBOOT-AND-DUMP.md — вход в UBOOT и дампы
  docs/DUMP-ANALYSIS.md  — разбор стокового дампа
  tools/patch-vNN.py     — байтовые патчи SDK (v9..v33, v46-cfg, v48..v54)
  tools/apply-patches.ps1— применить все патчи к чистому SDK (готовый — пропуск)
  tools/setup-fw-build.ps1 — скачать SDK/тулчейн/флешер в fw-build/
  tools/os808_common.py  — общие пути (JLSDK/JL_TOOLCHAIN, dumps/, build/)
  tools/build-app.py     — ELF → app.bin
  tools/build-image.py   — app.bin + ресурсы → образ 512 КБ
  tools/flash-new.py     — чтение/бэкап/запись/сверка
  tools/read-blackbox.py — разбор сектора 0x7F000
  tools/make-tone-block.py / extract-stock-tone.py — tone-блок из стока
  tools/make-cfg.py      — cfg_tool_os808.bin из ресурсов V160
  tools/stock-dump.py    — эталонный сток
  tools/dump-config.py   — снимок конфигурации
  tools/cleanup-project.py — чистка проекта с архивом вне проекта
  .venv/                 — Python-окружение (не в git)
  fw-build/              — SDK, тулчейн, flasher, jlimg (не в git; setup-fw-build.ps1)
  dumps/                 — стоковый дамп и бэкапы (не в git)
  build/                 — app.bin, tone-блоки, cfg_tool_os808.bin (не в git)
  release/               — собранные образы (не в git)
  esp32c3-jl-uboot/      — скетч ESP32-C3 для входа в UBOOT
```

Локальные каталоги `.venv/`, `fw-build/`, `dumps/`, `build/`, `release/` в
репозиторий не входят — они создаются заново по §2.1.
