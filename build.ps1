# Gera dist\AQW Infos\AQW Infos.exe em modo pasta (abre bem mais rápido que o .exe único, que se
# descompacta inteiro a cada abertura). Não pede administrador; o Npcap precisa estar sem a restrição a admins.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
# PC novo (clonado do GitHub): cria o .venv e instala as dependências antes.
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & cmd /c "instalar.bat --quiet"
    if ($LASTEXITCODE -ne 0) { throw "Não consegui preparar o .venv (rode instalar.bat para ver o erro)." }
}
& .\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q pyinstaller
# Pacote da wiki (tools\build_wiki_pack.py --pack): se existir, vai junto e o app já abre com as páginas.
$pack = @()
if (Test-Path "wiki-pack\wiki-pack.db.xz") { $pack = @("--add-data", "wiki-pack\wiki-pack.db.xz;wikipack") }
& .\.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onedir --windowed `
    --name "AQW Infos" `
    --icon "assets\aqw-infos.ico" `
    --add-data "aqw_sniffer\web;aqw_sniffer\web" `
    --add-data "skua;skua" `
    @pack `
    --collect-submodules scapy `
    --collect-submodules uvicorn `
    run_desktop.py
Write-Host "Pronto: $PSScriptRoot\dist\AQW Infos\AQW Infos.exe"
