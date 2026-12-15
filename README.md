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
- **Organised profile lists** — auto-snapshots are grouped after your real
  profiles (rollback copies stay one tap away without crowding the apply
  list), and the apply prompt accepts filter text (name/device substring)
  for long lists. `xpl rename` / `xpl duplicate` manage names from the CLI.
- **Bundle backup/restore** — export *all* profiles into a single
  `*.xplbundle.json` in your Download folder; restore later with
  rename/skip/overwrite conflict handling.
- **Scoped guest-cache clearing** — only RiverSDK/guest artefacts are removed;
  game databases and assets are never deleted wholesale.
- **`xpl doctor`** — self-check for Python, actual root (probes `su -c id`
  and prints its SELinux context, so Magisk/APatch/KernelSU setups are
  distinguishable at a glance), database path/readability, detected
  targets, profile store, and Download writability.
- **Windows dev mode** — against a copied `xlua.db`, list/apply/inspect work
  via the stdlib `sqlite3` backend (no `su` needed).

## Requirements

- **Rooted Android + Termux** — root via Magisk is tested on Android 12;
  APatch/KernelSU setups go through the same `su -c` path (run
  `xpl doctor` after install to confirm your setup end-to-end)
- **XPrivacyLua** installed, with the game added/restricted in it
- A guest-capable build of the game (either variant above)
- Python ≥ 3.10 — the installer below installs it in Termux when missing

## Install (Termux)

From a fresh Termux, this is the whole flow:

```bash
# 0. Refresh Termux itself first (current package lists, signing keys and
#    mirrors). Fast on a fresh install; on a long-used Termux this updates
#    every package and may take a few minutes.
pkg update -y && pkg upgrade -y

# 1. Clone into a stable folder (install.sh installs Python/pip itself
#    when they are missing; git is the only prerequisite to fetch first)
pkg install -y git
git clone https://github.com/mindvoe/rowreroll.git ~/rowreroll
cd ~/rowreroll

# 2. Install the `xpl` command (safe to re-run any time)
bash install.sh

# 3. Verify (new Termux session, or same session after `hash -r`):
xpl doctor   # expect a final line: all critical checks passed
xpl dbpath

# Optional, once: shared-storage permission so bundle exports land in
# Download/ instead of ~/.xpl_profiles/exports/ (approve the dialog;
# the app falls back gracefully until this is granted)
termux-setup-storage
```

To pin a specific release instead of latest master:
`git checkout v2.5.5` right after cloning.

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

### Update

```bash
cd ~/rowreroll && git pull && bash install.sh
```

Re-running `install.sh` is safe: it reinstalls the editable package,
removes any stale `.bashrc` alias block, and verifies the command.

### Uninstall

```bash
python3 -m pip uninstall xpl-manager
# if present, delete the `# >>> RowRoll >>>` … `# <<< RowRoll <<<` block
# from ~/.bashrc, then optionally remove your saved profiles:
rm -rf ~/.xpl_profiles ~/rowreroll
```

## Usage

Interactive menu — just run `xpl`:

<p align="center">
  <img src="docs/rowroll-tui.png" width="480" alt="RowRoll interactive menu in Termux: List & Apply Profile, Full Regeneration (regen), Backup & Restore, Delete Profile(s), Exit">
</p>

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
| `XPL_REGEN_KEEP` | Newest `regen_*` profiles kept after a regen (default 20) |

## Troubleshooting

- **`xpl` not found after install:** open a new Termux session (PATH/hash) or
  run `hash -r`. With the alias fallback, re-run `source ~/.bashrc`.
- **Install ran offline / pip failed:** `install.sh` falls back to a
  `.bashrc` alias and says so. Re-run `bash install.sh` once back online to
  switch to the real pip-installed `xpl` command (the alias block is
  removed automatically).
- **Bundle landed in `~/.xpl_profiles/exports/` instead of Download:** run
  `termux-setup-storage` once and grant the permission, then export again.
- **Database not found:** run `xpl dbpath` — it prints exactly what was
  searched. Make sure XPrivacyLua has created its database (open it once,
  restrict the game), or set `XPL_DB_PATH` explicitly.
- **`su` prompts / hangs / probe fails:** grant root to Termux in your root
  manager (Magisk Superuser tab, APatch/KernelSU app list). `xpl doctor`
  distinguishes three cases — `su` missing, `su` present but the root
  probe denied (it prints the resolved `su` path), and DB problems — and
  shows the SELinux context (e.g. `u:r:magisk:s0`) when root works.
- **Output looked shifted/garbled (old versions):** fixed — terminal mode is
  restored after every `su` call and prompt. If a session ever looks stuck,
  close and reopen Termux once.
- **`pkg update` fails with mirror/repository errors:** your Termux is old
  enough that its configured mirror rotated — run `termux-change-repo`,
  pick a close mirror, then repeat step 0 of the install.
- **Still broken:** please open a [bug report](https://github.com/mindvoe/rowreroll/issues/new?template=bug_report.yml)
  with your `xpl doctor` output — it is the fastest path to a fix.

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
