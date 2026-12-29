"""!
********************************************************************************
@file   open_ai.py
@brief  Parse invoice and document data via OpenAI API with structured output prompts.
        https://platform.openai.com/docs/guides/structured-outputs
********************************************************************************
"""

import logging
from typing import Any
import openai

from Source.Util.app_data import read_gpt_api_key, read_gpt_model, write_gpt_model, write_gpt_api_key
from Source.Model.ai_data import AIDataType, create_user_message, normalize_answer
from Source.Worker.base_ai import BaseAIWorker, AI_ERROR_KEY_MISSING, AI_REQUEST_TIMEOUT, AI_CONNECT_TIMEOUT, AI_MAX_RETRIES

log = logging.getLogger(__name__)

DEFAULT_GPT_MODEL = "gpt-6-luna"  # possible models ["gpt-6-luna", "gpt-6-sol", "gpt-6.1-sol", "gpt-6.1-terra"]


class OpenAI(BaseAIWorker):
    """!
    @brief Class for parsing invoice and document data with OpenAI.
    """

    def __init__(self) -> None:
        self.openai_client: Any = None
        super().__init__(
            default_model=DEFAULT_GPT_MODEL,
            read_model=read_gpt_model,
            write_model=write_gpt_model,
            read_api_key=read_gpt_api_key,
            write_api_key=write_gpt_api_key,
        )

    def create_client(self, api_key: str) -> Any:
        """!
        @brief Create OpenAI client and verify the API key by listing the models.
        @param api_key : API key to use.
        @return verified OpenAI client.
        """
        openai_client = openai.OpenAI(api_key=api_key, timeout=openai.Timeout(AI_REQUEST_TIMEOUT, connect=AI_CONNECT_TIMEOUT), max_retries=AI_MAX_RETRIES)
        openai_client.models.list()
        return openai_client

    def initialize_client(self) -> None:
        """!
        @brief Initialize OpenAI client with the current API key.
        """
        self.is_ready = False
        self.init_error = AI_ERROR_KEY_MISSING
        self.openai_client = None
        if self.api_key:
            try:
                self.openai_client = self.create_client(self.api_key)
            except Exception as e:
                self.set_init_error(e)
            else:
                self.is_ready = True
                self.init_error = ""
                log.info("OpenAI-Client successfully initialized.")

    def ask_ai(self, text: str, data_type: type[AIDataType]) -> AIDataType:
        """!
        @brief Send document text to OpenAI and parse the structured data from the response.
        @param text : document text to parse.
        @param data_type : data model to extract.
        @return Parsed data.
        """
        if self.openai_client is None:
            raise RuntimeError("OpenAI client not initialized")

        messages = [
            {
                "role": "user",
                "content": create_user_message(text, data_type),
            }]

        response = self.openai_client.responses.parse(
            model=self.model,
            input=messages,
            text_format=data_type,
        )
        document_data: AIDataType | None = response.output_parsed
        if document_data is None:
            raise ValueError("Empty response from OpenAI")
        return normalize_answer(document_data)
