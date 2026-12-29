; The installer for Windows. It installs for one person, so that nobody
; needs the password of an administrator.
[Setup]
AppId={{6E0E7B52-6C1B-4B7E-9C55-0F2C6D3A9B41}
AppName=Oxpecker
AppVersion={#Version}
AppPublisher=Jan Louis Lombard
AppPublisherURL=https://github.com/JannieLombardSA/oxpecker
DefaultDirName={localappdata}\Programs\Oxpecker
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\..\LICENSE
SetupIconFile=..\..\build\oxpecker.ico
UninstallDisplayIcon={app}\Oxpecker.exe
OutputDir=..\..\dist
OutputBaseFilename=Oxpecker-{#Version}-Windows-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[InstallDelete]
; Files of an older version must not stay behind.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\..\build\app\Oxpecker\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"

[Icons]
Name: "{autoprograms}\Oxpecker"; Filename: "{app}\Oxpecker.exe"
Name: "{autodesktop}\Oxpecker"; Filename: "{app}\Oxpecker.exe"; Tasks: desktop

[Run]
Filename: "{app}\Oxpecker.exe"; Description: "Open Oxpecker"; Flags: nowait postinstall
