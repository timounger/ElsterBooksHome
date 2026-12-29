"""!
********************************************************************************
@file   ust_import.py
@brief  Import Ust from PDF.
********************************************************************************
"""

import logging
from typing import Any
import pymupdf  # PyMuPDF

from Source.Model.data_handler import EReceiptFields, EReceiptGroup, fill_data, RECEIPT_TEMPLATE, convert_amount
from Source.Model.PreTax.ust_va_import import is_elster_declaration

log = logging.getLogger(__name__)

YEAR_LINE = "Kalenderjahr"  # line before the year of the declaration


def is_ust(pdf_path: str) -> bool:
    """!
    @brief Check if document is UST (Umsatzsteuererklärung).
    @param pdf_path : PDF file path
    @return status if document is UST
    """
    return is_elster_declaration(pdf_path, EReceiptGroup.UST.value, YEAR_LINE)


def import_ust(pdf_path: str, is_income: bool) -> dict[EReceiptFields, Any]:
    """!
    @brief Extract UST (Umsatzsteuererklärung) data from PDF.
    @param pdf_path : PDF file path
    @param is_income : True: is income; False: is expenditure
    @return receipt data, empty if a refund is imported as expenditure or a payment as income.
    """
    is_refund = False
    description = EReceiptGroup.UST.value
    invoice_date = ""
    amount: float | int = 0
    is_amount_next = False
    is_year_next = False
    tax_office = "Unbekannt"
    with pymupdf.open(pdf_path) as pdf_document:
        for page_num in range(pdf_document.page_count):
            page = pdf_document[page_num]
            text = page.get_text()
            lines = text.split("\n")
            for line in lines:
                # print(line)
                if "Erstellungsdatum" in line:
                    parts = line.split()
                    if len(parts) > 1:
                        invoice_date = parts[1]
                elif "Finanzamt:" in line:
                    tax_office = line.split("Finanzamt:", maxsplit=1)[1].strip() or tax_office
                elif is_amount_next:
                    parts = line.split()
                    if not parts:
                        continue
                    try:
                        amount = convert_amount(parts[0])
                    except ValueError:
                        log.warning("No valid amount in tax declaration")
                    if amount < 0:
                        is_refund = True
                    amount = abs(amount)
                    is_amount_next = False
                elif is_year_next:
                    description += f" {line}"
                    is_year_next = False
                elif line == "Minuszeichen voranstellen -":
                    is_amount_next = True
                elif line == YEAR_LINE:
                    is_year_next = True

    receipt: dict[EReceiptFields, Any] = {}
    is_matching_type = is_income == is_refund
    if is_matching_type:
        receipt[EReceiptFields.TRADE_PARTNER] = f"FK {tax_office}"
        receipt[EReceiptFields.DESCRIPTION] = description
        receipt[EReceiptFields.INVOICE_DATE] = invoice_date
        receipt[EReceiptFields.GROSS_AMOUNT] = amount
        receipt[EReceiptFields.NET_AMOUNT] = amount
        receipt[EReceiptFields.CASH] = False
        receipt[EReceiptFields.GROUP] = EReceiptGroup.UST
        receipt = fill_data(RECEIPT_TEMPLATE, receipt)
    return receipt
