"""!
********************************************************************************
@file   drafthorse_import.py
@brief  Import and visualize ZUGFeRD and XRechnung invoices.
********************************************************************************
"""

# pylint: disable=protected-access
import logging
from typing import Any
from datetime import datetime
from decimal import Decimal
from lxml import etree
from drafthorse.models.document import Document
import pymupdf  # PyMuPDF

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QAbstractSpinBox, QComboBox, QDateEdit, QSpinBox, QDoubleSpinBox, \
    QPlainTextEdit, QLineEdit, QLabel

from Source.Worker.vat_validation import normalize_vat_id
from Source.Model.company import ECompanyFields
from Source.Model.data_handler import CURRENCY_EURO, get_pdf_error, get_price_decimals, normalize_text, \
    convert_to_de_amount, convert_to_de_date, DATE_FORMAT_XML, EReceiptFields, fill_data, RECEIPT_TEMPLATE, XML_TYPE
from Source.Model.ZUGFeRD.drafthorse_data import INVOICE_TYPE, CURRENCY, COUNTRY_CODE, PAYMENT_METHOD, \
    VAT_CODE, UNIT, ALLOWANCE_REASON_CODE, EXEMPTION_REASON_CODE, CHARGE_REASON_CODE
from Source.Model.ZUGFeRD.ubl_convert import convert_invoice_to_json, convert_ubl_to_json, is_ubl_invoice
from Source.Views.widgets.invoice_item_data_ui import Ui_InvoiceItemData
from Source.Views.widgets.invoice_item_discounts_data_ui import Ui_InvoiceItemDiscountsData
from Source.Views.widgets.invoice_item_surcharges_data_ui import Ui_InvoiceItemSurchargesData
from Source.Views.widgets.invoice_discounts_data_ui import Ui_InvoiceDiscountsData
from Source.Views.widgets.invoice_surcharges_data_ui import Ui_InvoiceSurchargesData
from Source.Views.widgets.invoice_tax_data_ui import Ui_InvoiceTaxData
from Source.Views.widgets.invoice_data_ui import Ui_InvoiceData

log = logging.getLogger(__name__)

CREDIT_NOTE_TYPES = ("81", "83", "261", "262", "296", "308", "381", "396", "420", "458", "532")  # credit notes of EN16931 (BT-3)

MAX_DESCRIPTION_LENGTH = 100  # of the first item

MIN_NOTE_HEIGHT = 100  # of the invoice note in pixels
MAX_NOTE_HEIGHT = 250
NOTE_LINE_HEIGHT = 50

SPIN_BOX_NO_BUTTONS_STYLE = "QAbstractSpinBox::up-button, QAbstractSpinBox::down-button { subcontrol-position: none; width: 0px; }"
COMBO_BOX_READ_ONLY_STYLE = "QComboBox::drop-down { border: 0px; } QComboBox::down-arrow { image: none; width: 0px; }"

###########################
##    Set Widget Utils   ##
###########################


def create_value_description(entry: str | None, items_map: dict[str, str]) -> str:
    """!
    @brief Format entry code and its meaning as display string.
    @param entry : code value to format.
    @param items_map : mapping of codes to their descriptions.
    @return formatted string with code and description.
    """
    if entry is None:
        return ""
    description = items_map.get(entry, "Unbekannt")
    return f"{entry} - {description}"


def set_combo_box_value(widget: QComboBox, entry: str | None, items_map: dict[str, str]) -> None:
    """!
    @brief Set combo box display text to formatted code description.
    @param widget : combo box widget to update.
    @param entry : code value to display.
    @param items_map : mapping of codes to their descriptions.
    """
    widget.setCurrentText(create_value_description(entry, items_map))


def set_combo_box_items(widget: QComboBox, entry: str, items_map: dict[str, str]) -> None:
    """!
    @brief Populate combo box with all items and select default entry.
    @param widget : combo box widget to populate.
    @param entry : code value to select as default.
    @param items_map : mapping of codes to their descriptions.
    """
    for i, key in enumerate(items_map):
        widget.addItem(create_value_description(key, items_map), key)
        if key == entry:  # set default
            widget.setCurrentIndex(i)


def set_combo_box_read_only(widget: QComboBox, entry: str, items_map: dict[str, str]) -> None:
    """!
    @brief Set combo box with single value as read-only without focus.
    @param widget : combo box widget to set read-only.
    @param entry : code value to display.
    @param items_map : mapping of codes to their descriptions.
    """
    widget.addItem(create_value_description(entry, items_map), entry)
    widget.setCurrentIndex(0)
    widget.setEditable(True)  # required before set read only line
    line_edit = widget.lineEdit()
    if line_edit:
        line_edit.setReadOnly(True)  # do not open combo box if click on text
    widget.setStyleSheet(COMBO_BOX_READ_ONLY_STYLE)  # set stylesheet without dropdown button
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # disable mouse focus
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)  # disable mouse focus


def parse_date_string_to_qdate(date_string: str) -> QDate:
    """!
    @brief Parse date string in DATE_FORMAT_XML format to QDate.
    @param date_string : date string in DATE_FORMAT_XML format (e.g. "2024-01-15").
    @return parsed QDate object.
    """
    dt = datetime.strptime(str(date_string), DATE_FORMAT_XML)
    return QDate(dt.year, dt.month, dt.day)


def set_date_optional(widget: QDateEdit, date_string: str | None) -> None:
    """!
    @brief Set date widget value if date string is not empty.
    @param widget : date edit widget to update.
    @param date_string : date string in XML format.
    """
    if date_string:
        widget.setDate(parse_date_string_to_qdate(date_string))


def hide_spin_box_buttons(widget: QAbstractSpinBox) -> None:
    """!
    @brief Hide the up and down buttons of a spin box and keep its content visible.
    @details Qt 6.12 shrinks the edit field of a style sheet driven QAbstractSpinBox to one pixel as soon as
             ButtonSymbols.NoButtons is set, so the value is no longer readable. Dropping the sub control
             position of the hidden buttons gives the edit field its width back. The style sheet has to be set
             on the widget itself: a sheet on the surrounding dialog is evaluated before the button symbols are
             changed and therefore has no effect.
    @param widget : spin box, double spin box or date edit to modify.
    """
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    widget.setStyleSheet(SPIN_BOX_NO_BUTTONS_STYLE)


def set_date_read_only(widget: QDateEdit, date_string: str) -> None:
    """!
    @brief Set date widget as read-only without focus.
    @param widget : date edit widget to set read-only.
    @param date_string : date string in DATE_FORMAT_XML format.
    """
    widget.setDate(parse_date_string_to_qdate(date_string))
    widget.setReadOnly(True)
    hide_spin_box_buttons(widget)
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # disable mouse focus
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)  # disable mouse focus


