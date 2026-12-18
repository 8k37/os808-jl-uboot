# OS-808 — итоговая сводка по прошивке (актуально на v54, 2026-12-18)

Главный документ проекта. Здесь собрано всё, что нужно знать о текущей
кастомной прошивке OS-808: железо, итоговое поведение, конфиг, патчи, сборка,
прошивка, чёрный ящик, тон-блок, грабли, FM-анализ и артефакты.

- **Текущий образ:** `release/os808-v160-rcsp-v54.bin`, 524288 б,
  SHA256 `630B96FADAE176A9676EF68D590C13FBF211F3CD9EEA2219AB76547321EA5485`.
- **Статус:** v52 — последняя версия, полностью подтверждённая владельцем
  («готово, все работает», 18.12.2026). v53 (анти-поп при включении) и v54
  (чёрный ящик выключен) собраны и прошиты 18.12.2026; результат их проверки
  владельцем в доках ещё не зафиксирован.
- **Логирование:** в v54+ выключено (`OS808_LOG_ON 0`) — включать только по
  просьбе владельца.

Остальные документы: `docs/README.md` (индекс), `docs/REPRODUCE.md`
(пошаговое руководство), `docs/CONFIG.md` (детальный справочник конфига),
`docs/UBOOT-AND-DUMP.md` (вход в UBOOT), `docs/DUMP-ANALYSIS.md` (разбор
стока), `docs/config-current.txt` (машинный снимок всех `#define`).

---

## 1. Что умеет прошивка (итог)

| Функция | Итог | Где / чем подтверждено |
|---|---|---|
| Звук A2DP с телефона | работает, громкость/трек/пауза | v46+, подтверждено v52 |
| Кнопки | power = пауза/долгое = выкл; NEXT/vol+ = DM; PREV/vol− = PA0 | v45/v46, подтверждено |
| vol− | короткое = предыдущий трек, длинное = громкость вниз | v46, подтверждено |
| Два телефона | одновременно (`TCFG_BD_NUM=2`), переключение | v46, подтверждено |
| Bass/treble и EQ | сохраняются после перезагрузки, 10 полос в приложении | v48, подтверждено |
| BT-класс | «колонка» (`BD_CLASS_LOUDSPEAKER`, COD 0x240414) | v48, подтверждено |
| Заряд АКБ на телефоне | HFP включён ради заряда | v49/v50, подтверждено v52 |
| Звонок | остаётся в телефоне: HFP отключается на звонке и возвращается через 1 с после отбоя | v50, подтверждено v52 |
| То́ны событий | 7 стоковых mp3: `power_on`, `power_off`, `bt_conn`, `bt_dconn`, `vol_max`, `vol_mute`, `low_power` | v52, подтверждено |
| Нет сброса при подключении телефона | mp3-пул вынесен из overlay (`.mp3_ram`) | v52, подтверждено |
| Нет фонового шипения | усилитель в shutdown при тишине (>1.2 с) | v47/v48, подтверждено |
| Нет щелчка при включении | ЦАП глушится до открытия усилителя и плавно открывается (v53); PB5=1 первым действием `board_init()` | v49, v53 — ждёт фиксации результата |
| Два устройства в списке BT | classic (A2DP) + BLE-реклама RCSP — это норма, BLE нужен для приложения | v48+ |
| LED | PC5, активный высокий: мигает без связи, горит при связи | v25+ |
| Включение только по кнопке | `TCFG_POWER_ON_NEED_KEY=1` | v31+ |
| Зарядка | отдельная микросхема, встроенный зарядник BR25 выключен | v33+ |
| Чёрный ящик | выключен в v54, код сохранён | v54 |

---

## 2. Железо OS-808

| Что | Значение |
|---|---|
| SoC | JieLi **BR25 = AC696N**, arch `pi32v2`, chip key **0x3496** |
| Flash | 512 КБ (524288), ID `CD6013` |
| Корпус | **AC6965A, QFN24** (`docs/AC6965A_diagram_EN.pdf`) |
| Плата | OS-808 / `HS-BY-F10_V2.0` |
| Усилитель | LTK5128D (U1/U3), pin 1 = SD (shutdown) = **MUTE** |
| UART | нет — диагностика только flash/BT/LED |
| Зарядка | отдельная микросхема (CL4056D); встроенный зарядник BR25 не используется |

### 2.1 Факты владельца (приоритет над схемой)

- **MUTE = PB5, подтяжки НЕТ.** `1` = shutdown (тишина), `0` = играет.
  PB5 обязан **явно** выдавать уровень, Hi-Z нельзя.
- **Выход звука — моно, правый канал** («13 нога» по словам владельца; на
  схеме это DACR). В прошивке итогово `DAC_OUTPUT_LR` — проверено, звук есть.
