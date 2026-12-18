<#
  check-bt.ps1 - Bluetooth inventory: profiles, SPP / RCSP / BLE presence.

  Purpose: find out whether the device exposes any over-the-air
  configuration/update channel (SPP serial, BLE GATT, RCSP-like).
  Run it before and after reflashing and compare the output.

  Usage:
      powershell -ExecutionPolicy Bypass -File check-bt.ps1
      powershell -ExecutionPolicy Bypass -File check-bt.ps1 -Mac AABBCCDDEEFF
#>
param(
    [string]$Mac = ""
)

$ErrorActionPreference = 'SilentlyContinue'

$profileNames = @{
    '00001101' = 'SPP (serial port)'
    '00001103' = 'DUN (dial-up)'
    '00001104' = 'FAX'
    '00001105' = 'OBEX Object Push'
    '00001106' = 'OBEX File Transfer'
    '00001107' = 'IrMC Sync'
    '00001108' = 'Headset (HSP)'
    '0000110a' = 'Audio Source'
    '0000110b' = 'A2DP Audio Sink'
    '0000110c' = 'AVRCP Target'
    '0000110d' = 'A/V Remote Control'
    '0000110e' = 'AVRCP Controller'
    '00001112' = 'HID'
    '0000111e' = 'HFP AG (hands-free)'
    '0000111f' = 'HFP (hands-free)'
    '00001200' = 'PnP Information'
    '0000fd02' = 'JieLi RCSP (presumed)'
}

function Get-ProfileList {
    param([string]$InstanceId)
    $guids = [regex]::Matches($InstanceId, '\{([0-9a-fA-F]{8})-') | ForEach-Object { $_.Groups[1].Value.ToLower() }
    $out = @()
    foreach ($g in $guids) {
        if ($profileNames.ContainsKey($g)) { $out += $profileNames[$g] } else { $out += $g }
    }
    return (($out | Select-Object -Unique) -join ', ')
}

Write-Host "=== Paired / known Bluetooth devices ===" -ForegroundColor Cyan
$devRoot = 'HKLM:\SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices'
Get-ChildItem $devRoot | ForEach-Object {
    $mac = $_.PSChildName.ToUpper()
    if ($Mac -and $mac -ne $Mac.ToUpper()) { return }
    $p = Get-ItemProperty $_.PSPath
    $name = ''
    if ($p.Name -is [byte[]]) {
        $name = -join ($p.Name | Where-Object { $_ -ge 32 -and $_ -lt 127 } | ForEach-Object { [char]$_ })
    }
    $ids = Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like "*$mac*" } | Select-Object -ExpandProperty InstanceId
    [PSCustomObject]@{
        Mac        = $mac
        Name       = $name
        Vid        = ('0x{0:X4}' -f [int]$p.VID)
        Pid        = ('0x{0:X4}' -f [int]$p.PID)
        LmpVersion = $p.LmpVersion
        Profiles   = (Get-ProfileList -InstanceId ($ids -join ' '))
    }
} | Format-Table -AutoSize | Out-String -Width 200

Write-Host "=== PnP entries (classic Bluetooth) ===" -ForegroundColor Cyan
Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue |
    Where-Object { $_.InstanceId -like 'BTHENUM*' } |
    Select-Object Status, FriendlyName, @{n='Profile';e={ Get-ProfileList -InstanceId $_.InstanceId }} |
    Format-Table -AutoSize | Out-String -Width 200

Write-Host "=== BLE (GATT) entries ===" -ForegroundColor Cyan
Get-PnpDevice -ErrorAction SilentlyContinue |
    Where-Object { $_.InstanceId -like 'BTHLE*' -or $_.InstanceId -like 'BTHLEDEVICE*' } |
    Select-Object Status, FriendlyName, InstanceId |
    Format-Table -AutoSize | Out-String -Width 200

Write-Host "=== Verdict ===" -ForegroundColor Cyan
$allIds = (Get-PnpDevice -Class Bluetooth -ErrorAction SilentlyContinue | Select-Object -ExpandProperty InstanceId) -join ' '
$bleExists = [bool](Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object { $_.InstanceId -like 'BTHLE*' })
$hasSpp = $allIds -match '00001101'
$hasRcsp = $allIds -match 'fd02'
if ($hasSpp) { Write-Host "  SPP: PRESENT - serial channel may exist (RCSP/AT)." -ForegroundColor Green }
else { Write-Host "  SPP: absent - no over-the-air serial channel." -ForegroundColor Yellow }
if ($hasRcsp) { Write-Host "  RCSP service: FOUND." -ForegroundColor Green }
else { Write-Host "  RCSP service: not found." -ForegroundColor Yellow }
if ($bleExists) { Write-Host "  BLE: devices present (see above)." } else { Write-Host "  BLE: none." }
