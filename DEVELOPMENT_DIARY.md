# Development Diary — RowRoll

A running log of how this project went from a personal script folder to a
tagged, CI-verified release. Written 2026-12-15 after the `v2.4.1` release,
while everything was still fresh — including the mistakes.

- Project: **RowRoll** (formerly "XPL Profile Manager"), by [mindvoe](https://github.com/mindvoe)
- Repo: https://github.com/mindvoe/rowreroll
- Purpose: generate + apply fresh spoofed device identities for the
  Ragnarok World guest flow (`com.ggv.roworldsea.website` /
  `com.ggv.roworldsea.aos`) via XPrivacyLua, on a rooted Android phone
  (tested: Android 12 + Magisk).
- Command stays `xpl` throughout — the rebrand never broke muscle memory.

---

## 1. Starting point: audit of the original code (v2.0.0)

The project began as 11 flat Python files (~1,928 lines) in `massxpl/` with
no README, no packaging, no tests. A line-by-line audit (verified by actually
running it) found, among other things:

| # | Problem | Evidence |
|---|---------|----------|
| 1 | Folder named `massxpl` but every import said `xpl_manager.*` — `python -m massxpl` died with `ModuleNotFoundError` | reproduced in shell |
| 2 | `verify` always crashed: `run_root()` returns `CompletedProcess`, callers called `.split()` on it (3 places) | code inspection |
| 3 | `DB.PROFILES_DIR` didn't exist (TUI generate path) | `AttributeError` path |
| 4 | Three overlapping UIs (`__main__` menu, a `run_tui` that was imported but never called and already broken, CLI commands) with diverging behavior | comparison |
| 5 | Fingerprint parsing bug: `split("/")[2]` yields `shiba:14`, not the build ID (index 3) | manual trace |
| 6 | IMEI without Luhn check digit, 21-digit ICCID, IMSI locale mismatch | generator review |
| 7 | Copy-paste fingerprints: Samsung/OnePlus/Xiaomi Android 15 builds reused the Pixel fingerprint; Display/RAM/User-Agent hard-coded identically for all devices | `devices.py`/`generators.py` |
| 8 | DB path hard-coded with one install's UUID (`xplex-1732d7ca-…`) + a hard-coded Windows user path | `config.py` |
| 9 | XPL restarted *before* new settings were written (stale-snapshot race) | workflow order |
| 10 | Guest-cache clearing deleted **every** `*.db` and every `*unity*` dir | `shell.py` |
| 11 | SQL values escaped but keys/hooks interpolated raw; profile names from imports used as filenames unchecked (path traversal / SQL injection) | `database.py`/`commands.py` |
| 12 | `get_active_profile()` re-loaded every profile + re-queried the DB **per row** (O(n²) `su` calls) | `commands.py` |
| 13 | Two hooks pointed at settings no generator produced (`unique.app.set.id`, baidu id) — silently never applied | cross-check hooks vs generators |

Positive notes kept: clean module split (config/models/devices/generators/
hooks/database/shell/ui), dataclasses, transactional apply, retry on
"database is locked", and a genuinely comprehensive 91-hook mapping.

## 2. The big refactor (working version 2.1.0, 22 tests)

- Restructured into a proper package: project root `massxpl/` containing
  package `xpl_manager/` + `tests/` + `pyproject.toml` (entry point `xpl`,
  dep: only `rich`). All imports became relative, so the folder/package name
  no longer mattered for correctness.
- Consolidated the three UIs into **one TUI** (`ui.run_tui`) + one CLI
  (`commands.py` behind `argparse` with real exit codes 0/1/2/130 and
  one-line errors instead of tracebacks).
- Fixed every bug from the audit: fingerprint parsing (`parse_fingerprint`),
  Luhn-valid IMEI/ICCID, Iceland-consistent IMSI, real per-device
  display/RAM/GPU/User-Agent, OEM-correct fingerprints (Samsung
  `S921USQS4BYF5`, OnePlus numeric incremental, Xiaomi HyperOS `OS…`), the two
  missing generators, workflow order (stop/clear → snapshot → apply → reload).
- Scoped cache clearing to guest artefacts only; validated profile names and
  setting keys; escaped every SQL literal; atomic profile writes.
- **Windows dev backend**: the app can now read/write a copied `xlua.db`
  directly via stdlib `sqlite3` (this also made most logic testable off-device).
- Logging moved to the `logging` module in the data/shell layers.
- First test suite: 22 tests (Luhn, per-device consistency, hook coverage
  regression, validation, Windows sqlite round-trip, argparse).

## 3. The DB path is per-install (working version 2.2.0, 33 tests)

The `xplex-<uuid>` suffix turned out to be generated per XPrivacyLua install
— different on every phone. Any hard-coded UUID is therefore guaranteed wrong
somewhere. Resolution became, in order:

1. `$XPL_DB_PATH` / `$XPL_DB_DIR` (explicit file or directory)
2. Auto-discovery of the **newest** `/data/misc/xplex-*/xlua.db`
   (`ls -t` on Android; newest match under Documents roots on Windows)
3. A loud error listing everything searched (never a guessed fallback —
   also prevents `sqlite3` silently creating an empty DB file)

Successful discovery is cached per process (one `su` probe instead of one
per query); env overrides are never cached. Added `xpl dbpath` for diagnosis
and a regression test that greps the codebase for any concrete UUID.
Smoke-verified on the phone: a different UUID (`xplex-5b3b7201-…`) was found
automatically.

## 4. Termux quality-of-life + the terminal saga (33 → 44 tests)

- The `xpl` alias for Termux `.bashrc` was designed properly:
  `PYTHONPATH="$XPL_HOME…"` makes `xpl` work from **any** directory, not just
  the project root. Later shipped as a snippet printed by `xpl alias`, then
  as the full `install.sh`.
- Then user reports: after a regen, lines "shifted right" cumulatively and
  Enter at "Press Enter to continue" did nothing. Diagnosis from the
  transcripts (indents grew by exactly the previous line's length = LF
  without CR = `ONLCR` off):
  - Magisk `su` subprocesses can leave the tty in raw mode; our own
    `pkill -9 -f <package>` could even SIGKILL the `su` shell running it
    (its command line contains the pattern), preventing terminal restore.
  - In raw mode, soft-keyboard Enter (`\r`) is never translated to newline
    (`ICRNL` off), so `input()` waits forever.
  - Panels also stretched to a mis-detected terminal width, and every menu
    loop re-queried the DB through `su`, adding a stall that looked like a hang.
- Fixes, in layers: terminal mode restored **after every `su` subprocess**
  (`terminal.restore_terminal` in a `finally` in `run_root`), **before and
  after every prompt** (libedit can leave it raw too), and at the top of
  every menu repaint; `pkill` patterns switched to the bracket trick
  (`[e]u.faircode.xlua`) so they cannot match their own shell; Rich panels
  first got `expand=False`, then were removed entirely (see §6); the
  "press Enter to continue" pause was deleted altogether (menu returns
  immediately); active-profile detection is resolved once at startup and
  tracked locally instead of re-querying `su` per loop.
- Lesson burned in: *terminal state is part of program correctness* — any
  subprocess that touches the tty is part of your UI whether you like it or not.

## 5. Focus the menu on real usage; bundle backup (→ 59 tests)

From transcripts, menus 2/4/6/7/8 (generate-only, single backup, view
settings, verify, device list) were never used. The TUI was cut to what is
actually touched daily — **Apply / Regen / Backup & Restore / Delete / Exit** —
with the diagnostics kept as CLI commands and a hint in the footer.

Backup became a first-class feature:

- `xpl export-all` (alias `backup-all`): **all** profiles in one
  timestamped `*.xplbundle.json` in the shared Download folder
  (`~/storage/shared/Download`, then `/sdcard/Download`, then
  `~/Downloads` on Windows; `XPL_DOWNLOAD_DIR` overrides; graceful fallback to
  `~/.xpl_profiles/exports/` with a warning when storage permission is absent).
- `xpl import-bundle` (and TUI submenu): pick newest by default or by
  number/path; conflicts resolved by **rename** (default, safe), **skip**, or
  **overwrite**; per-profile errors are collected, not fatal; legacy
  single-profile JSON imports as a 1-profile bundle; nothing existing is
  ever deleted implicitly.
- Smoke-verified the full loop on device: gen → export → delete → import →
  profile restored intact.

## 6. UI styling: tables out, MiTool-inspired simplicity (→ 67 tests)

The reference `MiTool-main` in the workspace was studied (its `cli.py` +
`install.sh`): no tables there either — just markers, two-tone wordmark,
dim subtitles, and status glyphs. Adopted, adapted to our constraints
(no tables, plain `input()` instead of Rich prompts for terminal safety):

- Marker `▌` everywhere (headers, sections, prompts) replacing `>`.
- Two-tone wordmark (`Mi`+`Tool` there; `Row`+`Roll` here after the rebrand).
- Prompt glyph `▌ Choice ›`; Exit separated by a blank line, MiTool-style.
- Status glyphs went through two iterations: first `✔`/`✗`, then — at the
  owner's preference — **colored `▌`** (green success / red error), which
  matches the marker system better.
- All lists are now plain numbered text: bold main line + one dim detail line.
  Long paths use a hanging indent (`Padding`) so wrapped continuations don't
  fall back to column 0; remaining alignment inconsistencies (success/summary
  lines, prompt prefixes) were normalized to one hierarchy:
  flush-left `▌` headings/prompts/results, 2-space list items, 5-space details.
- Unicode crash found by tests on Windows (cp1252): stdio is now forced to
  UTF-8 with `errors="replace"` at startup. Note `UnicodeEncodeError` is a
  `ValueError` — it had been getting swallowed by error handlers.

## 7. Branding: XPL Profile Manager → RowRoll

Candidates were checked against reality before choosing:

- **RowGen** — already a commercial IRI product + GitHub SQL generators. ✗
- **MindForge** — `mindforge.ai` plus several GitHub projects. ✗
- **Row Reroll / RowRoll** — *Row* (Ragnarok World) + *Reroll* (discard this
  identity, roll a new guest). Chosen: **RowRoll**, repo `mindvoe/rowreroll`.
- Phase 1 (done): display name only. Command stays `xpl`, bashrc alias
  untouched, package folder still `xpl_manager`. Wordmark split is generic
  camelCase (`Row` white + `Roll` orange).
- Phase 2 (deferred to a future major): rename package/folder to `rowreroll`.
- Trademark care: the official game name stays out of the product name;
  README carries a not-affiliated disclaimer.

## 8. Two game variants, one identity (working version 2.4.0, 79 tests)

The game ships as identical `.website` (direct APK) and `.aos` (Play Store)
builds. Instead of picking one constant again, target resolution became:

`XPL_PACKAGE_NAME` → auto-detect installed variants (Android:
`pm list packages`, fallback `/data/data` test; Windows: known categories
present in the local DB) → primary fallback. Detection is cached.

Profiles are package-agnostic identities; **apply writes settings +
assignments for every detected variant**, force-stop and guest-cache clearing
cover each installed variant, and the header shows e.g. `Targets: website, aos`.
The stored `package` field in profile JSON is informational only.
Smoke-verified by writing a DB as `.aos` only: `doctor` and the header then
reported `.aos` with no env vars set.

## 9. Checkpoints, release foundation, public release (→ 2.4.0 / 2.4.1)

Order mattered here: **checkpoint first, docs second, publish third.**

1. Git repo initialized (there was none); `.gitignore` excludes caches and
   would-be reference folders. First checkpoint **`v2.2.1`** (`b1b49a9`)
   locked the pre-release-foundation state.
2. Release foundation: `README.md` (install/usage/env/troubleshooting/dev),
   `CHANGELOG.md`, Termux `install.sh` (pip-editable `xpl` command with
   `.bashrc` alias fallback; stored executable `100755`),
   GitHub Actions CI (Ubuntu+Windows × Python 3.10–3.13 + `bash -n install.sh`).
3. Pushed to https://github.com/mindvoe/rowreroll (branch `master`, tags
   `v2.2.1`, `v2.4.0`), added repo description/topics, created the
   **v2.4.0 GitHub Release**. CI: both runs green.
