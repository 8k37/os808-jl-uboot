<#
  make-bt-cfg.ps1 - build a bt_cfg.bin with a new Bluetooth name / PIN.

  Layout (verified against the AC690X SDK reference file, 79 bytes):
      0x00  magic 89 6C 4F 00
      0x04  BT name, 32 bytes, zero padded
      0x24  PIN, 4 ASCII digits
      ...   remaining bytes copied unchanged from the template

  Usage:
      powershell -ExecutionPolicy Bypass -File make-bt-cfg.ps1 -Name "MY SPEAKER"
      powershell -ExecutionPolicy Bypass -File make-bt-cfg.ps1 -Name "MY SPEAKER" -Pin 1234 -Out my.bin
      powershell -ExecutionPolicy Bypass -File make-bt-cfg.ps1 -FromDump dump.bin -Name "MY SPEAKER"
#>
param(
    [Parameter(Mandatory=$true)][string]$Name,
    [string]$Pin = "0000",
    [string]$Template = "",
    [string]$FromDump = "",
    [string]$Out = ""
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\jl-disk-lib.ps1"

$MAGIC = [byte[]](0x89, 0x6C, 0x4F, 0x00)
$NAME_LEN = 32
$NAME_OFF = 4
$PIN_OFF = 36

# --- pick a source ---------------------------------------------------------
$base = $null
$baseLabel = ""

if ($FromDump) {
    if (-not (Test-Path $FromDump)) { throw "dump not found: $FromDump" }
    $dump = [System.IO.File]::ReadAllBytes($FromDump)
    $zones = Get-JlConfigZones -Bytes $dump
    if (-not $zones) { throw "no JieLi config zone (89 6C 4F 00) in $FromDump" }
    $zone = $zones[0]
    Write-Host ("using zone from dump: {0} (name '{1}', pin '{2}')" -f $zone.OffsetHex, $zone.Name, $zone.Pin)
    $base = New-Object byte[] 79
    [Array]::Copy($dump, $zone.Offset, $base, 0, 79)
    $baseLabel = "dump:$FromDump@$($zone.OffsetHex)"
} else {
    if (-not $Template) {
        $Template = Join-Path $PSScriptRoot "sdk690x\bt_cfg_sample.bin"
    }
    if (-not (Test-Path $Template)) { throw "template not found: $Template" }
    $base = [System.IO.File]::ReadAllBytes($Template)
    $baseLabel = "template:$Template"
}

if ($base.Length -lt 40) { throw "source config is too short ($($base.Length) bytes)" }
if (-not ($base[0] -eq 0x89 -and $base[1] -eq 0x6C -and $base[2] -eq 0x4F -and $base[3] -eq 0x00)) {
    Write-Host "WARNING: source does not start with the 89 6C 4F 00 magic." -ForegroundColor Yellow
}

# --- validate inputs -------------------------------------------------------
$enc = [System.Text.Encoding]::ASCII
$nameBytes = $enc.GetBytes($Name)
if ($nameBytes.Length -gt $NAME_LEN) {
    throw ("name is {0} bytes, field allows {1}" -f $nameBytes.Length, $NAME_LEN)
}
foreach ($b in $nameBytes) {
    if ($b -lt 32 -or $b -gt 126) { throw "name must be printable ASCII (got byte 0x$($b.ToString('X2')))" }
}
if ($Pin -notmatch '^\d{4}$') { throw "PIN must be exactly 4 digits" }

# --- build -----------------------------------------------------------------
$cfg = New-Object byte[] $base.Length
[Array]::Copy($base, $cfg, $base.Length)

for ($i = 0; $i -lt $NAME_LEN; $i++) { $cfg[$NAME_OFF + $i] = 0x00 }
[Array]::Copy($nameBytes, 0, $cfg, $NAME_OFF, $nameBytes.Length)
[Array]::Copy($enc.GetBytes($Pin), 0, $cfg, $PIN_OFF, 4)

if (-not $Out) { $Out = Join-Path $PSScriptRoot "bt_cfg_new.bin" }
[System.IO.File]::WriteAllBytes($Out, $cfg)

# --- report ----------------------------------------------------------------
Write-Host ""
Write-Host ("source:  {0}" -f $baseLabel)
Write-Host ("written: {0}  ({1} bytes)" -f $Out, $cfg.Length) -ForegroundColor Green
Write-Host ("name:    '{0}'  ({1} bytes used of {2})" -f $Name, $nameBytes.Length, $NAME_LEN)
Write-Host ("pin:     '{0}'" -f $Pin)
Write-Host ("sha256:  {0}" -f (Get-FileHash $Out -Algorithm SHA256).Hash)
Write-Host ""
Write-Host "hex:"
Write-Host (($cfg | ForEach-Object { $_.ToString('X2') }) -join ' ')

if ($nameBytes.Length -gt 20) {
    Write-Host ""
    Write-Host "note: vendor app caps device names at 20 chars; longer names may be truncated in some UIs." -ForegroundColor Yellow
}
