# OS-808 — полный конфиг прошивки (v54, 2026-12-18)

Единая точка правды: **что сейчас настроено и где это лежит**. При любой правке —
сначала сверься с этим файлом, потом меняй, потом обнови здесь.
Краткая сводка по проекту — `docs/FINAL.md`.
Машинный снимок всех `#define` из `board_ac696x_btbox_cfg.h` — `docs/config-current.txt`
(пересоздать: `python tools\dump-config.py`).

Полный порядок сборки/прошивки/логов — `docs/REPRODUCE.md`.

---

## 0. Железо — факты от владельца платы (приоритет над схемой!)

- **MUTE: подтяжки НЕТ.** (в схеме нарисован R2/R7 100K на VMCU — на реальной плате его нет,
  поэтому SD усилителя нельзя оставлять в воздухе: PB5 обязан явно выдавать 0.)
- **Выход звука — МОНО, ПРАВЫЙ канал, «13 нога».** Т.е. нужен `DAC_OUTPUT_MONO_R`
  (правый канал), а не MONO_L и не LR. Схема v5.1 в docs — эталонная, наша плата
  разведена иначе, поэтому верить словам владельца, а не картинке.
- Зарядка — отдельная микросхема (встроенный зарядник BR25 не используется).

---

## 1. Железо / распиновка (AC6965A, 24 пина, плата OS-808)

| Пин | Порт | Что на плате | В прошивке |
|----|------|--------------|------------|
| 1 | PC5 | LED (через R8 1K → BLED1) | выход, активный **высокий**; мигает без сопряжения, горит при связи (`os808_debug_timer`, TCFG_LED) |
| 2 | PC4 | CMD (TF-карта) | скан пинов (лог) |
| 3 | USBDM/PC3 | DAT / USBDM (USB D−) | iokey **NEXT/vol+** (`TCFG_IOKEY_NEXT_ONE_PORT = IO_PORT_DM`) |
| 4 | USBDP/ADC13 | USBDP (USB D+) | **свободен**: кнопки на DP нет (ADC DP = 1023 всегда, v40/v41) |
| 5 | PA4/AUX0R | AUXR | скан |
| 6 | PA3/AUX0L | AUXL | скан |
| 7 | PA2/PA0/MIC_BIAS | LED-схема (рефдизайн) | у нас **power** (`TCFG_IOKEY_POWER_ONE_PORT = IO_PORTA_02`), LOW = нажато |
| 8 | MIC | микрофон | — |
| 9 | DACVSS | земля DAC | — |
| 10 | VCOM | C11/R105 | — |
| 11 | **DACL** | звук (левый) | — |
| 12 | **DACR** | звук (правый) → **усилитель на плате** (владелец: «13 нога») | v34: `DAC_OUTPUT_LR` (откат к v32) |
| 13 | PB7/ADC9/AUX1R | RXD (UART) | скан пинов |
| 14 | PB6/ADC8/AUX1L | TXD (UART) | скан пинов |
| 15 | PB4/ADC7 | **ADKEY**: MODE 0R / PREV-VOL− 9.1K / PP 15K / NEXT-VOL+ 24K / AUX_DET 220K, подтяжка R12 **22K** на 3.3 В | v32: ADC PB4 пишется в чёрный ящик (тип 5 id 10). ADKEY-драйвер пока **выключен** |
| 16 | PB5/LDO_IN | **MUTE** усилителя LTK5128D (SD), «high = тишина, low = играет» | выход; v49: **1 первым действием `board_init()`** (`os808_amp_early_init`), 0 через 120 мс после появления звука; 1 перед выключением и после ~1.2 с тишины |
| 17 | VBAT | VMCU | — |
| 18 | VDDIO | +3.3 В | — |
| 19 | BT_AVDD | — | — |
| 20 | VSSIO | GND | — |
| 21 | FMIP | — | — |
| 22 | BT_RF | антенна C4 | — |
| 23/24 | BT_OSCI/OSCO | кварц 24 МГц | — |