4. **`v2.4.1`** (`bae12f2`): MIT `LICENSE` (copyright mindvoe), README/CHANGELOG
   updated, version bumped. Pushed; CI green on all 8 jobs; GitHub detects
   the license as MIT; release published.

`MiTool-main/` (the styling reference) was deleted from the workspace once
its lessons were absorbed.

## Current state (2026-12-15)

| Item | Status |
|---|---|
| Version | **2.5.5** (tags `v2.2.1`, `v2.4.0`, `v2.4.1`, `v2.4.2`, `v2.4.3`, `v2.4.4`, `v2.5.0`, `v2.5.1`, `v2.5.2`, `v2.5.3`, `v2.5.4`, `v2.5.5`) |
| Tests | 120 unit tests, all passing locally and in CI (8-job matrix + install-smoke green) |
| Device-tested | Android 12 + Magisk (Termux): regen/apply/bundle/import/multi-package; fresh-clone `install.sh` end-to-end (2026-12-16, Python 3.14); **KernelSU**: owner-reported successful install (2026-12-16) |
| Auto-detection | DB path (newest `xplex-*/xlua.db`), game variants (`.website`/`.aos`) |
| Safety nets | Auto-snapshot before apply (keep 5), bundle export to Download, scoped cache clearing |
| Repo | https://github.com/mindvoe/rowreroll — public, MIT, CI badge-able |

