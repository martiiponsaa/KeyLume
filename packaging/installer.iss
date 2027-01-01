; Instalador por usuario, sin permisos de administrador.
; Se compila desde tools/build.ps1, que pasa la versión: ISCC /DAppVersion=x.y.z

#ifndef AppVersion
  #error Falta la version: usa tools/build.ps1
#endif

[Setup]
AppId={{7B0C0C0E-5D0B-4D0C-9C55-3E1B8B6B6C11}
AppName=KeyLume
AppVersion={#AppVersion}
AppPublisher=KeyLume
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\KeyLume
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=KeyLume-Setup-{#AppVersion}
SetupIconFile=..\src\keylume\assets\keylume.ico
UninstallDisplayIcon={app}\KeyLume.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
; Mismo nombre que MUTEX_NAME en src/keylume/platform/instance.py
AppMutex=KeyLumeSingleInstance

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "autostart"; Description: "Iniciar KeyLume con Windows"

[InstallDelete]
; Restos de la versión anterior al actualizar
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\cli"

[Files]
Source: "..\dist\KeyLume\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
Source: "..\dist\keylume-cli\*"; DestDir: "{app}\cli"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\KeyLume"; Filename: "{app}\KeyLume.exe"
Name: "{autoprograms}\KeyLume - Calibrar teclado"; Filename: "{app}\KeyLume.exe"; Parameters: "--calibrate"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "KeyLume"; ValueData: """{app}\KeyLume.exe"" --background"; Tasks: autostart

[Run]
Filename: "{app}\KeyLume.exe"; Description: "Abrir KeyLume"; Flags: nowait postinstall skipifsilent

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';

function CliDir(): String;
begin
  Result := ExpandConstant('{app}\cli');
end;

function UserPath(): String;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Result) then
    Result := '';
end;

procedure AddToPath();
var
  Path: String;
begin
  Path := UserPath();
  if Pos(';' + Lowercase(CliDir()) + ';', ';' + Lowercase(Path) + ';') > 0 then
    exit;
  if (Path <> '') and (Path[Length(Path)] <> ';') then
    Path := Path + ';';
  RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Path + CliDir());
end;

procedure RemoveFromPath();
var
  Path: String;
  Position: Integer;
begin
  Path := UserPath();
  Position := Pos(';' + Lowercase(CliDir()) + ';', ';' + Lowercase(Path) + ';');
  if Position = 0 then
    exit;
  if Position > 1 then
    Delete(Path, Position - 1, Length(CliDir()) + 1)
  else
    Delete(Path, 1, Length(CliDir()) + 1);
  RegWriteExpandStringValue(HKCU, 'Environment', 'Path', Path);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    AddToPath();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  RemoveFromPath();
  // También se puede activar desde la bandeja, así que se borra siempre.
  RegDeleteValue(HKCU, RunKey, 'KeyLume');
  DelTree(ExpandConstant('{localappdata}\KeyLume'), True, True, True);
  if SuppressibleMsgBox('¿Quieres conservar la configuración y la calibración de KeyLume?',
    mbConfirmation, MB_YESNO, IDYES) = IDNO then
    DelTree(ExpandConstant('{userappdata}\KeyLume'), True, True, True);
end;
