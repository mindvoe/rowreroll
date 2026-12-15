import os
import platform
import sqlite3
import subprocess
from contextlib import closing
from unittest import mock
import tempfile
import unittest
from pathlib import Path

from xpl_manager import database as dbmod
from xpl_manager import shell as shellmod
from xpl_manager.config import KNOWN_PACKAGES
from xpl_manager.database import (
    DB,
    DatabaseError,
    detect_installed_packages,
    get_active_profile,
    get_target_package,
    probe_root,
    prune_regen_profiles,
    prune_snapshots,
    sql_literal,
    target_packages,
    validate_profile_name,
    validate_settings,
)
from xpl_manager.generators import generate_profile
from xpl_manager.shell import apply_workflow


class TestValidation(unittest.TestCase):
    def test_profile_name_rejects_traversal(self):
        for bad in ["../evil", "..\\evil", "a/b", "a\\b", "", "  ", "x" * 65, "has space"]:
            with self.subTest(name=bad), self.assertRaises(DatabaseError):
                validate_profile_name(bad)

    def test_profile_name_accepts_normal(self):
        self.assertEqual(validate_profile_name("prof_pixel_8_20260101"), "prof_pixel_8_20260101")

    def test_setting_key_rejects_injection(self):
        with self.assertRaises(DatabaseError):
            validate_settings({"x'); DROP TABLE settings;--": "1"})

    def test_sql_literal_escapes_quotes(self):
        self.assertEqual(sql_literal("a'b"), "'a''b'")


class TestTargetDetection(unittest.TestCase):
    def setUp(self):
        dbmod.clear_target_packages_cache()
        self.addCleanup(dbmod.clear_target_packages_cache)

    def test_known_packages_order(self):
        self.assertEqual(KNOWN_PACKAGES, ("com.ggv.roworldsea.website", "com.ggv.roworldsea.aos"))

    def test_env_override_wins(self):
        with mock.patch.dict(os.environ, {"XPL_PACKAGE_NAME": "com.ggv.roworldsea.aos"}):
            self.assertEqual(detect_installed_packages(), ["com.ggv.roworldsea.aos"])
            self.assertEqual(target_packages(), ["com.ggv.roworldsea.aos"])
            self.assertEqual(get_target_package(), "com.ggv.roworldsea.aos")

    def test_env_override_invalid_raises(self):
        with mock.patch.dict(os.environ, {"XPL_PACKAGE_NAME": "not a pkg"}):
            with self.assertRaises(DatabaseError):
                detect_installed_packages()

    def test_android_pm_detection_orders_by_known_and_caches(self):
        completed = subprocess.CompletedProcess(
            ["pm"], 0,
            stdout="package:com.ggv.roworldsea.aos\npackage:com.other.app\npackage:com.ggv.roworldsea.website\n",
            stderr="",
        )
        with (
            mock.patch.object(dbmod, "is_windows", return_value=False),
            mock.patch.object(dbmod, "run_root", return_value=completed) as run_mock,
            mock.patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("XPL_PACKAGE_NAME", None)
            self.assertEqual(
                detect_installed_packages(),
                ["com.ggv.roworldsea.website", "com.ggv.roworldsea.aos"],
            )
            self.assertEqual(run_mock.call_count, 1)
            detect_installed_packages()  # cached: no second probe
            self.assertEqual(run_mock.call_count, 1)
            dbmod.clear_target_packages_cache()
            detect_installed_packages()
            self.assertEqual(run_mock.call_count, 2)

    def test_android_fallback_to_data_dir_test(self):
        pm_empty = subprocess.CompletedProcess(["pm"], 0, stdout="", stderr="")
        exists = subprocess.CompletedProcess(["test"], 0, stdout="", stderr="")
        missing = subprocess.CompletedProcess(["test"], 1, stdout="", stderr="")
        with (
            mock.patch.object(dbmod, "is_windows", return_value=False),
            mock.patch.object(dbmod, "run_root", side_effect=[pm_empty, exists, missing]),
            mock.patch.dict(os.environ, {}, clear=False),
        ):
            os.environ.pop("XPL_PACKAGE_NAME", None)
            self.assertEqual(detect_installed_packages(), ["com.ggv.roworldsea.website"])


class TestShellTargets(unittest.TestCase):
    def test_force_stop_game_covers_all_targets(self):
        with (
            mock.patch.object(shellmod, "target_packages", return_value=list(KNOWN_PACKAGES)),
            mock.patch.object(shellmod, "run_am") as run_am,
            mock.patch.object(shellmod, "run_root"),
        ):
            shellmod.force_stop_game()
        stopped = [call.args[0] for call in run_am.call_args_list]
        self.assertTrue(any("com.ggv.roworldsea.website" in c for c in stopped), stopped)
        self.assertTrue(any("com.ggv.roworldsea.aos" in c for c in stopped), stopped)


class ProfileStoreTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = dbmod.PROFILES_DIR
        dbmod.PROFILES_DIR = Path(self._tmp.name)

    def tearDown(self):
        dbmod.PROFILES_DIR = self._old
        self._tmp.cleanup()


class TestProfileStore(ProfileStoreTestCase):
    def test_save_load_delete_roundtrip(self):
        prof = generate_profile(name="roundtrip")
        path = dbmod.save_profile(prof)
        self.assertTrue(path.is_file())
        loaded = DB.load("roundtrip")
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.settings, prof["settings"])
        self.assertEqual([p["name"] for p in DB.list()], ["roundtrip"])
        self.assertTrue(DB.delete("roundtrip"))
        self.assertFalse(DB.delete("roundtrip"))

    def test_load_missing_returns_none(self):
        self.assertIsNone(DB.load("does-not-exist"))

    def test_prune_snapshots_keeps_newest(self):
        for i in range(1, 8):
            prof = generate_profile(name=f"autosnap_20260101_00000{i}")
            prof["created"] = f"2026-01-01T00:00:0{i}"
            dbmod.save_profile(prof)
        dbmod.save_profile(generate_profile(name="keepme"))
        self.assertEqual(prune_snapshots(keep=3), 4)
        remaining = {p["name"] for p in DB.list()}
        self.assertEqual(
            remaining,
            {"autosnap_20260101_000005", "autosnap_20260101_000006", "autosnap_20260101_000007", "keepme"},
        )

    def test_prune_regen_keeps_newest_and_other_prefixes(self):
        for i in range(1, 8):
            prof = generate_profile(name=f"regen_20260101_00000{i}")
            prof["created"] = f"2026-01-01T00:00:0{i}"
            dbmod.save_profile(prof)
        dbmod.save_profile(generate_profile(name="keepme"))
        dbmod.save_profile(generate_profile(name="autosnap_keepme_too"))
        self.assertEqual(prune_regen_profiles(keep=3), 4)
        remaining = {p["name"] for p in DB.list()}
        self.assertEqual(
            remaining,
            {"regen_20260101_000005", "regen_20260101_000006", "regen_20260101_000007",
             "keepme", "autosnap_keepme_too"},
        )

    def test_active_profile_from_injected_settings(self):
        prof = generate_profile(name="active-one")
        dbmod.save_profile(prof)
        listing = DB.list()
        self.assertEqual(get_active_profile(listing, current_settings=prof["settings"]), "active-one")
        self.assertIsNone(get_active_profile(listing, current_settings={}))


