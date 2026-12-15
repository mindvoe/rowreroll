"""XPL Profile Manager - A tool for managing XPrivacyLua spoofing profiles."""

from .config import (
    APP_NAME,
    DB_DIR_ANDROID,
    DB_FILENAME,
    DB_GLOB_ANDROID,
    PACKAGE_NAME,
    PROFILES_DIR,
    VERSION,
    XPL_PACKAGE,
)

__version__ = VERSION
__app_name__ = APP_NAME
__package_name__ = PACKAGE_NAME

__all__ = [
    "PACKAGE_NAME",
    "XPL_PACKAGE",
    "DB_FILENAME",
    "DB_DIR_ANDROID",
    "DB_GLOB_ANDROID",
    "PROFILES_DIR",
    "VERSION",
    "APP_NAME",
]
