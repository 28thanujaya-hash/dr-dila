# DILAS: set up this Windows PC as the GPU computer.
# Started by Install-GPU-Computer.cmd (as administrator). Safe to run again.
#
# What it does:
#   1. Checks the NVIDIA GPU and driver.
#   2. Turns on WSL2 and installs Ubuntu 24.04 on the drive you choose
#      (a restart may be needed once).
#   3. Inside Ubuntu: CUDA toolkit, BEAGLE, MrBayes 3.2.10, IQ-TREE, the DILAS
#      service and Tailscale (setup-gpu-pc.sh).
#   4. Starts everything at boot, hidden: no windows, nothing to click.
#   5. Starts a tiny hidden idle helper at logon, so DILAS uses the GPU fully
#      only when nobody is using the PC, and half while someone is.
$ErrorActionPreference = 'Stop'
$Distro = 'Ubuntu-24.04'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Data = Join-Path $env:ProgramData 'Dilas'
New-Item -ItemType Directory -Force -Path $Data | Out-Null
Start-Transcript -Path (Join-Path $Data 'install.log') -Append | Out-Null
# Any unexpected error: show it and keep the window open, instead of the window just closing.
trap {
    Write-Host ""
    Write-Host "Setup stopped with an error:" -ForegroundColor Red
    Write-Host ($_ | Out-String) -ForegroundColor Red
    Write-Host "Please take a photo of this window. The full log is in $Data\install.log" -ForegroundColor Yellow
    try { Stop-Transcript | Out-Null } catch {}
    Read-Host "Press Enter to close"
    exit 1
}