## Lessons worth keeping

1. **Verify with execution, not vibes.** Almost every serious bug above was
   found by running the code or its sim, and every fix got a regression test.
2. **Single sources of truth.** One `PACKAGE_NAME`, one DB resolver, one
   `save_profile`, one terminal-restore helper — most bugs were duplication.
3. **Per-install/per-device values must be discovered, never hard-coded**
   (UUIDs, package variants) — with env overrides as the escape hatch.
4. **Subprocesses share your terminal.** `su`, `pkill`, and even the editor
   library are part of the UI surface; restore state defensively.
5. **Cache expensive probes** (`su` calls, detection) — latency on a phone
   reads as "hangs".
6. **Checkpoint before enriching.** Tag the known-good state first; every
   later experiment then has a safe base to return to.
7. **Brand names need a collision check.** Two of six candidates were already
   taken by real products.

## Where development can go next

Ordered by value-for-effort for this specific tool (not generic wishlist):

### P0 — validate what CI cannot

- **Fresh-clone install test on Termux**: run `install.sh` end-to-end from a
  clean clone in a *separate* folder (profiles live in `~/.xpl_profiles`, so
  the daily setup is untouched) to prove the pip-editable path produces a
  working `xpl` without the alias. CI only syntax-checks the script.
- **Device/ROM spot-checks**: one pass on a different Android version or
  root solution (APatch/Kitsune) — `xpl doctor` output is the checklist.
  Shell steps (`am startservice …/.VXP`, `find -delete`) are the likeliest
  variance points.

