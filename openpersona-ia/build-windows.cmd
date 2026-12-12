@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    py -3.12 -m venv .venv || exit /b 1
)
".venv\Scripts\python.exe" -m pip install -e ".[build]" || exit /b 1
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onedir --windowed --name OPENpersona.ia --paths src --icon src\chat_local\assets\openpersona-ia.ico --collect-data chat_local packaging\launcher.py || exit /b 1
copy /y LICENSE "dist\OPENpersona.ia\LICENSE" >nul || exit /b 1
echo dist\OPENpersona.ia\OPENpersona.ia.exe
