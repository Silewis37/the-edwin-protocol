#!/usr/bin/env bash
# Edwin installer for macOS and Linux (desktop, server or node). Safe to re-run.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
OS="$(uname -s)"
c() { printf "\033[96m%s\033[0m\n" "$*"; }
ok() { printf "\033[92m%s\033[0m\n" "$*"; }
warn() { printf "\033[93m%s\033[0m\n" "$*"; }
step() { printf "\n\033[96m==> %s\033[0m\n" "$*"; }

# ./install.sh [desktop|server|node] [--quiet] [--launch] [--dev] [--port N]
#   --quiet   no questions (the Linux app packages use this; setup continues in the app)
#   --launch  start the app when done
#   --dev     a second copy to program yourself (e.g. the 'development' branch) next to your normal Edwin:
#             desktop mode, port 8751, its own "(Dev)" menu entry, never starts at login
MODE=""; QUIET=0; LAUNCH=0; DEV=0; PORT=""
prev=""
for arg in "$@"; do
  if [ "$prev" = "--port" ]; then PORT="$arg"; prev=""; continue; fi
  case "$arg" in --quiet) QUIET=1 ;; --launch) LAUNCH=1 ;; --dev) DEV=1 ;; --port) prev="--port" ;;
    desktop|server|node) MODE="$arg" ;; esac
done
APP_NAME="The E.D.W.I.N. Protocol"
SLUG="edwin"
if [ "$DEV" = 1 ]; then APP_NAME="$APP_NAME (Dev)"; SLUG="edwin-dev"; MODE="${MODE:-desktop}"; PORT="${PORT:-8751}"; fi
if [ -z "$MODE" ]; then
  c ""
  c "   THE E.D.W.I.N. PROTOCOL  -  installer"
  c "   ------------------------------------------------"
  echo "   1) Desktop   Edwin runs on this computer (voice, HUD, launcher)"
  echo "   2) Server    Always-on Edwin, reached from your other devices"
  echo "   3) Node      Lets a remote Edwin control this computer's VPN and sense your phones"
  read -rp "Choose 1, 2 or 3 [1]: " ch
  case "$ch" in 2) MODE=server ;; 3) MODE=node ;; *) MODE=desktop ;; esac
fi
ok "Installing Edwin ($MODE mode)…"

# ── Python ───────────────────────────────────────────────────────────
step "Checking for Python 3.10+"
PY=""
for cand in python3.12 python3.13 python3.11 python3.10 python3; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then PY="$cand"; break; fi
done
if [ -z "$PY" ]; then
  warn "Python 3.10+ not found — installing it."
  if [ "$OS" = "Darwin" ]; then
    if ! command -v brew >/dev/null; then
      /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
      eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || /usr/local/bin/brew shellenv)"
    fi
    brew install python@3.12
    PY="$(brew --prefix)/bin/python3.12"
  elif command -v apt-get >/dev/null; then
    sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip
    PY=python3
  elif command -v dnf >/dev/null; then sudo dnf install -y python3 python3-pip; PY=python3
  elif command -v pacman >/dev/null; then sudo pacman -S --noconfirm python python-pip; PY=python3
  else echo "Please install Python 3.10+ and re-run."; exit 1; fi
fi
ok "Using $($PY --version)"
if [ "$OS" = "Linux" ] && ! "$PY" -c "import venv, ensurepip" 2>/dev/null; then
  command -v apt-get >/dev/null && sudo apt-get install -y python3-venv
fi

# ── venv & packages ─────────────────────────────────────────────────
step "Creating Edwin's private Python environment (.venv)"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
VPY="$ROOT/.venv/bin/python"
"$VPY" -m pip install --upgrade pip wheel -q

step "Installing Edwin and its libraries (a few minutes the first time)"
"$VPY" -m pip install -e . -q
if [ "$MODE" = "node" ]; then
  "$VPY" -m pip install websockets bleak -q
else
  if [ "$OS" = "Linux" ] && command -v apt-get >/dev/null; then
    sudo apt-get install -y ffmpeg libsndfile1 iputils-ping >/dev/null 2>&1 || true
  fi
  "$VPY" -m pip install -r requirements.txt -q || "$VPY" -m pip install -r requirements.txt
  step "Installing the web browser engine Edwin uses"
  if [ "$OS" = "Linux" ]; then "$VPY" -m playwright install --with-deps chromium || "$VPY" -m playwright install chromium
  else "$VPY" -m playwright install chromium; fi
fi

if [ "$QUIET" = 1 ]; then
  ok "Setup continues in the app: add your Claude API key (or Local AI) in Settings when it opens."
else
  step "Configuration"
  [ -n "$PORT" ] && "$VPY" -m edwin settings set port "$PORT" >/dev/null
  "$VPY" -m edwin setup --mode "$MODE"
fi
if [ -n "$PORT" ]; then
  "$VPY" -m edwin settings set port "$PORT" >/dev/null
  warn "This copy uses port $PORT (http://localhost:$PORT) and its own data folder: $ROOT/data"
fi

# ── launchers / services ────────────────────────────────────────────
if [ "$MODE" = "desktop" ]; then
  step "Creating a launcher"
  if [ "$OS" = "Darwin" ]; then
    APP="$HOME/Applications/$([ "$DEV" = 1 ] && echo Edwin-Dev || echo Edwin).command"; mkdir -p "$HOME/Applications"
    printf '#!/bin/bash\ncd "%s" && exec "%s" -m edwin tray --open\n' "$ROOT" "$VPY" > "$APP"; chmod +x "$APP"
    ok "Launcher: $APP (drag it to your Dock)"
    a=n; [ "$DEV" = 1 ] || read -rp "Start Edwin automatically at login? (y/N): " a
    if [[ "$a" =~ ^[yY] ]]; then
      PL="$HOME/Library/LaunchAgents/com.edwin.assistant.plist"; mkdir -p "$(dirname "$PL")"
      cat > "$PL" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.edwin.assistant</string>
