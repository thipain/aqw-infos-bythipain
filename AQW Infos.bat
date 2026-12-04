@echo off
rem Abre o AQW Infos no navegador (modo desenvolvimento).
cd /d "%~dp0"
".venv\Scripts\python.exe" -m aqw_sniffer.app --debug
pause
