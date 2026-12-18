# OS-808 — кастомная прошивка для JieLi AC696N (BR25)

[![SoC](https://img.shields.io/badge/SoC-JieLi%20AC696N%20%2F%20BR25-blue)](#железо)
[![SDK](https://img.shields.io/badge/SDK-AC696N__V160-informational)](#быстрый-старт)
[![Status](https://img.shields.io/badge/status-v54%20(18.12.2026)-brightgreen)](#статус)

*Unofficial custom firmware, patches and tooling for the **OS-808** Bluetooth
speaker (JieLi AC6965A / AC696N / BR25, 512 KB flash). Documents are in
Russian; scripts and tools are mostly self-contained Python/PowerShell.*

Проект — полный журнал обратной разработки и сборки кастомной прошивки
колонки OS-808: от входа в загрузчик через ESP32-C3 до собственной сборки SDK
AC696N_V160 с A2DP, EQ, bass/treble и двумя телефонами. В репозитории —
скрипты патчей, сборки образа, прошивки/бэкапа, разбора дампа и документация.

> **Важно:** в репозитории **нет** готовых бинарников прошивки, стоковых
> дампов, SDK и вендорских утилит (см. [«Что не входит в репозиторий»](#что-не-входит-в-репозиторий)).
> Всё это собирается/берётся отдельно; подробности — в [`docs/REPRODUCE.md`](docs/REPRODUCE.md).

## Статус

- **Актуальная сборка:** **v54** (образ `os808-v160-rcsp-v54.bin`, 512 КБ,
  SHA256 `630B96FADAE176A9676EF68D590C13FBF211F3CD9EEA2219AB76547321EA5485`).
- **v52** — последняя версия, полностью подтверждённая владельцем на железе:
  подключение/отключение телефона без щелчка и сброса, все тоны, EQ,
  bass/treble, кнопки, два телефона, заряд на телефоне, звонок остаётся
  в телефоне.
- **v53** — анти-поп при включении (mute/unmute ЦАП вокруг усилителя).
- **v54** — встроенный чёрный ящик выключен (`OS808_LOG_ON 0`), чтобы
  прошивка не писала диагностику во flash; включается одной строкой.
- v53/v54 собраны и прошиты, результат проверки владельцем ещё фиксируется.

## Возможности

- **Bluetooth:** A2DP-аудио, AVRCP (громкость/трек/пауза), два подключённых
  телефона (`TCFG_BD_NUM=2`), COD «колонка» (`BD_CLASS_LOUDSPEAKER`).
- **Заряд АКБ на телефоне:** HFP включается только ради battery report
  (`AT+IPHONEACCEV`/`AT+XAPL`), на время звонка HFP отключается, SCO запрещён —
  звонок остаётся в телефоне.
- **Звук:** моно, правый канал (`DAC_OUTPUT_LR`), усилитель **LTK5128D**
  управляется пином MUTE (PB5: 1 = shutdown/тишина, 0 = играет).
  Усилитель открывается только при появлении звука и закрывается через ~1.2 с
  тишины — без фонового шипения и щелчков (v46–v48, v53).
- **EQ / bass / treble:** сохраняются после перезагрузки, работают кастомные
  настройки и пресеты (v48).
- **Кнопки (IOKEY):**
  - `power` (PA2): короткое — play/pause (`KEY_MUSIC_PP`), длинное — выключение;
  - `NEXT / vol+` (DM): короткое — следующий трек, длинное — громкость вверх;
  - `PREV / vol−` (PA0): короткое — предыдущий трек, длинное — громкость вниз.
- **Тоны:** компактный блок из 7 стоковых mp3 (`power_on`, `power_off`,
  `bt_conn`, `bt_dconn`, `vol_max`, `vol_mute`, `low_power`), 23 968 байт,
  MP3-декодер (v51/v52). Без `bt.mp3` / `music` / `ring`.
- **LED:** мигает в ожидании, горит при связи.
- **Питание:** зарядка отдельной микросхемой (встроенный зарядник BR25
  выключен), soft poweroff, пробуждение по PA2.
- **Диагностика:** UART на плате нет; вместо него — бинарный «чёрный ящик»
  в секторе flash `0x7F000` (в v54 выключен) + USB-дамп через загрузчик.
- **FM-радио:** не реализовано, есть только технический анализ в
  [`docs/FINAL.md`](docs/FINAL.md) §11 (внутренний FM требует антенны,
  переделки усилителя и не работает одновременно с BT).

## Железо

| | |
|---|---|
| Колонка | OS-808, плата `HS-BY-F10_V2.0` (2022-03-22) |
| SoC | JieLi **AC6965A / AC696N / BR25** (pi32v2), chip key `0x3496` |
| Flash | 512 КБ (524 288 байт), SPI NOR |
| Усилитель | **LTK5128D**, pin 1 = SD/MUTE → PB5 |
| Зарядка | отдельная микросхема (CL4056D), встроенный зарядник BR25 не используется |
| Кнопки | PA2 (power), DM (next/vol+), PA0 (prev/vol−), активный LOW |
| LED | PC5 |
| UART | **нет** |

Подробная распиновка, карта памяти и факты владельца — в
[`docs/CONFIG.md`](docs/CONFIG.md) и [`docs/FINAL.md`](docs/FINAL.md).

## Быстрый старт

Полный пошаговый цикл — [`docs/REPRODUCE.md`](docs/REPRODUCE.md) (раздел 0 —
TL;DR, §2.1 — подготовка с нуля). Кратко, из корня клона в PowerShell:

```powershell
# 1) окружение и внешние компоненты (один раз)
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File .\tools\setup-fw-build.ps1

$R   = (Get-Location).Path
$SDK = "$R\fw-build\sdks\ac696x\SDK"              # SDK AC696N_V160 (или свой $env:JLSDK)
$TC  = "$R\fw-build\ac696n-kit\toolchain\JL\pi32" # тулчейн JieLi (или $env:JL_TOOLCHAIN)
$py  = "$R\.venv\Scripts\python.exe"
$env:JLSDK = $SDK; $env:JL_TOOLCHAIN = $TC
```

1. **Что нужно.** Windows, Python 3.10+ (проверено на 3.14), `git`. SDK, тулчейн
   и флешер в репозиторий не входят: `setup-fw-build.ps1` скачивает их
   sparse-клоном в `fw-build/` (SDK — [swl746584785/AC6966-LOCK](https://github.com/swl746584785/AC6966-LOCK),
   тулчейн/флешер — [kaustuv90/JieLi-AC696N-Custom-Firmware](https://github.com/kaustuv90/JieLi-AC696N-Custom-Firmware)).
   Свой путь к SDK/тулчейну задаётся через `JLSDK`/`JL_TOOLCHAIN`; `jl_flasher.py`
   и `jlimg.py` ищутся в `fw-build\ac696n-kit\`.
2. **Вход в UBOOT.** ESP32-C3 SuperMini по USB: `GPIO4 → DP`, `GPIO5 → DM`,
   `GND → GND`, VBUS не подключать; скетч — [`esp32c3-jl-uboot/`](esp32c3-jl-uboot/),
   инструмент сборки/прошивки — `tools\esp32-flash.ps1`. Передёрнуть питание
   колонки; подробно — [`docs/UBOOT-AND-DUMP.md`](docs/UBOOT-AND-DUMP.md).
3. **Свой сток и ресурсы.** Снять и расшифровать дамп своей колонки, собрать из
   него tone-блок и `cfg_tool.bin`:
   ```powershell
   & $py tools\stock-dump.py --wait 170 --verify        # -> dumps\stock-br25-os808_<дата>.bin
   & $py tools\decrypt-dump.py dumps\stock-br25-os808_<дата>.bin   # -> ...dec.bin
   & $py tools\extract-stock-tone.py --dump dumps\stock-br25-os808_<дата>.dec.bin
   & $py tools\make-tone-block.py --keep power_on power_off bt_conn bt_dconn low_power vol_max vol_mute `
       --out build\tone_os808_mp3_v52.bin
   & $py tools\make-cfg.py                              # -> build\cfg_tool_os808.bin
   ```
4. **Патчи SDK.** Байтовые скрипты `tools\patch-vNN.py` применяются по
   возрастанию версии к чистому SDK (последний — `patch-v54.py`); все сразу —
   `& .\tools\apply-patches.ps1` (если SDK уже пропатчен до v54 — ничего не
   делает). После правки любого `.h` удалить
   `$SDK\objs\**\*.o`; после правки `sdk_ld.c` — `make pre_build`, удалить
   `sdk.elf`, линковать заново (подробности и грабли — в `docs\REPRODUCE.md`).
5. **Сборка.**
   ```powershell
   $env:PATH = "$TC\bin;$SDK\tools\utils;$SDK\cpu\br25\tools;" + $env:PATH
   Push-Location $SDK
   & "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" pre_build
   Remove-Item cpu\br25\tools\sdk.elf -ErrorAction SilentlyContinue
   & "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" cpu/br25/tools/sdk.elf -j8
   Pop-Location

   & $py tools\build-app.py --force
   & $py tools\build-image.py --app build\app.bin --tone build\tone_os808_mp3_v52.bin `
       --out release\os808-v160-rcsp-vNN.bin --keep-vm --force
   ```
   Если стоковый дамп не эталонный (другой экземпляр колонки → другой BT MAC),
   добавьте к `build-image.py`: `--stock dumps\stock-br25-os808_<дата>.bin --skip-stock-sha`.
6. **Прошивка / бэкап.**
   ```powershell
   & $py tools\flash-new.py --image release\os808-v160-rcsp-vNN.bin --write --wait 180
   ```
   Без `--write` — только чтение, бэкап и сверка. После `--write` устройство
   остаётся в UBOOT — **передёрнуть питание вручную**.

### Правила безопасности

- **Не писать во flash без бэкапа.** `flash-new.py --write` сам снимает
  полный бэкап и сверяет vendor/BTIF с эталоном.
- **Не жечь chip key (OTP).** Работать только с образом под `0x3496`.
- Vendor-блок `0x1000..0x1FFF` и BTIF `0x7E000..0x7F000` не трогать.
- `PORTD` не настраивать как GPIO (только читать), `EQ_SECTION_MAX=20` не
  менять.
- Чёрный ящик в v54+ выключен; включать (`OS808_LOG_ON 1`) только по
  необходимости и пересобирать прошивку.

## Структура репозитория

```
docs/                 итоговая документация и справочники
  FINAL.md            итоговая сводка по прошивке (v54, 14 разделов)
  REPRODUCE.md        как собрать, прошить, откатить и проверить с нуля
  CONFIG.md           справочник конфига, пинов, TCFG и патчей
  UBOOT-AND-DUMP.md   вход в UBOOT (ESP32-C3) и дамп стока
  DUMP-ANALYSIS.md    разбор формата и шифрования стока
  config-current.txt  машинный снимок всех #define
  first-stage/        исторический первый этап (Arduino, переименование)
tools/                скрипты: патчи SDK, сборка, прошивка, дамп, разбор
  patch-vNN.py        байтовые патчи SDK (v9…v33, v46-cfg, v48…v54)
  apply-patches.ps1   применить все патчи к чистому SDK (готовый — пропуск)
  setup-fw-build.ps1  скачать SDK/тулчейн/флешер в fw-build/ (sparse-клон)
  os808_common.py     общие пути (JLSDK/JL_TOOLCHAIN, dumps/, build/)
  build-app.py        sdk.elf → app.bin
  build-image.py      app.bin + ресурсы + tone → образ 512 КБ
  flash-new.py        чтение/бэкап/запись/сверка, вход в UBOOT
  stock-dump.py       стоковый дамп через UBOOT
  decrypt-dump.py     расшифровка дампа и разбор cfg_tool.bin
  read-blackbox.py    разбор сектора 0x7F000
  extract-stock-tone.py  извлечение tone-блока из дампа стока
  make-tone-block.py  сборка компактного tone-блока из стока
  make-cfg.py         cfg_tool_os808.bin из ресурсов V160
  dump-config.py      снимок #define конфигурации
  cleanup-project.py  чистка старых сборок (архив вне проекта)
  ...                 остальные утилиты и PS-скрипты
esp32c3-jl-uboot/     скетч ESP32-C3 для входа в UBOOT (Arduino / PlatformIO)
toneconv/             обёртка G.729A для Python (нужна для старой ветки тонов)
bt-config/            проверка BT-профилей и заметки по RCSP/BLE
```

См. также [`docs/README.md`](docs/README.md) — индекс документов.

## Что не входит в репозиторий

`.gitignore` исключает всё, что нельзя публиковать или что пересобирается:

- **`dumps/`** — стоковый дамп и бэкапы flash (уникальный MAC, калибровки,
  заводская прошивка JieLi). Снимите свой дамп через ESP32-C3 и
  `tools\stock-dump.py` / `flash-new.py`.
- **`build/`, `release/`, `backup-prebuilt/`** — собранные образы, стоковые
  тоны, prebuilt-бинарники SDK.
- **`fw-build/`** — SDK JieLi, тулчейн и флешер (сотни МБ). Скачиваются
  скриптом `tools\setup-fw-build.ps1` (sparse-клон):
  - `sdks/ac696x/SDK/` — [swl746584785/AC6966-LOCK](https://github.com/swl746584785/AC6966-LOCK),
    SDK AC696N_V160 (папка `SDK/`);
  - `ac696n-kit/` — [kaustuv90/JieLi-AC696N-Custom-Firmware](https://github.com/kaustuv90/JieLi-AC696N-Custom-Firmware):
    `toolchain/` (JieLi pi32 + `make`), `flasher/` (`jl_flasher.py`), `tools/` (`jlimg.py`);
  - исторические `sdks/ac690x/` ([pvvx/JieLiAC690XSDK](https://github.com/pvvx/JieLiAC690XSDK))
    и вендорские утилиты для сборки не нужны.
- **`tools/sdk690x/`, `tools/sdk696x/`** — вендорские Windows-утилиты
  (`isd_download.exe`, `bt_config_tools`, `*.key`) — скачиваются отдельно,
  если нужны.
- **`docs/*.pdf`, `docs/*.png`** — даташиты и схемы JieLi, скриншоты схемы
  (локальные справочные материалы, права принадлежат их авторам).
- **`toneconv/libg729a.dll`**, **`esp32c3-jl-uboot/prebuilt/`** — бинарники,
  которые можно собрать/скачать отдельно (см. README в соответствующих
  каталогах).
- Служебные `tools/append-v*.py` и `tools/_*.py` (черновые скрипты,
  дописывавшие дневник и разбиравшие дампы) — в репозиторий не входят.

## Лицензия и дисклеймер

Проект **неофициальный**, не связан с JieLi и не одобрен ею. Прошивка
основана на проприетарном SDK JieLi и содержит стоковые тоны; SDK, загрузчик
и вендорские утилиты распространяются на условиях их правообладателей и в
этот репозиторий не входят. Скрипты и документация предоставлены «как есть»,
без каких-либо гарантий: прошивка может привести к сбросу настроек или
«кирпичу» устройства — вы делаете это на свой риск. Собственные скрипты и
документация проекта распространяются под лицензией **MIT** (см. [`LICENSE`](LICENSE)).
SDK JieLi, загрузчик и вендорские утилиты остаются проприетарными и на
условия MIT не попадают.
