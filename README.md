# ▌ RowRoll

[![CI](https://github.com/mindvoe/rowreroll/actions/workflows/test.yml/badge.svg)](https://github.com/mindvoe/rowreroll/actions/workflows/test.yml)
[![Version](https://img.shields.io/github/v/tag/mindvoe/rowreroll?label=version&color=blue)](https://github.com/mindvoe/rowreroll/releases)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)

Guest identities, rerolled in one tap.

RowRoll creates a fresh spoofed device identity for the **Ragnarok World**
guest flow (`com.ggv.roworldsea.website` and the Play Store
`com.ggv.roworldsea.aos` build): generate a randomized profile, apply it to
XPrivacyLua (`eu.faircode.xlua`), restart the game — a brand-new guest
identity every reroll.

> Not affiliated with Gravity or the Ragnarok trademark owners. Use at your
> own risk and responsibility.

## Features

- **One-tap reroll** — generate a complete device identity (fingerprint, IMEI
  with valid Luhn check digit, ICCID, DRM ID, MAC, IMSI, …), consistent per
  selected device model (display, RAM, GPU, User-Agent all agree).
- **Auto-detected game variants** — applies to whichever of `.website` / `.aos`
  is installed (both, if both are present). Override with `XPL_PACKAGE_NAME`.
- **Auto-discovered XPL database** — finds `/data/misc/xplex-*/xlua.db`
  (the UUID differs per install). Override with `XPL_DB_PATH` / `XPL_DB_DIR`.
- **Auto-snapshots** — before every apply/reroll, the current DB settings are
  saved as `autosnap_<timestamp>` (newest 5 kept) for one-step rollback.
- **Regen housekeeping** — after each successful reroll only the newest 20
  `regen_*` profiles are kept (`XPL_REGEN_KEEP` overrides); older superseded
  identities are pruned with a printed note.
- **Bundle backup/restore** — export *all* profiles into a single
  `*.xplbundle.json` in your Download folder; restore later with
  rename/skip/overwrite conflict handling.
- **Scoped guest-cache clearing** — only RiverSDK/guest artefacts are removed;
  game databases and assets are never deleted wholesale.
- **`xpl doctor`** — self-check for Python, `su`, database path/readability,
  detected targets, profile store, and Download writability.
- **Windows dev mode** — against a copied `xlua.db`, list/apply/inspect work
  via the stdlib `sqlite3` backend (no `su` needed).

## Requirements

- Android with **Magisk root** (tested on Android 12) and **Termux**
- **XPrivacyLua** installed, with the game added/restricted in it
- A guest-capable build of the game (either variant above)
- Python ≥ 3.10 (the installer below installs it in Termux)

## Install (Termux)

```bash
# 1. Shared-storage permission (recommended first, one time; approve the
#    system dialog). install.sh no longer blocks without it — bundle exports
#    fall back to ~/.xpl_profiles/exports/ until storage is granted.
termux-setup-storage

# 2. Put this project folder somewhere stable, e.g. ~/rowreroll
#    (the folder containing pyproject.toml and install.sh), then:
cd ~/rowreroll

# 3. Install Python + the `xpl` command
bash install.sh

# 4. Open a NEW Termux session, then verify:
xpl doctor
xpl dbpath
```

`install.sh` installs Python/pip if needed, then `pip install -e .`, which
provides a real `xpl` command (from `pyproject.toml`) usable from any
directory. If that fails (e.g. offline), install.sh falls back to a `.bashrc`
alias instead — or add it manually:

```bash
cat >> ~/.bashrc <<'EOF'

# >>> RowRoll >>>
export XPL_HOME="$HOME/rowreroll"
alias xpl='PYTHONPATH="$XPL_HOME${PYTHONPATH:+:$PYTHONPATH}" python3 -m xpl_manager'
# <<< RowRoll <<<
EOF
source ~/.bashrc
```

(Adjust `$HOME/rowreroll` if the project lives elsewhere. `xpl alias` prints
this snippet.)

## Usage

Interactive menu — just run `xpl`:

```text
▌ RowRoll  v2.5.0
  Targets: website, aos  |  Profiles: 5  |  Active: regen_20261215_203041

  1  List & Apply Profile
  2  Full Regeneration (regen)
  3  Backup & Restore...
  4  Delete Profile(s)

  0  Exit
```

Backup & Restore submenu: export all profiles to Download (one file),
import/restore a bundle, or back up the current DB settings.

One-shot CLI:

| Command | Description |
|---|---|
| `xpl` | Interactive menu |
| `xpl regen [device]` | New random profile, save, apply (game restarts) |
| `xpl gen [device]` | Generate + save only |
| `xpl apply <name> [-y]` | Apply a saved profile |
| `xpl list` | List profiles (`[ACTIVE]` = matches current DB) |
| `xpl delete <name>...` | Delete profile(s) |
| `xpl rename <name> <new_name>` | Rename a profile (settings/timestamp preserved) |
| `xpl duplicate <name> [new_name]` | Duplicate a profile (default `<name>_copy`) |
| `xpl export-all` / `xpl backup-all` | All profiles → one bundle file in Download |
| `xpl import-bundle <file> [--on-conflict rename\|skip\|overwrite]` | Restore a bundle |
| `xpl backup [name]` | Snapshot current DB settings to a profile |
| `xpl current` / `xpl verify` | Show DB settings / hook assignments |
| `xpl devices` | List spoofable device models |
| `xpl dbpath` | Show resolved `xlua.db` path and how it was found |
| `xpl doctor` | Environment self-check |
| `xpl alias` | Print the Termux `.bashrc` snippet |

## Where things live

| What | Where |
|---|---|
| Profiles | `~/.xpl_profiles/*.json` (`autosnap_*` = automatic safety copies) |
| Bundle exports | `~/storage/shared/Download/xpl_profiles_*.xplbundle.json` (fallback: `~/.xpl_profiles/exports/`) |
| XPL database | `/data/misc/xplex-<uuid>/xlua.db` (auto-discovered) |

## Configuration (environment variables)

| Variable | Effect |
|---|---|
| `XPL_PACKAGE_NAME` | Single explicit target package (overrides auto-detection) |
| `XPL_DB_PATH` | Exact `xlua.db` file/dir (highest priority DB resolution) |
| `XPL_DB_DIR` | Directory to search for `xplex-*/xlua.db` |
| `XPL_DOWNLOAD_DIR` | Bundle export folder (overrides Download detection) |
| `XPL_PROFILES_DIR` | Profile store directory |

## Troubleshooting

- **`xpl` not found after install:** open a new Termux session (PATH/hash) or
  run `hash -r`. With the alias fallback, re-run `source ~/.bashrc`.
- **Bundle landed in `~/.xpl_profiles/exports/` instead of Download:** run
  `termux-setup-storage` once and grant the permission, then export again.
- **Database not found:** run `xpl dbpath` — it prints exactly what was
  searched. Make sure XPrivacyLua has created its database (open it once,
  restrict the game), or set `XPL_DB_PATH` explicitly.
- **`su` prompts / hangs:** grant root to Termux in Magisk (Superuser tab).
  `xpl doctor` distinguishes missing `su` from DB problems.
- **Output looked shifted/garbled (old versions):** fixed — terminal mode is
  restored after every `su` call and prompt. If a session ever looks stuck,
  close and reopen Termux once.

## Development

```text
rowreroll/
├── pyproject.toml          # package metadata, `xpl` entry point
├── install.sh              # Termux installer
├── xpl_manager/            # the app (config, models, devices, generators,
│                           #   hooks, database, shell, terminal, ui, commands)
└── tests/                  # unittest suite (no extra test dependencies)
```

Run the tests (Windows, Linux, or Termux):

```bash
python -m compileall -q xpl_manager tests
python -m unittest discover -s tests
```

CI (`.github/workflows/test.yml`) runs the same suite on Ubuntu and Windows
across Python 3.10–3.13, plus an `install-smoke` job on Ubuntu that executes
`install.sh` end-to-end from a clean clone (fresh `$HOME`, no shared storage)
and exercises the `.bashrc` alias-fallback path with a simulated pip failure.
The Windows-only sqlite backend tests are skipped
on Linux and vice versa for Android-shell paths (mocked).

## License

MIT License — see the [LICENSE](LICENSE) file. Copyright (c) 2026 mindvoe.
