<#
  find-config.ps1 - locate and decode the JieLi BT config zone inside a dump.

  Prints every 89 6C 4F 00 magic with its offset, the 32-byte BT name, the PIN,
  and a hex context view, so you can confirm the layout before writing anything.

  Usage:
      powershell -ExecutionPolicy Bypass -File find-config.ps1 -File dump.bin
      powershell -ExecutionPolicy Bypass -File find-config.ps1 -File dump.bin -Context 96
#>
param(
    [Parameter(Mandatory=$true)][string]$File,
    [int]$Context = 64
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\jl-disk-lib.ps1"

if (-not (Test-Path $File)) { throw "file not found: $File" }
$bytes = [System.IO.File]::ReadAllBytes($File)
Write-Host ("file:   {0}" -f $File)
Write-Host ("size:   {0} ({1} bytes)" -f (Format-JlSize $bytes.Length), $bytes.Length)
Write-Host ("sha256: {0}" -f (Get-FileHash $File -Algorithm SHA256).Hash)
Write-Host ""

$zones = Get-JlConfigZones -Bytes $bytes
if (-not $zones) {
    Write-Host "No JieLi config zone found." -ForegroundColor Yellow
    Write-Host "The magic 89 6C 4F 00 is absent. Either the dump is incomplete, or the"
    Write-Host "config lives elsewhere (another chip family / another flash layout)."
    exit 1
}

Write-Host "=== zones ===" -ForegroundColor Green
$zones | Select-Object OffsetHex, Name, Pin, Plausible | Format-Table -AutoSize | Out-String -Width 120 | Write-Host

foreach ($z in $zones) {
    Write-Host ("--- zone at {0} ---" -f $z.OffsetHex)
    $from = [Math]::Max(0, $z.Offset)
    $len  = [Math]::Min($Context, $bytes.Length - $from)
    $slice = $bytes[$from..($from + $len - 1)]
    for ($i = 0; $i -lt $slice.Length; $i += 16) {
        $line = $slice[$i..([Math]::Min($i + 15, $slice.Length - 1))]
        $hex = ($line | ForEach-Object { $_.ToString('X2') }) -join ' '
        $asc = -join ($line | ForEach-Object { if ($_ -ge 32 -and $_ -lt 127) { [char]$_ } else { '.' } })
        Write-Host ("  {0:X6}  {1,-47}  {2}" -f ($from + $i), $hex, $asc)
    }
    Write-Host ("  name field: '{0}'" -f $z.Name)
    Write-Host ("  pin field:  '{0}'" -f $z.Pin)
    Write-Host ""
}

Write-Host "=== what to do next ===" -ForegroundColor Cyan
$z = $zones[0]
Write-Host ("  powershell -File make-bt-cfg.ps1 -FromDump `"{0}`" -Name `"NEW NAME`"" -f $File)
Write-Host ("  then write the 79-byte result back to offset {0} (raw-write.ps1 -Offset {1})" -f $z.OffsetHex, $z.Offset)