### P1 — daily-use friction, as profiles accumulate

- **Profile list filter/search** in menu 1 (substring by name/device) once
  the list scrolls past a screenful on the phone.
- **Prune old `regen_*` profiles** (keep newest N, ask first) — auto-snapshots
  are already pruned; regens are not.
- **Group or de-emphasize `autosnap_*`** in the apply list (e.g. shown after
  regular profiles) so rollback copies don't crowd out real profiles.
- **Rename/duplicate profile** and **"apply after import?" prompt** in the
  bundle-import flow — small loops, removes manual steps.

### P2 — repository presentation

- README badges (CI status, version, Python) and a short terminal recording
  or screenshot of the menu/regen flow.
- Optional Bahasa Indonesia UI toggle (`XPL_UI_LANG=id`) — the tool is
  English-named but its only user so far is Indonesian; keep this behind a
  flag so nothing changes by default.

### P3 — deliberate non-goals (for now)

- Renaming the Python package `xpl_manager` → `rowreroll` (Phase 2 rebrand):
  do it once, in a major bump, with the bashrc alias updated in the same step.
- GUI, cloud sync, multi-game framework, bundle encryption: all add surface
  area without improving the core loop (regen → apply → new guest), which is
  already fast and phone-tested. Revisit only if the use case changes.

### Release hygiene going forward

```bash
python -m unittest discover -s tests   # local gate
git commit ...                         # small, focused commits
git tag -a vX.Y.Z -m "..."             # patch = fixes/docs, minor = features
git push origin master --tags
gh run watch <id> --exit-status        # CI must be green
gh release create vX.Y.Z --generate-notes
```

## Addendum — 2026-12-15 (after v2.4.1)

