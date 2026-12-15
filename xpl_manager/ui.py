"""Rich-based interactive TUI for RowRoll (MiTool-inspired).

This is the single interactive implementation. ``__main__`` no longer keeps
its own menu; the CLI in ``commands.py`` handles one-shot invocations.
Every action is guarded so a DB/IO failure shows a one-line error and
returns to the menu instead of crashing the TUI.
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.padding import Padding
from rich.text import Text

from .config import (
    APP_NAME,
    DIM,
    GREEN,
    MARKER,
    ORANGE,
    RED,
    REGEN_KEEP,
    VERSION,
    WHITE,
    YELLOW,
)
from .database import (
    SNAPSHOT_PREFIX,
    DB,
    DatabaseError,
    export_all_profiles,
    get_active_profile,
    import_bundle,
    list_bundles,
    prune_regen_profiles,
    resolve_download_dir,
    save_profile,
    target_packages,
)
from .devices import DEVICE_PROFILES, DEVICE_PROFILES_BY_ID
from .generators import generate_profile
from .shell import apply_workflow
from .terminal import restore_terminal

def _clamp_width(columns: int) -> int:
    """Clamp a detected terminal width to a sane range for phones/desktops."""
    if columns <= 0:
        columns = 80
    return max(40, min(columns, 100))


def _console_width() -> int:
    try:
        return _clamp_width(shutil.get_terminal_size().columns)
    except OSError:
        return 80


def _ensure_utf8_stdio() -> None:
    """Force UTF-8 stdio (errors=replace) so glyphs never crash output.

    The UI uses a few non-ASCII markers (▌, ›, •). On Termux/Android
    stdio is already UTF-8, but on legacy Windows consoles (cp1252) writing
    them raises UnicodeEncodeError — which, being a ValueError, could even
    be swallowed by error handlers meant for other failures. Reconfiguring
    to UTF-8 with replacement makes output degrade gracefully anywhere.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_ensure_utf8_stdio()

# Explicit (clamped) width: on Android/Termux the auto-detected width can be
# far wider/narrower than the visible terminal, which made rendered output
# wrap/shift unexpectedly. All lists below are plain numbered text lines
# (no tables/panels): they reflow naturally at any terminal width.
console = Console(width=_console_width())


def _reset_terminal() -> None:
    """Restore cooked-mode termios (delegates to :mod:`xpl_manager.terminal`).

    Kept as a ui-level name so prompts and the menu loop share one entry
    point; the implementation also runs after every ``su`` subprocess in
    :mod:`xpl_manager.database`, before every prompt, after every prompt,
    and at the top of every menu repaint.
    """
    restore_terminal()


def ask_text(prompt: str) -> str:
    """Plain stdlib input prompt.

    Deliberately avoids rich.prompt.Prompt: on Termux its redraw/default
    rendering (`Press Enter to continue ():`) looked shifted/broken and
    confused Enter handling. The terminal is reset to cooked mode first
    (see :func:`_reset_terminal`) and buffered output is flushed, so the
    prompt always starts at column 0 and Enter always submits.
    Raises KeyboardInterrupt/EOFError to the caller. Prompts must not start
    with ``"\\n"`` (print a blank line via the console instead): a newline
    inside the prompt text is exactly what libedit/redraw mishandles.
    """
    _reset_terminal()
    try:
        console.flush()
    except Exception:
        pass
    sys.stdout.flush()
    try:
        return input(prompt)
    finally:
        # libedit/editline may itself leave the tty raw on return; restore
        # cooked mode so the *next* printed lines start at column 0.
        _reset_terminal()


def confirm(question: str) -> bool:
    """Yes/no confirmation via :func:`ask_text` (default: No)."""
    return ask_text(f"{MARKER} {question} [y/N] ").strip().lower() in ("y", "yes")

# Streamlined around the workflows actually used day-to-day
# (apply + regen). Diagnostics from the old menu (generate-only, view
# settings, verify, device list) remain available as CLI commands:
# `xpl gen`, `xpl current`, `xpl verify`, `xpl devices`, `xpl dbpath`.
MENU_ITEMS = [
    ("1", "List & Apply Profile"),
    ("2", "Full Regeneration (regen)"),
    ("3", "Backup & Restore..."),
    ("4", "Delete Profile(s)"),
    ("0", "Exit"),
]

BACKUP_MENU_ITEMS = [
    ("1", "Export ALL profiles to Download (1 file)"),
    ("2", "Import / Restore bundle..."),
    ("3", "Backup current DB settings"),
    ("0", "Back to main menu"),
]


