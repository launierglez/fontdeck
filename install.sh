#!/bin/sh
# FontDeck one-line runner & user installer (POSIX sh: Linux, BSD/Unix, macOS)
# Usage:
#   Run once (no permanent install):
#     curl -fsSL https://raw.githubusercontent.com/launierglez/fontdeck/main/install.sh | sh
#   Install permanently to ~/.local/bin/fontdeck:
#     curl -fsSL https://raw.githubusercontent.com/launierglez/fontdeck/main/install.sh | sh -s -- --install-bin

set -eu

REPO_SLUG="${FONTDECK_REPO:-launierglez/fontdeck}"
BRANCH="${FONTDECK_BRANCH:-main}"
TARBALL_URL="https://github.com/${REPO_SLUG}/archive/refs/heads/${BRANCH}.tar.gz"

INSTALL_BIN=0
PASS_ARGS=""

for arg in "$@"; do
    case "$arg" in
        --install-bin)
            INSTALL_BIN=1
            ;;
        *)
            PASS_ARGS="${PASS_ARGS} $(printf '%s' "$arg" | sed "s/'/'\\\\''/g; s/^/'/; s/\$/'/")"
            ;;
    esac
done

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required to run FontDeck." >&2
    exit 1
fi

download_tarball() {
    dest="$1"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$TARBALL_URL" -o "$dest"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$dest" "$TARBALL_URL"
    else
        python3 -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])" "$TARBALL_URL" "$dest"
    fi
}

if [ "$INSTALL_BIN" -eq 1 ]; then
    APP_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/fontdeck"
    BIN_DIR="$HOME/.local/bin"
    TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/fontdeck.XXXXXX")"
    trap 'rm -rf "$TMP_DIR"' EXIT INT TERM

    echo "Downloading FontDeck from ${REPO_SLUG} (${BRANCH})..."
    download_tarball "$TMP_DIR/fontdeck.tar.gz"
    tar -xzf "$TMP_DIR/fontdeck.tar.gz" -C "$TMP_DIR"
    SRC_ROOT="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)"

    rm -rf "$APP_HOME"
    mkdir -p "$APP_HOME" "$BIN_DIR"
    cp -R "$SRC_ROOT/src/fontdeck" "$APP_HOME/"

    cat > "$BIN_DIR/fontdeck" <<EOF
#!/bin/sh
PYTHONPATH="$APP_HOME\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m fontdeck "\$@"
EOF
    chmod +x "$BIN_DIR/fontdeck"

    echo "Installed FontDeck to $BIN_DIR/fontdeck"
    case ":$PATH:" in
        *":$BIN_DIR:"*)
            echo "Run 'fontdeck' to launch the interactive TUI."
            ;;
        *)
            echo "Note: Add $BIN_DIR to your PATH (e.g., export PATH=\"\$HOME/.local/bin:\$PATH\")."
            ;;
    esac
    exit 0
fi

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/fontdeck.XXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT INT TERM

download_tarball "$TMP_DIR/fontdeck.tar.gz"
tar -xzf "$TMP_DIR/fontdeck.tar.gz" -C "$TMP_DIR"
SRC_ROOT="$(find "$TMP_DIR" -mindepth 1 -maxdepth 1 -type d | head -n 1)"

# Reattach /dev/tty when invoked via pipe (curl ... | sh) so curses TUI works!
if [ -r /dev/tty ] && [ ! -t 0 ]; then
    eval "PYTHONPATH=\"$SRC_ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}\" python3 -m fontdeck ${PASS_ARGS} < /dev/tty"
else
    eval "PYTHONPATH=\"$SRC_ROOT/src\${PYTHONPATH:+:\$PYTHONPATH}\" python3 -m fontdeck ${PASS_ARGS}"
fi
