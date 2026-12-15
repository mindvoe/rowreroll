"""install.sh regression tests (roadmap P0: validate a fresh-clone Termux install).

Static checks run everywhere. Behavioural checks execute install.sh under
bash with stub `pkg`/`python3` binaries (no network, no real pip) and a fake
$HOME — they run on Linux CI; off-POSIX they skip. Regressions guarded here,
each reproduced against the pre-fix script:

- missing ~/storage aborted the install before pip was ever reached;
- the .bashrc alias fallback appended a duplicate block on every run;
- a stale .bashrc alias survived a successful pip install and shadowed the
  installed `xpl` binary in every new interactive shell.
"""

import os
import platform
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "install.sh"
try:
    INSTALL_TEXT = INSTALL_SH.read_text(encoding="utf-8")
except OSError:  # pragma: no cover - file always present in the repo
    INSTALL_TEXT = ""


class TestInstallerStatic(unittest.TestCase):
    def test_storage_gate_is_warning_not_fatal(self):
        segment = INSTALL_TEXT.split("Shared storage permission", 1)[1].split("Python + pip", 1)[0]
        self.assertIn("termux-setup-storage", segment)
        self.assertNotIn("exit", segment, "storage must never abort the install")

    def test_block_markers_retry_and_hash_present(self):
        self.assertIn("# >>> RowRoll >>>", INSTALL_TEXT)
        self.assertIn("# <<< RowRoll <<<", INSTALL_TEXT)
        self.assertIn("--break-system-packages", INSTALL_TEXT)  # PEP 668 retry
        self.assertIn("hash -r", INSTALL_TEXT)
        self.assertIn("remove_bashrc_block", INSTALL_TEXT)

    def test_install_sh_is_lf_only(self):
        self.assertNotIn(b"\r\n", INSTALL_SH.read_bytes())

    def test_no_mv_over_bashrc(self):
        # mv would replace a symlinked ~/.bashrc (dotfiles) with a regular
        # file and reset its permissions; the filter must write through.
        self.assertNotIn('mv "$tmp" "$BASHRC"', INSTALL_TEXT)

    def test_pkg_update_retry_present(self):
        self.assertIn("pkg update -y", INSTALL_TEXT)

    def test_tidy_quiet_pip_output(self):
        # Installer output stays short and uniform: quiet pip (no
        # requirement flood / upgrade notice) with the setuptools editable
        # BuildBackendWarning suppressed via scoped PYTHONWARNINGS (the
        # warning fires regardless of cwd — PEP 517 builds run in the
        # project root; verified on device), and steps use the app-wide
        # ▌ marker instead of a second [*] style.
        self.assertIn("pip install -q --disable-pip-version-check", INSTALL_TEXT)
        self.assertIn("PYTHONWARNINGS=ignore::UserWarning", INSTALL_TEXT)
        self.assertIn("pip_install_editable", INSTALL_TEXT)
        self.assertNotIn("[*]", INSTALL_TEXT)
        self.assertIn("printf '▌ %s...\\n'", INSTALL_TEXT)

    def test_no_awk_invocation(self):
        # Regression (device-verified 2026-12-16): Termux' awk binary crashes
        # with stack corruption even on --version; install.sh must filter
        # .bashrc in pure bash instead of depending on awk.
        import re

        self.assertIsNone(re.search(r"(?m)^\s*awk\b", INSTALL_TEXT))

    def test_alias_snippet_uses_same_markers(self):
        from xpl_manager.commands import TERMUX_BASHRC_SNIPPET

        self.assertIn("# >>> RowRoll >>>", TERMUX_BASHRC_SNIPPET)
        self.assertIn("# <<< RowRoll <<<", TERMUX_BASHRC_SNIPPET)


FAKE_PKG = """#!/bin/sh
echo "[fake pkg] $*" >> "$HOME/pkg.log"
case "$*" in
  *update*) touch "$HOME/pkg-updated" ;;
  *install*)
    if [ "$FAKE_PKG_FLAKY" = "1" ] && [ ! -f "$HOME/pkg-updated" ]; then
      echo "fake pkg: simulated stale-index failure" >&2
      exit 1
    fi
    ;;
esac
exit 0
"""

FAKE_PYTHON3 = """#!/bin/sh
echo "[fake python3] $*" >> "$HOME/python3.log"
if [ "$FAKE_PYTHON_MISSING" = "1" ]; then
    exit 1
fi
case "$*" in
  *"-m pip install"*)
    if [ "$FAKE_PIP_RESULT" = "fail" ]; then
        echo "fake pip: simulated failure" >&2
        exit 1
    fi
    d=$(dirname "$0")
    printf '#!/bin/sh\\necho "fake xpl: $*"\\nexit 0\\n' > "$d/xpl"
    chmod +x "$d/xpl"
    exit 0
    ;;
esac
exit 0
"""


