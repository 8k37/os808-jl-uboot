<#
  elevate-run.ps1 - self-elevate and start jl-rename.ps1 in interactive mode.

  Called by RENAME.bat; shows the UAC prompt, then opens a new elevated console.
#>
param(
    [Parameter(Mandatory=$true)][string]$Name,
    [string]$Pin = "0000"
)

$ErrorActionPreference = 'Stop'

if ($Name -notmatch '^[\x20-\x7E]{1,32}$') {
    Write-Host "Name must be 1..32 printable ASCII characters." -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 1
}

$script = Join-Path $PSScriptRoot 'jl-rename.ps1'
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'

$argList = @(
    '-NoProfile',
    '-ExecutionPolicy', 'Bypass',
    '-NoExit',
    '-File', ('"' + $script + '"'),
    '-Name', ('"' + $Name + '"'),
    '-Pin', $Pin,
    '-Interactive'
)

try {
    Start-Process -FilePath $ps -Verb RunAs -ArgumentList $argList | Out-Null
} catch {
    Write-Host ("Elevation failed or cancelled: " + $_.Exception.Message) -ForegroundColor Red
    Read-Host "Press Enter to close"
    exit 2
}
