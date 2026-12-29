"""!
********************************************************************************
@file   model.py
@brief  Application data storage model.
********************************************************************************
"""

import os
import logging
from typing import TYPE_CHECKING

from Source.Util.app_log import LogConfig
from Source.Util.app_data import read_last_dir, write_last_dir, \
    DEFAULT_LAST_DIR_PATH, DATA_PATH, EAiType, read_ai_type

from Source.Model.theme_manager import ThemeManager
from Source.Model.plz import load_plz_mapping
from Source.Worker.base_ai import AIAccessCheck, BaseAIWorker
from Source.Worker.ollama_ai import OllamaAI
from Source.Worker.open_ai import OpenAI
from Source.Worker.gemini_ai import GeminiAI
from Source.Worker.mistral_ai import MistralAI
from Source.Worker.groq_ai import GroqAI
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)


class Model:
    """!
    @brief Application data model.
    @param ui : main window object.
    @param log_config : log configuration of the application.
    """

    def __init__(self, ui: "MainWindow", log_config: LogConfig) -> None:
        self.ui = ui
        self.log_config = log_config
        self.last_path = read_last_dir()
        self.theme_manager = ThemeManager(ui)
        self.plz_map = load_plz_mapping()
        self.ollama_ai = OllamaAI()
        self.open_ai = OpenAI()
        self.gemini_ai = GeminiAI()
        self.mistral_ai = MistralAI()
        self.groq_ai = GroqAI()
        self.ai_workers: dict[EAiType, BaseAIWorker] = {
            EAiType.OPEN_AI: self.open_ai,
            EAiType.GEMINI: self.gemini_ai,
            EAiType.MISTRAL: self.mistral_ai,
            EAiType.GROQ: self.groq_ai,
            EAiType.OLLAMA: self.ollama_ai,
        }
        self.ai_access_check = AIAccessCheck()  # owned by the model, a running check may outlast its dialog
        self.ai_type = read_ai_type()
        self.data_path = DATA_PATH
        self.is_git_add_enabled = True

    def get_ai_worker(self) -> BaseAIWorker | None:
        """!
        @brief Get the worker of the selected AI provider.
        @return AI worker, None if the AI is deactivated.
        """
        return self.ai_workers.get(self.ai_type)

    def get_last_path(self) -> str:
        """!
        @brief Get last path to open dialog. Set and return default if path not exists.
        @return Last used directory path.
        """
        if not os.path.exists(self.last_path):
            self.last_path = DEFAULT_LAST_DIR_PATH
        return self.last_path

    def set_last_path(self, path: str) -> None:
        """!
        @brief Set last path and save in persistent storage.
        @param path : path to set as last path.
        """
        self.last_path = path
        write_last_dir(path)
