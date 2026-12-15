"""Flexible xlua.db path resolution: the xplex-<uuid> suffix differs per
install/device, so resolution must rely on env overrides + discovery of the
newest match, never on a hard-coded UUID.
"""

import os
import platform
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from xpl_manager import database as dbmod
from xpl_manager.database import DatabaseError

UUID_DIR_RE = re.compile(r"xplex-[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def _make_db(root: Path, dirname: str, mtime: float | None = None) -> Path:
    d = root / dirname
    d.mkdir(parents=True, exist_ok=True)
    f = d / "xlua.db"
    f.write_bytes(b"fake")
    if mtime is not None:
        os.utime(f, (mtime, mtime))
    return f


@unittest.skipUnless(platform.system() == "Windows", "Windows discovery test")
class TestWindowsDiscovery(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self._roots = mock.patch.object(dbmod, "windows_db_search_roots", lambda: [self.root])
        self._roots.start()
        self.addCleanup(self._roots.stop)
        self.addCleanup(dbmod.clear_db_path_cache)
        self.addCleanup(self._tmp.cleanup)
        dbmod.clear_db_path_cache()
        # Isolate from any developer env.
        env_guard = mock.patch.dict(os.environ, {}, clear=False)
        env_guard.start()
        self.addCleanup(env_guard.stop)
        os.environ.pop("XPL_DB_PATH", None)
        os.environ.pop("XPL_DB_DIR", None)

    def test_picks_newest_of_multiple_xplex_dirs(self):
        old = _make_db(self.root, "xplex-aaaaaaaa-1111-2222-3333-444444444444", mtime=time.time() - 1000)
        new = _make_db(self.root, "xplex-bbbbbbbb-5555-6666-7777-888888888888", mtime=time.time())
        self.assertEqual(dbmod.get_db_path(), str(new))
        self.assertNotEqual(dbmod.get_db_path(), str(old))

    def test_env_path_wins_over_discovery(self):
        _make_db(self.root, "xplex-aaaaaaaa-1111-2222-3333-444444444444", mtime=time.time())
        exact = _make_db(self.root, "elsewhere", mtime=time.time() - 5000)
        with mock.patch.dict(os.environ, {"XPL_DB_PATH": str(exact)}):
            self.assertEqual(dbmod.get_db_path(), str(exact))

    def test_env_dir_parent_searches_nested(self):
        nested = _make_db(self.root, "xplex-cccccccc-1111-2222-3333-444444444444")
        with mock.patch.dict(os.environ, {"XPL_DB_DIR": str(self.root)}):
            self.assertEqual(dbmod.get_db_path(), str(nested))

    def test_env_dir_itself_is_xplex_dir(self):
        db = _make_db(self.root, "xplex-dddddddd-1111-2222-3333-444444444444")
        with mock.patch.dict(os.environ, {"XPL_DB_DIR": str(db.parent)}):
            self.assertEqual(dbmod.get_db_path(), str(db))

    def test_env_path_missing_raises_with_hint_not_fallback(self):
        _make_db(self.root, "xplex-aaaaaaaa-1111-2222-3333-444444444444")
        missing = self.root / "xplex-00000000-0000-0000-0000-000000000000" / "xlua.db"
        with mock.patch.dict(os.environ, {"XPL_DB_PATH": str(missing)}):
            with self.assertRaises(DatabaseError) as ctx:
                dbmod.get_db_path()
        self.assertIn("XPL_DB_PATH", str(ctx.exception))

    def test_nothing_found_raises_and_is_not_cached_as_success(self):
        with self.assertRaises(DatabaseError) as ctx:
            dbmod.get_db_path()
        self.assertIn("xplex-*", str(ctx.exception))
        # After creating a DB, resolution succeeds (failure was not cached).
        created = _make_db(self.root, "xplex-eeeeeeee-1111-2222-3333-444444444444")
        self.assertEqual(dbmod.get_db_path(), str(created))

    def test_discovery_result_is_cached_until_cleared(self):
        first = _make_db(self.root, "xplex-aaaaaaaa-1111-2222-3333-444444444444", mtime=time.time() - 100)
        self.assertEqual(dbmod.get_db_path(), str(first))
        _make_db(self.root, "xplex-bbbbbbbb-5555-6666-7777-888888888888", mtime=time.time() + 100)
        self.assertEqual(dbmod.get_db_path(), str(first))  # cached
        dbmod.clear_db_path_cache()
        self.assertIn("xplex-bbbbbbbb", dbmod.get_db_path())


class TestPickNewest(unittest.TestCase):
    def test_tie_break_is_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            a = _make_db(Path(td), "xplex-aaaaaaaa-0000-0000-0000-000000000000", mtime=1000)
            b = _make_db(Path(td), "xplex-bbbbbbbb-0000-0000-0000-000000000000", mtime=1000)
            self.assertEqual(dbmod._pick_newest([a, b]), dbmod._pick_newest([b, a]))


class TestNoHardcodedUuid(unittest.TestCase):
    def test_no_concrete_xplex_uuid_in_production_code(self):
        pkg = Path(dbmod.__file__).parent
        offenders = []
        for py in pkg.glob("*.py"):
            for m in UUID_DIR_RE.finditer(py.read_text(encoding="utf-8")):
                offenders.append(f"{py.name}: {m.group(0)}")
        self.assertEqual(offenders, [], "hard-coded xplex UUID(s) found")

    def test_android_discovery_uses_newest_glob(self):
        # The Android discovery command is built from the glob constant;
        # assert its shape without needing a rooted device.
        self.assertIn("xplex-*", dbmod.DB_GLOB_ANDROID)
        self.assertTrue(dbmod.DB_GLOB_ANDROID.endswith("/xlua.db"))


if __name__ == "__main__":
    unittest.main()
