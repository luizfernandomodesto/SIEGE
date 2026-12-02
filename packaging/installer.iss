; Instalador do R6 Rounds (Inno Setup 6.3+). Compile a partir da pasta packaging:
;   ISCC.exe /DAppVersion=0.3.0 installer.iss
; Instala por usuário (sem pedir administrador), em %LOCALAPPDATA%\Programs\R6 Rounds,
; o que também permite ao yt-dlp embutido se atualizar sozinho.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E3E1B9A-7C1D-4B7E-9F0A-2A51B6A0C001}
AppName=R6 Rounds
AppVersion={#AppVersion}
AppVerName=R6 Rounds {#AppVersion}
AppPublisher=R6 Rounds
DefaultDirName={localappdata}\Programs\R6 Rounds
DefaultGroupName=R6 Rounds
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
OutputDir=..\build\installer
OutputBaseFilename=R6Rounds-Setup-{#AppVersion}
SetupIconFile=..\r6rounds\assets\r6rounds.ico
UninstallDisplayIcon={app}\R6Rounds.exe
UninstallDisplayName=R6 Rounds
Compression=lzma2/max
SolidCompression=yes
; Comprime em 4 partes ao mesmo tempo (bem mais rápido para gerar o instalador).
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Atualização: remove os arquivos da versão anterior antes de copiar os novos.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\R6Rounds\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\R6 Rounds"; Filename: "{app}\R6Rounds.exe"
; Atalho da área de trabalho: só é criado se ainda não existir, e nunca na atualização
; automática. Recriar o atalho faz o Windows tratá-lo como ícone novo e jogá-lo para o
; canto esquerdo da área de trabalho, fora do lugar onde a pessoa o deixou.
Name: "{autodesktop}\R6 Rounds"; Filename: "{app}\R6Rounds.exe"; Tasks: desktopicon; Check: CreateDesktopIcon

[Run]
Filename: "{app}\R6Rounds.exe"; Description: "{cm:LaunchProgram,R6 Rounds}"; Flags: nowait postinstall skipifsilent
; Atualização automática (o programa roda o instalador com /SILENT /atualizacao=1): reabre no fim.
Filename: "{app}\R6Rounds.exe"; Flags: nowait; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:atualizacao|0}') = '1';
end;

function CreateDesktopIcon: Boolean;
begin
  Result := (not IsUpdate) and (not FileExists(ExpandConstant('{autodesktop}\R6 Rounds.lnk')));
end;

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; vídeos baixados (cache) e configurações; os resultados em Documentos ficam
Type: filesandordirs; Name: "{localappdata}\R6 Rounds"
Type: filesandordirs; Name: "{userappdata}\R6 Rounds"
Type: filesandordirs; Name: "{%TEMP}\r6rounds-update"