def print_header(profile_count: int, active: str | None) -> None:
    console.print()
    # Two-tone wordmark (MiTool style: Mi white + Tool orange, no space).
    # Split APP_NAME at its camelCase boundary (Row|Roll) or first space.
    split = next((i for i in range(1, len(APP_NAME)) if APP_NAME[i].isupper() and APP_NAME[i - 1].islower()), None)
    if split is None:
        brand, _, rest = APP_NAME.partition(" ")
        wordmark = f"[{WHITE}]{brand}[/]" + (f"[{ORANGE}] {rest}[/]" if rest else "")
    else:
        wordmark = f"[{WHITE}]{APP_NAME[:split]}[/][{ORANGE}]{APP_NAME[split:]}[/]"
    console.print(f"[{ORANGE}]{MARKER}[/] {wordmark}  [{DIM}]v{VERSION}[/]")
    targets = ", ".join(pkg.rsplit(".", 1)[-1] for pkg in target_packages())
    console.print(f"  [{DIM}]Targets: {escape(targets)}  |  Profiles: {profile_count}  |  Active: {active or 'none'}[/]\n")


def print_menu() -> None:
    for key, desc in MENU_ITEMS:
        if key == "0":
            console.print()  # MiTool style: quit/exit separated by a blank line
        console.print(f"  [{ORANGE}]{key}[/]  {desc}")
    console.print(f"  [{DIM}]Diagnostics via CLI: gen / current / verify / devices / dbpath / doctor[/]")
    console.print()


def prompt_choice(valid: set[str], label: str = "Choice") -> str:
    """Ask until the user enters one of ``valid`` (``q`` always allowed)."""
    choices = set(valid) | {"q"}
    while True:
        answer = ask_text(f"{MARKER} {label} › ").strip().lower()
        if answer in choices:
            return answer
        console.print(f"[{RED}]▌[/] Invalid choice. Pick one of: {', '.join(sorted(choices))}")


def get_choice() -> str:
    return prompt_choice({key for key, _ in MENU_ITEMS})


def _by_created(profiles: list[dict]) -> list[dict]:
    return sorted(profiles, key=lambda p: (p.get("created", ""), str(p.get("name", ""))), reverse=True)


def _grouped(profiles: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split into (regular profiles, auto-snapshots), each newest-first.

    Auto-snapshots are rollback copies taken before every apply; listing
    them after real profiles keeps the daily-use entries on the first
    screen (they still apply/delete exactly like any other profile).
    """
    regular = _by_created([p for p in profiles if not str(p.get("name", "")).startswith(SNAPSHOT_PREFIX)])
    snapshots = _by_created([p for p in profiles if str(p.get("name", "")).startswith(SNAPSHOT_PREFIX)])
    return regular, snapshots


def _sorted(profiles: list[dict]) -> list[dict]:
    """Display order everywhere: regular profiles first, then snapshots."""
    regular, snapshots = _grouped(profiles)
    return regular + snapshots


def _section(title: str) -> None:
    """One-line section heading (replaces boxed panel titles)."""
    console.print(f"\n[{ORANGE}]{MARKER}[/] [{WHITE}]{escape(title)}[/]")


def _numbered(index: int, main: str, detail: str | None = None, *, active: bool = False) -> None:
    """One list item: bold main line + optional dim detail line.

    This is the only list style in the TUI — no tables. On a narrow phone
    terminal each item stays readable (detail wraps on its own indented
    line) instead of columns being squeezed or cut off.
    """
    style = GREEN if active else WHITE
    badge = f"  [{YELLOW}][ACTIVE][/]" if active else ""
    console.print(f"  [{ORANGE}]{index}.[/] [{style}]{escape(main)}[/]{badge}")
    if detail:
        console.print(f"     [{DIM}]{escape(detail)}[/]")


def show_profiles_list(profiles: list[dict], active_name: str | None = None, title: str = "Profiles") -> None:
    if not profiles:
        console.print(f"[{YELLOW}]No profiles found. Create one first: menu 2 (regen) or CLI `xpl gen`[/]")
        return
    _section(title)
    regular, snapshots = _grouped(profiles)
    for i, p in enumerate(regular + snapshots, 1):
        if snapshots and i == len(regular) + 1:
            console.print(f"  [{DIM}]-- auto-snapshots (rollback copies) --[/]")
        created = p.get("created", "?")
        if created != "?":
            created = created[:19].replace("T", " ")
        detail = (
            f"{p.get('device', '?')} • Android {p.get('android') or '?'} • "
            f"{p.get('count', 0)} settings • {created}"
        )
        _numbered(i, str(p["name"]), detail, active=p["name"] == active_name)


# Backward-compatible alias (older name from the table-based UI).
show_profiles_table = show_profiles_list


def select_profile_to_apply(profiles: list[dict], active_name: str | None) -> str | None:
    """Show the profile list and ask which profile to apply. None = back/cancel.

    Typing a number selects from the current view; typing text instead
    filters the full list by name/device substring and re-lists. That
    keeps long lists usable on a phone screen without an extra prompt
    for the common short-list case (just type the number).
    """
    view = _sorted(profiles)
    while True:
        show_profiles_list(view, active_name, title="Select Profile to Apply")
        answer = ask_text(f"{MARKER} Profile number / filter text (Enter/q to go back): ").strip()
        if not answer or answer.lower() in ("q", "quit", "exit"):
            return None
        try:
            idx = int(answer) - 1
        except ValueError:
            needle = answer.lower()
            view = [
                p
                for p in _sorted(profiles)
                if needle in str(p.get("name", "")).lower() or needle in str(p.get("device", "")).lower()
            ]
            if view:
                console.print(f"[{DIM}]Filtered to {len(view)} profile(s) matching '{escape(answer)}'[/]")
            else:
                console.print(f"[{RED}]No profiles match '{escape(answer)}'.[/]")
                view = _sorted(profiles)
            continue
        if not 0 <= idx < len(view):
            console.print(f"[{RED}]Number out of range (1..{len(view)}).[/]")
            continue
        return view[idx]["name"]


def select_device() -> str | None:
    """Show the device list; returns a device id, or None for random."""
    _section("Select Device (Enter = random)")
    for i, d in enumerate(DEVICE_PROFILES, 1):
        detail = (
            f"{d.soc} • Android {','.join(d.builds)} • "
            f"{d.display_width}x{d.display_height} • {d.ram_total_gb} GB RAM"
        )
        _numbered(i, f"{d.manufacturer} {d.model}", detail)
    answer = ask_text(f"{MARKER} Device number [Enter = random]: ")
    if not answer.strip():
        return None
    try:
        idx = int(answer) - 1
    except ValueError:
        console.print(f"[{YELLOW}]Invalid number, using a random device.[/]")
        return None
    return DEVICE_PROFILES[idx].id if 0 <= idx < len(DEVICE_PROFILES) else None


def _device_for(device_id: str | None):
    return DEVICE_PROFILES_BY_ID.get(device_id) if device_id else None


def generate_profile_ui(device_id: str | None = None) -> None:
    device = _device_for(device_id) or _device_for(select_device())
    prof = generate_profile(device)
    path = save_profile(prof)
    console.print(f"\n[{GREEN}]▌[/] Profile generated and saved:")
    console.print(f"  Name:     {prof['name']}")
    console.print(f"  Device:   {prof['device']} (Android {prof['android']})")
    console.print(f"  Settings: {len(prof['settings'])}")
    console.print(f"  Path:     {path}")


def apply_profile_ui(name: str) -> str:
    """Apply a profile; returns its name (now the active profile)."""
    prof = DB.load(name)
    if prof is None:
        raise DatabaseError(f"Profile not found: {name!r}")
    console.print(f"  Applying: {prof.name} ({len(prof.settings)} settings)…")
    apply_workflow(prof.settings)
    console.print(f"[{GREEN}]▌[/] Profile applied!")
    return prof.name


def backup_profile_ui() -> str:
    """Back up current settings; returns the backup profile name."""
    name = ask_text(f"{MARKER} Backup name (Enter for auto): ")
    path = DB.backup(name.strip() or None)
    console.print(f"[{GREEN}]▌[/] Backup saved:")
    # console.indent makes wrapped continuation lines keep the left margin
    # instead of falling back to column 0 (looked like a left shift).
    console.print(Padding(Text(str(path), style=DIM), (0, 0, 0, 2)))
    return path.stem


def export_all_ui() -> None:
    """Export every profile into one bundle file in the Download folder."""
    path, count = export_all_profiles()
    console.print(f"[{GREEN}]▌[/] Exported {count} profile(s) to one file:")
    console.print(Padding(Text(str(path), style=DIM), (0, 0, 0, 2)))


def _ask_conflict_policy() -> str:
    mapping = {"r": "rename", "rename": "rename", "s": "skip", "skip": "skip", "o": "overwrite", "overwrite": "overwrite"}
    while True:
        answer = ask_text(f"{MARKER} If a name already exists: [r]ename (safe) / [s]kip / [o]verwrite: ").strip().lower()
        if not answer:
            return "rename"
        if answer in mapping:
            return mapping[answer]
        console.print(f"[{RED}]Pick r, s or o (or just press Enter for rename).[/]")


def import_bundle_ui() -> list[str]:
    """Pick a bundle (newest in Download by default, or a path) and restore it.

    Returns the names actually imported (empty on cancel/error paths).
    """
    bundles = list_bundles()
    if bundles:
        _section("Bundles in Download")
        for i, bundle in enumerate(bundles, 1):
            try:
                modified = datetime.fromtimestamp(bundle.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            except OSError:
                modified = "?"
            _numbered(i, bundle.name, f"Modified {modified}")
    else:
        console.print(f"[{YELLOW}]No bundles in {resolve_download_dir()} yet — export first (menu 3 > 1), or paste a path below.[/]")

    answer = ask_text(f"{MARKER} Bundle number / file path (Enter = newest): ").strip()
    if not answer:
        if not bundles:
            console.print(f"[{RED}]No bundle to import.[/]")
            return []
        source: Path = bundles[0]
    elif answer.isdigit():
        idx = int(answer) - 1
        if not 0 <= idx < len(bundles):
            console.print(f"[{RED}]Number out of range (1..{len(bundles)}).[/]")
            return []
        source = bundles[idx]
    else:
        source = Path(answer).expanduser()

    result = import_bundle(source, on_conflict=_ask_conflict_policy())
    for name in result["imported"]:
        console.print(f"  [{GREEN}]Imported:[/] {name}")
    for name in result["skipped"]:
        console.print(f"  [{YELLOW}]Skipped (exists):[/] {name}")
    for error in result["errors"]:
        console.print(f"[{RED}]▌[/] {error}")
    console.print(
        f"[{GREEN}]▌[/] Done: {len(result['imported'])} imported, "
        f"{len(result['skipped'])} skipped, {len(result['errors'])} error(s)"
    )
    return list(result["imported"])


def backup_restore_menu(active: str | None) -> str | None:
    """Backup & Restore submenu. Returns the (possibly updated) active profile."""
    while True:
        console.print(f"\n[{ORANGE}]{MARKER}[/] [{WHITE}]Backup & Restore[/]")
        for key, desc in BACKUP_MENU_ITEMS:
            console.print(f"  [{ORANGE}]{key}[/]  {desc}")
        console.print()
        choice = prompt_choice({key for key, _ in BACKUP_MENU_ITEMS}, label="Backup & Restore")
        if choice in ("0", "q"):
            return active
        try:
            if choice == "1":
                export_all_ui()
            elif choice == "2":
                imported = import_bundle_ui()
                if imported and confirm("Apply an imported profile now?"):
                    name = select_profile_to_apply(
                        [p for p in DB.list() if p["name"] in imported], active
                    )
                    if name:
                        active = apply_profile_ui(name)
            elif choice == "3":
                active = backup_profile_ui()
        except (DatabaseError, OSError, ValueError) as exc:
            console.print(f"[{RED}]▌[/] Error: {exc}")


def delete_profiles_ui(profiles: list[dict]) -> list[str]:
    """Delete by entering space-separated numbers (e.g. ``1 3``).

    Returns the names actually deleted.
    """
    if not profiles:
        console.print(f"[{YELLOW}]No profiles to delete[/]")
        return []
    show_profiles_list(profiles, title="Select Profiles to Delete")
    answer = ask_text(f"{MARKER} Numbers to delete, space-separated (Enter to cancel): ")
    if not answer.strip():
        return []
    ordered = _sorted(profiles)
    try:
        indices = [int(tok) - 1 for tok in answer.split()]
    except ValueError:
        console.print(f"[{RED}]Invalid input.[/]")
        return []
    names = [ordered[i]["name"] for i in dict.fromkeys(indices) if 0 <= i < len(ordered)]
    if not names:
        console.print(f"[{YELLOW}]No valid profiles selected.[/]")
        return []
    console.print(f"\n  [{RED}]Will delete {len(names)} profile(s):[/]")
    for name in names:
        console.print(f"  - {name}")
    if not confirm("Confirm deletion?"):
        console.print(f"[{YELLOW}]Cancelled[/]")
        return []
    deleted = [name for name in names if DB.delete(name)]
    for name in deleted:
        console.print(f"  [{GREEN}]Deleted:[/] {name}")
    console.print(f"[{GREEN}]▌[/] Done!")
    return deleted


def view_current_settings() -> None:
    settings = DB.get_settings()
    _section(f"Current Settings ({len(settings)})")
    if not settings:
        console.print(f"[{YELLOW}]No settings for this package in the DB.[/]")
        return
    for key in sorted(settings):
        console.print(f"  [{WHITE}]{escape(key)}[/] [{DIM}]= {escape(settings[key])}[/]")


def verify_assignments() -> None:
    rows = DB.verify_assignments()
    _section("Hook Assignments")
    if not rows:
        console.print(f"[{YELLOW}]No assignments found for this package.[/]")
        return
    for hook, value in rows:
        console.print(f"  [{WHITE}]{escape(hook)}[/]")
        console.print(f"    [{DIM}]-> {escape(value)}[/]")
    console.print(f"[{GREEN}]Total: {len(rows)} hooks assigned[/]")


def show_devices() -> None:
    _section("Available Device Profiles")
    for d in DEVICE_PROFILES:
        console.print(f"  [{WHITE}]{escape(f'{d.manufacturer} {d.model}')}[/]  [{DIM}]{escape(d.id)}[/]")
        detail = f"{d.soc} • Android {','.join(d.builds)} • {d.display_width}x{d.display_height} • {d.ram_total_gb} GB RAM"
        console.print(f"    [{DIM}]{escape(detail)}[/]")


def full_regeneration() -> str:
    """Generate a fresh profile, save it, then apply it (game restarted).

    Returns the new profile name (now the active profile).
    """
    console.print(f"\n[{ORANGE}]{MARKER}[/] [{WHITE}]Full Account Regeneration[/]")
    device = _device_for(select_device())
    prof = generate_profile(device, name="regen_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    path = save_profile(prof)  # save first so the profile survives an apply failure
    console.print(f"[{GREEN}]▌[/] Generated and saved:")
    console.print(Padding(Text(str(path), style=DIM), (0, 0, 0, 2)))
    apply_workflow(prof["settings"])
    console.print(f"[{GREEN}]▌[/] Regeneration complete! New profile: {prof['name']}")
    # Housekeeping only after a successful regen+apply; a prune failure must
    # not turn that success into an error. The new profile is the newest
    # regen_* entry, so it always survives pruning.
    try:
        pruned = prune_regen_profiles()
    except (DatabaseError, OSError) as exc:
        console.print(f"[{YELLOW}]▌[/] Could not prune old regen profiles: {exc}")
    else:
        if pruned:
            console.print(f"  [{DIM}]Pruned {pruned} old regen profile(s) (keeping newest {REGEN_KEEP})[/]")
    return prof["name"]


def _safe_active_profile(profiles: list[dict]) -> str | None:
    try:
        return get_active_profile(profiles)
    except (DatabaseError, OSError):
        return None


def run_tui() -> None:
    """Interactive menu loop. The only TUI entry point.

    The active profile is resolved **once** at startup (one ``su`` query) and
    then tracked locally: apply/regen/backup update it to the profile they
    just wrote, delete clears it if needed. Previously every loop iteration
    re-queried the DB through ``su`` — on Termux/Magisk that can stall for
    seconds behind a root prompt, which looked like Enter did nothing.
    """
    profiles = DB.list()
    active = _safe_active_profile(profiles)
    while True:
        try:
            profiles = DB.list()
            if active is not None and active not in {p["name"] for p in profiles}:
                active = None
            # Repaint from column 0: the previous action ran `su`
            # subprocesses which can leave the tty raw (LF without CR),
            # shifting every line by the previous line's length.
            _reset_terminal()
            print_header(len(profiles), active)
            print_menu()
            choice = get_choice()

            if choice in ("0", "q"):
                console.print(f"[{ORANGE}]Goodbye![/]")
                return

            try:
                if choice == "1":
                    name = select_profile_to_apply(profiles, active)
                    if name:
                        active = apply_profile_ui(name)
                elif choice == "2":
                    active = full_regeneration()
                elif choice == "3":
                    active = backup_restore_menu(active)
                elif choice == "4":
                    deleted = delete_profiles_ui(profiles)
                    if active in deleted:
                        active = None
            except (DatabaseError, OSError, ValueError) as exc:
                console.print(f"[{RED}]▌[/] Error: {exc}")
            # No "press Enter to continue" pause: go straight back to the menu.
        except (KeyboardInterrupt, EOFError):
            console.print(f"\n[{ORANGE}]Goodbye![/]")
            return
