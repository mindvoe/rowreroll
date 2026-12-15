"""Random value generators for spoofing profiles.

Identifiers that have check digits (IMEI, ICCID) are generated with a valid
Luhn check digit. Device-derived settings come from the selected
:class:`~xpl_manager.models.DeviceProfile`, so fingerprint, display, RAM,
GPU and User-Agent always agree with each other.
"""

import random
import uuid as uuid_module
from datetime import datetime
from typing import Callable

from .config import PACKAGE_NAME
from .devices import DEVICE_PROFILES
from .hooks import DEFAULT_LOCALE
from .models import DeviceProfile

# Android release -> API level. Kept explicit so a typo fails loudly.
SDK_BY_ANDROID: dict[str, str] = {"14": "34", "15": "35", "16": "36"}


def luhn_check_digit(payload: str) -> str:
    """Return the Luhn check digit for a numeric payload (without check digit)."""
    total = 0
    # The check digit will be appended, so payload digits are processed from
    # the right starting with the digit immediately left of the check digit.
    for i, ch in enumerate(reversed(payload)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - (total % 10)) % 10)


def luhn_is_valid(number: str) -> bool:
    """Validate a numeric string including its Luhn check digit."""
    if not number.isdigit() or len(number) < 2:
        return False
    return luhn_check_digit(number[:-1]) == number[-1]


class RandomStringGenerator:
    NUMBERS = "0123456789"
    UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    LOWER = "abcdefghijklmnopqrstuvwxyz"
    HEX = "0123456789ABCDEF"

    @staticmethod
    def hex(length: int) -> str:
        return "".join(random.choice(RandomStringGenerator.HEX) for _ in range(length))

    @staticmethod
    def num(length: int) -> str:
        return "".join(random.choice(RandomStringGenerator.NUMBERS) for _ in range(length))

    @staticmethod
    def alphanum(length: int) -> str:
        chars = RandomStringGenerator.NUMBERS + RandomStringGenerator.UPPER + RandomStringGenerator.LOWER
        return "".join(random.choice(chars) for _ in range(length))


class Randomizers:
    @staticmethod
    def imei() -> str:
        """15-digit IMEI with a valid Luhn check digit."""
        payload = RandomStringGenerator.num(14)
        return payload + luhn_check_digit(payload)

    @staticmethod
    def meid() -> str:
        return RandomStringGenerator.hex(14).upper()

    @staticmethod
    def android_id() -> str:
        return RandomStringGenerator.hex(16).lower()

    @staticmethod
    def gsf_id() -> str:
        return RandomStringGenerator.hex(16).upper()

    @staticmethod
    def mac() -> str:
        """Locally-administered unicast MAC, e.g. ``02:1A:2B:3C:4D:5E``."""
        first = (random.randint(0, 255) & 0xFE) | 0x02
        rest = [random.randint(0, 255) for _ in range(5)]
        return ":".join(f"{b:02X}" for b in [first, *rest])

    @staticmethod
    def uuid() -> str:
        return str(uuid_module.uuid4())

    @staticmethod
    def serial() -> str:
        return RandomStringGenerator.alphanum(12)

    @staticmethod
    def iccid() -> str:
        """ICCID: ``89`` + 17 digits + Luhn check digit = 20 digits."""
        payload = "89" + RandomStringGenerator.num(17)
        return payload + luhn_check_digit(payload)

    @staticmethod
    def imsi(mcc: str = "254", mnc: str = "01") -> str:
        """IMSI for DEFAULT_LOCALE (Iceland, MCC 254): 15 digits total."""
        msin_len = 15 - len(mcc) - len(mnc)
        if msin_len <= 0:
            raise ValueError("mcc+mnc must be shorter than 15 digits")
        return mcc + mnc + RandomStringGenerator.num(msin_len)

    @staticmethod
    def msisdn() -> str:
        """Icelandic mobile number: 7 digits starting 7/8/9 (``+354`` omitted)."""
        return random.choice("789") + RandomStringGenerator.num(6)

    @staticmethod
    def ssid() -> str:
        prefixes = ["Home", "Guest", "Office", "Cafe", "Hotel", "Library", "Family"]
        return random.choice(prefixes) + "-" + RandomStringGenerator.alphanum(4)

    @staticmethod
    def ipv4() -> str:
        """Private LAN host address; correlated with gateway in generate_profile()."""
        return f"192.168.{random.randint(0, 255)}.{random.randint(2, 254)}"

    @staticmethod
    def gateway() -> str:
        return f"192.168.{random.randint(0, 255)}.1"

    @staticmethod
    def dns() -> str:
        return random.choice(["1.1.1.1", "8.8.8.8", "9.9.9.9", "208.67.222.222"])

    @staticmethod
    def boot_id() -> str:
        return Randomizers.uuid()

    @staticmethod
    def drm_id() -> str:
        return RandomStringGenerator.hex(64).lower()

    @staticmethod
    def adv_id() -> str:
        return Randomizers.uuid()

    @staticmethod
    def oaid() -> str:
        return Randomizers.uuid()

    @staticmethod
    def vaid() -> str:
        return Randomizers.uuid()

    @staticmethod
    def aaid() -> str:
        return Randomizers.vaid()

    @staticmethod
    def app_set_id() -> str:
        return Randomizers.uuid()

    @staticmethod
    def baidu_id() -> str:
        return RandomStringGenerator.hex(32).lower()

    @staticmethod
    def bt_name() -> str:
        brands = ["Pixel", "Galaxy", "OnePlus", "Xiaomi", "OPPO", "Vivo", "Moto", "Nokia", "Sony", "Fairphone"]
        return random.choice(brands) + " " + RandomStringGenerator.alphanum(4)

    @staticmethod
    def vbmeta() -> str:
        return RandomStringGenerator.hex(64).lower()

    @staticmethod
    def email() -> str:
        return f"user{RandomStringGenerator.num(6)}@example.com"


