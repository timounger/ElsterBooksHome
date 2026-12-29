"""!
********************************************************************************
@file   tools_downloader.py
@brief  Background worker for downloading ElsterBooksTools from GitHub.
********************************************************************************
"""

import hashlib
import os
import logging
import shutil
import time
import zipfile
import zlib
import requests

from PyQt6.QtCore import QThread, pyqtSignal

from Source.Util.app_data import TOOLS_FOLDER
from Source.Model.data_handler import get_file_error_text
from Source.Model.update_service import get_progress_text, get_release_asset_sha256

log = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT = 5  # timeout for tool download
CANCEL_TIMEOUT = 10000  # time in ms to wait for a canceled download
MOVE_ATTEMPTS = 5  # a virus scanner can lock new files for a short time
MOVE_RETRY_DELAY = 1  # in seconds
UNKNOWN_PERCENT = -1
TEMP_FOLDER = f"{TOOLS_FOLDER}_download"  # contains the incomplete download
TOOLS_REPO = "timounger/ElsterBooksTools"
TOOLS_RELEASE = "latest"  # name of the release tag
TOOLS_ZIP_FILE = "Tools.zip"
TOOLS_DOWNLOAD_LINK = f"https://github.com/{TOOLS_REPO}/releases/download/{TOOLS_RELEASE}/{TOOLS_ZIP_FILE}"
TOOLS_API_URL = f"https://api.github.com/repos/{TOOLS_REPO}/releases/tags/{TOOLS_RELEASE}"


class ChecksumError(Exception):
    """!
    @brief The downloaded file can not be trusted.
    """


class DownloadCanceledError(Exception):
    """!
    @brief The download has been canceled by the user or because the application is closed.
    """


