"""!
********************************************************************************
@file   expenditure.py
@brief  Manage expenditure records and find their bank payments
********************************************************************************
"""

import os
import logging
from typing import Any

from Source.Model.data_handler import add_receipt, read_json_files, remove_entry, EReceiptFields, \
    validate_data, RECEIPT_TEMPLATE, get_file_names_in_folder, find_orphaned_files
from Source.Model.payment_matching import PaymentMatch, find_payments
from Source.Model.fin_ts import TransactionItem

log = logging.getLogger(__name__)

EXPENDITURE_FOLDER = "expenditure"
EXPENDITURE_ATTACHMENT_FOLDER = os.path.join(EXPENDITURE_FOLDER, "files")
EXPENDITURE_TYPE = "expenditure"
EXPENDITURE_SCHEMA_FILE = "expenditure_schema.json"
MAX_PREPAID_DAYS = 14  # the payment may be before the invoice date


def validate_expenditure(data: dict[EReceiptFields, Any]) -> list[Any]:
    """!
    @brief Validate expenditure data against schema.
    @param data : expenditure data to validate.
    @return List of validation errors.
    """
    _, errors = validate_data(data, EXPENDITURE_SCHEMA_FILE)
    return errors


def read_expenditures(path: str) -> list[dict[EReceiptFields, Any]]:
    """!
    @brief Read all expenditure records.
    @param path : data directory path.
    @return List of expenditure data dictionaries.
    """
    return read_json_files(os.path.join(path, EXPENDITURE_FOLDER), RECEIPT_TEMPLATE)


def add_expenditure(path: str, is_git_add_enabled: bool, expenditure: dict[EReceiptFields, Any], expenditure_id: str | None = None,
                    attachment_file: str | None = None, rename: bool = False) -> None:
    """!
    @brief Save expenditure record to file.
    @param path : data directory path.
    @param is_git_add_enabled : whether to git-add a new file.
    @param expenditure : expenditure data to save.
    @param expenditure_id : unique expenditure identifier.
    @param attachment_file : receipt attachment file path.
    @param rename : whether to rename the file based on receipt data.
    """
    add_receipt(expenditure, EXPENDITURE_TYPE, os.path.join(path, EXPENDITURE_FOLDER), os.path.join(path, EXPENDITURE_ATTACHMENT_FOLDER), uid=expenditure_id,
                attachment_file=attachment_file, rename=rename, is_git_add_enabled=is_git_add_enabled)


def find_orphaned_expenditures(path: str) -> tuple[list[str], list[str]]:
    """!
    @brief Find expenditure files without attachment and attachments without expenditure file.
    @param path : data directory path.
    @return Tuple of the orphaned files and the data files that are not readable.
    """
    return find_orphaned_files(path, EXPENDITURE_FOLDER, EXPENDITURE_ATTACHMENT_FOLDER, EReceiptFields.ID, EReceiptFields.ATTACHMENT)


def delete_expenditure(path: str, expenditure_id: str) -> bool:
    """!
    @brief Delete an expenditure record and its attachment.
    @param path : data directory path.
    @param expenditure_id : unique expenditure identifier to delete.
    @return True if the data has been deleted completely, False if a file is still in use.
    """
    return remove_entry(os.path.join(path, EXPENDITURE_FOLDER), os.path.join(path, EXPENDITURE_ATTACHMENT_FOLDER), expenditure_id, EReceiptFields.ID)


def get_expenditure_attachment_names(path: str) -> list[str]:
    """!
    @brief Get the names of all expenditure attachments without file extension.
    @param path : data directory path.
    @return List of expenditure attachment file names without extension.
    """
    return get_file_names_in_folder(os.path.join(path, EXPENDITURE_ATTACHMENT_FOLDER))


def find_expenditure_payments(path: str, transactions: list[TransactionItem]) -> list[PaymentMatch]:
    """!
    @brief Find the bank transactions of the unpaid expenditures.
    @param path : data directory path.
    @param transactions : list of bank transactions to match against.
    @return matches of expenditures and transactions.
    """
    return find_payments(read_expenditures(path), transactions, is_expenditure=True, max_prepaid_days=MAX_PREPAID_DAYS)