<key>ProgramArguments</key><array><string>$VPY</string><string>-m</string><string>edwin</string><string>tray</string></array>
<key>WorkingDirectory</key><string>$ROOT</string><key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
<key>StandardOutPath</key><string>$HOME/Library/Logs/edwin.log</string><key>StandardErrorPath</key><string>$HOME/Library/Logs/edwin.log</string>
</dict></plist>
EOF
      launchctl unload "$PL" 2>/dev/null || true; launchctl load "$PL"; ok "Edwin will start at login (http://localhost:8750)."
    fi
  else
    mkdir -p "$HOME/.local/share/applications"
    if [ "${EDWIN_PACKAGED:-}" = 1 ]; then : # the .deb already added the app to the menu
    else
    cat > "$HOME/.local/share/applications/$SLUG.desktop" <<EOF
[Desktop Entry]
Name=$APP_NAME
GenericName=AI assistant
Comment=Edwin, your personal AI assistant
StartupWMClass=edwin
Exec=$VPY -m edwin serve --app
Path=$ROOT
Icon=$ROOT/edwin/web/edwin.png
Terminal=false
Type=Application
Categories=Utility;
EOF
    ok "Added $APP_NAME to your applications menu."
    fi
    a=n; [ "$QUIET" = 1 ] || [ "$DEV" = 1 ] || read -rp "Start Edwin automatically at login? (y/N): " a
    if [[ "$a" =~ ^[yY] ]]; then
      mkdir -p "$HOME/.config/systemd/user"
      cat > "$HOME/.config/systemd/user/edwin.service" <<EOF
[Unit]
Description=Edwin assistant
[Service]
WorkingDirectory=$ROOT
ExecStart=$VPY -m edwin serve
Restart=on-failure
[Install]
WantedBy=default.target
EOF
      systemctl --user daemon-reload && systemctl --user enable --now edwin.service && ok "Edwin is running (http://localhost:8750)."
    fi
  fi
elif [ "$MODE" = "server" ]; then
  step "Installing Edwin as a system service"
  sudo tee /etc/systemd/system/edwin.service >/dev/null <<EOF
[Unit]
Description=Edwin assistant
After=network-online.target
Wants=network-online.target
[Service]
User=$USER
WorkingDirectory=$ROOT
ExecStart=$VPY -m edwin serve
Restart=always
RestartSec=5
[Install]
WantedBy=multi-user.target
EOF
  sudo systemctl daemon-reload && sudo systemctl enable --now edwin.service
  ok "Edwin service running on port $("$VPY" -c 'from edwin.config import load_settings;print(load_settings().port)')."
  read -rp "Set up free automatic HTTPS with Caddy for a domain you own? (y/N): " a
  if [[ "$a" =~ ^[yY] ]]; then
    read -rp "Domain (DNS must already point to this server), e.g. edwin.example.com: " DOM
    if command -v apt-get >/dev/null; then
      sudo apt-get install -y debian-keyring debian-archive-keyring apt-transport-https curl
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
      sudo apt-get update && sudo apt-get install -y caddy
    fi
    printf '%s {\n  encode gzip\n  reverse_proxy 127.0.0.1:8750\n}\n' "$DOM" | sudo tee /etc/caddy/Caddyfile >/dev/null
    "$VPY" -m edwin settings set host 127.0.0.1
    "$VPY" -m edwin settings set public_base_url "https://$DOM"
    sudo systemctl restart caddy edwin
    ok "Edwin is live at https://$DOM"
  fi
else
  step "Running the node at login"
  CFG="$HOME/.edwin/node-run.json"
  ARGS=$("$VPY" -c "import json;c=json.load(open('$CFG'));print(f\"--server {c['server']} --token {c['token']} --name {c['name']}\" + (' --ble' if c['ble'] else ''))")
  if [ "$OS" = "Darwin" ]; then
    PL="$HOME/Library/LaunchAgents/com.edwin.node.plist"
    cat > "$PL" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>com.edwin.node</string>
<key>ProgramArguments</key><array><string>/bin/sh</string><string>-c</string><string>exec "$VPY" -m edwin node $ARGS</string></array>
<key>RunAtLoad</key><true/><key>KeepAlive</key><true/></dict></plist>
EOF
    launchctl unload "$PL" 2>/dev/null || true; launchctl load "$PL"
  else
    mkdir -p "$HOME/.config/systemd/user"
    printf '[Unit]\nDescription=Edwin node\n[Service]\nExecStart=%s -m edwin node %s\nRestart=always\n[Install]\nWantedBy=default.target\n' "$VPY" "$ARGS" > "$HOME/.config/systemd/user/edwin-node.service"
    systemctl --user daemon-reload && systemctl --user enable --now edwin-node.service
  fi
  ok "Node running. List your VPN profiles in ~/.edwin/node.json (INSTALL.md → VPN)."
fi

ok "\nDone. Check everything any time with:  $VPY -m edwin doctor"
if [ "$MODE" = "desktop" ]; then
  if [ "$QUIET" = 1 ]; then a=n; [ "$LAUNCH" = 1 ] && a=y; else read -rp "Launch Edwin now? (Y/n): " a; fi
  [[ "$a" =~ ^[nN] ]] || (nohup "$VPY" -m edwin serve --app >/dev/null 2>&1 &)
fi