# Mapping of setting key -> randomizer function
RANDOMIZERS: dict[str, Callable[[], str]] = {
    "unique.android.id": Randomizers.android_id,
    "unique.gsf.id": Randomizers.gsf_id,
    "unique.serial.no": Randomizers.serial,
    "unique.boot.id": Randomizers.boot_id,
    "unique.guid.uuid": Randomizers.uuid,
    "unique.drm.id": Randomizers.drm_id,
    "unique.google.advertising.id": Randomizers.adv_id,
    "unique.open.anon.advertising.id": Randomizers.oaid,
    "unique.facebook.advertising.id": Randomizers.adv_id,
    "unique.app.set.id": Randomizers.app_set_id,
    "unique.app.va.id": Randomizers.vaid,
    "unique.app.anon.id": Randomizers.aaid,
    "settings.unique.baidu.device.id.1": Randomizers.baidu_id,
    "cell.unique.imei.1": Randomizers.imei,
    "cell.unique.imei.2": Randomizers.imei,
    "cell.unique.meid.1": Randomizers.meid,
    "cell.unique.meid.2": Randomizers.meid,
    "cell.unique.subscriber.id.1": Randomizers.imsi,
    "cell.unique.subscriber.id.2": Randomizers.imsi,
    "cell.unique.phone.number.1": Randomizers.msisdn,
    "cell.unique.phone.number.2": Randomizers.msisdn,
    "cell.unique.sim.icc.id.1": Randomizers.iccid,
    "cell.unique.sim.icc.id.2": Randomizers.iccid,
    "cell.unique.msin.1": lambda: RandomStringGenerator.num(9),
    "cell.unique.msin.2": lambda: RandomStringGenerator.num(9),
    "unique.network.mac.address": Randomizers.mac,
    "unique.network.bssid": Randomizers.mac,
    "unique.network.ssid": Randomizers.ssid,
    "unique.bluetooth.address": Randomizers.mac,
    "unique.bluetooth.name": Randomizers.bt_name,
    "network.gateway": Randomizers.gateway,
    "network.dns": Randomizers.dns,
    "network.host.address": Randomizers.ipv4,
    "props.unique.vbmeta.digest": Randomizers.vbmeta,
    "props.unique.persist.radio.serialno": Randomizers.serial,
    "props.unique.ril.serialnumber": Randomizers.serial,
    "settings.xiaomi.gcbooster.uuid": Randomizers.uuid,
    "settings.xiaomi.mdm.uuid": Randomizers.uuid,
    "settings.xiaomi.key.mqs.uuid": Randomizers.uuid,
    "settings.xiaomi.extm.uuid": Randomizers.uuid,
    "settings.one.plus.security.uuid": Randomizers.uuid,
    "settings.unique.pay.session.id": Randomizers.uuid,
    "device.unique.name": Randomizers.bt_name,
    "device.unique.bluetooth.name": Randomizers.bt_name,
    "unique.account.email": Randomizers.email,
}


