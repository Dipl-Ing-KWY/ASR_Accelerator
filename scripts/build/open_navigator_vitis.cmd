@echo off
setlocal
set "VITIS_LAUNCHER=D:\vivado\2025.2\Vitis\bin\vitis.bat"
for %%I in ("%~dp0..\..\build\vitis\navigator") do set "VITIS_WORKSPACE=%%~fI"

if not exist "%VITIS_LAUNCHER%" (
    echo Vitis 2025.2 was not found at "%VITIS_LAUNCHER%".
    pause
    exit /b 1
)
if not exist "%VITIS_WORKSPACE%\navigator_linux\vitis-comp.json" (
    echo Navigator Vitis workspace was not found at "%VITIS_WORKSPACE%".
    pause
    exit /b 1
)

call "%VITIS_LAUNCHER%" -w "%VITIS_WORKSPACE%"