@unittest.skipUnless(platform.system() == "Windows", "Windows sqlite backend test")
class TestWindowsSqliteBackend(ProfileStoreTestCase):
    def setUp(self):
        super().setUp()
        self._dbtmp = tempfile.TemporaryDirectory()
        db_file = Path(self._dbtmp.name) / "xlua.db"
        env = mock.patch.dict(os.environ, {"XPL_DB_PATH": str(db_file)})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(dbmod.clear_db_path_cache)
        self.addCleanup(dbmod.clear_target_packages_cache)
        dbmod.clear_db_path_cache()
        dbmod.clear_target_packages_cache()
        with closing(sqlite3.connect(db_file)) as conn:
            conn.executescript(
                """
                CREATE TABLE settings(user INTEGER, category TEXT, name TEXT, value TEXT,
                                      PRIMARY KEY(user,category,name));
                CREATE TABLE assignments(user INTEGER, category TEXT, hook TEXT, installed INTEGER,
                                         used INTEGER, restricted INTEGER, exception TEXT,
                                         old TEXT, new TEXT, PRIMARY KEY(user,category,hook));
                """
            )

    def tearDown(self):
        dbmod.clear_db_path_cache()
        dbmod.clear_target_packages_cache()
        self._dbtmp.cleanup()
        super().tearDown()

    def test_apply_get_verify_roundtrip(self):
        prof = generate_profile(name="win-apply")
        DB.apply(prof["settings"])
        current = DB.get_settings()
        for key in ("device.model", "unique.android.id", "unique.drm.id"):
            self.assertEqual(current[key], prof["settings"][key])
        hooks = dict(DB.verify_assignments())
        self.assertEqual(hooks["PrivacyEx.MediaDrm.getPropertyByteArray"], prof["settings"]["unique.drm.id"])
        self.assertGreater(len(hooks), 50)

    def test_apply_workflow_snapshots_previous_settings(self):
        first = generate_profile(name="snap-first")
        apply_workflow(first["settings"])  # empty DB: no snapshot possible yet
        self.assertEqual([p for p in DB.list() if p["name"].startswith("autosnap_")], [])
        second = generate_profile(name="snap-second")
        apply_workflow(second["settings"])  # snapshots first's settings
        snaps = [p for p in DB.list() if p["name"].startswith("autosnap_")]
        self.assertEqual(len(snaps), 1)
        snap = DB.load(snaps[0]["name"])
        self.assertEqual(snap.settings["unique.android.id"], first["settings"]["unique.android.id"])  # type: ignore[union-attr]
        self.assertEqual(DB.get_settings()["unique.android.id"], second["settings"]["unique.android.id"])

    def test_apply_to_both_variants(self):
        prof = generate_profile(name="dual-apply")
        DB.apply(prof["settings"], packages=list(KNOWN_PACKAGES))
        for pkg in KNOWN_PACKAGES:
            with self.subTest(package=pkg):
                current = DB.get_settings(pkg)
                self.assertEqual(current["unique.android.id"], prof["settings"]["unique.android.id"])
                hooks = dict(DB.verify_assignments(pkg))
                self.assertGreater(len(hooks), 50)
                self.assertEqual(
                    hooks["PrivacyEx.MediaDrm.getPropertyByteArray"],
                    prof["settings"]["unique.drm.id"],
                )


