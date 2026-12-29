"""!
********************************************************************************
@file   groq_ai.py
@brief  Parse invoice and document data via Groq API (OpenAI-compatible) with structured output prompts.
        https://console.groq.com/docs/openai
********************************************************************************
"""

import logging
import json
from typing import Any
import openai

from Source.Util.app_data import read_groq_api_key, read_groq_model, write_groq_model, write_groq_api_key
from Source.Model.ai_data import AIDataType, create_json_prompt, create_user_message, normalize_answer
from Source.Worker.base_ai import BaseAIWorker, AI_ERROR_KEY_MISSING, AI_REQUEST_TIMEOUT, AI_CONNECT_TIMEOUT, AI_MAX_RETRIES

log = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"  # possible models see https://console.groq.com/docs/models


class GroqAI(BaseAIWorker):
    """!
    @brief Class for parsing invoice and document data with Groq.
    """

    def __init__(self) -> None:
        self.groq_client: Any = None
        super().__init__(
            default_model=DEFAULT_GROQ_MODEL,
            read_model=read_groq_model,
            write_model=write_groq_model,
            read_api_key=read_groq_api_key,
            write_api_key=write_groq_api_key,
        )

    def create_client(self, api_key: str) -> Any:
        """!
        @brief Create Groq client and verify the API key by listing the models.
        @param api_key : API key to use.
        @return verified Groq client.
        """
        groq_client = openai.OpenAI(base_url=GROQ_BASE_URL, api_key=api_key, timeout=openai.Timeout(AI_REQUEST_TIMEOUT, connect=AI_CONNECT_TIMEOUT), max_retries=AI_MAX_RETRIES)
        groq_client.models.list()
        return groq_client

    def initialize_client(self) -> None:
        """!
        @brief Initialize Groq client with the current API key.
        """
        self.is_ready = False
        self.init_error = AI_ERROR_KEY_MISSING
        self.groq_client = None
        if self.api_key:
            try:
                self.groq_client = self.create_client(self.api_key)
            except Exception as e:
                self.set_init_error(e)
            else:
                self.is_ready = True
                self.init_error = ""
                log.info("Groq-Client successfully initialized.")

    def ask_ai(self, text: str, data_type: type[AIDataType]) -> AIDataType:
        """!
        @brief Send document text to Groq and parse the structured data from the response.
        @param text : document text to parse.
        @param data_type : data model to extract.
        @return Parsed data.
        """
        if self.groq_client is None:
            raise RuntimeError("Groq client not initialized")

        messages = [
            {
                "role": "system",
                "content": create_json_prompt(data_type),
            },
            {
                "role": "user",
                "content": create_user_message(text, data_type),
            }]

        response = self.groq_client.chat.completions.create(
            model=self.model,
            messages=messages,
            response_format={"type": "json_object"},
        )
        if not response.choices or response.choices[0].message.content is None:
            raise ValueError("Empty response from Groq")
        raw_content = response.choices[0].message.content

        # json -> dict
        data = json.loads(raw_content)

        # mapping
        document_data = data_type.model_validate(data)
        return normalize_answer(document_data)
