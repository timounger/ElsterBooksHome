"""!
********************************************************************************
@file   update_downloader.py
@brief  Background worker for downloading and installing application updates.
********************************************************************************
"""

import hashlib
import logging
import os
import sys
import requests

from PyQt6.QtCore import QThread, pyqtSignal

from Source.version import APP_NAME, GITHUB_OWNER, GITHUB_REPO
from Source.version import is_running_as_exe
from Source.Util.app_data import open_subprocess
from Source.Model.data_handler import delete_file
from Source.Model.update_service import get_progress_text, get_release_asset_sha256

log = logging.getLogger(__name__)

CONNECT_TIMEOUT = 5  # timeout to establish the connection
READ_TIMEOUT = 60  # timeout between two received chunks
DOWNLOAD_TIMEOUT = (CONNECT_TIMEOUT, READ_TIMEOUT)  # timeout for update download
CHUNK_SIZE = 8192  # size of a single downloaded block
RESTART_DELAY = 2  # delay in seconds the updater script waits for the running application to terminate

APP_EXE_FILE = f"{APP_NAME}.exe"
NEW_VERSION_FILE = f"_temp_new_{APP_NAME}.exe"
OLD_VERSION_FILE = f"_temp_old_{APP_NAME}.exe"
UPDATER_SCRIPT = "_temp_updater.bat"
FAILED_MARKER_FILE = f"_temp_failed_{APP_NAME}.txt"

# Environment variables the PyInstaller onefile bootloader passes to its child process. They must be cleared before the
# updated executable is started, otherwise its bootloader assumes it is that child and looks for the Python DLL in the
# already removed extraction directory of the previous instance.
BOOTLOADER_ENV_VARS = ["_PYI_APPLICATION_HOME_DIR", "_PYI_ARCHIVE_FILE", "_PYI_PARENT_PROCESS_LEVEL"]


def get_update_dir() -> str:
    """!
    @brief Get the directory holding the running executable and all temporary update files.
    @return absolute directory path; the current working directory if not running as an executable.
    """
    if is_running_as_exe():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(".")


UPDATE_DIR = get_update_dir()
NEW_VERSION_PATH = os.path.join(UPDATE_DIR, NEW_VERSION_FILE)
OLD_VERSION_PATH = os.path.join(UPDATE_DIR, OLD_VERSION_FILE)
UPDATER_SCRIPT_PATH = os.path.join(UPDATE_DIR, UPDATER_SCRIPT)
FAILED_MARKER_PATH = os.path.join(UPDATE_DIR, FAILED_MARKER_FILE)


def delete_temp_update_files() -> None:
    """!
    @brief Delete temporary update files created during the update process.
    """
    delete_file(NEW_VERSION_PATH)
    delete_file(OLD_VERSION_PATH)
    delete_file(UPDATER_SCRIPT_PATH)


def report_failed_update() -> bool:
    """!
    @brief Log an update that the updater script could not install and remove its marker file.
    @details The updater script runs detached after the application has terminated, so a failure can only be reported
             back through a marker file that the next application start evaluates.
    @return True if the last update has not been installed.
    """
    if not os.path.isfile(FAILED_MARKER_PATH):
        return False
    try:
        with open(FAILED_MARKER_PATH, mode="r", encoding="utf-8") as file:
            reason = file.read().strip()
    except OSError as e:
        reason = f"Grund nicht lesbar: {e}"
    log.error("Previous update was not installed; %s", reason)
    delete_file(FAILED_MARKER_PATH)
    return True


