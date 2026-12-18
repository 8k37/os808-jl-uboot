<#
  jl-disk-lib.ps1 - shared helpers: raw disk access + JieLi config parsing.

  Dot-source it from other scripts:
      . "$PSScriptRoot\jl-disk-lib.ps1"

  Why raw disk: in loader (uboot) mode the JieLi chip enumerates as a SCSI
  removable disk (the vendor tool itself opens "\\.\PHYSICALDRIVEn" and calls
  JL_ReadFromSCSI). So a full flash backup is a plain raw read - no vendor
  reader needed. Raw device access requires an elevated shell.
#>

$ErrorActionPreference = 'Stop'

if (-not ('JlRaw' -as [type])) {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

public static class JlRaw
{
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    public static extern SafeFileHandle CreateFileW(string name, uint access, uint share,
        IntPtr sa, uint disposition, uint flags, IntPtr template);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool ReadFile(SafeFileHandle h, byte[] buffer, uint count,
        out uint read, IntPtr overlapped);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool WriteFile(SafeFileHandle h, byte[] buffer, uint count,
        out uint written, IntPtr overlapped);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool SetFilePointerEx(SafeFileHandle h, long distance,
        out long newPosition, uint method);

    [DllImport("kernel32.dll", SetLastError = true)]
    public static extern bool FlushFileBuffers(SafeFileHandle h);
}
"@
}

