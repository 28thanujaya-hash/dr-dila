; Inno Setup script for the DILAS laptop app (Windows).
; Built by .github/workflows/laptop-installer.yml from the PyInstaller folder dist\Dilas.
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{7B0E3C9A-4C1E-4F6B-9D55-D7D1A0C0D111}
CloseApplications=yes
RestartApplications=no
AppName=DILAS
AppVersion={#AppVersion}
AppPublisher=DILAS
DefaultDirName={autopf}\Dilas
DefaultGroupName=DILAS
DisableProgramGroupPage=yes
; An update of a copy first installed as "Dr. Dila" must not go back into that Start menu folder.
UsePreviousGroup=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..\dist
OutputBaseFilename=Dilas-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\..\LICENSE
; Shown before installing: who made DILAS and the programs it is built on (made by the build from drdila/credits.py).
InfoBeforeFile=..\..\dist\credits.txt
UninstallDisplayName=DILAS
AppComments=Divergence Inference of Lineages And Species
UninstallDisplayIcon={app}\Dilas.exe
; Tells Windows to redraw its icons when setup ends. An update keeps the same .exe path, so the desktop could
; otherwise go on showing the picture it remembers from the older copy.
ChangesAssociations=yes
SetupIconFile=..\..\drdila\app\assets\drdila.ico
WizardSmallImageFile=..\..\drdila\app\assets\installer-small.bmp
WizardImageFile=..\..\drdila\app\assets\installer-side.bmp

[Tasks]
Name: "desktopicon"; Description: "Put a DILAS icon on the desktop"; Flags: checkedonce
Name: "tailscale"; Description: "Open the Tailscale download page (only needed for Connect GPU)"; Flags: unchecked; Check: not TailscaleInstalled

[Files]
Source: "..\..\dist\Dilas\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\..\CREDITS.md"; DestDir: "{app}"; DestName: "CREDITS.txt"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\..\docs\manual\DILAS-User-Manual.pdf"; DestDir: "{app}"; Flags: ignoreversion

; The program was called Dr. Dila until 21 December 2026. Its old shortcuts and old .exe are not replaced by
; the new ones, so without this they stay behind, and the old icon still opens the old program.
[InstallDelete]
Type: files; Name: "{userdesktop}\Dr. Dila.lnk"
Type: files; Name: "{autoprograms}\Dr. Dila\Dr. Dila.lnk"
Type: files; Name: "{autoprograms}\Dr. Dila\Dr. Dila credits and licences.lnk"
Type: files; Name: "{autoprograms}\Dr. Dila\Dilas.lnk"
Type: files; Name: "{autoprograms}\Dr. Dila\Dilas credits and licences.lnk"
Type: dirifempty; Name: "{autoprograms}\Dr. Dila"
Type: files; Name: "{app}\Dr Dila.exe"

[Icons]
Name: "{group}\Dilas"; Filename: "{app}\Dilas.exe"; IconFilename: "{app}\Dilas.exe"; AppUserModelID: "Dilas.App"
Name: "{group}\DILAS user manual"; Filename: "{app}\DILAS-User-Manual.pdf"
Name: "{group}\Dilas credits and licences"; Filename: "{app}\CREDITS.txt"
Name: "{userdesktop}\Dilas"; Filename: "{app}\Dilas.exe"; IconFilename: "{app}\Dilas.exe"; Tasks: desktopicon

[Run]
Filename: "https://tailscale.com/download/windows"; Flags: shellexec postinstall nowait; Tasks: tailscale
Filename: "{app}\Dilas.exe"; Description: "Start DILAS now"; Flags: postinstall nowait skipifsilent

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
    MsgBox('Windows'' built-in SSH client was not found. DILAS needs it only for Connect GPU, to reach the GPU computer.' + #13#10 +
           'Turn it on in Settings > Apps > Optional features > OpenSSH Client.', mbInformation, MB_OK);
end;
