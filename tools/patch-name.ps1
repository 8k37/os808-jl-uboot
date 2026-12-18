<#
  patch-name.ps1 - find and replace a Bluetooth name inside a flash dump.

  The JieLi config area stores the BT name as plain ASCII, zero-padded.
  This script locates every occurrence of the old name (ASCII and UTF-16LE),
  shows the offset and context, and optionally writes a patched copy of the
  same size (no shifting, no checksum recalculation needed for bt_cfg).

  Usage:
      powershell -ExecutionPolicy Bypass -File patch-name.ps1 -File dump.bin -Old "OS-808" -New "MY SPEAKER"
      powershell -ExecutionPolicy Bypass -File patch-name.ps1 -File dump.bin -New "MY SPEAKER" -Apply
#>
param(
    [Parameter(Mandatory=$true)][string]$File,
    [string]$Old = "OS-808",
    [Parameter(Mandatory=$true)][string]$New,
    [switch]$Apply,
    [string]$Out = ""
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $File)) { throw "file not found: $File" }
$bytes = [System.IO.File]::ReadAllBytes($File)
Write-Host ("file: $File  ({0} bytes)" -f $bytes.Length)

$ascii = [System.Text.Encoding]::ASCII
$utf16 = [System.Text.Encoding]::Unicode

function Find-All {
    param([byte[]]$hay, [byte[]]$needle)
    $res = @()
    for ($i = 0; $i -le $hay.Length - $needle.Length; $i++) {
        $ok = $true
        for ($j = 0; $j -lt $needle.Length; $j++) {
            if ($hay[$i + $j] -ne $needle[$j]) { $ok = $false; break }
        }
        if ($ok) { $res += $i }
    }
    return $res
}

$hits = @()
foreach ($enc in @(
    @{ Name = 'ASCII';   Bytes = $ascii.GetBytes($Old) },
    @{ Name = 'UTF16LE'; Bytes = $utf16.GetBytes($Old) }
)) {
    $found = Find-All -hay $bytes -needle $enc.Bytes
    foreach ($off in $found) {
        $from = [Math]::Max(0, $off - 8)
        $len = [Math]::Min(48, $bytes.Length - $from)
        $ctx = $bytes[$from..($from + $len - 1)] | ForEach-Object {
            if ($_ -ge 32 -and $_ -lt 127) { [char]$_ } else { '.' }
        }
        $hits += [PSCustomObject]@{
            Offset = ('0x{0:X6}' -f $off)
            Type   = $enc.Name
            Length = $enc.Bytes.Length
            Context = (-join $ctx)
            Raw    = $off
        }
    }
}

if ($hits.Count -eq 0) {
    Write-Host "No occurrence of '$Old' found." -ForegroundColor Yellow
    Write-Host "Try another spelling, or search for 'JL_' / 'BLE_NAME' markers."
    exit 1
}

Write-Host ""
$hits | Select-Object Offset, Type, Length, Context | Format-Table -AutoSize | Out-String -Width 160 | Write-Host

$maxLen = ($hits | Measure-Object -Property Length -Minimum).Minimum
if ($New.Length -gt $maxLen) {
    Write-Host ("New name is too long: {0} chars, field allows {1}." -f $New.Length, $maxLen) -ForegroundColor Red
    Write-Host "Use a shorter name (bytes must fit the existing field)."
    exit 2
}

if (-not $Apply) {
    Write-Host "Dry run only. Re-run with -Apply to write a patched copy." -ForegroundColor Cyan
    exit 0
}

if (-not $Out) { $Out = [System.IO.Path]::ChangeExtension($File, ".patched.bin") }
$patched = [byte[]]$bytes.Clone()

foreach ($h in $hits) {
    $off = [int]$h.Raw
    $needle = if ($h.Type -eq 'ASCII') { $ascii.GetBytes($Old) } else { $utf16.GetBytes($Old) }
    for ($k = 0; $k -lt $needle.Length; $k++) { $patched[$off + $k] = 0x00 }
    $newBytes = if ($h.Type -eq 'ASCII') { $ascii.GetBytes($New) } else { $utf16.GetBytes($New) }
    for ($k = 0; $k -lt $newBytes.Length; $k++) { $patched[$off + $k] = $newBytes[$k] }
    Write-Host ("patched {0} at {1} -> '{2}'" -f $h.Type, $h.Offset, $New)
}

[System.IO.File]::WriteAllBytes($Out, $patched)
Write-Host ("written: $Out  ({0} bytes, same size)" -f $patched.Length) -ForegroundColor Green
Write-Host "Now flash it back and pair again; run bt-config/check-bt.ps1 to verify."