class TestProbeRoot(unittest.TestCase):
    def _completed(self, stdout, returncode=0):
        return subprocess.CompletedProcess(args=["su", "-c", "id"], returncode=returncode, stdout=stdout, stderr="")

    def test_probe_root_returns_id_output_on_uid0(self):
        out = "uid=0(root) gid=0(root) groups=0(root) context=u:r:magisk:s0"
        with mock.patch.object(dbmod, "run_root", return_value=self._completed(out)):
            self.assertEqual(probe_root(), out)

    def test_probe_root_none_when_su_denied(self):
        with mock.patch.object(dbmod, "run_root", return_value=self._completed("", returncode=1)):
            self.assertIsNone(probe_root())

    def test_probe_root_none_when_su_times_out(self):
        with mock.patch.object(dbmod, "run_root", side_effect=DatabaseError("Command timed out: id")):
            self.assertIsNone(probe_root())

    def test_probe_root_none_when_output_not_root(self):
        with mock.patch.object(dbmod, "run_root", return_value=self._completed("uid=10059(u0_a59)")):
            self.assertIsNone(probe_root())


class TestApplyWorkflowFailureReload(unittest.TestCase):
    """A failed DB write must still reload XPL (never leave it stopped)."""

    def _patch_workflow(self, apply_side_effect=None, post_side_effect=None):
        return (
            mock.patch.object(shellmod, "is_windows", return_value=False),
            mock.patch.object(shellmod, "pre_apply_workflow"),
            mock.patch.object(shellmod, "_snapshot_current"),
            mock.patch.object(shellmod.DB, "apply", side_effect=apply_side_effect),
            mock.patch.object(shellmod, "post_apply_workflow", side_effect=post_side_effect),
        )

    def test_success_path_runs_pre_apply_post_in_order(self):
        pre, snap, apply_mock, post = None, None, None, None
        patchers = self._patch_workflow()
        started = [p.start() for p in patchers]
        try:
            _, pre, snap, apply_mock, post = started
            apply_workflow({"a": "1"})
        finally:
            for p in reversed(patchers):
                p.stop()
        pre.assert_called_once_with()
        snap.assert_called_once_with()
        apply_mock.assert_called_once_with({"a": "1"})
        post.assert_called_once_with()

    def test_failed_apply_still_reloads_and_propagates(self):
        patchers = self._patch_workflow(apply_side_effect=DatabaseError("disk full"))
        started = [p.start() for p in patchers]
        try:
            post = started[-1]
            with self.assertRaises(DatabaseError):
                apply_workflow({"a": "1"})
        finally:
            for p in reversed(patchers):
                p.stop()
        post.assert_called_once_with()

    def test_reload_failure_does_not_mask_apply_failure(self):
        patchers = self._patch_workflow(
            apply_side_effect=DatabaseError("disk full"),
            post_side_effect=RuntimeError("am failed"),
        )
        started = [p.start() for p in patchers]
        try:
            with self.assertRaises(DatabaseError):
                apply_workflow({"a": "1"})
        finally:
            for p in reversed(patchers):
                p.stop()


if __name__ == "__main__":
    unittest.main()
