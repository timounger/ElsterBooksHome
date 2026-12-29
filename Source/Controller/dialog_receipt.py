"""!
********************************************************************************
@file   dialog_receipt.py
@brief  Dialog for viewing, editing, and managing receipts.
********************************************************************************
"""

import copy
import enum
import logging
import os
from functools import partial
from typing import Any, TYPE_CHECKING

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QAbstractScrollArea, QVBoxLayout, QWidget, QMessageBox
from PyQt6.QtCore import QDate, Qt

from Source.Util.app_data import thread_dialog, \
    ICON_WARNING, EDocView, read_last_doc_view, write_last_doc_view
from Source.Controller.input_dialog import get_receipt_title, set_combo_entries, set_combo_text  # pylint: disable=wrong-import-position
from Source.Controller.preview_dialog import PreviewDialog
from Source.Controller.text_completer import TextCompleter
from Source.Views.dialogs.dialog_receipt_ui import Ui_DialogReceipt
from Source.Views.widgets.invoice_data_ui import Ui_InvoiceData
from Source.Model.income import delete_income, add_income, INCOME_ATTACHMENT_FOLDER
from Source.Model.expenditure import delete_expenditure, add_expenditure, EXPENDITURE_ATTACHMENT_FOLDER
from Source.Model.data_handler import AMOUNT_TOLERANCE, COUNTRY_GERMANY, EReceiptFields, QT_DATE_FORMAT, \
    PREDEFINED_RECEIPT_GROUPS, PDF_TYPE, XML_TYPE, find_file, split_file_name, get_pdf_error, RECEIPT_TEMPLATE, EReceiptGroup, calc_vat_rate, round_amount, \
    is_json_data_changed, find_duplicate_receipt, find_last_group, find_similar_receipt, get_delete_status, get_trade_partners, get_valid_amount, normalize_text
from Source.Model.company import COMPANY_DEFAULT_FIELD, COMPANY_BOOKING_FIELD, ECompanyFields, COMPANY_ADDRESS_FIELD
from Source.Model.PreTax.ust_va_import import import_ust_va, is_ust_va
from Source.Model.PreTax.ust_import import import_ust, is_ust
from Source.Model.ZUGFeRD.drafthorse_import import extract_xml_from_pdf, visualize_xml_invoice, \
    is_zugferd, is_xinvoice, get_currency_warning, get_import_warnings, is_own_company, import_zugferd, import_xinvoice, read_xml_file
from Source.Model.ZUGFeRD.drafthorse_invoice import validate_factur_xml
from Source.Model.ZUGFeRD.ubl_convert import is_ubl_invoice
from Source.Model.ai_data import InvoiceData, EMPTY_INVOICE_DATA
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

WINDOW_SETTINGS_NAME = "receipt_"  # name to store size and position of the dialog


class EReceiptType(str, enum.Enum):
    """!
    @brief Receipt category: income, expenditure, or general document.
    """
    INCOME = "Einnahme"
    EXPENDITURE = "Ausgabe"
    GENERAL = "Beleg"


