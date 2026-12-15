# Changelog

All notable changes to RowRoll are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [2.5.5] - 2026-12-16

### Fixed

- Installer output fully tidy on device: the setuptools editable
  `BuildBackendWarning` block (which survives `pip -q` because PEP 517
  backends build in the project root) is now suppressed via scoped
  `PYTHONWARNINGS=ignore::UserWarning` on the pip invocation.
  Total installer output is down to the step/result lines only.

## [2.5.4] - 2026-12-16

### Fixed

- **Tidier installer output**: pip now runs quietly
  (`-q --disable-pip-version-check`) from a clean temp cwd, eliminating
  the requirement-chatter flood and setuptools'
  editable-folder `BuildBackendWarning` block; step lines use the same
  `▌` marker as the rest of the app. Real pip errors still print, with
  a manual-debug hint in the offline fallback path.

### Changed

- `DEVELOPMENT_DIARY.md`: owner-reported successful install on a
  **KernelSU** device (2026-12-16) — first non-Magisk root solution
  confirmed working for the install path; APatch still unreported.

## [2.5.3] - 2026-12-16

### Fixed

- **`apply` failure no longer leaves XPL stopped**: when the DB write
  raises after game/XPL were stopped and caches cleared, the workflow
  now reloads XPL best-effort before propagating the original error
  (pre-apply auto-snapshot remains the rollback path).
- **`install.sh` preserves a symlinked `~/.bashrc`** (dotfiles setups):
  the alias-block filter now writes through the symlink instead of
  replacing it via `mv` (which also reset permissions to 0600).

### Changed

- CI actions bumped to `actions/checkout@v7` / `actions/setup-python@v7`
  (drops deprecated Node 20 runtime annotations).
- `DEVELOPMENT_DIARY.md`: fresh-Python install path and the
  backup→regen→restore apply round-trip now device-verified over SSH
  (v2.5.2); remaining open items are hardware-bound (APatch/KernelSU,
  `.aos` variant) or deferred features (BI toggle, screenshot).

## [2.5.2] - 2026-12-16

### Fixed

- **`install.sh` pkg retry**: a failed `pkg install` (stale indexes /
  rotated mirrors on older Termux bootstraps) now triggers one
  `pkg update -y` + retry instead of aborting the install.
- **`xpl doctor` root-probe failure now names the resolved `su` path**,
  making wrong-binary setups (busybox applet vs root-manager su)
  self-diagnosing during root-solution spot-checks.

### Changed

- `DEVELOPMENT_DIARY.md`: P1 batch (v2.5.0) device-verified over SSH;
  offline-fallback restore on device exposed the Termux awk crash
  fixed in 2.5.1.

## [2.5.1] - 2026-12-16

### Fixed

- **`install.sh` .bashrc cleanup no longer depends on `awk`**: Termux'
  awk binary crashes with stack corruption on some builds (including
  `--version`), which silently broke stale-alias removal after a
  successful pip install on device. The filter is now pure bash
  (CRLF-tolerant), with a regression test asserting no awk invocation.

## [2.5.0] - 2026-12-16

### Added

- **Profile list organisation**: auto-snapshots (`autosnap_*` rollback
  copies) are now grouped after regular profiles with a separator, and
  the apply selection accepts filter text (name/device substring) so
  long lists stay usable on a phone screen.
- **Regen housekeeping**: after each successful regen only the newest 20
  `regen_*` profiles are kept (older superseded identities pruned with a
  printed note; override with `XPL_REGEN_KEEP`).
- **`xpl rename <name> <new_name>`** and **`xpl duplicate <name> [new_name]`**
  (default `<name>_copy` with numeric suffixes); both refuse to overwrite
  an existing name and preserve settings/timestamps.
- **Apply-after-import prompt** in the TUI Backup & Restore flow (default
  No, scoped to just-imported profiles).
- README badges (CI status, version, Python).

## [2.4.4] - 2026-12-16

### Fixed

- **`xpl doctor` root check now probes actual root** (`su -c id`, uid=0
  required) instead of only checking that the `su` binary exists and
  overclaiming "root available". Present-but-ungranted `su`
  (APatch/KernelSU/denied Magisk) now fails doctor truthfully, and the
  probe prints the SELinux context (e.g. `u:r:magisk:s0`) so the root
  solution is identifiable at a glance.
- **Build warning on every install removed**: `pyproject.toml` license
  metadata switched from the deprecated TOML table to the SPDX string
  (PEP 639, setuptools>=77), eliminating the `BuildBackendWarning`
  observed during the on-device Termux install.