def set_spin_box_read_only(widget: QSpinBox | QDoubleSpinBox, value: int | float, max_decimals: int | None = None) -> None:
    """!
    @brief Set spin box as read-only without focus. Negative values are possible, e.g. in a credit note.
    @param widget : spin box widget to set read-only.
    @param value : numeric value to display.
    @param max_decimals : maximum decimal places for QDoubleSpinBox display.
    """
    if max_decimals is not None:
        if isinstance(widget, QDoubleSpinBox):
            d = Decimal(str(value)).normalize()
            if d == d.to_integral():
                decimals = 0
            else:
                decimals = -int(d.as_tuple().exponent)
            decimals = min(decimals, max_decimals)
            widget.setDecimals(decimals)
        else:
            raise TypeError("Widget is not QDoubleSpinBox to set Decimals")
    if isinstance(widget, QSpinBox):
        widget.setMinimum(min(widget.minimum(), int(value)))  # otherwise a smaller value would be replaced by the minimum
        widget.setValue(int(value))
    else:
        widget.setMinimum(min(widget.minimum(), value))
        widget.setValue(value)
    widget.setReadOnly(True)
    hide_spin_box_buttons(widget)
    widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # disable mouse focus
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)  # disable mouse focus


def set_line_edit_read_only(widget: QLineEdit, value: str, items_map: dict[str, str] | None = None) -> None:
    """!
    @brief Set line edit as read-only with optional code description.
    @param widget : line edit widget to set read-only.
    @param value : text value to display.
    @param items_map : optional mapping to format value as code description.
    """
    if items_map is not None:
        value = create_value_description(value, items_map)
    widget.setText(value)
    widget.setReadOnly(True)


def set_plain_text_read_only(widget: QPlainTextEdit, value: str) -> None:
    """!
    @brief Set plain text widget as read-only.
    @param widget : plain text widget to set read-only.
    @param value : text content to display.
    """
    widget.setPlainText(value)
    widget.setReadOnly(True)


def set_optional_entry(widget: QLineEdit | QPlainTextEdit | QSpinBox | QDoubleSpinBox | QDateEdit,
                       value: Any,
                       labels: QLabel | list[QLabel] | None = None) -> None:
    """!
    @brief Set widget value as read-only, or hide widget and associated labels if value is empty.
    @param widget : input widget to set or hide.
    @param value : value to display. An empty string, None or 0 hides the widget.
    @param labels : associated label(s) to hide when value is empty.
    """
    if value:
        if isinstance(widget, QDateEdit):
            set_date_read_only(widget, value)
        elif isinstance(widget, QDoubleSpinBox):
            set_spin_box_read_only(widget, float(value))
        elif isinstance(widget, QSpinBox):
            set_spin_box_read_only(widget, int(value))
        elif isinstance(widget, QLineEdit):
            set_line_edit_read_only(widget, value)
        elif isinstance(widget, QPlainTextEdit):
            set_plain_text_read_only(widget, value)
        else:
            raise TypeError(f"Invalid Optional widget '{type(widget)}'")
    else:
        widget.hide()
        if labels is not None:
            if isinstance(labels, list):
                for label in labels:
                    label.hide()
            else:
                labels.hide()


###########################
##   Drafthorse Import   ##
###########################

def is_invoice_xml(xml_content: bytes | None) -> bool:
    """!
    @brief Check if content is a readable ZUGFeRD/XRechnung invoice. Other attachments of a PDF and damaged files are rejected.
    @param xml_content : content to check.
    @return True if content is a valid invoice XML.
    """
    if not xml_content:
        return False
    try:
        if is_ubl_invoice(xml_content):
            convert_ubl_to_json(xml_content)
        else:
            Document.parse(xml_content)
    except (TypeError, ValueError, ArithmeticError, etree.LxmlError, SyntaxError) as e:
        log.debug("Content is not an e-invoice: %s", e)
        return False
    return True


def extract_xml_from_pdf(pdf_path: str) -> bytes | None:
    """!
    @brief Extract embedded ZUGFeRD XML from PDF file. Attachments that are not an invoice are ignored.
    @param pdf_path : path to the PDF file.
    @return XML content as bytes, or None if no invoice XML found.
    """
    if get_pdf_error(pdf_path):
        return None
    with pymupdf.open(pdf_path) as doc:
        # check attachments
        for i in range(doc.embfile_count()):
            if doc.embfile_info(i)["name"].lower().endswith(XML_TYPE):
                file_content: bytes | None = doc.embfile_get(i)
                if is_invoice_xml(file_content):
                    return file_content

        # in some cases: check for embedded x-invoice
        for i in range(1, doc.xref_length()):
            try:
                is_embedded_file = "/Type/EmbeddedFile" in doc.xref_object(i, compressed=True)
                file_content = doc.xref_stream(i) if is_embedded_file else None  # extract stream
            except Exception:
                file_content = None
            if is_invoice_xml(file_content):
                return file_content
    return None


def read_xml_file(xml_path: str) -> bytes:
    """!
    @brief Read XML content from XRechnung file.
    @param xml_path : path to the XRechnung XML file.
    @return XML content as bytes.
    """
    with open(xml_path, mode="rb") as file:
        return file.read()


def is_zugferd(pdf_path: str) -> bool:
    """!
    @brief Check if PDF contains a valid ZUGFeRD invoice.
    @param pdf_path : path to the PDF file.
    @return True if document contains valid ZUGFeRD XML.
    """
    return extract_xml_from_pdf(pdf_path) is not None


def is_xinvoice(xml_path: str) -> bool:
    """!
    @brief Check if file contains a valid XRechnung invoice.
    @param xml_path : path to the XML file.
    @return True if file contains valid XRechnung XML.
    """
    return is_invoice_xml(read_xml_file(xml_path))


def is_credit_note(type_code: str, gross: float) -> bool:
    """!
    @brief Check if an e-invoice is a credit note or a cancellation, so that the money flows in the opposite direction.
    @param type_code : type of the invoice (BT-3).
    @param gross : gross amount.
    @return True if the invoice is a credit note.
    """
    return (type_code in CREDIT_NOTE_TYPES) or (gross < 0)


def is_own_company(party: dict[str, Any], company: dict[Any, Any]) -> bool:
    """!
    @brief Check if a seller or buyer of an e-invoice is the own company.
    @param party : seller or buyer data of the e-invoice.
    @param company : own company data.
    @return True if the VAT ID or the name matches.
    """
    vat_id = normalize_vat_id(party["vatId"])
    own_names = [normalize_text(company[field]) for field in (ECompanyFields.NAME, ECompanyFields.TRADE_NAME)]
    is_same_vat_id = bool(vat_id) and (vat_id == normalize_vat_id(company[ECompanyFields.VAT_ID]))
    return is_same_vat_id or (bool(party["name"]) and (normalize_text(party["name"]) in own_names))


