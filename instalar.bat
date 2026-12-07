@echo off
chcp 65001 >nul
rem Prepara o AQW Infos num PC novo (depois de baixar do GitHub):
rem cria o ambiente Python (.venv) e instala as dependências. Só precisa rodar uma vez.
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto deps

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

echo Criando o ambiente Python em .venv ...
%PY% -m venv .venv
if errorlevel 1 goto novenv

:deps
echo Instalando as dependências ...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto nodeps
echo.
echo Pronto. Abra "AQW Infos.bat" (no navegador) ou "AQW Infos - janela.bat" (janela própria).
echo Para capturar o jogo, instale também o Npcap: https://npcap.com
if /i not "%~1"=="--quiet" pause
exit /b 0

:nopython
echo.
echo Python 3 não encontrado neste PC.
echo Instale em https://www.python.org/downloads/ marcando "Add python.exe to PATH"
echo e rode este arquivo de novo.
pause
exit /b 1

:novenv
echo.
echo Não consegui criar a pasta .venv. Confira se o Python 3.10 ou mais novo está instalado.
pause
exit /b 1

:nodeps
echo.
echo Falha ao instalar as dependências. Confira a internet e rode este arquivo de novo.
pause
exit /b 1