- **Зарядка — отдельной микросхемой**, встроенный зарядник BR25 не включать.

### 2.2 Распиновка (итог)

| Пин | Сигнал | На плате / в прошивке |
|---|---|---|
| 1 | PC5 | **LED** (через R8 1K → BLED1), выход, активный **высокий** |
| 3 | DM / PC3 | **NEXT/vol+** (`IO_PORT_DM`, LOW = нажато) |
| 4 | DP / USBDP | свободен: кнопки нет, АЦП = 1023 |
| 7 | PA2 | **power** (`IO_PORTA_02`, LOW = нажато); пробуждение из soft poweroff |
| 11 | DACL | левый канал (не используется как основной) |
| 12 | DACR | правый канал → усилитель |
| 15 | PB4 | ADKEY не работает (резисторной лестницы на плате нет); драйвер выключен |
| 16 | PB5 / LDO_IN | **MUTE** усилителя |
| 21 | FMIP | FM-антенна (см. §11) |
| — | **PA0** | **PREV/vol−** (`IO_PORTA_00`, LOW = нажато) |

- **PORTD не трогать:** PD0/1/3/4 ведутся схемой как выходы (`DIR=FFE4`),
  PD1/PD2 дёргаются сами. Попытка настроить их через `gpio_set_*` роняет
  приложение (v42). PORTD можно только **читать**.
- ADKEY (PB4) не работает ни без подтяжки, ни с подтяжкой — лестницы на
  плате нет; `TCFG_ADKEY_ENABLE = DISABLE_THIS_MOUDLE`.

---

## 3. Итоговое поведение прошивки

### 3.1 Звук и усилитель

- `dac_data.zero_cross_detect = 1` (v49) — гасит переходы ЦАП по нулю.
- **PB5 = 1 первым действием `board_init()`** (v49, `os808_amp_early_init`),
  чтобы усилитель был заперт до инициализации.
- `os808_amp_update()` в 40-мс таймере (v47, v53):
  - появился звук → `app_audio_mute(AUDIO_MUTE_DEFAULT)` (ЦАП в тишину) →
    `PB5 = 0` (усилитель просыпается молча) → через **80 мс** (2×40)
    `app_audio_mute(AUDIO_UNMUTE_DEFAULT)` → звук входит плавно;
  - тишина 1.2 с (30×40 мс) → `app_audio_mute(AUDIO_MUTE_DEFAULT)` → `PB5 = 1`.
- Щелчок при включении в v47…v52 был из-за того, что усилитель открывался
  через 120 мс, когда в ЦАП уже шёл стартовый тон. v53 глушит ЦАП вокруг
  переключения усилителя.
- Если щелчок остался **в момент подачи питания** (до любого звука) — это
  железо (PB5 в Hi-Z до старта прошивки); лечится подтяжкой SD по даташиту
  LTK5128D, не прошивкой.

### 3.2 Кнопки (`key_table/iokey_table.c`, `TCFG_IOKEY_ENABLE=ENABLE`)

| Кнопка | Порт | Короткое | Долгое |
|---|---|---|---|
| power | PA2 (LOW) | `KEY_MUSIC_PP` | `KEY_POWEROFF` |
| NEXT/vol+ | DM (LOW) | `KEY_MUSIC_NEXT` | `KEY_VOL_UP` |
| PREV/vol− | **PA0** (LOW) | **`KEY_MUSIC_PREV`** | `KEY_VOL_DOWN` |

### 3.3 Bluetooth

- `TCFG_USER_BT_CLASSIC_ENABLE=1`, `TCFG_USER_BLE_ENABLE=1` (нужен для RCSP),
  `TCFG_USER_TWS_ENABLE=0`, `TCFG_BT_SNIFF_ENABLE=0`.
- `TCFG_BD_NUM=2` (ветка `#else`, TWS off; в TWS-ветке остаётся 1 — не
  трогать), `a2dp_mutual_support` даёт два телефона одновременно.
- COD: `__change_hci_class_type(BD_CLASS_LOUDSPEAKER)` (0x240414) — «колонка».
- **HFP только ради заряда** (`USER_SUPPORT_PROFILE_HFP=1`,
  `__set_disable_sco_flag(1)`), SCO не поднимается. На входящем/исходящем/
  активном звонке `bt_event_fun.c` отключает HFP (`USER_CTRL_HFP_DISCONNECT`),
  через 1 с после отбоя (`HANGUP`) возвращает (`USER_CTRL_HFP_CMD_BEGIN`) —
  звук звонка остаётся в телефоне, заряд после звонка снова виден.
- Два пункта в списке BT (classic + BLE RCSP) — норма; BLE нужен приложению.
  Имя BLE берётся из EDR-имени (`le_smartbox_adv.c: bt_get_local_name()`).

### 3.4 EQ / bass / treble