### Changed

- `DEVELOPMENT_DIARY.md`: P0 fresh-clone install validation now also
  verified on the Android 12 + Magisk device/Termux over SSH (clean clone
  of v2.4.3, `install.sh` end-to-end, `xpl doctor` all checks passed);
  Termux `sshd` auto-start (localhost-only) documented as device setup.

## [2.4.3] - 2026-12-15

### Fixed

- Installer behavioural tests no longer run (and fail) on Windows CI,
  where `bash` resolves to the WSL stub with no installed distribution.
  The harness targets real POSIX bash: Linux CI runs it, Termux runs it
  on device. No runtime behaviour change vs 2.4.2 (which was tagged
  before this CI-only defect was caught).

## [2.4.2] - 2026-12-15

### Added

- `DEVELOPMENT_DIARY.md` — full development log and next-steps roadmap.
- CI `install-smoke` job: executes `install.sh` end-to-end from a clean
  clone (fresh `$HOME`, no `~/storage`, stale `.bashrc` alias seeded) and
  exercises the alias-fallback path with a simulated pip failure.
- `tests/test_installer.py` regression suite for the installer.

### Changed

- Default Termux project path in README/`xpl alias` snippet changed from
  `$HOME/massxpl` to `$HOME/rowreroll` (parent folder renamed to match repo).

### Fixed

- **Termux fresh-clone install (`install.sh`)**, found by executing the
  script in a stubbed Termux harness instead of only syntax-checking it:
  missing `~/storage` no longer aborts the install (bundle exports already
  fall back to `~/.xpl_profiles/exports/`); the `.bashrc` alias fallback is
  now marker-wrapped and idempotent (previously appended a duplicate block
  on every run); a successful pip install removes stale `~/.bashrc` alias
  blocks — including legacy unmarked ones — instead of letting them shadow
  the installed `xpl` binary; `pkg` is only invoked when `python3`/pip are
  actually missing; pip retries with `--break-system-packages` for PEP 668
  externally-managed environments; the fallback path is verified by
  actually starting `xpl_manager` and installing `rich` when possible.

## [2.4.1] - 2026-12-15

### Added

- MIT `LICENSE` file (copyright mindvoe).

## [2.4.0] - 2026-12-15

### Added

- **Multi-package targets**: auto-detects installed game variants
  (`.website` and Play Store `.aos`) via `pm list packages` and applies
  profiles to every detected variant. `XPL_PACKAGE_NAME` overrides.
- `xpl doctor` self-check command.
- Auto-snapshots before every apply/reroll (newest 5 kept, older pruned)
  for one-step rollback.
- Display rebrand to **RowRoll** (CLI command remains `xpl`).

### Changed

- Header shows detected `Targets:` instead of a single package.
- Bundle/profile `package` field is now informational; apply targets are
  resolved at runtime.

## [2.2.1] - 2026-12-15

### Fixed

- Corrected target package to `com.ggv.roworldsea.website`.

## [2.2.0] - 2026-12-15

### Added

- Flexible `xlua.db` path resolution: environment overrides plus
  auto-discovery of the newest `/data/misc/xplex-*/xlua.db` (the UUID
  differs per install/device). No hard-coded UUID anywhere.
- `xpl dbpath` command to diagnose database resolution.
- Bundle export/import: all profiles in one file, defaulting to the
  Download folder, with rename/skip/overwrite conflict handling.

## [2.1.0] - 2026-12-15

### Added

- Proper packaging (`pyproject.toml`, `xpl` entry point), unit test suite.
- Windows dev-mode backend using stdlib `sqlite3` against a copied DB.
- Terminal robustness: cooked-mode restore after every `su` subprocess and
  prompt (fixes shifted output / unresponsive Enter on Termux).

### Fixed

- Fingerprint parsing (`android.build.id` was wrong), Luhn-valid IMEI/ICCID
  generation, per-device display/RAM/GPU/User-Agent consistency.
- Broken `verify` (treated `CompletedProcess` as string), missing
  `DB.PROFILES_DIR`, three-way duplicated UI logic.
- SQL injection and profile path-traversal via imported profiles.
- Over-broad guest-cache deletion (was deleting every `*.db`/`*unity*`).

## [2.0.0] - 2026-12-15

- First modular rewrite: config/models/devices/generators/hooks/database/
  shell/ui split, Rich TUI + CLI, device spoofing profiles applied through
  XPrivacyLua's `settings` and `assignments` tables.
