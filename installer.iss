; NiuCap Windows 安装器 —— 由 GitHub Actions 用 Inno Setup 编译
; 文档: https://jrsoftware.org/isinfo.php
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
; 无管理员权限时自动落到用户目录，避免 UAC 阻断
PrivilegesRequired=lowest
OutputBaseFilename=NiuCap-Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
; 数据目录在用户区，安装本身不需要写 Program Files
UninstallDisplayIcon={app}\{#MyAppExeName}

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"
Name: "startupicon"; Description: "开机自动启动"; GroupDescription: "附加任务:"

[Files]
; PyInstaller onedir 产物整目录打进安装包
Source: "dist\NiuCap\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startupicon

[Run]
; 安装完可选立即启动
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 NiuCap"; Flags: nowait postinstall skipifsilent

[Code]
var
  DataDirPage: TInputDirWizardPage;

procedure InitializeWizard;
begin
  { 追加「数据存储位置」选择页，默认 %APPDATA%\NiuCap }
  DataDirPage := CreateInputDirPage(wpSelectDir,
    '选择数据存储位置', '数据库、自选股、虚拟盘等用户数据将保存在这里',
    '卸载后数据默认保留；请选择非 OneDrive 同步目录，避免 SQLite 被锁。', False, '');
  DataDirPage.Add('数据目录:');
  DataDirPage.Values[0] := ExpandConstant('{#MyAppDataDir}');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigPath, DataDir: string;
begin
  if CurStep = ssPostInstall then
  begin
    { 把用户选的数据目录写进 config.json，启动器读取后设 TICK_DATA_DIR }
    DataDir := DataDirPage.Values[0];
    ConfigPath := AddBackslash(ExpandConstant('{app}')) + 'config.json';
    if not ForceDirectories(DataDir) then
      MsgBox('无法创建数据目录：' + DataDir, mbError, MB_OK);
    SaveStringToFile(ConfigPath,
      '{' + #13#10 + '  "data_dir": "' + DataDir + '"' + #13#10 + '}', False);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir, ConfigPath: string;
begin
  { 卸载默认保留数据；用户勾选后删除。此处只处理显式确认的场景 }
  if CurUninstallStep = usDone then
  begin
    ConfigPath := AddBackslash(ExpandConstant('{app}')) + 'config.json';
    if FileExists(ConfigPath) then
      DeleteFile(ConfigPath);
    { 数据目录保留：内含账号/自选股/虚拟盘/复盘，删了不可恢复 }
  end;
end;
