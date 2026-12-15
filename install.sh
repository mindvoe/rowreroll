#!/data/data/com.termux/files/usr/bin/bash
# RowRoll installer for Termux.
# Usage (from the project folder, which contains pyproject.toml):
#   bash install.sh
#
# Installs Python/pip if needed, then `pip install -e .` (real `xpl` command).
# If pip fails (e.g. offline), falls back to an idempotent ~/.bashrc alias
# block. Safe to re-run: exactly one marked block is kept, and a successful
# pip install removes stale blocks so the alias can never shadow the
# installed `xpl` binary in new interactive shells.
set -e

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]:-$0}")" && pwd)"
BASHRC="$HOME/.bashrc"

step() {
    printf '▌ %s...\n' "$1"
}

# Remove any RowRoll block from ~/.bashrc: both the marked block written by
# this script (`# >>> RowRoll >>>` ... `# <<< RowRoll <<<`) and the legacy
# unmarked block (`# RowRoll` header + XPL_HOME export + alias line) from
# older `xpl alias` snippets. Returns 0 only if the file actually changed.
# Pure bash on purpose: Termux' awk binary crashes with stack corruption
# on some builds (verified on device 2026-12-16), so never depend on it.
remove_bashrc_block() {
    [ -f "$BASHRC" ] || return 1
    grep -qE '^# (>>> RowRoll >>>|RowRoll *)$' "$BASHRC" 2>/dev/null || return 1
    local tmp line skip=0 legacy=0
    tmp="$(mktemp)"
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        if [ "$skip" = "1" ]; then
            if [ "$line" = "# <<< RowRoll <<<" ]; then
                skip=0
            fi
            continue
        fi
        if [ "$legacy" = "1" ]; then
            case "$line" in
                export\ XPL_HOME=*) continue ;;
                alias\ xpl=*) legacy=0; continue ;;
                *) legacy=0 ;;
            esac
        fi
        case "$line" in
            "# >>> RowRoll >>>") skip=1; continue ;;
            "# RowRoll"|"# RowRoll "*) legacy=1; continue ;;
        esac
        printf '%s\n' "$line"
    done < "$BASHRC" > "$tmp" || { rm -f "$tmp"; return 1; }
    cp "$BASHRC" "$BASHRC.rowroll-bak" 2>/dev/null || true
    # Write through (not mv) so a symlinked ~/.bashrc (dotfiles setups)
    # stays a symlink and keeps its inode/permissions; the .rowroll-bak
    # copy above covers a failure mid-write.
    cat "$tmp" > "$BASHRC" || { rm -f "$tmp"; return 1; }
    rm -f "$tmp"
}

# --- Shared storage permission (only needed for Download bundle exports) ---
# Not fatal: the app falls back to ~/.xpl_profiles/exports/ without it, so a
# fresh clone can install first and grant storage whenever convenient.
if [ ! -d "$HOME/storage" ]; then
    echo "▌ Shared storage not granted yet (optional, not blocking install)."
    echo "  Bundle exports will fall back to ~/.xpl_profiles/exports/ until"
    echo "  you run this once and approve the system dialog:"
    echo "    termux-setup-storage"
fi

# --- Python + pip -------------------------------------------------------
# Termux ships pip as the separate `python-pip` package (--without-ensurepip),
# so install both when either is missing. If python3+pip already work, `pkg`
# is not needed at all (also keeps this script runnable off-Termux).
if ! command -v python3 >/dev/null 2>&1 || ! python3 -m pip --version >/dev/null 2>&1; then
    if command -v pkg >/dev/null 2>&1; then
        step "Installing Python and pip"
        if ! pkg install -y python python-pip; then
            # Stale indexes / rotated mirrors break the first install on
            # older Termux bootstraps; refresh once and retry before giving up.
            echo "▌ pkg install failed; running pkg update and retrying..."
            pkg update -y
            pkg install -y python python-pip
        fi
    else
        echo "▌ Python 3.10+ with pip not found and 'pkg' is unavailable."
        echo "  Install Python 3.10+ and pip with your package manager, then run:"
        echo "    python3 -m pip install -e \"$SCRIPT_DIR\""
        exit 1
    fi
