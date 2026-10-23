# Edwin installer for Windows 10/11.
# Double-click Install-Edwin.bat (it runs this script). Safe to re-run: it updates in place.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Host.UI.RawUI.WindowTitle = "Edwin installer"

function Say($t, $c = "Cyan") { Write-Host $t -ForegroundColor $c }
function Step($t) { Write-Host ""; Write-Host "==> $t" -ForegroundColor Cyan }

Say @"

   EDWIN  -  personal assistant installer
   ------------------------------------------------
   1) Desktop   Edwin runs on this PC (voice, HUD, shortcut)
   2) Server    Always-on Edwin on this machine, reached from other devices
   3) Node      Lets a remote Edwin control this PC's VPN and sense your phones
"@
$choice = Read-Host "Choose 1, 2 or 3 [1]"
$Mode = switch ($choice) { "2" { "server" } "3" { "node" } default { "desktop" } }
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
  if (Get-Command winget -ErrorAction SilentlyContinue) {
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  } else {
    $inst = "$env:TEMP\python-3.12-installer.exe"
    Invoke-WebRequest "https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe" -OutFile $inst
    Start-Process $inst -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1" -Wait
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
  & $VPy -m pip install websockets bleak --quiet
} else {
  & $VPy -m pip install -r requirements.txt --quiet
  Step "Installing the web browser engine Edwin uses"
  & $VPy -m playwright install chromium
}

# --- configuration ---------------------------------------------------------------------------------
Step "Configuration"
& $VPy -m edwin setup --mode $Mode

# --- shortcuts / autostart ---------------------------------------------------------------------------
$Pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$Shell = New-Object -ComObject WScript.Shell
function Make-Shortcut($path, $arguments, $desc, $admin = $false) {
  $lnk = $Shell.CreateShortcut($path)
  $lnk.TargetPath = $Pyw; $lnk.Arguments = $arguments; $lnk.WorkingDirectory = $Root
  $lnk.IconLocation = "$env:SystemRoot\System32\shell32.dll,43"; $lnk.Description = $desc; $lnk.Save()
  if ($admin) { $b = [IO.File]::ReadAllBytes($path); $b[0x15] = $b[0x15] -bor 0x20; [IO.File]::WriteAllBytes($path, $b) }
}

if ($Mode -eq "desktop") {
  Step "Creating shortcuts"
  $vpn = Test-Path "$env:USERPROFILE\.edwin\node.json"
  Make-Shortcut "$([Environment]::GetFolderPath('Desktop'))\Edwin.lnk" "-m edwin tray --open" "Edwin" $vpn
  Make-Shortcut "$([Environment]::GetFolderPath('StartMenu'))\Programs\Edwin.lnk" "-m edwin tray --open" "Edwin" $vpn
  # older versions put a startup shortcut here; the tray's "Start at login" replaces it
  Remove-Item "$([Environment]::GetFolderPath('Startup'))\Edwin.lnk" -ErrorAction SilentlyContinue
  if ($vpn) { Say "The Edwin shortcut runs as administrator so WireGuard VPN switching works." "Yellow" }
  if ((Read-Host "Start Edwin automatically when you log in? (y/N)") -match "^[yY]") {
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
  $cfg = Get-Content "$env:USERPROFILE\.edwin\node-run.json" | ConvertFrom-Json
  $ble = if ($cfg.ble) { "--ble" } else { "" }
  schtasks /Create /F /TN "Edwin Node" /TR "`"$Pyw`" -m edwin node --server $($cfg.server) --token $($cfg.token) --name $($cfg.name) $ble" /SC ONLOGON /RL HIGHEST | Out-Null
  schtasks /Run /TN "Edwin Node" | Out-Null
  Say "Node running. Edit $env:USERPROFILE\.edwin\node.json to list your VPN profiles (INSTALL.md -> VPN)." "Green"
}

Say "`nDone. Run 'edwin doctor' any time to check everything:" "Green"
Say "  $VPy -m edwin doctor`n"
if ($Mode -eq "desktop" -and ((Read-Host "Launch Edwin now? (Y/n)") -notmatch "^[nN]")) { Start-Process $Pyw -ArgumentList "-m edwin tray --open" -WorkingDirectory $Root }
