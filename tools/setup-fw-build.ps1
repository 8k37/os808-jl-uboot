# Скачивание внешних компонентов для сборки в fw-build/ (в git не входят).
#
#   fw-build/sdks/ac696x/SDK  - SDK AC696N_V160 (репозиторий AC6966-LOCK, папка SDK/)
#   fw-build/ac696n-kit/      - тулчейн JieLi, make, флешер jl_flasher.py, jlimg.py
#
# Использование:
#   powershell -ExecutionPolicy Bypass -File .\tools\setup-fw-build.ps1
#   powershell -ExecutionPolicy Bypass -File .\tools\setup-fw-build.ps1 -Dir ..\fw-build-alt
#
# Нужен git в PATH. Скрипт идемпотентен: уже скачанные репозитории не трогает.

param(
    [string]$Dir = (Join-Path $PSScriptRoot '..\fw-build')
)

$ErrorActionPreference = 'Stop'
$Dir = [System.IO.Path]::GetFullPath($Dir)
New-Item -ItemType Directory -Force -Path $Dir | Out-Null

function Get-Repo {
    param(
        [string]$Name,
        [string]$Url,
        [string[]]$Sparse,
        [string]$Branch = 'main'
    )
    $dst = Join-Path $Dir $Name
    $parent = Split-Path -Parent $dst
    New-Item -ItemType Directory -Force -Path $parent | Out-Null

    if (Test-Path (Join-Path $dst '.git')) {
        Write-Host "=== ${Name}: уже есть, пропускаю ==="
    } else {
        if (Test-Path $dst) {
            throw "каталог $dst уже существует, но это не git-репозиторий — удали его вручную"
        }
        Write-Host "=== ${Name}: клонирую $Url (sparse) ==="
        & git clone --filter=blob:none --no-checkout $Url $dst
        if ($LASTEXITCODE -ne 0) { throw "git clone не удался: $Url" }
        & git -C $dst sparse-checkout init --cone
        & git -C $dst sparse-checkout set @Sparse
        if ($LASTEXITCODE -ne 0) { throw "sparse-checkout не удался: $Name" }
        & git -C $dst checkout $Branch
        if ($LASTEXITCODE -ne 0) { throw "git checkout $Branch не удался: $Name" }
    }

    # проверка, что на месте всё, что нужно сборке
    foreach ($rel in $Sparse) {
        if (-not (Test-Path (Join-Path $dst $rel))) {
            throw "в $dst нет папки $rel — проверь sparse-checkout"
        }
    }
}

Get-Repo -Name 'sdks\ac696x' -Url 'https://github.com/swl746584785/AC6966-LOCK.git' -Sparse @('SDK')
Get-Repo -Name 'ac696n-kit' -Url 'https://github.com/kaustuv90/JieLi-AC696N-Custom-Firmware.git' -Sparse @('toolchain', 'flasher', 'tools', 'docs')

# что должно получиться
$need = @(
    'sdks\ac696x\SDK\Makefile',
    'sdks\ac696x\SDK\cpu\br25\tools\soundbox\standard\jl_isd.bin',
    'sdks\ac696x\SDK\cpu\br25\tools\remove_tailing_zeros.exe',
    'ac696n-kit\toolchain\JL\pi32\bin\llvm-objcopy.exe',
    'ac696n-kit\toolchain\make\mingw32-make.exe',
    'ac696n-kit\flasher\jl_flasher.py',
    'ac696n-kit\tools\jlimg.py'
)
$missing = @()
foreach ($rel in $need) {
    if (-not (Test-Path (Join-Path $Dir $rel))) { $missing += $rel }
}
if ($missing.Count -gt 0) {
    Write-Host ''
    Write-Host 'Не найдено (проверь структуру репозиториев):' -ForegroundColor Yellow
    $missing | ForEach-Object { Write-Host "  $_" }
    exit 1
}

Write-Host ''
Write-Host "Готово: $Dir" -ForegroundColor Green
Write-Host 'Дальше: создай .venv (requirements.txt) и переходи к docs/REPRODUCE.md.'
