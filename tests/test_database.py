import os
import platform
import sqlite3
from contextlib import closing
from unittest import mock
import tempfile
import unittest
from pathlib import Path

from xpl_manager import database as dbmod
from xpl_manager.database import (
    DB,
    DatabaseError,
    get_active_profile,
    sql_literal,
    validate_profile_name,
    validate_settings,
)
from xpl_manager.generators import generate_profile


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
        dbmod.clear_db_path_cache()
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


if __name__ == "__main__":
    unittest.main()
