# Сборка и прошивка ESP32-C3 SuperMini (JieLi UBOOT pulse)
#
# Использование:
#   powershell -ExecutionPolicy Bypass -File .\tools\esp32-flash.ps1
#   powershell -ExecutionPolicy Bypass -File .\tools\esp32-flash.ps1 -Port COM6
#   powershell -ExecutionPolicy Bypass -File .\tools\esp32-flash.ps1 -Monitor
#   powershell -ExecutionPolicy Bypass -File .\tools\esp32-flash.ps1 -Port COM6 -Rebuild
#
# Окружение (всё необязательно, можно задать переменными или параметрами):
#   PIO_ROOT   - где лежит PlatformIO (venv\Scripts\pio.exe) и проект;
#                по умолчанию %PUBLIC%\jl-pio (ASCII-путь без кириллицы)
#   PIO_PKG_DIR - каталог с локальными архивами пакетов (опционально)
#
# Почему пути в ASCII: в профиле пользователя бывает кириллица, из-за неё
# часть тулчейнов (RISC-V GCC, pi32-ld) падает при распаковке/линковке.

param(
    [string]$Port,
    [switch]$Monitor,
    [switch]$Rebuild,
    [string]$PioRoot = $(if ($env:PIO_ROOT) { $env:PIO_ROOT } else { Join-Path $env:PUBLIC 'jl-pio' }),
    [string]$PkgDir  = $(if ($env:PIO_PKG_DIR) { $env:PIO_PKG_DIR } else { Join-Path $env:PUBLIC 'jl-pio\pkgs' })
)

$ErrorActionPreference = 'Stop'

$pioRoot  = $PioRoot
$pioExe   = Join-Path $pioRoot 'venv\Scripts\pio.exe'
$coreDir  = Join-Path $pioRoot 'core'
$srcDir   = Join-Path $PSScriptRoot '..\esp32c3-jl-uboot'
$projDir  = Join-Path $pioRoot 'project'

if (-not (Test-Path $pioExe)) {
    throw "PlatformIO не найден: $pioExe. Создай venv в `$PioRoot и поставь platformio (см. esp32c3-jl-uboot\README.md)."
}

$env:PLATFORMIO_CORE_DIR = $coreDir
$env:PATH = (Join-Path $pioRoot 'venv\Scripts') + ';' + $env:PATH

# Платформа зафиксирована на espressif32@6.9.0 (arduino-esp32 2.0.17).
# Если рядом лежат скачанные вручную архивы пакетов (PIO_PKG_DIR) — ставим
# из них, иначе тянем платформу из реестра PlatformIO.
$localPkgs = @(
    @{ flag = '-p'; file = 'espressif32-6.9.0.tar.gz' },
    @{ flag = '-t'; file = 'toolchain-riscv32-esp-windows_amd64-8.4.0+2021r2-patch5.tar.gz' },
    @{ flag = '-t'; file = 'toolchain-xtensa-esp32-windows_amd64-8.4.0+2021r2-patch5.tar.gz' },
    @{ flag = '-t'; file = 'framework-arduinoespressif32-3.20017.241212+sha.dcc1105b.tar.gz' },
    @{ flag = '-t'; file = 'tool-esptoolpy-1.40501.0.tar.gz' }
)

$needPlatform = -not (Test-Path (Join-Path $coreDir 'platforms\espressif32\.piopm'))
if ($needPlatform) {
    $usedLocal = $false
    foreach ($p in $localPkgs) {
        $path = Join-Path $PkgDir $p.file
        if (Test-Path $path) {
            $usedLocal = $true
            Write-Host "=== пакет из локального архива: $($p.file) ==="
            & $pioExe pkg install -g $p.flag $path
            if ($LASTEXITCODE -ne 0) { throw "Не удалось поставить $($p.file)" }
        }
    }
    if (-not $usedLocal) {
        Write-Host '=== установка espressif32@6.9.0 из реестра PlatformIO ==='
        & $pioExe pkg install -g -p espressif32@6.9.0
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось установить платформу espressif32@6.9.0' }
    }
    if (-not (Test-Path (Join-Path $coreDir 'platforms\espressif32\.piopm'))) {
        throw 'Платформа espressif32 не установилась — проверь вывод pio pkg install'
    }
}

# Скетч копируется в ASCII-путь проекта
New-Item -ItemType Directory -Force -Path (Join-Path $projDir 'src') | Out-Null
Copy-Item (Join-Path $srcDir 'esp32c3-jl-uboot.ino') (Join-Path $projDir 'src\main.cpp') -Force
Copy-Item (Join-Path $srcDir 'platformio.ini')       (Join-Path $projDir 'platformio.ini') -Force

if ($Rebuild) {
    Write-Host '=== clean ==='
    & $pioExe run -d $projDir -t clean
}

Write-Host '=== build ==='
& $pioExe run -d $projDir
if ($LASTEXITCODE -ne 0) { throw "Сборка не удалась (exit $LASTEXITCODE)" }

if (-not $Port) {
    $ports = [System.IO.Ports.SerialPort]::GetPortNames()
    if ($ports.Count -eq 1) {
        $Port = $ports[0]
    } elseif ($ports.Count -eq 0) {
        Write-Host 'COM-портов нет. Подключи ESP32 по USB-C и повтори с -Port COMx.'
        exit 0
    } else {
        Write-Host "Найдено несколько портов: $($ports -join ', '). Укажи -Port COMx."
        exit 0
    }
}

Write-Host "=== upload -> $Port ==="
& $pioExe run -d $projDir -t upload --upload-port $Port
if ($LASTEXITCODE -ne 0) { throw "Прошивка не удалась (exit $LASTEXITCODE)" }

Write-Host ''
Write-Host "Готово. ESP32 прошит. Дальше: передёрни питание колонки в течение 60 секунд."
Write-Host "Проверка загрузчика: powershell -ExecutionPolicy Bypass -File .\tools\find-jl-disk.ps1"

if ($Monitor) {
    & $pioExe device monitor -d $projDir --port $Port --baud 115200
}
