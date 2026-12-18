@echo off
chcp 65001 >nul
setlocal EnableExtensions

rem RENAME.bat - rename the JieLi speaker once it is visible as a loader disk.
rem Double-click, type the new name, confirm. Elevates itself via UAC.

set "NAME=%~1"
if "%NAME%"=="" set /p "NAME=New Bluetooth name (ASCII, up to 32 chars): "
if "%NAME%"=="" (
  echo No name given. Aborting.
  pause
  exit /b 1
)

set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\..\tools\elevate-run.ps1" -Name "%NAME%"
endlocal