Усилители: **U1/U3 LTK5128D** (моно/стерео варианты рефдизайна), вход — DACL/DACR через 47K,
выход — SPK1/SPK2. **Выхода звука с PB7 нет** — звук только через DACL/DACR.
Часы: SFC 64 МГц (при TWS/AEC — 100 МГц), `CLK_CON2` меняется при смене частоты.

---

## 2. Аудио-тракт

| Параметр | Значение | Файл |
|---|---|---|
| `TCFG_AUDIO_DAC_ENABLE` | ENABLE | cfg.h:363 |
| `TCFG_AUDIO_DAC_LDO_VOLT` | `DACVDD_LDO_2_90V` | cfg.h:369 |
| `TCFG_AUDIO_DAC_PA_PORT` | `NO_CONFIG_PORT` (усилитель включаем сами, PB5) | cfg.h:371 |
| `dac_data.zero_cross_detect` | **1** (v49) | как во всех SDK-платах; гасит переход ЦАП по нулю |
| `TCFG_AUDIO_DAC_CONNECT_MODE` | **`DAC_OUTPUT_LR`** (v34: откат звука к v32 по просьбе владельца; факт «моно/правый/13 нога» сохранён в разделе 0) | cfg.h:379 |
| `SYS_VOL_TYPE` | `VOL_TYPE_ANALOG` → `SYS_MAX_VOL = MAX_ANA_VOL = 30` | cfg.h:409 |
| `SYS_DIGVOL_GROUP_EN` | DISABLE (группы цифровой громкости не используются) | cfg.h:406 |
| `SYS_DEFAULT_VOL` | 0 | audio_config.h:116 |
| `SYS_DEFAULT_TONE_VOL` | **10** (из 30, ~33 %) | audio_config.h:117 |
| `APP_AUDIO_STATE_WTONE_BY_MUSIC` | **0** — громкость тона НЕ равна музыке | cfg.h:418 |
| `TONE_MODE_DEFAULE_VOLUME` | 0 (иначе тон форсится в это значение) | cfg.h:420 |
| `get_tone_vol()` | `return audio_cfg.tone_vol` (10) | `apps/soundbox/common/user_cfg_new.c:189` |
| `get_max_sys_vol()` | `audio_cfg.max_sys_vol` = 30 | там же:179 |

Как считается громкость тона: `audio_dec_app_audio_state_switch()` → `app_audio_state_switch(WTONE, get_tone_vol())`
→ `app_audio_set_volume(WTONE, vol)` → `app_var.wtone_volume = vol` (аналоговая громкость DAC).

---

## 3. Декодеры / профили BT

| Параметр | Значение | Комментарий |
|---|---|---|
| `TCFG_DEC_MP3_ENABLE` | **ENABLE** (v51) | стоковые mp3-тоны; тянет `mp3_decoder` и `AUDIO_CODING_MP3` из `mp3_dec_lib.a` |
| `TCFG_DEC_G729_ENABLE` | **DISABLE** (v51) | `.wtg` больше не используется, декодер выключен ради места |
| ~~`TCFG_DEC_G729_ENABLE` ENABLE~~ | — | было в v20…v50: `.wtg` = G729A, 8 кГц, кадр 10 б (80 сэмплов) |
| `TCFG_DEC_WTGV2_ENABLE` | DISABLE | формат `.wts` не используется |
| `TCFG_DEC_SBC_ENABLE` / `MSBC` | ENABLE | нужны для A2DP/HFP-стека |
| `TCFG_HFP_ENABLE` / `USER_SUPPORT_PROFILE_HFP` | **1** (v49) | только ради заряда АКБ на телефоне; звонки не нужны |
| SCO (`__set_disable_sco_flag`) | **1** (v49) | SCO не поднимается вообще |
| HFP во время звонка | **отключается** (v50) | `bt_event_fun.c`: INCOME/OUT/ACTIVE → `USER_CTRL_HFP_DISCONNECT`, HANGUP → через 1 с `USER_CTRL_HFP_CMD_BEGIN`. Телефон держит звук у себя, после отбоя заряд возвращается |
| `TCFG_A2DP_ENABLE` | **1** | музыка с телефона (требование) |
| `TCFG_DEC2TWS_ENABLE` | 0 | TWS не нужен |
| BT class (COD) | **0x240414** (v48) | `__change_hci_class_type(BD_CLASS_LOUDSPEAKER)` — ноут видит колонку, а не «гарнитуру» |
| `TCFG_TONE2TWS_ENABLE` | 0 | — |

