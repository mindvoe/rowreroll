import unittest
from argparse import Namespace
from unittest import mock

from xpl_manager import commands
from xpl_manager.__main__ import build_parser
from xpl_manager.commands import TERMUX_BASHRC_SNIPPET
from xpl_manager.database import DatabaseError
from xpl_manager.models import parse_fingerprint


class TestFingerprintParsing(unittest.TestCase):
    def test_pixel(self):
        p = parse_fingerprint("google/shiba/shiba:14/AP1A.240305.019.A1/11445699:user/release-keys")
        self.assertEqual(p["build_id"], "AP1A.240305.019.A1")
        self.assertEqual(p["incremental"], "11445699")
        self.assertEqual(p["release"], "14")

    def test_samsung(self):
        p = parse_fingerprint("samsung/dm3q/dm3q:15/AP3A.240905.015.A2/S921USQS4BYF5:user/release-keys")
        self.assertEqual(p["incremental"], "S921USQS4BYF5")
        self.assertEqual(p["build_type"], "user")

    def test_malformed_raises(self):
        for bad in ["", "nope", "a/b/c", "a/b/c:1//:user/release-keys"]:
            with self.subTest(fp=bad), self.assertRaises(ValueError):
                parse_fingerprint(bad)


class TestArgparse(unittest.TestCase):
    def setUp(self):
        self.parser = build_parser()

    def test_gen_device_choices(self):
        args = self.parser.parse_args(["gen", "pixel_8"])
        self.assertEqual(args.command, "gen")
        self.assertEqual(args.device_id, "pixel_8")

    def test_gen_rejects_unknown_device(self):
        with self.assertRaises(SystemExit):
            self.parser.parse_args(["gen", "not-a-phone"])

    def test_apply_no_confirm(self):
        args = self.parser.parse_args(["apply", "myprof", "--no-confirm"])
        self.assertTrue(args.no_confirm)

    def test_delete_multiple_names(self):
        args = self.parser.parse_args(["delete", "a", "b", "c"])
        self.assertEqual(args.names, ["a", "b", "c"])

    def test_dbpath_command_exists(self):
        args = self.parser.parse_args(["dbpath"])
        self.assertEqual(args.command, "dbpath")

    def test_export_all_and_backup_all_alias(self):
        for cmd in ("export-all", "backup-all"):
            args = self.parser.parse_args([cmd])
            self.assertEqual(args.command, cmd)
            self.assertIsNone(args.out)
        args = self.parser.parse_args(["export-all", "/tmp/out.xplbundle.json"])
        self.assertEqual(args.out, "/tmp/out.xplbundle.json")

    def test_import_bundle_conflict_policy(self):
        args = self.parser.parse_args(["import-bundle", "b.xplbundle.json"])
        self.assertEqual(args.on_conflict, "rename")
        args = self.parser.parse_args(["import-bundle", "b.xplbundle.json", "--on-conflict", "overwrite"])
        self.assertEqual(args.on_conflict, "overwrite")
        with self.assertRaises(SystemExit):
            self.parser.parse_args(["import-bundle", "b.json", "--on-conflict", "explode"])

    def test_termux_bashrc_snippet_installs_xpl_alias(self):
        self.assertIn("cat >> ~/.bashrc <<'EOF'", TERMUX_BASHRC_SNIPPET)
        self.assertIn('export XPL_HOME="$HOME/rowreroll"', TERMUX_BASHRC_SNIPPET)
        self.assertIn("alias xpl='PYTHONPATH=", TERMUX_BASHRC_SNIPPET)
        self.assertIn("python3 -m xpl_manager", TERMUX_BASHRC_SNIPPET)
        self.assertIn("source ~/.bashrc", TERMUX_BASHRC_SNIPPET)

    def test_no_command_has_no_func(self):
        args = self.parser.parse_args([])
        self.assertIsNone(getattr(args, "func", None))


class TestDoctor(unittest.TestCase):
    def test_doctor_parser(self):
        args = build_parser().parse_args(["doctor"])
        self.assertEqual(args.command, "doctor")

    def _doctor_env(self, td, probe_root):
        from pathlib import Path

        return (
            mock.patch.object(commands, "describe_db_path", return_value=("/data/misc/xplex-x/xlua.db", "auto-discovery")),
            mock.patch.object(commands, "detect_installed_packages", return_value=["com.ggv.roworldsea.website"]),
            mock.patch.object(commands.DB, "get_settings", return_value={"a": "1"}),
            mock.patch.object(commands.DB, "list", return_value=[{"name": "p1"}]),
            mock.patch.object(commands, "resolve_download_dir", return_value=Path(td)),
            mock.patch.object(commands, "is_windows", return_value=False),
            mock.patch.object(commands.shutil, "which", return_value="/usr/bin/su"),
            mock.patch.object(commands, "probe_root", return_value=probe_root),
        )

    def test_doctor_passes_with_mocked_healthy_env(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            patchers = self._doctor_env(td, "uid=0(root) gid=0(root) context=u:r:magisk:s0")
            for patcher in patchers:
                patcher.start()
            try:
                self.assertEqual(commands.cmd_doctor(Namespace()), 0)
            finally:
                for patcher in reversed(patchers):
                    patcher.stop()

    def test_doctor_fails_when_root_probe_denied(self):
        # su binary exists but grants no root (APatch/KernelSU/denied Magisk):
        # doctor must fail even when everything else is healthy.
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            patchers = self._doctor_env(td, None)
            for patcher in patchers:
                patcher.start()
            try:
                self.assertEqual(commands.cmd_doctor(Namespace()), 1)
            finally:
                for patcher in reversed(patchers):
                    patcher.stop()

    def test_doctor_fails_when_db_missing(self):
        with mock.patch.object(commands, "describe_db_path", side_effect=DatabaseError("not found")):
            self.assertEqual(commands.cmd_doctor(Namespace()), 1)


class TestRegenPruneHook(unittest.TestCase):
    def test_cmd_regen_prunes_after_successful_apply(self):
        prof = {"name": "regen_new", "settings": {"a": "1"}, "device": "pixel_8", "android": "16"}
        with (
            mock.patch.object(commands, "generate_profile", return_value=prof),
            mock.patch.object(commands, "save_profile", return_value="regen_new.json"),
            mock.patch.object(commands, "apply_workflow") as apply_mock,
            mock.patch.object(commands, "prune_regen_profiles", return_value=1) as prune_mock,
        ):
            self.assertEqual(commands.cmd_regen(Namespace(device_id=None)), 0)
        apply_mock.assert_called_once()
        prune_mock.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
