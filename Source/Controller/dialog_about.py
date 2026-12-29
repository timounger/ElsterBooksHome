"""!
********************************************************************************
@file   dialog_about.py
@brief  Provides the “About” dialog and license view
********************************************************************************
"""

import sys
import logging
import threading
from typing import TYPE_CHECKING, Any
import markdown

from PyQt6.QtGui import QIcon, QPixmap, QPainter, QTransform, QCloseEvent
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTextEdit
from PyQt6.QtCore import Qt, QTimer, QRectF, pyqtSignal
from PyQt6.QtSvg import QSvgRenderer

from Source.version import APP_NAME, APP_DESCRIPTION, __version__, HOMEPAGE_URL, __copyright__, __license__, GIT_SHORT_SHA, BUILD_NAME
from Source.Util.app_data import ICON_APP, ICON_UPDATE_LIGHT, ICON_UPDATE_DARK, ICON_TICK_GREEN, ICON_CROSS_RED, thread_dialog, \
    ICON_LICENSE_LIGHT, ICON_LICENSE_DARK, LICENSE_FILE
from Source.Views.dialogs.dialog_about_ui import Ui_AboutDialog
from Source.Model.update_service import get_newer_version
from Source.Worker.update_downloader import UpdateDownloader, install_update_and_restart
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

INTERRUPT_TIMEOUT = 5000  # time in ms to wait for the update download thread to stop


