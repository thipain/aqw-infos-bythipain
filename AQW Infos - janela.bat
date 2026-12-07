@echo off
rem Abre o AQW Infos numa janela própria (o mesmo que o .exe), direto do código.
rem Os dados ficam em Documentos\AQW Infos, como no .exe.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  call "%~dp0instalar.bat" --quiet
  if errorlevel 1 exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" run_desktop.py
