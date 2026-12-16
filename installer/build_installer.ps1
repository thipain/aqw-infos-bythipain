# Gera release\AQW-Infos-Setup-<versão>.exe (instalador completo: app + Python + dependências + Npcap).
# Uso:  powershell -File installer\build_installer.ps1 [-Version 1.0.0]
# Precisa do Inno Setup 6:  winget install JRSoftware.InnoSetup
param([string]$Version = "1.0.0")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue
    if ($cmd) { $iscc = $cmd.Source }
}
if (-not $iscc) { throw "Inno Setup 6 não encontrado. Instale com: winget install JRSoftware.InnoSetup" }

# get-pip.py vai dentro do instalador (assim a instalação não depende de mais um download).
New-Item -ItemType Directory -Force "redist" | Out-Null
if (-not (Test-Path "redist\get-pip.py")) {
    Write-Host "Baixando get-pip.py ..."
    Invoke-WebRequest "https://bootstrap.pypa.io/get-pip.py" -OutFile "redist\get-pip.py" -UseBasicParsing
}

& $iscc "/DAppVersion=$Version" "AQWInfos.iss"
if ($LASTEXITCODE -ne 0) { throw "O Inno Setup falhou (código $LASTEXITCODE)." }
Write-Host "Pronto: $(Resolve-Path ..\release)\AQW-Infos-Setup-$Version.exe"
