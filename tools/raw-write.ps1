<#
  raw-write.ps1 - write a patched image (or a byte range) back to the JieLi disk.

  DANGEROUS BY DESIGN: it writes raw sectors. Always keep the dump from
  raw-dump.ps1. Two modes:

    full   - write a whole flash image, size must equal the current dump
    range  - write a small patch at a given offset (e.g. the 79-byte cfg zone)

  Requires Administrator and an explicit -Yes.

  Usage:
      powershell -ExecutionPolicy Bypass -File raw-write.ps1 -Number 2 -File dump.patched.bin -Yes
      powershell -ExecutionPolicy Bypass -File raw-write.ps1 -Number 2 -File bt_cfg_new.bin -Offset 0x1F000 -Yes
      powershell -ExecutionPolicy Bypass -File raw-write.ps1 -Number 2 -File bt_cfg_new.bin -Offset 0x1F000 -VerifyOnly
#>
param(
    [int]$Number = -1,
    [string]$Path = "",
    [Parameter(Mandatory=$true)][string]$File,
    [string]$Offset = "",
    [switch]$Yes,
    [switch]$VerifyOnly
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\jl-disk-lib.ps1"

if (-not (Test-Path $File)) { throw "file not found: $File" }

if (-not $Path) {
    if ($Number -lt 0) { throw "pass -Number <disk> or -Path <\\\\.\\PhysicalDriveN>" }
    $Path = Get-JlDiskPath -Number $Number
}

# raw physical drives need elevation; plain files do not (useful for dry runs)
if ($Path -like '\\.\PhysicalDrive*' -and -not (Test-JlElevated)) {
    throw "raw disk access requires Administrator."
}

$data = [System.IO.File]::ReadAllBytes($File)
$offsetVal = -1L
if ($Offset) {
    $m = [regex]::Match($Offset.Trim(), '^(0x)?([0-9A-Fa-f]+)$')
    if (-not $m.Success) { throw "bad -Offset '$Offset' (examples: 0x1F000, 126976)" }
    $offsetVal = if ($m.Groups[1].Success) { [Convert]::ToInt64($m.Groups[2].Value, 16) } else { [Convert]::ToInt64($m.Groups[2].Value, 10) }
}

$disk = $null
if ($Number -ge 0) { $disk = Get-Disk -Number $Number -ErrorAction SilentlyContinue }

Write-Host ("target: {0}" -f $Path)
if ($disk) { Write-Host ("device: {0} ({1})" -f $disk.FriendlyName, (Format-JlSize ([long]$disk.Size))) }
Write-Host ("file:   {0} ({1} bytes)" -f $File, $data.Length)
if ($offsetVal -ge 0) { Write-Host ("offset: 0x{0:X} ({1})" -f $offsetVal, $offsetVal) }

if ($offsetVal -lt 0) {
    if ($disk -and [long]$disk.Size -ne [long]$data.Length) {
        throw ("full-image mode: file is {0} bytes but disk is {1} bytes. Refusing." -f $data.Length, $disk.Size)
    }
    $offsetVal = 0
    Write-Host "mode:   FULL IMAGE" -ForegroundColor Yellow
} else {
    Write-Host "mode:   RANGE PATCH" -ForegroundColor Yellow
}

if ($VerifyOnly) {
    $h = Open-JlDisk -Path $Path
    try {
        $cur = Read-JlDiskRange -Handle $h -Offset $offsetVal -Count $data.Length
    } finally { $h.Dispose() }
    $same = $true
    for ($i = 0; $i -lt $data.Length; $i++) { if ($cur[$i] -ne $data[$i]) { $same = $false; break } }
    if ($same) { Write-Host "verify: device ALREADY matches the file." -ForegroundColor Green }
    else { Write-Host "verify: device DIFFERS from the file." -ForegroundColor Yellow }
    exit 0
}

if (-not $Yes) {
    Write-Host ""
    Write-Host "Refusing to write without -Yes. Re-run with -Yes when you are sure." -ForegroundColor Red
    Write-Host "Make sure a dump exists first: raw-dump.ps1" -ForegroundColor Red
    exit 2
}

Write-Host ""
Write-Host "writing..." -ForegroundColor Cyan
$h = Open-JlDisk -Path $Path -Write
try {
    Write-JlDiskRange -Handle $h -Offset $offsetVal -Data $data
    Write-Host ("wrote {0} bytes at 0x{1:X}" -f $data.Length, $offsetVal) -ForegroundColor Green

    Start-Sleep -Milliseconds 300
    $back = Read-JlDiskRange -Handle $h -Offset $offsetVal -Count $data.Length
    $same = $true
    for ($i = 0; $i -lt $data.Length; $i++) { if ($back[$i] -ne $data[$i]) { $same = $false; break } }
    if ($same) { Write-Host "readback: OK (bytes match)" -ForegroundColor Green }
    else { Write-Host "readback: MISMATCH - do not power off, retry the write." -ForegroundColor Red }
} finally { $h.Dispose() }

Write-Host ""
Write-Host "Now: unplug USB, power-cycle the speaker, pair again, then run bt-config\check-bt.ps1." -ForegroundColor Cyan
