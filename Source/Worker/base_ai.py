"""!
********************************************************************************
@file   base_ai.py
@brief  Base class for AI data extraction workers.
********************************************************************************
"""

import logging
import threading
from abc import abstractmethod
from typing import Any
from collections.abc import Callable

from pytesseract import TesseractNotFoundError
from PyQt6.QtCore import QObject, QThread, pyqtSignal

from Source.Model.ai_data import AIData, AIDataType, InvoiceData, get_ai_document_text

log = logging.getLogger(__name__)

AI_REQUEST_TIMEOUT = 60  # time in s to wait for the answer of an online AI
AI_CONNECT_TIMEOUT = 5  # time in s to establish the connection to an online AI
AI_MAX_RETRIES = 1  # further attempts if an online AI does not answer

AI_ERROR_GENERAL = "Erkennung fehlgeschlagen"
AI_ERROR_QUOTA = "KI-Guthaben oder Limit aufgebraucht"
AI_ERROR_NO_TEXT = "Kein Text im Dokument erkannt"
AI_ERROR_OCR_MISSING = "Scan nicht lesbar: Tools im Tab Export herunterladen"
AI_ERROR_KEY_MISSING = "KI-API-Key fehlt"
AI_ERROR_KEY_INVALID = "KI-API-Key ungültig"
AI_ERROR_UNAVAILABLE = "KI nicht erreichbar"
AI_ERROR_MODEL_INVALID = "KI-Modell ungültig"
AI_ERROR_MODEL_MISSING = "KI-Modell nicht installiert"

QUOTA_STATUS_CODES = (402, 429)  # payment required, too many requests
KEY_STATUS_CODES = (401, 403)  # unauthorized, forbidden
MODEL_STATUS_CODE = 404  # not found
MODEL_ERRORS = ("model_not_found", "invalid_model")  # error types of OpenAI/Groq and Mistral, not always sent with status 404
GEMINI_KEY_ERROR = "API_KEY_INVALID"  # Gemini reports an invalid key with the general status 400


def get_ai_error_text(error: Exception, default_text: str = AI_ERROR_GENERAL) -> str:
    """!
    @brief Get the user message for a failed AI request.
    @param error : exception raised during the text recognition or the request; the AI packages provide the HTTP status as "status_code" or "code".
    @param default_text : message to use if the cause of the error is unknown.
    @return error message to display.
    """
    status_codes = (getattr(error, "status_code", None), getattr(error, "code", None))
    if isinstance(error, TesseractNotFoundError):  # scans require the text recognition of the tools
        error_text = AI_ERROR_OCR_MISSING
    elif any(status_code in QUOTA_STATUS_CODES for status_code in status_codes):
        error_text = AI_ERROR_QUOTA
    elif (MODEL_STATUS_CODE in status_codes) or any(model_error in str(error) for model_error in MODEL_ERRORS):  # before the key check: OpenAI may use status 403
        error_text = AI_ERROR_MODEL_INVALID
    elif any(status_code in KEY_STATUS_CODES for status_code in status_codes) or (GEMINI_KEY_ERROR in str(error)):
        error_text = AI_ERROR_KEY_INVALID
    else:
        error_text = default_text
    return error_text


