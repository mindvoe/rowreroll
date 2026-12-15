import io
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from rich.console import Console

from xpl_manager import ui
from xpl_manager.database import run_root
from xpl_manager.shell import _pkill_pattern
from xpl_manager import database as dbmod


class TestWidthClamp(unittest.TestCase):
    def test_clamp_bounds(self):
        self.assertEqual(ui._clamp_width(200), 100)
        self.assertEqual(ui._clamp_width(10), 40)
        self.assertEqual(ui._clamp_width(80), 80)
        self.assertEqual(ui._clamp_width(0), 80)
        self.assertEqual(ui._clamp_width(-5), 80)


class TestPlainPrompts(unittest.TestCase):
    def test_confirm_yes_variants(self):
        for answer in ["y", "Y", "yes", "YES"]:
            with mock.patch("builtins.input", return_value=answer):
                self.assertTrue(ui.confirm("Proceed?"))

    def test_confirm_defaults_no(self):
        for answer in ["", "n", "no", "whatever"]:
            with mock.patch("builtins.input", return_value=answer):
                self.assertFalse(ui.confirm("Proceed?"))

    def test_get_choice_reprompts_on_invalid(self):
        with mock.patch("builtins.input", side_effect=["9", "x", "2"]) as mocked:
            self.assertEqual(ui.get_choice(), "2")
        self.assertEqual(mocked.call_count, 3)

    def test_get_choice_accepts_q(self):
        with mock.patch("builtins.input", return_value="Q"):
            self.assertEqual(ui.get_choice(), "q")


class TestTerminalReset(unittest.TestCase):
    """Regression (Termux/Android 12 + Magisk): after su/subprocess work the
    tty can be left in raw mode, so soft-keyboard Enter (CR) never becomes a
    newline and input() hangs at 'Press Enter to continue...', with the
    prompt indented by the previous line's length. ask_text must reset the
    terminal cooked-mode flags before every prompt."""

    def test_ask_text_resets_terminal_before_and_after_input(self):
        with (
            mock.patch.object(ui, "_reset_terminal") as reset,
            mock.patch("builtins.input", return_value="hello") as mocked_input,
        ):
            self.assertEqual(ui.ask_text("Name: "), "hello")
        # Before: so Enter/CR works. After: libedit may leave the tty raw,
        # which would shift every subsequent printed line to the right.
        self.assertEqual(reset.call_count, 2)
        mocked_input.assert_called_once_with("Name: ")

    def test_run_root_restores_terminal_after_su(self):
        completed = subprocess.CompletedProcess(["su", "-c", "true"], 0, stdout="", stderr="")
        with (
            mock.patch.object(dbmod, "is_windows", return_value=False),
            mock.patch.object(dbmod.subprocess, "run", return_value=completed),
            mock.patch.object(dbmod, "restore_terminal") as restore,
        ):
            result = run_root("true")
        self.assertEqual(result.returncode, 0)
        restore.assert_called_once_with()

    def test_pkill_pattern_does_not_match_own_shell(self):
        pat = _pkill_pattern("eu.faircode.xlua")
        self.assertEqual(pat, "[e]u.faircode.xlua")
        self.assertIsNotNone(re.search(pat, "eu.faircode.xlua/.VXP"))
        self.assertIsNone(re.search(pat, "pkill -9 -f [e]u.faircode.xlua"))

    def test_reset_terminal_is_noop_for_non_tty_stdin(self):
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            ui._reset_terminal()  # must not raise

    def test_no_press_enter_pause_returns_straight_to_menu(self):
        prompts: list[str] = []
        inputs = iter(["3", "0", "0"])  # main -> Backup&Restore submenu -> back -> exit

        def fake_input(prompt=""):
            prompts.append(prompt)
            return next(inputs)

        with (
            mock.patch.object(ui.DB, "list", return_value=[]),
            mock.patch.object(ui, "get_active_profile", return_value=None),
            mock.patch.object(ui, "print_header"),
            mock.patch.object(ui, "print_menu"),
            mock.patch("builtins.input", fake_input),
        ):
            ui.run_tui()
        self.assertFalse(any("Press Enter" in p for p in prompts), prompts)
        self.assertFalse(any(p.startswith("\n") for p in prompts), prompts)
        # Main choice, submenu choice, main choice again: no pause anywhere.
        self.assertEqual(len(prompts), 3)


