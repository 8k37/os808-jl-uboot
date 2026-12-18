<#
  find-jl-disk.ps1 - locate the JieLi loader "disk" after the chip enters uboot.

  In loader mode the chip appears as a small SCSI removable disk. This script
  lists all physical disks, marks the likely candidate, and can verify it by
  reading the first sector (needs Administrator).

  Usage:
      powershell -ExecutionPolicy Bypass -File find-jl-disk.ps1
      powershell -ExecutionPolicy Bypass -File find-jl-disk.ps1 -Probe
      powershell -ExecutionPolicy Bypass -File find-jl-disk.ps1 -Probe -Number 2
#>
param(
    [switch]$Probe,
    [int]$Number = -1
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\jl-disk-lib.ps1"

Write-Host "=== physical disks ===" -ForegroundColor Cyan
$all = Get-JlDiskCandidates
$all | Select-Object Number, Path, Name, SizeMB, BusType, Partition, Likely, Notes |
    Format-Table -AutoSize | Out-String -Width 200 | Write-Host

$cand = $all | Where-Object { $_.Likely }
if ($Number -ge 0) { $cand = $all | Where-Object { $_.Number -eq $Number } }

if (-not $cand) {
    Write-Host "No likely JieLi disk found." -ForegroundColor Yellow
    Write-Host "Expected: a small (<= 64 MB) USB/removable disk that was not present before."
    Write-Host "If the speaker is not in loader mode yet, enter uboot first (see docs/first-stage/QUICKSTART.md)."
    exit 1
}

Write-Host "=== candidate(s) ===" -ForegroundColor Green
$cand | Select-Object Number, Path, SizeMB, BusType, Partition | Format-Table -AutoSize | Out-String -Width 160 | Write-Host

if (-not $Probe) {
    Write-Host "Next: run with -Probe to read the first sector (needs Administrator)."
    exit 0
}

if (-not (Test-JlElevated)) {
    Write-Host "Probe needs an elevated PowerShell (raw disk access)." -ForegroundColor Red
    exit 2
}

foreach ($d in $cand) {
    try {
        $h = Open-JlDisk -Path $d.Path
        $sector = Read-JlDiskRange -Handle $h -Offset 0 -Count 512
        $h.Dispose()

        $nonzero = ($sector | Where-Object { $_ -ne 0x00 -and $_ -ne 0xFF }).Count
        $hex = ($sector[0..31] | ForEach-Object { $_.ToString('X2') }) -join ' '
        $ascii = -join ($sector[0..63] | ForEach-Object { if ($_ -ge 32 -and $_ -lt 127) { [char]$_ } else { '.' } })

        Write-Host ("{0}: read OK, non-blank bytes in sector 0: {1}" -f $d.Path, $nonzero) -ForegroundColor Green
        Write-Host ("  first 32 bytes: {0}" -f $hex)
        Write-Host ("  ascii:          {0}" -f $ascii)

        if ($sector[0] -eq 0x89 -and $sector[1] -eq 0x6C -and $sector[2] -eq 0x4F -and $sector[3] -eq 0x00) {
            Write-Host "  >>> JieLi config magic found at offset 0! This is the BT config zone start." -ForegroundColor Green
        }
    } catch {
        Write-Host ("{0}: probe failed - {1}" -f $d.Path, $_.Exception.Message) -ForegroundColor Yellow
    }
}
