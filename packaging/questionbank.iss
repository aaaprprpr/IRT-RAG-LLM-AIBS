#define ProductName "算法题库"
#define ProgramFile "QuestionBank.exe"
#ifndef ProductVersion
  #define ProductVersion "0.1.0"
#endif
#ifndef BundleDir
  #define BundleDir "..\.runtime\desktop\QuestionBank"
#endif

[Setup]
AppId={{6AC23AC4-4F71-4E63-A2FA-589CAEA2D548}
AppName={#ProductName}
AppVersion={#ProductVersion}
VersionInfoVersion={#ProductVersion}
WizardStyle=modern
MinVersion=10.0
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\QuestionBank
DisableProgramGroupPage=yes
RestartApplications=no
UninstallDisplayIcon={app}\{#ProgramFile}
UninstallDisplayName={#ProductName}
UninstallLogMode=overwrite
OutputDir=..\发布
OutputBaseFilename={#ProductName}-Setup
Compression=lzma2
SolidCompression=yes

[Files]
; 只安装发布目录中的程序文件。用户数据库与配置由应用单独管理，卸载时不清理。
Source: "{#BundleDir}\*"; DestDir: "{app}"; Excludes: ".env,.env.*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userdesktop}\{#ProductName}"; Filename: "{app}\{#ProgramFile}"; WorkingDir: "{app}"
Name: "{userprograms}\{#ProductName}"; Filename: "{app}\{#ProgramFile}"; WorkingDir: "{app}"

[LangOptions]
LanguageName=简体中文
LanguageID=$0804
DialogFontName=Microsoft YaHei UI
DialogFontSize=9

[Messages]
SetupAppTitle=安装程序
SetupWindowTitle=安装 %1
UninstallAppTitle=卸载程序
UninstallAppFullTitle=卸载 %1
InformationTitle=提示
ConfirmTitle=确认
ErrorTitle=错误
WindowsVersionNotSupported=请使用 Windows 10 或更新版本。
OnlyOnTheseArchitectures=此版本仅支持 64 位 Windows（%1）。
WinVersionTooLowError=此版本需要 %1 %2 或更高版本。
SetupAlreadyRunning=安装程序已在运行。
SetupFileCorrupt=安装文件损坏，请重新获取安装包。
ExitSetupTitle=退出安装
ExitSetupMessage=安装尚未完成，确定退出吗？
ButtonBack=上一步(&B)
ButtonNext=下一步(&N)
ButtonInstall=安装(&I)
ButtonOK=确定
ButtonCancel=取消
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&B)…
ButtonWizardBrowse=浏览(&R)…
ButtonNewFolder=新建文件夹(&M)
BrowseDialogTitle=选择文件夹
BrowseDialogLabel=选中安装目录后，点击“确定”。
NewFolderName=新建文件夹
WizardSelectDir=选择安装位置
SelectDirDesc=将 [name] 安装到哪个文件夹？
SelectDirLabel3=程序将安装到以下文件夹，仅供当前用户使用。
SelectDirBrowseLabel=点击“下一步”继续，或点击“浏览”更改位置。
DiskSpaceGBLabel=至少需要 [gb] GB 可用空间。
DiskSpaceMBLabel=至少需要 [mb] MB 可用空间。
DiskSpaceWarningTitle=磁盘空间不足
DiskSpaceWarning=安装至少需要 %1 KB，当前磁盘只有 %2 KB 可用空间。仍要继续吗？
InvalidDrive=无法访问所选磁盘，请重新选择。
InvalidDirName=文件夹名称无效。
DirNameTooLong=文件夹名称或路径过长。
DirExistsTitle=文件夹已存在
DirExists=文件夹 %1 已存在。仍要安装到这里吗？
DirDoesntExistTitle=文件夹不存在
DirDoesntExist=文件夹 %1 不存在。要新建该文件夹吗？
WizardReady=准备安装
ReadyLabel1=即将为当前用户安装 [name]。
ReadyLabel2a=点击“安装”继续，或点击“上一步”修改安装位置。
ReadyLabel2b=点击“安装”继续。
ReadyMemoDir=安装位置
WizardPreparing=正在准备安装
PreparingDesc=正在检查 [name] 的安装环境。
ApplicationsFound=以下程序正在使用需要更新的文件，请保存当前工作并关闭这些程序。
CloseApplications=自动关闭这些程序(&A)
DontCloseApplications=暂不关闭(&D)
ErrorCloseApplications=无法自动关闭这些程序，请手动关闭后重试。
WizardInstalling=正在安装
InstallingLabel=正在安装 [name]，请稍候。
StatusClosingApplications=正在关闭程序…
StatusCreateDirs=正在创建文件夹…
StatusExtractFiles=正在解压文件…
StatusCreateIcons=正在创建快捷方式…
StatusSavingUninstall=正在保存卸载信息…
StatusRollback=正在撤销更改…
FinishedHeadingLabel=[name] 已安装
FinishedLabel=现在可以通过桌面或开始菜单打开 [name]。
FinishedLabelNoIcons=[name] 已安装完成。
ClickFinish=点击“完成”退出安装程序。
SetupAborted=安装未完成，请排除问题后重试。
ConfirmUninstall=确定卸载 %1 吗？个人数据将保留。
WizardUninstalling=正在卸载
UninstallStatusLabel=正在卸载 %1，请稍候。
StatusUninstalling=正在卸载 %1…
UninstalledAll=已卸载 %1。
UninstalledMost=已卸载 %1。部分文件未能移除。
ShutdownBlockReasonInstallingApp=正在安装 %1。
ShutdownBlockReasonUninstallingApp=正在卸载 %1。
