<#
  dump-flash.ps1 - read the flash through isd_download.exe and sanity-check it.

  Usage:
      powershell -ExecutionPolicy Bypass -File dump-flash.ps1 -Isd "<путь>\isd_download.exe" -Out dump.bin
      powershell -ExecutionPolicy Bypass -File dump-flash.ps1 -Isd ... -Dev br21 -Range 0-4M

  Notes:
    - device id (br17/br21/br22/br23) depends on the chip; try br17 first.
    - run it BEFORE any write, keep the dump as a backup.
#>
param(
    [Parameter(Mandatory=$true)][string]$Isd,
    [string]$Out = "dump.bin",
    [string]$Dev = "br17",
    [string]$Range = "0-2M"
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path $Isd)) { throw "isd_download.exe not found: $Isd" }
if (Test-Path $Out) {
    $bak = "$Out.old"
    Move-Item $Out $bak -Force
    Write-Host "previous $Out moved to $bak"
}

$cliArgs = @('-dev', $Dev, '-read', $Out, $Range)
Write-Host ("running: `"$Isd`" " + ($cliArgs -join ' ')) -ForegroundColor Cyan
& $Isd @cliArgs
$code = $LASTEXITCODE

if (-not (Test-Path $Out)) {
    Write-Host "no output file produced (exit $code)." -ForegroundColor Red
    Write-Host "try another -Dev (br17 / br21 / br22 / br23) and check the USB connection."
    exit 1
}

$b = [System.IO.File]::ReadAllBytes($Out)
$nonzero = 0
foreach ($x in $b) { if ($x -ne 0xFF -and $x -ne 0x00) { $nonzero++; if ($nonzero -gt 1000) { break } } }
Write-Host ("dumped: {0} bytes, non-blank sample: {1}" -f $b.Length, $nonzero) -ForegroundColor Green

if ($nonzero -le 1000) {
    Write-Host "WARNING: dump looks empty/uniform - probably wrong device id or no access." -ForegroundColor Yellow
} else {
    Write-Host "OK. Next: patch-name.ps1 -File $Out -Old `"OS-808`" -New `"YOUR NAME`"" -ForegroundColor Green
}
exit 0