- `TCFG_EQ_SECTION_MAX = 20` — **не менять** (внутренний размер таблиц).
- 10-полосный EQ приложения эмулируется в RCSP-слое (v22): наружу 10 полос,
  внутрь — 20-полосный банк.
- `TCFG_AUDIO_OUT_EQ_ENABLE=1` — bass/treble (RCSP-атрибут
  `ATTR_TYPE_HIGH_LOW_VOL`, `smartbox_high_low_vol_setting.c`).
- Сохранение (v48): `eq_opt_init()` читает `CFG_RCSP_ADV_EQ_MODE_SETTING` (20)
  и `CFG_RCSP_ADV_EQ_DATA_SETTING` (21) **независимо** (пресет пишет только
  MODE, 10 полос — MODE+DATA); `os808_eq_reapply()` (`eq_config.c`)
  накатывает режим на живой handle при старте звука.

### 3.5 То́ны

- Только 7 стоковых mp3 (23968 б): `power_on` 5328, `power_off` 2448,
  `bt_conn` 1800, `bt_dconn` 1008, `vol_max` 1494, `vol_mute` 846,
  `low_power` 10614.
- Убраны `bt` (режим BT без сопряжения молчит), `music`, `ring`, `tws_*`,
  цифры и прочее.
- Блок: `build/tone_os808_mp3_v52.bin`, SHA256
  `4CE2F881EC8847126299D062BF3AFCD68F9FBD7F4516F42606DB908605C76832`.
  Подробности формата и сборки — §7.

### 3.6 Питание, зарядка, LED

- `TCFG_POWER_ON_NEED_KEY=1`: при POR без удержания power ~0.7 с чип уходит в
  `power_set_soft_poweroff()`.
- `TCFG_CHARGE_ENABLE=DISABLE_THIS_MOUDLE` (зарядка отдельной микросхемой;
  встроенный зарядник BR25 сидит на PB5 = MUTE), `TCFG_CHARGE_POWERON_ENABLE=DISABLE`,
  `TCFG_CHARGE_OFF_POWERON_NE=ENABLE`.
- `TCFG_LOWPOWER_LOWPOWER_SEL=0`, `TCFG_AUTO_SHUT_DOWN_TIME=0`, `TCFG_SYS_LVD_EN=1`.
- Пробуждение: PA2 (`wk_param.port0.iomap`; в схеме PA6, которого нет в
  корпусе) — `board_set_soft_poweroff()` и `sleep_enter_callback()` настраивают
  PA2 (вход + подтяжка вверх + DIE).
- LED: PC5, мигает без сопряжения, горит при связи (`os808_led_blink` в
  `os808_debug_timer`).

### 3.7 Диагностика

- Сектор чёрного ящика `0x7F000..0x80000` (см. §8). В v54 запись выключена.
- Сырые логи чёрного ящика в репозиторий не входят.

---

## 4. Финальный конфиг (ключевые `TCFG`)

Полный машинный снимок всех 464 `#define` из
`$SDK\apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox_cfg.h`
— `docs/config-current.txt` (пересоздать: `python tools\dump-config.py`).
Детальный разбор — `docs/CONFIG.md`.

