#!/data/data/com.termux/files/usr/bin/bash
# RowRoll installer for Termux.
# Usage (from the project folder, which contains pyproject.toml):
#   bash install.sh
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

step() {
    printf '[*] %s...\n' "$1"
}

# --- Shared storage permission (needed for Download bundle exports) ---
if [ ! -d "$HOME/storage" ]; then
    echo "▌ Shared storage permission not granted yet."
    echo "  Run this once, approve the system dialog, then rerun install.sh:"
    echo "    termux-setup-storage"
    exit 1
fi

# --- Python + pip -------------------------------------------------------
if command -v pkg >/dev/null 2>&1; then
    step "Installing Python and pip"
    pkg install -y python python-pip
else
    echo "▌ 'pkg' not found (this installer targets Termux)."
    echo "  Install Python 3.10+ and pip with your package manager, then run:"
    echo "    python3 -m pip install -e \"$SCRIPT_DIR\""
    exit 1
fi

# --- Install RowRoll (provides the `xpl` command) -----------------------
step "Installing RowRoll (editable) into Termux Python"
if python3 -m pip install -e "$SCRIPT_DIR"; then
    echo "▌ Installed: xpl command is available (open a new Termux session)."
else
    echo "▌ pip install failed (offline?). Falling back to a ~/.bashrc alias..."
    {
        echo ""
        echo "# RowRoll"
        printf 'export XPL_HOME="%s"\n' "$SCRIPT_DIR"
        printf '%s\n' "alias xpl='PYTHONPATH=\"\$XPL_HOME\${PYTHONPATH:+:\$PYTHONPATH}\" python3 -m xpl_manager'"
    } >> "$HOME/.bashrc"
    echo "  Fallback alias added to ~/.bashrc. Run: source ~/.bashrc"
fi

# --- Verify --------------------------------------------------------------
if command -v xpl >/dev/null 2>&1; then
    if xpl --help >/dev/null 2>&1; then
        echo "▌ Verified: xpl responds."
    else
        echo "▌ xpl found but --help failed; run 'xpl doctor' in a new session for details."
    fi
else
    echo "▌ xpl not on PATH yet in this shell; open a new Termux session."
fi

echo ""
echo "▌ Done. Next steps in a new Termux session:"
echo "    xpl doctor    # verify su, database, targets"
echo "    xpl           # open RowRoll"