- The parent project folder was renamed `massxpl` → `rowreroll` (local
  Windows folder and Termux home folder alike) to match the repo name.
  This is a filesystem-only change: the git remote, profiles
  (`~/.xpl_profiles`), and bundles are unaffected. On Termux, the
  `.bashrc` snippet's `XPL_HOME` was updated to `$HOME/rowreroll` (the
  snippet/README now default to that path), or the package was reinstalled
  editable (`pip install -e .`) if the pip path was in use.
- The Python package itself (`xpl_manager/`) was deliberately **not**
  renamed yet — that stays Phase 2 for a future major release, with the
  `python3 -m xpl_manager` invocation updated in the same step.
- Development continues in a fresh chat session from this diary as the
  handoff document; next work starts at P0 in the roadmap above.

## Addendum — 2026-12-15 (P0: fresh-clone install validation, → v2.4.2/v2.4.3)

`install.sh` was finally *executed* end-to-end instead of only
syntax-checked (`bash -n`). CI cannot be Termux, so the validation ran in
two layers, plus one honest caveat:

1. **Stubbed-Termux harness** (local, Git Bash, fake `pkg`/`python3`, fake
   `$HOME`, clean clone in a separate folder — diary P0 setup exactly).
   Reproduced three real failures of the old script before fixing any of
   them: (a) no `~/storage` → exit 1 before pip was ever reached, even
   though the app itself falls back to `~/.xpl_profiles/exports/` without
   shared storage; (b) pip failure → alias block appended again on every
   run; (c) pip success → a stale `.bashrc` alias stayed behind and would
   shadow the pip-installed `xpl` binary in every new interactive shell
   (the installer's own verify looked green because non-interactive bash
   does not expand aliases — exactly the false confidence the P0 separate-
   folder test was meant to catch).
