@echo off
rem Abre o AQW Infos no navegador (modo desenvolvimento).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call "%~dp0instalar.bat" --quiet
  if errorlevel 1 exit /b 1
)
".venv\Scripts\python.exe" -m aqw_sniffer.app --debug
pause