class TestSimpleListsNoTables(unittest.TestCase):
    """Lists must be plain numbered text (phone-friendly), never Rich tables/panels."""

    def _capture_console(self):
        buf = io.StringIO()
        return buf, mock.patch.object(ui, "console", Console(file=buf, width=80))

    def test_profile_list_is_simple_and_informative(self):
        buf, patcher = self._capture_console()
        profiles = [
            {"name": "regen_x", "device": "pixel_8", "android": "16", "count": 87,
             "created": "2026-12-15T19:39:00"},
            {"name": "old_one", "device": "galaxy_s24", "android": "15", "count": 80,
             "created": "2026-12-01T10:00:00"},
        ]
        with patcher:
            ui.show_profiles_list(profiles, active_name="regen_x", title="Select Profile to Apply")
        out = buf.getvalue()
        self.assertIn("Select Profile to Apply", out)
        self.assertIn("regen_x", out)
        self.assertIn("[ACTIVE]", out)
        self.assertIn("pixel_8", out)
        self.assertIn("87 settings", out)
        self.assertIn("galaxy_s24", out)
        for border_char in "│╭╮╰╯├┤┌┐":
            self.assertNotIn(border_char, out)

    def test_device_list_is_simple(self):
        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", return_value=""):
            self.assertIsNone(ui.select_device())  # Enter = random
        out = buf.getvalue()
        self.assertIn("Google Pixel 8", out)
        self.assertIn("Tensor G3", out)
        self.assertNotIn("│", out)

    def test_select_prompts_carry_marker(self):
        prompts: list[str] = []

        def fake_input(prompt=""):
            prompts.append(prompt)
            return ""

        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", fake_input):
            ui.select_device()
        self.assertEqual(prompts, ["▌ Device number [Enter = random]: "])

    def test_export_path_wraps_with_hanging_indent(self):
        buf = io.StringIO()
        long_path = Path("/storage/shared/Download/xpl_profiles_20261215_203057.xplbundle.json")
        with (
            mock.patch.object(ui, "console", Console(file=buf, width=60)),
            mock.patch.object(ui, "export_all_profiles", return_value=(long_path, 1)),
        ):
            ui.export_all_ui()
        out = buf.getvalue()
        self.assertIn("▌ Exported 1 profile(s) to one file:", out)
        # Path should appear and not start at column 0 when wrapped (at least one space)
        self.assertTrue(any(line.lstrip() != line for line in out.splitlines() if "storage" in line))

    def test_no_table_or_panel_usage_in_ui_source(self):
        source = Path(ui.__file__).read_text(encoding="utf-8")
        self.assertNotIn("Table(", source)
        self.assertNotIn("Panel(", source)
        self.assertNotIn("rich.table", source)
        self.assertNotIn("rich.panel", source)


class TestMiToolStyling(unittest.TestCase):
    """Reference styling adopted from MiTool (marker bar, two-tone wordmark,
    prompt glyph, separated Exit) — plain-text rendered, no tables/panels."""

    def test_header_uses_marker_bar_and_wordmark(self):
        buf = io.StringIO()
        with mock.patch.object(ui, "console", Console(file=buf, width=80)):
            ui.print_header(3, "regen_x")
        out = buf.getvalue()
        self.assertIn("▌", out)
        self.assertIn("RowRoll", out)
        self.assertIn("regen_x", out)

    def test_choice_prompt_uses_angle_glyph(self):
        prompts: list[str] = []

        def fake_input(prompt=""):
            prompts.append(prompt)
            return "0"

        with mock.patch("builtins.input", fake_input):
            self.assertEqual(ui.get_choice(), "0")
        self.assertEqual(prompts, ["▌ Choice › "])

    def test_marker_constant(self):
        self.assertEqual(ui.MARKER, "▌")