function Test-JlElevated {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $pr = New-Object Security.Principal.WindowsPrincipal($id)
    return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-JlDiskPath {
    param([int]$Number)
    return "\\.\PhysicalDrive$Number"
}

function Open-JlDisk {
    param(
        [Parameter(Mandatory=$true)][string]$Path,
        [switch]$Write
    )
    # 0x80000000 / 0xC0000000 overflow PowerShell's int32, so spell them out
    $access = if ($Write) { [uint32]3221225472 } else { [uint32]2147483648 }   # GENERIC_READ|WRITE / GENERIC_READ
    $share  = [uint32]0x00000003                                              # share read+write
    $handle = [JlRaw]::CreateFileW($Path, $access, $share, [IntPtr]::Zero, 3, 0, [IntPtr]::Zero)
    if ($handle.IsInvalid) {
        $code = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
        $msg  = (New-Object ComponentModel.Win32Exception($code)).Message
        throw ("cannot open {0}: {1} (win32 {2}). Run PowerShell as Administrator." -f $Path, $msg, $code)
    }
    return $handle
}

function Read-JlDiskRange {
    param(
        [Parameter(Mandatory=$true)]$Handle,
        [Parameter(Mandatory=$true)][long]$Offset,
        [Parameter(Mandatory=$true)][int]$Count
    )
    $newPos = 0L
    if (-not [JlRaw]::SetFilePointerEx($Handle, $Offset, [ref]$newPos, 0)) {
        throw ("seek to {0} failed (win32 {1})" -f $Offset, [Runtime.InteropServices.Marshal]::GetLastWin32Error())
    }
    $buf = New-Object byte[] $Count
    $read = [uint32]0
    if (-not [JlRaw]::ReadFile($Handle, $buf, [uint32]$Count, [ref]$read, [IntPtr]::Zero)) {
        throw ("read {0} bytes at {1} failed (win32 {2})" -f $Count, $Offset, [Runtime.InteropServices.Marshal]::GetLastWin32Error())
    }
    if ($read -ne $Count) {
        $trimmed = New-Object byte[] $read
        [Array]::Copy($buf, $trimmed, $read)
        return $trimmed
    }
    return $buf
}

function Write-JlDiskRange {
    param(
        [Parameter(Mandatory=$true)]$Handle,
        [Parameter(Mandatory=$true)][long]$Offset,
        [Parameter(Mandatory=$true)][byte[]]$Data
    )
    $newPos = 0L
    if (-not [JlRaw]::SetFilePointerEx($Handle, $Offset, [ref]$newPos, 0)) {
        throw ("seek to {0} failed (win32 {1})" -f $Offset, [Runtime.InteropServices.Marshal]::GetLastWin32Error())
    }
    $written = [uint32]0
    if (-not [JlRaw]::WriteFile($Handle, $Data, [uint32]$Data.Length, [ref]$written, [IntPtr]::Zero)) {
        throw ("write {0} bytes at {1} failed (win32 {2})" -f $Data.Length, $Offset, [Runtime.InteropServices.Marshal]::GetLastWin32Error())
    }
    if ($written -ne $Data.Length) {
        throw ("short write: {0} of {1} bytes at {2}" -f $written, $Data.Length, $Offset)
    }
    [void][JlRaw]::FlushFileBuffers($Handle)
}

function Get-JlDiskCandidates {
    <#
      Returns physical disks that look like a JieLi loader device:
      small (<= 64 MB) and/or USB bus, and not the system disk.
    #>
    $sys = $null
    try { $sys = (Get-Disk | Where-Object { $_.IsSystem -or $_.IsBoot } | Select-Object -First 1).Number } catch {}

    Get-Disk | ForEach-Object {
        $sizeMb = [math]::Round($_.Size / 1MB, 2)
        $reasons = @()
        if ($_.BusType -eq 'USB') { $reasons += 'USB bus' }
        if ($_.Size -le 64MB)     { $reasons += 'small (<=64MB)' }
        if ($_.Number -eq $sys)   { $reasons += 'SYSTEM DISK' }
        [PSCustomObject]@{
            Number      = $_.Number
            Path        = "\\.\PhysicalDrive$($_.Number)"
            Name        = $_.FriendlyName
            SizeMB      = $sizeMb
            BusType     = $_.BusType
            Partition   = $_.PartitionStyle
            IsSystem    = ($_.Number -eq $sys)
            Likely      = (($_.BusType -eq 'USB' -or $_.Size -le 64MB) -and $_.Number -ne $sys)
            Notes       = ($reasons -join ', ')
        }
    }
}

function Find-BytePattern {
    param(
        [Parameter(Mandatory=$true)][byte[]]$Haystack,
        [Parameter(Mandatory=$true)][byte[]]$Needle
    )
    $hits = New-Object System.Collections.Generic.List[int]
    if ($Needle.Length -eq 0 -or $Haystack.Length -lt $Needle.Length) { return $hits }
    $first = $Needle[0]
    $limit = $Haystack.Length - $Needle.Length
    for ($i = 0; $i -le $limit; $i++) {
        if ($Haystack[$i] -ne $first) { continue }
        $ok = $true
        for ($j = 1; $j -lt $Needle.Length; $j++) {
            if ($Haystack[$i + $j] -ne $Needle[$j]) { $ok = $false; break }
        }
        if ($ok) { $hits.Add($i) }
    }
    return $hits
}

function ConvertFrom-JlNameBytes {
    param([byte[]]$Bytes)
    $sb = New-Object System.Text.StringBuilder
    foreach ($b in $Bytes) {
        if ($b -eq 0x00) { break }
        if ($b -ge 32 -and $b -lt 127) { [void]$sb.Append([char]$b) } else { [void]$sb.Append('.') }
    }
    return $sb.ToString()
}

function Get-JlConfigZones {
    <#
      Finds JieLi BT config zones inside a dump.
      Layout (verified on the SDK reference file, 79 bytes used per zone):
        0x00  magic  89 6C 4F 00
        0x04  BT name, 32 bytes, zero padded
        0x24  PIN, 4 ASCII digits ("0000")
      A zone is accepted only if the name looks printable.
    #>
    param([Parameter(Mandatory=$true)][byte[]]$Bytes)

    $magic = [byte[]](0x89, 0x6C, 0x4F, 0x00)
    $zones = @()
    foreach ($off in (Find-BytePattern -Haystack $Bytes -Needle $magic)) {
        if ($off + 40 -gt $Bytes.Length) { continue }
        $nameBytes = $Bytes[($off + 4)..($off + 35)]
        $pinBytes  = $Bytes[($off + 36)..($off + 39)]
        $name = ConvertFrom-JlNameBytes $nameBytes
        $printable = 0
        foreach ($b in $nameBytes) { if ($b -eq 0) { break }; if ($b -ge 32 -and $b -lt 127) { $printable++ } else { $printable = -999; break } }
        $pin = -join ($pinBytes | ForEach-Object { [char]$_ })
        $pinOk = ($pin -match '^\d{4}$')
        if ($printable -lt 1 -and -not $pinOk) { continue }
        $zones += [PSCustomObject]@{
            Offset      = $off
            OffsetHex   = ('0x{0:X6}' -f $off)
            Name        = $name
            Pin         = $pin
            NameOffset  = $off + 4
            PinOffset   = $off + 36
            Plausible   = ($printable -ge 1)
        }
    }
    return $zones
}

function Format-JlSize {
    param([long]$Bytes)
    if ($Bytes -ge 1MB) { return ('{0:N1} MB' -f ($Bytes / 1MB)) }
    if ($Bytes -ge 1KB) { return ('{0:N1} KB' -f ($Bytes / 1KB)) }
    return ("$Bytes B")
}
