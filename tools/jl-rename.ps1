<#
  jl-rename.ps1 - one-shot Bluetooth rename for a JieLi speaker in loader mode.

  Does the whole safe sequence:
      1. find the loader disk (small USB/removable disk, not the system disk)
      2. take a FULL backup dump  (the only way back)
      3. locate the 89 6C 4F 00 config zone
      4. build a patched 79-byte config with the new name / PIN
      5. write ONLY those 79 bytes back
      6. read them back and compare

  Default is a dry run. Add -Yes to actually write.
  Requires Administrator (raw disk access).

  Usage:
      powershell -ExecutionPolicy Bypass -File jl-rename.ps1 -Name "MY SPEAKER"
      powershell -ExecutionPolicy Bypass -File jl-rename.ps1 -Name "MY SPEAKER" -Yes
      powershell -ExecutionPolicy Bypass -File jl-rename.ps1 -Name "MY SPEAKER" -Disk 2 -Pin 1234 -Yes
#>
param(
    [Parameter(Mandatory=$true)][string]$Name,
    [string]$Pin = "0000",
    [int]$Disk = -1,
    [string]$Path = "",
    [switch]$Yes,
    [switch]$Interactive,
    [string]$BackupDir = ""
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\jl-disk-lib.ps1"

if (-not $Path -and -not (Test-JlElevated)) {
    throw "Run PowerShell as Administrator: raw disk access is required."
}

# --- 1. pick the disk ------------------------------------------------------
Write-Host "=== 1/6 locate loader disk ===" -ForegroundColor Cyan

$target = $null
$total = 0L

if ($Path) {
    if (-not (Test-Path $Path)) { throw "path not found: $Path" }
    $total = (Get-Item $Path).Length
    Write-Host ("using explicit path: {0} ({1})" -f $Path, (Format-JlSize $total)) -ForegroundColor Green
    $target = [PSCustomObject]@{ Number = -1; Path = $Path; Name = "(file)"; IsSystem = $false }
} else {
    $all = Get-JlDiskCandidates
    $all | Select-Object Number, Path, Name, SizeMB, BusType, Likely | Format-Table -AutoSize | Out-String -Width 160 | Write-Host

    $target = if ($Disk -ge 0) { $all | Where-Object { $_.Number -eq $Disk } } else { $all | Where-Object { $_.Likely } }
    if (-not $target) { throw "no candidate disk. Is the speaker in loader mode? Use -Disk <n> to pick one manually." }
    if (@($target).Count -gt 1) {
        throw ("several candidates ({0}). Pick one with -Disk <n>." -f (($target | ForEach-Object { $_.Number }) -join ', '))
    }
    $target = @($target)[0]
    if ($target.IsSystem) { throw "refusing to touch the system disk" }

    $diskObj = Get-Disk -Number $target.Number
    $total = [long]$diskObj.Size
    Write-Host ("using disk {0}: {1}  ({2})" -f $target.Number, $target.Name, (Format-JlSize $total)) -ForegroundColor Green
}

# --- 2. backup -------------------------------------------------------------
Write-Host ""
Write-Host "=== 2/6 full backup ===" -ForegroundColor Cyan
if (-not $BackupDir) { $BackupDir = Join-Path (Split-Path $PSScriptRoot -Parent) "backups" }
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dumpPath = Join-Path $BackupDir ("dump-{0}.bin" -f $stamp)

$h = Open-JlDisk -Path $target.Path
try {
    $fs = [System.IO.File]::Create($dumpPath)
    try {
        $pos = 0L
        $chunk = 64KB
        while ($pos -lt $total) {
            $want = [int][Math]::Min([long]$chunk, $total - $pos)
            $buf = Read-JlDiskRange -Handle $h -Offset $pos -Count $want
            if ($buf.Length -eq 0) { break }
            $fs.Write($buf, 0, $buf.Length)
            $pos += $buf.Length
        }
    } finally { $fs.Dispose() }
} finally { $h.Dispose() }

$dumpLen = (Get-Item $dumpPath).Length
Write-Host ("backup: {0}  ({1})" -f $dumpPath, (Format-JlSize $dumpLen)) -ForegroundColor Green
Write-Host ("sha256: {0}" -f (Get-FileHash $dumpPath -Algorithm SHA256).Hash)

if ($dumpLen -lt $total) {
    throw ("backup is short ({0} of {1} bytes). Not writing anything." -f $dumpLen, $total)
}

$dumpBytes = [System.IO.File]::ReadAllBytes($dumpPath)
$nonFF = 0
foreach ($b in $dumpBytes) { if ($b -ne 0xFF) { $nonFF++ } }
if ($nonFF -lt 64) { throw "backup looks blank (all 0xFF). Wrong disk? Not in loader mode?" }

# --- 3. find the config zone ----------------------------------------------
Write-Host ""
Write-Host "=== 3/6 find config zone ===" -ForegroundColor Cyan
$zones = Get-JlConfigZones -Bytes $dumpBytes
if (-not $zones) {
    throw ("no 89 6C 4F 00 zone found in {0}. Backup kept. Nothing written." -f $dumpPath)
}
$zones | Select-Object OffsetHex, Name, Pin | Format-Table -AutoSize | Out-String -Width 120 | Write-Host

$zone = $zones[0]
if (@($zones).Count -gt 1) {
    Write-Host "several zones found; using the first one." -ForegroundColor Yellow
}
Write-Host ("zone: {0}   current name: '{1}'   pin: '{2}'" -f $zone.OffsetHex, $zone.Name, $zone.Pin)

# --- 4. build the patched config ------------------------------------------
Write-Host ""
Write-Host "=== 4/6 build patched config ===" -ForegroundColor Cyan
$cfg = New-Object byte[] 79
[Array]::Copy($dumpBytes, $zone.Offset, $cfg, 0, 79)

$enc = [System.Text.Encoding]::ASCII
$nameBytes = $enc.GetBytes($Name)
if ($nameBytes.Length -gt 32) { throw ("name is {0} bytes, field allows 32" -f $nameBytes.Length) }
foreach ($b in $nameBytes) { if ($b -lt 32 -or $b -gt 126) { throw "name must be printable ASCII" } }
if ($Pin -notmatch '^\d{4}$') { throw "PIN must be exactly 4 digits" }

for ($i = 0; $i -lt 32; $i++) { $cfg[4 + $i] = 0x00 }
[Array]::Copy($nameBytes, 0, $cfg, 4, $nameBytes.Length)
[Array]::Copy($enc.GetBytes($Pin), 0, $cfg, 36, 4)

$cfgPath = Join-Path $BackupDir ("bt_cfg-{0}.bin" -f $stamp)
[System.IO.File]::WriteAllBytes($cfgPath, $cfg)
Write-Host ("new name: '{0}'   pin: '{1}'" -f $Name, $Pin)
Write-Host ("config:   {0}  (79 bytes)" -f $cfgPath)
Write-Host (($cfg | ForEach-Object { $_.ToString('X2') }) -join ' ')

# --- 5. write --------------------------------------------------------------
Write-Host ""
Write-Host "=== 5/6 write ===" -ForegroundColor Cyan
if (-not $Yes) {
    if ($Interactive) {
        Write-Host ""
        $ans = Read-Host ("Write these 79 bytes to {0} at 0x{1:X}? [y/N]" -f $target.Path, $zone.Offset)
        if ($ans -notmatch '^(y|yes|д|да)$') {
            Write-Host "Cancelled - nothing written." -ForegroundColor Yellow
            exit 0
        }
    } else {
        Write-Host "DRY RUN - nothing written." -ForegroundColor Yellow
        if ($Path) {
            Write-Host ("To apply:  jl-rename.ps1 -Name `"{0}`" -Pin {1} -Path `"{2}`" -Yes" -f $Name, $Pin, $Path)
        } else {
            Write-Host ("To apply:  jl-rename.ps1 -Name `"{0}`" -Pin {1} -Disk {2} -Yes" -f $Name, $Pin, $target.Number)
        }
        exit 0
    }
}

$hw = Open-JlDisk -Path $target.Path -Write
try {
    Write-JlDiskRange -Handle $hw -Offset $zone.Offset -Data $cfg
    Write-Host ("wrote 79 bytes at 0x{0:X}" -f $zone.Offset) -ForegroundColor Green
    Start-Sleep -Milliseconds 300
    $back = Read-JlDiskRange -Handle $hw -Offset $zone.Offset -Count 79
} finally { $hw.Dispose() }

# --- 6. verify -------------------------------------------------------------
Write-Host ""
Write-Host "=== 6/6 verify ===" -ForegroundColor Cyan
$same = $true
for ($i = 0; $i -lt 79; $i++) { if ($back[$i] -ne $cfg[$i]) { $same = $false; break } }
if ($same) {
    Write-Host "readback OK - name written and confirmed." -ForegroundColor Green
} else {
    Write-Host "readback MISMATCH." -ForegroundColor Red
    if ($Path) {
        Write-Host ("Restore from backup:  raw-write.ps1 -Path `"{0}`" -File `"{1}`" -Yes" -f $Path, $dumpPath)
    } else {
        Write-Host ("Restore from backup:  raw-write.ps1 -Number {0} -File `"{1}`" -Yes" -f $target.Number, $dumpPath)
    }
    exit 4
}

Write-Host ""
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "  1. unplug USB, power-cycle the speaker"
Write-Host "  2. pair again from Windows/phone (the old pairing may keep the old name)"
Write-Host "  3. verify:  powershell -File ..\bt-config\check-bt.ps1"
Write-Host ""
Write-Host ("Backup kept at: {0}" -f $dumpPath) -ForegroundColor Cyan
