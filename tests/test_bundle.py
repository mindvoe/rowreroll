import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from xpl_manager import database as dbmod
from xpl_manager.database import (
    BUNDLE_FORMAT,
    DB,
    DatabaseError,
    export_all_profiles,
    import_bundle,
    resolve_download_dir,
)
from xpl_manager.devices import DEVICE_PROFILES_BY_ID
from xpl_manager.generators import generate_profile


def _profile(name: str) -> dict:
    return generate_profile(DEVICE_PROFILES_BY_ID["pixel_8"], name=name)


class BundleTestCase(unittest.TestCase):
    def setUp(self):
        self._old_profiles_dir = dbmod.PROFILES_DIR
        self._temps: list[tempfile.TemporaryDirectory] = []
        self.store = self._new_store("store-a")

    def tearDown(self):
        dbmod.PROFILES_DIR = self._old_profiles_dir
        for tmp in self._temps:
            tmp.cleanup()

    def _new_store(self, label: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self._temps.append(tmp)
        path = Path(tmp.name) / label
        path.mkdir(parents=True)
        dbmod.PROFILES_DIR = path
        return path

    def _seed_two(self) -> tuple[dict, dict]:
        a, b = _profile("alpha"), _profile("beta")
        dbmod.save_profile(a)
        dbmod.save_profile(b)
        return a, b


class TestExportAll(BundleTestCase):
    def test_export_all_to_download_dir_single_file(self):
        a, b = self._seed_two()
        download = Path(self._temps[0].name) / "Download"
        path, count = export_all_profiles(download_dir=download)
        self.assertEqual(count, 2)
        self.assertEqual(path.parent, download)
        self.assertTrue(path.name.endswith(".xplbundle.json"))
        bundle = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(bundle["format"], BUNDLE_FORMAT)
        self.assertEqual(bundle["version"], 1)
        self.assertEqual(bundle["profile_count"], 2)
        self.assertEqual({p["name"] for p in bundle["profiles"]}, {"alpha", "beta"})
        alpha = next(p for p in bundle["profiles"] if p["name"] == "alpha")
        self.assertEqual(alpha["settings"], a["settings"])

    def test_export_explicit_out_path(self):
        self._seed_two()
        out = Path(self._temps[0].name) / "custom" / "mybackup.xplbundle.json"
        path, count = export_all_profiles(out_path=out)
        self.assertEqual(path, out)
        self.assertEqual(count, 2)

    def test_export_empty_store_raises(self):
        with self.assertRaises(DatabaseError):
            export_all_profiles(download_dir=self.store)


class TestImportBundle(BundleTestCase):
    def _export_then_switch_store(self) -> Path:
        self._seed_two()
        download = Path(self._temps[0].name) / "Download"
        path, _ = export_all_profiles(download_dir=download)
        self._new_store("store-b")
        return path

    def test_roundtrip_into_empty_store(self):
        bundle = self._export_then_switch_store()
        result = import_bundle(bundle)
        self.assertEqual(sorted(result["imported"]), ["alpha", "beta"])
        self.assertEqual(result["errors"], [])
        self.assertIsNotNone(DB.load("alpha"))
        self.assertIsNotNone(DB.load("beta"))

    def test_conflict_rename_default_preserves_original(self):
        bundle = self._export_then_switch_store()
        import_bundle(bundle)
        original_id = DB.load("alpha").settings["unique.android.id"]  # type: ignore[union-attr]
        result = import_bundle(bundle)  # again, default rename
        self.assertEqual(result["errors"], [])
        self.assertEqual(sorted(result["imported"]), ["alpha_2", "beta_2"])
        self.assertEqual(result["renamed"], {"alpha": "alpha_2", "beta": "beta_2"})
        self.assertEqual(DB.load("alpha").settings["unique.android.id"], original_id)  # type: ignore[union-attr]

    def test_conflict_skip(self):
        bundle = self._export_then_switch_store()
        import_bundle(bundle)
        result = import_bundle(bundle, on_conflict="skip")
        self.assertEqual(result["imported"], [])
        self.assertEqual(sorted(result["skipped"]), ["alpha", "beta"])

    def test_conflict_overwrite(self):
        bundle = self._export_then_switch_store()
        import_bundle(bundle)
        data = json.loads(bundle.read_text(encoding="utf-8"))
        data["profiles"][0]["settings"]["unique.android.id"] = "f" * 16
        bundle.write_text(json.dumps(data), encoding="utf-8")
        result = import_bundle(bundle, on_conflict="overwrite")
        self.assertIn(data["profiles"][0]["name"], result["imported"])
        loaded = DB.load(data["profiles"][0]["name"])
        self.assertEqual(loaded.settings["unique.android.id"], "f" * 16)  # type: ignore[union-attr]

    def test_legacy_single_profile_json_imports_as_one(self):
        legacy = _profile("legacy-one")
        source = Path(self._temps[0].name) / "legacy.json"
        source.write_text(json.dumps(legacy), encoding="utf-8")
        result = import_bundle(source)
        self.assertEqual(result["imported"], ["legacy-one"])

    def test_partial_errors_do_not_abort_import(self):
        bundle = {
            "format": BUNDLE_FORMAT,
            "version": 1,
            "profiles": [
                _profile("good-one"),
                {"name": "../evil", "settings": {"device.model": "X"}},
                {"name": "bad-key", "settings": {"bad key!": "x"}},
            ],
        }
        source = Path(self._temps[0].name) / "mixed.xplbundle.json"
        source.write_text(json.dumps(bundle), encoding="utf-8")
        result = import_bundle(source)
        self.assertEqual(result["imported"], ["good-one"])
        self.assertEqual(len(result["errors"]), 2)
        self.assertIsNotNone(DB.load("good-one"))
        self.assertIsNone(DB.load("good-one") and DB.load("bad-key"))

    def test_invalid_bundle_raises(self):
        source = Path(self._temps[0].name) / "junk.json"
        source.write_text('{"hello": 1}', encoding="utf-8")
        with self.assertRaises(DatabaseError):
            import_bundle(source)
        source.write_text("not json", encoding="utf-8")
        with self.assertRaises(DatabaseError):
            import_bundle(source)
        with self.assertRaises(DatabaseError):
            import_bundle(self.store / "missing.xplbundle.json")


class TestResolveDownloadDir(unittest.TestCase):
    def test_explicit_and_env_precedence(self):
        with mock.patch.dict(os.environ, {"XPL_DOWNLOAD_DIR": "/tmp/env-download"}):
            self.assertEqual(resolve_download_dir("/tmp/explicit"), Path("/tmp/explicit"))
            self.assertEqual(resolve_download_dir(), Path("/tmp/env-download"))


if __name__ == "__main__":
    unittest.main()
