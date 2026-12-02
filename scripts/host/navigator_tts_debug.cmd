@echo off
setlocal
set "PS_HOST=powershell.exe"
where pwsh.exe >nul 2>&1 && set "PS_HOST=pwsh.exe"
"%PS_HOST%" -NoLogo -NoProfile -File "%~dp0start_navigator_serial_lab.ps1" -Action Launch -VoiceTts
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" pause
exit /b %RESULT%
