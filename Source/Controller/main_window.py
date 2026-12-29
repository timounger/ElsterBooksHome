"""!
********************************************************************************
@file   main_window.py
@brief  Controller for the main application window.
********************************************************************************
"""

import logging
import threading
from typing import Any
import webbrowser

from PyQt6.QtGui import QIcon, QCloseEvent
from PyQt6.QtWidgets import QMainWindow, QMessageBox
from PyQt6.QtCore import QTimer, pyqtSignal

from Source.version import APP_NAME, REPO_ISSUE_URL
from Source.version import BUILD_NAME
from Source.Util.app_data import write_window_state, ETab, create_action_group, \
    ICON_HELP_LIGHT, ICON_HELP_DARK, ETheme, read_last_tab, write_last_tab, \
    read_dismissed_version, write_dismissed_version
from Source.Util.app_err_handler import UncaughtExceptionHook
from Source.Util.app_log import LogConfig
from Source.Views.mainwindow_ui import Ui_MainWindow
from Source.Controller.tab_dashboard import TabDashboard
from Source.Controller.tab_contacts import TabContacts
from Source.Controller.tab_income import TabIncome
from Source.Controller.tab_expenditure import TabExpenditure
from Source.Controller.tab_document import TabDocument
from Source.Controller.tab_export import TabExport
from Source.Controller.tab_settings import TabSettings
from Source.Controller.dialog_help import create_help_dialog
from Source.Controller.dialog_about import AboutDialog
from Source.Controller.dialog_commit import CommitDialog
from Source.Controller.dialog_receipt import ReceiptDialog
from Source.Model.model import Model
from Source.Model.data_handler import check_git_changes, commit_all_changes, GitStatusError
from Source.Model.data_handler import open_file
from Source.Model.update_service import get_newer_version, is_newer_version
from Source.Worker.update_downloader import delete_temp_update_files, report_failed_update

log = logging.getLogger(__name__)

STATUS_TEXT_TIME = 3000
STATUS_HIGHLIGHT_TEXT_TIME = 5000
STATUS_WARNING_TEXT_TIME = 15000
UPDATE_FAILED_TEXT = "Das letzte Update konnte nicht installiert werden."

DEFAULT_COLOR = "transparent"
WARNING_COLOR = "orange"
WARNING_COLOR_DARK = "darkorange"
HIGHLIGHT_COLOR = "red"
LOCKED_COLOR = "grey"


