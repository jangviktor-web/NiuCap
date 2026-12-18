; NiuCap Windows installer - built by GitHub Actions with Inno Setup 6
; Docs: https://jrsoftware.org/isinfo.php
#define MyAppName "NiuCap"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "NiuCap"
#define MyAppExeName "NiuCap.exe"
#define MyAppDataDir "{userappdata}\NiuCap"

[Setup]
AppId={{A7C3E9D2-4F61-4B8A-9E2D-7C1B5F0A3D68}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
; lowest privileges: falls back to user dir when no admin rights, avoids UAC
PrivilegesRequired=lowest
OutputBaseFilename=NiuCap-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
SetupIconFile=docs\logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
; ponytail: built-in default language only, avoids missing .isl in CI builds
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcut"; GroupDescription: "Additional tasks:"
Name: "startupicon"; Description: "Start at login"; GroupDescription: "Additional tasks:"

[Files]
; PyInstaller onedir output, packed recursively
Source: "dist\NiuCap\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startupicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Run NiuCap now"; Flags: nowait postinstall skipifsilent

[Code]
var
  DataDirPage: TInputDirWizardPage;

procedure InitializeWizard;
begin
  { Extra page: data storage location, default %APPDATA%\NiuCap }
  DataDirPage := CreateInputDirPage(wpSelectDir,
    'Data Location', 'Database, watchlists and paper-trading data are stored here',
    'Data is kept after uninstall. Avoid OneDrive-synced folders to prevent SQLite locks.', False, '');
  DataDirPage.Add('Data folder:');
  DataDirPage.Values[0] := ExpandConstant('{#MyAppDataDir}');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigPath, DataDir: string;
begin
  if CurStep = ssPostInstall then
  begin
    { Write chosen data dir to config.json; launcher reads it as TICK_DATA_DIR }
    DataDir := DataDirPage.Values[0];
    ConfigPath := AddBackslash(ExpandConstant('{app}')) + 'config.json';
    if not ForceDirectories(DataDir) then
      MsgBox('Cannot create data folder: ' + DataDir, mbError, MB_OK);
    SaveStringToFile(ConfigPath,
      '{' + #13#10 + '  "data_dir": "' + DataDir + '"' + #13#10 + '}', False);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ConfigPath: string;
begin
  { Keep data by default: accounts, watchlists, trades, reviews are irreplaceable }
  if CurUninstallStep = usDone then
  begin
    ConfigPath := AddBackslash(ExpandConstant('{app}')) + 'config.json';
    if FileExists(ConfigPath) then
      DeleteFile(ConfigPath);
  end;
end;