class LicenseDialog(QDialog):
    """!
    @brief Dialog to display the application license text.
    @param ui : main window
    """

    def __init__(self, ui: "MainWindow", *args: Any, **kwargs: Any) -> None:
        super().__init__(parent=ui, *args, **kwargs)  # type: ignore
        self.resize(600, 400)
        self.setWindowTitle("Lizenz")
        layout = QVBoxLayout(self)
        text_edit = QTextEdit(self)
        text_edit.setReadOnly(True)
        with open(LICENSE_FILE, mode="r", encoding="utf-8") as f:
            text = f.read()
            text_edit.setHtml(markdown.markdown(text))
        layout.addWidget(text_edit)
        thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Display the license dialog modally.
        """
        self.exec()


class AboutDialog(QDialog, Ui_AboutDialog):
    """!
    @brief Dialog showing application information and update status.
    @param ui : main window
    @param auto_update : If True, the download starts automatically as soon as a newer version has been found.
    """

    version_checked_signal = pyqtSignal(object)  # newer version, empty if up to date, None if the check failed

    def __init__(self, ui: "MainWindow", auto_update: bool = False, *args: Any, **kwargs: Any) -> None:  # pylint: disable=keyword-arg-before-vararg
        super().__init__(parent=ui, *args, **kwargs)  # type: ignore
        self.setupUi(self)
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setWindowFlag(Qt.WindowType.WindowMinMaxButtonsHint, False)
        self.ui = ui
        self.auto_update = auto_update

        self.is_download_finished = False
        self.update_error = ""  # reason why the last download failed
        self.angle = 0
        self.timer = QTimer(self.lbl_update_icon)
        self.timer.timeout.connect(self.rotate)
        self.rotation_pixmap: QPixmap | None = None

        self.update_downloader = UpdateDownloader()
        self.update_downloader.status_signal.connect(self.download_update_status)
        self.update_downloader.error_signal.connect(self.download_update_error)
        self.update_downloader.finish_signal.connect(self.download_update_finish)

        thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Initialize and display the About dialog modally.
        """
        log.debug("Starting About dialog")

        self.ui.model.theme_manager.apply_dialog_theme(self)

        self.lbl_productName.setText(APP_NAME)
        self.lbl_productDescription.setText(APP_DESCRIPTION)

        if not BUILD_NAME:
            self.btn_update.clicked.connect(self.update_btn_clicked)
            self.btn_update.hide()
            self.lbl_update_icon.hide()
            self.lbl_update_status.setText("Suche nach Updates…")
            self.version_checked_signal.connect(self.show_version_status)
            # daemon thread: a slow connection must not block the application
            threading.Thread(target=lambda: self.version_checked_signal.emit(get_newer_version()), daemon=True).start()
        else:
            self.btn_update.hide()
            self.lbl_update_icon.hide()
            self.lbl_update_status.hide()

        # Version info text
        version_info = f"Version: {__version__}"
        license_text = __license__
        home_link = f"Home: <a href=\"{HOMEPAGE_URL}\">{HOMEPAGE_URL}</a>"
        if GIT_SHORT_SHA is not None:
            version_info += f"\nGit SHA: {GIT_SHORT_SHA}"
        if BUILD_NAME:
            version_info += f"\nBuild: {BUILD_NAME}"
        self.lbl_version.setText(version_info)
        self.lbl_copyright.setText(__copyright__)
        self.lbl_license.setText(license_text)
        self.btn_license.setIcon(QIcon(ICON_LICENSE_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_LICENSE_DARK))
        self.btn_license.clicked.connect(lambda: LicenseDialog(self.ui))
        self.lbl_home.setText(home_link)
        self.lbl_home.setOpenExternalLinks(True)
        self.lbl_logo.setPixmap(QPixmap(ICON_APP))
        self.setWindowTitle(f"Über {APP_NAME}")
        self.setWindowIcon(QIcon(ICON_APP))

        self.exec()

    def show_version_status(self, newer_tool_version: str | None) -> None:
        """!
        @brief Show the result of the update check and start the update if desired.
        @param newer_tool_version : newer version, empty if the application is up to date, None if the check failed.
        """
        if not self.isVisible():  # closed in the meantime
            return
        if newer_tool_version:
            self.update_downloader.latest_version = newer_tool_version
            self.lbl_update_status.hide()
            self.btn_update.setText(f"Update auf Version {newer_tool_version} durchführen")
            self.btn_update.show()
            if self.auto_update:
                self.update_btn_clicked()
        else:
            is_checked = newer_tool_version is not None
            self.lbl_update_status.setText(f"{APP_NAME} ist aktuell" if is_checked else "Die Versionsaktualität konnte nicht überprüft werden.")
            self.lbl_update_icon.setPixmap(QPixmap(ICON_TICK_GREEN if is_checked else ICON_CROSS_RED))
            self.lbl_update_icon.show()

    def update_btn_clicked(self) -> None:
        """!
        @brief Start the update download or trigger the updater script if download is complete.
        """
        if not self.is_download_finished:
            if self.timer.isActive():
                self.timer.stop()
            # buttons
            self.btn_update.hide()
            # icon
            container_size = 48  # slightly larger than your icon, space for rotation
            icon_size = 32  # Original size of the SVG
            is_light_theme = self.ui.model.theme_manager.is_light_theme()
            renderer = QSvgRenderer(ICON_UPDATE_LIGHT if is_light_theme else ICON_UPDATE_DARK)
            pixmap = QPixmap(container_size, container_size)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            offset = (container_size - icon_size) / 2
            renderer.render(painter, QRectF(offset, offset, icon_size, icon_size))  # Draw SVG centered
            painter.end()
            self.lbl_update_icon.show()
            self.lbl_update_icon.setPixmap(pixmap)
            self.lbl_update_icon.setFixedSize(container_size, container_size)
            self.lbl_update_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.rotation_pixmap = pixmap
            # label
            self.update_error = ""
            self.lbl_update_status.show()
            lbl_text = "Update wird heruntergeladen"
            self.lbl_update_status.setText(lbl_text)

            self.start_label_rotation()
            self.update_downloader.start()
        elif install_update_and_restart():
            sys.exit()
        else:
            self.is_download_finished = False
            self.btn_update.setText("Update wiederholen")
            self.lbl_update_status.show()
            self.lbl_update_status.setText("Update kann nicht installiert werden")

    def rotate(self) -> None:
        """!
        @brief Rotate the update icon while the download is running.
        """
        assert self.rotation_pixmap is not None
        size = self.rotation_pixmap.width()
        rotated_pixmap = QPixmap(size, size)
        rotated_pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(rotated_pixmap)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        transform = QTransform()
        transform.translate(size / 2, size / 2)
        transform.rotate(self.angle)
        transform.translate(-size / 2, -size / 2)

        painter.setTransform(transform)
        painter.drawPixmap(0, 0, self.rotation_pixmap)
        painter.end()

        step_deg = 5  # rotation degree per call
        self.lbl_update_icon.setPixmap(rotated_pixmap)
        self.angle = (self.angle + step_deg) % 360

    def start_label_rotation(self) -> None:
        """!
        @brief Start the animation timer for the rotating icon.
        """
        speed_ms = 25
        self.timer.start(speed_ms)

    def download_update_status(self, text: str) -> None:
        """!
        @brief Update the status text during the download process.
        @param text : Status message of the update process.
        """
        self.lbl_update_status.setText(f"Update wird heruntergeladen - {text}")

    def download_update_error(self, text: str) -> None:
        """!
        @brief Store why the update failed. It is shown when the download is finished.
        @param text : error text.
        """
        self.update_error = text

    def download_update_finish(self, is_successful: bool) -> None:
        """!
        @brief Handle completion of the update download.
        @param is_successful : True if the download was successful.
        """
        if self.timer.isActive():
            self.timer.stop()
        if is_successful:
            # buttons
            self.btn_update.show()
            self.btn_update.setText(f"Zum Abschließen des Updates hier klicken.\n{APP_NAME} wird anschließend neu gestartet.")
            # icon
            self.lbl_update_icon.hide()
            # label
            self.lbl_update_status.hide()
            self.is_download_finished = True
        else:
            # buttons
            self.btn_update.show()
            self.btn_update.setText("Update wiederholen")
            # icon
            self.lbl_update_icon.show()
            self.lbl_update_icon.setPixmap(QPixmap(ICON_CROSS_RED))
            # label
            self.lbl_update_status.show()
            self.lbl_update_status.setText(self.update_error or "Update fehlgeschlagen")

    def reject(self) -> None:
        """!
        @brief Close the dialog by the escape key the same way as by the close button, otherwise the download would continue.
        """
        self.close()

    def closeEvent(self, event: QCloseEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Handle dialog close event.
        @param event : Close event.
        """
        self.update_downloader.requestInterruption()
        self.update_downloader.wait(INTERRUPT_TIMEOUT)
        if event is not None:
            event.accept()
