#!/usr/bin/env bash
# Per-user install: private virtualenv, launcher in ~/.local/bin, menu entry.
# Usage: ./packaging/install.sh [--with-ns2 | --uninstall]
#   --with-ns2   also set up ns2 and nam in a container (needs podman or docker)
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/ns2gen"
BIN_DIR="$HOME/.local/bin"
DESK_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps"

ours() { grep -q "ns2gen launcher" "$1" 2>/dev/null; }

case "${1:-}" in ""|--with-ns2|--uninstall) ;; *) echo "Unknown option: $1"; exit 1 ;; esac

if [[ "${1:-}" == "--uninstall" ]]; then
    for f in ns nam; do if ours "$BIN_DIR/$f"; then rm -f "$BIN_DIR/$f"; fi; done
    rm -rf "$APP_DIR" "$BIN_DIR/ns2gen" "$DESK_DIR/ns2gen.desktop" "$ICON_DIR/ns2gen.svg"
    echo "ns2gen removed. The ns2 image, if you built it: podman rmi localhost/ns2gen-run (or docker rmi)."
    exit 0
fi

command -v python3 >/dev/null || { echo "python3 not found"; exit 1; }
python3 -c "import sys; sys.exit(sys.version_info < (3, 8))" || { echo "ns2gen needs Python 3.8 or newer."; exit 1; }
if ! python3 -c "import tkinter" 2>/dev/null; then
    cat <<'EOF'
Tkinter is missing. Install it first:
  Debian/Ubuntu: sudo apt install python3-tk python3-venv
  Fedora:        sudo dnf install python3-tkinter
  Arch:          sudo pacman -S tk
  openSUSE:      sudo zypper install python3-tk
EOF
    exit 1
fi

if [[ "${1:-}" == "--with-ns2" ]]; then
    if command -v podman >/dev/null; then engine=podman
    elif command -v docker >/dev/null; then engine=docker
    else
        cat <<'EOF'
podman is missing. Install it first:
  Debian/Ubuntu: sudo apt install podman
  Fedora:        sudo dnf install podman
  Arch:          sudo pacman -S podman
No podman package on your release (such as Ubuntu 20.04)? Install Docker instead:
  Debian/Ubuntu: sudo apt install docker.io
  Your user must be allowed to run docker. Check with: docker ps
EOF
        exit 1
    fi
    for f in ns nam; do
        if [[ -e "$BIN_DIR/$f" ]] && ! ours "$BIN_DIR/$f"; then
            echo "$BIN_DIR/$f already exists and is not from ns2gen. Move it away first."
            exit 1
        fi
    done
fi

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESK_DIR" "$ICON_DIR"
python3 -m venv "$APP_DIR/venv" || { echo "venv failed (Debian/Ubuntu: sudo apt install python3-venv)"; exit 1; }
"$APP_DIR/venv/bin/pip" install --quiet --upgrade "$SRC"

ln -sf "$APP_DIR/venv/bin/ns2gen" "$BIN_DIR/ns2gen"
cp "$SRC/packaging/ns2gen.svg" "$ICON_DIR/ns2gen.svg"
sed "s|^Exec=.*|Exec=env PATH=$BIN_DIR:/usr/local/bin:/usr/bin:/bin $APP_DIR/venv/bin/ns2gen|" "$SRC/packaging/ns2gen.desktop" > "$DESK_DIR/ns2gen.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$DESK_DIR" || true

if [[ "${1:-}" == "--with-ns2" ]]; then
    echo "Building the ns2 and nam image (downloads Ubuntu 22.04 and its ns2 and nam packages)..."
    "$engine" build -t localhost/ns2gen-run -f "$SRC/packaging/ns2/Containerfile" "$SRC/packaging/ns2"
    install -m755 "$SRC/packaging/ns2/ns" "$SRC/packaging/ns2/nam" "$BIN_DIR/"
    echo "ns and nam installed in $BIN_DIR."
fi

echo "Installed. Run 'ns2gen' (make sure $BIN_DIR is in your PATH) or use the app menu."