---

## 4. EQ

- `TCFG_EQ_SECTION_MAX = 20` — **не менять** (внутренний размер таблиц).
- 10-полосный EQ для приложения эмулируется в RCSP-слое (v22): наружу отдаём 10 полос,
  внутрь пишем в 20-полосный банк. Проверено рабочим.
- Сохранение EQ (v48): `CFG_RCSP_ADV_EQ_MODE_SETTING` (20) и `CFG_RCSP_ADV_EQ_DATA_SETTING` (21)
  читаются **независимо** — пресет пишет только MODE, 10 полос — MODE+DATA.
  `os808_eq_reapply()` (`eq_config.c`) накатывает режим на живой handle при старте звука.

---

## 5. Питание / включение / сон

| Параметр | Значение | Смысл |
|---|---|---|
| `TCFG_POWER_ON_NEED_KEY` | **1** (v31) | при POR без удержания power ~0.7 с чип уходит в `power_set_soft_poweroff()` |
| `TCFG_CHARGE_ENABLE` | **DISABLE** (v33; зарядка на отдельной микросхеме, встроенный зарядник BR25 сидит на пине 16 = LDO_IN = PB5 = MUTE) | cfg.h:98 |
| `TCFG_CHARGE_POWERON_ENABLE` | DISABLE | «зарядка не включает устройство» |
| `TCFG_CHARGE_OFF_POWERON_NE` | ENABLE | при отключении зарядки/soft-reset не требуем кнопку |
| `TCFG_LOWPOWER_LOWPOWER_SEL` | 0 (SLEEP выкл) | иначе сам уходит в сон |
| `TCFG_AUTO_SHUT_DOWN_TIME` | 0 | автоотключение выключено |
| `TCFG_SYS_LVD_EN` | 1 | контроль низкого напряжения |

Пробуждение: патч v30 — `wk_param.port0.iomap` = **PA2** (было PA6, которого нет в корпусе);
`board_set_soft_poweroff()` и `sleep_enter_callback()` явно настраивают PA2 (вход + подтяжка вверх + DIE).

---

## 6. Клавиши

`TCFG_IOKEY_ENABLE = ENABLE_THIS_MOUDLE`, таблица — `key_table/iokey_table.c`:

| Кнопка | Порт | Короткое | Долгое |
|---|---|---|---|
| power | PA2 (LOW) | `KEY_MUSIC_PP` | `KEY_POWEROFF` |
| NEXT/vol+ | DM (LOW) | `KEY_MUSIC_NEXT` | `KEY_VOL_UP` |
| PREV/vol− | **PA0** (LOW) | **`KEY_MUSIC_PREV`** (v46) | `KEY_VOL_DOWN` |

`TCFG_ADKEY_ENABLE = DISABLE_THIS_MOUDLE`; шаблон в cfg.h рассчитан на PA2/AD_CH_PA0 и лестницу
3K/6.2K/…, к нашей плате не подходит.

**ADKEY на PB4 не нужен (закрыто в v37/v38):** ADC на PB4 не реагирует ни на одно нажатие
ни без подтяжки (~330), ни с внутренней подтяжкой (ровно 1023). Значит на реальной плате
лестницы R12 22K + 9.1K/15K/24K нет — эталонная схема AC6965A v5.1 к OS-808 не применима.

**vol− на DP — ОПРОВЕРГНУТО (v40):** гипотеза «не работала из-за нашей строки
`gpio_set_dieh(IO_PORT_DP, 0)`» **неверна**. В логе v38 все переходы DP сидят на
отметках 0.00–0.30 с — это перечисление USB (дамп снимается с воткнутым USB), а не
кнопка; дальше DP не меняется ни разу. Владелец на v38: vol− «вообще ничего».
Строка `gpio_set_dieh(DP,0)` из `os808_debug_init()` удалена (не мешает), но причиной
она не была.