| Параметр | Значение | Зачем |
|---|---|---|
| `TCFG_APP_BT_EN` | 1 | единственный режим |
| `TCFG_APP_MUSIC_EN` / `LINEIN` / `FM` / `PC` / `RTC` / `RECORD` / `SPDIF` | 0 | выключены |
| `TCFG_AUDIO_DAC_ENABLE` | `ENABLE_THIS_MOUDLE` | ЦАП |
| `TCFG_AUDIO_DAC_LDO_VOLT` | `DACVDD_LDO_2_90V` | питание аналога ЦАП |
| `TCFG_AUDIO_DAC_PA_PORT` | `NO_CONFIG_PORT` | усилитель включаем сами (PB5) |
| `TCFG_AUDIO_DAC_CONNECT_MODE` | `DAC_OUTPUT_LR` | звук на DACR (усилитель) |
| `SYS_VOL_TYPE` | `VOL_TYPE_ANALOG` | `SYS_MAX_VOL = 30` |
| `SYS_DIGVOL_GROUP_EN` | DISABLE | группы цифровой громкости не нужны |
| `SYS_DEFAULT_VOL` | 0 | — |
| `SYS_DEFAULT_TONE_VOL` | 10 | громкость тонов (из 30) |
| `APP_AUDIO_STATE_WTONE_BY_MUSIC` | 0 | громкость тона не равна музыке |
| `TONE_MODE_DEFAULE_VOLUME` | 0 | тон не форсится |
| `TCFG_DEC_MP3_ENABLE` | **ENABLE** (v51) | стоковые mp3-тоны |
| `TCFG_DEC_G729_ENABLE` | **DISABLE** (v51) | `.wtg` больше не используется |
| `TCFG_DEC_WTGV2_ENABLE` | DISABLE | `.wts` не используется |
| `TCFG_DEC_SBC_ENABLE` / `MSBC` | ENABLE | A2DP/HFP-стек |
| `TCFG_A2DP_ENABLE` | 1 | музыка с телефона |
| `TCFG_USER_TWS_ENABLE` / `TCFG_DEC2TWS_ENABLE` / `TCFG_TONE2TWS_ENABLE` | 0 | TWS не нужен |
| `TCFG_USER_BLE_ENABLE` | 1 | RCSP (приложение) |
| `TCFG_USER_BT_CLASSIC_ENABLE` | 1 | classic BT |
| `USER_SUPPORT_PROFILE_A2DP` / `AVCTP` / `PNP` | 1 | — |
| `USER_SUPPORT_PROFILE_SPP` / `HID` / `PBAP` | 0 | — |
| `USER_SUPPORT_PROFILE_HFP` | 1 | только для заряда АКБ на телефоне |
| `TCFG_BD_NUM` | **2** (ветка `#else`) | два телефона одновременно |
| `TCFG_BT_SNIFF_ENABLE` | 0 | — |
| `TCFG_EQ_SECTION_MAX` | 20 | **не менять** |
| `TCFG_AUDIO_OUT_EQ_ENABLE` | 1 | bass/treble сохраняются |
| `TCFG_POWER_ON_NEED_KEY` | 1 | включение только по кнопке |
| `TCFG_CHARGE_ENABLE` | DISABLE | зарядка отдельной микросхемой |
| `TCFG_CHARGE_POWERON_ENABLE` | DISABLE | зарядка не включает устройство |
| `TCFG_CHARGE_OFF_POWERON_NE` | ENABLE | — |
| `TCFG_LOWPOWER_LOWPOWER_SEL` | 0 | без автосна |
| `TCFG_AUTO_SHUT_DOWN_TIME` | 0 | без автоотключения |
| `TCFG_SYS_LVD_EN` | 1 | контроль низкого напряжения |
| `TCFG_IOKEY_ENABLE` | `ENABLE_THIS_MOUDLE` | кнопки |
| `TCFG_IOKEY_POWER_ONE_PORT` | `IO_PORTA_02` | power |
| `TCFG_IOKEY_NEXT_ONE_PORT` | `IO_PORT_DM` | NEXT/vol+ |
| `TCFG_IOKEY_PREV_ONE_PORT` | `IO_PORTA_00` | PREV/vol− |
| `TCFG_ADKEY_ENABLE` | `DISABLE_THIS_MOUDLE` | ADKEY не используется |
| `OS808_LOG_ON` | **0** (v54, в `board_ac696x_btbox.c`, не в cfg.h) | чёрный ящик выключен |

Правки, не входящие в `cfg.h`: COD / SCO / отключение HFP на звонке (`bt.c`,
`bt_event_fun.c`), EQ (`smartbox_eq_setting.c`, `eq_config.c`), усилитель и
чёрный ящик (`board_ac696x_btbox.c`), `zero_cross_detect` (`board_ac696x_btbox.c`).

---

## 5. Патчи SDK (итог)

Все изменения SDK — байтовые скрипты `tools\patch-vNN.py` (правят файлы в
`$SDK`); применяются к чистому SDK строго по возрастанию номера.
`tools\apply-patches.ps1` делает это за один запуск и на уже пропатченном
до v54 SDK ничего не меняет. Итог патчей — финальные конфигурация и поведение
из §3–§4, `docs\CONFIG.md` и `docs\config-current.txt`; назначение каждого
скрипта описано в его docstring.

Скрипты сборки/обслуживания: `build-app.py`, `build-image.py`, `flash-new.py`,
`stock-dump.py`, `decrypt-dump.py`, `make-cfg.py`, `make-tone-block.py`,
`extract-stock-tone.py`, `make-tone-stock-mp3.py`, `read-blackbox.py`,
`dump-config.py`, `cleanup-project.py`.

---

## 6. Память и линковка: почему mp3-пул нельзя держать в overlay

Симптом v51: `power_on.mp3` на старте играет, при подключении телефона
(`bt_conn.mp3`) — щелчок и сброс.

Причина (`cpu/br25/tools/sdk.map`):

```
.overlay_mp3  VMA 0x18CEC   mp3_mem 0x18CF0..0x1CBD4 (16100 б, пул из libmedia.a)
.overlay_aec  VMA 0x18CEC   bd_base 0x18FFC, acl_tx_pool 0x1A060, acl_rx_pool 0x1B060
```

Все члены `OVERLAY` линкуются по одному адресу — это нормально, потому что
`audio_overlay_load_code()` копирует только код (до `o_*_end`). Но `mp3_mem`
— не код, а рабочий буфер, он пишется напрямую и затирает RAM BT-стека.

