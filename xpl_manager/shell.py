"""Shell operations for game and XPL management (Android/Termux, via su).

Workflow order matters: the game/XPL are stopped and the guest cache is
cleared *before* new settings are written, and XPL is restarted *after* the
write so it loads the new assignments instead of a stale snapshot.
"""

import logging
import shlex
import time
from datetime import datetime

from .config import (
    AUTO_SNAPSHOT_KEEP,
    GUEST_DBS_TO_DELETE,
    GUEST_DIRS_TO_DELETE,
    GUEST_PREF_PATTERNS,
    GUEST_PREFS_TO_DELETE,
    XPL_PACKAGE,
)
from .database import DB, DatabaseError, is_windows, prune_snapshots, run_root, target_packages

logger = logging.getLogger(__name__)


def run_am(cmd: str, timeout: int = 30):
    """Run an ActivityManager command (``am …``) as root."""
    return run_root(f"am {cmd}", timeout=timeout)


# Backward-compatible alias (older name was misleading: it runs `am`, not adb).
run_adb = run_am


def _pkill_pattern(package: str) -> str:
    """Regex for ``pkill -f`` that cannot match our own ``su -c`` shell.

    The shell's command line literally contains the pattern argument, so a
    plain ``pkill -9 -f eu.faircode.xlua`` also SIGKILLs the ``su`` shell
    running it (before Magisk's su could restore tty mode on exit — one
    cause of the shifted-line corruption). The bracket trick (``[e]u.…``)
    matches the target's command line but not its own literal text.
    """
    return "[" + package[0] + "]" + package[1:] if package else package


def force_stop_game() -> None:
    """Force-stop every detected game variant (.website and/or .aos)."""
    for pkg in target_packages():
        run_am(f"force-stop {shlex.quote(pkg)}")
        run_root(f"pkill -9 -f {shlex.quote(_pkill_pattern(pkg))}")
    time.sleep(0.5)


def force_stop_xpl() -> None:
    run_am(f"force-stop {shlex.quote(XPL_PACKAGE)}")
    time.sleep(0.5)


def clear_guest_cache() -> None:
    """Delete only guest/RiverSDK login artefacts, preserving game assets.

    Scoped deletions:
    * explicit RiverSDK shared-prefs files + login/guest pref patterns
      (inside ``shared_prefs/`` only),
    * RiverSDK/River/WebOperations databases (inside ``databases/`` only),
    * known guest/webview/cache directories.
    Unlike the previous version this never deletes every ``*.db`` or every
    directory matching ``*unity*``.
    """
    for pkg in target_packages():
        data_dir = f"/data/data/{pkg}"
        prefs_dir = f"{data_dir}/shared_prefs"
        databases_dir = f"{data_dir}/databases"

        for pref in GUEST_PREFS_TO_DELETE:
            run_root(f"rm -f {shlex.quote(f'{prefs_dir}/{pref}')}")

        for pattern in GUEST_PREF_PATTERNS:
            run_root(f"find {shlex.quote(prefs_dir)} -maxdepth 1 -name {shlex.quote(pattern)} -delete")

        for pattern in GUEST_DBS_TO_DELETE:
            run_root(f"find {shlex.quote(databases_dir)} -maxdepth 1 -name {shlex.quote(pattern)} -delete")

        for dir_name in GUEST_DIRS_TO_DELETE:
            run_root(f"rm -rf {shlex.quote(f'{data_dir}/{dir_name}')}")


def reload_xpl() -> None:
    """Restart XPL so it picks up freshly written assignments."""
    run_root(f"pkill -9 -f {shlex.quote(_pkill_pattern(XPL_PACKAGE))}")
    time.sleep(1)
    run_am(f"startservice {shlex.quote(XPL_PACKAGE)}/.VXP")
    time.sleep(1)


def pre_apply_workflow() -> None:
    """Stop game + XPL and clear guest cache. Call BEFORE writing settings."""
    logger.info("Stopping game…")
    force_stop_game()
    logger.info("Stopping XPL…")
    force_stop_xpl()
    logger.info("Clearing guest cache…")
    clear_guest_cache()
    logger.info("Pre-apply workflow complete")


def post_apply_workflow() -> None:
    """Restart XPL after settings were written. Call AFTER DB.apply()."""
    logger.info("Reloading XPL module…")
    reload_xpl()
    logger.info("Post-apply workflow complete")


def _snapshot_current() -> None:
    """Safety snapshot of current DB settings before overwriting them.

    Best-effort: on the very first apply there are no settings yet, so the
    backup simply skips (logged). Snapshots are pruned to the newest
    ``AUTO_SNAPSHOT_KEEP`` so the profile list does not grow without bound.
    """
    try:
        path = DB.backup("autosnap_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    except DatabaseError as exc:
        logger.warning("Auto-snapshot skipped: %s", exc)
        return
    logger.info("Auto-snapshot saved: %s", path)
    try:
        prune_snapshots(AUTO_SNAPSHOT_KEEP)
    except DatabaseError as exc:
        logger.warning("Auto-snapshot prune failed: %s", exc)


def apply_workflow(settings: dict[str, str]) -> None:
    """Full safe sequence: stop/clear → snapshot current → apply → reload XPL."""
    if is_windows():
        # Dev mode against a copied xlua.db: no su/am available, write only.
        logger.warning("Windows dev mode: skipping stop/clear/reload shell workflow, applying to local DB only")
        _snapshot_current()
        DB.apply(settings)
        return
    pre_apply_workflow()
    _snapshot_current()
    try:
        DB.apply(settings)
    except BaseException:
        # Never leave XPL/game stopped because the write failed: reload
        # best-effort (XPL then serves the pre-apply state, from which the
        # auto-snapshot can roll back), then let the original error fly.
        try:
            post_apply_workflow()
        except Exception as reload_exc:  # noqa: BLE001 - must not mask the real failure
            logger.warning("XPL reload after failed apply also failed: %s", reload_exc)
        raise
    post_apply_workflow()