def is_own_invoice(data: dict[str, Any], company: dict[Any, Any]) -> bool | None:
    """!
    @brief Check if an e-invoice has been issued by the own company.
    @param data : data of the e-invoice.
    @param company : own company data.
    @return True if the own company is the seller, False if it is the buyer, None if it is neither of them.
    """
    is_own = None
    if is_own_company(data["seller"], company):
        is_own = True
    elif is_own_company(data["buyer"], company):
        is_own = False
    return is_own


def get_currency_warning(currency: str) -> str:
    """!
    @brief Get the warning for an invoice with a foreign currency.
    @param currency : currency code of the invoice, e.g. "USD".
    @return warning, empty for Euro or an unknown currency.
    """
    is_foreign = (currency in CURRENCY) and (currency != CURRENCY_EURO)
    return f"Die Rechnung ist in {currency} ausgestellt. Bitte die Beträge in Euro eintragen." if is_foreign else ""


def get_prepaid_warning(data: dict[str, Any]) -> str:
    """!
    @brief Get the warning for a final invoice that already deducts partial payments. They would count twice if they have been recorded as own receipts.
    @param data : data of the e-invoice.
    @return warning, empty if nothing or everything has been paid.
    """
    paid_amount = data["totals"]["paidAmount"] or 0
    due_amount = data["totals"]["dueAmount"] or 0
    warning = ""
    if (paid_amount > 0) and (due_amount > 0):
        currency = "€" if (data["currencyCode"] == CURRENCY_EURO) else data["currencyCode"]
        warning = f"Auf der Rechnung sind {convert_to_de_amount(paid_amount)} {currency} schon als bezahlt abgezogen, offen sind {convert_to_de_amount(due_amount)} {currency}. " \
                  "Wenn der Abschlag schon als eigener Beleg erfasst ist, bitte nur den Restbetrag eintragen (Brutto und Netto)."
    return warning


def get_import_warnings(xml_content: bytes, is_income: bool, company: dict[Any, Any]) -> tuple[str, str, str]:
    """!
    @brief Check for e-invoices that can not be recorded unchanged.
    @param xml_content : ZUGFeRD/XRechnung XML content as bytes.
    @param is_income : True for income, False for expenditure.
    @param company : own company data.
    @return warnings for a credit note on the wrong or an unknown side, a foreign currency and deducted partial payments, each empty if there is nothing conspicuous.
    """
    data = convert_invoice_to_json(xml_content)
    credit_warning = ""
    if is_credit_note(data["typeCode"], float(data["totals"]["grossAmount"] or 0)):
        is_own = is_own_invoice(data, company)
        if is_own is None:
            credit_warning = "Das ist eine Gutschrift oder Stornorechnung. Bitte prüfen, ob sie zu den Einnahmen oder Ausgaben gehört."
        elif is_income == is_own:  # own credit notes are expenditures, the ones of suppliers are incomes
            credit_warning = f"Das ist eine Gutschrift oder Stornorechnung. Bitte bei den {'Ausgaben' if is_own else 'Einnahmen'} erfassen."
    return credit_warning, get_currency_warning(data["currencyCode"]), get_prepaid_warning(data)


def import_invoice(xml_content: bytes | None, is_income: bool, company: dict[Any, Any], income_group: str = "", expenditure_group: str = "") -> dict[EReceiptFields, Any]:
    """!
    @brief Import invoice data from XML content into receipt dictionary.
    @param xml_content : ZUGFeRD/XRechnung XML content as bytes.
    @param is_income : True for income, False for expenditure.
    @param company : own company data.
    @param income_group : receipt group name for income.
    @param expenditure_group : receipt group name for expenditure.
    @return populated receipt dictionary, or empty dict if XML is None.
    """
    receipt: dict[EReceiptFields, Any] = {}
    if xml_content is not None:
        data = convert_invoice_to_json(xml_content)
        invoice_date = convert_to_de_date(data["issueDate"]) if data["issueDate"] else ""
        gross = data["totals"]["grossAmount"] or 0.0
        net = data["totals"]["netAmount"] or 0.0
        is_buyer_partner = is_income
        if is_credit_note(data["typeCode"], gross):
            is_own = is_own_invoice(data, company)
            if is_own is not None:
                is_buyer_partner = is_own
            gross = abs(gross)
            net = abs(net)
        trade_partner = data["buyer" if is_buyer_partner else "seller"]["name"]
        invoice_number = data["number"]

        delivery_date = convert_to_de_date(data["deliveryDate"]) if data["deliveryDate"] else ""
        description = data["items"][0]["name"][:MAX_DESCRIPTION_LENGTH] if data["items"] else ""

        receipt[EReceiptFields.TRADE_PARTNER] = trade_partner
        receipt[EReceiptFields.DESCRIPTION] = description
        receipt[EReceiptFields.INVOICE_DATE] = invoice_date
        receipt[EReceiptFields.INVOICE_NUMBER] = invoice_number
        receipt[EReceiptFields.DELIVERY_DATE] = delivery_date
        receipt[EReceiptFields.GROSS_AMOUNT] = gross
        receipt[EReceiptFields.NET_AMOUNT] = net
        receipt[EReceiptFields.CASH] = False
        receipt[EReceiptFields.GROUP] = income_group if is_income else expenditure_group
        receipt = fill_data(RECEIPT_TEMPLATE, receipt)
    return receipt


def import_zugferd(pdf_path: str, is_income: bool, company: dict[Any, Any],
                   income_group: str = "", expenditure_group: str = "") -> dict[EReceiptFields, Any]:
    """!
    @brief Import receipt data from ZUGFeRD PDF file.
    @param pdf_path : path to the ZUGFeRD PDF file.
    @param is_income : True for income, False for expenditure.
    @param company : own company data.
    @param income_group : receipt group name for income.
    @param expenditure_group : receipt group name for expenditure.
    @return populated receipt dictionary, empty if the PDF contains no invoice.
    """
    xml_content = extract_xml_from_pdf(pdf_path)
    return import_invoice(xml_content, is_income, company, income_group, expenditure_group)


def import_xinvoice(xml_path: str, is_income: bool, company: dict[Any, Any],
                    income_group: str = "", expenditure_group: str = "") -> dict[EReceiptFields, Any]:
    """!
    @brief Import receipt data from XRechnung XML file.
    @param xml_path : path to the XRechnung XML file.
    @param is_income : True for income, False for expenditure.
    @param company : own company data.
    @param income_group : receipt group name for income.
    @param expenditure_group : receipt group name for expenditure.
    @return populated receipt dictionary.
    """
    xml_content = read_xml_file(xml_path)
    return import_invoice(xml_content, is_income, company, income_group, expenditure_group)