Лечение (v52, `tools/patch-v52.py`, `cpu/br25/sdk_ld.c`): четыре секции
`*(.mp3_mem)`, `*(.mp3_ctrl_mem)`, `*(.mp3pick_mem)`, `*(.mp3pick_ctrl_mem)`
убраны из `.overlay_mp3` в новую секцию перед кучей:

```
.mp3_ram overlay_end (NOLOAD) :
{
    . = ALIGN(4);
    *(.mp3_mem) *(.mp3_ctrl_mem) *(.mp3pick_mem) *(.mp3pick_ctrl_mem)
} > ram0
. = ADDR(.mp3_ram) + SIZEOF(.mp3_ram);
```

Итоговая карта (`sdk.map`):

```
overlay_begin 0x18CEC
overlay_end   0x1E69C
mp3_mem       0x1E69C .. 0x22580
mp3 ctrl      0x22580 .. 0x225BC
_HEAP_BEGIN   0x225BC (куча 62756 б)
```

`config_mp3_dec_use_malloc` не помогает: символ не линкуется, декодер всегда
берёт статический пул из `libmedia.a`.

**Порядок сборки после правки `sdk_ld.c`:** `make pre_build` (генерирует
`cpu/br25/sdk.ld` из `sdk_ld.c`) → удалить `cpu/br25/tools/sdk.elf` →
`make cpu/br25/tools/sdk.elf -j8`. Иначе линкуется старый `sdk.ld`.

---

## 7. То́ны: формат и сборка

- В образе — блок из **7 mp3-файлов**, 23968 б
  (`build/tone_os808_mp3_v52.bin`):

  | Файл | Размер, б |
  |---|---:|
  | `power_on` | 5328 |
  | `power_off` | 2448 |
  | `bt_conn` | 1800 |
  | `bt_dconn` | 1008 |
  | `vol_max` | 1494 |
  | `vol_mute` | 846 |
  | `low_power` | 10614 |
  | **итого** | **23968** |

- Блок — JLFS-контейнер: 32-байтные заголовки файлов (`hcrc/dcrc/off/size/…`),
  данные с выравниванием 16 б, промежутки `FF`; `index.idx` (TIDX: `TIDX` +
  8 б версии + u32 count + записи `crc2 | len+5 | no | имя\0`).
- Источник — полный стоковый блок `build/tone_stock_mp3.bin` (75408 б, 28 mp3),
  вытащен из расшифрованного стока `tools/extract-stock-tone.py`; варианты
  исходников/сборки — `tools/make-tone-stock-mp3.py`, `tools/make-tone-block.py`.
- Сборка блока v52:

  ```powershell
  & $py "$R\tools\make-tone-block.py" --keep power_on power_off bt_conn bt_dconn low_power vol_max vol_mute `
      --out "$R\build\tone_os808_mp3_v52.bin"
  ```

  По умолчанию `make-tone-block.py` берёт `--out build\tone_os808_mp3.bin` и
  `--keep` из 10 файлов (34752 б, как в v51); `--list` — что есть в стоке;
  `--src` — другой исходный блок. Проверено: команда выше даёт SHA256
  `4CE2F881…`, совпадающий с `build\tone_os808_mp3_v52.bin`.
- Полный стоковый блок 75408 б в образ не влезает (ресурсы должны кончиться
  до runtime-записи `0x68FE0`). В v51 блок был 34752 б (10 файлов: ещё `bt`,
  `music`, `ring`), в v52 сокращён до 23968 б.
- В образе ресурсы: tone `0x5FE62..0x65C02`, cfg `0x65C02..0x65F9B`, eq
  `0x65F9B..0x66438` → FF-зазор **11176 б** до `0x68FE0`.
- После правки `TCFG_DEC_MP3_ENABLE` (`.h`) обязателен `make pre_build`:
  он обновляет `cpu/br25/sdk_used_list.used`, иначе в ELF не попадает
  `mp3_decoder` (признак — app.bin почти не меняется).

---

## 8. Чёрный ящик (диагностика без UART)

- Живёт в секторе flash **`0x7F000..0x80000`**, до ~240 записей по 16 байт.
- Формат (little-endian): `magic u32 0x4F383038` (байты `38 30 38 4F`, в коде
  зовётся «O808») `| type u8 | a u8 | b u8 | c u8 | tick u32 | value u32`;
  `tick` — тики по 150 мс.
- Запись кольцевая; при прошивке сектор стирается (в образе он `FF`).
- **В v54+ запись выключена** (`#define OS808_LOG_ON 0` в
  `board_ac696x_btbox.c`): `os808_log_put()` — пустышка, `os808_log_init()`
  сразу выходит, сектор не читается и не стирается; новых записей в `0x7F000`
  не появляется. Лог v53 сохранён в бэкапе `dumps\before-flash_20261218_014603.bin`.
  Чтобы включить: поставить `OS808_LOG_ON 1`, пересобрать
  (`make pre_build` → `sdk.elf` → `build-app.py` → `build-image.py`) и прошить.

