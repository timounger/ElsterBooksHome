"""!
********************************************************************************
@file   text_util.py
@brief  Utility functions to clean texts.
********************************************************************************
"""

import re
from typing import Any

# not allowed in XML and Excel files, can be included in texts copied from Word or PDF files
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
LINE_CONTROL_CHARS = re.compile(r"[\x0b\x0c]")  # manual line and page break in Word


def remove_control_chars(text: str) -> str:
    """!
    @brief Remove invisible control characters. Tabs and line breaks are kept. Manual line and page breaks of Word are replaced by a space.
    @param text : text to clean.
    @return text without control characters.
    """
    return CONTROL_CHARS.sub("", LINE_CONTROL_CHARS.sub(" ", text))


def remove_control_chars_from_data(data: Any) -> Any:
    """!
    @brief Remove invisible control characters from all texts of a data structure.
    @param data : text, dictionary, list or any other value.
    @return copy of the data with cleaned texts.
    """
    cleaned_data = data
    if isinstance(data, str):
        cleaned_data = remove_control_chars(data)
    elif isinstance(data, dict):
        cleaned_data = {key: remove_control_chars_from_data(value) for key, value in data.items()}
    elif isinstance(data, list):
        cleaned_data = [remove_control_chars_from_data(value) for value in data]
    return cleaned_data
