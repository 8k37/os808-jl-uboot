<#
  watch-usb.ps1 - wait for a USB device to appear and identify it.

  Polls the USB tree and reports any NEW device instance (compared to the
  snapshot taken at start). Stops when a JieLi-looking device appears
  (VID_05D6, "UBOOT", "JL", or a new COM port), or on timeout.

  Usage:
      powershell -ExecutionPolicy Bypass -File watch-usb.ps1
      powershell -ExecutionPolicy Bypass -File watch-usb.ps1 -TimeoutSec 300
#>
param(
    [int]$TimeoutSec = 240,
    [int]$PollMs = 1500
)

$ErrorActionPreference = 'SilentlyContinue'

function Snapshot {
    $ids = @{}
    Get-PnpDevice -PresentOnly | ForEach-Object { $ids[$_.InstanceId] = $_.FriendlyName }
    return $ids
}

Write-Host "Snapshot of current USB devices..." -ForegroundColor Cyan
$before = Snapshot
Write-Host ("known USB-ish instances: " + $before.Count)
Write-Host "Now power-cycle the speaker / plug the cable. Waiting up to $TimeoutSec s..." -ForegroundColor Yellow

$deadline = (Get-Date).AddSeconds($TimeoutSec)
$found = $null

while ((Get-Date) -lt $deadline -and -not $found) {
    Start-Sleep -Milliseconds $PollMs
    $now = Snapshot
    foreach ($id in $now.Keys) {
        if (-not $before.ContainsKey($id)) {
            $name = $now[$id]
            Write-Host ""
            Write-Host "NEW DEVICE: $name" -ForegroundColor Green
            Write-Host "  InstanceId: $id"
            if ($id -match 'VID_05D6' -or $name -match 'UBOOT|JieLi|JL[_ ]' -or $id -match 'BR1[0-9]|BR2[0-9]') {
                $found = $id
                break
            }
        }
    }
}

if ($found) {
    Write-Host ""
    Write-Host "=== JieLi device detected ===" -ForegroundColor Green
    Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -eq $found } |
        Select-Object Status, Class, FriendlyName, InstanceId | Format-List
    Write-Host "Next: dump the flash BEFORE any change (see docs/first-stage/QUICKSTART.md)."
} else {
    Write-Host ""
    Write-Host "No JieLi device appeared within $TimeoutSec s." -ForegroundColor Yellow
    Write-Host "Check: D+ -> DP, D- -> DM, common GND, VBUS present, power was cycled"
    Write-Host "while the pulse was running (see jl_uboot_pulse.ino)."
}