fi

# --- Install RowRoll (provides the `xpl` command) -----------------------
# Run pip quietly for deterministic tidy output on any pip/setuptools
# version: no "Requirement already satisfied" flood, no pip upgrade
# notice, and no setuptools editable BuildBackendWarning block (it fires
# for editable installs from the project root; recent pip relays it even
# at -q. PYTHONWARNINGS scoped to this command suppresses exactly that
# warning class — verified on device; real errors still print).
# Note: a clean cwd cannot help here — PEP 517 backends always build
# with cwd = project root.
pip_install_editable() {
    PYTHONWARNINGS=ignore::UserWarning python3 -m pip install -q --disable-pip-version-check "$@"
}

step "Installing RowRoll (editable) into Termux Python"
PIP_OK=""
if pip_install_editable -e "$SCRIPT_DIR"; then
    PIP_OK=1
elif pip_install_editable --break-system-packages -e "$SCRIPT_DIR"; then
    # PEP 668 externally-managed environments refuse the plain install.
    PIP_OK=1
    echo "▌ Installed on retry with --break-system-packages."
fi

if [ -n "$PIP_OK" ]; then
    # A leftover .bashrc alias would shadow the installed `xpl` binary in
    # every new interactive shell — remove stale blocks from earlier setups.
    if remove_bashrc_block; then
        echo "▌ Removed stale RowRoll alias from ~/.bashrc."
    fi
    echo "▌ Installed: xpl command is available (open a new Termux session)."

    # --- Verify ----------------------------------------------------------
    hash -r 2>/dev/null || true
    if command -v xpl >/dev/null 2>&1; then
        if xpl --help >/dev/null 2>&1; then
            echo "▌ Verified: xpl responds."
        else
            echo "▌ xpl found but --help failed; run 'xpl doctor' in a new session for details."
        fi
    elif [ -n "${PREFIX:-}" ] && [ -x "$PREFIX/bin/xpl" ]; then
        if "$PREFIX/bin/xpl" --help >/dev/null 2>&1; then
            echo "▌ Verified: $PREFIX/bin/xpl responds."
        else
            echo "▌ $PREFIX/bin/xpl found but --help failed; run 'xpl doctor' in a new session."
        fi
    else
        echo "▌ xpl not on PATH yet in this shell; open a new Termux session."
    fi
else
    echo "▌ pip install failed (offline?). Falling back to a ~/.bashrc alias..."
    echo "  (pip details above; to debug manually run: python3 -m pip install -e \"$SCRIPT_DIR\")"
    # The alias runs `python3 -m xpl_manager`, which needs `rich` importable;
    # try to install it on its own so the fallback can actually start.
    python3 -m pip install rich >/dev/null 2>&1 \
        || python3 -m pip install --break-system-packages rich >/dev/null 2>&1 \
        || true
    touch "$BASHRC"
    remove_bashrc_block || true
    {
        echo ""
        echo "# >>> RowRoll >>>"
        printf 'export XPL_HOME="%s"\n' "$SCRIPT_DIR"
        printf '%s\n' "alias xpl='PYTHONPATH=\"\$XPL_HOME\${PYTHONPATH:+:\$PYTHONPATH}\" python3 -m xpl_manager'"
        echo "# <<< RowRoll <<<"
    } >> "$BASHRC"
    # Verify the fallback the same way the alias would run it (aliases are
    # not expanded in this non-interactive shell, so test the command itself).
    if PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 -m xpl_manager --help >/dev/null 2>&1; then
        echo "  Fallback alias verified (xpl_manager starts from $SCRIPT_DIR)."
    else
        echo "  WARNING: alias added but xpl_manager does not start yet (missing"
        echo "  dependency such as 'rich' while offline?). When back online run:"
        echo "    python3 -m pip install rich"
    fi
    echo "  Run: source ~/.bashrc"
fi

echo ""
echo "▌ Done. Next steps in a new Termux session:"
echo "    xpl doctor    # verify su, database, targets"
echo "    xpl           # open RowRoll"