class ToolsDownloader(QThread):
    """!
    @brief Background QThread worker that downloads and extracts ElsterBooksTools from GitHub.
    """
    progress_signal = pyqtSignal(str, int)  # current step and its progress in percent, UNKNOWN_PERCENT if it is not known
    finish_signal = pyqtSignal(str, bool)  # result text and True if the tools have not been installed because of an error

    def __init__(self) -> None:  # pylint: disable=useless-parent-delegation
        super().__init__()

    def download_tools(self) -> tuple[str, bool]:
        """!
        @brief Download the tools ZIP from GitHub and extract it to a temporary folder, which is renamed to the tools folder at the end.
               So there is never an incomplete tools folder, even if the application is terminated, and the download can be repeated.
        @return Result text and True if the tools have not been installed because of an error.
        """
        is_error = True
        if os.path.isdir(TOOLS_FOLDER):
            status = f"Ordner '{TOOLS_FOLDER}' existiert bereits. Zum erneuten Herunterladen bitte zuerst löschen."
        else:
            zip_file = os.path.join(TEMP_FOLDER, TOOLS_ZIP_FILE)
            try:
                shutil.rmtree(TEMP_FOLDER, ignore_errors=True)  # can remain if the application has been terminated
                os.makedirs(TEMP_FOLDER, exist_ok=True)
                self.download_zip(zip_file)
                self.extract_zip(zip_file, TEMP_FOLDER)
                self.move_tools()
                status = "Erfolgreich heruntergeladen"
                is_error = False
            except DownloadCanceledError:
                status = "Herunterladen der Tools abgebrochen"
                is_error = False
            except requests.exceptions.RequestException as e:
                log.warning("Download of the tools failed: %s", e)
                status = "Download nicht möglich. Bitte Internetverbindung prüfen oder später erneut versuchen."
            except OSError as e:
                status = f"Fehler beim Speichern der Tools: {get_file_error_text(e)}"
            except ChecksumError as e:
                status = f"Tools nicht installiert: {e}"
            except (zipfile.BadZipFile, zlib.error, EOFError) as e:
                status = f"Fehler beim Entpacken der ZIP-Datei: {e}"
            shutil.rmtree(TEMP_FOLDER, ignore_errors=True)
            if os.path.isdir(TEMP_FOLDER):
                log.warning("Temporary folder not deleted: %s", TEMP_FOLDER)
        return status, is_error

    def cancel(self) -> None:
        """!
        @brief Cancel a running download and wait until the incomplete files are removed.
        """
        self.requestInterruption()
        self.wait(CANCEL_TIMEOUT)

    def raise_if_canceled(self) -> None:
        """!
        @brief Raise a DownloadCanceledError if the download shall be canceled.
        """
        if self.isInterruptionRequested():
            raise DownloadCanceledError

    def move_tools(self) -> None:
        """!
        @brief Rename the completely extracted folder to the tools folder.
        """
        for attempt in range(1, MOVE_ATTEMPTS + 1):
            self.raise_if_canceled()
            try:
                os.rename(os.path.join(TEMP_FOLDER, os.path.basename(TOOLS_FOLDER)), TOOLS_FOLDER)
                break
            except PermissionError:
                if attempt == MOVE_ATTEMPTS:
                    raise
                time.sleep(MOVE_RETRY_DELAY)

    def download_zip(self, zip_file: str) -> None:
        """!
        @brief Download the tools ZIP and verify its checksum. A ChecksumError is raised if it is not valid or not available.
        @param zip_file : path to save the ZIP file.
        """
        self.progress_signal.emit("Download wird vorbereitet…", UNKNOWN_PERCENT)
        expected_digest = get_release_asset_sha256(TOOLS_ZIP_FILE, TOOLS_RELEASE, TOOLS_API_URL)
        if expected_digest is None:
            raise ChecksumError("Prüfsumme nicht abrufbar. Bitte Internetverbindung prüfen oder später erneut versuchen.")
        response = requests.get(TOOLS_DOWNLOAD_LINK, stream=True, timeout=DOWNLOAD_TIMEOUT)
        response.raise_for_status()
        log.info("Download %s", TOOLS_DOWNLOAD_LINK)
        total_length = int(response.headers.get("content-length", 0))
        downloaded = 0
        last_text = ""
        digest = hashlib.sha256()
        with open(zip_file, mode="wb") as file:
            for chunk in response.iter_content(chunk_size=8192):
                self.raise_if_canceled()
                file.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                text = get_progress_text(downloaded, total_length)
                if text != last_text:
                    self.progress_signal.emit(f"Tools werden heruntergeladen: {text}", downloaded * 100 // total_length if (total_length > 0) else UNKNOWN_PERCENT)
                    last_text = text
        if digest.hexdigest() != expected_digest:
            log.error("Checksum mismatch; expected: %s; downloaded: %s", expected_digest, digest.hexdigest())
            raise ChecksumError("Die Prüfsumme der heruntergeladenen Datei ist ungültig.")

    def extract_zip(self, zip_file: str, dest_dir: str) -> None:
        """!
        @brief Extract the tools ZIP with path traversal protection.
        @param zip_file : path of the ZIP file.
        @param dest_dir : folder to extract to.
        """
        abs_dest = os.path.abspath(dest_dir)
        with zipfile.ZipFile(zip_file, "r") as zip_ref:
            members = zip_ref.infolist()
            for member in members:
                if not os.path.abspath(os.path.join(abs_dest, member.filename)).startswith(abs_dest + os.sep):
                    raise zipfile.BadZipFile(f"unsicherer Pfad {member.filename}")
            total_size = max(1, sum(member.file_size for member in members))
            extracted_size = 0
            last_percent = UNKNOWN_PERCENT
            for member in members:
                self.raise_if_canceled()
                percent = extracted_size * 100 // total_size
                if percent != last_percent:
                    self.progress_signal.emit(f"Tools werden entpackt: {percent} %", percent)
                    last_percent = percent
                zip_ref.extract(member, dest_dir)
                extracted_size += member.file_size

    def run(self) -> None:
        """!
        @brief Execute the tools download in a separate thread and emit finish_signal with the result.
        """
        status, is_error = self.download_tools()
        self.finish_signal.emit(status, is_error)
