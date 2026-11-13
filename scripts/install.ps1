# The E.D.W.I.N. Protocol — installer for Windows 10/11.
# Double-click Install-Edwin.bat (it runs this script). Safe to re-run: it updates in place.
# The Setup .exe runs it as:  install.ps1 -Mode desktop -Quiet -NoShortcuts   (no questions; the app does setup)
#   or, to link this PC to a main Edwin as a node:
#                              install.ps1 -Mode node -Quiet -Server https://desktop.tailnet.ts.net -NodeName laptop -Ble yes
#                              (the access token comes from the EDWIN_NODE_TOKEN environment variable, never the
#                              command line; left out on a re-run, the saved one is kept)
# A second copy to program yourself (e.g. the 'development' branch), next to your normal Edwin:
#   install.ps1 -Dev      → desktop mode, port 8751, "(Dev)" shortcuts, never starts at login
param([string]$Mode = "", [switch]$Quiet, [switch]$NoShortcuts, [switch]$Dev, [int]$Port = 0,
      [string]$Server = "", [string]$NodeName = "", [string]$Ble = "")
$ErrorActionPreference = "Stop"
$App = "The E.D.W.I.N. Protocol"
if ($Dev) { $App = "$App (Dev)"; if (-not $Mode) { $Mode = "desktop" }; if (-not $Port) { $Port = 8751 } }
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Host.UI.RawUI.WindowTitle = "$App installer"

function Say($t, $c = "Cyan") { Write-Host $t -ForegroundColor $c }
function Step($t) { Write-Host ""; Write-Host "==> $t" -ForegroundColor Cyan }

if (-not $Mode) {
Say @"

   THE E.D.W.I.N. PROTOCOL  -  installer
   ------------------------------------------------
   1) Desktop   Edwin runs on this PC (voice, HUD, shortcut)
   2) Server    Always-on Edwin on this machine, reached from other devices
   3) Node      Lets a remote Edwin control this PC's VPN and sense your phones
"@
$choice = Read-Host "Choose 1, 2 or 3 [1]"
$Mode = switch ($choice) { "2" { "server" } "3" { "node" } default { "desktop" } }
}
Say "Installing Edwin ($Mode mode)..." "Green"

# --- Python ----------------------------------------------------------------------------------------
Step "Checking for Python 3.10+"
function Find-Python {
  foreach ($c in @("py -3.12", "py -3.11", "py -3.13", "py -3", "python")) {
    try {
      $v = & cmd /c "$c -c ""import sys;print(sys.version_info[0]*100+sys.version_info[1])"" 2>nul"
      if ($v -and [int]$v -ge 310) { return $c }
    } catch {}
  }
  return $null
}
$Py = Find-Python
if (-not $Py) {
  Say "Python not found - installing Python 3.12 (this takes a minute)..." "Yellow"
  $ProgressPreference = "SilentlyContinue"
  # Windows' own package manager (winget) installs the official Python. Edwin never downloads and runs
  # installers itself — antivirus rightly treats that as suspicious.
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  } else {
    Say "Please install Python 3.12 first, then run this installer again:" "Yellow"
    Say "  Microsoft Store: search 'Python 3.12' -> Get   (or python.org/downloads, tick 'Add python.exe to PATH')" "Yellow"
    Start-Process "ms-windows-store://pdp/?productid=9NCVDN91XZQP"
    exit 2
  }
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
  $Py = Find-Python
  if (-not $Py) { Say "Python installed but not found yet. Close this window and run Install-Edwin.bat again." "Red"; exit 1 }
}
Say "Using: $Py" "Green"

# --- virtual environment ---------------------------------------------------------------------------
Step "Creating Edwin's private Python environment (.venv)"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & cmd /c "$Py -m venv .venv" }
$VPy = Join-Path $Root ".venv\Scripts\python.exe"
& $VPy -m pip install --upgrade pip wheel --quiet

Step "Installing Edwin and its libraries (a few minutes the first time)"
& $VPy -m pip install -e . --quiet
if ($Mode -eq "node") {
  & $VPy -m pip install websockets bleak "pystray>=0.19" "Pillow>=10.0" --quiet
} else {
  & $VPy -m pip install -r requirements.txt --quiet
  Step "Installing the web browser engine Edwin uses"
  & $VPy -m playwright install chromium
}

