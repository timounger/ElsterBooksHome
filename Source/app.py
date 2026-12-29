"""!
********************************************************************************
@file   app.py
@brief  Application entry file
********************************************************************************
"""

# autopep8: off
import sys
import os
import time
import logging

from PyQt6.QtGui import QIcon  # pylint: disable=wrong-import-position
from PyQt6.QtWidgets import QApplication, QMessageBox  # pylint: disable=wrong-import-position
from PyQt6.QtCore import QLoggingCategory, QSharedMemory, QTimer  # pylint: disable=wrong-import-position

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from Source.version import APP_NAME, __version__, is_running_as_exe  # pylint: disable=wrong-import-position
from Source.Util.app_data import DEFAULT_LOG_LEVEL, ICON_APP  # pylint: disable=wrong-import-position
from Source.Util.app_err_handler import UncaughtExceptionHook  # pylint: disable=wrong-import-position
from Source.Util.app_log import LogConfig  # pylint: disable=wrong-import-position
from Source.Controller.main_window import MainWindow  # pylint: disable=wrong-import-position
from Source.Controller.splash_screen import create_splash_screen, MIN_SPLASH_SCREEN_TIME  # pylint: disable=wrong-import-position
# autopep8: on

log = logging.getLogger(__name__)


def start_application() -> QApplication:
    """!
    @brief Initialize logging, create QApplication, and show the main window with splash screen.
    @return Configured QApplication instance.
    """
    # Logging setup
    log_config = LogConfig(DEFAULT_LOG_LEVEL)
    log_config.update_log_level(DEFAULT_LOG_LEVEL)
    log.debug("Starting application")
    log.debug("Running from %s", os.getcwd())

    # Taskbar icon when run from Python; must stay unset in the exe or Windows duplicates the pinned icon.
    if not is_running_as_exe():
        try:
            from ctypes import windll  # only exists on windows. # pylint: disable=import-outside-toplevel
            app_id = f"{APP_NAME}.{__version__}"
            log.debug("Setting explicit app user model ID: %s", app_id)
            windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except ImportError:
            log.debug("Windows-specific app user model ID not set")

    # Initialize QApplication
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(ICON_APP))

    # Splash screen
    start_time = time.time()
    splash = create_splash_screen()
    splash.show()
    app.processEvents()

    # Exception handler and main window
    qt_exception_hook = UncaughtExceptionHook()
    window = MainWindow(qt_exception_hook, log_config)
    window.setWindowIcon(QIcon(ICON_APP))  # set icon again if not set before
    qt_exception_hook.set_main_window_controller(window)

    # Ensure minimum splash screen display time
    init_time = time.time() - start_time
    remaining_time_ms = max(int((MIN_SPLASH_SCREEN_TIME - init_time) * 1000), 0)

    def show_main_window() -> None:
        """!
        @brief Close splash screen and show main window.
        """
        splash.close()
        window.show()

    QTimer.singleShot(remaining_time_ms, show_main_window)

    return app


if __name__ == "__main__":
    QLoggingCategory.setFilterRules("qt.gui.icc.warning=false")  # Qt can not read the name of some monitor color profiles, this has no effect
    # Prevent multiple instance
    shared_memory = QSharedMemory(APP_NAME)  # need to use as global variable
    if not shared_memory.create(1):
        app_instance = QApplication(sys.argv)
        app_instance.setWindowIcon(QIcon(ICON_APP))
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} läuft bereits.")
        sys.exit(1)

    app_instance = start_application()
    sys.exit(app_instance.exec())
