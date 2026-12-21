; Inno Setup script for the Dr. Dila laptop app (Windows).
; Built by .github/workflows/laptop-installer.yml from the PyInstaller folder dist\Dr Dila.
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{7B0E3C9A-4C1E-4F6B-9D55-D7D1A0C0D111}
AppName=Dr. Dila
AppVersion={#AppVersion}
AppPublisher=Dr. Dila
DefaultDirName={autopf}\Dr Dila
DefaultGroupName=Dr. Dila
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=Dr-Dila-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\..\LICENSE
; Shown before installing: who made Dr. Dila and the programs it is built on (made by the build from drdila/credits.py).
InfoBeforeFile=..\..\dist\credits.txt
UninstallDisplayName=Dr. Dila
UninstallDisplayIcon={app}\Dr Dila.exe
SetupIconFile=..\..\drdila\app\assets\drdila.ico
WizardSmallImageFile=..\..\drdila\app\assets\installer-small.bmp

[Tasks]
Name: "desktopicon"; Description: "Put a Dr. Dila icon on the desktop"; Flags: checkedonce
Name: "tailscale"; Description: "Open the Tailscale download page (only needed for Connect GPU)"; Flags: unchecked; Check: not TailscaleInstalled

[Files]
Source: "..\..\dist\Dr Dila\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\..\CREDITS.md"; DestDir: "{app}"; DestName: "CREDITS.txt"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion

[Icons]
Name: "{group}\Dr. Dila"; Filename: "{app}\Dr Dila.exe"; IconFilename: "{app}\Dr Dila.exe"; AppUserModelID: "DrDila.App"
Name: "{group}\Dr. Dila credits and licences"; Filename: "{app}\CREDITS.txt"
Name: "{userdesktop}\Dr. Dila"; Filename: "{app}\Dr Dila.exe"; IconFilename: "{app}\Dr Dila.exe"; Tasks: desktopicon

[Run]
Filename: "https://tailscale.com/download/windows"; Flags: shellexec postinstall nowait; Tasks: tailscale
Filename: "{app}\Dr Dila.exe"; Description: "Start Dr. Dila now"; Flags: postinstall nowait skipifsilent

[Code]
function TailscaleInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\Tailscale\tailscale.exe')) or
            FileExists(ExpandConstant('{commonpf}\Tailscale\tailscale.exe'));
end;

function InitializeSetup: Boolean;
begin
  Result := True;
  // The installer is 32-bit, so the sys folder is SysWOW64, which has no OpenSSH. sysnative is the real System32.
  if not WizardSilent and
     not FileExists(ExpandConstant('{sysnative}\OpenSSH\ssh.exe')) and
     not FileExists(ExpandConstant('{sys}\OpenSSH\ssh.exe')) then
    MsgBox('Windows'' built-in SSH client was not found. Dr. Dila needs it only for Connect GPU, to reach the GPU computer.' + #13#10 +
           'Turn it on in Settings > Apps > Optional features > OpenSSH Client.', mbInformation, MB_OK);
end;
