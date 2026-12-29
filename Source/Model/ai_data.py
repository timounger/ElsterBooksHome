"""!
********************************************************************************
@file   ai_data.py
@brief  Data models and prompts for AI-powered data extraction from invoices and general documents.
********************************************************************************
"""

import logging
from typing import TypeVar

from pydantic import BaseModel

from Source.Model.data_handler import get_pdf_text, parse_date, round_amount
from Source.Model.ocr_recognition import extract_text_with_ocr

log = logging.getLogger(__name__)

MAX_DOCUMENT_CHARS = 10000
END_DOCUMENT_CHARS = 4000  # part of a long document that is taken from its end, there are the totals of an invoice
MIN_TEXT_LENGTH = 20  # a shorter text is not usable: OCR is used instead of the PDF text, a shorter OCR result is ignored
MAX_PDF_PAGES = 10  # Maximum pages for PDF text extraction
MAX_OCR_PAGES = 3  # Maximum pages for OCR text extraction


class AIData(BaseModel):
    """!
    @brief Base class of all data models the AI can extract.
    """


class InvoiceData(AIData):
    """!
    @brief Invoice data model class for AI extraction.
    """
    invoice_date: str
    invoice_number: str
    gross_amount: float
    net_amount: float
    vat_rate: float
    currency: str
    seller_name: str
    buyer_name: str
    description: str


class DocumentData(AIData):
    """!
    @brief Data model class for AI extraction from general documents that are no invoices.
    """
    document_date: str
    document_name: str


AIDataType = TypeVar("AIDataType", bound=AIData)

EMPTY_INVOICE_DATA = InvoiceData(
    invoice_date="",
    invoice_number="",
    gross_amount=0.0,
    net_amount=0.0,
    vat_rate=0.0,
    currency="",
    seller_name="",
    buyer_name="",
    description=""
)
EMPTY_DOCUMENT_DATA = DocumentData(document_date="", document_name="")

INVOICE_RULES = [
    "You are a helpful assistant that extracts structured data from invoices.",
    "pattern code of invoice_date is: ^[0-9]{2}.[0-9]{2}.[0-9]{4}$",
    "Do not respond with a pattern code string. Only enter a valid date in this format.",
    "If the date is not detected, return an empty string.",
    "For the description, create a summary of the invoice goods or services in German using a maximum of three words.",
    "Rules for gross_amount and net_amount:",
    "- Extract the exact gross_amount (Brutto) and net_amount (Netto) as stated on the invoice.",
    "- Do NOT calculate or estimate tax. Only use values explicitly written on the invoice.",
    "- If the invoice shows 0% VAT, reverse charge, or tax-exempt amounts, then gross_amount equals net_amount.",
    "- If no separate net amount is stated, set net_amount to 0.",
    "- vat_rate is the VAT rate in percent that is explicitly stated on the invoice, e.g. 19 or 7. Receipts often only state 'inkl. 19% MwSt'.",
    "- Set vat_rate to 0 if no VAT rate is stated, if the invoice is tax-exempt or if there are several different VAT rates.",
    "- currency is the ISO 4217 code of the currency of gross_amount, e.g. EUR for € or USD for US$. Return an empty string if no currency is stated.",
    "Invoice Text:"
]

DOCUMENT_RULES = [
    "You are a helpful assistant that extracts the date and a short name from documents such as contracts, letters, certificates or bank statements.",
    "pattern code of document_date is: ^[0-9]{2}.[0-9]{2}.[0-9]{4}$",
    "Do not respond with a pattern code string. Only enter a valid date in this format.",
    "document_date is the date on which the document was issued or signed. For statements covering a period use the last day of the period.",
    "Do NOT use dates of birth, deadlines or due dates.",
    "If the date is not detected, return an empty string.",
    "document_name is a short name in German that describes the document and can be used to find it again, using a maximum of six words.",
    "Start with the kind of document, followed by the other party or the subject, e.g. 'Mietvertrag Lagerhalle Musterstadt' or 'Kontoauszug Musterbank'.",
    "Do not include the date or a file extension in document_name.",
    "If the text does not allow a meaningful name, return an empty string.",
    "Document Text:"
]


def create_user_message(document_text: str, data_type: type[AIDataType]) -> str:
    """!
    @brief Create the AI prompt message with the extraction rules of the data type.
    @param document_text : document text to extract data from.
    @param data_type : data model to extract.
    @return formatted user message text for AI prompt.
    """
    rules = INVOICE_RULES if data_type is InvoiceData else DOCUMENT_RULES
    if len(document_text) > MAX_DOCUMENT_CHARS:
        document_text = f"{document_text[:MAX_DOCUMENT_CHARS - END_DOCUMENT_CHARS]}\n[...]\n{document_text[-END_DOCUMENT_CHARS:]}"
    return "\n".join([*rules, document_text])


def create_json_prompt(data_type: type[AIDataType]) -> str:
    """!
    @brief Create the system prompt with the expected JSON fields for AI models without structured output.
    @param data_type : data model to extract.
    @return system prompt.
    """
    parts = ["Return ONLY valid JSON with exactly these fields:"]
    for name, field in data_type.model_fields.items():
        parts.append(f"- {name} ({'number' if field.annotation is float else 'string'})")
    return "\n".join([*parts, ""])


def set_missing_net_amount(invoice_data: InvoiceData) -> None:
    """!
    @brief Calculate the net amount if only the gross amount and the tax rate are stated, e.g. on a receipt of a shop. Without tax rate there is no tax.
    @param invoice_data : AI-extracted data to complete.
    """
    if invoice_data.gross_amount and not invoice_data.net_amount:
        vat_rate = invoice_data.vat_rate
        if 0 < vat_rate < 1:  # 0.19 instead of 19
            vat_rate *= 100
        is_valid_rate = 0 < vat_rate < 100
        invoice_data.net_amount = round_amount(invoice_data.gross_amount / (1 + (vat_rate / 100))) if is_valid_rate else invoice_data.gross_amount


def normalize_answer(ai_data: AIDataType) -> AIDataType:
    """!
    @brief Normalize AI-extracted data, correcting date formats, the currency code and a missing net amount if possible.
    @param ai_data : AI-extracted data to normalize.
    @return normalized data.
    """
    if isinstance(ai_data, InvoiceData):
        ai_data.invoice_date = parse_date(ai_data.invoice_date)
        ai_data.currency = ai_data.currency.strip().upper()
        set_missing_net_amount(ai_data)
    elif isinstance(ai_data, DocumentData):
        ai_data.document_date = parse_date(ai_data.document_date)
        ai_data.document_name = " ".join(ai_data.document_name.split())  # the name must be a single line
    return ai_data


def get_ai_document_text(file_path: str) -> str:
    """!
    @brief Extract the text of the first PDF pages for AI processing. OCR is used if the PDF contains no text.
    @param file_path : path to the PDF file.
    @return extracted document text, empty if no text has been found.
    """
    text = get_pdf_text(file_path, max_pages=MAX_PDF_PAGES)
    if len(text) < MIN_TEXT_LENGTH:
        text = extract_text_with_ocr(file_path, max_pages=MAX_OCR_PAGES)
        if len(text) < MIN_TEXT_LENGTH:
            text = ""
    return text