def install_update_and_restart() -> bool:
    """!
    @brief Generate and launch a batch script that installs the downloaded update and restarts the application.
    @details The script runs after the application has terminated, because Windows keeps the running executable locked
             and the single instance lock prevents the updated executable from starting too early. It rolls back to the
             previous executable if the replacement fails and reports that through a marker file.
    @return True if the caller may terminate the application, False if there is no update to install.
    """
    if not os.path.isfile(NEW_VERSION_PATH):
        log.error("Update file %s does not exist", NEW_VERSION_PATH)
        return False

    rollback = f'move /y "{OLD_VERSION_FILE}" "{APP_EXE_FILE}" >nul 2>&1'
    report = f'echo Das Update konnte nicht installiert werden.>"{FAILED_MARKER_FILE}"'
    batch_commands = [
        "@echo off",
        'cd /d "%~dp0"',
        f"ping -n {RESTART_DELAY + 1} 127.0.0.1 >nul",  # wait; "timeout" needs a stdin which a windowed build does not have
        f'del "{OLD_VERSION_FILE}" >nul 2>&1',
        f'move /y "{APP_EXE_FILE}" "{OLD_VERSION_FILE}" >nul 2>&1',
        f'move /y "{NEW_VERSION_FILE}" "{APP_EXE_FILE}" >nul 2>&1 || ({rollback} & {report})',
        f'del "{OLD_VERSION_FILE}" >nul 2>&1',
        *[f'set "{name}="' for name in BOOTLOADER_ENV_VARS],
        f'start "" "{APP_EXE_FILE}"',  # restart in every case, so a failed update does not leave the user without the application
        '(goto) 2>nul & del "%~f0"'  # let the script delete itself
    ]

    with open(UPDATER_SCRIPT_PATH, mode="w", encoding="utf-8") as file:
        file.write("\n".join(batch_commands))

    open_subprocess(["cmd.exe", "/c", f".\\{UPDATER_SCRIPT}"], working_dir=UPDATE_DIR)  # cmd can not handle an absolute path with characters like "&"
    return True


class UpdateDownloader(QThread):
    """!
    @brief Background QThread worker that downloads application updates from GitHub with progress reporting.
    """
    status_signal = pyqtSignal(str)
    error_signal = pyqtSignal(str)
    finish_signal = pyqtSignal(bool)

    def __init__(self) -> None:  # pylint: disable=useless-parent-delegation
        super().__init__()
        self.latest_version: str | None = None

    def write_download(self, response: requests.Response) -> str | None:
        """!
        @brief Stream the response body into the temporary update file and emit progress signals.
        @param response : open streaming response of the update download.
        @return SHA-256 hex digest of the written file, or None if the download was interrupted.
        """
        # Total length from header (if available)
        total_length = int(response.headers.get("content-length", 0))

        digest = hashlib.sha256()
        downloaded = 0
        last_status_text = ""
        with open(NEW_VERSION_PATH, mode="wb") as f:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if self.isInterruptionRequested():
                    log.info("Update download interrupted")
                    return None
                f.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                status_text = get_progress_text(downloaded, total_length)
                if status_text != last_status_text:
                    self.status_signal.emit(status_text)
                    last_status_text = status_text
        return digest.hexdigest()

    def download_update(self) -> bool:
        """!
        @brief Download the latest update, verify its checksum and save it as temporary update file.
               An update without a published checksum is rejected before the download.
        @return True if a verified update file is ready to be installed, False otherwise.
        """
        if not self.latest_version:
            log.error("No update version set")
            return False

        url = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/download/{self.latest_version}/{APP_EXE_FILE}"
        expected_digest = get_release_asset_sha256(APP_EXE_FILE, self.latest_version)
        if expected_digest is None:
            log.error("Update %s rejected; no checksum available", self.latest_version)
            self.error_signal.emit("Update abgebrochen: Prüfsumme nicht abrufbar.\nBitte später erneut versuchen.")
            return False

        error_text = ""  # error message to show; stays empty if the user interrupted the download
        # download update
        try:
            response = requests.get(url, stream=True, timeout=DOWNLOAD_TIMEOUT)
            response.raise_for_status()

            downloaded_digest = self.write_download(response)
        except requests.exceptions.RequestException as e:
            log.error(e)
            error_text = "Update fehlgeschlagen: Download nicht möglich"
        except OSError as e:
            log.error("Writing update file failed: %s", e)
            error_text = "Update fehlgeschlagen: Datei nicht schreibbar"
        else:
            if downloaded_digest is None:
                pass  # download was interrupted; the dialog is closing anyway
            elif downloaded_digest != expected_digest:
                log.error("Checksum mismatch; expected: %s; downloaded: %s", expected_digest, downloaded_digest)
                error_text = "Update fehlgeschlagen: ungültige Prüfsumme"
            else:
                return True

        if error_text:
            self.error_signal.emit(error_text)
        delete_file(NEW_VERSION_PATH)  # remove the incomplete or untrusted download
        return False

    def run(self) -> None:
        """!
        @brief Execute the update download in a separate thread and emit finish signal when done.
        """
        is_successful = self.download_update()
        self.finish_signal.emit(is_successful)
