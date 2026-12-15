"""Configuration constants and paths for RowRoll."""

import os
from pathlib import Path
from typing import Final

# Package constants. The game ships in two identical variants/channels:
# the direct `.website` build and the Play Store `.aos` build. Which one(s)
# are installed varies per device, so targets are auto-detected at runtime
# (see database.target_packages) and overrides are read from the environment:
#   $XPL_PACKAGE_NAME  single explicit target package (highest priority)
PACKAGE_NAME: Final[str] = "com.ggv.roworldsea.website"  # primary/default
KNOWN_PACKAGES: Final[tuple[str, ...]] = (
    "com.ggv.roworldsea.website",
    "com.ggv.roworldsea.aos",
)
XPL_PACKAGE: Final[str] = "eu.faircode.xlua"

# --- XPL database location -------------------------------------------------
# XPrivacyLua creates /data/misc/xplex-<random-uuid>/xlua.db. The UUID is
# generated per install/device, so NO concrete xplex-<uuid> path may ever be
# hard-coded here. Resolution (see database.get_db_path):
#   1. $XPL_DB_PATH  exact xlua.db file (or a directory containing it / an
#                    xplex-* dir) — highest priority, either platform.
#   2. $XPL_DB_DIR   directory to search: an xplex-<uuid> dir itself, or a
#                    parent containing xplex-*/xlua.db.
#   3. Auto-discovery: newest /data/misc/xplex-*/xlua.db (Android) or the
#      newest xplex-*/xlua.db under the Windows search roots below.
#   XPL_PROFILES_DIR -> profiles directory
DB_FILENAME: Final[str] = "xlua.db"
DB_DIR_ANDROID: Final[str] = "/data/misc"
DB_GLOB_ANDROID: Final[str] = "/data/misc/xplex-*/xlua.db"


def windows_db_search_roots() -> list[Path]:
    """Directories scanned (top level) for ``xplex-*/xlua.db`` on Windows."""
    return [
        Path.home() / "Documents" / "androidgamespoof",
        Path.home() / "Documents",
    ]

# Profiles directory
PROFILES_DIR: Final[Path] = Path(os.environ.get("XPL_PROFILES_DIR", "") or (Path.home() / ".xpl_profiles"))

# Safety: an auto-snapshot of the current DB settings is taken before every
# apply/regen; only the newest N snapshots are kept (older ones are pruned).
AUTO_SNAPSHOT_KEEP: Final[int] = 5

# Regen profiles accumulate one per reroll; after each successful regen only
# the newest N are kept (older superseded identities are pruned, with a
# printed note). Override with $XPL_REGEN_KEEP (0 = keep none, always >= 0).
try:
    REGEN_KEEP: Final[int] = max(0, int(os.environ.get("XPL_REGEN_KEEP", "20")))
except ValueError:
    REGEN_KEEP = 20

# Version info
VERSION: Final[str] = "2.5.4"
APP_NAME: Final[str] = "RowRoll"

# Shell paths
TERMUX_BIN: Final[str] = "/data/data/com.termux/files/usr/bin"
SYSTEM_BIN: Final[str] = "/system/bin"

# Guest cache paths (only files/dirs belonging to the guest/RiverSDK login flow).
# Deliberately narrow: game databases/assets are never deleted wholesale.
GUEST_PREFS_TO_DELETE: Final[list[str]] = [
    "RIVERSDK_LOGIN_SP_STORAGE.xml",
    "RIVERSDK_REALITIME_LOGIN_SP_STORAGE.xml",
    "RIVERSDK_GLOBAL_LOGIN_SP_STORAGE.xml",
]

GUEST_PREF_PATTERNS: Final[list[str]] = [
    "*RIVERSDK*",
    "*RiverSDK*",
    "*LOGIN*",
    "*GUEST*",
]

GUEST_DBS_TO_DELETE: Final[list[str]] = [
    "RiverSDK*",
    "River*",
    "WebOperations*",
]

GUEST_DIRS_TO_DELETE: Final[list[str]] = [
    "app_webview",
    "river_sdk",
    "river_logs",
    "WebView",
    "cache",
    "code_cache",
    "no_backup",
]

# Color theme (MiTool-inspired)
ORANGE: Final[str] = "bold color(208)"
WHITE: Final[str] = "bold white"
DIM: Final[str] = "dim"
RED: Final[str] = "bold red"
GREEN: Final[str] = "bold green"
CYAN: Final[str] = "bold cyan"
YELLOW: Final[str] = "bold yellow"
MAGENTA: Final[str] = "bold magenta"

# UI marker: MiTool-style left bar used for headers/sections/prompts.
MARKER: Final[str] = "▌"
