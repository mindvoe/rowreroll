"""Configuration constants and paths for XPL Profile Manager."""

import os
from pathlib import Path
from typing import Final

# Package constants
PACKAGE_NAME: Final[str] = "com.ggv.roworldsea.website"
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

# Version info
VERSION: Final[str] = "2.2.1"
APP_NAME: Final[str] = "XPL Profile Manager"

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
