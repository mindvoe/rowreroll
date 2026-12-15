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


class TestRenameDuplicate(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path

        from xpl_manager import database as dbmod
        from xpl_manager.generators import generate_profile

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old_dir = dbmod.PROFILES_DIR
        dbmod.PROFILES_DIR = Path(self._tmp.name)
        self.addCleanup(setattr, dbmod, "PROFILES_DIR", self._old_dir)
        self._save = dbmod.save_profile
        self._generate = generate_profile
        self._dbmod = dbmod

    def _make(self, name):
        prof = self._generate(name=name)
        self._save(prof)
        return prof

    def test_rename_moves_profile_preserving_settings_and_created(self):
        orig = self._make("old_name")
        self.assertEqual(commands.cmd_rename(Namespace(name="old_name", new_name="new_name")), 0)
        self.assertIsNone(self._dbmod.DB.load("old_name"))
        renamed = self._dbmod.DB.load("new_name")
        self.assertIsNotNone(renamed)
        self.assertEqual(renamed.settings, orig["settings"])
        self.assertEqual(renamed.created, orig["created"])

    def test_rename_conflict_and_missing_raise(self):
        self._make("alpha")
        self._make("beta")
        with self.assertRaises(DatabaseError):
            commands.cmd_rename(Namespace(name="alpha", new_name="beta"))
        with self.assertRaises(DatabaseError):
            commands.cmd_rename(Namespace(name="missing", new_name="gamma"))
        with self.assertRaises(DatabaseError):
            commands.cmd_rename(Namespace(name="alpha", new_name="alpha"))

    def test_duplicate_default_name_and_suffix_progression(self):
        orig = self._make("base")
        self.assertEqual(commands.cmd_duplicate(Namespace(name="base", new_name=None)), 0)
        self.assertIsNotNone(self._dbmod.DB.load("base"))
        dup = self._dbmod.DB.load("base_copy")
        self.assertIsNotNone(dup)
        self.assertEqual(dup.settings, orig["settings"])
        self.assertEqual(commands.cmd_duplicate(Namespace(name="base", new_name=None)), 0)
        self.assertIsNotNone(self._dbmod.DB.load("base_copy2"))

    def test_duplicate_explicit_name_and_conflict(self):
        self._make("base")
        self.assertEqual(commands.cmd_duplicate(Namespace(name="base", new_name="second")), 0)
        with self.assertRaises(DatabaseError):
            commands.cmd_duplicate(Namespace(name="base", new_name="second"))

    def test_parser_rename_duplicate(self):
        parser = build_parser()
        args = parser.parse_args(["rename", "a", "b"])
        self.assertEqual((args.command, args.name, args.new_name), ("rename", "a", "b"))
        args = parser.parse_args(["duplicate", "a"])
        self.assertEqual((args.command, args.name, args.new_name), ("duplicate", "a", None))


if __name__ == "__main__":
    unittest.main()
