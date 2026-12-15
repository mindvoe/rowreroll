"""CLI command implementations.

Each handler takes the parsed ``argparse.Namespace``, prints via the shared
rich console, and returns a process exit code (0 = ok). Failures raise
:class:`~xpl_manager.database.DatabaseError` (or ``OSError``/``ValueError``),
which ``__main__`` renders as one concise line instead of a traceback.
"""

import json
import shutil
import sys
from argparse import Namespace
from datetime import datetime
from pathlib import Path

from .config import DIM, GREEN, MARKER, ORANGE, PROFILES_DIR, RED, REGEN_KEEP, WHITE, YELLOW
from .database import (
    DB,
    DatabaseError,
    describe_db_path,
    detect_installed_packages,
    export_all_profiles,
    get_active_profile,
    get_target_package,
    import_bundle,
    is_windows,
    probe_root,
    profile_path,
    prune_regen_profiles,
    resolve_download_dir,
    save_profile,
    validate_profile_name,
)
from .devices import DEVICE_PROFILES, DEVICE_PROFILES_BY_ID
from .generators import generate_profile
from .shell import apply_workflow
from .ui import confirm, console


def _header(title: str) -> None:
    console.print(f"\n[{ORANGE}]{MARKER}[/] [{WHITE}]{title}[/]")


def cmd_list(args: Namespace) -> int:
    """List all saved profiles (newest first)."""
    profiles = DB.list()
    if not profiles:
        console.print(f"[{YELLOW}]No profiles found. Use 'gen' to create one.[/]")
        return 0
    active = get_active_profile(profiles)  # computed once, not per row
    _header("Profiles")
    for i, p in enumerate(profiles, 1):
        created = p["created"]
        if created != "?":
            created = created[:19].replace("T", " ")
        marker = " [ACTIVE]" if p["name"] == active else ""
        console.print(f"  [{ORANGE}]{i}[/] {p['name']}{marker}")
        console.print(f"      Device: {str(p.get('device', '?')):<12}  Created: {created}  Settings: {p['count']}")
    return 0


def _save_and_report(prof: dict) -> int:
    path = save_profile(prof)
    console.print(f"\n[{GREEN}]▌[/] Profile saved:")
    console.print(f"  Name:     {prof['name']}")
    console.print(f"  Device:   {prof['device']} (Android {prof['android']})")
    console.print(f"  Settings: {len(prof['settings'])}")
    console.print(f"  Path:     {path}")
    return 0


def cmd_gen(args: Namespace) -> int:
    """Generate a new profile (optionally for a specific device id)."""
    device = DEVICE_PROFILES_BY_ID.get(args.device_id) if getattr(args, "device_id", None) else None
    return _save_and_report(generate_profile(device))


def cmd_apply(args: Namespace) -> int:
    """Apply a saved profile (stop/clear -> write DB -> reload XPL)."""
    prof = DB.load(args.name)
    if prof is None:
        raise DatabaseError(f"Profile not found: {args.name!r} (run 'list' to see available profiles)")
    _header("Applying Profile")
    console.print(f"  Name:     {prof.name}")
    console.print(f"  Settings: {len(prof.settings)}")
    if not args.no_confirm:
        if not confirm("Apply this profile?"):
            console.print(f"[{YELLOW}]Cancelled[/]")
            return 1
    apply_workflow(prof.settings)
    console.print(f"[{GREEN}]▌[/] Profile applied successfully!")
    return 0