| type | Что | Поля |
|---|---|---|
| 1 | boot | a = `power_reset_src` |
| 2 | audio | a = состояние (0 idle, 1 music, 2 call, 3 tone, 4 linein), b = music vol, c = wtone vol |
| 3 | pinscan | маска 9 выводов (b0 PA2 power, b1 DM vol+, b2 DP, b3 PC4, b4 PA3, b5 PA4, b6 PB4, b7 PB6, b8 PB7) |
| 5 | probe | a = id: 0 `DAC_CON`, 1 `DAC_LEN|PNS`, 2 `DAC_ADR`, 3 `DAC_VL0`, 4 `DAC_TM0`, 5 `dac_hdl` (state|mute|vol_l|vol_r), 6 `dac_hdl.analog`, 7 `SYS_DIV`, 8/9 `CLK_CON1/2`, 10 ADC PB4 |
| 7 | heartbeat | состояние/громкость/тик |
| 10 | KEYS | a = `io_get_key_value()` (0 power, 1 prev/vol−, 2 next/vol+, 0xFF нет) |
| 11 | PORTD | сырые регистры PORTD (только чтение) |
| 12 | AMP | a = 1 вкл / 0 выкл, b = тики тишины |
| 13 | EQ | 1 WRITE (b mode, c ret MODE, v ret DATA), 2 INIT (b have_data, c have_mode, v mode|g0|g1|g2), 3 APPLY |
| 14 | CALL | a = 1 INCOME / 2 OUT / 3 ACTIVE / 4 HANGUP / 5 HFP RECONNECT, v = `get_call_status()` |