**vol− НАЙДЕНА (v44):** это **PA0**. В v44 подтяжка была включена на всех пинах
A/B/C, и в логе на каждое нажатие vol− проседал ровно PA0 (`PORTA IN=007F ↔ 007E`),
а на vol+ PA0 не двигался (работает DM). Дальше v45: `TCFG_IOKEY_PREV_ONE_PORT =
IO_PORTA_00` — убавление заработало. До этого PA0 просто не было в списке
опрашиваемых пинов.

**PORTD — это НЕ кнопки (v42/v43):** PD0/PD1/PD3/PD4 ведутся схемой как **выходы**
(`DIR=FFE4`), PD1/PD2 дёргаются сами. Попытка настроить их через `gpio_set_*` (v42)
уронила приложение в ресет-петлю. PORTD больше не трогаем.

---

## 7. Тоны (звуки событий)

- В образе (v52+) — **7 стоковых mp3-тонов**, блок
  `build/tone_os808_mp3_v52.bin`: **23968 б**, SHA256
  `4CE2F881…`; файлы: `power_on` 5328, `power_off` 2448, `bt_conn` 1800,
  `bt_dconn` 1008, `vol_max` 1494, `vol_mute` 846, `low_power` 10614.
- Собирается `tools/make-tone-block.py` из полного стокового блока
  (`tools/extract-stock-tone.py` -> `build/tone_stock_mp3.bin`, 75408 б,
  28 файлов): пересчёт `off/size/dcrc/hcrc` заголовков JLFS + пересборка
  `index.idx` (TIDX), выравнивание 16 б, промежутки FF. Полный блок не
  влезает: ресурсы должны кончиться до `0x68FE0`; в v52 ресурсы кончаются на
  `0x66438`, зазор до `0x68FE0` — 11176 б.
- Убраны `bt` (режим BT без сопряжения молчит), `music`, `ring`, `tws_*`,
  цифры и прочее. В v51 блок был 34752 б (10 файлов, ещё `bt`, `music`,
  `ring`) — устарело.
- Включается `TCFG_DEC_MP3_ENABLE=ENABLE`, `TCFG_DEC_G729_ENABLE=DISABLE`
  (v51). После правки `.h` — `make pre_build` (обновляет
  `sdk_used_list.used`, иначе `mp3_decoder` не попадает в ELF).

---

## 8. Чёрный ящик (диагностика без UART)

- Сектор flash **0x7F000..0x80000**, до 240 записей по 16 байт:
  `magic 'O808' | type u8 | a | b | c | tick u32 (150 мс) | value u32`.
- Типы: 1 boot (a = `power_reset_src`), 2 audio (a = состояние, b = music_volume,
  **c = wtone_volume**), 3 pinscan (маска 9 выводов), 5 probe (a = id), 7 heartbeat.
- Пробы (тип 5): 0 `DAC_CON`, 1 `DAC_LEN|PNS`, 2 `DAC_ADR`, 3 `DAC_VL0`, 4 `DAC_TM0`,
  5 `dac_hdl` (state|mute|vol_l|vol_r), 6 `dac_hdl.analog`, 7 `SYS_DIV`, 8/9 `CLK_CON1/2`,
  10 ADC PB4 (ADKEY).
- Моменты проб: тики 2,3,4,5,6 (0.30–0.90 c — внутрь power_on-тона) и 30/60/120 (4.5/9/18 c).
- Тип 12 (v47) AMP: a = 1 вкл / 0 выкл, b = тики тишины. По нему видно, в какой момент
  открылся усилитель относительно `AUDIO state=tone` — так ищется щелчок.
- Тип 14 (v50) CALL: a = 1 INCOME / 2 OUT / 3 ACTIVE / 4 HANGUP / 5 HFP RECONNECT,
  v = `get_call_status()`.
- Тип 13 (v48) EQ: 1 WRITE (b = mode, c = ret MODE, v = ret DATA), 2 INIT (b = have_data,
  c = have_mode, v = mode|g0|g1|g2), 3 APPLY (b = eq_mode, c = g0, v = g1..g4).
