"""!
********************************************************************************
@file   income.py
@brief  Manage income records and find their bank payments.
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

INCOME_FOLDER = "income"
INCOME_ATTACHMENT_FOLDER = os.path.join(INCOME_FOLDER, "files")
INCOME_TYPE = "income"
INCOME_SCHEMA_FILE = "income_schema.json"


def validate_income(data: dict[EReceiptFields, Any]) -> list[Any]:
    """!
    @brief Validate income data against schema.
    @param data : income data to validate.
    @return List of validation errors.
    """
    _, errors = validate_data(data, INCOME_SCHEMA_FILE)
    return errors


def read_incomes(path: str) -> list[dict[EReceiptFields, Any]]:
    """!
    @brief Read all income records.
    @param path : data directory path.
    @return List of income data dictionaries.
    """
    return read_json_files(os.path.join(path, INCOME_FOLDER), RECEIPT_TEMPLATE)


def add_income(path: str, is_git_add_enabled: bool, income: dict[EReceiptFields, Any], income_id: str | None = None,
               attachment_file: str | None = None, rename: bool = False) -> None:
    """!
    @brief Save income record to file.
    @param path : data directory path.
    @param is_git_add_enabled : whether to git-add a new file.
    @param income : income data to save.
    @param income_id : unique income identifier.
    @param attachment_file : receipt attachment file path.
    @param rename : whether to rename the file based on receipt data.
    """
    add_receipt(income, INCOME_TYPE, os.path.join(path, INCOME_FOLDER), os.path.join(path, INCOME_ATTACHMENT_FOLDER), uid=income_id,
                attachment_file=attachment_file, rename=rename, number_in_title=True, is_git_add_enabled=is_git_add_enabled)


def find_orphaned_incomes(path: str) -> tuple[list[str], list[str]]:
    """!
    @brief Find income files without attachment and attachments without income file.
    @param path : data directory path.
    @return Tuple of the orphaned files and the data files that are not readable.
    """
    return find_orphaned_files(path, INCOME_FOLDER, INCOME_ATTACHMENT_FOLDER, EReceiptFields.ID, EReceiptFields.ATTACHMENT)


def delete_income(path: str, income_id: str) -> bool:
    """!
    @brief Delete an income record and its attachment.
    @param path : data directory path.
    @param income_id : unique income identifier to delete.
    @return True if the data has been deleted completely, False if a file is still in use.
    """
    return remove_entry(os.path.join(path, INCOME_FOLDER), os.path.join(path, INCOME_ATTACHMENT_FOLDER), income_id, EReceiptFields.ID)


def get_income_attachment_names(path: str) -> list[str]:
    """!
    @brief Get the names of all income attachments without file extension.
    @param path : data directory path.
    @return List of income attachment file names without extension.
    """
    return get_file_names_in_folder(os.path.join(path, INCOME_ATTACHMENT_FOLDER))


def find_income_payments(path: str, transactions: list[TransactionItem]) -> list[PaymentMatch]:
    """!
    @brief Find the bank transactions of the unpaid incomes.
           Incomes are only matched by the invoice number, because the customers often have the same amount.
    @param path : data directory path.
    @param transactions : list of bank transactions to match against.
    @return matches of incomes and transactions.
    """
    return find_payments(read_incomes(path), transactions, is_expenditure=False)
