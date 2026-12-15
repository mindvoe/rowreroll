# Changelog

All notable changes to RowRoll are documented here.
Versioning follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `DEVELOPMENT_DIARY.md` — full development log and next-steps roadmap.

### Changed

- Default Termux project path in README/`xpl alias` snippet changed from
  `$HOME/massxpl` to `$HOME/rowreroll` (parent folder renamed to match repo).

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
