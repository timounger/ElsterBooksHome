"""!
********************************************************************************
@file   version.py
@brief  Version, build configuration, and feature flags.
********************************************************************************
"""

import sys
from importlib import metadata

# Project-specific constants
APP_NAME = "ElsterBooks"  # lookup key for importlib.metadata
GITHUB_OWNER = "timounger"
GITHUB_REPO = "ElsterBooksHome"
HOMEPAGE_URL = f"https://{GITHUB_OWNER}.github.io/{GITHUB_REPO}"
REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
REPO_ISSUE_URL = f"{REPO_URL}/issues"

# Standard package metadata
_META = metadata.metadata(APP_NAME)
APP_DESCRIPTION = _META["Summary"]
__author__ = _META["Author"]
__license__ = _META["License"]
__version__ = _META["Version"]
__copyright__ = f"Copyright © 2023-2026 {__author__}"

# Version
_VERSION_PARTS = __version__.split(".")
VERSION_MAJOR = int(_VERSION_PARTS[0])  # Major changes, breaks API compatibility (e.g. incompatible changes)
VERSION_MINOR = int(_VERSION_PARTS[1])  # Minor changes, API compatible (e.g. new feature)
VERSION_PATCH = int(_VERSION_PARTS[2])  # Bug fixes
VERSION_BUILD = int(_VERSION_PARTS[3]) if len(_VERSION_PARTS) > 3 else 0  # Build number (0 = release, >0 = pre-release)

# Build configuration
if VERSION_BUILD == 0:
    BUILD_PRERELEASE = False
    __version__ = f"{VERSION_MAJOR}.{VERSION_MINOR}.{VERSION_PATCH}"
else:
    BUILD_PRERELEASE = True
    __version__ = f"{VERSION_MAJOR}.{VERSION_MINOR}.{VERSION_PATCH}.{VERSION_BUILD}"

BUILD_NUITKA = False  # True: Nuitka; False: PyInstaller

BUILD_NAME: str | None = None  # Name of current build depending on feature flags


def is_running_as_exe() -> bool:
    """!
    @brief Check if we are currently running as an executable or directly in Python.
    @return [True|False] running as an EXE
    """
    if BUILD_NUITKA:
        # Nuitka sets __compiled__ in globals when running as compiled executable
        return "__compiled__" in globals()
    else:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        return hasattr(sys, "_MEIPASS")


# Git version
GIT_SHORT_SHA: str | None = None  # Git commit SHA (available only in EXE build)

if is_running_as_exe():
    try:
        from Source.Util.git_version import GIT_SHORT_SHA  # type: ignore[assignment,no-redef,import-not-found,unused-ignore]  # pylint: disable=unused-import
    except ImportError:
        GIT_SHORT_SHA = None