class TestRunTuiActiveProfileCaching(unittest.TestCase):
    """Regression (Termux/Android): returning to the menu must not re-query
    the DB through su every iteration — that stall looked like Enter did
    nothing. The active profile is resolved once, then tracked locally."""

    def test_active_resolved_once_not_per_loop(self):
        inputs = iter(["3", "0", "0"])  # Backup&Restore submenu, back, exit
        with (
            mock.patch.object(ui.DB, "list", return_value=[]),
            mock.patch.object(ui, "get_active_profile", return_value=None) as active_mock,
            mock.patch.object(ui, "print_header"),
            mock.patch.object(ui, "print_menu"),
            mock.patch("builtins.input", lambda prompt="": next(inputs)),
        ):
            ui.run_tui()
        self.assertEqual(active_mock.call_count, 1)

    def test_regen_result_becomes_active_without_requery(self):
        inputs = iter(["2", "0"])  # menu 2 is now Full Regeneration
        with (
            mock.patch.object(ui.DB, "list", return_value=[{"name": "regen_x"}]),
            mock.patch.object(ui, "get_active_profile", return_value=None) as active_mock,
            mock.patch.object(ui, "print_header") as header,
            mock.patch.object(ui, "print_menu"),
            mock.patch.object(ui, "full_regeneration", return_value="regen_x"),
            mock.patch("builtins.input", lambda prompt="": next(inputs)),
        ):
            ui.run_tui()
        self.assertEqual(active_mock.call_count, 1)
        # Second header render shows the regen profile as active.
        self.assertEqual(header.call_args_list[1].args[1], "regen_x")


class TestGroupedProfileList(unittest.TestCase):
    """Auto-snapshots sort after regular profiles; apply selection can filter."""

    PROFILES = [
        {"name": "autosnap_20261216_000000", "device": "pixel_8", "android": "16", "count": 87,
         "created": "2026-12-16T00:00:00"},  # newest overall, must still list last group
        {"name": "regen_20261215_120000", "device": "galaxy_s24", "android": "15", "count": 87,
         "created": "2026-12-15T12:00:00"},
        {"name": "mine", "device": "pixel_8", "android": "16", "count": 87,
         "created": "2026-12-14T09:00:00"},
        {"name": "autosnap_20261210_000000", "device": "pixel_8", "android": "16", "count": 80,
         "created": "2026-12-10T00:00:00"},
    ]

    def _capture_console(self):
        buf = io.StringIO()
        return buf, mock.patch.object(ui, "console", Console(file=buf, width=80))

    def test_grouped_order_regular_first_newest_first(self):
        regular, snapshots = ui._grouped(self.PROFILES)
        self.assertEqual([p["name"] for p in regular], ["regen_20261215_120000", "mine"])
        self.assertEqual(
            [p["name"] for p in snapshots],
            ["autosnap_20261216_000000", "autosnap_20261210_000000"],
        )
        self.assertEqual([p["name"] for p in ui._sorted(self.PROFILES)],
                         ["regen_20261215_120000", "mine", "autosnap_20261216_000000", "autosnap_20261210_000000"])

    def test_list_separator_before_snapshots(self):
        buf, patcher = self._capture_console()
        with patcher:
            ui.show_profiles_list(self.PROFILES)
        out = buf.getvalue()
        self.assertIn("auto-snapshots (rollback copies)", out)
        self.assertLess(out.index("regen_20261215_120000"), out.index("auto-snapshots"))
        self.assertLess(out.index("auto-snapshots"), out.index("autosnap_20261216_000000"))

    def test_select_by_number_uses_grouped_order(self):
        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", return_value="3"):
            self.assertEqual(ui.select_profile_to_apply(self.PROFILES, None), "autosnap_20261216_000000")

    def test_select_filter_by_text_then_number(self):
        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", side_effect=["pixel", "1"]):
            # Filter matches device pixel_8: mine + both snapshots (grouped order).
            self.assertEqual(ui.select_profile_to_apply(self.PROFILES, None), "mine")

    def test_select_filter_no_match_reprompts_with_full_list(self):
        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", side_effect=["zzz-no-match", "2"]):
            self.assertEqual(ui.select_profile_to_apply(self.PROFILES, None), "mine")

    def test_select_out_of_range_reprompts(self):
        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", side_effect=["99", "1"]):
            self.assertEqual(ui.select_profile_to_apply(self.PROFILES, None), "regen_20261215_120000")

    def test_select_enter_goes_back(self):
        buf, patcher = self._capture_console()
        with patcher, mock.patch("builtins.input", return_value=""):
            self.assertIsNone(ui.select_profile_to_apply(self.PROFILES, None))