@unittest.skipUnless(
    platform.system() != "Windows"
    and shutil.which("bash")
    and shutil.which("mktemp"),
    # On Windows CI, `bash` resolves to the WSL stub (no distro installed)
    # and MSYS/Git-Bash path semantics differ; the harness targets real
    # POSIX bash (Linux CI here, Termux on device). awk is intentionally
    # not required: install.sh must not depend on it (crashes on Termux).
    "behavioural installer tests need real POSIX bash/mktemp (Linux/Termux)",
)
class TestInstallerBehaviour(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.fakebin = self.root / "fakebin"
        self.fakebin.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.project = self.root / "clone"
        self.project.mkdir()
        shutil.copy(INSTALL_SH, self.project / "install.sh")
        for name, body in (("pkg", FAKE_PKG), ("python3", FAKE_PYTHON3)):
            stub = self.fakebin / name
            stub.write_text(body, encoding="utf-8", newline="\n")
            stub.chmod(0o755)
        self.bashrc = self.home / ".bashrc"

    def run_installer(self, **env_extra):
        env = dict(os.environ)
        env.pop("PREFIX", None)
        env.pop("PYTHONPATH", None)
        env.pop("XPL_HOME", None)
        env.update(
            HOME=str(self.home),
            PATH=str(self.fakebin) + os.pathsep + env.get("PATH", ""),
        )
        env.update(env_extra)
        return subprocess.run(
            ["bash", "install.sh"],
            cwd=self.project,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )

    def test_no_storage_still_installs_via_pip(self):
        result = self.run_installer(FAKE_PIP_RESULT="ok")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Installed: xpl command is available", result.stdout)
        self.assertIn("Verified: xpl responds", result.stdout)
        self.assertTrue((self.fakebin / "xpl").exists(), "fake pip should have placed xpl on PATH")

    def test_pip_success_removes_legacy_bashrc_block(self):
        self.bashrc.write_text(
            '# RowRoll\nexport XPL_HOME="/old/path"\nalias xpl=\'PYTHONPATH="$XPL_HOME" python3 -m xpl_manager\'\n',
            encoding="utf-8",
        )
        result = self.run_installer(FAKE_PIP_RESULT="ok")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        content = self.bashrc.read_text(encoding="utf-8")
        self.assertNotIn("alias xpl=", content, "stale alias would shadow the pip binary")
        self.assertNotIn("XPL_HOME", content)

    def test_pip_success_removes_marked_bashrc_block(self):
        self.bashrc.write_text(
            '# >>> RowRoll >>>\nexport XPL_HOME="/old/path"\nalias xpl=\'x\'\n# <<< RowRoll <<<\nkeep-me\n',
            encoding="utf-8",
        )
        result = self.run_installer(FAKE_PIP_RESULT="ok")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        content = self.bashrc.read_text(encoding="utf-8")
        self.assertNotIn("alias xpl=", content)
        self.assertIn("keep-me", content, "unrelated .bashrc lines must survive")

    def test_pip_failure_fallback_is_idempotent(self):
        for _ in range(2):
            result = self.run_installer(FAKE_PIP_RESULT="fail")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        content = self.bashrc.read_text(encoding="utf-8")
        self.assertEqual(content.count("# >>> RowRoll >>>"), 1)
        self.assertEqual(content.count("alias xpl="), 1)
        self.assertIn("Fallback alias verified", result.stdout)

    def test_missing_python_uses_pkg(self):
        result = self.run_installer(FAKE_PIP_RESULT="ok", FAKE_PYTHON_MISSING="1")
        pkg_log = (self.home / "pkg.log").read_text(encoding="utf-8")
        self.assertIn("install -y python python-pip", pkg_log)
        # With the fake python still failing, install degrades to the alias
        # fallback instead of dying under `set -e`.
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_bashrc_symlink_preserved_on_removal(self):
        target = self.home / "real-bashrc"
        target.write_text(
            '# >>> RowRoll >>>\nexport XPL_HOME="/old"\nalias xpl=\'x\'\n# <<< RowRoll <<<\nkeep-me\n',
            encoding="utf-8",
            newline="\n",
        )
        self.bashrc.symlink_to(target)
        result = self.run_installer(FAKE_PIP_RESULT="ok")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.bashrc.is_symlink(), ".bashrc symlink must survive block removal")
        content = target.read_text(encoding="utf-8")
        self.assertIn("keep-me", content)
        self.assertNotIn("alias xpl=", content)

    def test_pkg_install_retries_after_update(self):
        result = self.run_installer(
            FAKE_PIP_RESULT="ok", FAKE_PYTHON_MISSING="1", FAKE_PKG_FLAKY="1"
        )
        pkg_log = (self.home / "pkg.log").read_text(encoding="utf-8")
        calls = [line.split("] ", 1)[-1] for line in pkg_log.splitlines() if line.strip()]
        self.assertEqual(
            calls,
            ["install -y python python-pip", "update -y", "install -y python python-pip"],
        )
        # Fake python still missing afterwards -> graceful alias fallback.
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