class BaseAIWorker(QObject):
    """!
    @brief Base class for AI workers that extract data from invoices and general documents.
    """
    finish_signal = pyqtSignal(object)  # emitted with the data (type data_type) if the AI has answered
    error_signal = pyqtSignal(str)  # emitted with the user message if the detection failed
    ready_signal = pyqtSignal()  # emitted as soon as the check in the background is finished

    def __init__(self, default_model: str,
                 read_model: Callable[[], str], write_model: Callable[[str], None],
                 read_api_key: Callable[[], str] | None = None,
                 write_api_key: Callable[[str], None] | None = None) -> None:
        """!
        @brief Initialize base AI worker.
        @param default_model : default model name.
        @param read_model : function to read persisted model.
        @param write_model : function to write persisted model.
        @param read_api_key : function to read persisted API key (None for local models).
        @param write_api_key : function to write persisted API key (None for local models).
        """
        super().__init__()
        self.init_lock = threading.RLock()  # the client is only initialized by one thread at the same time
        self.is_init_checked = False
        self.is_ready = False
        self.init_error = ""  # user message why the client is not ready
        self.detection_id = 0  # number of the current detection, the result of an older one is ignored
        self._default_model = default_model
        self._write_model = write_model
        self._write_api_key = write_api_key
        self.model = default_model
        self.set_model(read_model())
        self.api_key = read_api_key().strip() if read_api_key else ""  # former versions have stored spaces

    def set_model(self, model: str) -> None:
        """!
        @brief Set model and persist it. The default model is persisted as empty string, so that a new default also applies to existing users.
               Copied spaces are removed.
        @param model : model name to use, empty for the default model.
        """
        self.model = model.strip() or self._default_model
        self._write_model("" if self.model == self._default_model else self.model)

    def set_api_key(self, api_key: str) -> None:
        """!
        @brief Set API key and persist it. Copied spaces are removed, they are not allowed in a request.
        @param api_key : API key to use.
        """
        self.api_key = api_key.strip()
        if self._write_api_key:
            self._write_api_key(self.api_key)

    def ensure_ready(self) -> bool:
        """!
        @brief Initialize the AI client if this has not been done yet. Retries if the AI was not reachable before.
        @return True if the AI client is ready, False otherwise.
        """
        with self.init_lock:  # wait for a running check
            if not self.is_init_checked or (self.init_error == AI_ERROR_UNAVAILABLE):
                self.update_client()
            return self.is_ready

    def update_client(self) -> None:
        """!
        @brief Initialize the client with the current settings.
        """
        with self.init_lock:
            self.is_init_checked = False
            self.initialize_client()
            self.is_init_checked = True

    def start_check(self) -> None:
        """!
        @brief Initialize the client in the background. A daemon thread is used, so that a slow connection does not prevent the application from being closed.
        """
        def check() -> None:
            """!
            @brief Initialize the client if required and report the result.
            """
            self.ensure_ready()
            self.ready_signal.emit()

        threading.Thread(target=check, daemon=True).start()

    def restart_check(self) -> None:
        """!
        @brief Initialize the client again in the background, required after the settings have been changed.
        """
        def check() -> None:
            """!
            @brief Initialize the client with the new settings and report the result.
            """
            self.update_client()
            self.ready_signal.emit()

        self.is_init_checked = False
        threading.Thread(target=check, daemon=True).start()

    def set_init_error(self, error: Exception) -> None:
        """!
        @brief Log a failed client initialization and store its user message.
        @param error : exception raised during the initialization.
        """
        self.init_error = get_ai_error_text(error, AI_ERROR_UNAVAILABLE)
        if self.init_error == AI_ERROR_KEY_INVALID:
            log.warning("Invalid API key (%s)", type(self).__name__)
        else:
            log.warning("Error during AI initialization (%s): %s", type(self).__name__, error)

    def create_client(self, api_key: str) -> Any:
        """!
        @brief Create an AI client and verify the API key with a request. Raises an exception if this fails. Not used by local models.
        @param api_key : API key to use.
        @return verified AI client.
        """
        raise RuntimeError("AI does not use an API key")

    def get_model_names(self, client: Any) -> set[str]:
        """!
        @brief Get the names of all models that can be used with the API key.
        @param client : verified AI client.
        @return model names.
        """
        return {model.id for model in client.models.list()}

    def get_access_error(self, api_key: str, model: str) -> str:
        """!
        @brief Get the reason why the AI can not be used with the given settings. The settings and the client of the worker remain unchanged.
        @param api_key : API key to check.
        @param model : model name to check, empty for the default model.
        @return user message why the AI can not be used, empty if everything is fine.
        """
        error_text = ""
        if api_key:
            try:
                model_names = self.get_model_names(self.create_client(api_key))
                if model_names and ((model or self._default_model) not in model_names):
                    error_text = AI_ERROR_MODEL_INVALID
            except Exception as e:
                error_text = get_ai_error_text(e, AI_ERROR_UNAVAILABLE)
        else:
            error_text = AI_ERROR_KEY_MISSING
        return error_text

    @abstractmethod
    def initialize_client(self) -> None:
        """!
        @brief Set up the AI client connection and verify availability. Sets either is_ready or init_error.
        """

    @abstractmethod
    def ask_ai(self, text: str, data_type: type[AIDataType]) -> AIDataType:
        """!
        @brief Query the AI model with document text. Raises an exception if the request fails or the answer is invalid.
        @param text : document text to parse.
        @param data_type : data model to extract.
        @return Parsed data.
        """

    def start_detection(self, file_path: str, data_type: type[AIData] = InvoiceData) -> None:
        """!
        @brief Detect the data of a document in the background. A canceled detection may still wait for its answer, therefore every detection has an own thread.
        @param file_path : document to process.
        @param data_type : data model to extract.
        """
        self.detection_id += 1
        threading.Thread(target=self.detect_data, args=(file_path, data_type, self.detection_id), daemon=True).start()

    def cancel_detection(self) -> None:
        """!
        @brief Ignore the result of the running detection.
        """
        self.detection_id += 1

    def detect_data(self, file_path: str, data_type: type[AIData], detection_id: int) -> None:
        """!
        @brief Extract text from document, get the data via AI and emit either finish_signal or error_signal.
        @param file_path : document to process.
        @param data_type : data model to extract.
        @param detection_id : number of this detection. There is no signal if it is not the current one anymore.
        """
        ai_data: AIData | None = None
        error_text = AI_ERROR_GENERAL
        try:
            if self.ensure_ready():
                text = get_ai_document_text(file_path)
                if text:
                    ai_data = self.ask_ai(text, data_type)
                else:
                    log.warning("No text found in %s", file_path)
                    error_text = AI_ERROR_NO_TEXT
            else:
                error_text = self.init_error
        except Exception as e:
            log.warning("Error during AI request (%s): %s", type(self).__name__, e)
            error_text = get_ai_error_text(e)

        if detection_id == self.detection_id:
            if ai_data is None:
                self.error_signal.emit(error_text)
            else:
                self.finish_signal.emit(ai_data)


class AIAccessCheck(QThread):
    """!
    @brief Checks AI settings in the background. The result is available in error_text once the thread has finished.
    """

    def __init__(self) -> None:
        super().__init__()
        self.request: tuple[BaseAIWorker, str, str] | None = None  # AI worker, API key and model to check
        self.error_text = ""

    def run(self) -> None:
        """!
        @brief Check the requested AI settings.
        """
        if self.request is not None:
            ai_worker, api_key, model = self.request
            self.error_text = ai_worker.get_access_error(api_key, model)