- Чтение: `python tools\read-blackbox.py dumps\<дамп>.bin` (дамп снимается `flash-new.py` без `--write`).
- **С v54 запись выключена** (`#define OS808_LOG_ON 0` в `board_ac696x_btbox.c`,
  патч `tools\patch-v54.py`): `os808_log_put()` — пустышка, `os808_log_init()`
  сразу выходит (сектор `0x7F000` не читается и не стирается). Код лога
  сохранён: включить — поставить `OS808_LOG_ON 1`, пересобрать и прошить.

---

## 9. Сборка и прошивка

```
$R   = (Get-Location).Path
$SDK = "$R\fw-build\sdks\ac696x\SDK"
$TC  = "$R\fw-build\ac696n-kit\toolchain\JL\pi32"
$py  = "$R\.venv\Scripts\python.exe"
$env:JLSDK = $SDK; $env:JL_TOOLCHAIN = $TC
$make = "$R\fw-build\ac696n-kit\toolchain\make\mingw32-make.exe"

# 1) SDK ($SDK): PATH и сборка из каталога SDK
$env:PATH = "$TC\bin;$SDK\tools\utils;$SDK\cpu\br25\tools;" + $env:PATH
Set-Location $SDK
& $make pre_build
Remove-Item cpu\br25\tools\sdk.elf -ErrorAction SilentlyContinue
& $make cpu/br25/tools/sdk.elf -j8
# !!! make НЕ отслеживает зависимости от .h: после правки cfg.h удалить objs\**\*.o

# 2) app.bin
& $py "$R\tools\build-app.py" --force

# 3) образ (актуально: tone v52 + сохранить VM)
& $py "$R\tools\build-image.py" --app "$R\build\app.bin" `
    --tone "$R\build\tone_os808_mp3_v52.bin" `
    --out "$R\release\os808-v160-rcsp-vNN.bin" --keep-vm --force
#   без --tone = штатный tone-блок V160 (.wtg); без --keep-vm VM заливается FF

# 4) прошивка (модуль в UBOOT через USB; после --write передёрнуть питание!)
& $py "$R\tools\flash-new.py" --image "$R\release\<образ>.bin" --write --wait 180
#   без --write = только чтение/бэкап/сверка (так снимаем чёрный ящик)
```

Бюджет v54: app 383778 б (0x5DB22), ресурсы tone/cfg/eq кончаются на `0x66438`,
runtime `0x68FE0` → запас 11176 б. Подробнее — `docs/FINAL.md` §9.

---

## 10. Патчи (итог)

Патчи SDK — байтовые скрипты `tools\patch-vNN.py`; применяются к чистому SDK
по возрастанию номера (`tools\apply-patches.ps1`, на готовом SDK до v54 —
пропуск). Назначение каждого скрипта — в его docstring; итог в конфиге —
`docs\config-current.txt` и разделы 1–9 этого файла.

---

## 11. Статус вопросов (итог на v54)

1. **Звук**: **ЗАКРЫТО** — владелец подтвердил, что звук есть (v34, `DAC_OUTPUT_LR`).
2. **vol−**: **ЗАКРЫТО** — PA0, v45/v46 (короткое = трек назад, длинное = громкость вниз).
3. **LED**: работает — мигает без сопряжения, горит при связи (v25+). Точное
   совпадение с стоком не сверялось; при желании — сравнить с поведением стока.
4. **Заряд и звонок**: **ЗАКРЫТО** — v49 включил HFP ради заряда, v50 отключает
   HFP на время звонка и возвращает через 1 с после отбоя; подтверждено
   владельцем на v52 («всё работает»).
5. **bass/treble**: **ЗАКРЫТО** — `TCFG_AUDIO_OUT_EQ_ENABLE=1` + независимое
   чтение MODE/DATA (v48), сохраняются после перезагрузки; подтверждено.
6. **Два телефона**: **ЗАКРЫТО** — `TCFG_BD_NUM=2`, подключаются и
   переключаются; подтверждено владельцем (v46/v52).
