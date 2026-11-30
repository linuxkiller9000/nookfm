; NookFM Windows installer (Inno Setup 6). Built by .github/workflows/windows-exe.yml.
; Paths are relative to this script's folder (packaging/windows/).

#ifndef AppVersion
  #define AppVersion "2.4.3"
#endif

[Setup]
AppId={{B7A3E1F2-4C5D-4E6F-9A8B-1C2D3E4F5A60}
AppName=NookFM
AppVersion={#AppVersion}
AppPublisher=NookFM Contributors
AppSupportURL=https://github.com/linuxkiller9000/nookfm
DefaultDirName={autopf}\NookFM
DefaultGroupName=NookFM
DisableProgramGroupPage=yes
OutputDir=..\..\dist
OutputBaseFilename=NookFM-{#AppVersion}-windows-x64-setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\NookFM.exe
WizardStyle=modern
LicenseFile=..\..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\..\dist\NookFM\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\NookFM"; Filename: "{app}\NookFM.exe"
Name: "{group}\Uninstall NookFM"; Filename: "{uninstallexe}"
Name: "{autodesktop}\NookFM"; Filename: "{app}\NookFM.exe"; Tasks: desktopicon
