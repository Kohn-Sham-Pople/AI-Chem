@echo off
setlocal
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0scripts\windows\Invoke-B4B319.ps1" -Action Wizard
if errorlevel 1 pause