def cmd_regen(args: Namespace) -> int:
    """Full regeneration: new random profile, saved first, then applied."""
    _header("Full Account Regeneration")
    device = DEVICE_PROFILES_BY_ID.get(args.device_id) if getattr(args, "device_id", None) else None
    prof = generate_profile(device, name="regen_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    path = save_profile(prof)  # save first so the profile survives an apply failure
    console.print(f"[{GREEN}]▌[/] Generated and saved: {path}")
    apply_workflow(prof["settings"])
    console.print(f"[{GREEN}]▌[/] Regeneration complete! New profile: {prof['name']}")
    try:
        pruned = prune_regen_profiles()
    except (DatabaseError, OSError) as exc:
        console.print(f"[{YELLOW}]▌[/] Could not prune old regen profiles: {exc}")
    else:
        if pruned:
            console.print(f"  [{DIM}]Pruned {pruned} old regen profile(s) (keeping newest {REGEN_KEEP})[/]")
    return 0


def cmd_verify(args: Namespace) -> int:
    """Verify the assignments table."""
    rows = DB.verify_assignments()
    _header(f"Hook Assignments (Package: {get_target_package()})")
    if not rows:
        console.print(f"[{YELLOW}]No assignments found for this package.[/]")
        return 0
    for hook, value in rows:
        console.print(f"  {hook}")
        console.print(f"      -> {value}")
    console.print(f"[{GREEN}]Total: {len(rows)} hooks assigned[/]")
    return 0


def cmd_backup(args: Namespace) -> int:
    """Backup current DB settings to a profile file."""
    path = DB.backup(args.name)
    console.print(f"[{GREEN}]▌[/] Backup saved: {path}")
    return 0


def cmd_current(args: Namespace) -> int:
    """Show current DB settings."""
    settings = DB.get_settings()
    _header(f"Current Settings (Package: {get_target_package()})")
    console.print(f"  Total: {len(settings)} settings")
    for key in sorted(settings):
        console.print(f"  {key} = {settings[key]}")
    return 0


def cmd_devices(args: Namespace) -> int:
    """List available device profiles."""
    _header("Available Device Profiles")
    for d in DEVICE_PROFILES:
        console.print(f"  {d.id}: {d.manufacturer} {d.model} ({d.soc})")
        console.print(f"      Android: {','.join(d.builds)}")
    return 0


def cmd_doctor(args: Namespace) -> int:
    """Self-check environment: Python, root, DB path/readability, profiles, Download.

    Exit 0 = all critical checks pass (warnings allowed), 1 = a critical
    check failed. Lines use the same ▌ marker in green/yellow/red.
    """
    _header("Doctor")
    failures = 0

    def ok(msg: str) -> None:
        console.print(f"[{GREEN}]▌[/] {msg}")

    def warn(msg: str) -> None:
        console.print(f"[{YELLOW}]▌[/] {msg}")

    def fail(msg: str) -> None:
        nonlocal failures
        failures += 1
        console.print(f"[{RED}]▌[/] {msg}")

    # Python version
    if sys.version_info >= (3, 10):
        ok(f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
    else:
        fail(f"Python {sys.version_info.major}.{sys.version_info.minor} (need >= 3.10)")

    # Terminal / stdio encoding
    encoding = (sys.stdout.encoding or "unknown").lower()
    if encoding.startswith("utf"):
        ok(f"Terminal {console.width} cols • stdout {encoding}")
    else:
        warn(f"Terminal {console.width} cols • stdout {encoding} (UTF-8 recommended)")

    # Root / platform backend: presence of the `su` binary is not enough —
    # probe an actual root `id` so a present-but-ungranted su (the classic
    # APatch/KernelSU/denied-Magisk trap) is reported truthfully. The id
    # output's SELinux context also identifies the root solution at a glance.
    if is_windows():
        warn("Windows dev mode (no su; local DB file backend)")
    elif shutil.which("su"):
        su_path = shutil.which("su")
        root_id = probe_root()
        if root_id is None:
            fail(f"su found at {su_path} but root probe failed — grant root to Termux in your root manager")
        else:
            context = root_id.split("context=", 1)[-1].strip() if "context=" in root_id else ""
            ok(f"su root probe passed ({context})" if context else "su root probe passed")
    else:
        fail("su not found — run inside Termux with a root manager (Magisk/APatch/KernelSU) granted")

    # Installed game variants (.website / .aos are identical builds)
    detected = detect_installed_packages()
    if detected:
        ok(f"Targets detected: {', '.join(detected)}")
    else:
        warn("No known game package detected installed; applying to primary (.website)")

    # Database path + readability
    try:
        db_path, source = describe_db_path()
    except DatabaseError as exc:
        fail(str(exc))
    else:
        ok(f"Database: {db_path} ({source})")
        try:
            count = len(DB.get_settings())
            ok(f"Database readable: {count} settings for {get_target_package()}")
        except DatabaseError as exc:
            fail(f"Database not readable: {exc}")

    # Profile store
    profiles = DB.list()
    ok(f"Profiles: {len(profiles)} in {PROFILES_DIR}")

    # Download folder writability (bundle export target)
    download_dir = resolve_download_dir()
    try:
        download_dir.mkdir(parents=True, exist_ok=True)
        probe = download_dir / ".doctor_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        fail(f"Download folder not writable ({download_dir}): {exc}")
    else:
        if download_dir.name == "exports":
            warn(f"Download folder unavailable; bundles fall back to {download_dir}")
        else:
            ok(f"Download writable: {download_dir}")

    if failures:
        console.print(f"[{RED}]▌[/] Doctor: {failures} critical check(s) failed")
        return 1
    console.print(f"[{GREEN}]▌[/] Doctor: all critical checks passed")
    return 0


def cmd_dbpath(args: Namespace) -> int:
    """Show the resolved xlua.db path and how it was found (diagnostics)."""
    try:
        path, source = describe_db_path()
    except DatabaseError as exc:
        console.print(f"[bold red]{exc}[/]")
        return 2
    _header("XPL Database Path")
    console.print(f"  Path:   {path}")
    console.print(f"  Source: {source}")
    console.print(f"  [{DIM}]Override anytime with XPL_DB_PATH=<file> or XPL_DB_DIR=<dir>.[/]")
    return 0


def cmd_export_all(args: Namespace) -> int:
    """Export ALL profiles into one bundle file (default: Download folder)."""
    path, count = export_all_profiles(getattr(args, "out", None))
    console.print(f"[{GREEN}]▌[/] Exported {count} profile(s) to: {path}")
    return 0


def cmd_import_bundle(args: Namespace) -> int:
    """Restore profiles from a bundle file (or a legacy single-profile JSON)."""
    result = import_bundle(args.file, on_conflict=args.on_conflict)
    _header("Bundle Import")
    for name in result["imported"]:
        note = f" (was: {', '.join(k for k, v in result['renamed'].items() if v == name)})" if name in result["renamed"].values() else ""
        console.print(f"  [{GREEN}]Imported:[/] {name}{note}")
    for name in result["skipped"]:
        console.print(f"  [{YELLOW}]Skipped (exists):[/] {name}")
    for error in result["errors"]:
        console.print(f"  [{RED}]▌[/] {error}")
    console.print(
        f"[{GREEN}]Done: {len(result['imported'])} imported, "
        f"{len(result['skipped'])} skipped, {len(result['errors'])} error(s)[/]"
    )
    return 1 if result["errors"] else 0


def cmd_export(args: Namespace) -> int:
    """Export a profile to a JSON file (default: <name>_export.json)."""
    prof = DB.load(args.name)
    if prof is None:
        raise DatabaseError(f"Profile not found: {args.name!r}")
    out = Path(args.out or f"{prof.name}_export.json")
    if out.parent and str(out.parent) not in ("", "."):
        out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(prof.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    console.print(f"[{GREEN}]▌[/] Exported to: {out}")
    return 0


def cmd_import(args: Namespace) -> int:
    """Import a profile JSON file into the profile store."""
    source = Path(args.file)
    if not source.is_file():
        raise DatabaseError(f"Import file not found: {source}")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DatabaseError(f"Invalid JSON in {source}: {exc}") from exc
    if not isinstance(data, dict) or "settings" not in data:
        raise DatabaseError("Invalid profile format: expected a JSON object with a 'settings' object")
    if not isinstance(data["settings"], dict):
        raise DatabaseError("Invalid profile format: 'settings' must be an object")
    name = args.name or str(data.get("name") or source.stem)
    data["name"] = validate_profile_name(name.strip())
    data["created"] = datetime.now().isoformat(timespec="seconds")
    path = save_profile(data)
    console.print(f"[{GREEN}]▌[/] Imported: {data['name']} -> {path}")
    return 0


def cmd_delete(args: Namespace) -> int:
    """Delete one or more saved profiles."""
    deleted = 0
    for name in args.names:
        if DB.delete(name):
            console.print(f"  [{GREEN}]Deleted:[/] {name}")
            deleted += 1
        else:
            console.print(f"  [{YELLOW}]Not found:[/] {name}")
    console.print(f"[{GREEN}]Done! Deleted {deleted} profile(s)[/]")
    return 0 if deleted == len(args.names) else 1


def _load_profile_or_raise(name: str):
    prof = DB.load(name)
    if prof is None:
        raise DatabaseError(f"Profile not found: {name!r} (run 'list' to see available profiles)")
    return prof


def _free_copy_name(name: str) -> str:
    """First free ``<name>_copy`` / ``<name>_copy2`` … name (validates charset)."""
    candidate = validate_profile_name(f"{name}_copy")
    if not profile_path(candidate).is_file():
        return candidate
    for n in range(2, 1000):
        candidate = validate_profile_name(f"{name}_copy{n}")
        if not profile_path(candidate).is_file():
            return candidate
    raise DatabaseError(f"Could not find a free copy name for {name!r}")


def cmd_rename(args: Namespace) -> int:
    """Rename a saved profile (settings and created timestamp are preserved)."""
    old = validate_profile_name(str(args.name).strip())
    new = validate_profile_name(str(args.new_name).strip())
    if old == new:
        raise DatabaseError(f"Profile is already named {old!r}")
    prof = _load_profile_or_raise(old)
    if profile_path(new).is_file():
        raise DatabaseError(f"Profile {new!r} already exists (delete it first, or use 'duplicate')")
    data = prof.to_dict()
    data["name"] = new
    path = save_profile(data)
    if not DB.delete(old):
        console.print(f"[{YELLOW}]▌[/] Renamed copy saved to {path}, but the old profile could not be removed")
        return 1
    console.print(f"[{GREEN}]▌[/] Renamed: {old} -> {new} ({path})")
    return 0


def cmd_duplicate(args: Namespace) -> int:
    """Duplicate a saved profile under a new name (default: ``<name>_copy``)."""
    old = validate_profile_name(str(args.name).strip())
    prof = _load_profile_or_raise(old)
    new = validate_profile_name(str(args.new_name).strip()) if getattr(args, "new_name", None) else _free_copy_name(old)
    if new == old:
        raise DatabaseError(f"Duplicate name must differ from {old!r}")
    if profile_path(new).is_file():
        raise DatabaseError(f"Profile {new!r} already exists (choose another name)")
    data = prof.to_dict()
    data["name"] = new
    path = save_profile(data)
    console.print(f"[{GREEN}]▌[/] Duplicated: {old} -> {new} ({path})")
    return 0


#: Copy-paste block for Termux ~/.bashrc. Uses $HOME/rowreroll by default; if the
#: project lives elsewhere in Termux, change that one path (or use $PWD, see
#: the dynamic variant printed by `cmd_alias` docs). PYTHONPATH makes `xpl`
#: work from any directory, not only from the project root. The block is
#: wrapped in `# >>> RowRoll >>>` markers so install.sh can later remove or
#: replace it idempotently (a stale alias would shadow a pip-installed `xpl`).
TERMUX_BASHRC_SNIPPET: str = """\
# --- RowRoll (Termux) ---
cat >> ~/.bashrc <<'EOF'

# >>> RowRoll >>>
export XPL_HOME="$HOME/rowreroll"
alias xpl='PYTHONPATH="$XPL_HOME${PYTHONPATH:+:$PYTHONPATH}" python3 -m xpl_manager'
# <<< RowRoll <<<
EOF

source ~/.bashrc
xpl --help
"""


def cmd_alias(args: Namespace) -> int:
    """Print the Termux ~/.bashrc snippet that installs the `xpl` command."""
    _header("Termux: add `xpl` to ~/.bashrc")
    console.print(
        "Run this in Termux (adjust $HOME/rowreroll if the project is elsewhere):"
    )
    console.print(TERMUX_BASHRC_SNIPPET)
    console.print(
        f"[{DIM}]Only works in interactive shells (aliases don't apply to scripts). "
        "If your project folder has a different path, replace $HOME/rowreroll above.[/]"
    )
    return 0


#: Commands that need a reachable xlua.db (checked in __main__ before dispatch).
DB_COMMANDS = frozenset({"apply", "regen", "verify", "backup", "current"})

#: (handler, help text) in display order — consumed by __main__.build_parser.
COMMANDS: dict[str, tuple] = {
    "list": (cmd_list, "List saved profiles"),
    "gen": (cmd_gen, "Generate a new profile"),
    "apply": (cmd_apply, "Apply a saved profile"),
    "regen": (cmd_regen, "Full regen: new profile, save, apply"),
    "verify": (cmd_verify, "Verify assignments table"),
    "backup": (cmd_backup, "Back up current DB settings"),
    "current": (cmd_current, "Show current DB settings"),
    "devices": (cmd_devices, "List available device profiles"),
    "dbpath": (cmd_dbpath, "Show resolved xlua.db path (auto-discovery diagnostics)"),
    "doctor": (cmd_doctor, "Self-check: Python, su, database, profiles, Download"),
    "export": (cmd_export, "Export a profile to a JSON file"),
    "export-all": (cmd_export_all, "Export ALL profiles in one bundle file (Download folder)"),
    "backup-all": (cmd_export_all, "Alias of export-all"),
    "import": (cmd_import, "Import a profile from a JSON file"),
    "import-bundle": (cmd_import_bundle, "Restore profiles from a bundle file"),
    "delete": (cmd_delete, "Delete profile(s)"),
    "rename": (cmd_rename, "Rename a saved profile"),
    "duplicate": (cmd_duplicate, "Duplicate a saved profile"),
    "alias": (cmd_alias, "Print bashrc aliases"),
}