class MainWindow(QMainWindow, Ui_MainWindow):
    """!
    @brief The view-controller for main window.
           Provides general methods that may be called by any other controller.
    @param qt_exception_hook : global exception hook for crash handling.
    @param log_config : log configuration of the application.
    """
    update_checked_signal = pyqtSignal(str)

    def __init__(self, qt_exception_hook: UncaughtExceptionHook, log_config: LogConfig, *args: Any, **kwargs: Any) -> None:  # pylint: disable=keyword-arg-before-vararg
        log.debug("Initializing Main Window")
        super().__init__(*args, **kwargs)
        self.qt_exception_hook = qt_exception_hook
        self.is_gui_locked = False
        self.is_init_phase = True
        self.is_warning_active = False
        self.update_banner_prefix = ""  # set if the last update failed
        self.data_warning = ""  # warning to show as soon as the current message is finished
        self.setupUi(self)
        self.setWindowTitle(APP_NAME)
        self.dialog_help = create_help_dialog(self)

        # Init settings
        log.debug("Initializing main configuration")

        self.model = Model(self, log_config)
        log_config.ui = self
        self.model.theme_manager.apply_theme(self.model.theme_manager.selected_theme)

        self.status_timer = QTimer(self)  # statusbar timer
        self.status_timer.setSingleShot(True)
        self.status_timer.timeout.connect(self.clear_status)

        # Action Group Log Verbosity
        menu_action = self.menu_log_verbosity.menuAction()
        if menu_action is not None:
            menu_action.setVisible(False)

        # Action Group theme
        self.ag_theme = create_action_group(self,
                                            [self.action_light, self.action_dark, self.action_system],
                                            self.model.theme_manager.selected_theme,
                                            [ETheme.LIGHT, ETheme.DARK, ETheme.SYSTEM])

        # Dark Mode
        self.action_light.triggered.connect(lambda: self.model.theme_manager.apply_theme(ETheme.LIGHT))
        self.action_dark.triggered.connect(lambda: self.model.theme_manager.apply_theme(ETheme.DARK))
        self.action_classic.setVisible(False)
        self.action_system.triggered.connect(lambda: self.model.theme_manager.apply_theme(ETheme.SYSTEM))
        # help
        self.action_help.triggered.connect(self.show_help_dialog)
        self.action_about_app.triggered.connect(lambda: AboutDialog(self))
        self.action_support.triggered.connect(lambda: webbrowser.open(REPO_ISSUE_URL))

        # Set tabs
        self.tab_settings = TabSettings(self, ETab.SETTINGS)  # call settings first -> used in other tabs
        self.tab_dashboard = TabDashboard(self, ETab.DASHBOARD)
        self.tab_contacts = TabContacts(self, ETab.CONTACTS)
        self.tab_income = TabIncome(self, ETab.INCOME)
        self.tab_expenditure = TabExpenditure(self, ETab.EXPENDITURE)
        self.tab_document = TabDocument(self, ETab.DOCUMENT)
        self.tab_export = TabExport(self, ETab.EXPORT)

        ReceiptDialog(self)  # init without show dialog to pre-load resources

        # active tab
        self.tabWidget.setCurrentIndex(read_last_tab())

        # handle update
        self.frame_update_banner.setVisible(False)
        if not BUILD_NAME:
            if report_failed_update():
                self.show_failed_update_banner()
            delete_temp_update_files()
            self.start_update_check()

        self.clear_status(override=True)
        self.is_init_phase = False
        self.update_all_tabs()  # load the data of all tabs, required after all tabs have been created
        for ai_worker in self.model.ai_workers.values():  # another provider can be selected later
            ai_worker.ready_signal.connect(self.tab_settings.update_company_data)
        self.start_ai_check()

    def start_update_check(self) -> None:
        """!
        @brief Check for a newer version in the background. A daemon thread is used, so that a slow connection does not prevent the application from being closed.
        """
        self.update_checked_signal.connect(self.show_update_banner)
        threading.Thread(target=lambda: self.update_checked_signal.emit(get_newer_version() or ""), daemon=True).start()

    def show_failed_update_banner(self) -> None:
        """!
        @brief Show that the last update could not be installed until the banner is closed. The update can be repeated as soon as the check has found it.
        """
        self.update_banner_prefix = f"{UPDATE_FAILED_TEXT} "
        self.lbl_update_banner.setText(UPDATE_FAILED_TEXT)
        self.btn_update.setVisible(False)
        self.btn_close_update_banner.clicked.connect(self.frame_update_banner.hide)
        self.frame_update_banner.setVisible(True)

    def show_update_banner(self, newer_tool_version: str) -> None:
        """!
        @brief Show a newer version if present and not hidden before.
        @param newer_tool_version : Latest available tool version, empty if there is no newer version or the check failed.
        """
        if newer_tool_version and is_newer_version(read_dismissed_version(), newer_tool_version):
            self.lbl_update_banner.setText(f"{self.update_banner_prefix}Neue Version verfügbar")
            self.btn_update.setVisible(True)
            self.btn_update.setText(f"Update auf Version {newer_tool_version} durchführen")
            self.btn_close_update_banner.clicked.connect(lambda: self.close_update_banner_clicked(newer_tool_version))
            self.btn_update.clicked.connect(self.update_btn_clicked)
            self.frame_update_banner.setVisible(True)

    def update_btn_clicked(self) -> None:
        """!
        @brief Handle the Update button click and start the update dialog.
        """
        self.frame_update_banner.setVisible(False)
        AboutDialog(self, auto_update=True)

    def start_ai_check(self) -> None:
        """!
        @brief Check the selected AI in the background and update its status in the settings. The other providers are not contacted.
        """
        ai_worker = self.model.get_ai_worker()
        if ai_worker is not None:
            ai_worker.start_check()

    def close_update_banner_clicked(self, newer_tool_version: str) -> None:
        """!
        @brief Hide the update banner and store the newer tool version.
        @param newer_tool_version : Latest available tool version
        """
        write_dismissed_version(newer_tool_version)  # do not show the banner again for this version
        self.frame_update_banner.setVisible(False)

    def update_all_tabs(self, rewrite_files: bool = False, rename_files: bool = False) -> None:
        """!
        @brief Update the data displayed in all tabs.
        @param rewrite_files : write all data files again with the current structure
        @param rename_files : rename the files to match their data, only used if the files are written again
        """
        update_dashboard = False  # update only one time after all tables set to prevent multiple errors
        self.tab_contacts.set_table_data(rewrite_files=rewrite_files, rename_files=rename_files, update_dashboard=update_dashboard)
        self.tab_income.set_table_data(rewrite_files=rewrite_files, rename_files=rename_files, update_dashboard=update_dashboard)
        self.tab_expenditure.set_table_data(rewrite_files=rewrite_files, rename_files=rename_files, update_dashboard=update_dashboard)
        self.tab_document.set_table_data(rewrite_files=rewrite_files, rename_files=rename_files, update_dashboard=update_dashboard)
        if rewrite_files:
            self.tab_settings.rewrite_company_data(rename_files)
            self.tab_settings.rewrite_articles(rename_files)
        self.tab_dashboard.update_dashboard_data()
        self.tab_export.update_icons()

    def closeEvent(self, event: QCloseEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Handle application shutdown: save the window state, cancel running transfers and ask to commit changed data.
        @param event : Close event
        """
        log.debug("Close Event")
        write_last_tab(self.tabWidget.currentIndex())
        write_window_state(self.saveGeometry(), self.saveState())
        self.tab_export.tools_downloader.cancel()
        self.tab_export.git_sync.cancel()
        try:
            has_changes, changes_summary = check_git_changes()
        except GitStatusError as e:
            has_changes = False
            QMessageBox.warning(self, "Commit nicht möglich", f"Die Daten sind gespeichert, aber es konnte keine Revision erstellt werden.\n\n{e}")
        if has_changes:
            commit_dialog = CommitDialog(self, changes_summary)
            if commit_dialog.is_confirmed and not commit_all_changes(commit_dialog.commit_message):
                QMessageBox.warning(self, "Commit fehlgeschlagen", "Die Daten sind gespeichert, aber es konnte keine Revision erstellt werden.")
        if event is not None:
            event.accept()

    def set_ui_enabled(self, is_enabled: bool) -> None:
        """!
        @brief Enable or disable the main UI controls.
        @param is_enabled : True to enable, False to disable.
        """
        self.menu_settings.setEnabled(is_enabled)
        self.menu_help.setEnabled(is_enabled)
        self.tabWidget.setEnabled(is_enabled)

    def block_ui(self) -> None:
        """!
        @brief Disable the main UI to prevent user interaction.
        """
        log.debug("Block UI")
        self.set_ui_enabled(False)
        self.is_gui_locked = True
        self.set_status("")

    def unblock_ui(self) -> None:
        """!
        @brief Re-enables the main UI after a blocking operation finishes.
        """
        log.debug("Unblock UI")
        self.set_ui_enabled(True)
        self.is_gui_locked = False
        self.status_timer.stop()  # otherwise clear_status keeps the message until its display time is over
        self.clear_status()

    def show_help_dialog(self) -> None:
        """!
        @brief Open the application help dialog.
        """
        log.debug("Starting help dialog")
        icon = ICON_HELP_LIGHT if self.model.theme_manager.is_light_theme() else ICON_HELP_DARK
        self.dialog_help.setWindowTitle("Hilfe")
        self.dialog_help.setWindowIcon(QIcon(icon))
        self.dialog_help.show()

    def set_status(self, text: str, warning: bool = False, timeout: int | None = None, highlight: bool = False) -> None:
        """!
        @brief Display a status message and log it, optionally highlighted or timed. While the window is locked, the text is only logged.
        @param text : Text to set.
        @param warning : True for warning, False for normal info.
        @param timeout : Timeout for status text in ms. If None use default time.
        @param highlight : True for highlighted text, False for normal text.
        """
        if warning:
            log.warning(text)
        else:
            log.info(text)

        if self.is_gui_locked:
            self.statusbar.showMessage("Das Fenster ist gesperrt.")
            self.statusbar.setStyleSheet(f"background-color: {LOCKED_COLOR};")
        else:
            if hasattr(self, "status_timer"):
                if timeout is None:
                    if warning:
                        timeout = STATUS_WARNING_TEXT_TIME
                    else:
                        timeout = STATUS_HIGHLIGHT_TEXT_TIME if highlight else STATUS_TEXT_TIME
                self.status_timer.start(timeout)
            if warning:
                foreground = None
                background = WARNING_COLOR if self.model.theme_manager.is_light_theme() else WARNING_COLOR_DARK
                self.is_warning_active = True
            else:
                foreground = HIGHLIGHT_COLOR if highlight else None
                background = DEFAULT_COLOR
                self.is_warning_active = False
            self.statusbar.showMessage(text)
            style_parts = []
            if background is not None:
                style_parts.append(f"background-color: {background};")
            if foreground is not None:
                style_parts.append(f"color: {foreground};")
            self.statusbar.setStyleSheet(" ".join(style_parts))

    def open_attachment(self, file_path: str) -> None:
        """!
        @brief Open an attached file in the default program and show a message if this is not possible.
        @param file_path : file to open.
        """
        error_text = open_file(file_path)
        if error_text:
            self.set_status(error_text, highlight=True)

    def open_created_file(self, file_path: str) -> None:
        """!
        @brief Open a new file in the default program. The message makes clear that the file has been created if this is not possible.
        @param file_path : file to open.
        """
        error_text = open_file(file_path)
        if error_text:
            self.set_status(f"Datei wurde erstellt. {error_text}", highlight=True)

    def set_data_warning(self, text: str) -> None:
        """!
        @brief Display a warning about the stored data. The message of the last action is shown first.
        @param text : Text to set, empty if there is no warning.
        """
        self.data_warning = ""
        if text and (self.statusbar.currentMessage() != text):
            if self.is_gui_locked or self.status_timer.isActive():
                self.data_warning = text
            else:
                self.set_status(text, warning=True)

    def clear_status(self, override: bool = False) -> None:
        """!
        @brief Clear the status bar message after its display time. A waiting warning about the stored data is shown afterwards.
        @param override : True to clear a message before its display time is over, except for an active warning.
        """
        if not self.is_gui_locked:
            if not self.status_timer.isActive() or (override and not self.is_warning_active):
                self.status_timer.stop()
                self.statusbar.showMessage("")
                self.statusbar.setStyleSheet(f"background-color: {DEFAULT_COLOR};")
                self.is_warning_active = False
                self.set_data_warning(self.data_warning)
