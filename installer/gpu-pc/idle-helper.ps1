# Dr. Dila idle helper. Runs hidden while someone is logged in to Windows.
# Every 20 seconds it writes the seconds since the last keyboard or mouse input
# to C:\ProgramData\DrDila\idle.txt. The Dr. Dila service (in WSL) reads it:
# idle for 5 minutes = full GPU speed, otherwise half. Nothing else is recorded.
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class DrDilaIdle {
  [StructLayout(LayoutKind.Sequential)] struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
  [DllImport("user32.dll")] static extern bool GetLastInputInfo(ref LASTINPUTINFO p);
  public static double Seconds() { var i = new LASTINPUTINFO(); i.cbSize = 8; GetLastInputInfo(ref i);
    return ((uint)Environment.TickCount - i.dwTime) / 1000.0; }
}
'@
$dir = Join-Path $env:ProgramData 'DrDila'
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$file = Join-Path $dir 'idle.txt'
while ($true) {
    try { [IO.File]::WriteAllText($file, ([math]::Round([DrDilaIdle]::Seconds(), 1)).ToString([Globalization.CultureInfo]::InvariantCulture)) } catch {}
    Start-Sleep -Seconds 20
}