function Say($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Stop-With($t) { Write-Host ""; Write-Host $t -ForegroundColor Red; Read-Host "Press Enter to close"; exit 1 }

$Host.UI.RawUI.WindowTitle = "DILAS - GPU computer setup"
Write-Host "DILAS - GPU computer setup" -ForegroundColor Green
Write-Host "This takes 30-60 minutes, mostly downloading and building. Keep the PC on and plugged in."

# ---- 1. GPU ----
Say "1/6 Checking the NVIDIA GPU"
$smi = Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue
if (-not $smi) { Stop-With "No NVIDIA driver found. Install the latest Game Ready or Studio driver from https://www.nvidia.com/Download/index.aspx, restart, then run this again." }
& nvidia-smi.exe --query-gpu=name,driver_version,memory.total --format=csv,noheader

# ---- 2. WSL and Ubuntu ----
Say "2/6 WSL2 and Ubuntu 24.04"
$wslOk = $true
try { wsl.exe --status | Out-Null; if ($LASTEXITCODE -ne 0) { $wslOk = $false } } catch { $wslOk = $false }
if (-not $wslOk) {
    wsl.exe --install --no-distribution
    # Continue automatically after the restart.
    $cmd = "powershell -NoProfile -ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`""
    New-ItemProperty -Path 'HKLM:\Software\Microsoft\Windows\CurrentVersion\RunOnce' -Name 'DilasSetup' -Value $cmd -Force | Out-Null
    Write-Host "WSL was turned on. Windows must restart once; setup continues by itself after you log in again." -ForegroundColor Yellow
    Read-Host "Press Enter to restart now"
    Restart-Computer -Force
    exit 0
}
wsl.exe --update | Out-Null

# Which drive holds Ubuntu (programs ~8 GB + run folders, a few hundred MB per run).
# A numbered list of the real drives; asks again until the answer is one of them.
$drives = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Sort-Object DeviceID)
$best = $drives | Where-Object { $_.DeviceID -ne $env:SystemDrive -and $_.FileSystem -in @('NTFS', 'ReFS') } | Sort-Object FreeSpace -Descending | Select-Object -First 1
if (-not $best -or $best.FreeSpace -lt 15GB) { $best = $drives | Sort-Object FreeSpace -Descending | Select-Object -First 1 }
Write-Host "Choose the drive for DILAS. Ubuntu, the analysis programs (about 8 GB)"
Write-Host "and the run folders go there. It needs at least 15 GB free."
$disk = $null
while (-not $disk) {
    Write-Host ""
    for ($i = 0; $i -lt $drives.Count; $i++) {
        $d = $drives[$i]
        $name = if ($d.VolumeName) { "  ($($d.VolumeName))" } else { '' }
        $mark = if ($d.DeviceID -eq $best.DeviceID) { '   <- suggested' } else { '' }
        Write-Host ("  {0})  {1}  {2,6:N0} GB free{3}{4}" -f ($i + 1), $d.DeviceID, ($d.FreeSpace / 1GB), $name, $mark)
    }
    $ans = (Read-Host ("Type the number or the drive letter, or press Enter for {0}" -f $best.DeviceID.TrimEnd(':'))).Trim().TrimEnd(':', '\')
    if (-not $ans) { $c = $best }
    elseif ($ans -match '^\d+$' -and [int]$ans -ge 1 -and [int]$ans -le $drives.Count) { $c = $drives[[int]$ans - 1] }
    elseif ($ans -match '^[A-Za-z]$') { $c = $drives | Where-Object { $_.DeviceID -eq ($ans.ToUpper() + ':') } }
    else { $c = $null }
    if (-not $c) { Write-Host "'$ans' is not one of the drives above. Please type one of the numbers or letters shown." -ForegroundColor Yellow; continue }
    if ($c.FileSystem -notin @('NTFS', 'ReFS')) { Write-Host ("{0} is formatted as {1}. Ubuntu needs an NTFS drive. Please choose another." -f $c.DeviceID, $c.FileSystem) -ForegroundColor Yellow; continue }
    if ($c.FreeSpace -lt 15GB) { Write-Host ("{0} has only {1:N0} GB free. Please choose a drive with at least 15 GB." -f $c.DeviceID, ($c.FreeSpace / 1GB)) -ForegroundColor Yellow; continue }
    $ok = Read-Host ("DILAS will go on {0}. Is that right? [Y/n]" -f $c.DeviceID)
    if ($ok -match '^[nN]') { continue }
    $disk = $c
}
$pick = $disk.DeviceID
$Where = "$pick\Dilas\WSL"
New-Item -ItemType Directory -Force -Path $Where | Out-Null

function Test-Distro { [bool]((wsl.exe -l -q) -replace "`0", '' | Where-Object { $_.Trim() -eq $Distro }) }
if (-not (Test-Distro)) {
    wsl.exe --install -d $Distro --no-launch --location $Where --web-download
    if (Test-Distro) {
        # Register it with root as the first user (no username/password questions).
        $launcher = Get-Command ubuntu2404.exe -ErrorAction SilentlyContinue
        if ($launcher) { & $launcher.Source install --root } else { wsl.exe -d $Distro -u root -- true }
    }
}
if (-not (Test-Distro)) {
    # Windows' own Ubuntu download failed (it needs a list from raw.githubusercontent.com, which can
    # time out). Download Canonical's official Ubuntu 24.04 WSL image instead and import it onto
    # the chosen drive. Nothing of it goes on C:.
    Write-Host ""
    Write-Host "Windows could not download Ubuntu itself. Downloading it from ubuntu.com instead (about 340 MB)..." -ForegroundColor Yellow
    $base = 'https://cloud-images.ubuntu.com/wsl/releases/noble/current'
    $name = 'ubuntu-noble-wsl-amd64-24.04lts.rootfs.tar.gz'
    $dl = "$pick\Dilas\download"
    New-Item -ItemType Directory -Force -Path $dl | Out-Null
    $tar = Join-Path $dl $name
    $sums = Join-Path $dl 'SHA256SUMS'
    curl.exe -fL --retry 5 --retry-delay 10 --retry-all-errors -C - -o $tar "$base/$name"
    if ($LASTEXITCODE -ne 0) { Stop-With "Ubuntu could not be downloaded. Check the internet connection, then run this again; it continues the download where it stopped." }
    curl.exe -fsSL --retry 5 -o $sums "$base/SHA256SUMS"
    $want = (Get-Content $sums | Where-Object { $_ -match [regex]::Escape($name) }) -replace '\s.*$', ''
    $got = (Get-FileHash $tar -Algorithm SHA256).Hash
    if (-not $want -or $want.ToUpper() -ne $got.ToUpper()) {
        Remove-Item $tar -Force
        Stop-With "The Ubuntu download was damaged and has been deleted. Run this again to download it once more."
    }
    wsl.exe --import $Distro $Where $tar --version 2
    if ($LASTEXITCODE -ne 0 -or -not (Test-Distro)) { Stop-With "Ubuntu could not be set up on $pick. The log is in $Data\install.log" }
    Remove-Item $dl -Recurse -Force
    Write-Host "Ubuntu 24.04 is set up on $pick." -ForegroundColor Green
}
# Make sure Ubuntu is on the chosen drive (moves an earlier install, or one an old WSL put on C:).
$key = Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' -ErrorAction SilentlyContinue | Get-ItemProperty | Where-Object { $_.DistributionName -eq $Distro }
if ($key -and -not $key.BasePath.Replace('\\?\', '').StartsWith($pick, 'OrdinalIgnoreCase')) {
    Write-Host "Moving Ubuntu to $Where ..."
    wsl.exe --shutdown
    wsl.exe --manage $Distro --move $Where
    if ($LASTEXITCODE -ne 0) { Stop-With "Ubuntu could not be moved to $Where. Run 'wsl --update', then run this again." }
}
wsl.exe -d $Distro -u root -- true
if ($LASTEXITCODE -ne 0) { Stop-With "Ubuntu could not start. Restart the PC, then run this again. The log is in $Data\install.log" }

# ---- questions, asked once ----
Say "3/6 A few questions (press Enter to skip any)"
Write-Host "Error reports: DILAS sends problems from this PC to a PRIVATE GitHub repository by itself,"
Write-Host "because nobody watches this PC. It never sends sequences."
$reportsRepo = Read-Host "  Your PRIVATE reports repository, as owner/name (Enter to skip)"
$reportsToken = ''
if ($reportsRepo) { $reportsToken = Read-Host "  Reports key (a GitHub token that can only file issues there)" }
Write-Host ""
Write-Host "Tailscale links this PC to the laptop. Without a key, a sign-in link is shown in a moment;"
Write-Host "sign in with your Tailscale account (the laptop signs in to the same one)."
$tsKey = Read-Host "  Tailscale auth key (optional)"
$awake = Read-Host "Keep this PC from sleeping while plugged in? Runs take days. [Y/n]"

# ---- 3. Linux side ----
Say "4/6 Installing the DILAS analysis engine with GPU support (the long part)"
$script = (wsl.exe -d $Distro -u root -- wslpath -a ($Here -replace '\\', '/')).Trim() + '/setup-gpu-pc.sh'
$env:WSLENV = 'TS_AUTHKEY/u:REPORTS_REPO/u:REPORTS_TOKEN/u'
$env:TS_AUTHKEY = $tsKey; $env:REPORTS_REPO = $reportsRepo; $env:REPORTS_TOKEN = $reportsToken
wsl.exe -d $Distro -u root -- bash "$script"
if ($LASTEXITCODE -ne 0) { Stop-With "The Ubuntu part failed. The log is in Ubuntu at /var/log/drdila-setup.log and here: $Data\install.log" }
# Restart WSL so systemd starts the service and Tailscale; then sign in to Tailscale if needed.
wsl.exe --shutdown
Start-Sleep -Seconds 3
wsl.exe -d $Distro -u root -- bash "$script"
$env:TS_AUTHKEY = ''; $env:REPORTS_TOKEN = ''

# ---- 4. Start at boot, hidden ----
Say "5/6 Starting DILAS at boot, in the background"
Copy-Item (Join-Path $Here 'idle-helper.ps1') (Join-Path $Data 'idle-helper.ps1') -Force
$keep = Join-Path $Data 'keep-wsl-running.vbs'
"CreateObject(""WScript.Shell"").Run ""wsl.exe -d $Distro --exec sleep infinity"", 0, False" | Set-Content -Encoding ASCII $keep
$idle = Join-Path $Data 'idle-helper.vbs'
"CreateObject(""WScript.Shell"").Run ""powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File """"$Data\idle-helper.ps1"""""", 0, False" | Set-Content -Encoding ASCII $idle
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
$me = "$env:USERDOMAIN\$env:USERNAME"
# WSL belongs to this Windows user; S4U runs it at boot even before anyone logs in, without storing a password.
$boot = New-ScheduledTaskPrincipal -UserId $me -LogonType S4U -RunLevel Highest
Register-ScheduledTask -TaskName 'DILAS GPU service' -Force -Principal $boot -Settings $settings `
    -Trigger @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -AtLogOn -User $me)) `
    -Action (New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$keep`"") | Out-Null
# The idle helper must run in the logged-in desktop session of whoever uses the PC.
$users = New-ScheduledTaskPrincipal -GroupId 'S-1-5-32-545' -RunLevel Limited
Register-ScheduledTask -TaskName 'DILAS idle helper' -Force -Principal $users -Settings $settings `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn) `
    -Action (New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "`"$idle`"") | Out-Null
Start-ScheduledTask -TaskName 'DILAS GPU service'
Start-ScheduledTask -TaskName 'DILAS idle helper'

if ($awake -notmatch '^[nN]') {
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    Write-Host "Sleep is off while plugged in (the screen can still turn off)."
}

# ---- 5. Check ----
Say "6/6 Checking"
Start-Sleep -Seconds 10
wsl.exe -d $Distro -u root -- systemctl is-active drdila-server tailscaled
wsl.exe -d $Distro -u root -- tailscale status

Write-Host ""
Write-Host "Done. This PC is the DILAS GPU computer, called 'gpu-pc'." -ForegroundColor Green
Write-Host "It starts by itself whenever the PC is switched on. Nothing needs to be opened."
Write-Host "Next: install DILAS on the laptop, sign in to Tailscale there with the same account, and turn on Connect GPU."
Write-Host "Log of this setup: $Data\install.log"
Stop-Transcript | Out-Null
Read-Host "Press Enter to close"