7. **Фон и щелчок**: фон — **ЗАКРЫТО** (v47/v48, усилитель в shutdown при
   тишине); щелчок при включении — v53 (анти-поп), прошита 18.12.2026,
   результат проверки владельцем ещё не зафиксирован.
8. **Сброс при подключении телефона**: **ЗАКРЫТО** — v52 (`.mp3_ram` вне
   overlay), подтверждено владельцем.
9. **Чёрный ящик**: выключен в v54; прошита 18.12.2026, результат проверки
   владельцем ещё не зафиксирован.
10. **FM-радио**: не делалось, только анализ (см. `docs/FINAL.md` §11).

---

## 12. v52: почему падал mp3-тон (и почему G729 работал)

### Симптом
v51 (стоковые mp3-тоны): при подключении телефона — щелчок и сброс.
На старте `power_on.mp3` играет нормально, `bt_conn.mp3` — уже нет.

### Причина (карта линковки `cpu/br25/tools/sdk.map`)

```
.overlay_mp3  VMA 0x00018CEC                  <- адрес ОДИН для всех OVERLAY
  mp3_mem     0x18CF0 .. 0x1CBD4  (16100 б)   <- пул mp3-декодера (libmedia.a)
.overlay_aec  VMA 0x00018CEC
  cvsd-код    0x18CEC .. 0x18FF2  (774 б)     <- единственное, что реально копируется
  bd_base     0x18FFC .. 0x1A060  (BT stack base)
  acl_tx_pool 0x1A060 .. 0x1B060
  acl_rx_pool 0x1B060 .. 0x1DA60
  profile_*   0x1DAA0 .. 0x1E68C
```

Все члены `OVERLAY` линкуются по одному адресу — это нормально, потому что
`audio_overlay_load_code()` **копирует только код** (до `o_*_end`) и только по
требованию. Но `mp3_mem` — не код, а рабочий буфер: его никто не перезагружает,
декодер пишет в него напрямую. В итоге mp3-тон писал в RAM BT-стека.

- на старте это незаметно: BT ещё не инициализован, тон доигрывает, стек
  инициализуется поверх (поэтому `power_on` звучал);
- при подключении телефона играет `bt_conn.mp3` -> затирается живое состояние
  стека -> щелчок и сброс.

Стоковые тоны были G729 (`.wtg`), mp3-декодер не работал — конфликта не было.

### Что сделано (v52)
`cpu/br25/sdk_ld.c`: `*(.mp3_mem)`, `*(.mp3_ctrl_mem)`, `*(.mp3pick_mem)`,
`*(.mp3pick_ctrl_mem)` убраны из `.overlay_mp3` и лежат в собственной секции

```
.mp3_ram overlay_end (NOLOAD) : { ... } > ram0
. = ADDR(.mp3_ram) + SIZEOF(.mp3_ram);
```

Результат в `sdk.map`:

```
overlay_end = 0x1E69C
mp3_mem     0x1E69C .. 0x22580
mp3 (ctrl)  0x22580 .. 0x225BC
_HEAP_BEGIN 0x225BC   (куча 62756 б вместо 78916 б)
```

`config_mp3_dec_use_malloc` в этой сборке **не помогает**: символ
`config_mp3_dec_use_malloc` в `sdk.elf` вообще не линкуется (в `sdk.map` его
нет), декодер всегда берёт статический пул из `libmedia.a`.

### Грабли сборки
`sdk.ld` **не** пересобирается по зависимости — его генерирует `make pre_build`
(`cc -D__LD__ -E -P cpu/br25/sdk_ld.c -o cpu/br25/sdk.ld`). После правки
`sdk_ld.c` обязателен порядок: `make pre_build` -> удалить `sdk.elf` ->
`make cpu/br25/tools/sdk.elf -j8`. Иначе линкуется старый `sdk.ld` и в карте
остаётся прежняя раскладка.

### Тоны v52
Оставлено 7 файлов (23968 б): `power_on`, `power_off`, `bt_conn`, `bt_dconn`,
`vol_max`, `vol_mute`, `low_power`. Убраны `bt` (режим BT), `music`, `ring`,
`tws_*`, цифры и прочее — как было до mp3-эксперимента.
