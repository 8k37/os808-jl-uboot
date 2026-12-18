# План: включить интерфейс управления колонкой по Bluetooth (RCSP/BLE)

## Диагноз (проверено по исходникам SDK и по SDP)

Сейчас у OS-808 в SDP только A2DP Sink, AVRCP, HFP AG. SPP нет, BLE нет, RCSP нет.
В SDK AC690X (репозиторий `christian-kramer/JieLi-AC690X-Familiarization`)
канал управления — это **не настройка, а код, который собирается флагами**:

| Что нужно | Где | Сейчас |
|---|---|---|
| RCSP (протокол приложения) | `apps_soundbox/include/sdk_cfg.h:72` | `#define SUPPORT_APP_RCSP_EN 0` |
| BLE-радио | `sdk_cfg.h:240` | `#define BLE_BREDR_MODE (BT_BREDR_EN)` (без `BT_BLE_EN`) |
| SPP (serial-канал для RCSP) | `bluetooth/btstack/bt_configs_user.c:142` | `#define USER_SUPPORT_PROFILE_SPP 0` |
| Режим фона | `sdk_cfg.h:198` | `BT_BACKMODE 0` (станет `1` при `SUPPORT_APP_RCSP_EN 1`) |
| Название BLE | `bt_cfg.bin` (тег `BLE_NAME`) | есть, но радио выключено |

`rcsp_lib.a` линкуется статически и только при наличии ссылок: при `SUPPORT_APP_RCSP_EN 0`
код RCSP в образ **не попадает**. В `bt_config_tools_2.1.0.4.exe` переключателя
RCSP/BLE/SPP нет — только `Device Name`, `PIN CODE`, `BLE_NAME`. Значит патчем
`bt_cfg.bin` (именем/PIN) это не включить — **нужна пересборка прошивки**.

## Что нужно для сборки

1. **Точная модель чипа** — определить из загрузчика/дампа (BR17 = AC690N, BR21/BR22/BR23/BR25 — другие семейства).
   От неё зависит SDK: AC690X, AC692X или AC696X (у них разные `sdk_cfg.h`, линкер, загрузчик).
2. **SDK + тулчейн.** Публично есть:
   - `pvvx/JieLiAC690XSDK` — AC690X SDK, собирается MinGW (`make all`);
   - `kaustuv90/JieLi-AC696N-Custom-Firmware` — **готовый набор**: компилятор JieLi
     `toolchain\JL\pi32` (копия официального установщика `jl_toolchain_2.5.3.exe`), make,
     flasher на Python (`jl_flasher.py`), UBOOT-протокол (`jl-uboot-tool`), инструкция.
     Подтверждает, что самосборную прошивку реально прошить (пример — AC696N/BR25).
   - `swl746584785/AC6966-LOCK`, `jiang20082233/AC6966B-JBD` — AC696X SDK.
3. **Конфиг платы** (`board.c` / `board_*.h`): пины кнопок, LED, усилителя, микрофона,
   включение питания. Для нашей `HS-BY-F10_V2.0` его надо сопоставить с платой.
4. **Доступ к загрузчику** (ноги 3/4 = `D−/D+`, импульс 0x16EF или UART) — уже подготовлено.

## Про «ключ»

Проверка по `kaustuv90` и строкам `isd_download`: образ шифруется **ключом чипа**
(для BR25 пример — `0x0218`); загрузчик/тул берёт ключ из чипа (в `isd_download`:
«The specified KEY doesn't match the device KEY, use the device KEY»). Так что ключ —
не абсолютный блокер: свой образ прошить можно, но **неверный образ/несовпадение
семейства = кирпич**, поэтому бэкап (`tools\raw-dump.ps1`) обязателен.

## Этапы

| # | Шаг | Состояние |
|---|---|---|
| 0 | Docs/tools/raw-доступ к SCSI-диску | **готово** (`TOOLS.md`, `tools\`) |
| 1 | Войти в uboot, снять дамп, определить модель чипа и семейство SDK | ждёт подключения |
| 2 | Скачать SDK нужных семейств + тулчейн, проверить сборку с `SUPPORT_APP_RCSP_EN 1`, `BLE_BREDR_MODE (BT_BREDR_EN\|BT_BLE_EN)`, `USER_SUPPORT_PROFILE_SPP 1` | **SDK/тулчейн скачаны, сборка проверена на AC690X** (`fw-build/README.md`): `sdram.app` 364 226 → 425 602 Б, `rcsp_lib.a` в карте линковки. Осталось пересобрать под нашу плату после шага 1 |
| 3 | Подогнать `board.c` под плату (кнопки, LED, усилитель) | после шага 1 |
| 4 | Залить, проверить `check-bt.ps1`: должны появиться BLE/SPP/RCSP | после шага 2 |
| 5 | Управлять колонкой из приложения (PiHome / JL Bluetooth) | после шага 4 |

## Что уже подготовлено локально

- `tools/` — raw-дамп/запись, `jl-rename.ps1`, `find-jl-disk.ps1`, `make-bt-cfg.ps1`, `find-config.ps1`;
- `tools/sdk690x/isd_download.exe` v2.0.0.12 + `sdk696x/isd_download.exe` v4.2.20;
- `tools/sdk690x/bt_config_tools_2.1.0.4.exe` — GUI-редактор конфига;
- `docs/` — 5 PDF JieLi (схемы/даташит/UART-прошивка);
- `jl_uboot_pulse.ino` — вход в загрузчик;
- `fw-build/` — `sdks/ac690x` (тулчейн `pi32` распакован), `sdks/ac696x`, `ac696n-kit` (официальный тулчейн JL + Python-флешер + UBOOT-протокол), `build-ac690x.ps1`, `rcsp-enable-ac690x.patch`, готовые `out-stock-ac690x/` и `out-rcsp-ac690x/`; подробности и ограничения — в `fw-build/README.md`.
  Тулчейн требует ASCII-путь: `pi32-ld` падает на кириллице в пути, скрипт сам подставляет `subst`.

## Честные блокеры сейчас

1. Нет подтверждённой модели чипа (нужен дамп/загрузчик).
2. Нет доступа к колонке по USB до входа в uboot.
3. Не известен `board.c` под нашу плату — без него сборка не заведёт кнопки/LED/усилитель.

Вывод: «интерфейс управления по Bluetooth» = **своя прошивка с RCSP/BLE**, а не правка
конфига. Начать можно сразу после шага 1 — как только колонка появится в uboot.
