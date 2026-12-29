"""!
********************************************************************************
@file   mistral_ai.py
@brief  Parse invoice and document data via Mistral AI API with structured output prompts.
        https://docs.mistral.ai/capabilities/structured_output
********************************************************************************
"""

import logging
import json
from typing import Any
from mistralai.client import Mistral

from Source.Util.app_data import read_mistral_api_key, read_mistral_model, write_mistral_model, write_mistral_api_key
from Source.Model.ai_data import AIDataType, create_json_prompt, create_user_message, normalize_answer
from Source.Worker.base_ai import BaseAIWorker, AI_ERROR_KEY_MISSING, AI_REQUEST_TIMEOUT

log = logging.getLogger(__name__)

DEFAULT_MISTRAL_MODEL = "mistral-small-latest"  # possible models ["mistral-small-latest", "mistral-medium-latest"]


class MistralAI(BaseAIWorker):
    """!
    @brief Class for parsing invoice and document data with Mistral.
    """

    def __init__(self) -> None:
        self.mistral_client: Any = None
        super().__init__(
            default_model=DEFAULT_MISTRAL_MODEL,
            read_model=read_mistral_model,
            write_model=write_mistral_model,
            read_api_key=read_mistral_api_key,
            write_api_key=write_mistral_api_key,
        )

    def create_client(self, api_key: str) -> Any:
        """!
        @brief Create Mistral client and verify the API key by listing the models.
        @param api_key : API key to use.
        @return verified Mistral client.
        """
        mistral_client = Mistral(api_key=api_key, timeout_ms=AI_REQUEST_TIMEOUT * 1000)
        mistral_client.models.list()
        return mistral_client

    def get_model_names(self, client: Any) -> set[str]:
        """!
        @brief Get the names of all models that can be used with the API key.
        @param client : verified Mistral client.
        @return model names including their aliases.
        """
        model_names: set[str] = set()
        for model in client.models.list().data:
            model_names.update((model.id, *model.aliases))
        return model_names

    def initialize_client(self) -> None:
        """!
        @brief Initialize Mistral client with the current API key.
        """
        self.is_ready = False
        self.init_error = AI_ERROR_KEY_MISSING
        self.mistral_client = None
        if self.api_key:
            try:
                self.mistral_client = self.create_client(self.api_key)
            except Exception as e:
                self.set_init_error(e)
            else:
                self.is_ready = True
                self.init_error = ""
                log.info("Mistral-Client successfully initialized.")

    def ask_ai(self, text: str, data_type: type[AIDataType]) -> AIDataType:
        """!
        @brief Send document text to Mistral and parse the structured data from the response.
        @param text : document text to parse.
        @param data_type : data model to extract.
        @return Parsed data.
        """
        if self.mistral_client is None:
            raise RuntimeError("Mistral client not initialized")

        messages = [
            {
                "role": "system",
                "content": create_json_prompt(data_type),
            },
            {
                "role": "user",
                "content": create_user_message(text, data_type),
            }]

        response = self.mistral_client.chat.complete(
            model=self.model,
            messages=messages
        )
        if not response.choices or response.choices[0].message.content is None:
            raise ValueError("Empty response from Mistral")
        raw_content = response.choices[0].message.content

        # clean json
        raw_content = raw_content.strip()
        if raw_content.startswith("```"):
            raw_content = raw_content.strip("`")
            if raw_content.lower().startswith("json"):
                raw_content = raw_content[4:].strip()

        # json -> dict
        data = json.loads(raw_content)

        # mapping
        document_data = data_type.model_validate(data)
        return normalize_answer(document_data)