class TestRegenPruneHook(unittest.TestCase):
    """Pruning runs only after a successful regen+apply, never on failure."""

    def _run_regen(self, apply_mock):
        buf = io.StringIO()
        prof = {"name": "regen_new", "settings": {"a": "1"}}
        with (
            mock.patch.object(ui, "console", Console(file=buf, width=80)),
            mock.patch.object(ui, "select_device", return_value=None),
            mock.patch.object(ui, "generate_profile", return_value=prof),
            mock.patch.object(ui, "save_profile", return_value=Path("/tmp/regen_new.json")),
            mock.patch.object(ui, "apply_workflow", apply_mock),
            mock.patch.object(ui, "prune_regen_profiles", return_value=2) as prune_mock,
        ):
            result = ui.full_regeneration()
        return result, buf.getvalue(), prune_mock

    def test_prune_called_after_successful_regen(self):
        result, out, prune_mock = self._run_regen(mock.Mock())
        self.assertEqual(result, "regen_new")
        prune_mock.assert_called_once_with()
        self.assertIn("Pruned 2 old regen profile(s)", out)

    def test_no_prune_when_apply_fails(self):
        from xpl_manager.database import DatabaseError

        buf = io.StringIO()
        prof = {"name": "regen_new", "settings": {"a": "1"}}
        with (
            mock.patch.object(ui, "console", Console(file=buf, width=80)),
            mock.patch.object(ui, "select_device", return_value=None),
            mock.patch.object(ui, "generate_profile", return_value=prof),
            mock.patch.object(ui, "save_profile", return_value=Path("/tmp/regen_new.json")),
            mock.patch.object(ui, "apply_workflow", side_effect=DatabaseError("apply failed")),
            mock.patch.object(ui, "prune_regen_profiles") as prune_mock,
        ):
            with self.assertRaises(DatabaseError):
                ui.full_regeneration()
        prune_mock.assert_not_called()


class TestApplyAfterImport(unittest.TestCase):
    """TUI bundle import offers to apply a just-imported profile (default No)."""

    def _run_menu(self, answers, apply_mock):
        imported_profile = {
            "name": "imp1", "device": "pixel_8", "android": "16", "count": 1,
            "created": "2026-01-01T00:00:00",
        }
        with (
            mock.patch.object(ui, "list_bundles", return_value=[Path("bundle.json")]),
            mock.patch.object(
                ui, "import_bundle",
                return_value={"imported": ["imp1"], "skipped": [], "errors": []},
            ),
            mock.patch.object(ui.DB, "list", return_value=[imported_profile]),
            mock.patch.object(ui, "apply_profile_ui", apply_mock),
            mock.patch.object(ui, "ask_text", side_effect=answers) as ask_mock,
        ):
            result = ui.backup_restore_menu("prev_active")
        return result, ask_mock

    def test_decline_apply_after_import(self):
        apply_mock = mock.Mock(return_value="imp1")
        # submenu "2" -> bundle Enter (newest) -> policy "r" -> confirm "n" -> back "0"
        result, _ = self._run_menu(["2", "", "r", "n", "0"], apply_mock)
        self.assertEqual(result, "prev_active")
        apply_mock.assert_not_called()

    def test_accept_apply_after_import(self):
        apply_mock = mock.Mock(return_value="imp1")
        # submenu "2" -> bundle Enter -> policy "r" -> confirm "y" -> select "1" -> back "0"
        result, _ = self._run_menu(["2", "", "r", "y", "1", "0"], apply_mock)
        self.assertEqual(result, "imp1")
        apply_mock.assert_called_once_with("imp1")


if __name__ == "__main__":
    unittest.main()
