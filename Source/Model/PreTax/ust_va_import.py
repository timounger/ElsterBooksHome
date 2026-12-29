"""!
********************************************************************************
@file   ust_va_import.py
@brief  Import Umsatzsteuervoranmeldung (UST-VA) from PDF.
********************************************************************************
"""

import logging
from typing import Any
import pymupdf  # PyMuPDF

from Source.Model.data_handler import EReceiptFields, EReceiptGroup, fill_data, RECEIPT_TEMPLATE, convert_amount, get_pdf_text

log = logging.getLogger(__name__)

ELSTER_MARKS = ("Erstellungsdatum", "Finanzamt:")  # included in every PDF of Elster
UST_VA_AMOUNT_LINE = "83"  # field number (Kennzahl) in front of the amount to pay or to be refunded


def is_elster_declaration(pdf_path: str, title: str, field: str) -> bool:
    """!
    @brief Check if a PDF is a declaration of Elster. Other documents can contain the title too, e.g. the invoice of a tax consultant.
    @param pdf_path : PDF file path
    @param title : title of the declaration, it has to be on the first page
    @param field : text line that is included in this declaration
    @return True if the PDF is a declaration with this title
    """
    text = get_pdf_text(pdf_path)
    return (title in get_pdf_text(pdf_path, max_pages=1)) and all(mark in text for mark in ELSTER_MARKS) and (field in text.split("\n"))


def is_ust_va(pdf_path: str) -> bool:
    """!
    @brief Check if document is UST-VA (Umsatzsteuervoranmeldung).
    @param pdf_path : PDF file path
    @return status if document is UST-VA
    """
    return is_elster_declaration(pdf_path, EReceiptGroup.UST_VA.value, UST_VA_AMOUNT_LINE)


def import_ust_va(pdf_path: str, is_income: bool) -> dict[EReceiptFields, Any]:
    """!
    @brief Extract UST-VA (Umsatzsteuervoranmeldung) data from PDF.
    @param pdf_path : PDF file path
    @param is_income : True: is income; False: is expenditure
    @return receipt data, empty if a refund is imported as expenditure or a payment as income.
    """
    is_refund = False
    description = EReceiptGroup.UST_VA.value
    invoice_date = ""
    amount: float | int = 0
    is_amount_next = False
    is_year_next = False
    is_period_next = False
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
                elif is_period_next:
                    description += f" {line}"
                    is_period_next = False
                elif line == UST_VA_AMOUNT_LINE:
                    is_amount_next = True
                elif line == "Jahr":
                    is_year_next = True
                elif line == "Zeitraum":
                    is_period_next = True

    receipt: dict[EReceiptFields, Any] = {}
    is_matching_type = is_income == is_refund
    if is_matching_type:
        receipt[EReceiptFields.TRADE_PARTNER] = f"FK {tax_office}"
        receipt[EReceiptFields.DESCRIPTION] = description
        receipt[EReceiptFields.INVOICE_DATE] = invoice_date
        receipt[EReceiptFields.GROSS_AMOUNT] = amount
        receipt[EReceiptFields.NET_AMOUNT] = amount
        receipt[EReceiptFields.CASH] = False
        receipt[EReceiptFields.GROUP] = EReceiptGroup.UST_VA
        receipt = fill_data(RECEIPT_TEMPLATE, receipt)
    return receipt
