; Privacy Guard 安装脚本（Inno Setup 6）
; 编译：build_installer.bat，或  ISCC.exe installer\privacy_guard.iss
; 依赖：先运行 build_exe.bat 生成 dist\PrivacyGuard\

#define AppName "Privacy Guard"
#define AppVersion "1.4.0"
#define AppPublisher "xici001"
#define AppURL "https://github.com/xici001/privacy-guard"
#define ExeName "PrivacyGuard.exe"

[Setup]
AppId={{8E4C1A52-7B3D-4F09-9C3E-2A6D5B18E7F1}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
DefaultDirName={autopf}\Privacy Guard
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist\inst
OutputBaseFilename=PrivacyGuard-Setup
SetupIconFile=..\assets\privacy_guard_round.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; 只支持 Windows 10 及以上
MinVersion=10.0
; 允许普通用户安装到「当前用户」目录（无需管理员）
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; 安装包体积较大，避免安装时反复解压
LZMANumBlockThreads=4

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"; Flags: checkedonce
Name: "autostart"; Description: "开机自动启动（静默运行，可在托盘菜单关闭）"; GroupDescription: "附加任务:"; Flags: unchecked

[Files]
; 整个便携目录（exe + _internal + 模型 + 示例配置 + README）
Source: "..\dist\PrivacyGuard\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Privacy Guard"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"
Name: "{group}\使用说明"; Filename: "{app}\README.md"
Name: "{group}\卸载 Privacy Guard"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Privacy Guard"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "立即启动 Privacy Guard"; Flags: nowait postinstall skipifsilent
Filename: "{app}\{#ExeName}"; Parameters: "--check"; Description: "运行环境自检（结果写入 check_report.txt）"; Flags: nowait postinstall skipifsilent unchecked

[Registry]
; 开机自启：与程序内“开机自启动”开关使用同一个注册表项
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "PrivacyGuard"; ValueData: """{app}\{#ExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[UninstallDelete]
; 卸载时清掉自检报告；配置文件与主人档案由用户决定是否保留，这里保留
Type: files; Name: "{app}\check_report.txt"
Type: filesandordirs; Name: "{app}\logs"

[Code]
// 安装完成后提示如何登记主人
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    // 静默安装时不打扰
  end;
end;

[Messages]
chinesesimp.WelcomeLabel2=即将在您的电脑上安装 [name/ver]。%n%n这是一个本机运行的摄像头防偷窥工具：检测到陌生人正对屏幕时自动弹窗提示并模糊屏幕，所有数据都保存在本地，不联网。%n%n点击「下一步」继续。
chinesesimp.FinishedLabel=安装完成。%n%n首次启动会引导您登记主人面部（摄像头采集约 10 秒）。之后可通过托盘图标管理：暂停监控、阈值校准、解除密码等。