2. **Fixes in `install.sh`**: storage is a warning, not a gate; `pkg` runs
   only when `python3`/pip are actually missing (Termux now ships pip as
   the separate `python-pip` package — verified against
   termux-packages' `python/build.sh`, `--without-ensurepip`); pip retries
   with `--break-system-packages` for PEP 668 environments; the fallback
   block is marker-wrapped (`# >>> RowRoll >>>` … `# <<< RowRoll <<<`),
   rewritten idempotently, legacy unmarked blocks are removed too, a
   successful pip install deletes stale blocks, and the fallback is
   verified by actually starting `xpl_manager` (with a best-effort
   `pip install rich`, without which the alias could never start —
   `ui.py` imports rich at module level). `xpl alias` snippet updated to
   the same markers; `install.sh` pinned to LF via `.gitattributes`.
3. **CI `install-smoke` job** (Ubuntu as Termux stand-in): clean clone →
   `bash install.sh` with fresh `$HOME` and a seeded stale alias → asserts
   the alias is gone, then runs `xpl --help`/`devices`/`gen` from another
   directory under `env -i`; a second step shims `python3` to fail the
   editable install and asserts the fallback block appears exactly once
   after two runs and that the resulting alias really runs. Behavioural
   twins of these checks live in `tests/test_installer.py` (88 tests
   total, 83 run + 5 bash-only on Windows dev machines).

First CI run on the `v2.4.2` push was instructive: `install-smoke` and all
four Ubuntu jobs went green on the first try (9s for the smoke job), but
the Windows jobs failed — not on app code, but because `bash` on
`windows-latest` resolves to the WSL stub ("no installed distributions"),
which `shutil.which("bash")` happily finds. The behavioural installer
tests are now gated to non-Windows platforms (real POSIX bash: Linux CI,
Termux). Rather than force-moving the published `v2.4.2` tag, the fix
shipped as patch **v2.4.3** (test-only; no runtime change).

**Caveat, deliberately not papered over:** the harness proves script
*logic* (control flow, .bashrc surgery, clean-clone pip path) but not the
phone itself. The physical-device half of P0 — clean clone in a separate
Termux folder, `bash install.sh`, new session, `xpl doctor` — still needs
one run on the Android 12 + Magisk device (and ideally the APatch/Kitsune
spot-check from the same P0 bullet). Everything CI and the harness can
catch is now caught before a human has to find it on the phone.

## Addendum — 2026-12-16 (P0 device half: closed)

Sooner than expected: the device became reachable over SSH (Termux
`sshd` on port 8022 via adb forward `tcp:8022`, key auth), and the
physical-device half of P0 ran for real against the Android 12 + Magisk
environment (SM-A536E, Python 3.14.10, pip 26.3.1 — the newest Termux
Python, which the off-device work had never exercised):

- **Pre-state was accidentally adversarial**: a broken leftover `xpl`
  script sat in `$PREFIX/bin` (`No module named xpl_manager`, package not
  installed) — exactly the kind of half-installed state a fresh-clone
  test should survive. It did: `pip install -e` replaced it.
- **Clean clone** `git clone --branch v2.4.3` into `~/rowreroll-p0check`
  (separate folder, as designed; profiles dir untouched), then
  `bash install.sh` end-to-end: exit 0, editable location = the clone,
  `xpl` verified from `$HOME` in a fresh shell with no alias and an empty
  `.bashrc` — the pip path proven without the alias, on device.
- **PEP 668 question settled empirically for this Termux build**: there
  is *no* `EXTERNALLY-MANAGED` marker in the Python 3.14 stdlib, and the
  plain `pip install -e` succeeded first try (the retry-with-flag path
  remains as insurance for other builds).
- **`xpl doctor`: all critical checks passed** — `su` root available
  (Magisk), target `.website` auto-detected, DB auto-discovered
  (`xplex-5b3b7201-…`, readable via `su`, 87 settings), Download writable.
  `xpl dbpath`, `current`, and `verify` all read the live rooted DB.
- **Local lifecycle + TUI**: `gen` → `list` → `delete` round-trip clean
  (test profile removed afterwards); TUI renders header/menu and exits
  cleanly on `0`. Second `install.sh` run: clean reinstall, `.bashrc`
  still untouched — idempotent on device too.
- **Deliberately not re-run**: `apply`/`regen` against the live DB —
  destructive to the device's real XPL state and already device-verified
  in §5/§8. The remaining open P0 item is only the APatch/Kitsune (or
  different Android version) spot-check, with `xpl doctor` as checklist.

One setuptools deprecation warning was observed during the on-device
build (`project.license` as a TOML table deprecated; removal planned by
setuptools in 2027) — cosmetic today, worth a one-line `pyproject.toml`
modernization in a future patch.

## Addendum — 2026-12-16 (robustness pass from device findings, → v2.4.4)

Acting on the two practical notes that followed the device validation —
one accepted with a security amendment, one honestly still open:

- **Termux `sshd` auto-start (device setup, not shipped code).** The
  suggestion to add `pgrep -x sshd || sshd` to the device's `~/.bashrc`
  was adopted *for this testing device* with one hardening change:
  `sshd -o ListenAddress=127.0.0.1`. Agent access arrives via adb
  port-forward (device-localhost), so there is no reason to bind
  `0.0.0.0` and expose SSH to whatever LAN the phone joins. Verified by
  killing sshd and opening a new interactive shell: `.bashrc` restarted
  it, listener confirmed as `127.0.0.1:8022` only. The same line was
  deliberately **not** added to `install.sh`: enabling an SSH server by
  default on every user's phone is a security posture decision no
  installer should make silently. Remove the two comment lines + the
  command from `~/.bashrc` (backup at `~/.bashrc.bak-before-sshd-autostart`)
  to disable.
- **`xpl doctor` root check was overclaiming.** It reported "su found
  (root available)" from `shutil.which("su")` alone. An APatch/KernelSU
  device (or denied Magisk grant) with the binary present would pass
  that line and fail obscurely later — useless for the P0 root-solution
  spot-check doctor is supposed to serve. Doctor now probes
  `su -c id` (uid=0 required, 15s timeout for grant prompts) and prints
  the SELinux context (`u:r:magisk:s0` here), making the root solution
  identifiable at a glance. Audit of the remaining shell steps showed
  they are root-solution independent: `su -c` is universal, and `am` /
  `pkill` / `find -delete` are Android-toybox level — the last verified
  directly on device via `su` (no-op `find -delete` probe, exit 0).
- **setuptools license warning fixed** as noted above: SPDX string +
  `setuptools>=77`; on-device rebuild after this patch is the acceptance
  test (warning gone).
- **APatch/Kitsune spot-check remains genuinely open.** Only a Magisk
  device is available in this environment; no amount of diligence here
  substitutes for one `xpl doctor` run on APatch/KernelSU. The doctor
  changes above reduce that future check to: install, run
  `xpl doctor`, confirm the root probe line + DB readability — the
  checklist itself is unchanged.

## Addendum — 2026-12-16 (P1 batch on device, → v2.5.0/v2.5.1)

The P1 daily-use items shipped as **v2.5.0**: auto-snapshots grouped
after regular profiles with a separator, filterable apply selection,
`regen_*` pruning after successful regen (newest 20, `XPL_REGEN_KEEP`),
`xpl rename`/`xpl duplicate`, apply-after-import prompt in the TUI, and
README badges. All verified on the device over SSH (grouping/filter
rendering, duplicate→rename dogfood, doctor still green), with test
profiles cleaned up afterwards.

The device round then caught one more real bug the stubs could not:
with the network index blocked (`PIP_NO_INDEX=1`), the offline-fallback
install worked exactly as designed on device — but the *restore* run
(pip succeeds again) silently failed to remove the fallback alias
block, because Termux' **awk binary crashes with stack corruption**
even on `--version` (SIGABRT; GNU awk in CI never showed this). Fixed
in **v2.5.1** by rewriting the `.bashrc` filter in pure bash (plus a
static regression test banning awk invocations in `install.sh`) and
re-verified on device: "Removed stale RowRoll alias from ~/.bashrc"
now prints, `.bashrc` retains only the sshd auto-start lines, and the
pre-edit backup lands at `~/.bashrc.rowroll-bak`.

Lesson reinforced (again): the verify step passing is not the same as
the state being correct — check the file, not the exit code. Remaining
open items are unchanged: APatch/KernelSU physical spot-check (needs
such a device), BI-language toggle (P2, deferred), and a truly fresh
Termux without Python (pkg branch still stub-tested only; an emulator
snapshot reset would cover it).

## Addendum — 2026-12-16 (fresh-Python + apply/bundle device tests, → v2.5.2)

Two more hardening fixes landed in **v2.5.2**: `install.sh` retries
`pkg install` once after `pkg update -y` (stale indexes on older
bootstraps previously aborted the install), and `xpl doctor`'s
root-probe failure now names the resolved `su` path (wrong-binary
diagnosis for the root-solution spot-check). The audit for
Magisk-specific assumptions found none in code — only comments; every
root step goes through generic `su -c` plus Android system tools.

The last stub-only path is now device-verified: Python itself was
removed from the test environment (`apt-get remove python python-pip`,
simulated first — the 9-package cascade through tk/glib was enumerated
beforehand and fully restored by the reinstall), and `bash install.sh`
then exercised the genuine fresh-Termux branch: pkg download of
Python 3.14 + pip, editable install, verify. Package diff before/after
showed only python-pip's automatic→manual flag change. In the same
session the destructive-path gap closed safely: backup → `xpl regen`
(identity Pixel 8 → Pixel 9 Pro through the full stop/clear/write/
reload workflow) → apply the backup back (Pixel 8 restored; the
restore snapshot was auto-detected as `[ACTIVE]`, confirming exact
key-field equality) → bundle export/import round-trip via shared
Download. Test profiles and artifacts were cleaned up afterwards;
the device ends exactly as it started (0 profiles, original identity,
doctor green).

Genuinely remaining, by category: **hardware-bound** — APatch/KernelSU
spot-check (doctor is ready for it) and the `.aos` variant (not
installed on this device); **deferred features, not robustness gaps**
— BI-language toggle and README screenshot/recording. Everything else
in the P0/P1 scope has now been executed on the target environment,
not merely simulated.

## Addendum — 2026-12-16 (last code refinements, → v2.5.3)

A final critical pass ("fully robust or still refinements?") found two
more closable code-level items, shipped in **v2.5.3** and
device-verified: `apply_workflow` now reloads XPL best-effort when the
DB write raises instead of leaving XPL/game stopped mid-failure (the
pre-apply auto-snapshot remains the rollback), and the installer's
`.bashrc` filter writes through symlinks instead of `mv`-replacing
them (dotfiles setups; permissions preserved too). The symlink cycle
was exercised on device end-to-end (offline fallback appends through
the link, restore removes through the link, link intact throughout).
CI actions were also bumped to checkout/setup-python v7, retiring the
Node 20 deprecation annotations. After this pass the remaining items
are exactly the hardware-bound and deferred-feature categories above —
no known closable robustness gaps remain within reach of this
environment.
