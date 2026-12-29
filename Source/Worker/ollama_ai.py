"""!
********************************************************************************
@file   ollama_ai.py
@brief  Parse invoice and document data via local Ollama models with structured output prompts.
        https://ollama.com/blog/structured-outputs
********************************************************************************
"""

import logging
import subprocess
import enum
from ollama import chat

from Source.Util.app_data import run_subprocess, read_ollama_model, write_ollama_model
from Source.Model.ai_data import AIDataType, create_user_message, normalize_answer
from Source.Worker.base_ai import BaseAIWorker, AI_ERROR_MODEL_MISSING, AI_ERROR_UNAVAILABLE

log = logging.getLogger(__name__)


class EOllamaModel(str, enum.Enum):
    """!
    @brief Available Ollama model identifiers. See https://ollama.com/library
    """
    # Meta
    LLAMA3_1_8B = "llama3.1:8b"  # 4.9GB
    LLAMA3_1_70B = "llama3.1:70b"  # 43GB
    LLAMA3_2_1B = "llama3.2:1b"  # 1.3GB
    LLAMA3_2_3B = "llama3.2:3b"  # 2GB
    LLAMA3_3_70B = "llama3.3:70b"  # 43GB
    # Mistral
    MISTRAL_7B = "mistral:7b"  # 4.4GB
    MISTRAL_SMALL_22B = "mistral-small:22b"  # 13GB
    MISTRAL_SMALL_24B = "mistral-small:24b"  # 14GB
    MISTRAL_SMALL3_1_24B = "mistral-small3.1:24b"  # 15GB
    MISTRAL_SMALL3_2_24B = "mistral-small3.2:24b"  # 15GB
    # Microsoft
    PHI3_3_8B = "phi3:3.8b"  # 2.2GB
    PHI3_14B = "phi3:14b"  # 7.9GB
    PHI4_14B = "phi4:14b"  # 9.1GB
    # Deepseek
    DEEPSEEK_R1_1_5B = "deepseek-r1:1.5b"  # 1.1GB
    DEEPSEEK_R1_7B = "deepseek-r1:7b"  # 4.7GB
    DEEPSEEK_R1_8B = "deepseek-r1:8b"  # 5.2GB
    DEEPSEEK_R1_14B = "deepseek-r1:14b"  # 9GB
    DEEPSEEK_R1_32B = "deepseek-r1:32b"  # 20GB
    DEEPSEEK_R1_70B = "deepseek-r1:70b"  # 43GB


DEFAULT_OLLAMA_MODEL = EOllamaModel.LLAMA3_1_8B.value


class OllamaAI(BaseAIWorker):
    """!
    @brief Class for parsing invoice and document data with Ollama AI.
    """

    def __init__(self) -> None:
        super().__init__(
            default_model=DEFAULT_OLLAMA_MODEL,
            read_model=read_ollama_model,
            write_model=write_ollama_model,
        )

    def get_access_error(self, api_key: str, model: str) -> str:
        """!
        @brief Check if Ollama is running and the model is installed.
        @param api_key : not used, Ollama requires no API key.
        @param model : model name to check, empty for the default model.
        @return user message why Ollama can not be used, empty if everything is fine.
        """
        models = self.list_available_models() if self.is_ollama_installed() else None
        if models is None:
            error_text = AI_ERROR_UNAVAILABLE
        elif (model or DEFAULT_OLLAMA_MODEL) in models:
            error_text = ""
        else:
            error_text = AI_ERROR_MODEL_MISSING
        return error_text

    def initialize_client(self) -> None:
        """!
        @brief Check Ollama installation and model, and set readiness status.
        """
        self.init_error = self.get_access_error(self.api_key, self.model)
        self.is_ready = not self.init_error

    def is_ollama_installed(self) -> bool:
        """!
        @brief Check if Ollama is installed.
        @return True if Ollama is installed, False otherwise.
        """
        is_installed = False
        try:
            run_subprocess(["ollama", "--version"])
        except FileNotFoundError:
            log.debug("Ollama is not installed")
        except subprocess.CalledProcessError as e:
            log.debug("Ollama process error: %s", e)
        else:
            is_installed = True
        log.debug("Ollama installed status: %s", is_installed)
        return is_installed

    def list_available_models(self) -> list[str] | None:
        """!
        @brief Query locally installed Ollama models via CLI.
        @return List of available model names, None if Ollama does not answer.
        """
        models: list[str] | None = None
        try:
            result = run_subprocess(["ollama", "list"])
            lines = result.stdout.strip().split("\n")
            model_lines = lines[1:]
            models = []
            for line in model_lines:
                parts = line.split()
                if parts:
                    models.append(parts[0])
        except subprocess.CalledProcessError as e:
            log.debug("Ollama process error: %s", e)
        log.debug("Installed models: %s", models)
        return models

    def ask_ai(self, text: str, data_type: type[AIDataType]) -> AIDataType:
        """!
        @brief Send document text to Ollama and parse the structured data from the response.
        @param text : document text to parse.
        @param data_type : data model to extract.
        @return Parsed data.
        """
        messages = [
            {
                "role": "user",
                "content": create_user_message(text, data_type),
            }]

        response = chat(messages=messages, model=self.model, format=data_type.model_json_schema())
        if response.message.content is None:  # pylint: disable=no-member
            raise ValueError("Empty response from Ollama")
        document_data = data_type.model_validate_json(response.message.content)  # pylint: disable=no-member
        return normalize_answer(document_data)
