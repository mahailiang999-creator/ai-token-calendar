#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{8F9E4A21-7C3B-4B5D-9E6F-2A1B4C6D8E90}
AppName=AI Token 日历小组件
AppVersion={#AppVersion}
AppPublisher=MaHailiang
AppPublisherURL=https://github.com/mahailiang999-creator/ai-token-calendar
AppSupportURL=https://github.com/mahailiang999-creator/ai-token-calendar/issues
DefaultDirName={localappdata}\Programs\AITokenCalendar
DefaultGroupName=AI Token 日历小组件
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\release
OutputBaseFilename=AI-Token-Calendar-Setup-win64
SetupIconFile=..\assets\app_icon.ico
UninstallDisplayIcon={app}\AITokenCalendar.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
AppMutex=Global\AITokenCalendarWidget_SingleInstance

[Languages]
Name: "default"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加选项:"
Name: "autostart"; Description: "开机自动启动小组件"; GroupDescription: "附加选项:"; Flags: unchecked

[Files]
Source: "..\dist\AITokenCalendar\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\AI Token 日历小组件"; Filename: "{app}\AITokenCalendar.exe"; IconFilename: "{app}\AITokenCalendar.exe"
Name: "{autodesktop}\AI Token 日历"; Filename: "{app}\AITokenCalendar.exe"; IconFilename: "{app}\AITokenCalendar.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "AITokenCalendarWidget"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "AITokenCalendarWidget"; ValueData: """{app}\AITokenCalendar.exe"""; Flags: uninsdeletevalue; Tasks: autostart

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Run]
Filename: "{app}\AITokenCalendar.exe"; Description: "安装完成后立即启动 AI Token 日历小组件"; Flags: nowait postinstall skipifsilent
