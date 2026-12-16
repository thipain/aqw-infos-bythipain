; Instalador do AQW Infos (Inno Setup 6.1 ou mais novo).
; Gere com: powershell -File installer\build_installer.ps1
;
; O que ele faz:
;   1. Copia o app (código, páginas, ícone, script do Skua e o pacote da wiki) para Arquivos de Programas.
;   2. Baixa o Python embutido (só para o app, em <pasta do app>\python; não mexe no Python do PC).
;   3. Instala o pip e as dependências travadas em requirements-lock.txt.
;   4. Baixa e abre o instalador do Npcap, já com "WinPcap API-compatible" ligado e sem a restrição a
;      administradores (assim o app não precisa de administrador). Pula se o Npcap já estiver instalado.
; Os dados do usuário continuam em Documentos\AQW Infos e não são apagados na desinstalação.

#define AppName "AQW Infos"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

; Python embutido (versão testada com as dependências de requirements-lock.txt).
#define PyVer "3.11.9"
#define PyZip "python-" + PyVer + "-embed-amd64.zip"
#define PyUrl "https://www.python.org/ftp/python/" + PyVer + "/" + PyZip
#define PySha256 "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"
#define PyPth "python311._pth"

; Npcap (edição gratuita: o instalador abre a tela dele, com as opções já marcadas).
#define NpcapVer "1.90"
#define NpcapExe "npcap-" + NpcapVer + ".exe"
#define NpcapUrl "https://npcap.com/dist/" + NpcapExe
#define NpcapSha256 "682b57e1c05ef375931975c9d6ded40888f4bfdf9f4b11571e654f962f1199b6"