def _sdk_for(android: str) -> str:
    try:
        return SDK_BY_ANDROID[android]
    except KeyError as exc:
        raise ValueError(
            f"Unknown Android version {android!r}; add it to SDK_BY_ANDROID "
            f"(known: {sorted(SDK_BY_ANDROID)})"
        ) from exc


def _user_agent(p: DeviceProfile) -> str:
    return (
        f"Mozilla/5.0 (Linux; Android {p.latest_android}; {p.model}) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
    )


# Device-specific settings derived from device profile
DEVICE_SETTINGS: dict[str, Callable[[DeviceProfile], str]] = {
    "device.manufacturer": lambda p: p.manufacturer,
    "device.brand": lambda p: p.brand,
    "device.model": lambda p: p.model,
    "device.codename": lambda p: p.device,
    "android.build.version": lambda p: p.latest_android,
    "android.build.version.sdk": lambda p: _sdk_for(p.latest_android),
    "android.build.fingerprint": lambda p: p.latest_build,
    "android.build.id": lambda p: p.latest_build_id,
    "android.build.display.id": lambda p: p.latest_build_id,
    "android.build.description": lambda p: (
        f"{p.product}-{p.latest_parsed['build_type']} {p.latest_android} "
        f"{p.latest_build_id} {p.latest_incremental} release-keys"
    ),
    "android.build.flavor": lambda p: f"{p.product}-{p.latest_parsed['build_type']}",
    "android.build.codename": lambda p: "REL",
    "soc.board.manufacturer": lambda p: p.manufacturer,
    "soc.board.model": lambda p: p.soc,
    "soc.cpu.architecture": lambda p: p.arch,
    "soc.cpu.processor.count": lambda p: str(p.cpu),
    "soc.cpu.abi": lambda p: p.abi,
    "soc.cpu.abi.list": lambda p: f"{p.abi},armeabi-v7a,armeabi",
    "soc.board.config.code.name": lambda p: p.board,
    "soc.board.manufacturer.id": lambda p: p.hardware,
    "soc.gpu.open.gles.renderer": lambda p: p.gpu,
    "hardware.memory.total": lambda p: str(p.ram_total_gb),
    "hardware.memory.available": lambda p: str(max(1, p.ram_total_gb // 2)),
    "display.width": lambda p: str(p.display_width),
    "display.height": lambda p: str(p.display_height),
    "display.refresh.rate.hz": lambda p: str(p.refresh_rate_hz),
    "display.density.dpi": lambda p: str(p.display_dpi),
    "hardware.camera.count": lambda p: str(p.camera_count),
    "battery.capacity.mah": lambda p: str(p.battery_mah),
    "user.agent": _user_agent,
}


def generate_profile(device: DeviceProfile | None = None, name: str | None = None) -> dict:
    """Generate a complete spoofing profile as a plain dict (JSON-ready)."""
    if device is None:
        device = random.choice(DEVICE_PROFILES)

    settings: dict[str, str] = {}

    # Random values first; device settings below override where applicable.
    for key, fn in RANDOMIZERS.items():
        settings[key] = fn()
    for key, fn in DEVICE_SETTINGS.items():
        settings[key] = fn(device)
    settings.update(DEFAULT_LOCALE)
    # DEFAULT_LOCALE carries a generic UA; the device UA must win.
    settings["user.agent"] = _user_agent(device)

    # Correlate host IP with the gateway subnet (independent randomizers
    # would otherwise produce an unreachable host).
    gateway = settings.get("network.gateway", "192.168.0.1")
    subnet = gateway.rsplit(".", 1)[0]
    settings["network.host.address"] = f"{subnet}.{random.randint(2, 254)}"

    profile_name = name or f"prof_{device.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    return {
        "name": profile_name,
        "created": datetime.now().isoformat(timespec="seconds"),
        "package": PACKAGE_NAME,
        "device": device.id,
        "android": device.latest_android,
        "settings": settings,
    }
