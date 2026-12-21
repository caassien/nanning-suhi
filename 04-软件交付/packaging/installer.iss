; Inno Setup 安装脚本
; 用法：在 Windows 上安装 Inno Setup 6 后，右键本文件 → Compile
; 或在命令行执行：
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\installer.iss

#define MyAppName "南宁城市地表热环境评估系统"
#define MyAppNameEn "NanningSUHI"
#define MyAppVersion "1.0"
#define MyAppPublisher "刁礼财"
#define MyAppExeName "NanningSUHI.exe"

[Setup]
; AppId 唯一标识本应用，升级时保持不变
AppId={{8F3A7C21-4B6E-4D9A-9E52-1C7D3A8B6F04}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppNameEn}
DefaultGroupName={#MyAppName}
; 允许用户选择安装位置（作业要求 1）
DisableDirPage=no
; 允许用户决定是否创建桌面快捷方式（作业要求 2）
DisableProgramGroupPage=no
AllowNoIcons=yes
; 体积控制：用最大压缩
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; 64 位程序
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
; 输出
OutputDir=..\dist
OutputBaseFilename=NanningSUHI_Setup_v{#MyAppVersion}
; 如需图标：SetupIconFile=icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
; 非单文件安装包，需关闭此提示
MinVersion=10.0

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Tasks]
; 桌面快捷方式由用户决定——不勾选时通过 skipifsilent 复用
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: checkedonce

[Files]
; 整个 onedir 产物目录打包
Source: "..\dist\NanningSUHI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; 开始菜单
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
; 桌面快捷方式（仅在用户勾选时创建）
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; 安装完成后可选立即运行
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 清理运行时产生的临时文件
Type: filesandordirs; Name: "{app}\__pycache__"