import unittest

from xpl_manager.devices import DEVICE_PROFILES
from xpl_manager.generators import (
    DEVICE_SETTINGS,
    RANDOMIZERS,
    Randomizers,
    generate_profile,
    luhn_is_valid,
)
from xpl_manager.hooks import DEFAULT_LOCALE, HOOK_TO_SETTING
from xpl_manager.models import parse_fingerprint


class TestLuhnIdentifiers(unittest.TestCase):
    def test_imei_valid_luhn_and_length(self):
        for _ in range(200):
            imei = Randomizers.imei()
            self.assertEqual(len(imei), 15)
            self.assertTrue(luhn_is_valid(imei), imei)

    def test_iccid_valid_luhn_and_length(self):
        for _ in range(200):
            iccid = Randomizers.iccid()
            self.assertEqual(len(iccid), 20)
            self.assertTrue(iccid.startswith("89"))
            self.assertTrue(luhn_is_valid(iccid), iccid)

    def test_imsi_matches_iceland_locale(self):
        imsi = Randomizers.imsi()
        self.assertEqual(len(imsi), 15)
        self.assertTrue(imsi.startswith("25401"), imsi)  # MCC 254 (IS) + MNC 01

    def test_mac_is_locally_administered_unicast(self):
        for _ in range(100):
            mac = Randomizers.mac()
            first = int(mac.split(":")[0], 16)
            self.assertEqual(first & 0x01, 0, mac)  # unicast
            self.assertEqual(first & 0x02, 0x02, mac)  # locally administered


class TestGeneratedProfileConsistency(unittest.TestCase):
    def test_every_device_generates_consistent_profile(self):
        for device in DEVICE_PROFILES:
            with self.subTest(device=device.id):
                prof = generate_profile(device)
                s = prof["settings"]
                parsed = parse_fingerprint(s["android.build.fingerprint"])
                # Fingerprint agrees with the selected device/build.
                self.assertEqual(parsed["device"], device.device)
                self.assertEqual(parsed["release"], device.latest_android)
                self.assertEqual(s["android.build.id"], parsed["build_id"])
                self.assertEqual(s["android.build.fingerprint"], device.latest_build)
                self.assertEqual(s["device.model"], device.model)
                self.assertEqual(s["display.width"], str(device.display_width))
                self.assertEqual(s["display.height"], str(device.display_height))
                self.assertEqual(s["battery.capacity.mah"], str(device.battery_mah))
                self.assertEqual(s["soc.gpu.open.gles.renderer"], device.gpu)
                self.assertIn(device.model, s["user.agent"])
                self.assertIn(f"Android {device.latest_android}", s["user.agent"])
                self.assertTrue(luhn_is_valid(s["cell.unique.imei.1"]))
                self.assertTrue(luhn_is_valid(s["cell.unique.imei.2"]))
                self.assertNotEqual(s["cell.unique.imei.1"], s["cell.unique.imei.2"])
                # Host IP is on the gateway subnet.
                self.assertEqual(
                    s["network.host.address"].rsplit(".", 1)[0],
                    s["network.gateway"].rsplit(".", 1)[0],
                )

    def test_every_hook_setting_key_is_generated(self):
        """Regression: hooks pointing at keys no generator produces."""
        generated = set(RANDOMIZERS) | set(DEVICE_SETTINGS) | set(DEFAULT_LOCALE)
        missing = {key for key in HOOK_TO_SETTING.values() if key not in generated}
        self.assertEqual(missing, set(), f"hook settings never generated: {sorted(missing)}")


if __name__ == "__main__":
    unittest.main()
