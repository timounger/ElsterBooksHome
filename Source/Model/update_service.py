"""!
********************************************************************************
@file   update_service.py
@brief  Check for newer tool version.
********************************************************************************
"""

import json
import logging
from typing import Any
import requests
from packaging.version import Version, InvalidVersion

from Source.version import __version__, GITHUB_OWNER, GITHUB_REPO

log = logging.getLogger(__name__)

REQUEST_TIMEOUT = 5
UPDATE_API_URL = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
SHA256_DIGEST_PREFIX = "sha256:"
BYTES_PER_MB = 1024 * 1024


def get_progress_text(downloaded: int, total: int) -> str:
    """!
    @brief Get the progress of a download as text.
    @param downloaded : number of downloaded bytes.
    @param total : size of the file in bytes, 0 if it is unknown.
    @return progress, e.g. "12,5 von 50,0 MB (25,0 %)".
    """
    mb_done = downloaded / BYTES_PER_MB
    if total > 0:
        text = f"{mb_done:.1f} von {total / BYTES_PER_MB:.1f} MB ({downloaded / total * 100:.1f} %)"
    else:
        text = f"{mb_done:.1f} MB heruntergeladen"
    return text.replace(".", ",")


def is_newer_version(current_version: str, latest_version: str) -> bool:
    """!
    @brief Check if the latest version is newer than the current version. See https://peps.python.org/pep-0440/
    @param current_version : current version string.
    @param latest_version : latest version string.
    @return True if latest version is newer, False otherwise.
    """
    try:
        return Version(latest_version) > Version(current_version)
    except InvalidVersion:
        log.warning("Version not valid; current: %s; latest: %s", current_version, latest_version)
        return False


def fetch_latest_release(api_url: str = UPDATE_API_URL) -> dict[str, Any] | None:
    """!
    @brief Fetch the metadata of the latest release from the GitHub API.
    @param api_url : address of the release in the GitHub API.
    @return Parsed release metadata or None on failure.
    """
    release_info = None
    try:
        response = requests.get(api_url, timeout=REQUEST_TIMEOUT)
    except requests.Timeout:
        log.debug("Update check timed out")
    except requests.RequestException as e:
        log.debug("Update check request failed: %s", e)
    except Exception as e:
        log.debug("Update check failed: %s", e)
    else:
        if response.status_code == 200:
            try:
                release_info = response.json()
            except json.JSONDecodeError:
                log.debug("Update check response is no valid JSON")
    return release_info


def get_latest_tool_version() -> str | None:
    """!
    @brief Get the newest tool version from the GitHub API.
    @return Latest version string or None on failure.
    """
    latest_version = None
    release_info = fetch_latest_release()
    if release_info is not None:
        tag_name = release_info.get("tag_name", "")
        try:
            Version(tag_name)  # validate
        except InvalidVersion:
            log.debug("Release tag %s is no valid version", tag_name)
        else:
            latest_version = tag_name
    return latest_version


def get_release_asset_sha256(asset_name: str, version: str, api_url: str = UPDATE_API_URL) -> str | None:
    """!
    @brief Get the SHA-256 digest that GitHub published for an asset of the latest release.
    @param asset_name : file name of the release asset.
    @param version : expected release tag; the digest is only returned for a matching release.
    @param api_url : address of the release in the GitHub API.
    @return Lowercase hex digest or None if no digest is available for this asset.
    """
    release_info = fetch_latest_release(api_url)
    if release_info is None:
        return None
    tag_name = release_info.get("tag_name", "")
    if tag_name != version:
        log.warning("Latest release is %s but %s was requested; no digest available", tag_name, version)
        return None
    for asset in release_info.get("assets", []):
        if asset.get("name") == asset_name:
            digest = asset.get("digest") or ""
            if digest.startswith(SHA256_DIGEST_PREFIX):
                return digest.removeprefix(SHA256_DIGEST_PREFIX).lower()
            log.warning("No SHA-256 digest published for asset %s", asset_name)
            break
    return None


def get_newer_version() -> str | None:
    """!
    @brief Get the latest version if it is newer than the running one.
    @return Latest version string if update available, empty string if up-to-date, None on failure.
    """
    latest_version = get_latest_tool_version()
    if latest_version is None:
        return None
    if is_newer_version(__version__, latest_version):
        return latest_version
    return ""