[Setup]
AppId={{E0E5F9D6-BBDB-4EB3-B0D5-DF6F09543AF1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; O Npcap é um driver e precisa de administrador para instalar.
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\release
OutputBaseFilename=AQW-Infos-Setup-{#AppVersion}
SetupIconFile=..\assets\aqw-infos.ico
UninstallDisplayIcon={app}\assets\aqw-infos.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "npcap"; Description: "Baixar e instalar o Npcap {#NpcapVer} (necessário para capturar o jogo)"; GroupDescription: "Componentes:"; Check: not NpcapInstalled

[Files]
Source: "..\aqw_sniffer\*"; DestDir: "{app}\aqw_sniffer"; Excludes: "__pycache__,*.pyc"; Flags: ignoreversion recursesubdirs
Source: "..\skua\*"; DestDir: "{app}\skua"; Flags: ignoreversion
Source: "..\assets\aqw-infos.ico"; DestDir: "{app}\assets"; Flags: ignoreversion
#if FileExists(AddBackslash(SourcePath) + "..\wiki-pack\wiki-pack.db.xz")
Source: "..\wiki-pack\wiki-pack.db.xz"; DestDir: "{app}\wiki-pack"; Flags: ignoreversion
#endif
Source: "..\run_desktop.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "requirements-lock.txt"; DestDir: "{app}"; Flags: ignoreversion
; get-pip.py vai dentro do instalador (build_installer.ps1 baixa na hora de gerar).
Source: "redist\get-pip.py"; DestDir: "{tmp}"; Flags: deleteafterinstall

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s ""{app}\run_desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\aqw-infos.ico"; AppUserModelID: "aqwinfos.app"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-s ""{app}\run_desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\aqw-infos.ico"; AppUserModelID: "aqwinfos.app"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-s ""{app}\run_desktop.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\aqw_sniffer"
Type: files; Name: "{app}\instalacao.log"
Type: dirifempty; Name: "{app}"

[Code]
var
  DownloadPage: TDownloadWizardPage;

function NpcapInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{sys}\Npcap\wpcap.dll'))
    or RegKeyExists(HKLM32, 'SOFTWARE\Npcap')
    or RegKeyExists(HKLM64, 'SOFTWARE\Npcap');
end;

function PythonDir: String;
begin
  Result := ExpandConstant('{app}\python');
end;

function LogFile: String;
begin
  Result := ExpandConstant('{app}\instalacao.log');
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing), 'Baixando o Python e o Npcap...', nil);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID <> wpReady then
    Exit;
  DownloadPage.Clear;
  DownloadPage.Add('{#PyUrl}', '{#PyZip}', '{#PySha256}');
  if WizardIsTaskSelected('npcap') then
    DownloadPage.Add('{#NpcapUrl}', '{#NpcapExe}', '{#NpcapSha256}');
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
    except
      if not DownloadPage.AbortedByUser then
        SuppressibleMsgBox('Não consegui baixar os arquivos necessários. Confira a internet e tente de novo.'#13#10#13#10 +
          AddPeriod(GetExceptionMessage), mbCriticalError, MB_OK, IDOK);
      Result := False;
    end;
  finally
    DownloadPage.Hide;
  end;
end;

{ True se algum python.exe/pythonw.exe da pasta do app estiver rodando (o AQW Infos aberto). }
function AppRunning: Boolean;
var
  Locator, Service, Procs, Proc: Variant;
  Dir, Path: String;
  I: Integer;
begin
  Result := False;
  Dir := Lowercase(AddBackslash(PythonDir));
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Procs := Service.ExecQuery('SELECT ExecutablePath FROM Win32_Process WHERE Name = ''pythonw.exe'' OR Name = ''python.exe''');
    for I := 0 to Procs.Count - 1 do
    begin
      Proc := Procs.ItemIndex(I);
      if not VarIsNull(Proc.ExecutablePath) then
      begin
        Path := Proc.ExecutablePath;
        Path := Lowercase(Path);
        if Copy(Path, 1, Length(Dir)) = Dir then
        begin
          Result := True;
          Exit;
        end;
      end;
    end;
  except
    Log('Não consegui listar os processos: ' + GetExceptionMessage);
  end;
end;

{ Pede para fechar o app enquanto ele estiver aberto. False se a pessoa cancelar. }
function WaitAppClosed: Boolean;
begin
  Result := True;
  while AppRunning do
    if SuppressibleMsgBox('O AQW Infos está aberto. Feche o aplicativo e clique em Repetir.',
        mbError, MB_RETRYCANCEL, IDCANCEL) = IDCANCEL then
    begin
      Result := False;
      Exit;
    end;
end;

{ Reinstalação/atualização: começa de um Python limpo. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not WaitAppClosed then
    Result := 'Feche o AQW Infos e rode o instalador de novo.'
  else if DirExists(PythonDir) and not DelTree(PythonDir, True, True, True) then
    Result := 'Não consegui apagar a pasta antiga do Python (' + PythonDir + '). Feche o AQW Infos e tente de novo.';
end;

function InitializeUninstall: Boolean;
begin
  Result := WaitAppClosed;
end;

procedure SetStatus(const Text: String);
begin
  WizardForm.StatusLabel.Caption := Text;
  WizardForm.FilenameLabel.Caption := '';
  Log(Text);
end;

{ Roda um comando escondido, mandando a saída para instalacao.log. }
function RunLogged(const Exe, Params: String): Boolean;
var
  Code: Integer;
  Cmd: String;
begin
  Cmd := '/c ""' + Exe + '" ' + Params + ' >> "' + LogFile + '" 2>&1"';
  Log('Executando: ' + Exe + ' ' + Params);
  Result := Exec(ExpandConstant('{cmd}'), Cmd, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  if not Result then
    Log(Format('Falhou (código %d)', [Code]));
end;

function SetupPython: Boolean;
var
  Py, Zip: String;
begin
  Result := False;
  Py := PythonDir + '\python.exe';
  Zip := ExpandConstant('{tmp}\{#PyZip}');

  SetStatus('Descompactando o Python {#PyVer}...');
  if not RunLogged('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath ''' +
      Zip + ''' -DestinationPath ''' + PythonDir + ''' -Force"') or not FileExists(Py) then
    Exit;

  { Liga o site-packages e põe a pasta do app no caminho de importação. }
  if not SaveStringToFile(PythonDir + '\{#PyPth}',
      'python311.zip'#13#10'.'#13#10'Lib\site-packages'#13#10'..'#13#10'import site'#13#10, False) then
    Exit;

  { -s: ignora pacotes do Python do usuário (AppData\Roaming\Python), para a instalação ficar isolada. }
  SetStatus('Instalando o pip...');
  if not RunLogged(Py, '-s "' + ExpandConstant('{tmp}\get-pip.py') + '" --no-warn-script-location --disable-pip-version-check') then
    Exit;

  SetStatus('Baixando e instalando as dependências (scapy, fastapi, pywebview...). Pode levar alguns minutos.');
  if not RunLogged(Py, '-s -m pip install --no-warn-script-location --disable-pip-version-check --no-cache-dir -r "' +
      ExpandConstant('{app}\requirements-lock.txt') + '"') then
    Exit;

  SetStatus('Preparando o aplicativo...');
  RunLogged(Py, '-s -m compileall -q "' + ExpandConstant('{app}\aqw_sniffer') + '"');

  SetStatus('Conferindo a instalação...');
  Result := RunLogged(Py, '-s -c "import scapy.all, psutil, fastapi, uvicorn, webview, aqw_sniffer.desktop"');
end;

procedure SetupNpcap;
var
  Code: Integer;
begin
  if not WizardIsTaskSelected('npcap') or NpcapInstalled then
    Exit;
  SetStatus('Instalando o Npcap... siga a janela do instalador dele.');
  { As opções já vêm marcadas; na edição gratuita do Npcap é preciso clicar em Instalar. }
  if not Exec(ExpandConstant('{tmp}\{#NpcapExe}'), '/winpcap_mode=yes /admin_only=no /loopback_support=yes',
      '', SW_SHOW, ewWaitUntilTerminated, Code) or not NpcapInstalled then
    SuppressibleMsgBox('O Npcap não foi instalado. Sem ele o AQW Infos abre, mas não captura o jogo.'#13#10#13#10 +
      'Instale depois em https://npcap.com deixando DESMARCADO "Restrict Npcap driver''s access to Administrators only".',
      mbInformation, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep <> ssPostInstall then
    Exit;
  WizardForm.ProgressGauge.Style := npbstMarquee;
  try
    if not SetupPython then
      SuppressibleMsgBox('Não consegui preparar o Python do AQW Infos.'#13#10#13#10 +
        'Confira a internet e rode o instalador de novo. Detalhes em:'#13#10 + LogFile, mbCriticalError, MB_OK, IDOK);
    SetupNpcap;
  finally
    WizardForm.ProgressGauge.Style := npbstNormal;
  end;
end;
