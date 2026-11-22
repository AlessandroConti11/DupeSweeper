#define AppName "DupeSweeper"
#define AppVersion "1.0.0"
#define AppExe "DupeSweeper.exe"

[Setup]
; Generate a new GUID (in inno Setup: Tools > Generate GUID) and no longer change it
AppId={{7C1F1FE8-7C50-4DCC-A2D2-568BA08EE5AB}}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Alessandro Conti
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\installer
OutputBaseFilename=DupeSweeper-Setup-{#AppVersion}
SetupIconFile=..\..\assets\dupe_sweeper.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\..\dist\DupeSweeper\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent