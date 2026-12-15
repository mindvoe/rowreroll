"""Entry point for RowRoll.

Usage:
    python3 -m xpl_manager            # interactive TUI
    python3 -m xpl_manager list       # one-shot CLI commands
    python3 -m xpl_manager --help     # full help
"""

import argparse
import logging
import sys

from .commands import COMMANDS, DB_COMMANDS
from .config import APP_NAME, DB_GLOB_ANDROID, MARKER, ORANGE, PROFILES_DIR, VERSION
from .database import DatabaseError, database_available, get_db_path
from .devices import DEVICE_PROFILES_BY_ID
from .ui import console, run_tui

logger = logging.getLogger(__name__)

# Exit codes: 0 ok | 1 runtime error / cancelled | 2 usage or DB unavailable | 130 Ctrl-C
EXIT_OK, EXIT_ERROR, EXIT_UNAVAILABLE, EXIT_INTERRUPTED = 0, 1, 2, 130


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xpl",
        description=f"{APP_NAME} v{VERSION} — XPrivacyLua spoofing profiles. "
        f"The xlua.db location is auto-discovered ({DB_GLOB_ANDROID}, newest wins; "
        "the xplex-<uuid> suffix differs per install/device) or overridden with "
        "XPL_DB_PATH / XPL_DB_DIR. Run without a command for the interactive menu.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug logging output")
    sub = parser.add_subparsers(dest="command", metavar="<command>")

    def add(name: str) -> argparse.ArgumentParser:
        handler, help_text = COMMANDS[name]
        p = sub.add_parser(name, help=help_text, description=help_text)
        p.set_defaults(func=handler)
        return p

    add("list")
    p = add("gen")
    p.add_argument("device_id", nargs="?", choices=sorted(DEVICE_PROFILES_BY_ID), help="device id (default: random)")
    p = add("apply")
    p.add_argument("name", help="profile name to apply")
    p.add_argument("-y", "--no-confirm", action="store_true", help="apply without confirmation prompt")
    p = add("regen")
    p.add_argument("device_id", nargs="?", choices=sorted(DEVICE_PROFILES_BY_ID), help="device id (default: random)")
    add("verify")
    p = add("backup")
    p.add_argument("name", nargs="?", help="backup name (default: auto)")
    add("current")
    add("devices")
    add("dbpath")
    add("doctor")
    p = add("export")
    p.add_argument("name", help="profile name to export")
    p.add_argument("out", nargs="?", help="output file (default: <name>_export.json)")
    for alias_name in ("export-all", "backup-all"):
        p = add(alias_name)
        p.add_argument("out", nargs="?", help="output file (default: Download folder, timestamped)")
    p = add("import")
    p.add_argument("file", help="profile JSON file to import")
    p.add_argument("--name", help="import under this name instead of the file's name")
    p = add("import-bundle")
    p.add_argument("file", help="bundle file to restore (or legacy single-profile JSON)")
    p.add_argument(
        "--on-conflict",
        choices=["rename", "skip", "overwrite"],
        default="rename",
        help="what to do when a profile name already exists (default: rename)",
    )
    p = add("delete")
    p.add_argument("names", nargs="+", metavar="name", help="one or more profile names")
    p = add("rename")
    p.add_argument("name", help="existing profile name")
    p.add_argument("new_name", help="new profile name")
    p = add("duplicate")
    p.add_argument("name", help="profile name to duplicate")
    p.add_argument("new_name", nargs="?", help="copy name (default: <name>_copy)")
    add("alias")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    # No subcommand -> interactive TUI. Local actions (gen/list/devices/...)
    # work even without a reachable DB; DB actions report a clear error there.
    if getattr(args, "func", None) is None:
        if not database_available():
            console.print(
                f"[{ORANGE}]{MARKER}[/] XPL database not found "
                f"(looked for {DB_GLOB_ANDROID}).\n"
                f"  Local actions still work; apply/current/verify/backup need "
                f"Termux with root, or XPL_DB_PATH/XPL_DB_DIR set.\n"
                f"  Run 'xpl dbpath' to see exactly where it looked.\n"
                f"  Profiles are stored in: {PROFILES_DIR}"
            )
        try:
            run_tui()
        except KeyboardInterrupt:
            logger.debug("Interrupted in TUI", exc_info=True)
            return EXIT_INTERRUPTED
        return EXIT_OK

    if args.command in DB_COMMANDS:
        try:
            get_db_path()
        except DatabaseError as exc:
            console.print(f"[bold red]{exc}[/]")
            return EXIT_UNAVAILABLE

    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        console.print(f"\n[{ORANGE}]Cancelled[/]")
        return EXIT_INTERRUPTED
    except (DatabaseError, OSError, ValueError) as exc:
        if args.verbose:
            logger.exception("Command failed")
        console.print(f"[bold red]▌ Error: {exc}[/]")
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
