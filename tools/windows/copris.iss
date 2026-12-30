; The installer for Windows. It installs for one person, so that nobody
; needs the password of an administrator.
[Setup]
AppId={{6E0E7B52-6C1B-4B7E-9C55-0F2C6D3A9B41}
AppName=Copris
AppVersion={#Version}
AppPublisher=Jan Louis Lombard
AppPublisherURL=https://github.com/JannieLombardSA/oxpecker
DefaultDirName={localappdata}\Programs\Copris
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
LicenseFile=..\..\LICENSE
SetupIconFile=..\..\build\copris.ico
UninstallDisplayIcon={app}\Copris.exe
OutputDir=..\..\dist
OutputBaseFilename=Copris-{#Version}-Windows-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[InstallDelete]
; Files of an older version must not stay behind.
Type: filesandordirs; Name: "{app}\_internal"
; The app was called Oxpecker before.
Type: files; Name: "{app}\Oxpecker.exe"
Type: files; Name: "{autoprograms}\Oxpecker.lnk"
Type: files; Name: "{autodesktop}\Oxpecker.lnk"

[Files]
Source: "..\..\build\app\Copris\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Tasks]
Name: desktop; Description: "Put an icon on the desktop"

[Icons]
Name: "{autoprograms}\Copris"; Filename: "{app}\Copris.exe"
Name: "{autodesktop}\Copris"; Filename: "{app}\Copris.exe"; Tasks: desktop

[Run]
Filename: "{app}\Copris.exe"; Description: "Open Copris"; Flags: nowait postinstall
