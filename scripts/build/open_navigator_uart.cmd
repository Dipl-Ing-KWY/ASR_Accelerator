@echo off
setlocal
set "PUTTY_EXE=%~dp0..\..\build\host\putty-0.85\putty.exe"
if not exist "%PUTTY_EXE%" (
    echo PuTTY 0.85 was not found at "%PUTTY_EXE%".
    pause
    exit /b 1
)

start "" "%PUTTY_EXE%" -serial COM3 -sercfg 115200,8,n,1,N
