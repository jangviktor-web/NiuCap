; NiuCap Windows installer - built by GitHub Actions with Inno Setup 6
; Docs: https://jrsoftware.org/isinfo.php
; 版本由 CI 注入：iscc /DMyAppVersion=x.y.z desktop\windows\installer.iss
#ifndef MyAppVersion
  #define MyAppVersion "0.0.0-dev"
#endif
#ifndef MyFileVersion
  #define MyFileVersion "0.0.0-dev"
#endif
#define MyAppName "NiuCap"
#define MyAppPublisher "NiuCap"
#define MyAppExeName "NiuCap.exe"
#define MyAppDataDir "{userappdata}\NiuCap"
#define MyAppConfigDir "{userappdata}\NiuCap"
#define WebView2BootstrapperUrl "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
#define WebView2ManualUrl "https://developer.microsoft.com/microsoft-edge/webview2/"

[Setup]
AppId={{A7C3E9D2-4F61-4B8A-9E2D-7C1B5F0A3D68}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
; lowest privileges: falls back to user dir when no admin rights, avoids UAC
PrivilegesRequired=lowest
OutputBaseFilename=NiuCap-Setup-{#MyFileVersion}
; 脚本位于 desktop\windows，输出仍落仓库根 Output\，与 CI 收集路径一致
OutputDir=..\..\Output
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
SetupIconFile=logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
; 安装前提示页：数据说明 + eltdx Research-Only 许可提示
InfoBeforeFile=DESKTOP-NOTICE.txt
; 升级时自动关闭正在运行的旧版（Restart Manager），避免文件被占用覆盖失败
CloseApplications=yes
; 与 desktop_entry.py 的 CreateMutexW("NiuCap.SingleInstance.Mutex") 对应
AppMutex=NiuCap.SingleInstance.Mutex

[Languages]
; 简体中文语言文件随仓库提交（desktop\windows\ChineseSimplified.isl）；缺失时回落英文，构建不失败
#if FileExists(AddBackslash(SourcePath) + "ChineseSimplified.isl")
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "chinesesimplified"; MessagesFile: "ChineseSimplified.isl"
#else
Name: "english"; MessagesFile: "compiler:Default.isl"
#endif

[CustomMessages]
english.AdditionalTasks=Additional tasks:
english.TaskDesktopIcon=Create a desktop shortcut
english.TaskStartup=Start NiuCap at login
english.RunNow=Run NiuCap now
english.DataLocationTitle=Data Location
english.DataLocationDesc=Choose where NiuCap stores its data (database, watchlists, paper trades, reviews)
english.DataLocationSubDesc=Data is kept after uninstall by default. Avoid OneDrive-synced folders to prevent SQLite locking.
english.DataFolderLabel=Data folder:
english.WebView2Missing=Microsoft Edge WebView2 Runtime is required but could not be installed automatically. Please install it manually from:
english.WebView2Abort=Microsoft Edge WebView2 Runtime is required; setup aborted.
english.UninstallDeleteData=Also delete the NiuCap data folder? Choose No to keep watchlists, paper trades, reviews and account data (default: keep).
chinesesimplified.AdditionalTasks=附加任务：
chinesesimplified.TaskDesktopIcon=创建桌面快捷方式
chinesesimplified.TaskStartup=开机自动启动
chinesesimplified.RunNow=立即运行 NiuCap
chinesesimplified.DataLocationTitle=选择数据存储位置
chinesesimplified.DataLocationDesc=数据库、自选股、虚拟盘、复盘等用户数据将保存在这里
chinesesimplified.DataLocationSubDesc=卸载后数据默认保留；请选择非 OneDrive 同步目录，避免 SQLite 被锁。
chinesesimplified.DataFolderLabel=数据目录：
chinesesimplified.WebView2Missing=需要 Microsoft Edge WebView2 Runtime，但自动安装未成功。请从以下地址手动安装后重新运行安装程序：
chinesesimplified.WebView2Abort=未安装 Microsoft Edge WebView2 Runtime，安装已中止。
chinesesimplified.UninstallDeleteData=是否同时删除 NiuCap 数据目录？选择“否”将保留自选股、虚拟盘、复盘与账号数据（默认保留）。

[Tasks]
Name: "desktopicon"; Description: "{cm:TaskDesktopIcon}"; GroupDescription: "{cm:AdditionalTasks}"
Name: "startupicon"; Description: "{cm:TaskStartup}"; GroupDescription: "{cm:AdditionalTasks}"

[Files]
; PyInstaller onedir output, packed recursively
Source: "..\..\dist\NiuCap\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; 显式指定快捷方式图标来源为 exe（与 exe 内嵌 README logo 图标一致）
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{userstartup}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: startupicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:RunNow}"; Flags: nowait postinstall skipifsilent
; 升级覆盖同路径 exe 后，Windows 图标缓存可能仍显示旧图标；触发一次图标缓存刷新
Filename: "{sys}\ie4uinit.exe"; Parameters: "-show"; Flags: runhidden skipifdoesntexist nowait

[Code]
var
  DataDirPage: TInputDirWizardPage;
  UninstallDataDir: String;
  RemoveDataOnUninstall: Boolean;

procedure InitializeWizard;
begin
  { Extra page: data storage location, default %APPDATA%\NiuCap }
  DataDirPage := CreateInputDirPage(wpSelectDir,
    CustomMessage('DataLocationTitle'),
    CustomMessage('DataLocationDesc'),
    CustomMessage('DataLocationSubDesc'), False, '');
  DataDirPage.Add(CustomMessage('DataFolderLabel'));
  DataDirPage.Values[0] := ExpandConstant('{#MyAppDataDir}');
end;

function EscapeJson(const S: String): String;
var
  Tmp: String;
begin
  { 反斜杠转义为 \\，让 Windows 路径成为合法 JSON 字符串（StringChangeEx 就地修改） }
  Tmp := S;
  StringChangeEx(Tmp, '\', '\\', True);
  Result := Tmp;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ConfigDir, ConfigPath, DataDir, Escaped: String;
  Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then
  begin
    DataDir := DataDirPage.Values[0];
    ConfigDir := ExpandConstant('{#MyAppConfigDir}');
    ForceDirectories(ConfigDir);
    { 写配置到用户目录，不写安装目录（lowest 权限下安装目录可能不可写） }
    ConfigPath := AddBackslash(ConfigDir) + 'config.json';
    if not ForceDirectories(DataDir) then
      MsgBox('Cannot create data folder: ' + DataDir, mbError, MB_OK);
    Escaped := EscapeJson(DataDir);
    SetArrayLength(Lines, 3);
    Lines[0] := '{';
    Lines[1] := '  "data_dir": "' + Escaped + '"';
    Lines[2] := '}';
    { UTF-8（带 BOM）写 JSON，避免中文路径在 ANSI 编码下损坏 }
    SaveStringsToUTF8File(ConfigPath, Lines, False);
    { 卸载时从注册表读数据目录（纯路径，不解析 JSON） }
    RegWriteStringValue(HKCU, 'Software\NiuCap', 'DataDir', DataDir);
  end;
end;

function IsWebView2Installed(): Boolean;
var
  pv: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM,
      'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', pv)
      and (pv <> '') and (pv <> '0.0.0.0') then
    Result := True
  else if RegQueryStringValue(HKCU,
      'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', pv)
      and (pv <> '') and (pv <> '0.0.0.0') then
    Result := True
  else if RegQueryStringValue(HKLM,
      'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', pv)
      and (pv <> '') and (pv <> '0.0.0.0') then
    Result := True;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tmp, ManualUrl: String;
  Code: Integer;
  Ok: Boolean;
begin
  Result := '';
  if IsWebView2Installed() then
    Exit;

  ManualUrl := '{#WebView2ManualUrl}';
  Tmp := ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe');
  if not FileExists(Tmp) then
  begin
    Code := -1;
    Ok := Exec('curl.exe',
      '-fsSL --retry 2 --max-time 120 -o "' + Tmp + '" "' + '{#WebView2BootstrapperUrl}' + '"',
      '', SW_HIDE, ewWaitUntilTerminated, Code);
    if (not Ok) or (Code <> 0) then
    begin
      Code := -1;
      Ok := Exec('powershell.exe',
        '-NoProfile -ExecutionPolicy Bypass -Command "try { Invoke-WebRequest -UseBasicParsing -Uri ''{#WebView2BootstrapperUrl}'' -OutFile ''' + Tmp + ''' } catch { exit 1 }"',
        '', SW_HIDE, ewWaitUntilTerminated, Code);
    end;
  end;

  if not FileExists(Tmp) then
  begin
    MsgBox(CustomMessage('WebView2Missing') + #13#10#13#10 + ManualUrl, mbError, MB_OK);
    Result := CustomMessage('WebView2Abort');
    Exit;
  end;

  Exec(Tmp, '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if not IsWebView2Installed() then
  begin
    MsgBox(CustomMessage('WebView2Missing') + #13#10#13#10 + ManualUrl, mbError, MB_OK);
    Result := CustomMessage('WebView2Abort');
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  RemoveDataOnUninstall := False;
  UninstallDataDir := '';
  if RegQueryStringValue(HKCU, 'Software\NiuCap', 'DataDir', UninstallDataDir) then
  begin
    UninstallDataDir := Trim(UninstallDataDir);
    if Length(UninstallDataDir) > 3 then
      RemoveDataOnUninstall := (MsgBox(CustomMessage('UninstallDeleteData') + #13#10#13#10 + UninstallDataDir,
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { 默认保留数据目录；仅在用户明确选择删除时递归删除 }
  if (CurUninstallStep = usPostUninstall) and RemoveDataOnUninstall and (Length(UninstallDataDir) > 3) then
    DelTree(UninstallDataDir, True, True, True);
end;
