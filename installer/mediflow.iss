; Inno Setup 6 script. Build with: iscc /DMyAppVersion=1.1.1 installer\mediflow.iss
; Expects the PyInstaller one-folder build in ..\dist\MediFlow
#ifndef MyAppVersion
  #define MyAppVersion "1.1.1"
#endif
#define MyAppName "MediFlow"
#define MyAppExe "MediFlow.exe"

[Setup]
AppId={{6B0E0B3E-9F6C-4E5A-8D55-3C1A7E2D4F10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=MediFlow
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=MediFlow-Setup-{#MyAppVersion}
SetupIconFile=..\assets\icons\mediflow.ico
UninstallDisplayIcon={app}\{#MyAppExe}
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Per-user install by default (no administrator rights needed); the user may choose "all users".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\MediFlow\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

; User data (history, settings, presets) lives in %APPDATA%\MediFlow and is intentionally kept on uninstall.
