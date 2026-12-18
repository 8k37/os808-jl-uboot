<#
  raw-dump.ps1 - full flash backup of the JieLi loader disk (raw read).

  In loader mode the chip is a SCSI removable disk, so the backup is a plain
  raw read of \\.\PhysicalDriveN. No vendor reader required.
  Requires an elevated PowerShell.

  Usage:
      powershell -ExecutionPolicy Bypass -File raw-dump.ps1 -Number 2
      powershell -ExecutionPolicy Bypass -File raw-dump.ps1 -Number 2 -Out dump.bin
      powershell -ExecutionPolicy Bypass -File raw-dump.ps1 -Number 2 -Size 4MB
#>
param(
    [int]$Number = -1,
    [string]$Path = "",
    [string]$Out = "",
    [string]$Size = "",
    [int]$ChunkKB = 64
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\jl-disk-lib.ps1"

if (-not $Path) {
    if ($Number -lt 0) { throw "pass -Number <disk> or -Path <\\\\.\\PhysicalDriveN>" }
    $Path = Get-JlDiskPath -Number $Number
}

# raw physical drives need elevation; plain files do not (useful for dry runs)
if ($Path -like '\\.\PhysicalDrive*' -and -not (Test-JlElevated)) {
    throw "raw disk access requires Administrator. Re-open PowerShell as Administrator."
}

$disk = $null
if ($Number -ge 0) { $disk = Get-Disk -Number $Number -ErrorAction SilentlyContinue }

$total = 0L
if ($Size) {
    $m = [regex]::Match($Size.Trim(), '^(\d+)\s*([KMG]?)B?$', 'IgnoreCase')
    if (-not $m.Success) { throw "bad -Size '$Size' (examples: 4MB, 2M, 524288)" }
    $val = [long]$m.Groups[1].Value
    switch ($m.Groups[2].Value.ToUpper()) {
        'K' { $val *= 1KB }
        'M' { $val *= 1MB }
        'G' { $val *= 1GB }
    }
    $total = $val
} elseif ($disk) {
    $total = [long]$disk.Size
} elseif (Test-Path $Path -PathType Leaf) {
    $total = (Get-Item $Path).Length
}

if ($total -le 0) { throw "cannot determine size; pass -Size (e.g. -Size 4MB)" }

if (-not $Out) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $Out = Join-Path (Split-Path $PSScriptRoot -Parent) ("dump-jl-{0}.bin" -f $stamp)
}
if (Test-Path $Out) {
    $bak = "$Out.old"
    Move-Item $Out $bak -Force
    Write-Host "previous $Out moved to $bak" -ForegroundColor Yellow
}

Write-Host ("source: {0}" -f $Path)
if ($disk) { Write-Host ("device: {0}  ({1})" -f $disk.FriendlyName, (Format-JlSize $total)) }
Write-Host ("target: {0}" -f $Out)
Write-Host ("size:   {0}" -f (Format-JlSize $total))

$handle = Open-JlDisk -Path $Path
try {
    $fs = [System.IO.File]::Create($Out)
    try {
        $chunk = $ChunkKB * 1KB
        $pos = 0L
        $lastPct = -10
        while ($pos -lt $total) {
            $want = [int][Math]::Min([long]$chunk, $total - $pos)
            try {
                $buf = Read-JlDiskRange -Handle $handle -Offset $pos -Count $want
            } catch {
                Write-Host ("read stopped at {0}: {1}" -f $pos, $_.Exception.Message) -ForegroundColor Yellow
                break
            }
            if ($buf.Length -eq 0) { break }
            $fs.Write($buf, 0, $buf.Length)
            $pos += $buf.Length
            $pct = [int](($pos * 100) / $total)
            if ($pct -ge $lastPct + 10) { $lastPct = $pct; Write-Host ("  {0,3}%  {1}" -f $pct, (Format-JlSize $pos)) }
        }
    } finally { $fs.Dispose() }
} finally { $handle.Dispose() }

$written = (Get-Item $Out).Length
$sha = (Get-FileHash $Out -Algorithm SHA256).Hash
Write-Host ""
Write-Host ("dumped {0} ({1})" -f (Format-JlSize $written), $Out) -ForegroundColor Green
Write-Host ("sha256: {0}" -f $sha)

$bytes = [System.IO.File]::ReadAllBytes($Out)
$nonFF = 0; $nonZero = 0
foreach ($b in $bytes) { if ($b -ne 0xFF) { $nonFF++ }; if ($b -ne 0x00) { $nonZero++ } }
Write-Host ("non-0xFF bytes: {0}   non-0x00 bytes: {1}" -f $nonFF, $nonZero)

if ($nonFF -lt 64 -and $nonZero -lt 64) {
    Write-Host "WARNING: dump looks blank. Wrong disk, or the chip is not in loader mode." -ForegroundColor Yellow
    exit 3
}

$zones = Get-JlConfigZones -Bytes $bytes
Write-Host ""
if ($zones) {
    Write-Host "=== JieLi BT config zone(s) found ===" -ForegroundColor Green
    $zones | Select-Object OffsetHex, Name, Pin, Plausible | Format-Table -AutoSize | Out-String -Width 120 | Write-Host
    Write-Host "Next: make-bt-cfg.ps1 / patch-name.ps1 to build a patched image."
} else {
    Write-Host "No 89 6C 4F 00 zone found in this dump." -ForegroundColor Yellow
    Write-Host "Try a bigger -Size, or check that the whole flash was read."
}

Write-Host ""
Write-Host "KEEP THIS FILE. It is the only way back if a write goes wrong." -ForegroundColor Cyan
