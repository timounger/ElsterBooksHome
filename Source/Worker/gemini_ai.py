"""!
********************************************************************************
@file   gemini_ai.py
@brief  Parse invoice and document data via Google Gemini API with structured output prompts.
        https://ai.google.dev/gemini-api/docs/structured-output?hl=de&example=recipe
********************************************************************************
"""

import logging
from typing import Any
from google import genai

from Source.Util.app_data import read_gemini_api_key, read_gemini_model, write_gemini_model, write_gemini_api_key
from Source.Model.ai_data import AIDataType, create_user_message, normalize_answer
from Source.Worker.base_ai import BaseAIWorker, AI_ERROR_KEY_MISSING, AI_REQUEST_TIMEOUT

log = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-flash-lite-latest"  # Possible models see https://ai.google.dev/gemini-api/docs/models?hl=de
GEMINI_API_VERSION = "v1beta"  # the "-latest" model aliases are not available on "v1", the default since google-genai 3


class GeminiAI(BaseAIWorker):
    """!
    @brief Class for parsing invoice and document data with Gemini.
    """

    def __init__(self) -> None:
        self.gemini_client: Any = None
        super().__init__(
            default_model=DEFAULT_GEMINI_MODEL,
            read_model=read_gemini_model,
            write_model=write_gemini_model,
            read_api_key=read_gemini_api_key,
            write_api_key=write_gemini_api_key,
        )

    def create_client(self, api_key: str) -> Any:
        """!
        @brief Create Gemini client and verify the API key by listing the models.
        @param api_key : API key to use.
        @return verified Gemini client.
        """
        gemini_client = genai.Client(api_key=api_key, http_options={"api_version": GEMINI_API_VERSION, "timeout": AI_REQUEST_TIMEOUT * 1000})
        gemini_client.models.list()
        return gemini_client

    def get_model_names(self, client: Any) -> set[str]:
        """!
        @brief Get the names of all models that can be used with the API key.
        @param client : verified Gemini client.
        @return model names, each with and without the prefix "models/".
        """
        model_names = {model.name for model in client.models.list()}
        return model_names | {name.removeprefix("models/") for name in model_names}

    def initialize_client(self) -> None:
        """!
        @brief Initialize Gemini client with the current API key.
        """
        self.is_ready = False
        self.init_error = AI_ERROR_KEY_MISSING
        self.gemini_client = None
        if self.api_key:
            try:
                self.gemini_client = self.create_client(self.api_key)
            except Exception as e:
                self.set_init_error(e)
            else:
                self.is_ready = True
                self.init_error = ""
                log.info("Gemini-Client successfully initialized.")

    def ask_ai(self, text: str, data_type: type[AIDataType]) -> AIDataType:
        """!
        @brief Send document text to Gemini and parse the structured data from the response.
        @param text : document text to parse.
        @param data_type : data model to extract.
        @return Parsed data.
        """
        if self.gemini_client is None:
            raise RuntimeError("Gemini client not initialized")

        response = self.gemini_client.models.generate_content(
            model=self.model,
            contents=create_user_message(text, data_type),
            config={
                "response_mime_type": "application/json",
                "response_json_schema": data_type.model_json_schema(),
            },
        )
        document_data = data_type.model_validate_json(response.text)
        return normalize_answer(document_data)
