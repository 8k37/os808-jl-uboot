# QUICKSTART — подключил USB → переименовал

> **Исторический документ первого этапа** (переименование через конфиг-зону
> `89 6C 4F 00`). Актуальная прошивка и её сборка — `../FINAL.md`,
> `../REPRODUCE.md`. Сейчас имя и все настройки — в прошивке, а не в
> конфиг-зоне.

Всё уже скачано и проверено (см. `TOOLS.md`). Когда колонка войдёт в режим
загрузчика, она покажется в Windows **диском** (SCSI). Дальше — одна команда.

## Что должно быть сделано до этого

1. Кабель: **зелёный → `DP`** (нога 4), **белый → `DM`** (нога 3), **чёрный → GND**.
   VBUS не подключаем, питание — от аккумулятора.
2. Колонка в режиме загрузчика. Признак: в списке дисков появился маленький
   USB-диск (обычно без файловой системы). Если его нет — нужен импульс
   (`jl_uboot_pulse.ino`) или подать VBUS.
3. Открывать PowerShell **от имени администратора** (raw-доступ к диску).

## Быстрый путь — один клик

1. Мышкой: запустить `RENAME.bat` из этой папки (`docs\first-stage\`). Команды
ниже — из корня репозитория. `RENAME.bat` сам вызывает `tools\jl-rename.ps1`.
2. Ввести новое имя (ASCII, до 32 символов; лучше до 20).
3. Подтвердить `y`.

Скрипт сам: найдёт диск → снимет полный бэкап в `backups/` → найдёт зону
`89 6C 4F 00` → запишет имя и PIN → перечитает и сверит.

## Тот же путь из консоли

```powershell
# посмотреть, какой диск появился (кандидат помечен Likely)
powershell -ExecutionPolicy Bypass -File .\tools\find-jl-disk.ps1

# сухой прогон: покажет имя, PIN, смещение, что будет записано
powershell -ExecutionPolicy Bypass -File .\tools\jl-rename.ps1 -Name "MY SPEAKER"

# применить
powershell -ExecutionPolicy Bypass -File .\tools\jl-rename.ps1 -Name "MY SPEAKER" -Yes
```

Если кандидатов несколько — добавь `-Disk 2` (номер из таблицы).

## Пошагово (если хочется руками)

```powershell
# 1. полный дамп (бэкап) — обязателен до любых изменений
powershell -ExecutionPolicy Bypass -File .\tools\raw-dump.ps1 -Number 2

# 2. разобрать дамп: смещение зоны, текущее имя, PIN
powershell -ExecutionPolicy Bypass -File .\tools\find-config.ps1 -File .\dump-jl-*.bin

# 3. собрать новый bt_cfg (79 байт) из этого же дампа
powershell -ExecutionPolicy Bypass -File .\tools\make-bt-cfg.ps1 -FromDump .\dump-jl-*.bin -Name "MY SPEAKER"

# 4. записать только 79 байт по смещению зоны (сверит чтением)
powershell -ExecutionPolicy Bypass -File .\tools\raw-write.ps1 -Number 2 -File .\tools\bt_cfg_new.bin -Offset 0x1F000 -Yes
```

Смещение `0x1F000` — пример из теста; реальное возьмёшь из вывода `find-config.ps1`.

## Откат

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\raw-write.ps1 -Number 2 -File .\backups\dump-YYYYMMDD-HHMMSS.bin -Yes
```

Полный образ того же размера пишется с нулевого сектора.

## Резервный путь: заводской `isd_download`

Если raw-доступ недоступен, есть штатная команда (из `sdk690x\download.bat`):

```powershell
cd .\tools\sdk690x
.\isd_download.exe -dev br17 -format cfg -f ..\..\tools\bt_cfg_new.bin
```

Она стирает 4K-зону BT-конфига и пишет туда `bt_cfg.bin`. Бэкап при этом не
делается, поэтому это — только запасной вариант.

## После записи

```powershell
powershell -ExecutionPolicy Bypass -File .\bt-config\check-bt.ps1 -Mac AABBCCDDEEFF
```

Отключить кабель, передёрнуть питание, спарить заново. Имя в таблице должно
стать новым.

## Чего не делаем

- не заливаем чужой образ кода — нужен вендорский ключ, чип ответит ошибкой;
- не правим прошивку (RCSP/BLE) — это пересборка, а не конфиг;
- не пишем без бэкапа и без `-Yes`.