# --- configuration ---------------------------------------------------------------------------------
if ($Quiet -and $Mode -eq "node") {
  Step "Linking this PC to your main Edwin"
  $nodeArgs = @("-m", "edwin", "setup", "--mode", "node", "--server", $Server)
  if ($NodeName) { $nodeArgs += @("--name", $NodeName) }
  if ($Ble -match "^(y|yes|1|true)$") { $nodeArgs += "--ble" } elseif ($Ble) { $nodeArgs += "--no-ble" }
  & $VPy @nodeArgs
  if ($LASTEXITCODE -ne 0) { Say "Couldn't save the node settings." "Red"; exit 3 }
}
elseif ($Quiet) {
  Say "Setup continues in the app: add your Claude API key (or Local AI) in Settings when it opens." "Green"
} else {
  Step "Configuration"
  if ($Port) { & $VPy -m edwin settings set port $Port | Out-Null }
  & $VPy -m edwin setup --mode $Mode
}
if ($Port) {
  & $VPy -m edwin settings set port $Port | Out-Null
  Say "This copy uses port $Port (http://localhost:$Port) and its own data folder: $Root\data" "Yellow"
}

# --- shortcuts / autostart ---------------------------------------------------------------------------
$Pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Shell = New-Object -ComObject WScript.Shell
function Make-Shortcut($path, $arguments, $desc, $admin = $false) {
  $lnk = $Shell.CreateShortcut($path)
  $lnk.TargetPath = $Pyw; $lnk.Arguments = $arguments; $lnk.WorkingDirectory = $Root
  $lnk.IconLocation = "$Root\edwin\web\edwin.ico,0"; $lnk.Description = $desc; $lnk.Save()
  if ($admin) { $b = [IO.File]::ReadAllBytes($path); $b[0x15] = $b[0x15] -bor 0x20; [IO.File]::WriteAllBytes($path, $b) }
}

if ($Mode -eq "desktop" -and $Quiet) {
  # the Setup .exe makes the shortcuts and asks about starting at login itself
}
elseif ($Mode -eq "desktop") {
  Step "Creating shortcuts"
  $vpn = Test-Path "$env:USERPROFILE\.edwin\node.json"
  if (-not $NoShortcuts) {
    if (-not $Dev) { Remove-Item "$([Environment]::GetFolderPath('Desktop'))\Edwin.lnk", "$([Environment]::GetFolderPath('StartMenu'))\Programs\Edwin.lnk" -ErrorAction SilentlyContinue }
    Make-Shortcut "$([Environment]::GetFolderPath('Desktop'))\$App.lnk" "-m edwin tray --open" $App $vpn
    Make-Shortcut "$([Environment]::GetFolderPath('StartMenu'))\Programs\$App.lnk" "-m edwin tray --open" $App $vpn
  }
  # older versions put a startup shortcut here; the tray's "Start at login" replaces it
  if (-not $Dev) { Remove-Item "$([Environment]::GetFolderPath('Startup'))\Edwin.lnk" -ErrorAction SilentlyContinue }
  if ($vpn) { Say "The Edwin shortcut runs as administrator so WireGuard VPN switching works." "Yellow" }
  if ($Dev) { Say "Dev copy: not set to start at login (your normal Edwin keeps that)." "Yellow" }
  elseif ((Read-Host "Start Edwin automatically when you log in? (y/N)") -match "^[yY]") {
    if ($vpn) {
      schtasks /Create /F /TN "Edwin" /TR "`"$Pyw`" -m edwin tray" /SC ONLOGON /RL HIGHEST | Out-Null
    } else {
      schtasks /Create /F /TN "Edwin" /TR "`"$Pyw`" -m edwin tray" /SC ONLOGON | Out-Null
    }
    Say "Edwin will start at login with his icon in the hidden-icons area (bottom right)." "Green"
  }
}
elseif ($Mode -eq "server") {
  Step "Running Edwin as an always-on background task"
  schtasks /Create /F /TN "Edwin Server" /TR "`"$Pyw`" -m edwin serve" /SC ONSTART /RU SYSTEM /RL HIGHEST | Out-Null
  Say "Edwin will start whenever this machine boots. Starting it now..." "Green"
  schtasks /Run /TN "Edwin Server" | Out-Null
  Say "Allow port in Windows Firewall:  New-NetFirewallRule -DisplayName Edwin -Direction Inbound -Protocol TCP -LocalPort 8750 -Action Allow" "Yellow"
}
else {
  Step "Starting the node at login (as administrator, needed for WireGuard)"
  # one Windows prompt (UAC) for administrator rights; the node reads its address and token from node-run.json
  & $VPy -m edwin node-task on
  Say "Node running. Edit $env:USERPROFILE\.edwin\node.json to list your VPN profiles (INSTALL.md -> VPN)." "Green"
}

Say "`nDone. Run 'edwin doctor' any time to check everything:" "Green"
Say "  $VPy -m edwin doctor`n"
if ($Quiet) { exit 0 }
if ($Mode -eq "desktop" -and ((Read-Host "Launch Edwin now? (Y/n)") -notmatch "^[nN]")) { Start-Process $Pyw -ArgumentList "-m edwin tray --open" -WorkingDirectory $Root }