class ReceiptDialog(PreviewDialog, Ui_DialogReceipt):
    """!
    @brief Dialog for displaying and editing receipt information.
    @param ui : Main window.
    @param data : Optional dictionary with existing document data.
    @param uid : Optional UID of the receipt.
    @param file_path : Optional path to the receipt file.
    @param receipt_type : Type of receipt.
    """

    def __init__(self, ui: "MainWindow", data: dict[EReceiptFields, Any] | None = None, uid: str | None = None, file_path: str | None = None,  # pylint: disable=keyword-arg-before-vararg
                 receipt_type: EReceiptType = EReceiptType.GENERAL, *args: Any, **kwargs: Any) -> None:
        super().__init__(parent=ui, *args, **kwargs)
        self.setupUi(self)
        self.setMinimumWidth(900)
        self.setMinimumHeight(500)
        self.setWindowFlags(Qt.WindowType.Window)  # set all window buttons (e.g max window size)
        self.ui = ui
        self.data = data
        self.original_data = copy.deepcopy(data) if data is not None else None  # to detect unchanged receipts on save
        self.uid = uid
        self.file_path = file_path  # only set for new receipt
        self.is_gross_changed = False
        self.is_net_changed = False
        self.is_payment_date_changed = False
        self.is_payment_date_auto_change = False
        self.receipt_type = receipt_type
        self.auto_group = ""  # last group that was set automatically, to keep a group selected by the user
        self._is_delete_pending = False
        self.is_wrong_receipt_type = False  # e.g. VAT payment is imported as income
        self.xml_warnings = ""
        self.credit_warning = ""  # e-invoice is a credit note that belongs to the other side
        self.currency_warning = ""  # e-invoice or invoice detected by the AI has a foreign currency
        self.prepaid_warning = ""  # e-invoice already deducts partial payments
        self.imported_gross: float | None = None  # gross amount of the e-invoice or detected by the AI
        self.default_tax_rate = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.TAX_RATES][0]

        # PDF view
        self.init_pdf_view(self.page_pdf)

        # XML view
        container_widget = QWidget()
        self.ui_invoice_data = Ui_InvoiceData()
        self.ui_invoice_data.setupUi(container_widget)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(container_widget)
        layout = QVBoxLayout(self.page_xml)  # layout for full size of scroll area in xml page
        layout.addWidget(self.scroll_area)

        # document view toggle PDF/XML
        self.btn_view_pdf.clicked.connect(lambda: self.show_doc_view(EDocView.PDF))
        self.btn_view_xml.clicked.connect(lambda: self.show_doc_view(EDocView.XML))
        self.show_doc_view(read_last_doc_view(), persist=False)  # set default view

        self.init_splitter([390, 610], WINDOW_SETTINGS_NAME)

        if file_path or data:  # show only if data present
            thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Display the dialog and populate it with receipt data if available.
        """
        log.debug("Starting Receipt dialog")

        self.ui.model.theme_manager.apply_dialog_theme(self)
        current_date = QDate.currentDate()

        self.lbl_ai_assist_status.setText("")
        self.lbl_xml_valid.setText("")

        set_combo_entries(self.combo_group, self.get_groups())

        if self.data is None:
            self.btn_delete.hide()
            self.detect_data()

        if self.data is not None:
            # invoice number
            self.le_invoice_number.setText(self.data[EReceiptFields.INVOICE_NUMBER])
            # invoice date
            self.set_stored_date(self.de_invoice_date, self.data[EReceiptFields.INVOICE_DATE], "Rechnungsdatum")
            # delivery date
            self.le_delivery_date.setText(self.data[EReceiptFields.DELIVERY_DATE])
            # trade partner
            self.pte_trade_partner.setPlainText(self.data[EReceiptFields.TRADE_PARTNER])
            # description
            self.pte_description.setPlainText(self.data[EReceiptFields.DESCRIPTION])
            # gross
            self.is_gross_changed = True
            self.dsb_gross.setValue(get_valid_amount(self.data[EReceiptFields.GROSS_AMOUNT]))
            # net
            self.is_net_changed = True
            self.dsb_net.setValue(get_valid_amount(self.data[EReceiptFields.NET_AMOUNT]))
            # comment
            self.pte_comment.setPlainText(self.data[EReceiptFields.COMMENT])
            # group
            set_combo_text(self.combo_group, self.data[EReceiptFields.GROUP])
            # load preview
            if self.file_path is None:
                if self.receipt_type == EReceiptType.INCOME:
                    attachment_folder = os.path.join(self.ui.model.data_path, INCOME_ATTACHMENT_FOLDER)
                else:
                    attachment_folder = os.path.join(self.ui.model.data_path, EXPENDITURE_ATTACHMENT_FOLDER)
                assert self.uid is not None
                preview_file = find_file(attachment_folder, self.uid, file_name=self.data[EReceiptFields.ATTACHMENT])
            else:
                preview_file = self.file_path
        else:
            # set current date
            self.de_invoice_date.setDate(current_date)
            # group
            set_combo_text(self.combo_group, self.get_default_group())
            assert self.file_path is not None
            use_file_name_for_content = True
            if not self.is_wrong_receipt_type:  # otherwise the AI would replace the message and fill in the amounts
                use_file_name_for_content = not self.start_ai_detection(self.file_path)
            if use_file_name_for_content:
                self.set_file_name_data()
            preview_file = self.file_path
        is_paid, is_cash = self.init_payment()
        is_pdf = False
        if preview_file is not None:  # load preview
            # load PDF and auto zoom
            self.load_preview(preview_file)
            xml_content = None
            if preview_file.lower().endswith(PDF_TYPE.lower()):
                is_pdf = True
                if is_zugferd(preview_file):
                    xml_content = extract_xml_from_pdf(preview_file)
                    assert xml_content is not None
                    visualize_xml_invoice(self.ui_invoice_data, xml_content)
                else:
                    self.show_doc_view(EDocView.PDF, persist=False)  # set default view
                    self.btn_view_pdf.hide()
                    self.btn_view_xml.hide()
            elif is_xinvoice(preview_file):
                xml_content = read_xml_file(preview_file)
                visualize_xml_invoice(self.ui_invoice_data, xml_content)
                self.show_doc_view(EDocView.XML, persist=False)  # set default view
                self.btn_view_pdf.hide()
                self.btn_view_xml.hide()
                self.doc_view.setCurrentWidget(self.page_xml)  # show xml tab
            if xml_content:
                if self.uid is None:
                    self.show_import_warnings(xml_content)
                is_ubl = is_ubl_invoice(xml_content)
                is_valid, self.xml_warnings = (False, "") if is_ubl else validate_factur_xml(xml_content)
                if is_ubl:  # the schema files are only available for the CII syntax
                    self.lbl_xml_valid.setText("UBL (ungeprüft)")
                    self.lbl_xml_valid.setToolTip("XRechnung im UBL-Format: Die Daten werden gelesen, die Konformität wird nicht geprüft.")
                    self.btn_xml_warning.hide()
                elif is_valid:
                    self.lbl_xml_valid.setText("Konform (EN 16931)")
                    self.lbl_xml_valid.setStyleSheet("color: green;")
                    self.btn_xml_warning.hide()
                else:
                    is_valid, _warning_text_ext = validate_factur_xml(xml_content, extended=True)
                    if is_valid:
                        self.lbl_xml_valid.setText("Konform (Extended)")
                        self.lbl_xml_valid.setStyleSheet("color: orange;")
                    else:
                        self.lbl_xml_valid.setText("XML nicht konform")
                        self.lbl_xml_valid.setStyleSheet("color: red;")
                    self.btn_xml_warning.setIcon(QIcon(ICON_WARNING))
                    self.btn_xml_warning.clicked.connect(self.open_xml_warnings)
            else:
                self.btn_xml_warning.hide()
        else:
            self.btn_view_pdf.hide()
            self.btn_view_xml.hide()
            self.btn_xml_warning.hide()

        self.init_page_navigation(is_pdf)
        if self.doc_view.currentIndex() == EDocView.XML:
            self.hide_page_navigation()  # the arrows only belong to the PDF

        self.setWindowTitle(self.receipt_type.value)
        self.cb_paid.setChecked(is_paid)
        self.cb_paid.stateChanged.connect(self.on_paid_changed)
        self.cb_cash.setChecked(is_cash)
        self.on_paid_changed(is_paid)
        self.dsb_gross.valueChanged.connect(self.gross_changed)
        self.dsb_net.valueChanged.connect(self.net_changed)
        self.de_invoice_date.dateChanged.connect(self.on_invoice_date_changed)
        self.de_payment_date.dateChanged.connect(self.on_payment_date_changed)
        self.set_vat_rate()
        self.le_tax_rate.setReadOnly(True)
        self.btn_save.clicked.connect(self.save_clicked)
        self.btn_delete.clicked.connect(self.delete_clicked)
        self.btn_cancel.clicked.connect(self.close)
        # group
        TextCompleter(self.pte_trade_partner, get_trade_partners(self.get_receipts()))
        if self.uid is None:  # keep the group of an existing receipt
            self.auto_group = self.get_default_group()
            self.pte_trade_partner.textChanged.connect(self.suggest_group)
            self.suggest_group()
        self.check_receipt_dates()  # show an invalid date already when the dialog is opened
        self.show_input_dialog()
        self.exec()
        self.release_preview()
        # Execute pending delete after dialog is closed
        if self._is_delete_pending and self.uid is not None:
            is_deleted = True
            match self.receipt_type:
                case EReceiptType.INCOME:
                    is_deleted = delete_income(self.ui.model.data_path, self.uid)
                case EReceiptType.EXPENDITURE:
                    is_deleted = delete_expenditure(self.ui.model.data_path, self.uid)
                case _:
                    pass
            self.ui.set_status(get_delete_status(self.receipt_type.value, is_deleted, has_file=True), highlight=not is_deleted)

    def set_date_and_description(self, date: str | None, description: str | None) -> None:
        """!
        @brief Set invoice date and description, but only if the user has not entered own data yet.
        @param date : invoice date, empty or None if unknown.
        @param description : description, empty or None if unknown.
        """
        if date and (self.de_invoice_date.date() == QDate.currentDate()):
            self.de_invoice_date.setDate(QDate.fromString(date, QT_DATE_FORMAT))
        if description and not self.pte_description.toPlainText():
            self.pte_description.setPlainText(description)

    def set_file_name_data(self, date: str = "", description: str = "") -> None:
        """!
        @brief Fill date and description if they have not been filled yet. The file name of a new receipt is used for data that is not given.
        @param date : detected invoice date, empty if unknown.
        @param description : detected description, empty if unknown.
        """
        file_date, file_description = split_file_name(self.file_path) if (self.file_path is not None) else (None, None)
        self.set_date_and_description(date or file_date, description or file_description)

    def init_payment(self) -> tuple[bool, bool]:
        """!
        @brief Set the payment date. The default values of the company are used for a new receipt without payment date:
               If receipts are paid by default, the payment date follows the invoice date until the user changes it, otherwise the current date is suggested.
        @return True if the receipt is paid and True if it is paid in cash.
        """
        self.de_payment_date.setDate(QDate.currentDate())
        self.is_payment_date_changed = True
        if (self.data is not None) and (self.data[EReceiptFields.PAYMENT_DATE] or (self.uid is not None)):
            is_paid = bool(self.data[EReceiptFields.PAYMENT_DATE])
            is_cash = bool(self.data[EReceiptFields.CASH])
            if is_paid:
                self.set_stored_date(self.de_payment_date, self.data[EReceiptFields.PAYMENT_DATE], "Zahlungsdatum")
        else:
            company_default = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD]
            is_paid = bool(company_default[ECompanyFields.PAID])
            is_cash = bool(company_default[ECompanyFields.CASH_PAID])
            if is_paid:
                self.de_payment_date.setDate(self.de_invoice_date.date())
                self.is_payment_date_changed = False
        return is_paid, is_cash

    def check_receipt_dates(self) -> bool:
        """!
        @brief Check if the stored dates are valid or have been corrected. The payment date is only relevant for a paid receipt.
        @return True if the dates can be saved.
        """
        date_fields = [self.de_invoice_date]
        if self.cb_paid.isChecked():
            date_fields.append(self.de_payment_date)
        return self.check_dates(*date_fields)

    def get_visible_view(self) -> QAbstractScrollArea:
        """!
        @brief Get the view that is scrolled by the page keys.
        @return PDF or XML view.
        """
        return self.pdf_view if self.pdf_view.isVisible() else self.scroll_area

    def get_text_fields(self) -> list[tuple[str, QWidget]]:
        """!
        @brief Get the input fields that can be filled with text selected in the PDF preview.
        @return name and input field.
        """
        return [("Rechnungsnummer", self.le_invoice_number), ("Rechnungsdatum", self.de_invoice_date), ("Lieferzeitraum", self.le_delivery_date),
                ("Handelspartner", self.pte_trade_partner), ("Beschreibung", self.pte_description), ("Brutto", self.dsb_gross), ("Netto", self.dsb_net),
                ("Kommentar", self.pte_comment)]

    def detect_data(self) -> None:
        """!
        @brief Automatically detects and imports receipt data from the file, if possible.
        """
        is_income = bool(self.receipt_type == EReceiptType.INCOME)
        if self.file_path is None:
            return
        file_path = self.file_path
        company = self.ui.tab_settings.company_data
        company_default = company[COMPANY_DEFAULT_FIELD]
        is_german = bool(company[COMPANY_ADDRESS_FIELD][ECompanyFields.COUNTRY] == COUNTRY_GERMANY)
        if file_path.lower().endswith(PDF_TYPE.lower()):
            if get_pdf_error(file_path):
                return  # the error is shown with the preview
            # check for auto import
            if is_income:
                is_custom_detect = False
            else:
                is_custom_detect = False
            if not is_custom_detect:
                if is_german and is_ust_va(file_path):
                    data = import_ust_va(file_path, is_income=is_income)
                    if data:
                        self.data = data
                        self.lbl_ai_assist_status.setText(f"{EReceiptGroup.UST_VA.value} erkannt")
                        self.lbl_ai_assist_status.setStyleSheet("color: green;")
                    else:
                        self.is_wrong_receipt_type = True
                        self.lbl_ai_assist_status.setText(f"{EReceiptGroup.UST_VA.value} ist keine {'Einnahme' if is_income else 'Ausgabe'}.")
                        self.lbl_ai_assist_status.setStyleSheet("color: red;")
                elif is_german and is_ust(file_path):
                    data = import_ust(file_path, is_income=is_income)
                    if data:
                        self.data = data
                        self.lbl_ai_assist_status.setText(f"{EReceiptGroup.UST.value} erkannt")
                        self.lbl_ai_assist_status.setStyleSheet("color: green;")
                    else:
                        self.is_wrong_receipt_type = True
                        self.lbl_ai_assist_status.setText(f"{EReceiptGroup.UST.value} ist keine {'Einnahme' if is_income else 'Ausgabe'}.")
                        self.lbl_ai_assist_status.setStyleSheet("color: red;")
                elif is_zugferd(file_path):
                    data = import_zugferd(file_path, is_income=is_income, company=company,
                                          income_group=company_default[ECompanyFields.INCOME_GROUP],
                                          expenditure_group=company_default[ECompanyFields.EXPENDITURE_GROUP])
                    if data:
                        self.data = data
                        self.lbl_ai_assist_status.setText("ZUGFeRD erkannt")
                        self.lbl_ai_assist_status.setStyleSheet("color: green;")
                    else:
                        self.lbl_ai_assist_status.setText("ZUGFeRD konnte nicht automatisch importiert werden.")
                        self.lbl_ai_assist_status.setStyleSheet("color: red;")
        elif is_xinvoice(file_path):
            data = import_xinvoice(file_path, is_income=is_income, company=company,
                                   income_group=company_default[ECompanyFields.INCOME_GROUP],
                                   expenditure_group=company_default[ECompanyFields.EXPENDITURE_GROUP])
            if data:
                self.data = data
                self.lbl_ai_assist_status.setText("XRechnung erkannt")
                self.lbl_ai_assist_status.setStyleSheet("color: green;")
            else:
                self.lbl_ai_assist_status.setText("XRechnung konnte nicht automatisch importiert werden.")
                self.lbl_ai_assist_status.setStyleSheet("color: red;")
        elif file_path.lower().endswith(XML_TYPE.lower()):
            self.lbl_ai_assist_status.setText("Diese XML ist keine lesbare E-Rechnung.")
            self.lbl_ai_assist_status.setStyleSheet("color: red;")

    def show_import_warnings(self, xml_content: bytes) -> None:
        """!
        @brief Show if a new e-invoice can not be recorded unchanged, e.g. a credit note or a foreign currency.
        @param xml_content : XML content of the e-invoice.
        """
        is_income = self.receipt_type == EReceiptType.INCOME
        self.credit_warning, self.currency_warning, self.prepaid_warning = get_import_warnings(xml_content, is_income, self.ui.tab_settings.company_data)
        self.imported_gross = self.data[EReceiptFields.GROSS_AMOUNT] if self.data else None
        warnings = [warning for warning in (self.credit_warning, self.currency_warning, self.prepaid_warning) if warning]
        if warnings:
            self.show_error("\n".join(warnings))

    def open_xml_warnings(self) -> None:
        """!
        @brief Open a dialog showing XML validation warnings.
        """
        QMessageBox.warning(self, "XML-Warnungen", self.xml_warnings)

    def show_doc_view(self, doc_view: EDocView, persist: bool = True) -> None:
        """!
        @brief Switch between PDF and XML document views.
        @param doc_view : The selected document view.
        @param persist : Persist last state.
        """
        if self.ui.model.theme_manager.is_light_theme():
            active_fg = "white"
            active_bg = "#007BFF"
            inactive_fg = "#555555"
            inactive_bg = "#e0e0e0"
        else:
            active_fg = "black"
            active_bg = "#3399FF"
            inactive_fg = "#bbbbbb"
            inactive_bg = "#2e2e2e"
        match doc_view:
            case EDocView.PDF:
                self.doc_view.setCurrentIndex(EDocView.PDF)
                self.btn_view_pdf.setStyleSheet(f"color: {active_fg}; background-color: {active_bg};")
                self.btn_view_xml.setStyleSheet(f"color: {inactive_fg}; background-color: {inactive_bg};")
                self.update_pdf_page()
            case EDocView.XML:
                self.doc_view.setCurrentIndex(EDocView.XML)
                self.btn_view_xml.setStyleSheet(f"color: {active_fg}; background-color: {active_bg};")
                self.btn_view_pdf.setStyleSheet(f"color: {inactive_fg}; background-color: {inactive_bg};")
                self.hide_page_navigation()
            case _:
                log.warning("Invalid doc view %s", doc_view)
        if persist:
            write_last_doc_view(doc_view)

    def get_ai_trade_partner(self, ai_data: InvoiceData) -> str:
        """!
        @brief Get the trade partner of a detected invoice. This is the buyer for incomes and the seller for expenditures.
               For credit notes it is the other way round, the own company is never the trade partner then.
        @param ai_data : Detected invoice data.
        @return name of the trade partner, empty if not detected.
        """
        is_income = self.receipt_type == EReceiptType.INCOME
        trade_partner = ai_data.buyer_name if is_income else ai_data.seller_name
        other_party = ai_data.seller_name if is_income else ai_data.buyer_name
        if other_party and is_own_company({"name": trade_partner, "vatId": ""}, self.ui.tab_settings.company_data):
            trade_partner = other_party
        return trade_partner

    def set_detected_data(self, ai_data: InvoiceData) -> None:
        """!
        @brief Fill detected invoice data into the dialog fields. The file name is used for a date or description that has not been detected.
               Fields are only updated if the user has not manually entered data yet.
        @param ai_data : Detected invoice data.
        """
        if ai_data is not None:
            # invoice number
            if ai_data.invoice_number and not self.le_invoice_number.text():
                self.le_invoice_number.setText(ai_data.invoice_number)
            # invoice date and description
            self.set_file_name_data(ai_data.invoice_date, ai_data.description)
            # trade partner
            trade_partner = self.get_ai_trade_partner(ai_data)
            if trade_partner and not self.pte_trade_partner.toPlainText():
                self.pte_trade_partner.setPlainText(trade_partner)
            # gross and net: block signals to prevent gross_changed() from overwriting net with default tax rate
            self.dsb_gross.blockSignals(True)
            self.dsb_net.blockSignals(True)
            if ai_data.gross_amount and not self.dsb_gross.value():
                self.dsb_gross.setValue(ai_data.gross_amount)
            if ai_data.net_amount and not self.dsb_net.value():
                self.dsb_net.setValue(ai_data.net_amount)
            self.dsb_gross.blockSignals(False)
            self.dsb_net.blockSignals(False)
            if ai_data.gross_amount and ai_data.net_amount:
                self.is_gross_changed = True
                self.is_net_changed = True
            elif ai_data.gross_amount and not self.dsb_net.value():
                self.gross_changed()  # calculate the missing net amount
            elif ai_data.net_amount and not self.dsb_gross.value():
                self.net_changed()  # calculate the missing gross amount
            self.set_vat_rate()
            # currency: only relevant if the detected amount is used
            if ai_data.gross_amount and (self.dsb_gross.value() == round_amount(ai_data.gross_amount)):
                self.currency_warning = get_currency_warning(ai_data.currency)
                if self.currency_warning:
                    self.imported_gross = self.dsb_gross.value()
                    self.show_error(self.currency_warning)
        if ai_data == EMPTY_INVOICE_DATA:
            self.lbl_ai_assist_status.setText("Keine Rechnungsdaten erkannt")
            self.lbl_ai_assist_status.setStyleSheet("color: orange;")
        else:
            self.lbl_ai_assist_status.setText("Erkennung abgeschlossen")
            self.lbl_ai_assist_status.setStyleSheet("color: green;")

    def show_ai_error(self, error_text: str) -> None:
        """!
        @brief Show that the AI detection failed and use the file name instead.
        @param error_text : Error message to display.
        """
        super().show_ai_error(error_text)
        self.set_file_name_data()

    def gross_changed(self) -> None:
        """!
        @brief Callback triggered when the gross amount changes. Updates the VAT rate and calculates the net amount if it has not been set yet.
        """
        gross_amount = self.dsb_gross.value()
        self.is_gross_changed = True
        if not self.is_net_changed:
            if (self.receipt_type == EReceiptType.INCOME) and self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.SMALL_BUSINESS_REGULATION]:
                net = gross_amount  # income for small business regulation is net = gross
            else:
                net = round_amount(gross_amount / (1 + (self.default_tax_rate / 100)))
            self.dsb_net.setValue(net)
            self.is_net_changed = False
        self.set_vat_rate()

    def net_changed(self) -> None:
        """!
        @brief Callback triggered when the net amount changes. Updates the VAT rate and calculates the gross amount if it has not been set yet.
        """
        net_amount = self.dsb_net.value()
        self.is_net_changed = True
        if not self.is_gross_changed:
            if (self.receipt_type == EReceiptType.INCOME) and self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.SMALL_BUSINESS_REGULATION]:
                gross = net_amount  # income for small business regulation is net = gross
            else:
                gross = round_amount(net_amount * (1 + (self.default_tax_rate / 100)))
            self.dsb_gross.setValue(gross)
            self.is_gross_changed = False
        self.set_vat_rate()

    def set_vat_rate(self) -> None:
        """!
        @brief Calculate and update the VAT rate based on gross and net amounts.
        """
        gross = self.dsb_gross.value()
        net = self.dsb_net.value()
        vat_rate = calc_vat_rate(gross, net, self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.TAX_RATES])
        self.le_tax_rate.setText(str(vat_rate).replace(".", ","))

    def on_paid_changed(self, state: bool) -> None:
        """!
        @brief Update visibility of payment-related fields based on paid state.
        @param state : Paid state.
        """
        if state:
            self.de_payment_date.show()
            self.lbl_payment_date.show()
            self.cb_cash.show()
            self.lbl_cash.show()
        else:
            self.de_payment_date.hide()
            self.lbl_payment_date.hide()
            self.cb_cash.hide()
            self.lbl_cash.hide()

    def on_invoice_date_changed(self, date: QDate) -> None:
        """!
        @brief Callback for when the invoice date is changed; may adjust the payment date.
        @param date : New invoice date.
        """
        if not self.is_payment_date_changed:
            self.is_payment_date_auto_change = True
            self.de_payment_date.setDate(date)  # no callback if the date is the same
            self.is_payment_date_auto_change = False

    def on_payment_date_changed(self, _date: QDate) -> None:
        """!
        @brief Callback for when the payment date is changed.
        @param _date : New payment date.
        """
        if not self.is_payment_date_auto_change:
            self.is_payment_date_changed = True

    def get_default_group(self) -> str:
        """!
        @brief Get the default group of the company for the receipt type.
        @return default group.
        """
        company_default = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD]
        match self.receipt_type:
            case EReceiptType.INCOME:
                group = company_default[ECompanyFields.INCOME_GROUP]
            case EReceiptType.EXPENDITURE:
                group = company_default[ECompanyFields.EXPENDITURE_GROUP]
            case _:
                group = ""
        return str(group)

    def get_groups(self) -> list[str]:
        """!
        @brief Get all groups that can be selected.
        @return predefined groups, groups of the company and the default group.
        """
        groups = [str(group.value) for group in PREDEFINED_RECEIPT_GROUPS]
        groups += self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.GROUPS]
        groups.append(self.get_default_group())
        return groups

    def get_receipts(self) -> list[dict[EReceiptFields, Any]]:
        """!
        @brief Get the existing receipts of the same type.
        @return incomes or expenditures.
        """
        return self.ui.tab_income.receipts if (self.receipt_type == EReceiptType.INCOME) else self.ui.tab_expenditure.receipts

    def suggest_group(self) -> None:
        """!
        @brief Use the group of the last receipt with the same trade partner, otherwise the default group.
               A group that has been selected by the user or detected in the file is kept.
        """
        if self.combo_group.currentText() in ("", self.auto_group):
            self.auto_group = find_last_group(self.get_receipts(), self.pte_trade_partner.toPlainText()) or self.get_default_group()
            set_combo_text(self.combo_group, self.auto_group)

    def delete_clicked(self) -> None:
        """!
        @brief Mark the current receipt for deletion and close dialog to release file lock.
        """
        if self.uid is not None:
            if self.confirm_delete("Beleg", has_file=True):
                self._is_delete_pending = True
                self.close_without_question()
        else:
            log.warning("Delete file clicked without UID")

    def save_clicked(self) -> None:
        """!
        @brief Save the current receipt data after validation, skipping the write when nothing changed.
        """
        is_valid = self.apply_input() and self.confirm_save(self.get_save_warnings())
        if is_valid:
            if self.data is None:
                log.warning("Save file clicked without data")
            else:
                is_saved = True
                if is_json_data_changed(self.original_data, self.data):
                    match self.receipt_type:
                        case EReceiptType.INCOME:
                            is_saved = self.try_save(partial(add_income, self.ui.model.data_path, self.ui.model.is_git_add_enabled, self.data, self.uid, self.file_path))
                        case EReceiptType.EXPENDITURE:
                            is_saved = self.try_save(partial(add_expenditure, self.ui.model.data_path, self.ui.model.is_git_add_enabled, self.data, self.uid, self.file_path))
                        case _:
                            pass
                    status = "erfasst" if self.uid is None else "gespeichert"
                else:
                    status = "unverändert"  # unchanged receipt: do not create a new version
                if is_saved:
                    self.ui.set_status(f"{self.receipt_type.value} {status}")
                    self.close_without_question()

    def is_net_missing(self, receipt: dict[EReceiptFields, Any]) -> bool:
        """!
        @brief Check if only the net amount of a receipt is missing.
        @param receipt : receipt data.
        @return True if there is a gross amount without net amount.
        """
        return bool(receipt[EReceiptFields.GROSS_AMOUNT]) and not receipt[EReceiptFields.NET_AMOUNT]

    def get_save_warnings(self) -> list[str]:
        """!
        @brief Check for a missing gross or net amount, an invoice or payment date in the future and for another receipt with the same invoice number
               or without number but with the same trade partner, date and amount.
               The trade partner has to match too for expenditures, because different suppliers can use the same number.
               The warnings of an imported invoice (credit note, foreign currency, partial payments) are included too.
               An existing receipt is only checked for values that have been changed.
        @return warnings, empty if there is nothing conspicuous.
        """
        warnings = []
        if self.data is not None:
            original = self.original_data if (self.uid is not None) else None
            if not self.data[EReceiptFields.GROSS_AMOUNT] and ((original is None) or original[EReceiptFields.GROSS_AMOUNT]):
                warnings.append("Es ist kein Betrag eingetragen (0,00 €).")
            if self.is_net_missing(self.data) and ((original is None) or not self.is_net_missing(original)):
                warnings.append("Der Nettobetrag ist 0,00 €. Damit zählt der ganze Bruttobetrag als Umsatzsteuer.")
            if self.credit_warning:
                warnings.append(self.credit_warning)
            if self.data[EReceiptFields.GROSS_AMOUNT] == self.imported_gross:  # the amount has not been corrected
                warnings += [warning for warning in (self.currency_warning, self.prepaid_warning) if warning]
            invoice_date = self.data[EReceiptFields.INVOICE_DATE]
            if (self.de_invoice_date.date() > QDate.currentDate()) and ((original is None) or (original[EReceiptFields.INVOICE_DATE] != invoice_date)):
                warnings.append(f"Das Rechnungsdatum liegt in der Zukunft ({invoice_date}).")
            payment_date = self.data[EReceiptFields.PAYMENT_DATE]
            is_future_payment = bool(payment_date) and (self.de_payment_date.date() > QDate.currentDate())
            if is_future_payment and ((original is None) or (original[EReceiptFields.PAYMENT_DATE] != payment_date)):
                warnings.append(f"Das Zahlungsdatum liegt in der Zukunft ({payment_date}).")
            is_income = self.receipt_type == EReceiptType.INCOME
            duplicate = None
            compared_fields = [EReceiptFields.INVOICE_NUMBER] if is_income else [EReceiptFields.INVOICE_NUMBER, EReceiptFields.TRADE_PARTNER]
            if (original is None) or any(normalize_text(self.data[field]) != normalize_text(original[field]) for field in compared_fields):
                trade_partner = None if is_income else self.data[EReceiptFields.TRADE_PARTNER]
                duplicate = find_duplicate_receipt(self.get_receipts(), self.data[EReceiptFields.INVOICE_NUMBER], trade_partner, self.uid)
                if duplicate is not None:
                    warnings.append(f"Es gibt schon einen Beleg mit dieser Rechnungsnummer: {get_receipt_title(duplicate)}.")
            compared_fields = [EReceiptFields.INVOICE_NUMBER, EReceiptFields.TRADE_PARTNER, EReceiptFields.INVOICE_DATE, EReceiptFields.GROSS_AMOUNT]
            if (duplicate is None) and ((original is None) or any(self.data[field] != original[field] for field in compared_fields)):
                duplicate = find_similar_receipt(self.get_receipts(), self.data, self.uid)
                if duplicate is not None:
                    warnings.append(f"Es gibt schon einen Beleg mit gleichem Handelspartner, Datum und Betrag: {get_receipt_title(duplicate)}.")
        return warnings

    def apply_input(self) -> bool:
        """!
        @brief Validate and set receipt data from dialog fields.
        @return True if data is valid and can be saved, False otherwise.
        """
        self.clear_error()
        is_valid = False
        trade_partner = self.pte_trade_partner.toPlainText().strip()
        description = self.pte_description.toPlainText().strip()
        attachment = self.data.get(EReceiptFields.ATTACHMENT) if (self.data is not None) else None
        gross_amount = self.dsb_gross.value()
        if gross_amount % 1 == 0:
            gross_amount = int(gross_amount)
        net_amount = self.dsb_net.value()
        if net_amount % 1 == 0:
            net_amount = int(net_amount)
        # reset sheet style before set new
        self.pte_trade_partner.setStyleSheet("border: 1px solid palette(dark);")
        self.pte_description.setStyleSheet("border: 1px solid palette(dark);")
        self.dsb_gross.setStyleSheet("border: 1px solid palette(dark);")
        self.dsb_net.setStyleSheet("border: 1px solid palette(dark);")
        if not self.check_receipt_dates():
            log.debug("Receipt has an invalid date")
        elif net_amount > gross_amount:
            self.dsb_gross.setStyleSheet("border: 2px solid red;")
            self.dsb_net.setStyleSheet("border: 2px solid red;")
            self.show_error("Nettobetrag darf Bruttobetrag nicht übersteigen.")
        elif trade_partner or description:
            self.data = copy.deepcopy(RECEIPT_TEMPLATE)
            self.data[EReceiptFields.TRADE_PARTNER] = trade_partner
            self.data[EReceiptFields.DESCRIPTION] = description
            self.data[EReceiptFields.INVOICE_NUMBER] = self.le_invoice_number.text().strip()
            self.data[EReceiptFields.INVOICE_DATE] = self.de_invoice_date.date().toString(QT_DATE_FORMAT)
            self.data[EReceiptFields.DELIVERY_DATE] = self.le_delivery_date.text().strip()
            self.data[EReceiptFields.GROSS_AMOUNT] = gross_amount
            self.data[EReceiptFields.NET_AMOUNT] = net_amount
            if self.cb_paid.isChecked():
                self.data[EReceiptFields.PAYMENT_DATE] = self.de_payment_date.date().toString(QT_DATE_FORMAT)
                self.data[EReceiptFields.CASH] = self.cb_cash.isChecked()
            else:
                self.data[EReceiptFields.PAYMENT_DATE] = ""
                self.data[EReceiptFields.CASH] = False
            self.data[EReceiptFields.COMMENT] = self.pte_comment.toPlainText().strip()
            self.data[EReceiptFields.GROUP] = self.combo_group.currentText().strip()
            self.data[EReceiptFields.ATTACHMENT] = attachment
            is_valid = True
        else:
            self.pte_trade_partner.setStyleSheet("border: 2px solid red;")
            self.pte_description.setStyleSheet("border: 2px solid red;")
            self.show_error("Weder Handelspartner noch Beschreibung vorhanden.")
        return is_valid
