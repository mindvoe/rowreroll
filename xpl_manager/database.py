"""Database operations for RowRoll.

Two backends share one API:

* **Android/Termux** — commands run through ``su -c "sqlite3 …"``.
* **Windows (dev)** — the copied ``xlua.db`` file is opened directly with the
  stdlib ``sqlite3`` module, so local inspection/backup works without root.

All SQL string interpolation goes through :func:`sql_literal` and all profile
names/setting keys are validated, so a malicious imported profile cannot
inject SQL or escape the profiles directory.
"""

import json
import logging
from contextlib import closing
import os
import platform
import re
import shlex
import shutil
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import (
    DB_DIR_ANDROID,
    DB_FILENAME,
    DB_GLOB_ANDROID,
    KNOWN_PACKAGES,
    PACKAGE_NAME,
    PROFILES_DIR,
    REGEN_KEEP,
    windows_db_search_roots,
)
from .hooks import ACTIVE_PROFILE_KEYS, HOOK_TO_SETTING
from .models import Profile
from .terminal import restore_terminal

logger = logging.getLogger(__name__)

# Profile names become file names: allow only a safe, portable charset.
PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# XPL setting keys look like "device.model" / "cell.unique.imei.1".
SETTING_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# Android package names: dot-separated segments starting with a letter.
PACKAGE_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")


class DatabaseError(Exception):
    """Raised for database / profile-store failures (user-facing message)."""


def is_windows() -> bool:
    return platform.system() == "Windows"


def validate_profile_name(name: str) -> str:
    """Validate a profile name used as ``<name>.json``. Returns it or raises."""
    if not name or not PROFILE_NAME_RE.match(name) or ".." in name:
        raise DatabaseError(
            f"Invalid profile name {name!r}: use 1-64 characters of letters, "
            "digits, '.', '_' or '-' and no '..'"
        )
    return name


def validate_settings(settings: dict[str, str]) -> dict[str, str]:
    """Coerce and validate a settings dict (keys restricted, values stringified)."""
    out: dict[str, str] = {}
    for key, value in settings.items():
        if not SETTING_KEY_RE.match(str(key)):
            raise DatabaseError(f"Invalid setting key {key!r}")
        out[str(key)] = "" if value is None else str(value)
    return out


def sql_literal(value: Any) -> str:
    """Quote a value as a SQL string literal (single quotes doubled)."""
    return "'" + str(value).replace("'", "''") + "'"


