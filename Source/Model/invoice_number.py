"""!
********************************************************************************
@file   invoice_number.py
@brief  Generate sequential invoice numbers with configurable formatting.
********************************************************************************
"""

import logging
import enum
import itertools
import re
from typing import TYPE_CHECKING

from PyQt6.QtCore import QDate

from Source.Model.data_handler import EReceiptFields, QT_DATE_FORMAT
from Source.Model.company import COMPANY_DEFAULT_FIELD, ECompanyFields
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)


class ESequenceReset(str, enum.Enum):
    """!
    @brief Available sequence reset options.
    """
    NONE = "none"
    DAILY = "daily"
    MONTHLY = "monthly"
    YEARLY = "yearly"


RESET_PATTERN = "|".join(e.value for e in ESequenceReset)

SEQ_PATTERN = (
    r"\{SEQ"
    fr"(?::({RESET_PATTERN}))?"
    r"(?::(\d+))?"
    r"(?::(\d+))?"
    r"(?::(\d+))?"
    r"\}"
)
TOTAL_PATTERN = rf".*({SEQ_PATTERN}).*"


def set_date_in_pattern(date: QDate, pattern: str) -> str:
    """!
    @brief Replace date placeholders in pattern.
    @param date : date to insert.
    @param pattern : pattern with date placeholders.
    @return Pattern with date placeholders replaced.
    """
    date_replacements = {
        "{YYYY}": str(date.year()),
        "{YY}": str(date.year() % 100).zfill(2),
        "{Y}": str(date.year() % 10),
        "{MM}": str(date.month()).zfill(2),
        "{DD}": str(date.day()).zfill(2),
    }
    for key, val in date_replacements.items():
        pattern = pattern.replace(key, val)
    return pattern


def get_pattern_error(pattern: str) -> str:
    """!
    @brief Get the reason why no invoice numbers can be created with a pattern.
    @param pattern : pattern to check.
    @return user message why the pattern is not valid, empty if it is valid. No pattern is also valid, there is no suggestion for the invoice number then.
    """
    error_text = ""
    if pattern.strip():
        text = set_date_in_pattern(QDate.currentDate(), pattern)
        unknown_part = re.search(r"\{[^{}]*\}?|\}", re.sub(SEQ_PATTERN, "", text))
        sequence_count = len(re.findall(SEQ_PATTERN, text))
        if unknown_part is not None:
            error_text = f"Ungültiger Platzhalter „{unknown_part.group()}“ im Muster der Rechnungsnummer."
        elif sequence_count == 0:
            error_text = "Im Muster der Rechnungsnummer fehlt der Zähler, z. B. {SEQ}."
        elif sequence_count > 1:
            error_text = "Im Muster der Rechnungsnummer ist nur ein Zähler {SEQ} erlaubt."
    return error_text


def create_example_number(pattern: str, date: QDate) -> str:
    """!
    @brief Create the first invoice number of a pattern.
    @param pattern : valid pattern.
    @param date : date of the invoice.
    @return invoice number.
    """
    def get_start(match: re.Match[str]) -> str:
        """!
        @brief Get the first value of the counter.
        @param match : match of the counter placeholder.
        @return start value, filled with zeros up to the defined length.
        """
        return (match.group(3) or "1").zfill(int(match.group(2) or 0))

    return re.sub(SEQ_PATTERN, get_start, set_date_in_pattern(date, pattern))


class InvoiceNumber:
    """!
    @brief Class to get next invoice number.
    @param ui : main window object.
    """

    def __init__(self, ui: "MainWindow") -> None:
        self.ui = ui
        self.used_invoice_numbers = []
        self.used_invoice_dates = []
        for income in self.ui.tab_income.receipts:
            self.used_invoice_numbers.append(income[EReceiptFields.INVOICE_NUMBER].strip())  # former versions have stored spaces
            self.used_invoice_dates.append(income[EReceiptFields.INVOICE_DATE])
        self.pattern = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.INVOICE_NUMBER].strip()

    def needs_reset(self, reset_mode: str, last_date: QDate, current_date: QDate) -> bool:
        """!
        @brief Check if sequence counter needs reset based on date change.
        @param reset_mode : reset mode.
        @param last_date : last invoice date.
        @param current_date : current invoice date.
        @return True if sequence needs reset, False otherwise.
        """
        match reset_mode:
            case ESequenceReset.NONE:
                return False
            case ESequenceReset.DAILY:
                return bool(last_date != current_date)
            case ESequenceReset.MONTHLY:
                return last_date.year() != current_date.year() or last_date.month() != current_date.month()
            case ESequenceReset.YEARLY:
                return last_date.year() != current_date.year()
        return False

    def create_invoice_number(self, date: QDate) -> str:
        """!
        @brief Get invoice number depending on invoice pattern definition.
            Supported Pattern:
            - {YYYY} 4-digit year
            - {YY} 2-digit year
            - {Y} 1-digit year
            - {MM} month (01-12)
            - {DD} day (01-31)
            - {SEQ:reset:length:start:increment} - parameters after SEQ are optional
        @param date : date to create invoice number.
        @return Generated invoice number, empty if the pattern has no counter.
        """
        invoice_number = ""
        template = set_date_in_pattern(date, self.pattern)

        # replace sequence
        match = re.search(TOTAL_PATTERN, template)
        if match:
            sequence_entry = match.group(1)  # only SEQ block
            reset_mode = match.group(2) or ESequenceReset.NONE.value
            seq_length = int(match.group(3)) if match.group(3) else 0
            seq_start = int(match.group(4)) if match.group(4) else 1
            seq_increment = int(match.group(5) or 1) or 1  # an increment of 0 would never find a free number

            for last_number, last_date in zip(reversed(self.used_invoice_numbers), reversed(self.used_invoice_dates)):
                last_qdate = QDate.fromString(last_date, QT_DATE_FORMAT)
                if not self.needs_reset(reset_mode, last_qdate, date):  # otherwise the number belongs to another sequence
                    prefix, _, suffix = set_date_in_pattern(last_qdate, self.pattern).partition(sequence_entry)
                    last_match = re.fullmatch(fr"{re.escape(prefix)}([0-9]+){re.escape(suffix)}", last_number)
                    if last_match:
                        last_sequence = last_match.group(1)
                        if last_sequence == str(int(last_sequence)).zfill(seq_length):  # same format, more digits are possible
                            seq_start = int(last_sequence) + seq_increment
                            break

            # use next free number, the length is exceeded if there are no more numbers
            for seq in itertools.count(seq_start, seq_increment):
                invoice_number = template.replace(sequence_entry, str(seq).zfill(seq_length))
                if invoice_number not in self.used_invoice_numbers:
                    break
        return invoice_number
