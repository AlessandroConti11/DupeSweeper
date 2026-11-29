; The name of the application, shown in the wizard, the menus and the uninstaller.
#define AppName "DupeSweeper"
; The version of the application, also used in the name of the setup file.
#define AppVersion "1.0.0"
; The name of the executable produced by PyInstaller.
#define AppExe "DupeSweeper.exe"


; general settings of the installer
[Setup]
; Generate a new GUID (in inno Setup: Tools > Generate GUID) and no longer change it
; the unique id of the application, it lets a new version upgrade the old one in place
AppId={{7C1F1FE8-7C50-4DCC-A2D2-568BA08EE5AB}}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Alessandro Conti
; install in Program Files (or in the user folder without admin rights) and name the Start menu group
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
; do not require admin rights, but let the user choose in a dialog
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; create the setup in packaging\Windows\build, named DupeSweeper-Setup-<version>.exe
OutputDir=build
OutputBaseFilename=DupeSweeper-Setup-{#AppVersion}
; icon of the setup file and of the application in the Windows uninstall list
SetupIconFile=..\..\assets\dupe_sweeper.ico
UninstallDisplayIcon={app}\{#AppExe}
; compress everything together and use the modern wizard look
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; close the running application before replacing its files
CloseApplications=yes


; languages of the wizard, the user can choose at the start
[Languages]
Name: "italian";             MessagesFile: "compiler:Languages\Italian.isl"
Name: "english";             MessagesFile: "compiler:Default.isl"
Name: "arabic";              MessagesFile: "compiler:Languages\Arabic.isl"
Name: "armenian";            MessagesFile: "compiler:Languages\Armenian.isl"
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "bulgarian";           MessagesFile: "compiler:Languages\Bulgarian.isl"
Name: "catalan";             MessagesFile: "compiler:Languages\Catalan.isl"
Name: "chinesesimplified";   MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "chinesetraditional";  MessagesFile: "compiler:Languages\ChineseTraditional.isl"
Name: "corsican";            MessagesFile: "compiler:Languages\Corsican.isl"
Name: "czech";               MessagesFile: "compiler:Languages\Czech.isl"
Name: "danish";              MessagesFile: "compiler:Languages\Danish.isl"
Name: "dutch";               MessagesFile: "compiler:Languages\Dutch.isl"
Name: "finnish";             MessagesFile: "compiler:Languages\Finnish.isl"
Name: "french";              MessagesFile: "compiler:Languages\French.isl"
Name: "german";              MessagesFile: "compiler:Languages\German.isl"
Name: "hebrew";              MessagesFile: "compiler:Languages\Hebrew.isl"
Name: "hungarian";           MessagesFile: "compiler:Languages\Hungarian.isl"
Name: "icelandic";           MessagesFile: "compiler:Languages\Icelandic.isl"
Name: "japanese";            MessagesFile: "compiler:Languages\Japanese.isl"
Name: "korean";              MessagesFile: "compiler:Languages\Korean.isl"
Name: "lithuanian";          MessagesFile: "compiler:Languages\Lithuanian.isl"
Name: "norwegian";           MessagesFile: "compiler:Languages\Norwegian.isl"
Name: "polish";              MessagesFile: "compiler:Languages\Polish.isl"
Name: "portuguese";          MessagesFile: "compiler:Languages\Portuguese.isl"
Name: "russian";             MessagesFile: "compiler:Languages\Russian.isl"
Name: "slovak";              MessagesFile: "compiler:Languages\Slovak.isl"
Name: "slovenian";           MessagesFile: "compiler:Languages\Slovenian.isl"
Name: "spanish";             MessagesFile: "compiler:Languages\Spanish.isl"
Name: "swedish";             MessagesFile: "compiler:Languages\Swedish.isl"
Name: "tamil";               MessagesFile: "compiler:Languages\Tamil.isl"
Name: "thai";                MessagesFile: "compiler:Languages\Thai.isl"
Name: "turkish";             MessagesFile: "compiler:Languages\Turkish.isl"
Name: "ukrainian";           MessagesFile: "compiler:Languages\Ukrainian.isl"


; optional actions the user can tick in the wizard
[Tasks]
; create a desktop icon (unchecked by default)
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked


; files copied on the computer of the user
[Files]
; copy the whole PyInstaller output, subfolders included
Source: "..\..\dist\DupeSweeper\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs


; shortcuts created by the installer
[Icons]
; Start menu entry
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
; desktop icon, only if the user ticked the task
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon


; programs launched at the end of the installation
[Run]
; offer to start the application when the setup finishes (not in silent installs)
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