def visualize_xml_invoice(dialog: Ui_InvoiceData, xml_content: bytes) -> None:
    """!
    @brief Visualize e-invoice XML data in read-only dialog fields.
    @param dialog : invoice data dialog to populate.
    @param xml_content : ZUGFeRD/XRechnung XML content as bytes.
    """
    data = convert_invoice_to_json(xml_content)

    # Rechnungstitel
    dialog.lbl_invoice_title.hide()
    dialog.le_invoice_title.hide()
    # Rechnungsnummer (BT-1)
    invoice_number = data["number"]
    set_line_edit_read_only(dialog.le_invoice_number, invoice_number)
    # Rechnungsdatum (BT-2)
    issue_date = data["issueDate"]
    set_optional_entry(dialog.de_invoice_date, issue_date, dialog.lbl_invoice_date)
    # Code für den Rechnungstyp (BT-3)
    set_combo_box_read_only(dialog.combo_invoice_type, data["typeCode"], INVOICE_TYPE)
    # Code für die Rechnungswährung (BT-5)
    set_combo_box_read_only(dialog.combo_currency, data["currencyCode"], CURRENCY)
    # Fälligkeitsdatum der Zahlung (BT-9)
    due_date = data["dueDate"]
    if due_date:
        set_date_read_only(dialog.de_due_date, due_date)
    else:
        dialog.lbl_due_date.hide()
        dialog.de_due_date.hide()
    if due_date and issue_date:
        due_date_datetime = datetime.strptime(due_date, DATE_FORMAT_XML)
        invoice_date_datetime = datetime.strptime(issue_date, DATE_FORMAT_XML)
        set_spin_box_read_only(dialog.sb_due_days, (due_date_datetime - invoice_date_datetime).days)
    else:
        dialog.sb_due_days.hide()
        dialog.lbl_due_days.hide()
    # Tatsächliches Lieferdatum (BT-72)
    set_optional_entry(dialog.de_delivery_date, data["deliveryDate"], dialog.lbl_delivery_date)
    # Anfangsdatum des Rechnungszeitraums (BT-73)
    billing_period_start = data["billingPeriodStartDate"]
    set_optional_entry(dialog.de_billing_period_start, billing_period_start)
    # Enddatum des Rechnungszeitraums (BT-74)
    billing_period_end = data["billingPeriodEndDate"]
    set_optional_entry(dialog.de_billing_period_end, billing_period_end, dialog.lbl_billing_period_to)
    if not billing_period_start and not billing_period_end:  # hide if both dates not available
        dialog.lbl_billing_period.hide()
    dialog.cb_billing_period.hide()
    # Käuferreferenz (BT-10)
    set_optional_entry(dialog.le_buyer_reference, data["buyerReference"], dialog.lbl_buyer_reference)
    # Projektnummer (BT-11)
    set_optional_entry(dialog.le_project_number, data["projectReference"], dialog.lbl_project_number)
    # Vertragsnummer (BT-12)
    set_optional_entry(dialog.le_contract_number, data["contractReference"], dialog.lbl_contract_number)
    # Bestellnummer (BT-13)
    set_optional_entry(dialog.le_order_number, data["purchaseOrderReference"], dialog.lbl_order_number)
    # Auftragsnummer (BT-14)
    set_optional_entry(dialog.le_sales_order_number, data["salesOrderReference"], dialog.lbl_sales_order_number)
    # Wareneingangsmeldung (BT-15)
    receiving_advice_reference_id = data["receivingAdviceReference"]["id"]
    receiving_advice_reference_date = data["receivingAdviceReference"]["issueDate"]
    if not receiving_advice_reference_id and not receiving_advice_reference_date:
        dialog.lbl_receiving_advice_referenced_document.hide()
    set_optional_entry(dialog.le_receiving_advice_referenced_document, receiving_advice_reference_id)
    set_optional_entry(dialog.de_receiving_advice_referenced_document, receiving_advice_reference_date, dialog.lbl_receiving_advice_referenced_document_date)
    # Versandanzeige (BT-16)
    despatch_advice_reference_id = data["despatchAdviceReference"]["id"]
    despatch_advice_reference_date = data["despatchAdviceReference"]["issueDate"]
    if not despatch_advice_reference_id and not despatch_advice_reference_date:
        dialog.lbl_despatch_advice_referenced_document.hide()
    set_optional_entry(dialog.le_despatch_advice_referenced_document, despatch_advice_reference_id)
    set_optional_entry(dialog.de_despatch_advice_referenced_document, despatch_advice_reference_date, dialog.lbl_despatch_advice_referenced_document_date)
    # Ausschreibung/Los (BT-17)
    tender_references = data["tenderReferences"]
    if tender_references:
        tender_references_id = tender_references[0]["id"]
        set_optional_entry(dialog.le_tender_reference, tender_references_id, dialog.lbl_tender_reference)
    else:
        dialog.lbl_tender_reference.hide()
        dialog.le_tender_reference.hide()
    # Objektreferenz (BT-18)
    object_references = data["objectReferences"]
    if object_references:
        object_references_id = object_references[0]["id"]
        set_optional_entry(dialog.le_object_reference, object_references_id, dialog.lbl_object_reference)
    else:
        dialog.lbl_object_reference.hide()
        dialog.le_object_reference.hide()
    # Buchungskonto des Käufers (BT-19)
    buyer_accounting_accounts = data["buyerAccountingAccounts"]
    if buyer_accounting_accounts:
        buyer_accounting_accounts_id = buyer_accounting_accounts[0]["id"]
        set_optional_entry(dialog.le_booking_account_buyer, buyer_accounting_accounts_id, dialog.lbl_booking_account_buyer)
    else:
        dialog.lbl_booking_account_buyer.hide()
        dialog.le_booking_account_buyer.hide()
    # Rechnungsreferenz (BT-25, BT-26)
    invoice_references = data["invoiceReferences"]
    if invoice_references:
        invoice_references_id = invoice_references[0]["id"]
        invoice_reference_date = invoice_references[0]["issueDate"]
        if invoice_references_id or invoice_reference_date:
            set_line_edit_read_only(dialog.le_invoice_reference, invoice_references_id)
            set_optional_entry(dialog.de_invoice_reference, invoice_reference_date, dialog.lbl_invoice_reference_date)
        else:
            dialog.lbl_invoice_reference.hide()
            dialog.le_invoice_reference.hide()
            dialog.lbl_invoice_reference_date.hide()
            dialog.de_invoice_reference.hide()
    else:
        dialog.lbl_invoice_reference.hide()
        dialog.le_invoice_reference.hide()
        dialog.lbl_invoice_reference_date.hide()
        dialog.de_invoice_reference.hide()
    # Bemerkung (BT-22)
    set_optional_entry(dialog.pte_note, data["note"], dialog.lbl_note)
    if data["note"]:
        lines = len(data["note"].splitlines())
        widget_height = max(MIN_NOTE_HEIGHT, min(MAX_NOTE_HEIGHT, lines * NOTE_LINE_HEIGHT))
        dialog.pte_note.setFixedHeight(widget_height)
    # Einleitungstext
    dialog.lbl_introduction_text.hide()
    dialog.pte_introduction_text.hide()

    data_seller = data["seller"]
    # Name des Verkäufers (BT-27)
    seller_name = data_seller["name"]
    set_line_edit_read_only(dialog.le_seller_company, seller_name)
    # Handelsname (BT-28)
    set_optional_entry(dialog.le_seller_trade_name, data_seller["tradeName"], dialog.lbl_seller_trade_name)
    # Verkäuferkennung (BT-29)
    set_optional_entry(dialog.le_seller_identifier, data_seller["id"], dialog.lbl_seller_identifier)
    # Registernummer (BT-30)
    set_optional_entry(dialog.le_seller_register_number, data_seller["tradeId"], dialog.lbl_seller_register_number)
    # Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31)
    set_optional_entry(dialog.le_seller_vat_id, data_seller["vatId"], dialog.lbl_seller_vat_id)
    # Steuernummer des Verkäufers (BT-32)
    set_optional_entry(dialog.le_seller_tax_number, data_seller["taxId"], dialog.lbl_seller_tax_number)
    # WEEE-Nummer
    dialog.lbl_seller_weee_number.hide()
    dialog.le_seller_weee_number.hide()
    # Rechtliche Informationen (BT-33)
    set_optional_entry(dialog.pte_seller_legal_info, data_seller["legalInfo"], dialog.lbl_seller_legal_info)
    # seller electronic address (BT-34)
    set_optional_entry(dialog.le_seller_electronic_address, data_seller["electronicAddress"], dialog.lbl_seller_electronic_address)
    # Webseite
    dialog.lbl_seller_website.hide()
    dialog.le_seller_website.hide()
    # Zeile 1 der Verkäuferanschrift (BT-35)
    set_optional_entry(dialog.le_seller_street_1, data_seller["address"]["line1"], dialog.lbl_seller_street_1)
    # Zeile 2 der Verkäuferanschrift (BT-36)
    set_optional_entry(dialog.le_seller_street_2, data_seller["address"]["line2"], dialog.lbl_seller_street_2)
    # Postleitzahl der Verkäuferanschrift (BT-38)
    set_optional_entry(dialog.le_seller_plz, data_seller["address"]["postCode"], dialog.lbl_seller_plz)
    # Stadt der Verkäuferanschrift (BT-37)
    set_optional_entry(dialog.le_seller_city, data_seller["address"]["city"], dialog.lbl_seller_city)
    # Ländercode der Verkäuferanschrift (BT-40)
    set_combo_box_read_only(dialog.combo_seller_country, data_seller["address"]["countryCode"], COUNTRY_CODE)
    # Kontaktstelle des Verkäufers (BT-41)
    seller_contact_name = data_seller["contact"]["name"]
    set_optional_entry(dialog.le_seller_contact_name, seller_contact_name, dialog.lbl_seller_contact_name)
    # E-Mail-Adresse der Kontaktstelle des Verkäufers (BT-43)
    seller_contact_mail = data_seller["contact"]["email"]
    set_optional_entry(dialog.le_seller_contact_mail, seller_contact_mail, dialog.lbl_seller_contact_mail)
    # Telefonnummer der Kontaktstelle des Verkäufers (BT-42)
    seller_contact_phone = data_seller["contact"]["phone"]
    set_optional_entry(dialog.le_seller_contact_phone, seller_contact_phone, dialog.lbl_seller_contact_phone)
    # seller fax
    dialog.lbl_seller_contact_fax.hide()
    dialog.le_seller_contact_fax.hide()
    if not seller_contact_name and not seller_contact_mail and not seller_contact_phone:
        dialog.line_seller_contact.hide()
        dialog.lbl_seller_contact.hide()
    # seller logo
    dialog.line_seller_logo.hide()
    dialog.lbl_seller_logo.hide()
    dialog.btn_seller_logo_select.hide()
    dialog.lbl_seller_logo_preview.hide()
    dialog.lbl_seller_logo_path.hide()

    data_buyer = data["buyer"]
    # Name des Käufers (BT-44)
    set_line_edit_read_only(dialog.le_buyer_company, data_buyer["name"])
    # Handelsname (BT-45)
    set_optional_entry(dialog.le_buyer_trade_name, data_buyer["tradeName"], dialog.lbl_buyer_trade_name)
    # Käuferkennung (BT-46)
    set_optional_entry(dialog.le_buyer_identifier, data_buyer["id"], dialog.lbl_buyer_identifier)
    # Registernummer (BT-47)
    set_optional_entry(dialog.le_buyer_register_number, data_buyer["tradeId"], dialog.lbl_buyer_register_number)
    # Umsatzsteuer-Identifikationsnummer des Käufers (BT-48)
    set_optional_entry(dialog.le_buyer_vat_id, data_buyer["vatId"], dialog.lbl_buyer_vat_id)
    # Elektronische Adresse (BT-49)
    set_optional_entry(dialog.le_buyer_electronic_address, data_buyer["electronicAddress"], dialog.lbl_buyer_electronic_address)
    # Zeile 1 der Käuferanschrift (BT-50)
    set_optional_entry(dialog.le_buyer_street_1, data_buyer["address"]["line1"], dialog.lbl_buyer_street_1)
    # Zeile 2 der Käuferanschrift (BT-51)
    set_optional_entry(dialog.le_buyer_street_2, data_buyer["address"]["line2"], dialog.lbl_buyer_street_2)
    # Postleitzahl der Käuferanschrift (BT-53)
    set_optional_entry(dialog.le_buyer_plz, data_buyer["address"]["postCode"], dialog.lbl_buyer_plz)
    # Stadt der Käuferanschrift (BT-52)
    set_optional_entry(dialog.le_buyer_city, data_buyer["address"]["city"], dialog.lbl_buyer_city)
    # Ländercode der Käuferanschrift (BT-55)
    set_combo_box_read_only(dialog.combo_buyer_country, data_buyer["address"]["countryCode"], COUNTRY_CODE)
    # Kontaktstelle des Käufers (BT-56)
    buyer_contact_name = data_buyer["contact"]["name"]
    set_optional_entry(dialog.le_buyer_contact_name, buyer_contact_name, dialog.lbl_buyer_contact_name)
    # E-Mail-Adresse der Kontaktstelle des Käufers (BT-58)
    buyer_contact_mail = data_buyer["contact"]["email"]
    set_optional_entry(dialog.le_buyer_contact_mail, buyer_contact_mail, dialog.lbl_buyer_contact_mail)
    # Telefonnummer der Kontaktstelle des Käufers (BT-57)
    buyer_contact_phone = data_buyer["contact"]["phone"]
    set_optional_entry(dialog.le_buyer_contact_phone, buyer_contact_phone, dialog.lbl_buyer_contact_phone)
    if not buyer_contact_name and not buyer_contact_mail and not buyer_contact_phone:
        dialog.line_buyer_contact.hide()
        dialog.lbl_buyer_contact.hide()

    data_payment = data["payment"]
    if data_payment["methods"]:
        payment_method = data_payment["methods"][0]  # TODO mehrere Zahlungsoptionen ermöglichen
        # Code für die Zahlungsart PAYMENT_METHOD (BT-81)
        payment_method_code = payment_method["typeCode"]
        if payment_method_code:
            set_combo_box_read_only(dialog.combo_payment_method, payment_method_code, PAYMENT_METHOD)
        else:
            dialog.lbl_payment_method.hide()
            dialog.combo_payment_method.hide()
        # Name des Zahlungskontos (BT-85)
        set_optional_entry(dialog.le_account_holder, payment_method["accountName"], dialog.lbl_account_holder)
        # Kennung des Zahlungskontos (BT-84)
        set_optional_entry(dialog.le_iban, payment_method["iban"], dialog.lbl_iban)
        # Kennung des Zahlungsdienstleisters (BT-86)
        set_optional_entry(dialog.le_bic, payment_method["bic"], dialog.lbl_bic)
    else:
        dialog.lbl_payment_method.hide()
        dialog.combo_payment_method.hide()
        dialog.lbl_account_holder.hide()
        dialog.le_account_holder.hide()
        dialog.lbl_iban.hide()
        dialog.le_iban.hide()
        dialog.lbl_bic.hide()
        dialog.le_bic.hide()
    # bank name
    dialog.lbl_bank_name.hide()
    dialog.le_bank_name.hide()
    # Verwendungszweck (BT-83)
    payment_purpose = data_payment["reference"]
    set_optional_entry(dialog.le_payment_purpose, payment_purpose, dialog.lbl_payment_purpose)
    # Zahlungsbedingungen (BT-20)
    payment_terms = data_payment["terms"]
    set_optional_entry(dialog.pte_payment_terms, payment_terms, dialog.lbl_payment_terms)
    if not payment_purpose and not payment_terms:
        dialog.line_payment.hide()

    data_delivery = data["delivery"]
    # Name des Waren- oder Dienstleistungsempfängers (BT-70)
    delivery_recipient_name = data_delivery["recipientName"]
    set_optional_entry(dialog.le_delivery_name, delivery_recipient_name, dialog.lbl_delivery_name)
    # Kennung des Lieferorts (BT-71)
    delivery_location_id = data_delivery["locationId"]
    set_optional_entry(dialog.le_delivery_place_identifier, delivery_location_id, dialog.lbl_delivery_place_identifier)
    # Zeile 1 der Lieferanschrift (BT-75)
    delivery_street_1 = data_delivery["address"]["line1"]
    set_optional_entry(dialog.le_delivery_street_1, delivery_street_1, dialog.lbl_delivery_street_1)
    # Zeile 2 der Lieferanschrift (BT-76)
    delivery_street_2 = data_delivery["address"]["line2"]
    set_optional_entry(dialog.le_delivery_street_2, delivery_street_2, dialog.lbl_delivery_street_2)
    # Zeile 3 der Lieferanschrift (BT-165)
    delivery_street_3 = data_delivery["address"]["line3"]
    set_optional_entry(dialog.le_delivery_addition, delivery_street_3, dialog.lbl_delivery_addition)
    # Postleitzahl der Lieferanschrift (BT-78)
    delivery_plz = data_delivery["address"]["postCode"]
    set_optional_entry(dialog.le_delivery_plz, delivery_plz, dialog.lbl_delivery_plz)
    # Stadt der Lieferanschrift (BT-77)
    delivery_city = data_delivery["address"]["city"]
    set_optional_entry(dialog.le_delivery_city, delivery_city, dialog.lbl_delivery_city)
    # Ländercode der Lieferanschrift (BT-80)
    delivery_country = data_delivery["address"]["countryCode"]
    if delivery_country:
        set_combo_box_read_only(dialog.combo_delivery_country, delivery_country, COUNTRY_CODE)
    else:
        dialog.lbl_delivery_country.hide()
        dialog.combo_delivery_country.hide()
    # Region der Lieferanschrift (BT-79)
    delivery_region = data_delivery["address"]["region"]
    set_optional_entry(dialog.le_delivery_region, delivery_region, dialog.lbl_delivery_region)
    if all(not x for x in [delivery_street_1, delivery_street_2, delivery_street_3,
                           delivery_plz, delivery_city, delivery_country, delivery_region]):
        dialog.lbl_delivery_address.hide()
        has_delivery_address = False
    else:
        has_delivery_address = True
    if not has_delivery_address and not delivery_recipient_name and not delivery_location_id:
        dialog.groupBox_5_delivery.hide()

    # position
    dialog.btn_add_item.hide()
    dialog.btn_remove_item.hide()
    for item_pos, data_item in enumerate(data["items"]):
        # create item widget
        item_dialog = Ui_InvoiceItemData()  # new item instance
        widget = QWidget()  # new container widget
        item_dialog.setupUi(widget)
        dialog.item_layout.addWidget(widget)  # insert widget in layout
        item_dialog.btn_delete.hide()
        item_dialog.btn_up.hide()
        item_dialog.btn_down.hide()
        # fill data
        item_dialog.groupBox.setTitle(f"Position {item_pos + 1}")
        # Name (BT-153)
        set_line_edit_read_only(item_dialog.le_item_name, data_item["name"])
        # Umsatzsteuersatz für den in Rechnung gestellten Artikel (BT-152)
        set_spin_box_read_only(item_dialog.dsb_item_vat_rate, data_item["vatRate"], max_decimals=2)
        # Code der Umsatzsteuerkategorie des in Rechnung gestellten Artikels (BT-151)
        set_combo_box_read_only(item_dialog.combo_item_vat_code, data_item["vatCode"], VAT_CODE)
        # Artikel-Nr. (BT-155)
        set_optional_entry(item_dialog.le_item_id, data_item["id"], item_dialog.lbl_item_id)
        # Startdatum (BT-134)
        set_optional_entry(item_dialog.de_item_billing_period_start, data_item["billingPeriodStart"], item_dialog.lbl_item_billing_period_start)
        # Enddatum (BT-135)
        set_optional_entry(item_dialog.de_item_billing_period_end, data_item["billingPeriodEnd"], item_dialog.lbl_item_billing_period_end)
        item_dialog.cb_item_billing_period.hide()
        # Referenz zur Bestellposition (BT-132)
        set_optional_entry(item_dialog.le_item_order_position, data_item["orderPosition"], item_dialog.lbl_item_order_position)
        # Objektkennung auf Ebene der Rechnungsposition (BT-128)
        item_object_references = data_item["objectReferences"]
        if item_object_references:
            set_optional_entry(item_dialog.le_object_reference, item_object_references[0]["id"], item_dialog.lbl_object_reference)
        else:
            item_dialog.lbl_object_reference.hide()
            item_dialog.le_object_reference.hide()
        # Artikelbeschreibung (BT-154)
        set_optional_entry(item_dialog.pte_item_description, data_item["description"], item_dialog.lbl_item_description)
        # Menge (BT-129)
        set_spin_box_read_only(item_dialog.dsb_item_quantity, data_item["quantity"], max_decimals=4)
        # Einheit (BT-130) UNIT
        set_combo_box_read_only(item_dialog.combo_item_quantity_unit, data_item["quantityUnit"], UNIT)
        # Einzelpreis (Netto) (BT-146)
        item_dialog.dsb_item_net_unit_price.setDecimals(get_price_decimals(data_item["netUnitPrice"]))
        set_spin_box_read_only(item_dialog.dsb_item_net_unit_price, data_item["netUnitPrice"])
        # Einzelpreis (Brutto)
        item_dialog.lbl_item_gross_unit_price.hide()
        item_dialog.dsb_item_gross_unit_price.hide()
        item_dialog.lbl_item_gross_unit_price_symbol.hide()
        # Basismenge zum Artikelpreis (BT-149)
        set_optional_entry(item_dialog.dsb_item_basis_quantity, data_item["basisQuantity"], item_dialog.lbl_item_basis_quantity)
        # Steuerbetrag
        item_dialog.lbl_item_vat_amount.hide()
        item_dialog.dsb_item_vat_amount.hide()
        item_dialog.lbl_item_vat_amount_symbol.hide()
        # Gesamtpreis (Netto) (BT-131)
        set_spin_box_read_only(item_dialog.dsb_item_net_amount, data_item["netAmount"])
        # Gesamtpreis (Brutto)
        item_dialog.lbl_item_gross_amount.hide()
        item_dialog.dsb_item_gross_amount.hide()
        item_dialog.lbl_item_gross_amount_symbol.hide()
        # Item Zuschläge/Nachlässe
        data_item_allowances = data_item.get("allowances", [])
        data_item_charges = data_item.get("charges", [])
        if data_item_allowances or data_item_charges:
            existing_layout = item_dialog.widget_charge.layout()
            if existing_layout is None:  # ensure that layout exists
                existing_layout = QVBoxLayout(item_dialog.widget_charge)
                item_dialog.widget_charge.setLayout(existing_layout)
            layout_charge = existing_layout
            # Nachlässe
            for data_item_allowance in data_item_allowances:
                item_discount_dialog = Ui_InvoiceItemDiscountsData()
                discount_widget = QWidget()
                item_discount_dialog.setupUi(discount_widget)
                layout_charge.addWidget(discount_widget)  # insert widget in layout
                set_spin_box_read_only(item_discount_dialog.dsb_percent, data_item_allowance["percent"])  # Prozent (BT-138)
                set_spin_box_read_only(item_discount_dialog.dsb_net_amount, data_item_allowance["netAmount"])  # Betrag (Netto) (BT-136)
                set_line_edit_read_only(item_discount_dialog.le_reason, data_item_allowance["reason"])  # Grund (BT-139)
                set_combo_box_read_only(item_discount_dialog.combo_reason_code, data_item_allowance["reasonCode"], ALLOWANCE_REASON_CODE)  # Code des Grundes (BT-140)
            # Zuschläge
            for data_item_charge in data_item_charges:
                item_surcharge_dialog = Ui_InvoiceItemSurchargesData()
                surcharge_widget = QWidget()
                item_surcharge_dialog.setupUi(surcharge_widget)
                layout_charge.addWidget(surcharge_widget)  # insert widget in layout
                set_spin_box_read_only(item_surcharge_dialog.dsb_percent, data_item_charge["percent"])  # Prozent (BT-143)
                set_spin_box_read_only(item_surcharge_dialog.dsb_net_amount, data_item_charge["netAmount"])  # Betrag (Netto) (BT-141)
                set_line_edit_read_only(item_surcharge_dialog.le_reason, data_item_charge["reason"])  # Grund (BT-144)
                set_combo_box_read_only(item_surcharge_dialog.combo_reason_code, data_item_charge["reasonCode"], CHARGE_REASON_CODE)  # Code des Grundes (BT-145)
        else:
            item_dialog.line_charge.hide()

    # Nachlässe
    data_allowances = data["allowances"]
    if data_allowances:
        existing_layout = dialog.groupBox_7_discounts.layout()
        if existing_layout is None:  # ensure that layout exists
            existing_layout = QVBoxLayout(dialog.groupBox_7_discounts)
            dialog.groupBox_7_discounts.setLayout(existing_layout)
        layout = existing_layout
        for data_allowance in data_allowances:
            # create discount widget
            discount_dialog = Ui_InvoiceDiscountsData()
            widget = QWidget()  # new container widget
            discount_dialog.setupUi(widget)
            layout.addWidget(widget)  # insert widget in layout
            # Grundbetrag (BT-93)
            set_spin_box_read_only(discount_dialog.dsb_basis_amount, data_allowance["basisAmount"])
            # Prozent (BT-94)
            set_spin_box_read_only(discount_dialog.dsb_percent, data_allowance["percent"])
            # Betrag (Netto) (BT-92)
            set_spin_box_read_only(discount_dialog.dsb_net_amount, data_allowance["netAmount"])
            # Steuersatz (BT-96)
            set_spin_box_read_only(discount_dialog.dsb_vat_rate, data_allowance["vatRate"], max_decimals=2)
            # Steuerkategorie (BT-95)
            set_combo_box_read_only(discount_dialog.combo_vat_code, data_allowance["vatCode"], VAT_CODE)
            # Betrag Brutto
            discount_dialog.lbl_gross_amount.hide()
            discount_dialog.dsb_gross_amount.hide()
            discount_dialog.lbl_gross_amount_symbol.hide()
            # Steuerbetrag
            discount_dialog.lbl_vat_amount.hide()
            discount_dialog.dsb_vat_amount.hide()
            discount_dialog.lbl_vat_amount_symbol.hide()
            # Grund (BT-97)
            set_line_edit_read_only(discount_dialog.le_reason, data_allowance["reason"])
            # Code des Grundes (BT-98)
            set_combo_box_read_only(discount_dialog.combo_reason_code, data_allowance["reasonCode"], ALLOWANCE_REASON_CODE)
    else:
        dialog.groupBox_7_discounts.hide()

    # Zuschläge
    data_charges = data["charges"]
    if data_charges:
        existing_layout = dialog.groupBox_8_surcharges.layout()
        if existing_layout is None:  # ensure that layout exists
            existing_layout = QVBoxLayout(dialog.groupBox_8_surcharges)
            dialog.groupBox_8_surcharges.setLayout(existing_layout)
        layout = existing_layout
        for data_charge in data_charges:
            # create surcharge widget
            surcharge_dialog = Ui_InvoiceSurchargesData()
            widget = QWidget()  # new container widget
            surcharge_dialog.setupUi(widget)
            layout.addWidget(widget)  # insert widget in layout
            # Grundbetrag (BT-100)
            set_spin_box_read_only(surcharge_dialog.dsb_basis_amount, data_charge["basisAmount"])
            # Prozent (BT-101)
            set_spin_box_read_only(surcharge_dialog.dsb_percent, data_charge["percent"])
            # Betrag (Netto) (BT-99)
            set_spin_box_read_only(surcharge_dialog.dsb_net_amount, data_charge["netAmount"])
            # Steuersatz (BT-103)
            set_spin_box_read_only(surcharge_dialog.dsb_vat_rate, data_charge["vatRate"], max_decimals=2)
            # Steuerkategorie (BT-102)
            set_combo_box_read_only(surcharge_dialog.combo_vat_code, data_charge["vatCode"], VAT_CODE)
            # Betrag Brutto
            surcharge_dialog.lbl_gross_amount.hide()
            surcharge_dialog.dsb_gross_amount.hide()
            surcharge_dialog.lbl_gross_amount_symbol.hide()
            # Steuerbetrag
            surcharge_dialog.lbl_vat_amount.hide()
            surcharge_dialog.dsb_vat_amount.hide()
            surcharge_dialog.lbl_vat_amount_symbol.hide()
            # Grund (BT-104)
            set_line_edit_read_only(surcharge_dialog.le_reason, data_charge["reason"])
            # Code des Grundes (BT-105)
            set_combo_box_read_only(surcharge_dialog.combo_reason_code, data_charge["reasonCode"], CHARGE_REASON_CODE)
    else:
        dialog.groupBox_8_surcharges.hide()

    # Steuern
    existing_layout = dialog.groupBox_9_tax.layout()
    if existing_layout is None:  # ensure that layout exists
        existing_layout = QVBoxLayout(dialog.groupBox_9_tax)
        dialog.groupBox_9_tax.setLayout(existing_layout)
    layout = existing_layout
    for tax_data in data["taxes"].values():
        # create tax widget
        tax_dialog = Ui_InvoiceTaxData()
        widget = QWidget()  # new container widget
        tax_dialog.setupUi(widget)
        layout.addWidget(widget)  # insert widget in layout
        # Steuerkategorie (BT-118)
        set_line_edit_read_only(tax_dialog.le_tax_category, tax_data["code"], VAT_CODE)
        # Steuersatz (BT-119)
        set_spin_box_read_only(tax_dialog.dsb_tax_rate, tax_data["rate"], max_decimals=2)
        # Gesamt (Netto) (BT-116)
        set_spin_box_read_only(tax_dialog.dsb_tax_net, tax_data["netAmount"])
        # Steuerbetrag (BT-117)
        set_spin_box_read_only(tax_dialog.dsb_tax_amount, tax_data["vatAmount"])
        # Gesamt (Brutto)
        set_spin_box_read_only(tax_dialog.dsb_tax_gross, tax_data["netAmount"] + tax_data["vatAmount"])
        # hide to prevent too long width in view
        tax_dialog.lbl_tax_gross.hide()
        tax_dialog.dsb_tax_gross.hide()
        tax_dialog.lbl_tax_gross_symbol.hide()
        # Befreiungsgrund (BT-120)
        set_optional_entry(tax_dialog.le_exemption_reason, tax_data.get("exemptionReason", ""), tax_dialog.lbl_exemption_reason)
        # Code für Befreiungsgrund (BT-121)
        exemption_reason_code = tax_data.get("exemptionReasonCode", "")
        if exemption_reason_code:
            set_combo_box_read_only(tax_dialog.combo_exemption_reason_code, exemption_reason_code, EXEMPTION_REASON_CODE)
        else:
            tax_dialog.lbl_exemption_reason_code.setVisible(False)
            tax_dialog.combo_exemption_reason_code.setVisible(False)

    data_totals = data["totals"]
    # Summe der Nettobeträge aller Rechnungspositionen (BT-106)
    set_spin_box_read_only(dialog.dsb_sum_positions, data_totals["itemsNetAmount"] or 0.0)  # not available in profile MINIMUM
    # Summe der Zuschläge auf Dokumentenebene (BT-108)
    set_optional_entry(dialog.dsb_sum_surcharges, data_totals["chargesNetAmount"], [dialog.lbl_sum_surcharges, dialog.lbl_sum_surcharges_symbol])
    # Summe der Abschläge auf Dokumentenebene (BT-107)
    set_optional_entry(dialog.dsb_sum_discounts, data_totals["allowancesNetAmount"], [dialog.lbl_sum_discounts, dialog.lbl_sum_discounts_symbol])
    # Rechnungsgesamtbetrag ohne Umsatzsteuer (BT-109)
    set_spin_box_read_only(dialog.dsb_sum_net, data_totals["netAmount"] or 0.0)
    # Summe Umsatzsteuer (BT-110)
    set_optional_entry(dialog.dsb_sum_vat, data_totals["vatAmount"], [dialog.lbl_sum_vat, dialog.lbl_sum_vat_symbol])
    # Rechnungsgesamtbetrag einschließlich Umsatzsteuer (BT-112)
    set_optional_entry(dialog.dsb_sum_gross, data_totals["grossAmount"], [dialog.lbl_sum_gross, dialog.lbl_sum_gross_symbol])
    # Vorauszahlungsbetrag (BT-113)
    set_optional_entry(dialog.dsb_paid_amount, data_totals["paidAmount"], [dialog.lbl_paid_amount, dialog.lbl_paid_amount_symbol])
    # Rundungsbetrag (BT-114)
    set_optional_entry(dialog.dsb_rounding_amount, data_totals["roundingAmount"], [dialog.lbl_rounding_amount, dialog.lbl_rounding_amount_symbol])
    # Fälliger Zahlungsbetrag (BT-115)
    set_optional_entry(dialog.dsb_amount_due, data_totals["dueAmount"], [dialog.lbl_amount_due, dialog.lbl_amount_due_symbol])
