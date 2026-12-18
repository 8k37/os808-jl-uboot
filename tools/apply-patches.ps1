# Применить все байтовые патчи SDK по возрастанию версии:
# patch-v9-log.py, patch-v10.py ... patch-v54.py.
#
# Скрипты патчей применяются ПО ПОРЯДКУ к чистому SDK (спарсенный клон из
# setup-fw-build.ps1). Если SDK уже пропатчен до v54 — скрипт ничего не делает.
# На частично пропатченном SDK останавливается с ошибкой (восстановите чистый SDK).
#
# Использование:
#   powershell -ExecutionPolicy Bypass -File .\tools\apply-patches.ps1
#   powershell -ExecutionPolicy Bypass -File .\tools\apply-patches.ps1 -Python .venv\Scripts\python.exe
#
# SDK берётся из %JLSDK% или fw-build\sdks\ac696x\SDK (см. tools\os808_common.py).

param(
    [string]$Python = $(if ($env:OS808_PY) { $env:OS808_PY } else { Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe' })
)

$ErrorActionPreference = 'Stop'
$Python = [System.IO.Path]::GetFullPath($Python)
if (-not (Test-Path $Python)) {
    throw "Python не найден: $Python (создай .venv или укажи -Python)"
}

$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$sdk = if ($env:JLSDK) { $env:JLSDK } else { Join-Path $root 'fw-build\sdks\ac696x\SDK' }
$board = Join-Path $sdk 'apps\soundbox\board\br25\board_ac696x_btbox\board_ac696x_btbox.c'
if (-not (Test-Path $board)) {
    throw "не найден SDK: $board (сначала setup-fw-build.ps1 или задай JLSDK)"
}

$txt = [System.IO.File]::ReadAllText($board)
if ($txt.Contains('OS808 v54')) {
    Write-Host 'SDK уже пропатчен до v54 — пропускаю.' -ForegroundColor Green
    exit 0
}
if ($txt.Contains('OS808 v') -or $txt.Contains('OS-808 v')) {
    throw 'SDK частично пропатчен (есть метки OS808, но не v54). Нужен чистый SDK из setup-fw-build.ps1.'
}

$patches = Get-ChildItem -LiteralPath $PSScriptRoot -Filter 'patch-v*.py' | Sort-Object {
    [int]([regex]::Match($_.BaseName, '^patch-v(\d+)').Groups[1].Value)
}
if ($patches.Count -eq 0) { throw "в $PSScriptRoot нет patch-v*.py" }

foreach ($p in $patches) {
    Write-Host "=== $($p.Name) ==="
    & $Python $p.FullName
    if ($LASTEXITCODE -ne 0) {
        throw "патч $($p.Name) завершился с ошибкой (exit $LASTEXITCODE). SDK теперь частично пропатчен — начни с чистого SDK."
    }
}
Write-Host ''
Write-Host "Готово: применено патчей: $($patches.Count)" -ForegroundColor Green
