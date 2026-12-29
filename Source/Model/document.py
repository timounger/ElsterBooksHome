"""!
********************************************************************************
@file   document.py
@brief  Manage document data persistence and validation.
********************************************************************************
"""

import os
import logging
import enum
from typing import Any

from Source.Model.data_handler import read_json_files, get_file_names_in_folder, validate_data, \
    set_general_json_data, fill_data, get_file_name, add_json_with_attachment, get_date_title, remove_entry, PDF_TYPE, \
    find_orphaned_files

log = logging.getLogger(__name__)

JSON_VERSION_DOCUMENT = "01.01.00"

DOCUMENT_FOLDER = "document"
DOCUMENT_ATTACHMENT_FOLDER = os.path.join(DOCUMENT_FOLDER, "files")
DOCUMENT_TYPE = "document"
DOCUMENT_SCHEMA_FILE = "document_schema.json"


class EDocumentFields(str, enum.Enum):
    """!
    @brief Document data field identifiers.
    """
    JSON_TYPE = "json_type"
    JSON_VERSION = "json_version"
    ID = "id"
    DESCRIPTION = "description"
    DOCUMENT_DATE = "document_date"
    COMMENT = "comment"
    ATTACHMENT = "attachment"


DOCUMENT_TEMPLATE = {
    EDocumentFields.JSON_TYPE: "",
    EDocumentFields.JSON_VERSION: "",
    EDocumentFields.ID: "",
    EDocumentFields.DESCRIPTION: "",
    EDocumentFields.DOCUMENT_DATE: "",
    EDocumentFields.COMMENT: "",
    EDocumentFields.ATTACHMENT: ""
}


def validate_document(data: dict[EDocumentFields, Any]) -> list[Any]:
    """!
    @brief Validate document data against schema.
    @param data : document data to validate.
    @return List of validation errors.
    """
    _, errors = validate_data(data, DOCUMENT_SCHEMA_FILE)
    return errors


def read_documents(path: str) -> list[dict[EDocumentFields, str]]:
    """!
    @brief Read all document records.
    @param path : data directory path.
    @return List of document data dictionaries.
    """
    return read_json_files(os.path.join(path, DOCUMENT_FOLDER), DOCUMENT_TEMPLATE)


def add_document(path: str, is_git_add_enabled: bool, document_data: dict[EDocumentFields, str], document_id: str | None = None,
                 attachment_file: str | None = None, rename: bool = False) -> None:
    """!
    @brief Add or update document data and attachment.
    @param path : data directory path.
    @param is_git_add_enabled : whether to git-add a new file.
    @param document_data : document data to export.
    @param document_id : unique document identifier.
    @param attachment_file : document attachment file path.
    @param rename : whether to rename the file based on document data.
    """
    uid = set_general_json_data(document_data, DOCUMENT_TYPE, EDocumentFields.JSON_TYPE,
                                EDocumentFields.JSON_VERSION, JSON_VERSION_DOCUMENT,
                                EDocumentFields.ID, document_id)
    date = document_data[EDocumentFields.DOCUMENT_DATE]
    title = get_file_name([get_date_title(date), document_data[EDocumentFields.DESCRIPTION]], uid)
    if (attachment_file is not None) or rename:
        if attachment_file is None:
            if document_data[EDocumentFields.ATTACHMENT]:
                _, file_extension = os.path.splitext(document_data[EDocumentFields.ATTACHMENT])
            else:
                file_extension = PDF_TYPE  # compatibility with old version without existing attachment
        else:
            _, file_extension = os.path.splitext(attachment_file)
        file_extension = file_extension.lower()
        document_data[EDocumentFields.ATTACHMENT] = f"{title}{file_extension}"
    id_field = EDocumentFields.ID if (document_id is not None) else None
    instance = fill_data(DOCUMENT_TEMPLATE, document_data)
    add_json_with_attachment(is_git_add_enabled, instance, title, uid, os.path.join(path, DOCUMENT_FOLDER), os.path.join(path, DOCUMENT_ATTACHMENT_FOLDER),
                             id_field=id_field, attachment_file=attachment_file, rename=rename)


def find_orphaned_documents(path: str) -> tuple[list[str], list[str]]:
    """!
    @brief Find document files without attachment and attachments without document file.
    @param path : data directory path.
    @return Tuple of the orphaned files and the data files that are not readable.
    """
    return find_orphaned_files(path, DOCUMENT_FOLDER, DOCUMENT_ATTACHMENT_FOLDER, EDocumentFields.ID, EDocumentFields.ATTACHMENT)


def delete_document(path: str, document_id: str) -> bool:
    """!
    @brief Delete document data and attachment.
    @param path : data directory path.
    @param document_id : unique document identifier to delete.
    @return True if the data has been deleted completely, False if a file is still in use.
    """
    return remove_entry(os.path.join(path, DOCUMENT_FOLDER), os.path.join(path, DOCUMENT_ATTACHMENT_FOLDER), document_id, EDocumentFields.ID)


def get_document_attachment_names(path: str) -> list[str]:
    """!
    @brief Get the names of all document attachments without file extension.
    @param path : data directory path.
    @return List of document attachment file names without extension.
    """
    return get_file_names_in_folder(os.path.join(path, DOCUMENT_ATTACHMENT_FOLDER))