Как снять: включить колонку, выполнить сценарий, затем
`flash-new.py --wait 90` (без `--write` — только чтение и бэкап в `dumps\`),
разобрать `read-blackbox.py dumps\<дамп>.bin`.

---

## 9. Сборка, прошивка, бэкап, откат, чистка

Переменные (задаются один раз в PowerShell из корня клона):

```powershell
$R   = (Get-Location).Path
$SDK = "$R\fw-build\sdks\ac696x\SDK"
$TC  = "$R\fw-build\ac696n-kit\toolchain\JL\pi32"
$py  = "$R\.venv\Scripts\python.exe"
$env:JLSDK = $SDK; $env:JL_TOOLCHAIN = $TC
```

Дальше:

```powershell
# 1) применить патч версии (если начинаем не с готового $SDK)
& $py "$R\tools\patch-vNN.py"

# 2) после правки ЛЮБОГО .h — удалить объектники
Get-ChildItem $SDK\objs -Recurse -Filter *.o | Remove-Item -Force

# 3) SDK
$env:PATH = "$TC\bin;$SDK\tools\utils;$SDK\cpu\br25\tools;" + $env:PATH
Set-Location $SDK
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" pre_build
Remove-Item cpu\br25\tools\sdk.elf -ErrorAction SilentlyContinue
& "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe" cpu/br25/tools/sdk.elf -j8

# 4) app.bin и образ
& $py "$R\tools\build-app.py" --force
& $py "$R\tools\build-image.py" --app "$R\build\app.bin" `
     --tone "$R\build\tone_os808_mp3_v52.bin" `
     --out "$R\release\os808-v160-rcsp-vNN.bin" --keep-vm --force

# 5) прошивка (колонка в UBOOT; без --write — только чтение/бэкап)
& $py "$R\tools\flash-new.py" --image "$R\release\os808-v160-rcsp-vNN.bin" --write --wait 180

# 6) ПОСЛЕ --write передёрнуть питание вручную (устройство остаётся в UBOOT,
#    run_app/--reboot на этой машине падает с WinError 121)
```

- `--tone` — подставить tone-блок; без `--tone` берётся штатный V160 (`.wtg`).
- `--keep-vm` — оставить VM (настройки/сопряжения) из стока/текущего; без
  него VM заливается `FF` и настройки сбрасываются (нормально при первом
  прошиве, но для обновления лучше `--keep-vm`).
- `flash-new.py --write`: проверяет образ офлайн, chip key `0x3496`, размер
  flash 512 КБ, снимает полный бэкап `dumps\before-flash_<дата>.bin`, сверяет
  vendor-блок (`0x1000..0x1FFF`) и BTIF (`0x7E000..0x7F000`) с эталоном,
  стирает и пишет только изменившиеся 4K-сектора, сверяет всё обратно.
- **Не писать во flash без бэкапа.** **Не жечь chip key (OTP).**
- Откат — образом из архива или полным дампом:
  `flash-new.py --image <файл>.bin --write --wait 180`.
  Свежие бэкапы: `dumps\before-flash_20261218_014603.bin` (состояние v53) и
  др. Старые образы/бэкапы вынесены `tools\cleanup-project.py --apply` во внешний архив
  `os808-old-builds_20261218_094642.zip` (хранится вне репозитория)
  (46.8 МБ, 218 файлов).
- Чистка проекта: `python tools\cleanup-project.py` (показ) /
  `--apply` (zip вне проекта → проверка → удаление). Оставляет только
  последний `release\...vNN.bin`, `build\app.bin`, tone-блок,
  `cfg_tool_os808.bin`, `build\tone-stock\`, сток и последний бэкап.

Карта образа (v54):

```
0x00000..0x00FFF  FF
0x01000..0x01FFF  vendor-блок (из стока)
0x02000..0x0209F  заголовки размещения
0x02100..         app.bin
...               ресурсы: tone + cfg_tool_os808.bin + eq_cfg_hw.bin (JLFS)
0x68FE0..0x69000  runtime-параметры (из стока)
0x69000..0x7E000  VM (524288-образ; с --keep-vm из стока)
0x7E000..0x7F000  BTIF = BT MAC (из стока)
0x7F000..0x7FFFF  сектор чёрного ящика (при прошивке стирается)
```

---

## 10. Грабли (проверено на этом проекте)

| Граблю | Что делать |
|---|---|
| `make` не видит зависимости от `.h` | после правки любого `.h` удалить `$SDK\objs\**\*.o` |
| `sdk.ld` не пересобирается | после правки `sdk_ld.c` — только `make pre_build` → удалить `sdk.elf` → линковать |
| `sdk_used_list.used` не обновляется | то же: `make pre_build` перед сборкой `sdk.elf` (иначе не подхватится `mp3_decoder` и т.п.) |
| `-j8` иногда гонка | повторить сборку |
| `WinError 121` после `--write` | это норма: `run_app` не проходит, передёрнуть питание вручную |
| UBOOT не найден | импульс DP/DM при включении (ESP32-C3: GPIO4→DP, GPIO5→DM, GND→GND; 5 проводов, см. `UBOOT-AND-DUMP.md` §2.1), `--wait 180` |
| `PORTD` | только читать, не настраивать (`DIR=FFE4`) |
| `ADKEY` PB4 | не работает (нет лестницы на плате) |
| `--keep-vm` | нужен, чтобы сохранить EQ/громкость/сопряжения при обновлении |
| `EQ_SECTION_MAX` | не менять (20); 10 полос — эмуляция в RCSP |
| `config_mp3_dec_use_malloc` | не помогает, пул статический |
| лишние подтяжки на всех пинах | уводили звук/стабильность; ставить только на подтверждённые |
| `tone` в `build\` | после сборки проверять, что образ собран с `--tone build\tone_os808_mp3_v52.bin`, а не штатным `.wtg` |

Вход в UBOOT и дампы — `docs/UBOOT-AND-DUMP.md`. Разбор стока/шифра —
`docs/DUMP-ANALYSIS.md`.

---

## 11. FM-радио (только анализ, ничего не менялось)

- В SDK есть `fm_inside` и готовый FM-режим (`apps\soundbox\task_manager\fm\`);
  5 демо-плат включают (`TCFG_APP_FM_EN 1`, `TCFG_FM_INSIDE_ENABLE ENABLE`).
- Блокеры:
  - FMIP = пин 21; в референсной схеме никуда не подключён → нужен провод-
    антенна ~60–75 см, проверить мультиметром;
  - примечание схемы: снять R3 и R10 (10К от VMCU на MODE LTK5128D), чтобы
    усилитель ушёл в класс AB (иначе помеха от класса D);
  - BT и FM не работают одновременно (`fm_close_bt()`, общий аналоговый
    тракт — BT выключается);
  - зазор до `0x68FE0` 11176 б (вероятно, придётся убрать `low_power.mp3`
    10614 б);
  - overlay-регион `0x18CEC..0x1E69C` (22960 б) занят BT-RAM при BT;
  - экрана нет → слепой seek по тонам; моно.
- Альтернативы: внешний RDA5807 на software-I2C (в SDK есть
  `TCFG_FM_RDA5807_ENABLE`), свободные PB6/PB7 (пины 13/14 RXD/TXD);
  AUX-джек.

---

## 12. Артефакты и SHA256

Текущая сборка (v54):

| Файл | Размер | SHA256 |
|---|---:|---|
| `release/os808-v160-rcsp-v54.bin` | 524288 | `630B96FADAE176A9676EF68D590C13FBF211F3CD9EEA2219AB76547321EA5485` |
| `build/app.bin` | 383778 | `1252C2C49D4158E19619BE4ED9620E3E95AC865FADF26C05B52BC267CAD28109` |
| `build/tone_os808_mp3_v52.bin` | 23968 | `4CE2F881EC8847126299D062BF3AFCD68F9FBD7F4516F42606DB908605C76832` |
| `build/cfg_tool_os808.bin` | 889 | `71BA8850554A0D43BD630F0B45134E34C006E953C38CB4984F33299E64DC177F` |
| `build/tone_stock_mp3.bin` | 75408 | `C536920FC82AEA4C4922E3B8B318280EEA6A29460B1665F81F125084B8422687` |

Сток и бэкапы:

| Файл | Размер | SHA256 |
|---|---:|---|
| `dumps/stock-br25-os808_20261216_083623.bin` | 524288 | `8E022D4C2A2C138EE1CD5B0DEED6CB7DF96ADADD5015995EDD0E056CD3E31332` |
| `dumps/stock-br25-os808_20261216_083623.dec.bin` | 524288 | `E1593436411FF168F0724D0785763BEB4E42B259E8B43401B4BA6D096D0FE036` |
| `dumps/before-flash_20261218_014603.bin` (состояние v53, в нём лог v53) | 524288 | `9345BC5EA0A3F4A661BC75E41B862AC77349EF869DB2C81DDDEF38B9C55C4A80` |

Образы последних версий (для отката — во внешнем архиве
`os808-old-builds_20261218_094642.zip`):

| Версия | Файл | SHA256 образа | Прошита |
|---|---|---|---|
| v48 | `release/os808-v160-rcsp-v48.bin` | `3BD57128…` | 18.12.2026 00:02 |
| v49 | `release/os808-v160-rcsp-v49.bin` | `D28C5CFE…` | 18.12.2026 |
| v50 | `release/os808-v160-rcsp-v50.bin` | `FCA422227EEC48B42FA6B9F58AB35DD93CC9DE81765451703D6C0269F9664DF1` | 18.12.2026 |
| v51 | `release/os808-v160-rcsp-v51.bin` | `0C767811392E8C461C6080F02B16373B277EEC03ACC448D36300F9F8734693D0` | 18.12.2026 00:54 |
| v52 | `release/os808-v160-rcsp-v52.bin` | `1926652D4F6182B2D7E7817CECFDF6390BC62D45F762BFF5C02B31F146A8CF7E` | 18.12.2026 01:17 |
| v53 | `release/os808-v160-rcsp-v53.bin` | `8F8DF8C0517027FCA245A0867AB9B6B01F1886146F19429FF0C97CE410CA7DC7` | 18.12.2026 01:23 |
| **v54** | `release/os808-v160-rcsp-v54.bin` | `630B96FADAE176A9676EF68D590C13FBF211F3CD9EEA2219AB76547321EA5485` | **18.12.2026 01:46** |

Бэкапы соответствующих прошивок (в архиве, кроме последнего):
`before-flash_20261218_000245.bin` (перед v48), `..._012316.bin` (перед v53),
`..._011720.bin` (перед v52), `..._005434.bin` (перед v51),
`..._014603.bin` (перед v54, оставлен в `dumps\`).

---

## 13. Что осталось

1. **v53 (анти-поп):** подтвердить у владельца, что щелчка при включении нет
   (или описать, в какой момент он остался). Если он в момент подачи питания
   до звука — это железо (подтяжка SD LTK5128D).
2. **v54 (лог выключен):** подтвердить, что после передёрга питания колонка
   стартует и работает как v52/v53; записей в `0x7F000` больше нет.
3. **LED:** при желании сверить мигание/горение с поведением стока (сейчас:
   мигает без сопряжения, горит при связи).
4. **FM:** не реализовано, только анализ (§11).

---

## 14. Карта документации

| Файл | Назначение | Статус |
|---|---|---|
| `docs/FINAL.md` | этот итоговый документ | актуально на v54 |
| `docs/REPRODUCE.md` | пошаговое руководство: сборка/прошивка/откат/логи | актуально на v54 |
| `docs/CONFIG.md` | детальный справочник конфига и железа | актуально на v54 |
| `docs/config-current.txt` | машинный снимок всех `#define` | генерируется `tools/dump-config.py` |
| `docs/UBOOT-AND-DUMP.md` | вход в UBOOT (ESP32-C3), дамп, грабли | справочник |
| `docs/DUMP-ANALYSIS.md` | формат/шифр стока, `cfg_tool.bin`, MAC, патч имени | справочник |
| `docs/first-stage/` (`README.md`, `QUICKSTART.md`, `TOOLS.md`, `RENAME.bat`, `jl_uboot_pulse.ino`) | первый этап: вход в UBOOT (Arduino), переименование через конфиг-зону `89 6C 4F 00` | исторический контекст (см. пометки в шапках) |
