"""!
********************************************************************************
@file   app_log.py
@brief  Logging class to store and manage log configuration.
********************************************************************************
"""

import logging
import os
from typing import TYPE_CHECKING

from Source.Util.colored_log import get_format, ColorFormatter, LOG_DATE_FORMAT
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)
formatter = logging.Formatter(fmt=get_format(line_no=False, threads=False), datefmt=LOG_DATE_FORMAT)
color_formatter = ColorFormatter(line_no=True, threads=True, date_format=None)

LOGGING_FILE = "app_log.log"
OLD_LOGGING_FILE = "app_log_old.log"
MAX_LOGGING_FILE_SIZE = 1024 * 1024  # in bytes


def limit_log_file() -> None:
    """!
    @brief Rename the log file if it is too large, so that a new one is started. Only one old file is kept.
    """
    try:
        if os.path.getsize(LOGGING_FILE) > MAX_LOGGING_FILE_SIZE:
            os.replace(LOGGING_FILE, OLD_LOGGING_FILE)
    except OSError:  # there is no log file yet or it is used by another running instance
        pass


class LogConfig:
    """!
    @brief Log configuration. Supports dynamic change of log level.
    @param log_level : integer representing the initial log level
    """

    def __init__(self, log_level: int) -> None:
        self.ui: "MainWindow | None" = None
        self.log_level = log_level
        self.root_logger = logging.getLogger()
        self.root_logger.setLevel(log_level)

        # Clear existing handlers
        self.root_logger.handlers.clear()

        # initialize console handler to print log messages to stderr stream
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(color_formatter)
        console_handler.setLevel(self.log_level)
        self.root_logger.addHandler(console_handler)

        # save log messages additionally to a log file
        limit_log_file()
        file_handler = logging.FileHandler(LOGGING_FILE, encoding="utf-8")
        file_handler.setFormatter(formatter)
        file_handler.setLevel(self.log_level)
        self.root_logger.addHandler(file_handler)

    def update_log_level(self, log_level: int) -> None:
        """!
        @brief Update the log level for all handlers and show it in the status bar.
        @param log_level : logging severity level (e.g. logging.DEBUG, logging.INFO)
        """
        status_text = f"Verbosity set to {logging.getLevelName(log_level)}"
        if self.ui is not None:
            self.ui.set_status(status_text)
        else:
            log.debug(status_text)

        self.log_level = log_level
        self.root_logger.setLevel(log_level)
        # update log level for each log handler
        for handler in self.root_logger.handlers:
            handler.setLevel(log_level)
