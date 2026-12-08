@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not defined LOCALAPPDATA goto failed

set "install_root=%LOCALAPPDATA%\OPENpersona.ia\program"
set "app=%install_root%\openpersona-ia"
if exist "%app%\.venv\openpersona-installed" if exist "%app%\iniciar-windows.cmd" goto open
set "OPENPERSONA_SETUP_MESSAGE=Instalar o OPENpersona.ia para esta conta? O instalador usa a internet e pode baixar Python, Ollama e o modelo Qwen 3.5 2B."
call :confirm || exit /b 0
if exist "%app%\iniciar-windows.cmd" goto prepare
if exist "%app%" (
    echo The installation folder is incomplete: "%app%"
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

:prepare
call :ensure_python || goto failed
call :ensure_ollama || goto failed
call "%app%\iniciar-windows.cmd" --setup-only || goto failed
set "OPENPERSONA_SETUP_MESSAGE=Instalacao concluida. Abrir o OPENpersona.ia agora?"
call :confirm || exit /b 0
goto run_app

:open
call :ensure_ollama || goto failed

:run_app
call "%app%\iniciar-windows.cmd" %*
exit /b %errorlevel%

:confirm
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "try { Add-Type -AssemblyName System.Windows.Forms -ErrorAction Stop; if ([System.Windows.Forms.MessageBox]::Show($env:OPENPERSONA_SETUP_MESSAGE, 'OPENpersona.ia', 'YesNo', 'Question') -eq 'Yes') { exit 0 }; exit 1 } catch { exit 2 }"
if errorlevel 2 (
    echo %OPENPERSONA_SETUP_MESSAGE%
    choice /C SN /N /M "[S/N] "
    if errorlevel 2 exit /b 1
    if errorlevel 1 exit /b 0
    exit /b 1
)
exit /b %errorlevel%

:ensure_python
if exist "%app%\.venv\Scripts\python.exe" exit /b 0
set "python=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if exist "%python%" goto python_ready
py -3.12-64 -c "import sys" >nul 2>&1
if not errorlevel 1 exit /b 0
echo Installing Python 3.12 x64...
call :install_package Python.Python.3.12 --architecture x64 || exit /b 1
if exist "%python%" goto python_ready
set "PATH=%LOCALAPPDATA%\Programs\Python\Launcher;%PATH%"
py -3.12-64 -V >nul 2>&1
if not errorlevel 1 exit /b 0
echo Python was not found. Close this window and run the launcher again.
exit /b 1

:python_ready
set "OPENPERSONA_PYTHON=%python%"
exit /b 0

:ensure_ollama
set "ollama=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
if not exist "%ollama%" (
    for /f "delims=" %%I in ('where.exe ollama.exe 2^>nul') do set "ollama=%%I"
)
if not exist "%ollama%" (
    echo Installing Ollama...
    call :install_package Ollama.Ollama || exit /b 1
)
if not exist "%ollama%" (
    echo Ollama was not found. Close this window and run the launcher again.
    exit /b 1
)
set "OLLAMA_HOST=127.0.0.1:11434"
curl.exe -fsS --max-time 2 http://127.0.0.1:11434/api/tags >nul 2>&1
if not errorlevel 1 goto model
echo Starting the local Ollama service...
start "Ollama local" /min "%ollama%" serve
for /l %%I in (1,1,30) do (
    curl.exe -fsS --max-time 2 http://127.0.0.1:11434/api/tags >nul 2>&1
    if not errorlevel 1 goto model
    "%SystemRoot%\System32\timeout.exe" /t 1 /nobreak >nul 2>&1
)
echo The local Ollama service did not start on port 11434.
exit /b 1

:model
"%ollama%" show qwen3.5:2b >nul 2>&1
if not errorlevel 1 exit /b 0
echo Downloading qwen3.5:2b. This may take a while...
"%ollama%" pull qwen3.5:2b
exit /b %errorlevel%

:install_package
where.exe winget.exe >nul 2>&1
if errorlevel 1 (
    echo Install Microsoft App Installer with WinGet, or install Python 3.12 x64 and Ollama manually.
    exit /b 1
)
winget.exe install --id %1 --exact --source winget %2 %3 --accept-source-agreements --accept-package-agreements
exit /b %errorlevel%

:cleanup_failed
rd /s /q "%download%"

:failed
echo OPENpersona.ia setup could not finish. Check the messages above.
pause
exit /b 1
