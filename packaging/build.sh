#!/usr/bin/env bash
# Builds the downloadable apps into dist/:
#   The-EDWIN-Protocol-Setup.exe     Windows 10/11 installer (NSIS; built here on Linux with makensis)
#   the-edwin-protocol_all.deb       Ubuntu / Debian / Mint / Pop!_OS (double-click to install)
#   The-EDWIN-Protocol-Linux.run     any Linux (chmod +x, then run)
#   The-EDWIN-Protocol-Update.zip    what installed copies download to update themselves
# Needs: git, makensis (apt install nsis), dpkg-deb. GitHub Actions runs this on every version tag.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' edwin/__init__.py)"
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$DIST"
echo "Building The E.D.W.I.N. Protocol $VERSION"

# ── the program files (what git tracks, minus tests and docs) ──
PAY="$WORK/payload"
mkdir -p "$PAY"
# (server-deployment files, examples and the Mac launcher aren't needed by the desktop apps)
git ls-files -z --cached --others --exclude-standard \
  | grep -zv -E '^(tests/|docs/|\.github/|packaging/|dist/|deploy/|examples/|Dockerfile$|docker-compose\.yml$|Install-Edwin\.command$)' \
  | xargs -0 -I{} sh -c 'mkdir -p "$1/$(dirname "$2")" && cp -p "$2" "$1/$2"' _ "$PAY" {}
chmod +x "$PAY/install.sh" "$PAY/scripts/install.sh"

# ── Windows ──
if command -v makensis >/dev/null; then
  mkdir -p "$WORK/win"
  cp packaging/windows/edwin.nsi "$WORK/win/"
  cp -r "$PAY" "$WORK/win/payload"
  makensis -V2 -DVERSION="$VERSION" -DOUTFILE="$DIST/The-EDWIN-Protocol-Setup.exe" "$WORK/win/edwin.nsi"
  echo "  ✔ dist/The-EDWIN-Protocol-Setup.exe"
else
  echo "  ✘ makensis not found (apt install nsis) — skipped the Windows installer"
fi

# ── Debian / Ubuntu ──
DEB="$WORK/deb"
mkdir -p "$DEB/DEBIAN" "$DEB/opt/the-edwin-protocol" "$DEB/usr/bin" "$DEB/usr/share/applications" \
         "$DEB/usr/share/icons/hicolor/512x512/apps" "$DEB/usr/share/pixmaps"
cp -r "$PAY/." "$DEB/opt/the-edwin-protocol/"
install -m 755 packaging/linux/the-edwin-protocol "$DEB/usr/bin/the-edwin-protocol"
cp edwin/web/edwin.png "$DEB/usr/share/icons/hicolor/512x512/apps/the-edwin-protocol.png"
cp edwin/web/edwin.png "$DEB/usr/share/pixmaps/the-edwin-protocol.png"
cat > "$DEB/usr/share/applications/the-edwin-protocol.desktop" <<EOF
[Desktop Entry]
Name=The E.D.W.I.N. Protocol
GenericName=AI assistant
Comment=Edwin, your personal AI assistant
Exec=the-edwin-protocol
Icon=the-edwin-protocol
Terminal=false
Type=Application
Categories=Utility;Office;
Keywords=Edwin;assistant;AI;Jarvis;voice;
StartupWMClass=edwin
EOF
SIZE="$(du -sk "$DEB/opt" | cut -f1)"
cat > "$DEB/DEBIAN/control" <<EOF
Package: the-edwin-protocol
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-venv, python3-pip
Recommends: ffmpeg, libsndfile1, git
Installed-Size: $SIZE
Maintainer: Silewis37 <noreply@github.com>
Homepage: https://github.com/Silewis37/the-edwin-protocol
Description: The E.D.W.I.N. Protocol - Edwin, your personal AI assistant
 A J.A.R.V.I.S.-style assistant with voice, a HUD, phone calls and texts, local AI
 (Ollama) and Claude. The first launch sets up Edwin's Python libraries in your
 home folder (a few minutes, needs internet); your data stays there.
EOF
find "$DEB/opt" -type d -exec chmod 755 {} +
find "$DEB/opt" -type f -exec chmod u+rw,go+r {} +
dpkg-deb --root-owner-group -Zxz --build "$DEB" "$DIST/the-edwin-protocol_all.deb" >/dev/null
echo "  ✔ dist/the-edwin-protocol_all.deb"

# ── any Linux: a self-extracting installer ──
tar czf "$WORK/payload.tgz" -C "$PAY" .
cat > "$DIST/The-EDWIN-Protocol-Linux.run" <<'EOF'
#!/bin/sh
# The E.D.W.I.N. Protocol — Linux installer. Run:  chmod +x The-EDWIN-Protocol-Linux.run && ./The-EDWIN-Protocol-Linux.run
# Installs to ~/.local/share/the-edwin-protocol (no admin needed except for a few system libraries), adds Edwin to
# your applications menu and starts him. Running a newer one later updates Edwin and keeps your data.
# Options: --extract-only (just unpack)   --dir <folder> (install somewhere else)
set -e
DIR="${XDG_DATA_HOME:-$HOME/.local/share}/the-edwin-protocol"; ONLY=0
while [ $# -gt 0 ]; do case "$1" in --extract-only) ONLY=1 ;; --dir) shift; DIR="$1" ;; esac; shift; done
echo "Installing The E.D.W.I.N. Protocol into $DIR"
mkdir -p "$DIR"
LINE=$(awk '/^__PAYLOAD_BELOW__$/{print NR + 1; exit 0}' "$0")
tail -n +"$LINE" "$0" | tar xzf - -C "$DIR"
chmod +x "$DIR/install.sh" "$DIR/scripts/install.sh"
[ "$ONLY" = 1 ] && { echo "Unpacked. Run $DIR/install.sh to finish."; exit 0; }
cd "$DIR" && exec ./scripts/install.sh desktop --quiet --launch
__PAYLOAD_BELOW__
EOF
cat "$WORK/payload.tgz" >> "$DIST/The-EDWIN-Protocol-Linux.run"
chmod +x "$DIST/The-EDWIN-Protocol-Linux.run"
echo "  ✔ dist/The-EDWIN-Protocol-Linux.run"

# ── the update package: the whole program at this version, which installed copies download to update themselves
#    (from the public releases repository, so no GitHub sign-in is needed) ──
#    Same files as the installers (no tests, packaging or development files).
python3 - "$PAY" "$DIST/The-EDWIN-Protocol-Update.zip" "the-edwin-protocol-$VERSION" <<'PY'
import os, sys, zipfile
src, out, top = sys.argv[1:4]
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for d, _, files in os.walk(src):
        for f in sorted(files):
            full = os.path.join(d, f)
            z.write(full, os.path.join(top, os.path.relpath(full, src)))
PY
echo "  ✔ dist/The-EDWIN-Protocol-Update.zip"

# ── checksums, so a download can be checked against the release (Windows: Get-FileHash <file>) ──
( cd "$DIST" && rm -f SHA256SUMS.txt && sha256sum The-EDWIN-Protocol-Setup.exe the-edwin-protocol_all.deb \
    The-EDWIN-Protocol-Linux.run The-EDWIN-Protocol-Update.zip 2>/dev/null > SHA256SUMS.txt || true )
echo "  ✔ dist/SHA256SUMS.txt"
ls -lh "$DIST"
