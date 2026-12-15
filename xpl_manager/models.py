"""Data models for XPL Profile Manager."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def parse_fingerprint(fingerprint: str) -> dict[str, str]:
    """Parse an Android build fingerprint.

    Format: ``brand/product/device:release/build_id/incremental:type/tags``
    e.g. ``google/shiba/shiba:14/AP1A.240305.019.A1/11445699:user/release-keys``.

    Returns a dict with brand/product/device/release/build_id/incremental/
    build_type/tags. Raises :class:`ValueError` on malformed input.
    """
    parts = fingerprint.split("/")
    if len(parts) != 6:
        raise ValueError(f"Malformed fingerprint (expected 6 '/'-separated fields): {fingerprint!r}")
    brand, product, device_release, build_id, incremental_type, tags = parts
    device, sep, release = device_release.partition(":")
    incremental, sep2, build_type = incremental_type.partition(":")
    if not (brand and product and device and release and build_id and incremental and build_type and tags):
        raise ValueError(f"Malformed fingerprint (empty field): {fingerprint!r}")
    if not sep or not sep2:
        raise ValueError(f"Malformed fingerprint (missing ':' separator): {fingerprint!r}")
    return {
        "brand": brand,
        "product": product,
        "device": device,
        "release": release,
        "build_id": build_id,
        "incremental": incremental,
        "build_type": build_type,
        "tags": tags,
    }


@dataclass
class DeviceProfile:
    """Represents a device profile for spoofing."""

    id: str
    manufacturer: str
    brand: str
    model: str
    device: str
    product: str
    hardware: str
    board: str
    soc: str
    cpu: int
    arch: str
    abi: str
    builds: dict[str, str]
    # Hardware/console properties used by generators; defaults keep older
    # constructor calls working.
    gpu: str = "Mali-G715"
    display_width: int = 1080
    display_height: int = 2400
    display_dpi: int = 420
    refresh_rate_hz: int = 120
    ram_total_gb: int = 8
    battery_mah: int = 5000
    camera_count: int = 4
    fingerprint_brand: str = ""  # defaults to ``brand``

    def __post_init__(self) -> None:
        if not self.builds:
            raise ValueError(f"DeviceProfile {self.id!r} has no builds")
        if not self.fingerprint_brand:
            self.fingerprint_brand = self.brand

    @property
    def latest_build(self) -> str:
        """Get the latest build fingerprint."""
        return list(self.builds.values())[-1]

    @property
    def latest_android(self) -> str:
        """Get the latest Android release version (e.g. ``"15"``)."""
        return list(self.builds.keys())[-1]

    @property
    def latest_api(self) -> str:
        """Backward-compatible alias for :attr:`latest_android`."""
        return self.latest_android

    @property
    def latest_parsed(self) -> dict[str, str]:
        """Parsed latest fingerprint."""
        return parse_fingerprint(self.latest_build)

    @property
    def latest_build_id(self) -> str:
        """Build ID (4th fingerprint field) of the latest build."""
        return self.latest_parsed["build_id"]

    @property
    def latest_incremental(self) -> str:
        """Incremental (5th fingerprint field) of the latest build."""
        return self.latest_parsed["incremental"]

    @property
    def display_name(self) -> str:
        """Human-readable display name."""
        return f"{self.manufacturer} {self.model} ({self.soc})"


@dataclass
class Profile:
    """Represents a saved spoofing profile."""

    name: str
    created: str
    package: str
    device: str
    android: str
    settings: dict[str, str] = field(default_factory=dict)

    @property
    def created_dt(self) -> datetime | None:
        """Parse created timestamp."""
        try:
            return datetime.fromisoformat(self.created)
        except ValueError:
            return None

    @property
    def created_short(self) -> str:
        """Short formatted creation date."""
        dt = self.created_dt
        if dt:
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        return "?"

    @property
    def settings_count(self) -> int:
        return len(self.settings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "created": self.created,
            "package": self.package,
            "device": self.device,
            "android": self.android,
            "settings": self.settings,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
        settings = data.get("settings") or {}
        if not isinstance(settings, dict):
            raise ValueError("Profile 'settings' must be an object/dict")
        return cls(
            name=str(data.get("name", "")),
            created=str(data.get("created") or datetime.now().isoformat()),
            package=str(data.get("package", "")),
            device=str(data.get("device", "")),
            android=str(data.get("android", "")),
            settings={str(k): str(v) for k, v in settings.items()},
        )
