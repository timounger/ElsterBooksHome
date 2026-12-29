"""!
********************************************************************************
@file   dialog_tools_download.py
@brief  Dialog that shows the progress of the tools download.
********************************************************************************
"""

import logging
from typing import TYPE_CHECKING

from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QDialog, QLabel, QProgressBar, QPushButton, QVBoxLayout
from PyQt6.QtCore import Qt

from Source.Worker.tools_downloader import ToolsDownloader

if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

DIALOG_WIDTH = 450


class ToolsDownloadDialog(QDialog):
    """!
    @brief Dialog with the progress of the tools download. It is not modal, so that the application can be used during the download.
           The download is canceled if the dialog is closed.
    @param ui : main window
    @param tools_downloader : worker that downloads the tools
    """

    def __init__(self, ui: "MainWindow", tools_downloader: ToolsDownloader) -> None:
        super().__init__(ui)
        self.tools_downloader = tools_downloader
        self.setWindowTitle("Tools herunterladen")
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setFixedWidth(DIALOG_WIDTH)
        ui.model.theme_manager.apply_dialog_theme(self)

        self.lbl_status = QLabel("Download wird vorbereitet…")
        self.lbl_status.setWordWrap(True)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)  # moving bar until the progress is known
        self.btn_close = QPushButton("Abbrechen")
        self.btn_close.setAutoDefault(False)  # the download shall not be canceled by the enter key
        self.btn_close.clicked.connect(self.close)

        layout = QVBoxLayout(self)
        layout.addWidget(self.lbl_status)
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self.tools_downloader.progress_signal.connect(self.show_progress)

    def show_progress(self, text: str, percent: int) -> None:
        """!
        @brief Show the progress of the download.
        @param text : current step.
        @param percent : progress of the current step in percent, negative if it is unknown.
        """
        self.lbl_status.setText(text)
        if percent < 0:
            self.progress_bar.setRange(0, 0)
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(percent)

    def show_error(self, text: str) -> None:
        """!
        @brief Show why the tools have not been installed. The dialog stays open until the user closes it.
        @param text : error text.
        """
        self.progress_bar.hide()
        self.lbl_status.setStyleSheet("color: red;")
        self.lbl_status.setText(text)
        self.btn_close.setText("Schließen")
        self.adjustSize()

    def reject(self) -> None:
        """!
        @brief Close the dialog by the escape key the same way as by the close button, otherwise the download would continue.
        """
        self.close()

    def closeEvent(self, event: QCloseEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Cancel a running download. The incomplete files are removed in the background.
        @param event : Close event.
        """
        self.tools_downloader.progress_signal.disconnect(self.show_progress)
        self.tools_downloader.requestInterruption()  # without effect if the download is finished
        if event is not None:
            event.accept()
