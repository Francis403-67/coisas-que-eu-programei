@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not defined LOCALAPPDATA goto failed

set "install_root=%LOCALAPPDATA%\OPENpersona.ia\program"
set "app=%install_root%\openpersona-ia"
if exist "%app%\iniciar-windows.cmd" goto launch
if exist "%app%" (
    echo The installation folder is incomplete: "%app%"
    goto failed
)

py -3.12 -c "import struct,sys; sys.exit(struct.calcsize('P') != 8)" >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.12 x64 with the py launcher and run this file again.
    goto failed
)

if not exist "%install_root%\" mkdir "%install_root%" || goto failed
set "download=%install_root%\openpersona-setup-%RANDOM%-%RANDOM%"
mkdir "%download%" || goto failed
echo Downloading OPENpersona.ia from GitHub...
curl.exe --fail --silent --show-error --location --retry 2 --max-time 180 --output "%download%\project.zip" "https://github.com/Francis403-67/coisas-que-eu-programei/archive/refs/heads/main.zip"
if errorlevel 1 goto cleanup_failed
tar.exe -xf "%download%\project.zip" -C "%download%"
if errorlevel 1 goto cleanup_failed

set "source=%download%\coisas-que-eu-programei-main\openpersona-ia"
if not exist "%source%\iniciar-windows.cmd" goto cleanup_failed
move "%source%" "%app%" >nul || goto cleanup_failed
rd /s /q "%download%"

:launch
call "%app%\iniciar-windows.cmd" %*
exit /b %errorlevel%

:cleanup_failed
rd /s /q "%download%"

:failed
echo OPENpersona.ia setup could not finish. Check the messages above.
pause
exit /b 1