def run_root(cmd: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    """Execute a command as root via ``su`` (Android/Termux only).

    Returns the completed process; callers should use ``.stdout``/``.returncode``.
    """
    if is_windows():
        raise DatabaseError("Root (su) commands require Android/Termux; not available on Windows")
    try:
        result = subprocess.run(
            ["su", "-c", cmd], capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError as exc:
        raise DatabaseError("`su` not found — run this inside Termux with root access") from exc
    except subprocess.TimeoutExpired as exc:
        raise DatabaseError(f"Command timed out: {cmd[:80]}") from exc
    finally:
        # Magisk `su` can leave the tty in raw mode (OPOST/ONLCR off, echo/
        # canonical off) — notably when the command kills su's own shell via
        # `pkill -9 -f <package>`. Restore cooked mode before returning so
        # subsequent prints start at column 0 instead of shifting right by
        # the previous line's length.
        restore_terminal()
    if result.returncode not in (0, 1, 255):
        logger.debug("run_root rc=%s cmd=%s stderr=%s", result.returncode, cmd[:80], result.stderr.strip())
    return result


def probe_root(timeout: int = 15) -> str | None:
    """Probe whether `su` actually grants root, by running `id` as root.

    Returns the `id` output on success (it contains ``uid=0`` and usually a
    SELinux ``context=…`` identifying the root solution, e.g.
    ``u:r:magisk:s0``), or None when su is missing, denied, or times out
    (e.g. a grant prompt nobody answered). Checking only that the `su`
    binary exists would overclaim "root available" on setups where the
    binary is present but the grant is not (APatch/KernelSU/denied Magisk).
    """
    try:
        result = run_root("id", timeout=timeout)
    except DatabaseError:
        return None
    out = (result.stdout or "").strip()
    return out if result.returncode == 0 and "uid=0" in out else None


# ---------------------------------------------------------------------------
# Database path resolution.
#
# XPrivacyLua stores its DB at /data/misc/xplex-<random-uuid>/xlua.db; the
# UUID differs on every install/device, so a concrete path must never be
# hard-coded. Resolution order:
#   1. $XPL_DB_PATH  exact xlua.db file, or a directory (xplex-<uuid> dir or
#                    a parent containing xplex-*/xlua.db)
#   2. $XPL_DB_DIR   directory to search (same dir semantics)
#   3. Auto-discovery of the *newest* matching xlua.db (multiple installs /
#      leftovers: the most recently modified one wins, ties broken by path).
# Successful auto-discovery is cached for the process so we do not spawn a
# fresh `su` probe for every query. Env overrides are re-read on every call
# and never cached, so tests/users can change them live.
# ---------------------------------------------------------------------------

_resolved_db_path: tuple[str, str] | None = None  # (path, source)


def clear_db_path_cache() -> None:
    """Forget a cached auto-discovered path (tests / after reinstall)."""
    global _resolved_db_path
    _resolved_db_path = None


def _db_not_found(searched: list[str]) -> DatabaseError:
    if is_windows():
        hint = (
            "Copy xlua.db here or point XPL_DB_PATH at it, e.g. "
            r"set XPL_DB_PATH=C:\path\to\xplex-<uuid>\xlua.db"
        )
    else:
        hint = (
            "Is XPrivacyLua installed and has it created its database yet? "
            "Find it with: su -c 'ls /data/misc/xplex-*/xlua.db', or set "
            "XPL_DB_PATH=/data/misc/xplex-<uuid>/xlua.db"
        )
    return DatabaseError(
        "XPL database (xlua.db) not found. Searched: " + "; ".join(searched) + f". {hint}"
    )


def _pick_newest(paths: list[Path]) -> Path | None:
    """Newest file by mtime; path name breaks ties deterministically."""
    existing = [p for p in paths if p.is_file()]
    if not existing:
        return None

    def key(p: Path) -> tuple[float, str]:
        try:
            mtime = p.stat().st_mtime
        except OSError:
            mtime = 0.0
        return (mtime, str(p))

    return max(existing, key=key)


def _windows_candidates(roots: list[Path]) -> list[Path]:
    out: list[Path] = []
    for root in roots:
        if root.is_file() and root.name == DB_FILENAME:
            out.append(root)
        elif root.is_dir():
            direct = root / DB_FILENAME
            if direct.is_file():
                out.append(direct)
            out.extend(root.glob(f"xplex-*/{DB_FILENAME}"))
    return out


def find_windows_db(roots: list[Path] | None = None) -> Path | None:
    """Newest ``xplex-*/xlua.db`` under ``roots`` (default: config roots)."""
    return _pick_newest(_windows_candidates(windows_db_search_roots() if roots is None else roots))


def _resolve_windows_from_env(env_value: str, source: str) -> str:
    candidate = Path(env_value).expanduser()
    if candidate.is_dir():
        found = find_windows_db([candidate])
        if found is not None:
            return str(found)
        raise _db_not_found([f"{candidate} (via {source})", f"{candidate}\\xplex-*\\{DB_FILENAME}"])
    if candidate.is_file():
        return str(candidate)
    raise _db_not_found([f"{candidate} (via {source})"])


def _android_test_file(path: str) -> bool:
    return run_root(f"test -f {shlex.quote(path)}", timeout=10).returncode == 0


def _android_ls_newest(shell_pattern: str) -> str | None:
    """First (newest) line of ``ls -t <pattern>`` run as root, or None."""
    result = run_root(f"ls -t {shell_pattern} 2>/dev/null | head -1", timeout=10)
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return lines[0] if lines else None


def _resolve_android_dir(directory: str, source: str) -> str:
    base = directory.rstrip("/")
    direct = f"{base}/{DB_FILENAME}"
    if _android_test_file(direct):
        return direct
    found = _android_ls_newest(f"{shlex.quote(base)}/xplex-*/{DB_FILENAME}")
    if found:
        return found
    raise _db_not_found([direct, f"{base}/xplex-*/{DB_FILENAME} (via {source})"])


def _resolve_from_env() -> tuple[str, str] | None:
    """(path, source) from XPL_DB_PATH / XPL_DB_DIR, or None if neither is set."""
    env_path = os.environ.get("XPL_DB_PATH", "").strip()
    env_dir = os.environ.get("XPL_DB_DIR", "").strip()
    if is_windows():
        if env_path:
            return _resolve_windows_from_env(env_path, "XPL_DB_PATH"), "XPL_DB_PATH"
        if env_dir:
            return _resolve_windows_from_env(env_dir, "XPL_DB_DIR"), "XPL_DB_DIR"
        return None
    if env_path and env_path.endswith(".db"):
        if _android_test_file(env_path):
            return env_path, "XPL_DB_PATH"
        raise _db_not_found([f"{env_path} (via XPL_DB_PATH)"])
    if env_path:
        return _resolve_android_dir(env_path, "XPL_DB_PATH"), "XPL_DB_PATH"
    if env_dir:
        return _resolve_android_dir(env_dir, "XPL_DB_DIR"), "XPL_DB_DIR"
    return None


def _discover_db_path() -> tuple[str, str]:
    if is_windows():
        found = find_windows_db()
        if found is not None:
            return str(found), "auto-discovery (newest xplex-*/xlua.db)"
        searched = [str(root / "xplex-*" / DB_FILENAME) for root in windows_db_search_roots()]
        raise _db_not_found(searched + ["$XPL_DB_PATH", "$XPL_DB_DIR"])
    found = _android_ls_newest(DB_GLOB_ANDROID)
    if found and found.startswith(DB_DIR_ANDROID + "/") and found.endswith("/" + DB_FILENAME):
        return found, "auto-discovery (newest xplex-*/xlua.db)"
    raise _db_not_found([DB_GLOB_ANDROID, "$XPL_DB_PATH", "$XPL_DB_DIR"])


def describe_db_path() -> tuple[str, str]:
    """Resolve the DB path and report where it came from: ``(path, source)``."""
    global _resolved_db_path
    from_env = _resolve_from_env()
    if from_env is not None:
        return from_env
    if _resolved_db_path is not None:
        return _resolved_db_path
    _resolved_db_path = _discover_db_path()
    logger.info("Resolved XPL database: %s (%s)", _resolved_db_path[0], _resolved_db_path[1])
    return _resolved_db_path


def get_db_path() -> str:
    """Resolved xlua.db path for this platform (see module notes above).

    Raises :class:`DatabaseError` with the searched locations when no
    database exists yet — never falls back to a guessed/hard-coded UUID.
    """
    return describe_db_path()[0]


def database_available() -> bool:
    """True if an xlua.db can be resolved (and, on Android, seen via su)."""
    if not is_windows() and not shutil.which("su") and not (
        os.environ.get("XPL_DB_PATH") or os.environ.get("XPL_DB_DIR")
    ):
        return False
    try:
        get_db_path()
        return True
    except DatabaseError:
        return False


# ---------------------------------------------------------------------------
# Low-level SQL execution (one implementation per platform)
# ---------------------------------------------------------------------------

def _windows_query(query: str, args: tuple[Any, ...]) -> list[tuple]:
    db_file = Path(get_db_path())
    sql = query.replace("%s", "?")
    try:
        with closing(sqlite3.connect(db_file)) as conn:
            return conn.execute(sql, args).fetchall()
    except sqlite3.Error as exc:
        raise DatabaseError(f"SQL error: {exc}") from exc


def _windows_many(queries: list[str]) -> str:
    db_file = Path(get_db_path())
    sql = "BEGIN TRANSACTION;\n" + ";\n".join(queries) + ";\nCOMMIT;"
    try:
        with closing(sqlite3.connect(db_file)) as conn:
            conn.executescript(sql)
            conn.commit()
    except sqlite3.Error as exc:
        raise DatabaseError(f"SQL error: {exc}") from exc
    return ""


def _android_command(db_path: str, sql: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    cmd = f"sqlite3 {shlex.quote(db_path)} {shlex.quote(sql)}"
    return run_root(cmd, timeout=timeout)


def su_sqlite(query: str, *args: Any) -> str:
    """Run a single SELECT-style query; returns stdout rows joined by ``|``."""
    if is_windows():
        rows = _windows_query(query, args)
        return "\n".join("|".join("" if c is None else str(c) for c in row) for row in rows)
    if args:
        # Substitute %s placeholders with safely quoted literals, in order.
        parts = query.split("%s")
        if len(parts) - 1 != len(args):
            raise DatabaseError("su_sqlite: placeholder/argument count mismatch")
        query = parts[0] + "".join(sql_literal(a) + p for a, p in zip(args, parts[1:]))
    result = _android_command(get_db_path(), query)
    if result.returncode != 0:
        raise DatabaseError(f"SQL error: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def su_sqlite_many(queries: list[str]) -> str:
    """Run several write queries in one transaction."""
    if not queries:
        return ""
    sql = "BEGIN TRANSACTION;\n" + ";\n".join(queries) + ";\nCOMMIT;"
    if is_windows():
        return _windows_many(queries)
    result = _android_command(get_db_path(), sql)
    if result.returncode != 0:
        raise DatabaseError(f"SQL error: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


# ---------------------------------------------------------------------------
# Target package detection.
#
# The game exists as two identical builds (`.website` direct APK and `.aos`
# Play Store). Profiles are package-agnostic identities: apply writes the
# same settings/assignments for every *detected installed* variant, so a
# profile created against one channel works on the other, and switching
# APKs on the phone needs no reconfiguration. Resolution:
#   1. $XPL_PACKAGE_NAME — single explicit target (never cached)
#   2. Auto-detection: Android `pm list packages` (fallback: /data/data test),
#      Windows dev: known categories present in the local xlua.db
#   3. Fallback: [PACKAGE_NAME] (primary) when nothing is detected
# Successful detection is cached per process (one `su` probe, not per query).
# ---------------------------------------------------------------------------

_target_packages_cache: list[str] | None = None


def clear_target_packages_cache() -> None:
    global _target_packages_cache
    _target_packages_cache = None


def validate_package_names(packages: Any) -> list[str]:
    out: list[str] = []
    for pkg in packages:
        name = str(pkg).strip()
        if not PACKAGE_NAME_RE.match(name):
            raise DatabaseError(f"Invalid package name {name!r}")
        if name not in out:
            out.append(name)
    if not out:
        raise DatabaseError("At least one target package is required")
    return out


def _detect_android_packages() -> list[str]:
    try:
        result = run_root("pm list packages com.ggv.roworldsea", timeout=15)
        found = {
            line.strip().split(":", 1)[1].strip()
            for line in result.stdout.splitlines()
            if line.strip().startswith("package:")
        }
        detected = [p for p in KNOWN_PACKAGES if p in found]
        if detected:
            return detected
    except DatabaseError:
        pass
    detected = []
    for pkg in KNOWN_PACKAGES:
        try:
            if run_root(f"test -d /data/data/{shlex.quote(pkg)}", timeout=10).returncode == 0:
                detected.append(pkg)
        except DatabaseError:
            continue
    return detected


def _detect_windows_packages() -> list[str]:
    try:
        rows = _windows_query(
            "SELECT category FROM settings UNION SELECT category FROM assignments", ()
        )
    except DatabaseError:
        return []
    found = {str(row[0]) for row in rows if row}
    return [p for p in KNOWN_PACKAGES if p in found]


def detect_installed_packages() -> list[str]:
    """Known game packages actually present, in KNOWN_PACKAGES order.

    Empty list means none detected (dev machine without a copied DB, or
    game not installed yet) — callers should use :func:`target_packages`.
    """
    global _target_packages_cache
    env_pkg = os.environ.get("XPL_PACKAGE_NAME", "").strip()
    if env_pkg:
        return validate_package_names([env_pkg])
    if _target_packages_cache is not None:
        return list(_target_packages_cache)
    detected = _detect_windows_packages() if is_windows() else _detect_android_packages()
    _target_packages_cache = list(detected)
    if detected:
        logger.info("Detected installed target package(s): %s", ", ".join(detected))
    return list(detected)


def target_packages() -> list[str]:
    """Packages to apply to: detected installed variants, else [primary]."""
    return detect_installed_packages() or [PACKAGE_NAME]


def get_target_package() -> str:
    """Primary target package (first detected, else the default)."""
    return target_packages()[0]


def write_assignments(settings: dict[str, str], packages: list[str] | None = None) -> int:
    """Write ``assignments`` rows that make hooks take effect, per package."""
    settings = validate_settings(settings)
    targets = validate_package_names(packages if packages is not None else target_packages())
    queries = []
    for pkg in targets:
        for hook, setting_key in HOOK_TO_SETTING.items():
            if setting_key in settings:
                queries.append(
                    "INSERT OR REPLACE INTO assignments"
                    "(user,category,hook,installed,used,restricted,exception,old,new) VALUES("
                    f"0,{sql_literal(pkg)},{sql_literal(hook)},-1,1,0,'','',{sql_literal(settings[setting_key])})"
                )
    if queries:
        su_sqlite_many(queries)
    return len(queries)


def get_package_uid(package: str | None = None) -> int:
    """UID of a target package (Android only; 0 = current user fallback)."""
    if is_windows():
        return 0
    pkg = validate_package_names([package]) if package else [get_target_package()]
    result = run_root(f"stat -c %u /data/data/{shlex.quote(pkg[0])}")
    text = result.stdout.strip()
    if result.returncode != 0 or not text:
        raise DatabaseError("Failed to determine package UID (stat)")
    try:
        return int(text)
    except ValueError as exc:
        raise DatabaseError(f"Invalid UID: {text!r}") from exc


# ---------------------------------------------------------------------------
# Profile file store
# ---------------------------------------------------------------------------

def save_profile(data: dict[str, Any]) -> Path:
    """Validate and atomically save a profile dict; returns the file path."""
    name = validate_profile_name(str(data.get("name", "")).strip())
    settings = validate_settings(data.get("settings") or {})
    payload = {
        "name": name,
        "created": str(data.get("created") or datetime.now().isoformat(timespec="seconds")),
        "package": str(data.get("package") or PACKAGE_NAME),
        "device": str(data.get("device") or ""),
        "android": str(data.get("android") or ""),
        "settings": settings,
    }
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    path = PROFILES_DIR / f"{name}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def profile_path(name: str) -> Path:
    return PROFILES_DIR / f"{validate_profile_name(name)}.json"


class DB:
    """Database + profile-store operations (stateless; static methods)."""

    # Exposed for backward compatibility with older callers.
    PROFILES_DIR = PROFILES_DIR

    @staticmethod
    def get_settings(package: str | None = None) -> dict[str, str]:
        """Current settings for a package (default: primary detected target)."""
        pkg = validate_package_names([package])[0] if package else get_target_package()
        out = su_sqlite(
            "SELECT name,value FROM settings WHERE user=0 AND category=%s", pkg
        )
        settings: dict[str, str] = {}
        for line in out.splitlines():
            if "|" in line:
                key, value = line.split("|", 1)
                settings[key] = value
        return settings

    @staticmethod
    def apply(settings: dict[str, str], packages: list[str] | None = None) -> None:
        """Apply settings + assignments to every target package.

        ``packages`` defaults to all detected installed variants (see
        :func:`target_packages`), so one profile spoofs both `.website`
        and `.aos` installs when both are present. Retries briefly on DB lock.
        """
        settings = validate_settings(settings)
        if not settings:
            raise DatabaseError("Refusing to apply an empty settings dict")
        targets = validate_package_names(packages if packages is not None else target_packages())
        queries = [
            "INSERT OR REPLACE INTO settings(user,category,name,value) VALUES("
            f"0,{sql_literal(pkg)},{sql_literal(k)},{sql_literal(v)})"
            for pkg in targets
            for k, v in settings.items()
        ]
        for attempt in range(3):
            try:
                su_sqlite_many(queries)
                break
            except DatabaseError as exc:
                if "database is locked" in str(exc).lower() and attempt < 2:
                    wait = (attempt + 1) * 2
                    logger.warning("DB locked, retrying in %ss…", wait)
                    time.sleep(wait)
                else:
                    raise
        logger.info("Applied %s settings rows across %s package(s)", len(queries), len(targets))
        count = write_assignments(settings, targets)
        logger.info("Applied %s assignment hooks", count)

    @staticmethod
    def verify_assignments(package: str | None = None) -> list[tuple[str, str]]:
        """(hook, value) rows for a package (default: primary detected target)."""
        pkg = validate_package_names([package])[0] if package else get_target_package()
        out = su_sqlite(
            "SELECT hook,new FROM assignments WHERE category=%s ORDER BY hook", pkg
        )
        rows: list[tuple[str, str]] = []
        for line in out.splitlines():
            if "|" in line:
                hook, value = line.split("|", 1)
                rows.append((hook, value))
        return rows

    @staticmethod
    def backup(name: str | None = None) -> Path:
        """Snapshot current DB settings as a profile file."""
        settings = DB.get_settings()
        if not settings:
            raise DatabaseError("No settings found in DB to back up")
        clean = validate_profile_name(name.strip()) if name and name.strip() else None
        profile = {
            "name": clean or f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            "created": datetime.now().isoformat(timespec="seconds"),
            "package": get_target_package(),
            "device": settings.get("device.model", ""),
            "android": settings.get("android.build.version", ""),
            "settings": settings,
        }
        path = save_profile(profile)
        logger.info("Backup saved: %s", path)
        return path

    @staticmethod
    def load(name: str) -> Profile | None:
        """Load a profile by name, or ``None`` if it does not exist."""
        path = profile_path(name)
        if not path.is_file():
            logger.warning("Profile not found: %s", name)
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DatabaseError(f"Could not read profile {name!r}: {exc}") from exc
        return Profile.from_dict(data)

    @staticmethod
    def list() -> list[dict[str, Any]]:
        """List saved profiles (metadata only, newest first)."""
        PROFILES_DIR.mkdir(parents=True, exist_ok=True)
        res: list[dict[str, Any]] = []
        for file in PROFILES_DIR.glob("*.json"):
            if file.name.endswith(".json.tmp"):
                continue
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                logger.warning("Skipping unreadable profile file: %s", file.name)
                continue
            res.append(
                {
                    "name": str(data.get("name") or file.stem),
                    "created": str(data.get("created") or "?"),
                    "android": str(data.get("android") or ""),
                    "count": len(data.get("settings") or {}),
                    "device": str(data.get("device") or "?"),
                    "file": file.name,
                }
            )
        res.sort(key=lambda p: p.get("created", ""), reverse=True)
        return res

    @staticmethod
    def delete(name: str) -> bool:
        """Delete a profile file by name."""
        path = profile_path(name)
        if path.is_file():
            path.unlink()
            return True
        return False


# ---------------------------------------------------------------------------
# Bundle export / import: all profiles in ONE file (single-file backup).
#
# File format (JSON):
#   {"format": "xpl-profile-bundle", "version": 1, "exported_at": "...",
#    "app": "RowRoll", "package": "<target package>",
#    "profile_count": N, "profiles": [ <profile dict>, ... ]}
# Default location is the shared Download folder so the bundle survives
# reinstalls and is easy to copy off-device:
#   Android/Termux: ~/storage/shared/Download, else /sdcard/Download
#   Windows:        ~/Downloads
# Override with $XPL_DOWNLOAD_DIR or an explicit path. If the Download
# folder is not writable (e.g. storage permission not granted in Termux),
# export falls back to ``<profiles_dir>/exports/`` with a warning instead
# of failing. Import also accepts a legacy single-profile JSON file
# (a profile dict with a top-level "settings" object) as a 1-profile bundle.
# ---------------------------------------------------------------------------

BUNDLE_FORMAT: str = "xpl-profile-bundle"
BUNDLE_VERSION: int = 1
CONFLICT_POLICIES: tuple[str, ...] = ("rename", "skip", "overwrite")


def resolve_download_dir(download_dir: str | Path | None = None) -> Path:
    """Shared Download folder for bundle exports (see notes above)."""
    if download_dir:
        return Path(download_dir).expanduser()
    env_dir = os.environ.get("XPL_DOWNLOAD_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser()
    if is_windows():
        return Path.home() / "Downloads"
    for candidate in (
        Path.home() / "storage" / "shared" / "Download",
        Path("/sdcard/Download"),
        Path.home() / "Downloads",
    ):
        if candidate.is_dir():
            return candidate
    return PROFILES_DIR / "exports"


def _bundle_filename() -> str:
    return f"xpl_profiles_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xplbundle.json"


def _write_bundle_file(target: Path, payload: str) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / (target.name + ".tmp")
    tmp.write_text(payload + "\n", encoding="utf-8")
    tmp.replace(target)
    return target


def export_all_profiles(
    out_path: str | Path | None = None, download_dir: str | Path | None = None
) -> tuple[Path, int]:
    """Export every saved profile into one bundle file.

    Returns ``(path, profile_count)``. Explicit ``out_path`` is honoured
    exactly (errors raise); the default Download location falls back to
    ``<profiles_dir>/exports/`` if it is not writable.
    """
    profiles: list[dict[str, Any]] = []
    for entry in DB.list():
        try:
            prof = DB.load(entry["name"])
        except DatabaseError as exc:
            logger.warning("Skipping unreadable profile %s: %s", entry["name"], exc)
            continue
        if prof is not None and prof.settings:
            profiles.append(prof.to_dict())
    if not profiles:
        raise DatabaseError("No profiles to export (profile store is empty)")

    bundle = {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "app": "RowRoll",
        "package": get_target_package(),
        "profile_count": len(profiles),
        "profiles": profiles,
    }
    payload = json.dumps(bundle, indent=2, ensure_ascii=False)
    filename = _bundle_filename()
    target = (
        Path(out_path).expanduser()
        if out_path
        else resolve_download_dir(download_dir) / filename
    )
    try:
        return _write_bundle_file(target, payload), len(profiles)
    except OSError as exc:
        if out_path:
            raise DatabaseError(f"Could not write bundle to {target}: {exc}") from exc
        fallback = PROFILES_DIR / "exports" / filename
        logger.warning(
            "Could not write bundle to %s (%s); falling back to %s", target, exc, fallback
        )
        try:
            return _write_bundle_file(fallback, payload), len(profiles)
        except OSError as exc2:
            raise DatabaseError(
                f"Could not write bundle to {target} or {fallback}: {exc2}"
            ) from exc2


def list_bundles(download_dir: str | Path | None = None) -> list[Path]:
    """Bundle files in the Download folder, newest first."""
    directory = resolve_download_dir(download_dir)
    if not directory.is_dir():
        return []
    bundles = list(directory.glob("*.xplbundle.json"))

    def key(p: Path) -> tuple[float, str]:
        try:
            return (p.stat().st_mtime, str(p))
        except OSError:
            return (0.0, str(p))

    return sorted(bundles, key=key, reverse=True)


def _rename_for_conflict(name: str) -> str:
    """First free ``<name>_2``, ``<name>_3``, … within the 64-char limit."""
    base = name[:56].rstrip("._-") or "profile"
    for i in range(2, 1000):
        candidate = f"{base}_{i}"
        if not profile_path(candidate).is_file():
            return candidate
    raise DatabaseError(f"Could not find a free name for {name!r}")


def import_bundle(source: str | Path, on_conflict: str = "rename") -> dict[str, Any]:
    """Restore profiles from a bundle file (see format notes above).

    ``on_conflict`` controls profiles whose name already exists:
    ``rename`` (default, ``name_2``…), ``skip``, or ``overwrite``.
    Existing profiles are never deleted. Accepts a legacy single-profile
    JSON as a 1-profile bundle. Per-profile problems (invalid name/keys)
    are collected in ``errors`` and do not abort the rest of the import.

    Returns ``{"imported": [...], "skipped": [...], "renamed": {old: new},
    "errors": [...]}``.
    """
    if on_conflict not in CONFLICT_POLICIES:
        raise DatabaseError(
            f"Invalid conflict policy {on_conflict!r}; choose one of {CONFLICT_POLICIES}"
        )
    path = Path(source).expanduser()
    if not path.is_file():
        raise DatabaseError(f"Bundle file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatabaseError(f"Could not read bundle {path}: {exc}") from exc

    raw_profiles: Any
    if isinstance(data, dict) and data.get("format") == BUNDLE_FORMAT:
        raw_profiles = data.get("profiles")
        if not isinstance(raw_profiles, list):
            raise DatabaseError("Invalid bundle: 'profiles' must be a list")
    elif isinstance(data, dict) and isinstance(data.get("settings"), dict):
        raw_profiles = [data]  # legacy single-profile export
    else:
        raise DatabaseError(
            "Invalid bundle: expected an xpl-profile-bundle file "
            f"(format={BUNDLE_FORMAT!r}) or a single profile JSON with 'settings'"
        )
    if not raw_profiles:
        raise DatabaseError("Bundle contains no profiles")

    imported: list[str] = []
    skipped: list[str] = []
    renamed: dict[str, str] = {}
    errors: list[str] = []
    for item in raw_profiles:
        if not isinstance(item, dict):
            errors.append(f"Skipped non-object profile entry: {item!r:.80}")
            continue
        raw_name = str(item.get("name") or "").strip()
        try:
            name = validate_profile_name(raw_name)
        except DatabaseError as exc:
            errors.append(str(exc))
            continue
        settings = item.get("settings")
        if not isinstance(settings, dict) or not settings:
            errors.append(f"{name}: missing or empty 'settings'")
            continue
        final_name = name
        if profile_path(name).is_file():
            if on_conflict == "skip":
                skipped.append(name)
                continue
            if on_conflict == "rename":
                try:
                    final_name = _rename_for_conflict(name)
                except DatabaseError as exc:
                    errors.append(str(exc))
                    continue
        payload = dict(item)
        payload["name"] = final_name
        if not payload.get("created"):
            payload["created"] = datetime.now().isoformat(timespec="seconds")
        try:
            save_profile(payload)
        except DatabaseError as exc:
            errors.append(f"{name}: {exc}")
            continue
        imported.append(final_name)
        if final_name != name:
            renamed[name] = final_name
    return {"imported": imported, "skipped": skipped, "renamed": renamed, "errors": errors}


def get_active_profile(
    profiles: list[dict[str, Any]], current_settings: dict[str, str] | None = None
) -> str | None:
    """Name of the saved profile matching current DB settings, if any.

    Pass ``current_settings`` to avoid a redundant DB query (the CLI/TUI
    call this once per screen, not once per profile).
    """
    if not profiles:
        return None
    if current_settings is None:
        try:
            current_settings = DB.get_settings()
        except DatabaseError:
            return None
    if not current_settings:
        return None
    wanted = {k: current_settings.get(k) for k in ACTIVE_PROFILE_KEYS}
    if any(v is None for v in wanted.values()):
        return None
    for entry in profiles:
        try:
            prof = DB.load(entry["name"])
        except DatabaseError:
            continue
        if prof and all(prof.settings.get(k) == v for k, v in wanted.items()):
            return prof.name
    return None


SNAPSHOT_PREFIX: str = "autosnap_"
REGEN_PREFIX: str = "regen_"


def prune_snapshots(keep: int = 5) -> int:
    """Delete older auto-snapshots beyond the newest ``keep``; returns count.

    Auto-snapshots are the safety copies taken before apply/regen overwrites
    the DB (see ``shell.apply_workflow``). ``DB.list`` is newest-first, so
    everything after the first ``keep`` entries is removed.
    """
    if keep < 0:
        raise DatabaseError("keep must be >= 0")
    snapshots = [p for p in DB.list() if str(p.get("name", "")).startswith(SNAPSHOT_PREFIX)]
    deleted = 0
    for entry in snapshots[keep:]:
        if DB.delete(str(entry["name"])):
            deleted += 1
    if deleted:
        logger.info("Pruned %s old auto-snapshot(s)", deleted)
    return deleted


def prune_regen_profiles(keep: int = REGEN_KEEP) -> int:
    """Delete older ``regen_*`` profiles beyond the newest ``keep``; returns count.

    Mirrors :func:`prune_snapshots`. Called only after a *successful* regen
    (saved + applied), so the just-created profile is the newest and always
    survives pruning. Only the ``regen_`` prefix is touched — generated,
    named, backup, and snapshot profiles are never pruned here.
    """
    if keep < 0:
        raise DatabaseError("keep must be >= 0")
    regens = [p for p in DB.list() if str(p.get("name", "")).startswith(REGEN_PREFIX)]
    deleted = 0
    for entry in regens[keep:]:
        if DB.delete(str(entry["name"])):
            deleted += 1
    if deleted:
        logger.info("Pruned %s old regen profile(s)", deleted)
    return deleted
