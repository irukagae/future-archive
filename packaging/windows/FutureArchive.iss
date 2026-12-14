#define AppVersion "1.0.0"

[Setup]
AppId={{1940F372-689B-40C7-9B80-7203E407ED59}
AppName=Future Archive
AppVersion={#AppVersion}
AppPublisher=irukagae
VersionInfoVersion={#AppVersion}.0
DefaultDirName={localappdata}\Programs\Future Archive
DefaultGroupName=Future Archive
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayIcon={app}\FutureArchive.exe
OutputDir=..\..\dist
OutputBaseFilename=FutureArchive-v{#AppVersion}-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "..\..\dist\FutureArchive\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Future Archive"; Filename: "{app}\FutureArchive.exe"
Name: "{userdesktop}\Future Archive"; Filename: "{app}\FutureArchive.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FutureArchive.exe"; Description: "Launch Future Archive"; Flags: nowait postinstall skipifsilent
