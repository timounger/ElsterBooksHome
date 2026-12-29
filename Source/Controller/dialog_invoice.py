"""!
********************************************************************************
@file   dialog_invoice.py
@brief  Dialog for creating invoices.
********************************************************************************
"""

import os
import logging
from collections.abc import Callable
from typing import Any, TYPE_CHECKING

from PyQt6 import QtWidgets
from PyQt6.QtCore import QDate, Qt
from PyQt6.QtGui import QIcon, QPixmap, QAction
from PyQt6.QtWidgets import QWidget, QDialog, QFileDialog, QVBoxLayout, QPushButton, QHBoxLayout, QMessageBox, QDateEdit

from Source.version import APP_NAME
from Source.Util.app_data import EInvoiceOption, ETheme, ICON_EXCEL_LIGHT, ICON_EXCEL_DARK, ICON_SEARCH_LIST_LIGHT, ICON_SEARCH_LIST_DARK, \
    ICON_CROSS_RED, ICON_ARROW_UP_LIGHT, ICON_ARROW_UP_DARK, ICON_ARROW_DOWN_LIGHT, ICON_ARROW_DOWN_DARK, \
    ICON_PDF_LIGHT, ICON_PDF_DARK, ICON_XML_LIGHT, ICON_XML_DARK, ICON_ZUGFERD_LIGHT, ICON_ZUGFERD_DARK, thread_dialog, \
    write_invoice_option, read_invoice_option, write_qr_code_settings, read_qr_code_settings, load_plugins, function_accepts_params, \
    read_beverage_mode, read_record_income, write_record_income
from Source.Views.dialogs.dialog_invoice_general_ui import Ui_DialogInvoice
from Source.Views.widgets.invoice_data_ui import Ui_InvoiceData
from Source.Views.widgets.invoice_item_data_ui import Ui_InvoiceItemData
from Source.Views.widgets.invoice_discounts_data_ui import Ui_InvoiceDiscountsData
from Source.Views.widgets.invoice_surcharges_data_ui import Ui_InvoiceSurchargesData
from Source.Views.widgets.invoice_tax_data_ui import Ui_InvoiceTaxData
from Source.Model.company import ECompanyFields, LOGO_PNG_PATH, COMPANY_BOOKING_FIELD, \
    COMPANY_ADDRESS_FIELD, COMPANY_CONTACT_FIELD, COMPANY_PAYMENT_FIELD, COMPANY_DEFAULT_FIELD
from Source.Model.contacts import EContactFields, CONTACT_CONTACT_FIELD, CONTACT_ADDRESS_FIELD
from Source.Model.article import EArticleFields
from Source.Model.general_invoice import create_general_invoice, DIRECT_DEBIT_CODE
from Source.Model.invoice_number import InvoiceNumber
from Source.Model.data_handler import COUNTRY_GERMANY, CURRENCY_EURO, get_libre_office_path, IMAGE_FILE_TYPES, NO_TAX_RATE, INVOICE_TEMPLATE_FILE_TYPES, \
    QT_DATE_FORMAT, QT_DATE_FORMAT_XML, JSON_FILE_TYPES, read_json_file, write_json_file, convert_to_de_amount, get_file_error_text, open_file, \
    PDF_TYPE, XML_TYPE, JSON_TYPE, INVOICE_FILE_EXTENSIONS, EReceiptFields, get_price_decimals, \
    MIN_PRICE_DECIMALS, MAX_PRICE_DECIMALS, round_amount
from Source.Model.ZUGFeRD.drafthorse_data import INVOICE_TYPE, CURRENCY, COUNTRY_CODE, PAYMENT_METHOD, \
    VAT_CODE, UNIT, ALLOWANCE_REASON_CODE, CHARGE_REASON_CODE, EXEMPTION_REASON_CODE
from Source.Model.ZUGFeRD.drafthorse_invoice import write_customer_to_json, write_company_to_json, fill_invoice_data, OUTSIDE_TAX_VAT_CODE, SMALL_BUSINESS_VAT_CODE
from Source.Model.ZUGFeRD.drafthorse_import import set_spin_box_read_only, set_combo_box_items, set_line_edit_read_only, \
    set_combo_box_value, set_combo_box_read_only, is_zugferd, extract_xml_from_pdf, is_xinvoice, read_xml_file, set_date_optional, is_credit_note
from Source.Model.ZUGFeRD.drafthorse_convert import get_vat_key, prepare_template, TemplateError
from Source.Model.ZUGFeRD.ubl_convert import convert_invoice_to_json
from Source.Controller.dialog_article import ArticleSelectDialog
from Source.Controller.deposit_widget import DepositWidget
from Source.Controller.input_dialog import disable_wheel, ask_despite_warnings, confirm_invoice
from Source.Controller.customer_dialog import CustomerDialog
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

WINDOW_SETTINGS_NAME = "invoice_"  # name to store size and position of the dialog
MAX_POSITIONS = 100
IMPORT_AMOUNT_TOLERANCE = 0.05  # allowed difference to the total of an imported template, caused by rounding
DEPOSIT_POSITION_NAME = "Pfand-Ausgleich"
DEPOSIT_TAX_RATE = 19  # in percent
DEPOSIT_QUANTITY_UNIT = "H87"
DEFAULT_INVOICE_TYPE = "380"
CREDIT_TITLE = "Gutschrift"
INVOICE_TITLES = {"381": CREDIT_TITLE, "389": CREDIT_TITLE}  # invoice types whose title differs from their name in the list
MISSING_TAX_ID = "KEINE"  # written to templates by former versions if there is no tax ID
REASON_VAT_CODES = ("E", "AE", "K", "G", "O")  # tax categories that require a reason in an e-invoice
TRANSFER_PAYMENT_CODES = ("30", "58")  # payment methods that require an IBAN in an e-invoice
SMALL_BUSINESS_REASON = "Kein Ausweis von Umsatzsteuer, da Kleinunternehmer gemäß § 19 UStG."
BUYER_FIELD_PREFIXES = ("le_buyer_", "combo_buyer_")
# fields that are not changed by the import of a template
IMPORT_KEPT_FIELDS = ("combo_contact_template", "le_invoice_number", "de_invoice_date", "de_due_date", "sb_due_days", "de_delivery_date",
                      "de_billing_period_start", "de_billing_period_end", "cb_billing_period", "le_buyer_reference", "le_project_number",
                      "le_contract_number", "le_order_number", "le_sales_order_number", "le_payment_purpose", "pte_payment_terms")


def add_icon(action: QAction, icon: str) -> None:
    """!
    @brief Assign an icon to an action.
    @param action : Target QAction.
    @param icon : Path to icon file.
    """
    image = QIcon()
    image.addPixmap(QPixmap(icon), QIcon.Mode.Normal, QIcon.State.Off)
    action.setIcon(image)


def config_create_btn(dialog: Any) -> None:
    """!
    @brief Configure the button to create the invoice and its menu with the output formats.
    @param dialog : Parent dialog instance.
    """
    generate_pdf = os.path.isfile(get_libre_office_path())

    format_menu = QtWidgets.QMenu(dialog)
    dialog.btn_create.setMenu(format_menu)

    dialog.action_create_excel = format_menu.addAction(EInvoiceOption.EXCEL)
    add_icon(dialog.action_create_excel, ICON_EXCEL_LIGHT if dialog.ui.model.theme_manager.is_light_theme() else ICON_EXCEL_DARK)

    if generate_pdf:
        dialog.action_create_pdf = format_menu.addAction(EInvoiceOption.PDF)
        add_icon(dialog.action_create_pdf, ICON_PDF_LIGHT if dialog.ui.model.theme_manager.is_light_theme() else ICON_PDF_DARK)

    dialog.action_create_xml = format_menu.addAction(EInvoiceOption.XML)
    add_icon(dialog.action_create_xml, ICON_XML_LIGHT if dialog.ui.model.theme_manager.is_light_theme() else ICON_XML_DARK)

    if generate_pdf:
        dialog.action_create_zugferd = format_menu.addAction(EInvoiceOption.ZUGFERD)
        add_icon(dialog.action_create_zugferd, ICON_ZUGFERD_LIGHT if dialog.ui.model.theme_manager.is_light_theme() else ICON_ZUGFERD_DARK)

    # set last invoice option
    last_invoice_option = read_invoice_option()
    if generate_pdf:
        match last_invoice_option:  # set invoice option from last session
            case EInvoiceOption.EXCEL:
                dialog.btn_create.setDefaultAction(dialog.action_create_excel)
            case EInvoiceOption.PDF:
                dialog.btn_create.setDefaultAction(dialog.action_create_pdf)
            case EInvoiceOption.XML:
                dialog.btn_create.setDefaultAction(dialog.action_create_xml)
            case EInvoiceOption.ZUGFERD:
                dialog.btn_create.setDefaultAction(dialog.action_create_zugferd)
            case _:
                log.error("Invalid invoice option: %s", last_invoice_option)
    else:
        match last_invoice_option:  # set invoice option from last session
            case EInvoiceOption.EXCEL:
                dialog.btn_create.setDefaultAction(dialog.action_create_excel)
            case EInvoiceOption.XML:
                dialog.btn_create.setDefaultAction(dialog.action_create_xml)
            case _:
                dialog.btn_create.setDefaultAction(dialog.action_create_excel)  # default if PDF generation is not possible

    # set border of button
    match dialog.ui.model.theme_manager.active_theme:
        case ETheme.LIGHT:
            dialog.btn_create.setStyleSheet(
                f"{dialog.btn_create.styleSheet()}"
                "QToolButton{border-width: 1px; border-style: solid; border-color: #DADCE0;} QToolButton::menu-button{border-width: 1px; border-style: solid; border-color: #DADCE0;}")
        case ETheme.DARK:
            dialog.btn_create.setStyleSheet(
                f"{dialog.btn_create.styleSheet()}"
                "QToolButton{border-width: 1px; border-style: solid; border-color: #3F4042;} QToolButton::menu-button{border-width: 1px; border-style: solid; border-color: #3F4042;}")
        case _:
            dialog.btn_create.setStyleSheet("border: 1px solid palette(dark);")

    if dialog.action_create_excel is not None:
        dialog.action_create_excel.triggered.connect(lambda: dialog.create_invoice(EInvoiceOption.EXCEL))
    if dialog.action_create_xml is not None:
        dialog.action_create_xml.triggered.connect(lambda: dialog.create_invoice(EInvoiceOption.XML))
    if generate_pdf:
        if dialog.action_create_pdf is not None:
            dialog.action_create_pdf.triggered.connect(lambda: dialog.create_invoice(EInvoiceOption.PDF))
        if dialog.action_create_zugferd is not None:
            dialog.action_create_zugferd.triggered.connect(lambda: dialog.create_invoice(EInvoiceOption.ZUGFERD))


def finish_invoice(ui: "MainWindow", file_path: str, is_record_income: bool, show_error: Callable[[str], None]) -> bool:
    """!
    @brief Record a created invoice as income if desired and open the file in the default application.
           The file is opened last, otherwise its window would cover the dialog to record the income.
    @param ui : main window.
    @param file_path : path of the created invoice.
    @param is_record_income : True to record the invoice as income.
    @param show_error : function to show an error in the dialog of the invoice.
    @return True if the user has saved the income.
    """
    is_recorded = False
    absolute_path = os.path.abspath(file_path)
    if is_record_income:
        if file_path.lower().endswith(tuple(INVOICE_FILE_EXTENSIONS)):
            last_path = ui.model.get_last_path()
            known_uids = {income[EReceiptFields.ID] for income in ui.tab_income.receipts}
            ui.tab_income.new_income(absolute_path)
            is_recorded = any(income[EReceiptFields.ID] not in known_uids for income in ui.tab_income.receipts)
            ui.model.set_last_path(last_path)  # keep the folder of the user for the next file selection
        else:
            ui.set_status("Excel-Rechnungen können nicht als Einnahme erfasst werden.", highlight=True)
    error_text = open_file(absolute_path)
    if error_text:
        show_error(f"Rechnung wurde erstellt. {error_text}")
    return is_recorded


class InvoiceDialog(CustomerDialog, Ui_DialogInvoice):
    """!
    @brief Dialog for creating and editing invoices.
    @param ui : main window.
    @param uid : UID of the selected contact (optional).
    """
    option_fields = ("cb_extended", "cb_qr_code", "cb_record_income")

    def __init__(self, ui: "MainWindow", uid: str | None = None, *args: Any, **kwargs: Any) -> None:  # pylint: disable=keyword-arg-before-vararg
        super().__init__(parent=ui, *args, **kwargs)  # type: ignore
        self.setupUi(self)
        self.setMinimumWidth(960)
        self.setMinimumHeight(500)
        self.setWindowFlags(Qt.WindowType.Window)  # set all window buttons (e.g max window size)
        self.setWindowTitle("Rechnung erstellen")
        self.ui = ui
        self.is_due_days_fixed = True  # True=due days are kept if the invoice date changes; False=due date was entered and is kept
        self.invoice_number = InvoiceNumber(ui)
        self.auto_invoice_number = ""  # last number that was set automatically, to keep a number entered by the user
        self.auto_invoice_title = ""  # last title that was set automatically, to keep a title entered by the user
        self.item_widgets: list[Ui_InvoiceItemData] = []
        self.discount_widgets: list[Ui_InvoiceDiscountsData] = []
        self.surcharge_widgets: list[Ui_InvoiceSurchargesData] = []
        self.tax_widgets: list[Ui_InvoiceTaxData] = []
        self.tax_keys: list[str] = []  # tax category and rate of each tax widget

        # select customer data
        self.customer = None
        self.default_uid = uid
        self._ui_invoice_data: Ui_InvoiceData | None = None
        self.is_price_update_locked = False
        self.is_due_date_update_locked = False
        self.is_small_business = bool(self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.SMALL_BUSINESS_REGULATION])
        self.default_vat_code = SMALL_BUSINESS_VAT_CODE if self.is_small_business else "S"
        if self.is_small_business:
            self.default_tax_rate = NO_TAX_RATE
        else:
            self.default_tax_rate = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.TAX_RATES][0]
        self.default_payment_days = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.PAYMENT_DAYS]
        self.default_payment_purpose = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.PAYMENT_PURPOSE]
        # items
        self.item_gross_changed: list[bool] = []  # same order as item_widgets. True=gross changed; False=net changed
        # discounts
        self.discount_percent_changed = [False] * MAX_POSITIONS  # True=percent changed; False=net changed
        self.discount_layout: QVBoxLayout
        self.btn_add_discount = QPushButton("Nachlass hinzufügen")
        self.btn_remove_discount = QPushButton("Nachlass entfernen")
        self.discount_button_layout = QHBoxLayout()
        self.discount_button_layout.addWidget(self.btn_add_discount)
        self.discount_button_layout.addWidget(self.btn_remove_discount)
        # surcharges
        self.surcharge_percent_changed = [False] * MAX_POSITIONS  # True=percent changed; False=net changed
        self.surcharge_layout: QVBoxLayout
        self.btn_add_surcharge = QPushButton("Zuschlag hinzufügen")
        self.btn_remove_surcharge = QPushButton("Zuschlag entfernen")
        self.surcharge_button_layout = QHBoxLayout()
        self.surcharge_button_layout.addWidget(self.btn_add_surcharge)
        self.surcharge_button_layout.addWidget(self.btn_remove_surcharge)
        # tax
        self.tax_layout: QVBoxLayout
        thread_dialog(self)

    @property
    def ui_invoice_data(self) -> Ui_InvoiceData:
        """!
        @brief Access invoice data UI, asserting it has been initialized.
        @return Invoice data UI instance.
        """
        assert self._ui_invoice_data is not None
        return self._ui_invoice_data

    @ui_invoice_data.setter
    def ui_invoice_data(self, value: Ui_InvoiceData) -> None:
        """!
        @brief Set the invoice data UI.
        @param value : Invoice data UI instance.
        """
        self._ui_invoice_data = value

    def show_dialog(self) -> None:
        """!
        @brief Initialize and display the invoice dialog modally.
        """
        self.ui.model.theme_manager.apply_dialog_theme(self)

        config_create_btn(self)

        # empty Widget as Container
        container_widget = QtWidgets.QWidget()
        # build Ui in Container
        self.ui_invoice_data = Ui_InvoiceData()
        self.ui_invoice_data.setupUi(container_widget)
        # Set Container als Content of ScrollArea
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(container_widget)
        # to add BT label in UI designer
        #  <span style="font-size:7pt; color: grey;">(BT-x)</span>

        # add item widget
        self.item_widgets.clear()
        self.item_gross_changed.clear()
        # Add item button
        self.ui_invoice_data.btn_add_item.clicked.connect(self.add_item)
        self.ui_invoice_data.btn_remove_item.clicked.connect(self.remove_item)
        self.ui_invoice_data.btn_remove_item.setEnabled(False)
        # add discount widget
        self.discount_widgets.clear()
        existing_layout = self.ui_invoice_data.groupBox_7_discounts.layout()
        if existing_layout is None:
            self.discount_layout = QVBoxLayout(self.ui_invoice_data.groupBox_7_discounts)
            self.ui_invoice_data.groupBox_7_discounts.setLayout(self.discount_layout)
        else:
            assert isinstance(existing_layout, QVBoxLayout)
            self.discount_layout = existing_layout
        # Add discount button
        self.discount_layout.addLayout(self.discount_button_layout)
        self.btn_add_discount.clicked.connect(self.add_discount)
        self.btn_remove_discount.clicked.connect(self.remove_discount)
        self.btn_remove_discount.setEnabled(False)

        # add surcharges widget
        self.surcharge_widgets.clear()
        existing_layout = self.ui_invoice_data.groupBox_8_surcharges.layout()
        if existing_layout is None:
            self.surcharge_layout = QVBoxLayout(self.ui_invoice_data.groupBox_8_surcharges)
            self.ui_invoice_data.groupBox_8_surcharges.setLayout(self.surcharge_layout)
        else:
            assert isinstance(existing_layout, QVBoxLayout)
            self.surcharge_layout = existing_layout
        # Add surcharges button
        self.surcharge_layout.addLayout(self.surcharge_button_layout)
        self.btn_add_surcharge.clicked.connect(self.add_surcharge)
        self.btn_remove_surcharge.clicked.connect(self.remove_surcharge)
        self.btn_remove_surcharge.setEnabled(False)

        # add tax widget
        self.tax_widgets.clear()
        self.tax_keys.clear()
        existing_layout = self.ui_invoice_data.groupBox_9_tax.layout()
        if existing_layout is None:
            self.tax_layout = QVBoxLayout(self.ui_invoice_data.groupBox_9_tax)
            self.ui_invoice_data.groupBox_9_tax.setLayout(self.tax_layout)
        else:
            assert isinstance(existing_layout, QVBoxLayout)
            self.tax_layout = existing_layout

        # beverage dealer mode
        self.is_beverage_mode = read_beverage_mode()

        # create first item widget
        self.add_item()

        # deposit widget (only in beverage dealer mode)
        if self.is_beverage_mode:
            self._init_deposit_widget()

        # delivery time
        self.ui_invoice_data.cb_billing_period.stateChanged.connect(self.billing_period_checkbox_changed)
        self.billing_period_checkbox_changed(False)
        self.ui_invoice_data.de_billing_period_start.dateChanged.connect(lambda: self.correct_period(self.ui_invoice_data.de_billing_period_start, self.ui_invoice_data.de_billing_period_end, True))
        self.ui_invoice_data.de_billing_period_end.dateChanged.connect(lambda: self.correct_period(self.ui_invoice_data.de_billing_period_start, self.ui_invoice_data.de_billing_period_end, False))

        self.ui_invoice_data.dsb_paid_amount.valueChanged.connect(self.update_total_data)
        self.ui_invoice_data.dsb_rounding_amount.valueChanged.connect(self.update_total_data)

        self.cb_extended.clicked.connect(self.extended_mode_changed)
        self.set_default_data()
        self.extended_mode_changed()
        self.update_total_data()

        # customer
        self.init_customer_selection(self.default_uid)

        self.cb_qr_code.setChecked(read_qr_code_settings())
        self.cb_record_income.setChecked(read_record_income())

        self.btn_import.clicked.connect(self.import_btn_clicked)
        self.btn_export.clicked.connect(self.export_btn_clicked)

        self.restore_window_size(WINDOW_SETTINGS_NAME)
        self.mark_as_saved()
        self.exec()
        self.store_window_size()

    def set_default_data(self) -> None:
        """!
        @brief Initialize the dialog with default invoice data.
        """
        dialog = self.ui_invoice_data
        current_date = QDate.currentDate()

        # Rechnungsnummer (BT-1)
        dialog.le_invoice_number.setText("")  # updated by set invoice date later
        # Rechnungsdatum (BT-2)
        disable_wheel(dialog.de_invoice_date)
        dialog.de_invoice_date.setDate(current_date)
        dialog.de_invoice_date.dateChanged.connect(self.on_invoice_date_changed)
        self.on_invoice_date_changed(current_date)
        # Code für den Rechnungstyp (BT-3)
        disable_wheel(dialog.combo_invoice_type)
        set_combo_box_items(dialog.combo_invoice_type, DEFAULT_INVOICE_TYPE, INVOICE_TYPE)
        dialog.combo_invoice_type.currentIndexChanged.connect(self.invoice_type_changed)
        # Rechnungstitel
        self.invoice_type_changed()
        # Code für die Rechnungswährung (BT-5)
        disable_wheel(dialog.combo_currency)
        set_combo_box_items(dialog.combo_currency, CURRENCY_EURO, CURRENCY)
        # Fälligkeitsdatum der Zahlung (BT-9)
        disable_wheel(dialog.de_due_date)
        disable_wheel(dialog.sb_due_days)
        dialog.de_due_date.setDate(current_date.addDays(self.default_payment_days))
        dialog.sb_due_days.setValue(self.default_payment_days)
        dialog.de_due_date.dateChanged.connect(lambda: self.due_date_changed(False))
        dialog.sb_due_days.valueChanged.connect(lambda: self.due_date_changed(True))
        # Tatsächliches Lieferdatum (BT-72)
        disable_wheel(dialog.de_delivery_date)
        dialog.de_delivery_date.setDate(current_date)
        # Anfangsdatum des Rechnungszeitraums (BT-73)
        disable_wheel(dialog.de_billing_period_start)
        dialog.de_billing_period_start.setDate(current_date)
        # Enddatum des Rechnungszeitraums (BT-74)
        disable_wheel(dialog.de_billing_period_end)
        dialog.de_billing_period_end.setDate(current_date)
        # Käuferreferenz (BT-10)
        dialog.le_buyer_reference.setText("")
        # Projektnummer (BT-11)
        dialog.le_project_number.setText("")
        # Vertragsnummer (BT-12)
        dialog.le_contract_number.setText("")
        # Bestellnummer (BT-13)
        dialog.le_order_number.setText("")
        # Auftragsnummer (BT-14)
        dialog.le_sales_order_number.setText("")
        # Wareneingangsmeldung (BT-15)
        disable_wheel(dialog.de_receiving_advice_referenced_document)
        dialog.le_receiving_advice_referenced_document.setText("")
        dialog.de_receiving_advice_referenced_document.setDate(current_date)
        # Versandanzeige (BT-16)
        disable_wheel(dialog.de_despatch_advice_referenced_document)
        dialog.le_despatch_advice_referenced_document.setText("")
        dialog.de_despatch_advice_referenced_document.setDate(current_date)
        # Ausschreibung/Los (BT-17)
        dialog.le_tender_reference.setText("")
        # Objektreferenz (BT-18)
        dialog.le_object_reference.setText("")
        # Buchungskonto des Käufers (BT-19)
        dialog.le_booking_account_buyer.setText("")
        # Rechnungsreferenz (BT-25, BT-26)
        disable_wheel(dialog.de_invoice_reference)
        dialog.le_invoice_reference.setText("")  # ID (BT-25)
        dialog.de_invoice_reference.setDate(current_date)  # Datum (BT-26)
        # Freitext zur Rechnung (BT-22)
        dialog.pte_note.setPlainText("")
        # Einleitungstext
        dialog.pte_introduction_text.setPlainText("")

        company = self.ui.tab_settings.company_data
        company_address = company[COMPANY_ADDRESS_FIELD]
        company_contact = company[COMPANY_CONTACT_FIELD]
        company_payment = company[COMPANY_PAYMENT_FIELD]
        # Name des Verkäufers (BT-27)
        dialog.le_seller_company.setText(company[ECompanyFields.NAME])
        # Handelsname (BT-28)
        dialog.le_seller_trade_name.setText(company[ECompanyFields.TRADE_NAME])
        # Verkäuferkennung (BT-29)
        dialog.le_seller_identifier.setText("")  # no in company data
        # Registernummer (BT-30)
        dialog.le_seller_register_number.setText(company[ECompanyFields.TRADE_ID])
        # Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31)
        dialog.le_seller_vat_id.setText(company[ECompanyFields.VAT_ID])
        # Steuernummer des Verkäufers (BT-32)
        dialog.le_seller_tax_number.setText(company[ECompanyFields.TAX_ID])
        # WEEE-Nummer
        dialog.le_seller_weee_number.setText("")  # no in company data
        # Rechtliche Informationen (BT-33)
        dialog.pte_seller_legal_info.setPlainText(company[ECompanyFields.LEGAL_INFO])
        # seller electronic address (BT-34)
        dialog.le_seller_electronic_address.setText(company[ECompanyFields.ELECTRONIC_ADDRESS])
        # Webseite
        dialog.le_seller_website.setText(company[ECompanyFields.WEBSITE_TEXT])
        # Zeile 1 der Verkäuferanschrift (BT-35)
        dialog.le_seller_street_1.setText(company_address[ECompanyFields.STREET_1])
        # Zeile 2 der Verkäuferanschrift (BT-36)
        dialog.le_seller_street_2.setText(company_address[ECompanyFields.STREET_2])
        # Postleitzahl der Verkäuferanschrift (BT-38)
        dialog.le_seller_plz.setText(company_address[ECompanyFields.PLZ])
        # Stadt der Verkäuferanschrift (BT-37)
        dialog.le_seller_city.setText(company_address[ECompanyFields.CITY])
        # Ländercode der Verkäuferanschrift (BT-40)
        disable_wheel(dialog.combo_seller_country)
        set_combo_box_items(dialog.combo_seller_country, company_address[ECompanyFields.COUNTRY], COUNTRY_CODE)
        # Kontaktstelle des Verkäufers (BT-41)
        contact_name = " ".join(filter(None, [company_contact[ECompanyFields.FIRST_NAME].strip(), company_contact[ECompanyFields.LAST_NAME].strip()]))
        dialog.le_seller_contact_name.setText(contact_name)
        # E-Mail-Adresse der Kontaktstelle des Verkäufers (BT-43)
        dialog.le_seller_contact_mail.setText(company_contact[ECompanyFields.MAIL])
        # Telefonnummer der Kontaktstelle des Verkäufers (BT-42)
        dialog.le_seller_contact_phone.setText(company_contact[ECompanyFields.PHONE])
        # seller fax
        dialog.le_seller_contact_fax.setText("")  # no in company data
        # seller logo
        dialog.btn_seller_logo_select.clicked.connect(self.select_logo)
        logo_path = os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)
        self.select_logo(logo_path)

        # Name des Käufers (BT-44)
        dialog.le_buyer_company.setText("")
        # Handelsname (BT-45)
        dialog.le_buyer_trade_name.setText("")
        # Käuferkennung (BT-46)
        dialog.le_buyer_identifier.setText("")
        # Registernummer (BT-47)
        dialog.le_buyer_register_number.setText("")
        # Umsatzsteuer-Identifikationsnummer des Käufers (BT-48)
        dialog.le_buyer_vat_id.setText("")
        # Elektronische Adresse (BT-49)
        dialog.le_buyer_electronic_address.setText("")
        # Zeile 1 der Käuferanschrift (BT-50)
        dialog.le_buyer_street_1.setText("")
        # Zeile 2 der Käuferanschrift (BT-51)
        dialog.le_buyer_street_2.setText("")
        # Postleitzahl der Käuferanschrift (BT-53)
        dialog.le_buyer_plz.setText("")
        # Stadt der Käuferanschrift (BT-52)
        dialog.le_buyer_city.setText("")
        # Ländercode der Käuferanschrift (BT-55)
        disable_wheel(dialog.combo_buyer_country)
        set_combo_box_items(dialog.combo_buyer_country, COUNTRY_GERMANY, COUNTRY_CODE)
        # Kontaktstelle des Käufers (BT-56)
        dialog.le_buyer_contact_name.setText("")
        # E-Mail-Adresse der Kontaktstelle des Käufers (BT-58)
        dialog.le_buyer_contact_mail.setText("")
        # Telefonnummer der Kontaktstelle des Käufers (BT-57)
        dialog.le_buyer_contact_phone.setText("")

        # Code für die Zahlungsart PAYMENT_METHOD (BT-81)
        disable_wheel(dialog.combo_payment_method)
        set_combo_box_items(dialog.combo_payment_method, "58", PAYMENT_METHOD)
        # Name des Zahlungskontos (BT-85)
        dialog.le_account_holder.setText(company_payment[ECompanyFields.ACCOUNT_HOLDER])
        # Kennung des Zahlungskontos (BT-84)
        dialog.le_iban.setText(company_payment[ECompanyFields.BANK_IBAN])
        # Kennung des Zahlungsdienstleisters (BT-86)
        dialog.le_bic.setText(company_payment[ECompanyFields.BANK_BIC])
        # bank name
        dialog.le_bank_name.setText(company_payment[ECompanyFields.BANK_NAME])
        # Verwendungszweck (BT-83)
        dialog.le_payment_purpose.setText(self.default_payment_purpose)
        # Zahlungsbedingungen (BT-20)
        dialog.pte_payment_terms.setPlainText("")

        # Name des Waren- oder Dienstleistungsempfängers (BT-70)
        dialog.le_delivery_name.setText("")
        # Kennung des Lieferorts (BT-71)
        dialog.le_delivery_place_identifier.setText("")
        # Zeile 1 der Lieferanschrift (BT-75)
        dialog.le_delivery_street_1.setText("")
        # Zeile 2 der Lieferanschrift (BT-76)
        dialog.le_delivery_street_2.setText("")
        # Zeile 3 der Lieferanschrift (BT-165)
        dialog.le_delivery_addition.setText("")
        # Postleitzahl der Lieferanschrift (BT-78)
        dialog.le_delivery_plz.setText("")
        # Stadt der Lieferanschrift (BT-77)
        dialog.le_delivery_city.setText("")
        # Ländercode der Lieferanschrift (BT-80)
        disable_wheel(dialog.combo_delivery_country)
        set_combo_box_items(dialog.combo_delivery_country, COUNTRY_GERMANY, COUNTRY_CODE)
        # Region der Lieferanschrift (BT-79)
        dialog.le_delivery_region.setText("")

        # Summe der Nettobeträge aller Rechnungspositionen (BT-106)
        set_spin_box_read_only(dialog.dsb_sum_positions, 0.0)
        # Summe der Zuschläge auf Dokumentenebene (BT-108)
        set_spin_box_read_only(dialog.dsb_sum_surcharges, 0.0)
        # Summe der Abschläge auf Dokumentenebene (BT-107)
        set_spin_box_read_only(dialog.dsb_sum_discounts, 0.0)
        # Rechnungsgesamtbetrag ohne Umsatzsteuer (BT-109)
        set_spin_box_read_only(dialog.dsb_sum_net, 0.0)
        # Summe Umsatzsteuer (BT-110)
        set_spin_box_read_only(dialog.dsb_sum_vat, 0.0)
        # Rechnungsgesamtbetrag einschließlich Umsatzsteuer (BT-112)
        set_spin_box_read_only(dialog.dsb_sum_gross, 0.0)
        # Vorauszahlungsbetrag (BT-113)
        disable_wheel(dialog.dsb_paid_amount)
        dialog.dsb_paid_amount.setValue(0.0)
        # Rundungsbetrag (BT-114)
        disable_wheel(dialog.dsb_rounding_amount)
        dialog.dsb_rounding_amount.setValue(0.0)
        # Fälliger Zahlungsbetrag (BT-115)
        set_spin_box_read_only(dialog.dsb_amount_due, 0.0)

    def update_total_data(self) -> None:
        """!
        @brief Recalculate and update all invoice totals and dependent fields.
        """
        invoice_data = self.read_ui_data_to_json()
        fill_invoice_data(invoice_data)

        data_totals = invoice_data["totals"]

        discount_dialog: Ui_InvoiceDiscountsData  # declare for typing
        for discount_dialog in self.discount_widgets:
            discount_dialog.dsb_basis_amount.setValue(data_totals["itemsNetAmount"])
        surcharge_dialog: Ui_InvoiceSurchargesData  # declare for typing
        for surcharge_dialog in self.surcharge_widgets:
            surcharge_dialog.dsb_basis_amount.setValue(data_totals["itemsNetAmount"])

        self.update_tax_widgets(invoice_data)

        dialog = self.ui_invoice_data
        # Summe der Nettobeträge aller Rechnungspositionen (BT-106)
        dialog.dsb_sum_positions.setValue(data_totals["itemsNetAmount"])
        # Summe der Zuschläge auf Dokumentenebene (BT-108)
        dialog.dsb_sum_surcharges.setValue(data_totals["chargesNetAmount"])
        # Summe der Abschläge auf Dokumentenebene (BT-107)
        dialog.dsb_sum_discounts.setValue(data_totals["allowancesNetAmount"])
        # Rechnungsgesamtbetrag ohne Umsatzsteuer (BT-109)
        dialog.dsb_sum_net.setValue(data_totals["netAmount"])
        # Summe Umsatzsteuer (BT-110)
        dialog.dsb_sum_vat.setValue(data_totals["vatAmount"])
        # Rechnungsgesamtbetrag einschließlich Umsatzsteuer (BT-112)
        dialog.dsb_sum_gross.setValue(data_totals["grossAmount"])
        # Fälliger Zahlungsbetrag (BT-115)
        dialog.dsb_amount_due.setValue(data_totals["dueAmount"])

    def item_billing_period_checkbox_changed(self, state: bool, item_index: int) -> None:
        """!
        @brief Enable or disable the billing period fields for a line item.
        @param state : Checkbox state.
        @param item_index : Index of the affected item.
        """
        item_dialog: Ui_InvoiceItemData = self.item_widgets[item_index]
        item_dialog.de_item_billing_period_start.setEnabled(state)
        item_dialog.de_item_billing_period_end.setEnabled(state)
        item_dialog.lbl_item_billing_period_start.setEnabled(state)
        item_dialog.lbl_item_billing_period_end.setEnabled(state)

    def billing_period_checkbox_changed(self, state: int | bool) -> None:
        """!
        @brief Enable or disable the accounting period date fields.
        @param state : Checkbox state.
        """
        enable = bool(state)
        self.ui_invoice_data.de_billing_period_start.setEnabled(enable)
        self.ui_invoice_data.lbl_billing_period_to.setEnabled(enable)
        self.ui_invoice_data.de_billing_period_end.setEnabled(enable)

    def correct_period(self, start_field: QDateEdit, end_field: QDateEdit, is_start_changed: bool) -> None:
        """!
        @brief Move the other date of a period if it would end before it starts.
        @param start_field : Start date of the period.
        @param end_field : End date of the period.
        @param is_start_changed : True=start date was changed and is kept; False=end date was changed and is kept
        """
        if end_field.date() < start_field.date():
            if is_start_changed:
                end_field.setDate(start_field.date())
            else:
                start_field.setDate(end_field.date())

    def get_invoice_title(self) -> str:
        """!
        @brief Get the title that fits to the selected invoice type.
        @return Invoice title.
        """
        invoice_type = self.ui_invoice_data.combo_invoice_type.currentData()
        return INVOICE_TITLES.get(invoice_type) or INVOICE_TYPE.get(invoice_type) or INVOICE_TYPE[DEFAULT_INVOICE_TYPE]

    def invoice_type_changed(self) -> None:
        """!
        @brief Update the title if the invoice type changes. A title entered by the user is kept.
        """
        title = self.get_invoice_title()
        if self.ui_invoice_data.le_invoice_title.text().strip() in ("", INVOICE_TYPE[DEFAULT_INVOICE_TYPE], self.auto_invoice_title):
            self.ui_invoice_data.le_invoice_title.setText(title)
        self.auto_invoice_title = title

    def add_item(self) -> None:
        """!
        @brief Add a new invoice line item widget.
        """
        item_index = len(self.item_widgets)
        if item_index < MAX_POSITIONS:
            item_dialog = Ui_InvoiceItemData()  # new item instance
            widget = QWidget()  # new container widget
            item_dialog.setupUi(widget)
            # insert before deposit widget to keep it at the bottom
            if hasattr(self, "deposit_container"):
                deposit_index = self.ui_invoice_data.item_layout.indexOf(self.deposit_container)
                self.ui_invoice_data.item_layout.insertWidget(deposit_index, widget)
            else:
                self.ui_invoice_data.item_layout.addWidget(widget)
            item_dialog.groupBox.setTitle(f"Position {item_index + 1}")
            self.item_widgets.append(item_dialog)  # store item ui for later use
            self.item_gross_changed.append(False)
            self.set_default_item_data(item_dialog)
            self.update_item_visibility(item_dialog, self.cb_extended.isChecked())
            if item_index == 0:
                if not self.is_beverage_mode:
                    item_dialog.btn_delete.setVisible(False)
                item_dialog.btn_up.setVisible(False)
            item_dialog.btn_down.setVisible(False)
            self.set_item_index_callbacks(item_index, is_connected=False)
            item_dialog.line_charge.hide()  # TODO Nachlässe/Zulagen für Items umsetzen
            self.update_all_index_callbacks()
            self.update_total_data()
        else:
            self.show_error("Maximale Positionen erreicht.")

    def set_item_index_callbacks(self, item_index: int, is_connected: bool = True) -> None:
        """!
        @brief Assign callbacks for a specific line item.
        @param item_index : Index of the item.
        @param is_connected : If True, disconnect previous connections first.
        """
        item_dialog = self.item_widgets[item_index]
        item_dialog.groupBox.setTitle(f"Position {item_index + 1}")
        # date checkbox callback
        if is_connected:
            item_dialog.cb_item_billing_period.stateChanged.disconnect()
        item_dialog.cb_item_billing_period.stateChanged.connect(lambda state, idx=item_index: self.item_billing_period_checkbox_changed(state, idx))
        # price callback
        if is_connected:
            item_dialog.dsb_item_net_unit_price.valueChanged.disconnect()
        item_dialog.dsb_item_net_unit_price.valueChanged.connect(lambda: self.item_price_changed(item_index, False))
        if is_connected:
            item_dialog.dsb_item_gross_unit_price.valueChanged.disconnect()
        item_dialog.dsb_item_gross_unit_price.valueChanged.connect(lambda: self.item_price_changed(item_index, True))
        if is_connected:
            item_dialog.dsb_item_vat_rate.valueChanged.disconnect()
        item_dialog.dsb_item_vat_rate.valueChanged.connect(lambda: self.item_price_changed(item_index, None))
        if is_connected:
            item_dialog.dsb_item_quantity.valueChanged.disconnect()
        item_dialog.dsb_item_quantity.valueChanged.connect(lambda: self.item_price_changed(item_index, None))
        if is_connected:
            item_dialog.dsb_item_basis_quantity.valueChanged.disconnect()
        item_dialog.dsb_item_basis_quantity.valueChanged.connect(lambda: self.item_price_changed(item_index, None))
        # button callback
        if is_connected:
            item_dialog.btn_up.clicked.disconnect()
        item_dialog.btn_up.clicked.connect(lambda: self.item_swap_clicked(item_index, True))
        if is_connected:
            item_dialog.btn_down.clicked.disconnect()
        item_dialog.btn_down.clicked.connect(lambda: self.item_swap_clicked(item_index, False))
        if is_connected:
            item_dialog.btn_delete.clicked.disconnect()
        item_dialog.btn_delete.clicked.connect(lambda: self.item_delete_clicked(item_index))
        if is_connected:
            item_dialog.btn_item_select.clicked.disconnect()
        item_dialog.btn_item_select.clicked.connect(lambda: self.item_select_article(item_index))

    def update_all_index_callbacks(self) -> None:
        """!
        @brief Refresh callbacks and button states for all line items.
        """
        item_count = len(self.item_widgets)
        min_items = 0 if self.is_beverage_mode else 1
        self.ui_invoice_data.btn_remove_item.setEnabled(item_count > min_items)
        for item_index, item_dialog in enumerate(self.item_widgets):
            if item_count <= 1:
                item_dialog.btn_delete.setVisible(self.is_beverage_mode)
                item_dialog.btn_up.setVisible(False)
                item_dialog.btn_down.setVisible(False)
            elif item_index == 0:
                item_dialog.btn_delete.setVisible(True)
                item_dialog.btn_up.setVisible(False)
                item_dialog.btn_down.setVisible(True)
            elif (item_index + 1) == item_count:
                item_dialog.btn_delete.setVisible(True)
                item_dialog.btn_up.setVisible(True)
                item_dialog.btn_down.setVisible(False)
            else:
                item_dialog.btn_delete.setVisible(True)
                item_dialog.btn_up.setVisible(True)
                item_dialog.btn_down.setVisible(True)
            self.set_item_index_callbacks(item_index)

    def remove_item(self) -> None:
        """!
        @brief Remove the last invoice line item.
        """
        item_count = len(self.item_widgets)
        min_items = 0 if self.is_beverage_mode else 1
        if item_count > min_items:
            last_item = self.item_widgets.pop()
            self.item_gross_changed.pop()
            widget = last_item.groupBox.parentWidget()
            assert widget is not None
            self.ui_invoice_data.item_layout.removeWidget(widget)
            widget.setParent(None)
            self.update_all_index_callbacks()
            self.update_total_data()

    def set_default_item_data(self, item_dialog: Ui_InvoiceItemData) -> None:
        """!
        @brief Initialize a line item with default values.
        @param item_dialog : Line item widget instance.
        """
        current_date = QDate.currentDate()
        # up, down and delete button
        is_light_theme = self.ui.model.theme_manager.is_light_theme()
        item_dialog.btn_delete.setIcon(QIcon(ICON_CROSS_RED))
        item_dialog.btn_up.setIcon(QIcon(ICON_ARROW_UP_LIGHT if is_light_theme else ICON_ARROW_UP_DARK))
        item_dialog.btn_down.setIcon(QIcon(ICON_ARROW_DOWN_LIGHT if is_light_theme else ICON_ARROW_DOWN_DARK))
        item_dialog.btn_item_select.setIcon(QIcon(ICON_SEARCH_LIST_LIGHT if is_light_theme else ICON_SEARCH_LIST_DARK))
        # Name (BT-153)
        item_dialog.le_item_name.setText("")
        # Umsatzsteuersatz für den in Rechnung gestellten Artikel (BT-152)
        disable_wheel(item_dialog.dsb_item_vat_rate)
        item_dialog.dsb_item_vat_rate.setValue(self.default_tax_rate)
        # Code der Umsatzsteuerkategorie des in Rechnung gestellten Artikels (BT-151)
        disable_wheel(item_dialog.combo_item_vat_code)
        set_combo_box_items(item_dialog.combo_item_vat_code, self.default_vat_code, VAT_CODE)
        item_dialog.combo_item_vat_code.activated.connect(self.update_total_data)
        # Artikel-Nr. (BT-155)
        item_dialog.le_item_id.setText("")
        # Startdatum (BT-134)
        disable_wheel(item_dialog.de_item_billing_period_start)
        item_dialog.de_item_billing_period_start.setDate(current_date)
        item_dialog.de_item_billing_period_start.setEnabled(False)
        item_dialog.lbl_item_billing_period_start.setEnabled(False)
        # Enddatum (BT-135)
        disable_wheel(item_dialog.de_item_billing_period_end)
        item_dialog.de_item_billing_period_end.setDate(current_date)
        item_dialog.de_item_billing_period_start.dateChanged.connect(lambda: self.correct_period(item_dialog.de_item_billing_period_start, item_dialog.de_item_billing_period_end, True))
        item_dialog.de_item_billing_period_end.dateChanged.connect(lambda: self.correct_period(item_dialog.de_item_billing_period_start, item_dialog.de_item_billing_period_end, False))
        item_dialog.de_item_billing_period_end.setEnabled(False)
        item_dialog.lbl_item_billing_period_end.setEnabled(False)
        # Referenz zur Bestellposition (BT-132)
        item_dialog.le_item_order_position.setText("")
        # Objektkennung auf Ebene der Rechnungsposition (BT-128)
        item_dialog.le_object_reference.setText("")
        # Artikelbeschreibung (BT-154)
        item_dialog.pte_item_description.setPlainText("")
        # Menge (BT-129)
        disable_wheel(item_dialog.dsb_item_quantity)
        item_dialog.dsb_item_quantity.setValue(1)
        # Einheit (BT-130) UNIT
        disable_wheel(item_dialog.combo_item_quantity_unit)
        set_combo_box_items(item_dialog.combo_item_quantity_unit, "H87", UNIT)
        # Einzelpreis (Netto) (BT-146)
        disable_wheel(item_dialog.dsb_item_net_unit_price)
        item_dialog.dsb_item_net_unit_price.setValue(0.0)
        # Einzelpreis (Brutto)
        disable_wheel(item_dialog.dsb_item_gross_unit_price)
        item_dialog.dsb_item_gross_unit_price.setValue(0.0)
        # Basismenge zum Artikelpreis (BT-149)
        disable_wheel(item_dialog.dsb_item_basis_quantity)
        item_dialog.dsb_item_basis_quantity.setValue(1)
        # Steuerbetrag
        set_spin_box_read_only(item_dialog.dsb_item_vat_amount, 0.0)
        # Gesamtpreis (Netto) (BT-131)
        set_spin_box_read_only(item_dialog.dsb_item_net_amount, 0.0)
        # Gesamtpreis (Brutto)
        set_spin_box_read_only(item_dialog.dsb_item_gross_amount, 0.0)

    def item_select_article(self, item_index: int) -> None:
        """!
        @brief Open article selection dialog and fill the selected article into the item fields.
        @param item_index : Index of the item to fill.
        """
        dialog = ArticleSelectDialog(self.ui, is_select_mode=True)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_article is not None:
            article = dialog.selected_article
            item_dialog = self.item_widgets[item_index]
            item_dialog.le_item_name.setText(str(article[EArticleFields.NAME]))
            item_dialog.le_item_id.setText(str(article[EArticleFields.ARTICLE_NUMBER]))
            item_dialog.pte_item_description.setPlainText(str(article[EArticleFields.DESCRIPTION]))
            if self.is_small_business:  # no sales tax may be shown, regardless of the article
                vat_rate = float(self.default_tax_rate)
                vat_code = self.default_vat_code
            else:
                vat_rate = float(article[EArticleFields.VAT_RATE])
                vat_code = str(article[EArticleFields.VAT_CODE])
            item_dialog.dsb_item_vat_rate.setValue(vat_rate)
            set_combo_box_value(item_dialog.combo_item_vat_code, vat_code, VAT_CODE)
            set_combo_box_value(item_dialog.combo_item_quantity_unit, str(article[EArticleFields.QUANTITY_UNIT]), UNIT)
            gross_price = float(article[EArticleFields.GROSS_UNIT_PRICE])
            is_gross_price = gross_price > 0
            if is_gross_price:
                item_dialog.dsb_item_gross_unit_price.setValue(gross_price)
            else:
                self.set_net_unit_price(item_dialog, float(article[EArticleFields.NET_UNIT_PRICE]))
            self.item_price_changed(item_index, is_gross_price)  # the entered price of the article is relevant

    def _init_deposit_widget(self) -> None:
        """!
        @brief Create the deposit item and tracking widget at the bottom of the positions.
        """
        # create the deposit invoice item
        deposit_item = Ui_InvoiceItemData()
        deposit_container = QWidget()
        deposit_item.setupUi(deposit_container)
        self.ui_invoice_data.item_layout.addWidget(deposit_container)
        deposit_item.groupBox.setTitle(DEPOSIT_POSITION_NAME)
        deposit_item.le_item_name.setText(DEPOSIT_POSITION_NAME)
        deposit_item.dsb_item_quantity.setValue(1)
        deposit_item.dsb_item_quantity.setReadOnly(True)
        set_combo_box_read_only(deposit_item.combo_item_quantity_unit, DEPOSIT_QUANTITY_UNIT, UNIT)
        disable_wheel(deposit_item.dsb_item_vat_rate)
        deposit_item.dsb_item_vat_rate.setValue(NO_TAX_RATE if self.is_small_business else DEPOSIT_TAX_RATE)
        deposit_item.dsb_item_net_unit_price.setReadOnly(True)
        deposit_item.dsb_item_gross_unit_price.setReadOnly(True)
        deposit_item.btn_delete.setVisible(False)
        deposit_item.btn_up.setVisible(False)
        deposit_item.btn_down.setVisible(False)
        deposit_item.btn_item_select.setVisible(False)
        deposit_item.line_charge.hide()
        self.update_item_visibility(deposit_item, self.cb_extended.isChecked())
        # hide tax amount, total net and total gross with their € symbols
        deposit_item.dsb_item_vat_amount.setVisible(False)
        deposit_item.lbl_item_vat_amount.setVisible(False)
        deposit_item.lbl_item_vat_amount_symbol.setVisible(False)
        deposit_item.dsb_item_net_amount.setVisible(False)
        deposit_item.lbl_item_net_amount.setVisible(False)
        deposit_item.lbl_item_net_amount_symbol.setVisible(False)
        deposit_item.dsb_item_gross_amount.setVisible(False)
        deposit_item.lbl_item_gross_amount.setVisible(False)
        deposit_item.lbl_item_gross_amount_symbol.setVisible(False)
        # hide article id on deposit position
        deposit_item.lbl_item_id.setVisible(False)
        deposit_item.le_item_id.setVisible(False)

        # store as special deposit item (not in item_widgets to avoid index conflicts)
        self.deposit_item = deposit_item
        self.deposit_container = deposit_container

        # create deposit tracking widget below the item fields
        self.deposit_widget = DepositWidget(
            self.ui, deposit_item,
            on_total_changed=self.update_total_data
        )
        # insert the deposit grid into the deposit item's groupbox
        deposit_layout = deposit_item.groupBox.layout()
        if deposit_layout is not None:
            deposit_layout.addWidget(self.deposit_widget.widget)

        # recalculate gross when vat rate changes
        deposit_item.dsb_item_vat_rate.valueChanged.connect(self.deposit_widget.update_total)

        # connect auto-calculate button with item_widgets reference
        self.deposit_widget.btn_auto_calc.clicked.disconnect()
        self.deposit_widget.btn_auto_calc.clicked.connect(
            lambda: self.deposit_widget.auto_calculate(self.item_widgets)
        )

    def get_net_unit_price(self, gross_price: float, vat_rate: float, quantity: float) -> float:
        """!
        @brief Calculate the net unit price for a gross unit price. It only gets more than two decimals if the gross total would be different otherwise.
        @param gross_price : gross unit price.
        @param vat_rate : tax rate in percent.
        @param quantity : quantity of the item, related to the basis quantity.
        @return rounded net unit price.
        """
        factor = 1 + (vat_rate / 100)
        prices = [round(gross_price / factor, decimals) for decimals in range(MIN_PRICE_DECIMALS, MAX_PRICE_DECIMALS + 1)]
        differences = [abs(round_amount(round_amount(quantity * price) * factor) - round_amount(quantity * gross_price)) for price in prices]
        smallest_difference = min(differences)
        return next(price for price, difference in zip(prices, differences) if (difference - smallest_difference) < 0.005)

    def set_net_unit_price(self, item_dialog: Ui_InvoiceItemData, price: float) -> None:
        """!
        @brief Set the net unit price of an item with the required number of decimals.
        @param item_dialog : Item dialog.
        @param price : net unit price.
        """
        item_dialog.dsb_item_net_unit_price.setDecimals(MAX_PRICE_DECIMALS)
        item_dialog.dsb_item_net_unit_price.setValue(price)
        item_dialog.dsb_item_net_unit_price.setDecimals(get_price_decimals(price))

    def item_price_changed(self, item_index: int, is_gross_changed: bool | None) -> None:
        """!
        @brief Handle price changes and recalculate item totals.
        @param item_index : Index of the affected item.
        @param is_gross_changed : True=gross changed, False=net changed, None=other trigger.
        """
        if not self.is_price_update_locked:
            self.is_price_update_locked = True
            item_dialog: Ui_InvoiceItemData = self.item_widgets[item_index]
            is_extended = self.cb_extended.isChecked()

            if is_gross_changed is not None:
                self.item_gross_changed[item_index] = is_gross_changed

            net_price = item_dialog.dsb_item_net_unit_price.value()
            gross_price = item_dialog.dsb_item_gross_unit_price.value()
            vat_rate = item_dialog.dsb_item_vat_rate.value()
            item_quantity = item_dialog.dsb_item_quantity.value()
            item_basis_quantity = item_dialog.dsb_item_basis_quantity.value() if is_extended else 1

            if self.item_gross_changed[item_index]:
                net_price = self.get_net_unit_price(gross_price, vat_rate, item_quantity / item_basis_quantity)
                self.set_net_unit_price(item_dialog, net_price)
            else:
                item_dialog.dsb_item_gross_unit_price.setValue(round_amount(net_price * (1 + (vat_rate / 100))))
            net_amount = round_amount((item_quantity * net_price) / item_basis_quantity)  # same calculation as for the invoice
            tax_amount = round_amount(net_amount * (vat_rate / 100))
            gross_amount = net_amount + tax_amount
            item_dialog.dsb_item_vat_amount.setValue(tax_amount)
            item_dialog.dsb_item_net_amount.setValue(net_amount)
            item_dialog.dsb_item_gross_amount.setValue(gross_amount)
            self.is_price_update_locked = False

        self.update_total_data()

    def item_swap_clicked(self, item_index: int, is_move_up: bool) -> None:
        """!
        @brief Swap two invoice items in the layout and update the internal list.
        @param item_index : Index of the item to swap.
        @param is_move_up : True if moving the item up, False if moving down.
        """
        swap_index = item_index - 1 if is_move_up else item_index + 1
        layout = self.ui_invoice_data.item_layout

        # get widget from layout
        layout_item = layout.itemAt(item_index)
        swap_layout_item = layout.itemAt(swap_index)
        assert layout_item is not None and swap_layout_item is not None
        widget = layout_item.widget()
        swap_widget = swap_layout_item.widget()
        if is_move_up:
            # remove widgets from layout
            layout.removeWidget(widget)
            layout.removeWidget(swap_widget)
            # add layout again
            layout.insertWidget(swap_index, widget)
            layout.insertWidget(item_index, swap_widget)
        else:
            # remove widgets from layout
            layout.removeWidget(widget)
            layout.removeWidget(swap_widget)
            # add layout again as swapped
            layout.insertWidget(item_index, swap_widget)
            layout.insertWidget(swap_index, widget)

        # swap items from list
        self.item_widgets[item_index], self.item_widgets[swap_index] = \
            self.item_widgets[swap_index], self.item_widgets[item_index]
        self.item_gross_changed[item_index], self.item_gross_changed[swap_index] = \
            self.item_gross_changed[swap_index], self.item_gross_changed[item_index]
        self.update_all_index_callbacks()

    def item_delete_clicked(self, item_index: int) -> None:
        """!
        @brief Delete an invoice item from the layout and internal list.
        @param item_index : Index of the item to delete.
        """
        item = self.item_widgets.pop(item_index)
        self.item_gross_changed.pop(item_index)
        widget = item.groupBox.parentWidget()
        assert widget is not None
        self.ui_invoice_data.item_layout.removeWidget(widget)
        widget.setParent(None)
        self.update_all_index_callbacks()
        self.update_total_data()

    def add_discount(self) -> None:
        """!
        @brief Add a new discount row to the invoice.
               Automatically resizes the window if necessary and connects value change callbacks.
        """
        discount_index = len(self.discount_widgets)
        if discount_index == 0:
            current_size = self.size()
            current_width = current_size.width()
            current_height = current_size.height()
            min_width = 1150
            if current_width < min_width:
                self.resize(min_width, current_height)
        if discount_index < MAX_POSITIONS:
            discount_dialog = Ui_InvoiceDiscountsData()  # new discount instance
            widget = QWidget()  # new container widget
            discount_dialog.setupUi(widget)
            self.discount_layout.insertWidget(self.discount_layout.count() - 1, widget)  # insert widget in layout before buttons
            self.discount_widgets.append(discount_dialog)  # store discount ui for later use
            self.discount_percent_changed[discount_index] = False  # can be set by a removed discount
            self.set_default_discount_surcharge_data(discount_dialog, ALLOWANCE_REASON_CODE)
            self.btn_remove_discount.setEnabled(True)
            # price callback
            discount_dialog.dsb_basis_amount.valueChanged.connect(lambda: self.discount_price_changed(discount_index, None))
            discount_dialog.dsb_percent.valueChanged.connect(lambda: self.discount_price_changed(discount_index, True))
            discount_dialog.dsb_net_amount.valueChanged.connect(lambda: self.discount_price_changed(discount_index, False))
            discount_dialog.dsb_vat_rate.valueChanged.connect(lambda: self.discount_price_changed(discount_index, None))
            self.update_total_data()
        else:
            self.show_error("Maximale Nachlässe erreicht.")

    def remove_discount(self) -> None:
        """!
        @brief Remove the last discount from the invoice.
               Updates layout and disables the remove button if no discount remains.
        """
        discount_count = len(self.discount_widgets)
        if discount_count <= 1:
            self.btn_remove_discount.setEnabled(False)
        if discount_count > 0:
            last_discount = self.discount_widgets.pop()
            widget = last_discount.frame.parentWidget()
            assert widget is not None
            self.discount_layout.removeWidget(widget)
            widget.setParent(None)
            self.update_total_data()

    def add_surcharge(self) -> None:
        """!
        @brief Add a new surcharge row to the invoice.
               Automatically resizes the window if necessary and connects value change callbacks.
        """
        surcharge_index = len(self.surcharge_widgets)
        if surcharge_index == 0:
            current_size = self.size()
            current_width = current_size.width()
            current_height = current_size.height()
            min_width = 1150
            if current_width < min_width:
                self.resize(min_width, current_height)
        if surcharge_index < MAX_POSITIONS:
            surcharge_dialog = Ui_InvoiceSurchargesData()  # new surcharge instance
            widget = QWidget()  # new container widget
            surcharge_dialog.setupUi(widget)
            self.surcharge_layout.insertWidget(self.surcharge_layout.count() - 1, widget)  # insert widget in layout before buttons
            self.surcharge_widgets.append(surcharge_dialog)  # store surcharge ui for later use
            self.surcharge_percent_changed[surcharge_index] = False  # can be set by a removed surcharge
            self.set_default_discount_surcharge_data(surcharge_dialog, CHARGE_REASON_CODE)
            self.btn_remove_surcharge.setEnabled(True)
            # price callback
            surcharge_dialog.dsb_basis_amount.valueChanged.connect(lambda: self.surcharge_price_changed(surcharge_index, None))
            surcharge_dialog.dsb_percent.valueChanged.connect(lambda: self.surcharge_price_changed(surcharge_index, True))
            surcharge_dialog.dsb_net_amount.valueChanged.connect(lambda: self.surcharge_price_changed(surcharge_index, False))
            surcharge_dialog.dsb_vat_rate.valueChanged.connect(lambda: self.surcharge_price_changed(surcharge_index, None))
            self.update_total_data()
        else:
            self.show_error("Maximale Zuschläge erreicht.")

    def remove_surcharge(self) -> None:
        """!
        @brief Remove the last surcharge from the invoice.
               Updates layout and disables the remove button if no surcharge remains.
        """
        surcharge_count = len(self.surcharge_widgets)
        if surcharge_count <= 1:
            self.btn_remove_surcharge.setEnabled(False)
        if surcharge_count > 0:
            last_surcharge = self.surcharge_widgets.pop()
            widget = last_surcharge.frame.parentWidget()
            assert widget is not None
            self.surcharge_layout.removeWidget(widget)
            widget.setParent(None)
            self.update_total_data()

    def set_default_discount_surcharge_data(self, dialog: Ui_InvoiceDiscountsData | Ui_InvoiceSurchargesData, reason_codes: dict[str, str]) -> None:
        """!
        @brief Set default discounts or surcharges data.
        @param dialog : Discount or surcharge dialog.
        @param reason_codes : Reason codes.
        """
        # Grundbetrag (BT-93) (BT-100)
        disable_wheel(dialog.dsb_basis_amount)
        set_spin_box_read_only(dialog.dsb_basis_amount, 0.0)
        # Prozent (BT-94) (BT-101)
        disable_wheel(dialog.dsb_percent)
        dialog.dsb_percent.setValue(0)
        # Betrag (Netto) (BT-92) (BT-99)
        disable_wheel(dialog.dsb_net_amount)
        dialog.dsb_net_amount.setValue(0.0)
        # Steuersatz (BT-96) (BT-103)
        disable_wheel(dialog.dsb_vat_rate)
        dialog.dsb_vat_rate.setValue(self.default_tax_rate)
        # Steuerkategorie (BT-95) (BT-102)
        disable_wheel(dialog.combo_vat_code)
        set_combo_box_items(dialog.combo_vat_code, self.default_vat_code, VAT_CODE)
        dialog.combo_vat_code.activated.connect(self.update_total_data)
        # Betrag Brutto
        set_spin_box_read_only(dialog.dsb_gross_amount, 0.0)
        # Steuerbetrag
        set_spin_box_read_only(dialog.dsb_vat_amount, 0.0)
        # Grund (BT-97) (BT-104)
        dialog.le_reason.setText("")
        # Code des Grundes (BT-98) (BT-105)
        disable_wheel(dialog.combo_reason_code)
        set_combo_box_items(dialog.combo_reason_code, "", reason_codes)

    def discount_price_changed(self, discount_index: int, is_percent_changed: bool | None) -> None:
        """!
        @brief Handle discount price change.
        @param discount_index : Discount index.
        @param is_percent_changed : True=percent changed, False=net changed, None=other (use last changed).
        """
        if not self.is_price_update_locked:
            self.is_price_update_locked = True
            discount_dialog: Ui_InvoiceDiscountsData = self.discount_widgets[discount_index]

            if is_percent_changed is not None:
                self.discount_percent_changed[discount_index] = is_percent_changed

            basis_amount = discount_dialog.dsb_basis_amount.value()
            percent = discount_dialog.dsb_percent.value()
            net_amount = discount_dialog.dsb_net_amount.value()
            vat_rate = discount_dialog.dsb_vat_rate.value()

            if self.discount_percent_changed[discount_index]:
                net_amount = round_amount(basis_amount * (percent / 100))
                discount_dialog.dsb_net_amount.setValue(net_amount)
            else:
                percent = (net_amount / basis_amount) * 100 if basis_amount else 0.0
                discount_dialog.dsb_percent.setValue(percent)
            tax_amount = round_amount(net_amount * (vat_rate / 100))
            gross_amount = net_amount + tax_amount
            discount_dialog.dsb_gross_amount.setValue(gross_amount)
            discount_dialog.dsb_vat_amount.setValue(tax_amount)
            self.is_price_update_locked = False

        self.update_total_data()

    def surcharge_price_changed(self, surcharge_index: int, is_percent_changed: bool | None) -> None:
        """!
        @brief Handle surcharge price change.
        @param surcharge_index : Surcharge index.
        @param is_percent_changed : True=percent changed, False=net changed, None=other (use last changed).
        """
        if not self.is_price_update_locked:
            self.is_price_update_locked = True
            surcharge_dialog: Ui_InvoiceSurchargesData = self.surcharge_widgets[surcharge_index]

            if is_percent_changed is not None:
                self.surcharge_percent_changed[surcharge_index] = is_percent_changed

            basis_amount = surcharge_dialog.dsb_basis_amount.value()
            percent = surcharge_dialog.dsb_percent.value()
            net_amount = surcharge_dialog.dsb_net_amount.value()
            vat_rate = surcharge_dialog.dsb_vat_rate.value()

            if self.surcharge_percent_changed[surcharge_index]:
                net_amount = round_amount(basis_amount * (percent / 100))
                surcharge_dialog.dsb_net_amount.setValue(net_amount)
            else:
                percent = (net_amount / basis_amount) * 100 if basis_amount else 0.0
                surcharge_dialog.dsb_percent.setValue(percent)
            tax_amount = round_amount(net_amount * (vat_rate / 100))
            gross_amount = net_amount + tax_amount
            surcharge_dialog.dsb_gross_amount.setValue(gross_amount)
            surcharge_dialog.dsb_vat_amount.setValue(tax_amount)
            self.is_price_update_locked = False

        self.update_total_data()

    def update_item_visibility(self, item_dialog: Ui_InvoiceItemData, is_visible: bool) -> None:
        """!
        @brief Update widget visibility for item expand status.
        @param item_dialog : Item dialog.
        @param is_visible : Visibility status.
        """
        # Steuerkategorie (BT-151)
        item_dialog.lbl_item_vat_code.setVisible(is_visible)
        item_dialog.combo_item_vat_code.setVisible(is_visible)
        # Artikel-Nr. (BT-155)
        item_dialog.lbl_item_id.setVisible(is_visible or self.is_beverage_mode)
        item_dialog.le_item_id.setVisible(is_visible or self.is_beverage_mode)
        # Startdatum (BT-134)
        item_dialog.lbl_item_billing_period_start.setVisible(is_visible)
        item_dialog.de_item_billing_period_start.setVisible(is_visible)
        # Enddatum (BT-135)
        item_dialog.lbl_item_billing_period_end.setVisible(is_visible)
        item_dialog.de_item_billing_period_end.setVisible(is_visible)
        # Set Date checkbox
        item_dialog.cb_item_billing_period.setVisible(is_visible)
        # Referenz zur Bestellposition (BT-132)
        item_dialog.lbl_item_order_position.setVisible(is_visible)
        item_dialog.le_item_order_position.setVisible(is_visible)
        # Objektkennung auf Ebene der Rechnungsposition (BT-128)
        item_dialog.lbl_object_reference.setVisible(is_visible)
        item_dialog.le_object_reference.setVisible(is_visible)
        # Basismenge zum Artikelpreis (BT-149)
        item_dialog.lbl_item_basis_quantity.setVisible(is_visible)
        item_dialog.dsb_item_basis_quantity.setVisible(is_visible)

    def set_default_tax_data(self, tax_dialog: Ui_InvoiceTaxData) -> None:
        """!
        @brief Initialize tax widget with empty exemption fields.
        @param tax_dialog : Tax widget instance to initialize.
        """
        # Befreiungsgrund (BT-120)
        tax_dialog.le_exemption_reason.setText("")
        # Code für Befreiungsgrund (BT-121)
        disable_wheel(tax_dialog.combo_exemption_reason_code)
        set_combo_box_items(tax_dialog.combo_exemption_reason_code, "", EXEMPTION_REASON_CODE)

    def set_tax_data(self, tax_dialog: Ui_InvoiceTaxData, tax_data: dict[str, Any]) -> None:
        """!
        @brief Populate tax widget with calculated tax values as read-only fields.
        @param tax_dialog : Tax widget instance to populate.
        @param tax_data : Dictionary with tax category, rate, and amount values.
        """
        # Steuerkategorie (BT-118)
        set_line_edit_read_only(tax_dialog.le_tax_category, tax_data["code"], VAT_CODE)
        # Steuersatz (BT-119)
        set_spin_box_read_only(tax_dialog.dsb_tax_rate, tax_data["rate"])
        # Gesamt (Netto) (BT-116)
        set_spin_box_read_only(tax_dialog.dsb_tax_net, tax_data["netAmount"])
        # Steuerbetrag (BT-117)
        set_spin_box_read_only(tax_dialog.dsb_tax_amount, tax_data["vatAmount"])
        # Gesamt (Brutto)
        set_spin_box_read_only(tax_dialog.dsb_tax_gross, tax_data["netAmount"] + tax_data["vatAmount"])
        is_visible = bool(tax_data["rate"] == 0)
        # Befreiungsgrund (BT-120)
        tax_dialog.lbl_exemption_reason.setVisible(is_visible)
        tax_dialog.le_exemption_reason.setVisible(is_visible)
        tax_dialog.le_exemption_reason.setText(tax_data["exemptionReason"])
        # Code für Befreiungsgrund (BT-121)
        tax_dialog.lbl_exemption_reason_code.setVisible(is_visible)
        tax_dialog.combo_exemption_reason_code.setVisible(is_visible)
        reason_code = tax_data["exemptionReasonCode"]
        if reason_code not in EXEMPTION_REASON_CODE:  # e.g. another code of an imported invoice
            reason_code = ""  # otherwise the previous selection would remain
        set_combo_box_value(tax_dialog.combo_exemption_reason_code, reason_code, EXEMPTION_REASON_CODE)

    def get_simple_vat_code(self, vat_rate: float) -> str:
        """!
        @brief Get the tax category for the simple mode, where it can not be selected.
        @param vat_rate : tax rate in percent.
        @return tax exempt for small businesses without tax, otherwise the standard category.
        """
        return self.default_vat_code if (vat_rate == NO_TAX_RATE) else "S"

    def get_exemption(self, vat_code: str, vat_rate: float) -> dict[str, str]:
        """!
        @brief Get the reason for the tax exemption of a tax category.
        @param vat_code : tax category.
        @param vat_rate : tax rate in percent.
        @return reason and code entered in the extended mode, otherwise the default reason.
        """
        vat_key = get_vat_key(vat_code, vat_rate)
        reason = SMALL_BUSINESS_REASON if (self.is_small_business and (vat_code == SMALL_BUSINESS_VAT_CODE)) else ""
        reason_code = ""
        if self.cb_extended.isChecked() and (vat_key in self.tax_keys):
            tax_widget = self.tax_widgets[self.tax_keys.index(vat_key)]
            reason = tax_widget.le_exemption_reason.text()
            reason_code = tax_widget.combo_exemption_reason_code.currentData()
        return {
            "exemptionReason": reason,  # Befreiungsgrund (BT-120)
            "exemptionReasonCode": reason_code  # Code für Befreiungsgrund (BT-121)
        }

    def update_tax_widgets(self, invoice_data: dict[str, Any]) -> None:
        """!
        @brief Synchronize tax widgets with calculated tax breakdown from invoice data.
        @param invoice_data : Invoice data dictionary containing tax entries.
        """
        taxes_data = invoice_data.get("taxes", {})
        existing_count = len(self.tax_widgets)
        required_count = len(taxes_data.items())

        for tax_index, (_tax_name, tax_data) in enumerate(taxes_data.items()):
            if len(self.tax_widgets) <= tax_index:
                tax_dialog = Ui_InvoiceTaxData()  # new tax instance
                widget = QWidget()  # new container widget
                tax_dialog.setupUi(widget)
                self.tax_layout.insertWidget(self.tax_layout.count(), widget)
                self.tax_widgets.append(tax_dialog)  # store tax ui for later use
                self.set_default_tax_data(tax_dialog)
            else:
                tax_dialog = self.tax_widgets[tax_index]

            self.set_tax_data(tax_dialog, tax_data)

        self.tax_keys = [get_vat_key(tax_data["code"], tax_data["rate"]) for tax_data in taxes_data.values()]
        delete_count = existing_count - required_count
        if delete_count > 0:
            for _i in range(delete_count):
                last_tax = self.tax_widgets.pop()
                container_widget = last_tax.frame.parentWidget()
                assert container_widget is not None
                self.tax_layout.removeWidget(container_widget)
                container_widget.setParent(None)

    def extended_mode_changed(self) -> None:
        """!
        @brief Update widget visibility for new expand status.
        """
        is_visible = self.cb_extended.isChecked()

        dialog = self.ui_invoice_data
        # Rechnungstitel
        dialog.lbl_invoice_title.setVisible(is_visible)
        dialog.le_invoice_title.setVisible(is_visible)
        # Code für den Rechnungstyp (BT-3)
        dialog.lbl_invoice_type.setVisible(is_visible)
        dialog.combo_invoice_type.setVisible(is_visible)
        # Code für die Rechnungswährung (BT-5)
        dialog.lbl_currency.setVisible(is_visible)
        dialog.combo_currency.setVisible(is_visible)
        # Fälligkeitsdatum der Zahlung (BT-9)
        dialog.lbl_due_date.setVisible(is_visible)
        dialog.de_due_date.setVisible(is_visible)
        dialog.sb_due_days.setVisible(is_visible)
        dialog.lbl_due_days.setVisible(is_visible)
        # Käuferreferenz (BT-10)
        dialog.lbl_buyer_reference.setVisible(is_visible)
        dialog.le_buyer_reference.setVisible(is_visible)
        # Projektnummer (BT-11)
        dialog.lbl_project_number.setVisible(is_visible)
        dialog.le_project_number.setVisible(is_visible)
        # Vertragsnummer (BT-12)
        dialog.lbl_contract_number.setVisible(is_visible)
        dialog.le_contract_number.setVisible(is_visible)
        # Bestellnummer (BT-13)
        dialog.lbl_order_number.setVisible(is_visible)
        dialog.le_order_number.setVisible(is_visible)
        # Auftragsnummer (BT-14)
        dialog.lbl_sales_order_number.setVisible(is_visible)
        dialog.le_sales_order_number.setVisible(is_visible)
        # Wareneingangsmeldung (BT-15)
        dialog.lbl_receiving_advice_referenced_document.setVisible(is_visible)
        dialog.le_receiving_advice_referenced_document.setVisible(is_visible)
        dialog.lbl_receiving_advice_referenced_document_date.setVisible(is_visible)
        dialog.de_receiving_advice_referenced_document.setVisible(is_visible)
        # Versandanzeige (BT-16)
        dialog.lbl_despatch_advice_referenced_document.setVisible(is_visible)
        dialog.le_despatch_advice_referenced_document.setVisible(is_visible)
        dialog.lbl_despatch_advice_referenced_document_date.setVisible(is_visible)
        dialog.de_despatch_advice_referenced_document.setVisible(is_visible)
        # Ausschreibung/Los (BT-17)
        dialog.lbl_tender_reference.setVisible(is_visible)
        dialog.le_tender_reference.setVisible(is_visible)
        # Objektreferenz (BT-18)
        dialog.lbl_object_reference.setVisible(is_visible)
        dialog.le_object_reference.setVisible(is_visible)
        # Buchungskonto des Käufers (BT-19)
        dialog.lbl_booking_account_buyer.setVisible(is_visible)
        dialog.le_booking_account_buyer.setVisible(is_visible)
        # Rechnungsreferenz (BT-25, BT-26)
        dialog.lbl_invoice_reference.setVisible(is_visible)
        dialog.le_invoice_reference.setVisible(is_visible)
        dialog.lbl_invoice_reference_date.setVisible(is_visible)
        dialog.de_invoice_reference.setVisible(is_visible)
        # Einleitungstext
        dialog.lbl_introduction_text.setVisible(is_visible)
        dialog.pte_introduction_text.setVisible(is_visible)

        # Verkäufer
        dialog.groupBox_2_seller.setVisible(is_visible)

        # Käufer
        dialog.groupBox_3_buyer.setVisible(is_visible)

        # Zahlungsdetails
        dialog.groupBox_4_payment.setVisible(is_visible)

        # Lieferdetails
        dialog.groupBox_5_delivery.setVisible(is_visible)

        item_dialog: Ui_InvoiceItemData  # declare for typing
        for item_dialog in self.item_widgets:
            self.update_item_visibility(item_dialog, is_visible)

        # Nachlässe
        dialog.groupBox_7_discounts.setVisible(False)  # TODO wenn Berechnung korrekt verwenden

        # Zuschläge
        dialog.groupBox_8_surcharges.setVisible(False)  # TODO wenn Berechnung korrekt verwenden

        # Steuern
        dialog.groupBox_9_tax.setVisible(is_visible)

        # Summe der Nettobeträge aller Rechnungspositionen (BT-106)
        dialog.lbl_sum_positions.setVisible(is_visible)
        dialog.dsb_sum_positions.setVisible(is_visible)
        dialog.lbl_sum_positions_symbol.setVisible(is_visible)
        # Summe der Zuschläge auf Dokumentenebene (BT-108)
        dialog.lbl_sum_surcharges.setVisible(is_visible)
        dialog.dsb_sum_surcharges.setVisible(is_visible)
        dialog.lbl_sum_surcharges_symbol.setVisible(is_visible)
        # Summe der Abschläge auf Dokumentenebene (BT-107)
        dialog.lbl_sum_discounts.setVisible(is_visible)
        dialog.dsb_sum_discounts.setVisible(is_visible)
        dialog.lbl_sum_discounts_symbol.setVisible(is_visible)
        # Vorauszahlungsbetrag (BT-113)
        dialog.lbl_paid_amount.setVisible(is_visible)
        dialog.dsb_paid_amount.setVisible(is_visible)
        dialog.lbl_paid_amount_symbol.setVisible(is_visible)
        # Rundungsbetrag (BT-114)
        dialog.lbl_rounding_amount.setVisible(is_visible)
        dialog.dsb_rounding_amount.setVisible(is_visible)
        dialog.lbl_rounding_amount_symbol.setVisible(is_visible)
        # Fälliger Zahlungsbetrag (BT-115)
        dialog.lbl_amount_due.setVisible(is_visible)
        dialog.dsb_amount_due.setVisible(is_visible)
        dialog.lbl_amount_due_symbol.setVisible(is_visible)

        for item_index, item_dialog in enumerate(self.item_widgets):
            if item_dialog.dsb_item_basis_quantity.value() != 1:  # only relevant in the extended mode
                self.item_price_changed(item_index, None)
        self.update_total_data()

    def select_logo(self, fixed_logo_path: str | None = None) -> None:
        """!
        @brief Open file dialog to select logo and setup preview and path.
        @param fixed_logo_path : Fixed logo file path (no dialog opened if set).
        """
        if fixed_logo_path:
            logo_path = fixed_logo_path
        else:
            logo_path, _ = QFileDialog.getOpenFileName(parent=self.ui, caption="Logo auswählen",
                                                       directory=self.ui.model.get_last_path(),
                                                       filter=IMAGE_FILE_TYPES)
        pixmap = QPixmap(logo_path)
        if logo_path and not fixed_logo_path and pixmap.isNull():
            self.show_error(f"Das Bild ist nicht lesbar: {os.path.basename(logo_path)}")
        elif logo_path:
            self.ui_invoice_data.lbl_seller_logo_path.setText(logo_path)
            self.ui_invoice_data.lbl_seller_logo_preview.setText("")
            self.ui_invoice_data.lbl_seller_logo_preview.setPixmap(pixmap)

    def contact_template_activated(self, _index: int) -> None:
        """!
        @brief Contact was selected as customer. Store it and fill all buyer fields.
        @param _index : index of the selected contact.
        """
        contact = self.combo_contact_template.currentData()
        self.customer = contact
        self.ui_invoice_data.le_buyer_company.setText(contact[EContactFields.NAME])  # Name des Käufers (BT-44) TODO textumbruch ermöglichen
        self.ui_invoice_data.le_buyer_trade_name.setText(contact[EContactFields.TRADE_NAME])  # Handelsname (BT-45)
        self.ui_invoice_data.le_buyer_identifier.setText(contact[EContactFields.CUSTOMER_NUMBER])  # Käuferkennung (BT-46)
        self.ui_invoice_data.le_buyer_register_number.setText(contact[EContactFields.TRADE_ID])  # Registernummer (BT-47)
        self.ui_invoice_data.le_buyer_vat_id.setText(contact[EContactFields.VAT_ID])  # Umsatzsteuer-Identifikationsnummer des Käufers (BT-48)
        self.ui_invoice_data.le_buyer_electronic_address.setText(contact[EContactFields.ELECTRONIC_ADDRESS])  # Elektronische Adresse (BT-49)
        contact_address = contact[CONTACT_ADDRESS_FIELD]  # address
        self.ui_invoice_data.le_buyer_street_1.setText(contact_address[EContactFields.STREET_1])  # Zeile 1 der Käuferanschrift (BT-50)
        self.ui_invoice_data.le_buyer_street_2.setText(contact_address[EContactFields.STREET_2])  # Zeile 2 der Käuferanschrift (BT-51)
        self.ui_invoice_data.le_buyer_plz.setText(contact_address[EContactFields.PLZ])  # Postleitzahl der Käuferanschrift (BT-53)
        self.ui_invoice_data.le_buyer_city.setText(contact_address[EContactFields.CITY])  # Stadt der Käuferanschrift (BT-52)
        set_combo_box_value(self.ui_invoice_data.combo_buyer_country, contact_address[EContactFields.COUNTRY], COUNTRY_CODE)  # Ländercode der Käuferanschrift (BT-55)
        contact_contact = contact[CONTACT_CONTACT_FIELD]  # contact
        person = " ".join(filter(None, [contact_contact[EContactFields.FIRST_NAME], contact_contact[EContactFields.LAST_NAME]]))
        self.ui_invoice_data.le_buyer_contact_name.setText(person)  # Kontaktstelle des Käufers (BT-56)
        self.ui_invoice_data.le_buyer_contact_mail.setText(contact_contact[EContactFields.MAIL])  # E-Mail-Adresse der Kontaktstelle des Käufers (BT-58)
        self.ui_invoice_data.le_buyer_contact_phone.setText(contact_contact[EContactFields.PHONE])  # Telefonnummer der Kontaktstelle des Käufers (BT-57)

    def confirm_import(self) -> bool:
        """!
        @brief Ask before entered data is replaced by a template. Fields that are not changed by the import are ignored.
               The buyer fields are only relevant in the extended mode, otherwise the data of the selected customer is used.
        @return True if the template shall be imported.
        """
        fields = {name.split("#")[0] for name in self.get_changed_fields()} - set(IMPORT_KEPT_FIELDS)
        if not self.cb_extended.isChecked():
            fields = {name for name in fields if not name.startswith(BUYER_FIELD_PREFIXES)}
        warnings = ["Die eingetragenen Daten werden durch die Vorlage ersetzt."] if fields else []
        return ask_despite_warnings(self, warnings, "importieren")

    def import_template(self, data: dict[str, Any]) -> None:
        """!
        @brief Import the data of a template and show a hint if the total differs, e.g. because of discounts per item that are not supported.
        @param data : invoice data as JSON dictionary.
        """
        if any(len(data.get(key) or []) > MAX_POSITIONS for key in ("items", "allowances", "charges")):
            self.show_error(f"Die Vorlage hat zu viele Positionen, Nachlässe oder Zuschläge. Möglich sind jeweils {MAX_POSITIONS}.")
            return
        template_amount = data.get("totals", {}).get("grossAmount")
        self.write_json_data_to_ui(data)
        self.mark_as_saved()
        amount = self.ui_invoice_data.dsb_sum_gross.value()
        if (template_amount is not None) and (abs(template_amount - amount) > IMPORT_AMOUNT_TOLERANCE):
            hint = "" if self.cb_extended.isChecked() else " Nachlässe und Zuschläge gelten nur im erweiterten Modus."
            self.show_error(f"Bitte die Beträge prüfen: Die Vorlage hat {convert_to_de_amount(template_amount)} € brutto, hier sind es {convert_to_de_amount(amount)} €. "
                            f"Nachlässe und Zuschläge je Position werden nicht übernommen.{hint}")
        else:
            self.ui.set_status("Rechnungsdaten importiert")

    def import_btn_clicked(self) -> None:
        """!
        @brief Handle import button click.
        """
        selected_path, _ = QFileDialog.getOpenFileName(parent=self.ui, caption="Öffnen",
                                                       directory=self.ui.model.get_last_path(),
                                                       filter=INVOICE_TEMPLATE_FILE_TYPES)
        if selected_path and self.confirm_import():
            self.clear_error()
            self.ui.model.set_last_path(os.path.dirname(selected_path))
            file_extension = os.path.splitext(selected_path)[1].lower()
            if file_extension == JSON_TYPE:
                try:
                    data = prepare_template(read_json_file(selected_path))
                except TemplateError as e:
                    self.show_error(str(e))
                else:
                    self.import_template(data)
            elif file_extension == PDF_TYPE:
                if is_zugferd(selected_path):
                    file_content = extract_xml_from_pdf(selected_path)
                    assert file_content is not None
                    data = convert_invoice_to_json(file_content)
                    self.import_template(data)
                else:
                    self.show_error("Nur ZUGFeRD-PDF-Dateien können importiert werden.")
            elif file_extension == XML_TYPE:
                if is_xinvoice(selected_path):
                    file_content = read_xml_file(selected_path)
                    data = convert_invoice_to_json(file_content)
                    self.import_template(data)
                else:
                    self.show_error("Diese XML ist keine E-Rechnung.")
            else:
                self.show_error("Dateityp nicht zum Import geeignet.")

    def export_btn_clicked(self) -> None:
        """!
        @brief Handle export button click.
        """
        default_filename = f"{APP_NAME}-Rechnung{JSON_TYPE}"
        default_path = os.path.join(self.ui.model.get_last_path(), default_filename)
        selected_path, _ = QFileDialog.getSaveFileName(parent=self.ui, caption="Speichern unter",
                                                       directory=default_path,
                                                       filter=JSON_FILE_TYPES)
        if selected_path:
            self.ui.model.set_last_path(os.path.dirname(selected_path))
            data = self.read_ui_data_to_json()
            # remove deposit position from JSON export
            data["items"] = [item for item in data.get("items", []) if not item.get("isDeposit", False)]
            fill_invoice_data(data)
            try:
                write_json_file(selected_path, data)
                self.mark_as_saved()
            except OSError as e:
                self.show_error(f"Speichern fehlgeschlagen: {get_file_error_text(e)}")

    def on_invoice_date_changed(self, date: QDate) -> None:
        """!
        @brief Handle invoice date change. Update the due date or due days, the invoice number if it has not been changed by the user,
               and highlight a date other than today.
        @param date : Invoice date.
        """
        self.due_date_changed(None)  # update due date
        # invoice number
        if self.ui_invoice_data.le_invoice_number.text().strip() in ("", self.auto_invoice_number):
            self.auto_invoice_number = self.invoice_number.create_invoice_number(date)
            self.ui_invoice_data.le_invoice_number.setText(self.auto_invoice_number)
        # invoice date
        current_date = QDate.currentDate()
        if date != current_date:
            self.ui_invoice_data.de_invoice_date.setStyleSheet("QDateEdit { background-color: red; }")
        else:
            self.ui_invoice_data.de_invoice_date.setStyleSheet("border: 1px solid palette(dark);")

    def due_date_changed(self, is_due_days_fixed: bool | None) -> None:
        """!
        @brief Recalculate due date or due days when either field changes.
        @param is_due_days_fixed : True=due days were changed and are kept, False=due date was changed and is kept, None=other change (use last state).
        """
        if not self.is_due_date_update_locked:
            self.is_due_date_update_locked = True
            dialog = self.ui_invoice_data

            if is_due_days_fixed is not None:
                self.is_due_days_fixed = is_due_days_fixed

            due_date = dialog.de_due_date.date()
            due_days = dialog.sb_due_days.value()
            invoice_date = dialog.de_invoice_date.date()

            if self.is_due_days_fixed:
                new_due_date = invoice_date.addDays(due_days)
                dialog.de_due_date.setDate(new_due_date)
            else:
                new_due_days = invoice_date.daysTo(due_date)
                dialog.sb_due_days.setValue(new_due_days)
            self.is_due_date_update_locked = False

    def check_item_names(self) -> bool:
        """!
        @brief Check that all item names are set.
        @return True if all item names are set.
        """
        is_valid = True
        for item_dialog in self.item_widgets:
            if not item_dialog.le_item_name.text().strip():
                item_dialog.le_item_name.setStyleSheet("border: 2px solid red;")
                is_valid = False
                break
        return is_valid

    def get_tax_id_warnings(self) -> list[str]:
        """!
        @brief Check that the seller has a tax number or a VAT ID.
        @return warnings, empty if at least one of them is present.
        """
        seller = self.read_ui_data_to_json()["seller"]
        has_tax_id = bool(seller["taxId"].strip() or seller["vatId"].strip())
        return [] if has_tax_id else ["Beim Rechnungssteller fehlen Steuernummer und Umsatzsteuer-ID. Eine davon gehört auf die Rechnung, siehe „Persönliche Daten“."]

    def get_small_business_warnings(self) -> list[str]:
        """!
        @brief Check that a small business does not show any VAT on the invoice.
        @return warnings, empty if there is no tax rate or if the company is no small business.
        """
        invoice_data = self.read_ui_data_to_json()
        entries = invoice_data["items"] + invoice_data.get("allowances", []) + invoice_data.get("charges", [])
        has_vat = any(entry["vatRate"] != NO_TAX_RATE for entry in entries)
        return ["Auf der Rechnung steht Umsatzsteuer, obwohl Sie Kleinunternehmer sind. Ausgewiesene Steuer muss in der Regel an das Finanzamt gezahlt werden. "
                "Bitte den Steuersatz auf 0 % setzen."] if (self.is_small_business and has_vat) else []

    def get_due_date_warnings(self) -> list[str]:
        """!
        @brief Check that the invoice is not due before the invoice date.
        @return warnings, empty if the due date is plausible.
        """
        dialog = self.ui_invoice_data
        invoice_date = dialog.de_invoice_date.date()
        due_date = dialog.de_due_date.date()
        is_too_early = self.cb_extended.isChecked() and (due_date < invoice_date)  # calculated in the simple mode
        return [f"Das Fälligkeitsdatum ({due_date.toString(QT_DATE_FORMAT)}) liegt vor dem Rechnungsdatum ({invoice_date.toString(QT_DATE_FORMAT)})."] if is_too_early else []

    def get_qr_code_warnings(self, invoice_option: EInvoiceOption) -> list[str]:
        """!
        @brief Check that the data for the QR code is complete. The account holder is required by the banking apps.
        @param invoice_option : output format, there is no QR code in a XML file.
        @return warnings, empty if there is nothing conspicuous.
        """
        warnings = []
        invoice_data = self.read_ui_data_to_json()
        is_credit = is_credit_note(invoice_data["typeCode"], self.ui_invoice_data.dsb_amount_due.value())  # never has a QR code
        if self.cb_qr_code.isChecked() and (invoice_option != EInvoiceOption.XML) and not is_credit:
            for method in invoice_data["payment"]["methods"]:
                if (method["typeCode"] != DIRECT_DEBIT_CODE) and method["iban"].strip() and not method["accountName"].strip():
                    hint = "" if self.cb_extended.isChecked() else " Bitte in den „Persönlichen Daten“ eintragen."
                    warnings.append(f"Der Kontoinhaber fehlt. Die Rechnung wird deshalb ohne QR-Code erstellt.{hint}")
        return warnings

    def get_e_invoice_warnings(self, invoice_option: EInvoiceOption) -> list[str]:
        """!
        @brief Check for missing or not allowed data that makes an e-invoice invalid, e.g. the tax category or the reason of a discount.
        @param invoice_option : output format, only e-invoices are checked.
        @return warnings, empty if there is nothing conspicuous.
        """
        warnings = []
        if invoice_option in (EInvoiceOption.XML, EInvoiceOption.ZUGFERD):
            invoice_data = self.read_ui_data_to_json()
            entries = invoice_data["items"] + invoice_data.get("allowances", []) + invoice_data.get("charges", [])
            if any((entry["vatCode"] == "S") and (entry["vatRate"] == NO_TAX_RATE) for entry in entries):
                hint = "auswählen" if self.cb_extended.isChecked() else "im „Erweiterten Modus“ auswählen"
                warnings.append(f"Bei 0 % Steuer ist die E-Rechnung mit der Steuerkategorie „{VAT_CODE["S"]}“ ungültig. Bitte die passende Steuerkategorie {hint}, z. B. „{VAT_CODE["E"]}“.")
            for vat_code in REASON_VAT_CODES:
                tax_data = invoice_data["taxes"].get(get_vat_key(vat_code, NO_TAX_RATE))
                if (tax_data is not None) and not (tax_data["exemptionReason"].strip() or tax_data["exemptionReasonCode"]):
                    warnings.append(f"Für die Steuerkategorie „{VAT_CODE[vat_code]}“ fehlt der Befreiungsgrund. Die E-Rechnung ist damit ungültig.")
            warnings += self.get_vat_category_warnings(invoice_data, {(entry["vatCode"], entry["vatRate"]) for entry in entries})
            if not invoice_data["buyer"]["name"].strip():
                warnings.append("Der Name des Kunden fehlt. Die E-Rechnung ist damit ungültig.")
            if any((method["typeCode"] in TRANSFER_PAYMENT_CODES) and not method["iban"].strip() for method in invoice_data["payment"]["methods"]):
                hint = "" if self.cb_extended.isChecked() else " Bitte in den „Persönlichen Daten“ eintragen."
                warnings.append(f"Die IBAN fehlt. Die E-Rechnung ist damit ungültig.{hint}")
            for name, key in (("Nachlass", "allowances"), ("Zuschlag", "charges")):
                if any(not (entry["reason"].strip() or entry["reasonCode"]) for entry in invoice_data.get(key, [])):
                    warnings.append(f"Bei einem {name} fehlt der Grund. Die E-Rechnung ist damit ungültig. Bitte einen Grund eintragen oder auswählen.")
        return warnings

    def get_vat_category_warnings(self, invoice_data: dict[str, Any], used_taxes: set[tuple[str, float]]) -> list[str]:
        """!
        @brief Check the data that is required or not allowed for special tax categories.
        @param invoice_data : invoice data as JSON dictionary.
        @param used_taxes : used tax categories with their tax rates.
        @return warnings, empty if there is nothing conspicuous.
        """
        warnings = []
        seller = invoice_data["seller"]
        buyer = invoice_data["buyer"]
        has_seller_vat_id = bool(seller["vatId"].strip())
        has_buyer_vat_id = bool(buyer["vatId"].strip())
        vat_codes = {vat_code for vat_code, _vat_rate in used_taxes}
        required_data: dict[str, list[tuple[str, bool]]] = {
            "AE": [("die Umsatzsteuer-ID des Kunden", has_buyer_vat_id or bool(buyer["tradeId"].strip()))],
            "K": [("die eigene Umsatzsteuer-ID", has_seller_vat_id), ("die Umsatzsteuer-ID des Kunden", has_buyer_vat_id),
                  ("Ort und Land der Lieferung", bool(invoice_data.get("delivery", {}).get("address", {}).get("countryCode")))],
            "G": [("die eigene Umsatzsteuer-ID", has_seller_vat_id)],
            OUTSIDE_TAX_VAT_CODE: [("die eigene Steuernummer", any(seller[key].strip() for key in ("taxId", "tradeId", "id")))],
        }
        for vat_code, requirements in required_data.items():
            missing = [name for name, is_present in requirements if not is_present]
            if (vat_code in vat_codes) and missing:
                warnings.append(f"Für die Steuerkategorie „{VAT_CODE[vat_code]}“ fehlt: {', '.join(missing)}. Die E-Rechnung ist damit ungültig.")
        for vat_code in sorted({vat_code for vat_code, vat_rate in used_taxes if (vat_code in REASON_VAT_CODES) and (vat_rate != NO_TAX_RATE)}):
            warnings.append(f"Bei der Steuerkategorie „{VAT_CODE[vat_code]}“ muss der Steuersatz 0 % sein. Die E-Rechnung ist sonst ungültig.")
        if (OUTSIDE_TAX_VAT_CODE in vat_codes) and (len(vat_codes) > 1):
            warnings.append(f"Die Steuerkategorie „{VAT_CODE[OUTSIDE_TAX_VAT_CODE]}“ darf nicht mit anderen gemischt werden. Bitte dafür eine eigene Rechnung erstellen.")
        return warnings

    def create_invoice_file(self, invoice_data: dict[str, Any], invoice_option: EInvoiceOption, create_qr_code: bool) -> tuple[str | None, bool]:
        """!
        @brief Create the invoice in the standard format or by a plugin.
        @param invoice_data : invoice data as JSON dictionary.
        @param invoice_option : output format option.
        @param create_qr_code : whether to include EPC QR code.
        @return path of the created file (None on failure or if a plugin was used), True if the invoice has been created by a plugin.
        """
        is_custom_invoice = False
        is_plugin_invoice = False
        file_path: str | None = None
        if not is_custom_invoice:
            for plugin in load_plugins():
                if hasattr(plugin, "create_custom_invoice"):
                    func = plugin.create_custom_invoice
                    if function_accepts_params(func, invoice_data, invoice_option, create_qr_code):
                        func(invoice_data, invoice_option, create_qr_code)
                        is_custom_invoice = True
                        is_plugin_invoice = True
                        break
                    QMessageBox.warning(self, "Plugin-Hinweis",
                                        f"Plugin '{plugin.__name__}' wird nicht mehr unterstützt.\nEine Rechnung im Standardformat wird erstellt.")
        if not is_custom_invoice:
            file_path = create_general_invoice(invoice_data, invoice_option, create_qr_code)
        return file_path, is_plugin_invoice

    def create_invoice(self, invoice_option: EInvoiceOption) -> None:
        """!
        @brief Validate the inputs, ask about warnings and create the invoice in the selected format.
               The options are stored, the file is opened and recorded as income if desired.
        @param invoice_option : output format (Excel, PDF, XML or ZUGFeRD).
        """
        is_extended = self.cb_extended.isChecked()
        dialog = self.ui_invoice_data
        customer_error = "" if is_extended else self.get_customer_error()
        seller_name = dialog.le_seller_company.text() if is_extended else self.ui.tab_settings.company_data[ECompanyFields.NAME]

        self.clear_error()
        self.combo_contact_template.setStyleSheet("border: 1px solid palette(dark);")
        dialog.le_invoice_number.setStyleSheet("border: 1px solid palette(dark);")
        for item_dialog in self.item_widgets:
            item_dialog.le_item_name.setStyleSheet("border: 1px solid palette(dark);")
        dialog.le_seller_company.setStyleSheet("border: 1px solid palette(dark);")

        if customer_error:  # TODO bei Extended weitere Pflichtfelder prüfen
            self.combo_contact_template.setStyleSheet("border: 2px solid red;")
            self.show_error(customer_error)
        elif not dialog.le_invoice_number.text().strip():
            dialog.le_invoice_number.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine Rechnungsnummer vorhanden.")
        elif not self.check_item_names():
            # border for first missing item name was set in function
            self.show_error("Kein Artikelname vorhanden.")
        elif not seller_name.strip():
            dialog.le_seller_company.setStyleSheet("border: 2px solid red;")
            self.show_error("Kein Name des Rechnungsstellers vorhanden." if is_extended else "Kein Name des Rechnungsstellers vorhanden. Bitte in den „Persönlichen Daten“ eintragen.")
        elif not confirm_invoice(self, self.ui.tab_income.receipts, dialog.le_invoice_number.text(), dialog.dsb_sum_gross.value(),
                                 self.get_tax_id_warnings() + self.get_small_business_warnings() + self.get_due_date_warnings() + self.get_qr_code_warnings(invoice_option) +
                                 self.get_e_invoice_warnings(invoice_option)):
            self.show_error("Rechnung wurde nicht erstellt. Bitte die Angaben prüfen.")
        else:
            invoice_data = self.read_ui_data_to_json()
            write_invoice_option(invoice_option)
            create_qr_code = self.cb_qr_code.isChecked()
            write_qr_code_settings(create_qr_code)
            is_record_income = self.cb_record_income.isChecked()
            write_record_income(is_record_income)
            file_path: str | None = None
            is_plugin_invoice = False
            error_text = "Rechnung konnte nicht erstellt werden."
            try:
                file_path, is_plugin_invoice = self.create_invoice_file(invoice_data, invoice_option, create_qr_code)
            except OSError as e:  # e.g. the last invoice is still open in Excel
                log.warning("Invoice not created: %s", e)
                error_text = f"{error_text} {get_file_error_text(e)}"
            if is_plugin_invoice:  # plugins open the file themselves and do not report a result
                self.mark_as_saved()
                if is_record_income:
                    self.ui.set_status("Rechnungen eines Plugins bitte selbst als Einnahme erfassen.", highlight=True)
            elif file_path is not None:
                self.mark_as_saved()
                if finish_invoice(self.ui, file_path, is_record_income, self.show_error):
                    self.close_without_question()  # the invoice is complete, stay open for corrections if the income has not been saved
            else:
                self.show_error(error_text)

    def read_ui_data_to_json(self) -> dict[str, Any]:
        """!
        @brief Read the invoice data from the dialog. In the simple mode the extended fields are ignored,
               seller, payment and buyer data come from the company data and the selected customer. Totals are not calculated.
        @return invoice data as JSON dictionary.
        """
        is_extended = self.cb_extended.isChecked()

        dialog = self.ui_invoice_data
        data: dict[str, Any] = {}
        data["title"] = dialog.le_invoice_title.text() if is_extended else ""  # Rechnungstitel
        data["number"] = dialog.le_invoice_number.text().strip()  # Rechnungsnummer (BT-1)
        invoice_date = dialog.de_invoice_date.date()
        data["issueDate"] = invoice_date.toString(QT_DATE_FORMAT_XML)  # Rechnungsdatum (BT-2)
        data["typeCode"] = dialog.combo_invoice_type.currentData() if is_extended else DEFAULT_INVOICE_TYPE  # Code für den Rechnungstyp (BT-3)
        data["currencyCode"] = dialog.combo_currency.currentData() if is_extended else CURRENCY_EURO  # Code für die Rechnungswährung (BT-5)
        if is_extended:
            data["dueDate"] = dialog.de_due_date.date().toString(QT_DATE_FORMAT_XML)  # Fälligkeitsdatum der Zahlung (BT-9)
        else:
            due_date = invoice_date.addDays(self.default_payment_days)
            data["dueDate"] = due_date.toString(QT_DATE_FORMAT_XML)
        data["deliveryDate"] = dialog.de_delivery_date.date().toString(QT_DATE_FORMAT_XML)  # Tatsächliches Lieferdatum (BT-72)
        # Anfangsdatum des Rechnungszeitraums (BT-73)
        data["billingPeriodStartDate"] = dialog.de_billing_period_start.date().toString(QT_DATE_FORMAT_XML) if dialog.cb_billing_period.isChecked() else ""
        data["billingPeriodEndDate"] = dialog.de_billing_period_end.date().toString(QT_DATE_FORMAT_XML) if dialog.cb_billing_period.isChecked() else ""  # Enddatum des Rechnungszeitraums (BT-74)
        data["buyerReference"] = dialog.le_buyer_reference.text() if is_extended else ""  # Käuferreferenz (BT-10)
        data["projectReference"] = dialog.le_project_number.text() if is_extended else ""  # Projektnummer (BT-11)
        data["contractReference"] = dialog.le_contract_number.text() if is_extended else ""  # Vertragsnummer (BT-12)
        data["purchaseOrderReference"] = dialog.le_order_number.text() if is_extended else ""  # Bestellnummer (BT-13)
        data["salesOrderReference"] = dialog.le_sales_order_number.text() if is_extended else ""  # Auftragsnummer (BT-14)
        if is_extended:
            # Wareneingangsmeldung (BT-15)
            data_receiving_advice_reference = data.setdefault("receivingAdviceReference", {})
            data_receiving_advice_reference["id"] = dialog.le_receiving_advice_referenced_document.text()
            data_receiving_advice_reference["issueDate"] = dialog.de_receiving_advice_referenced_document.date().toString(QT_DATE_FORMAT_XML)
            # Versandanzeige (BT-16)
            data_despatch_advice_reference = data.setdefault("despatchAdviceReference", {})
            data_despatch_advice_reference["id"] = dialog.le_despatch_advice_referenced_document.text()
            data_despatch_advice_reference["issueDate"] = dialog.de_despatch_advice_referenced_document.date().toString(QT_DATE_FORMAT_XML)
            # Ausschreibung/Los (BT-17)
            data_tender_references = data.setdefault("tenderReferences", [])
            reference = {}
            reference["id"] = dialog.le_tender_reference.text()
            reference["typeCode"] = "50"
            data_tender_references.append(reference)
            # Objektreferenz (BT-18)
            data_object_references = data.setdefault("objectReferences", [])
            reference = {}
            reference["id"] = dialog.le_object_reference.text()
            reference["typeCode"] = "130"
            data_object_references.append(reference)
            # Buchungskonto des Käufers (BT-19)
            data_buyer_accounting_accounts = data.setdefault("buyerAccountingAccounts", [])
            data_account = {}
            data_account["id"] = dialog.le_booking_account_buyer.text()
            data_buyer_accounting_accounts.append(data_account)
            # Rechnungsreferenz (BT-25, BT-26)
            data_invoice_references = data.setdefault("invoiceReferences", [])
            data_invoice_reference = {}
            data_invoice_reference["id"] = dialog.le_invoice_reference.text()  # ID (BT-25)
            data_invoice_reference["issueDate"] = dialog.de_invoice_reference.date().toString(QT_DATE_FORMAT_XML)  # Datum (BT-26)
            data_invoice_references.append(data_invoice_reference)
        # Freitext zur Rechnung (BT-22)
        data["note"] = dialog.pte_note.toPlainText()
        # Einleitungstext
        data["introText"] = dialog.pte_introduction_text.toPlainText() if is_extended else ""

        if is_extended:
            data_seller = data.setdefault("seller", {})
            data_seller["name"] = dialog.le_seller_company.text()  # Name des Verkäufers (BT-27)
            data_seller["tradeName"] = dialog.le_seller_trade_name.text()  # Handelsname (BT-28)
            data_seller["id"] = dialog.le_seller_identifier.text()  # Verkäuferkennung (BT-29)
            data_seller["tradeId"] = dialog.le_seller_register_number.text()  # Registernummer (BT-30)
            data_seller["vatId"] = dialog.le_seller_vat_id.text()  # Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31)
            data_seller["taxId"] = dialog.le_seller_tax_number.text()  # Steuernummer des Verkäufers (BT-32)
            data_seller["weeeId"] = dialog.le_seller_weee_number.text()  # WEEE-Nummer
            data_seller["legalInfo"] = dialog.pte_seller_legal_info.toPlainText()  # Rechtliche Informationen (BT-33)
            data_seller["electronicAddress"] = dialog.le_seller_electronic_address.text()  # seller electronic address (BT-34)
            data_seller["websiteText"] = dialog.le_seller_website.text()  # Webseite
            data_seller_address = data_seller.setdefault("address", {})
            data_seller_address["line1"] = dialog.le_seller_street_1.text()  # Zeile 1 der Verkäuferanschrift (BT-35)
            data_seller_address["line2"] = dialog.le_seller_street_2.text()  # Zeile 2 der Verkäuferanschrift (BT-36)
            data_seller_address["postCode"] = dialog.le_seller_plz.text()  # Postleitzahl der Verkäuferanschrift (BT-38)
            data_seller_address["city"] = dialog.le_seller_city.text()  # Stadt der Verkäuferanschrift (BT-37)
            data_seller_address["countryCode"] = dialog.combo_seller_country.currentData()  # Ländercode der Verkäuferanschrift (BT-40)
            data_seller_contact = data_seller.setdefault("contact", {})
            data_seller_contact["name"] = dialog.le_seller_contact_name.text()  # Kontaktstelle des Verkäufers (BT-41)
            data_seller_contact["email"] = dialog.le_seller_contact_mail.text()  # E-Mail-Adresse der Kontaktstelle des Verkäufers (BT-43)
            data_seller_contact["phone"] = dialog.le_seller_contact_phone.text()  # Telefonnummer der Kontaktstelle des Verkäufers (BT-42)
            data_seller_contact["fax"] = dialog.le_seller_contact_fax.text()  # Fax
            data_seller["logoData"] = dialog.lbl_seller_logo_path.text()  # Logo-Pfad
        else:
            logo_path = os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)
            write_company_to_json(data, self.ui.tab_settings.company_data, logo_path=logo_path)

        if is_extended:
            data_buyer = data.setdefault("buyer", {})
            data_buyer["name"] = dialog.le_buyer_company.text()  # Name des Käufers (BT-44)
            data_buyer["tradeName"] = dialog.le_buyer_trade_name.text()  # Handelsname (BT-45)
            data_buyer["id"] = dialog.le_buyer_identifier.text()  # Käuferkennung (BT-46)
            data_buyer["tradeId"] = dialog.le_buyer_register_number.text()  # Registernummer (BT-47)
            data_buyer["vatId"] = dialog.le_buyer_vat_id.text()  # Umsatzsteuer-Identifikationsnummer des Käufers (BT-48)
            data_buyer["electronicAddress"] = dialog.le_buyer_electronic_address.text()  # Elektronische Adresse (BT-49)
            data_buyer_address = data_buyer.setdefault("address", {})
            data_buyer_address["line1"] = dialog.le_buyer_street_1.text()  # Zeile 1 der Käuferanschrift (BT-50)
            data_buyer_address["line2"] = dialog.le_buyer_street_2.text()  # Zeile 2 der Käuferanschrift (BT-51)
            data_buyer_address["postCode"] = dialog.le_buyer_plz.text()  # Postleitzahl der Käuferanschrift (BT-53)
            data_buyer_address["city"] = dialog.le_buyer_city.text()  # Stadt der Käuferanschrift (BT-52)
            data_buyer_address["countryCode"] = dialog.combo_buyer_country.currentData()  # Ländercode der Käuferanschrift (BT-55)
            data_buyer_contact = data_buyer.setdefault("contact", {})
            data_buyer_contact["name"] = dialog.le_buyer_contact_name.text()  # Kontaktstelle des Käufers (BT-56)
            data_buyer_contact["email"] = dialog.le_buyer_contact_mail.text()  # E-Mail-Adresse der Kontaktstelle des Käufers (BT-58)
            data_buyer_contact["phone"] = dialog.le_buyer_contact_phone.text()  # Telefonnummer der Kontaktstelle des Käufers (BT-57)
        else:
            write_customer_to_json(data, self.customer)

        data_payment = data.setdefault("payment", {})
        if is_extended:
            data_payment_methods = data_payment.setdefault("methods", [])
            data_payment_method = {}
            data_payment_method["typeCode"] = dialog.combo_payment_method.currentData()  # Code für die Zahlungsart PAYMENT_METHOD (BT-81)
            data_payment_method["accountName"] = dialog.le_account_holder.text()  # Name des Zahlungskontos (BT-85)
            data_payment_method["iban"] = dialog.le_iban.text()  # Kennung des Zahlungskontos (BT-84)
            data_payment_method["bic"] = dialog.le_bic.text()  # Kennung des Zahlungsdienstleisters (BT-86)
            data_payment_method["bankName"] = dialog.le_bank_name.text()  # Name der Bank
            data_payment_methods.append(data_payment_method)
            data_payment["reference"] = dialog.le_payment_purpose.text()  # Verwendungszweck (BT-83)
        data_payment["terms"] = dialog.pte_payment_terms.toPlainText() if is_extended else ""  # Zahlungsbedingungen (BT-20)

        if is_extended:
            data_delivery = data.setdefault("delivery", {})
            data_delivery["recipientName"] = dialog.le_delivery_name.text()  # Name des Waren- oder Dienstleistungsempfängers (BT-70)
            data_delivery["locationId"] = dialog.le_delivery_place_identifier.text()  # Kennung des Lieferorts (BT-71)
            data_delivery_address = data_delivery.setdefault("address", {})
            data_delivery_address["line1"] = dialog.le_delivery_street_1.text()  # Zeile 1 der Lieferanschrift (BT-75)
            data_delivery_address["line2"] = dialog.le_delivery_street_2.text()  # Zeile 2 der Lieferanschrift (BT-76)
            data_delivery_address["line3"] = dialog.le_delivery_addition.text()  # Zeile 3 der Lieferanschrift (BT-165)
            data_delivery_address["postCode"] = dialog.le_delivery_plz.text()  # Postleitzahl der Lieferanschrift (BT-78)
            delivery_city = dialog.le_delivery_city.text()
            data_delivery_address["city"] = delivery_city  # Stadt der Lieferanschrift (BT-77)
            if delivery_city:  # set only country if city present
                data_delivery_address["countryCode"] = dialog.combo_delivery_country.currentData()  # Ländercode der Lieferanschrift (BT-80)
            else:
                data_delivery_address["countryCode"] = ""
            data_delivery_address["region"] = dialog.le_delivery_region.text()  # Region der Lieferanschrift (BT-79)

        # position
        data_items = data.setdefault("items", [])
        data_taxes = data.setdefault("taxes", {})
        for _item_pos, item_dialog in enumerate(self.item_widgets):
            data_item: dict[str, Any] = {}
            data_item["name"] = item_dialog.le_item_name.text()  # Name (BT-153)
            vat_rate = item_dialog.dsb_item_vat_rate.value()  # Umsatzsteuersatz für den in Rechnung gestellten Artikel (BT-152)
            data_item["vatRate"] = vat_rate
            # Code der Umsatzsteuerkategorie des in Rechnung gestellten Artikels (BT-151)
            vat_code = item_dialog.combo_item_vat_code.currentData() if is_extended else self.get_simple_vat_code(vat_rate)
            data_item["vatCode"] = vat_code
            data_item["id"] = item_dialog.le_item_id.text() if (is_extended or self.is_beverage_mode) else ""  # Artikel-Nr. (BT-155)
            is_billing_period_used = is_extended and item_dialog.cb_item_billing_period.isChecked()
            data_item["billingPeriodStart"] = item_dialog.de_item_billing_period_start.date().toString(QT_DATE_FORMAT_XML) if is_billing_period_used else ""  # Startdatum (BT-134)
            data_item["billingPeriodEnd"] = item_dialog.de_item_billing_period_end.date().toString(QT_DATE_FORMAT_XML) if is_billing_period_used else ""  # Enddatum (BT-135)
            data_item["orderPosition"] = item_dialog.le_item_order_position.text() if is_extended else ""  # Referenz zur Bestellposition (BT-132)
            object_reference = item_dialog.le_object_reference.text() if is_extended else ""  # Objektkennung auf Ebene der Rechnungsposition (BT-128)
            if object_reference:
                data_object_references = data_item.setdefault("objectReferences", [])
                reference = {}
                reference["id"] = object_reference
                reference["typeCode"] = "130"
                data_object_references.append(reference)
            data_item["description"] = item_dialog.pte_item_description.toPlainText()  # Artikelbeschreibung (BT-154)
            data_item["quantity"] = item_dialog.dsb_item_quantity.value()  # Menge (BT-129)
            data_item["quantityUnit"] = item_dialog.combo_item_quantity_unit.currentData()  # Einheit (BT-130) UNIT
            data_item["netUnitPrice"] = item_dialog.dsb_item_net_unit_price.value()  # Einzelpreis (Netto) (BT-146)
            data_item["basisQuantity"] = item_dialog.dsb_item_basis_quantity.value() if is_extended else 1  # Basismenge zum Artikelpreis (BT-149)
            data_items.append(data_item)

        # deposit position
        has_deposit_entries = hasattr(self, "deposit_widget") and any(
            r.sb_delivered.value() > 0 or r.sb_returned.value() > 0 for r in self.deposit_widget.rows
        )
        if hasattr(self, "deposit_item") and has_deposit_entries:
            deposit_data: dict[str, Any] = {}
            deposit_data["name"] = self.deposit_item.le_item_name.text()
            deposit_data["vatRate"] = self.deposit_item.dsb_item_vat_rate.value()
            deposit_data["vatCode"] = self.get_simple_vat_code(deposit_data["vatRate"])
            deposit_data["id"] = ""
            deposit_data["billingPeriodStart"] = ""
            deposit_data["billingPeriodEnd"] = ""
            deposit_data["orderPosition"] = ""
            deposit_data["description"] = self.deposit_item.pte_item_description.toPlainText()
            deposit_data["quantity"] = 1
            deposit_data["quantityUnit"] = DEPOSIT_QUANTITY_UNIT
            deposit_data["netUnitPrice"] = self.deposit_item.dsb_item_net_unit_price.value()
            deposit_data["basisQuantity"] = 1
            deposit_data["isDeposit"] = True
            data_items.append(deposit_data)

        if is_extended:
            # Nachlässe
            data_allowances = data.setdefault("allowances", [])
            for allowance_dialog in self.discount_widgets:
                data_allowance: dict[str, Any] = {}
                data_allowance["basisAmount"] = allowance_dialog.dsb_basis_amount.value()  # Grundbetrag (BT-93)
                data_allowance["netAmount"] = allowance_dialog.dsb_net_amount.value()  # Betrag (Netto) (BT-92)
                data_allowance["percent"] = allowance_dialog.dsb_percent.value()  # Prozent (BT-94)
                data_allowance["reason"] = allowance_dialog.le_reason.text()  # Grund (BT-97)
                data_allowance["reasonCode"] = allowance_dialog.combo_reason_code.currentData()  # Code des Grundes (BT-98)
                data_allowance["vatCode"] = allowance_dialog.combo_vat_code.currentData()  # Steuerkategorie (BT-95)
                data_allowance["vatRate"] = allowance_dialog.dsb_vat_rate.value()  # Steuersatz (BT-96)
                data_allowances.append(data_allowance)
            # Zuschläge
            data_charges = data.setdefault("charges", [])
            for charge_dialog in self.surcharge_widgets:
                data_charge: dict[str, Any] = {}
                data_charge["basisAmount"] = charge_dialog.dsb_basis_amount.value()  # Grundbetrag (BT-100)
                data_charge["netAmount"] = charge_dialog.dsb_net_amount.value()  # Betrag (Netto) (BT-99)
                data_charge["percent"] = charge_dialog.dsb_percent.value()  # Prozent (BT-101)
                data_charge["reason"] = charge_dialog.le_reason.text()  # Grund (BT-104)
                data_charge["reasonCode"] = charge_dialog.combo_reason_code.currentData()  # Code des Grundes (BT-105)
                data_charge["vatCode"] = charge_dialog.combo_vat_code.currentData()  # Steuerkategorie (BT-102)
                data_charge["vatRate"] = charge_dialog.dsb_vat_rate.value()  # Steuersatz (BT-103)
                data_charges.append(data_charge)

        # Steuern (nur die Befreiungsgründe, der Rest wird errechnet)
        for data_entry in data_items + data.get("allowances", []) + data.get("charges", []):
            data_taxes[get_vat_key(data_entry["vatCode"], data_entry["vatRate"])] = self.get_exemption(data_entry["vatCode"], data_entry["vatRate"])

        # Gesamtsummen (nur die Eingaben der Rest wird errechnet)
        data_totals = data.setdefault("totals", {})
        data_totals["paidAmount"] = dialog.dsb_paid_amount.value() if is_extended else 0  # Vorauszahlungsbetrag (BT-113)
        data_totals["roundingAmount"] = dialog.dsb_rounding_amount.value() if is_extended else 0  # Rundungsbetrag (BT-114)

        return data

    def write_json_data_to_ui(self, data: dict[str, Any]) -> None:
        """!
        @brief Populate invoice dialog fields from ZUGFeRD/XRechnung JSON data. The dates and numbers of the invoice are not imported.
        @param data : invoice data as JSON dictionary.
        """
        dialog = self.ui_invoice_data
        # Code für den Rechnungstyp (BT-3)
        set_combo_box_value(dialog.combo_invoice_type, data.get("typeCode"), INVOICE_TYPE)
        dialog.le_invoice_title.setText(data.get("title") or self.get_invoice_title())  # Rechnungstitel, e-invoices do not contain a title
        # Code für die Rechnungswährung (BT-5)
        set_combo_box_value(dialog.combo_currency, data.get("currencyCode"), CURRENCY)
        # Wareneingangsmeldung (BT-15)
        receiving_advice_reference = data.get("receivingAdviceReference")
        if receiving_advice_reference:
            dialog.le_receiving_advice_referenced_document.setText(receiving_advice_reference.get("id", ""))
            receiving_advice_reference_date = receiving_advice_reference.get("issueDate")
            set_date_optional(dialog.de_receiving_advice_referenced_document, receiving_advice_reference_date)
        else:
            dialog.le_receiving_advice_referenced_document.setText("")
        # Versandanzeige (BT-16)
        despatch_advice_reference = data.get("despatchAdviceReference")
        if despatch_advice_reference:
            dialog.le_despatch_advice_referenced_document.setText(despatch_advice_reference.get("id", ""))
            despatch_advice_reference_date = despatch_advice_reference.get("issueDate")
            set_date_optional(dialog.de_despatch_advice_referenced_document, despatch_advice_reference_date)
        else:
            dialog.le_despatch_advice_referenced_document.setText("")
        # Ausschreibung/Los (BT-17)
        tender_references = data.get("tenderReferences", [])
        if len(tender_references) > 0:
            dialog.le_tender_reference.setText(tender_references[0].get("id", ""))
        else:
            dialog.le_tender_reference.setText("")
        # Objektreferenz (BT-18)
        object_references = data.get("objectReferences", [])
        if len(object_references) > 0:
            dialog.le_object_reference.setText(object_references[0].get("id", ""))
        else:
            dialog.le_object_reference.setText("")
        # Buchungskonto des Käufers (BT-19)
        buyer_accounting_accounts = data.get("buyerAccountingAccounts", [])
        if len(buyer_accounting_accounts) > 0:
            dialog.le_booking_account_buyer.setText(buyer_accounting_accounts[0].get("id", ""))
        else:
            dialog.le_booking_account_buyer.setText("")
        # Rechnungsreferenz (BT-25, BT-26)
        invoice_references = data.get("invoiceReferences", [])
        if len(invoice_references) > 0:
            dialog.le_invoice_reference.setText(invoice_references[0].get("id", ""))
            invoice_reference_date = invoice_references[0].get("issueDate")
            set_date_optional(dialog.de_invoice_reference, invoice_reference_date)
        else:
            dialog.le_invoice_reference.setText("")
        dialog.pte_note.setPlainText(data.get("note", ""))  # Bemerkung (BT-22)
        dialog.pte_introduction_text.setPlainText(data.get("introText", ""))  # Einleitungstext

        data_seller = data.setdefault("seller", {})
        dialog.le_seller_company.setText(data_seller.get("name", ""))  # Name des Verkäufers (BT-27)
        dialog.le_seller_trade_name.setText(data_seller.get("tradeName", ""))  # Handelsname (BT-28)
        dialog.le_seller_identifier.setText(data_seller.get("id", ""))  # Verkäuferkennung (BT-29)
        dialog.le_seller_register_number.setText(data_seller.get("tradeId", ""))  # Registernummer (BT-30)
        dialog.le_seller_vat_id.setText((data_seller.get("vatId") or "").replace(MISSING_TAX_ID, ""))  # Umsatzsteuer-Identifikationsnummer des Verkäufers (BT-31)
        dialog.le_seller_tax_number.setText((data_seller.get("taxId") or "").replace(MISSING_TAX_ID, ""))  # Steuernummer des Verkäufers (BT-32)
        dialog.le_seller_weee_number.setText(data_seller.get("weeeId", ""))  # WEEE-Nummer
        dialog.pte_seller_legal_info.setPlainText(data_seller.get("legalInfo", ""))  # Rechtliche Informationen (BT-33)
        dialog.le_seller_electronic_address.setText(data_seller.get("electronicAddress", ""))  # seller electronic address (BT-34)
        dialog.le_seller_website.setText(data_seller.get("websiteText", ""))  # Webseite
        data_seller_address = data_seller.setdefault("address", {})
        dialog.le_seller_street_1.setText(data_seller_address.get("line1", ""))  # Zeile 1 der Verkäuferanschrift (BT-35)
        dialog.le_seller_street_2.setText(data_seller_address.get("line2", ""))  # Zeile 2 der Verkäuferanschrift (BT-36)
        dialog.le_seller_plz.setText(data_seller_address.get("postCode", ""))  # Postleitzahl der Verkäuferanschrift (BT-38)
        dialog.le_seller_city.setText(data_seller_address.get("city", ""))  # Stadt der Verkäuferanschrift (BT-37)
        # Ländercode der Verkäuferanschrift (BT-40)
        set_combo_box_value(dialog.combo_seller_country, data_seller_address.get("countryCode"), COUNTRY_CODE)
        data_seller_contact = data_seller.setdefault("contact", {})
        dialog.le_seller_contact_name.setText(data_seller_contact.get("name", ""))  # Kontaktstelle des Verkäufers (BT-41)
        dialog.le_seller_contact_mail.setText(data_seller_contact.get("email", ""))  # E-Mail-Adresse der Kontaktstelle des Verkäufers (BT-43)
        dialog.le_seller_contact_phone.setText(data_seller_contact.get("phone", ""))  # Telefonnummer der Kontaktstelle des Verkäufers (BT-42)
        dialog.le_seller_contact_fax.setText(data_seller_contact.get("fax", ""))  # seller fax
        logo_path = data_seller.get("logoData")
        if logo_path:  # e-invoices do not contain a logo, keep the current one
            self.select_logo(logo_path)  # seller logo

        data_buyer = data.setdefault("buyer", {})
        dialog.le_buyer_company.setText(data_buyer.get("name", ""))  # Name des Käufers (BT-44)
        dialog.le_buyer_trade_name.setText(data_buyer.get("tradeName", ""))  # Handelsname (BT-45)
        dialog.le_buyer_identifier.setText(data_buyer.get("id", ""))  # Käuferkennung (BT-46)
        dialog.le_buyer_register_number.setText(data_buyer.get("tradeId", ""))  # Registernummer (BT-47)
        dialog.le_buyer_vat_id.setText(data_buyer.get("vatId", ""))  # Umsatzsteuer-Identifikationsnummer des Käufers (BT-48)
        dialog.le_buyer_electronic_address.setText(data_buyer.get("electronicAddress", ""))  # Elektronische Adresse (BT-49)
        data_buyer_address = data_buyer.setdefault("address", {})
        dialog.le_buyer_street_1.setText(data_buyer_address.get("line1", ""))  # Zeile 1 der Käuferanschrift (BT-50)
        dialog.le_buyer_street_2.setText(data_buyer_address.get("line2", ""))  # Zeile 2 der Käuferanschrift (BT-51)
        dialog.le_buyer_plz.setText(data_buyer_address.get("postCode", ""))  # Postleitzahl der Käuferanschrift (BT-53)
        dialog.le_buyer_city.setText(data_buyer_address.get("city", ""))  # Stadt der Käuferanschrift (BT-52)
        # Ländercode der Käuferanschrift (BT-55)
        set_combo_box_value(dialog.combo_buyer_country, data_buyer_address.get("countryCode"), COUNTRY_CODE)
        data_buyer_contact = data_buyer.setdefault("contact", {})
        dialog.le_buyer_contact_name.setText(data_buyer_contact.get("name", ""))  # Kontaktstelle des Käufers (BT-56)
        dialog.le_buyer_contact_mail.setText(data_buyer_contact.get("email", ""))  # E-Mail-Adresse der Kontaktstelle des Käufers (BT-58)
        dialog.le_buyer_contact_phone.setText(data_buyer_contact.get("phone", ""))  # Telefonnummer der Kontaktstelle des Käufers (BT-57)

        data_payment = data.setdefault("payment", {})
        data_payment_methods = data_payment.setdefault("methods", [])
        data_payment_method = data_payment_methods[0] if (len(data_payment_methods) > 0) else {}
        # Code für die Zahlungsart PAYMENT_METHOD (BT-81)
        set_combo_box_value(dialog.combo_payment_method, data_payment_method.get("typeCode"), PAYMENT_METHOD)
        dialog.le_account_holder.setText(data_payment_method.get("accountName", ""))  # Name des Zahlungskontos (BT-85)
        dialog.le_iban.setText(data_payment_method.get("iban", ""))  # Kennung des Zahlungskontos (BT-84)
        dialog.le_bic.setText(data_payment_method.get("bic", ""))  # Kennung des Zahlungsdienstleisters (BT-86)
        dialog.le_bank_name.setText(data_payment_method.get("bankName", ""))  # bank name

        data_delivery = data.setdefault("delivery", {})
        dialog.le_delivery_name.setText(data_delivery.get("recipientName", ""))  # Name des Waren- oder Dienstleistungsempfängers (BT-70)
        dialog.le_delivery_place_identifier.setText(data_delivery.get("locationId", ""))  # Kennung des Lieferorts (BT-71)
        data_delivery_address = data_delivery.setdefault("address", {})
        dialog.le_delivery_street_1.setText(data_delivery_address.get("line1", ""))  # Zeile 1 der Lieferanschrift (BT-75)
        dialog.le_delivery_street_2.setText(data_delivery_address.get("line2", ""))  # Zeile 2 der Lieferanschrift (BT-76)
        dialog.le_delivery_addition.setText(data_delivery_address.get("line3", ""))  # Zeile 3 der Lieferanschrift (BT-165)
        dialog.le_delivery_plz.setText(data_delivery_address.get("postCode", ""))  # Postleitzahl der Lieferanschrift (BT-78)
        dialog.le_delivery_city.setText(data_delivery_address.get("city", ""))  # Stadt der Lieferanschrift (BT-77)
        # Ländercode der Lieferanschrift (BT-80)
        set_combo_box_value(dialog.combo_delivery_country, data_delivery_address.get("countryCode"), COUNTRY_CODE)
        dialog.le_delivery_region.setText(data_delivery_address.get("region", ""))  # Region der Lieferanschrift (BT-79)
        # remove existing discounts, surcharges and additional items
        while self.discount_widgets:
            self.remove_discount()
        while self.surcharge_widgets:
            self.remove_surcharge()
        existing_items = len(self.item_widgets)
        if existing_items > 1:
            for _i in range(existing_items - 1):
                self.remove_item()

        for item_idx, data_item in enumerate(data.setdefault("items", [])):
            if item_idx >= len(self.item_widgets):  # the beverage mode allows to delete all items
                self.add_item()
            item_dialog: Ui_InvoiceItemData = self.item_widgets[item_idx]
            item_dialog.le_item_name.setText(data_item.get("name", ""))  # Name (BT-153)
            item_dialog.dsb_item_vat_rate.setValue(data_item.get("vatRate", self.default_tax_rate))  # Umsatzsteuersatz für den in Rechnung gestellten Artikel (BT-152)
            # Code der Umsatzsteuerkategorie des in Rechnung gestellten Artikels (BT-151)
            set_combo_box_value(item_dialog.combo_item_vat_code, data_item.get("vatCode"), VAT_CODE)
            item_dialog.le_item_id.setText(data_item.get("id", ""))  # Artikel-Nr. (BT-155)
            # Startdatum (BT-134)
            item_billing_period_start = data_item.get("billingPeriodStart")
            set_date_optional(item_dialog.de_item_billing_period_start, item_billing_period_start)
            # Enddatum (BT-135)
            item_billing_period_end = data_item.get("billingPeriodEnd")
            set_date_optional(item_dialog.de_item_billing_period_end, item_billing_period_end)
            item_dialog.cb_item_billing_period.setChecked(bool(item_billing_period_start or item_billing_period_end))
            item_dialog.le_item_order_position.setText(data_item.get("orderPosition", ""))  # Referenz zur Bestellposition (BT-132)
            # Objektkennung auf Ebene der Rechnungsposition (BT-128)
            item_object_references = data_item.get("objectReferences", [])
            if len(item_object_references) > 0:
                item_dialog.le_object_reference.setText(item_object_references[0].get("id", ""))
            else:
                item_dialog.le_object_reference.setText("")
            item_dialog.pte_item_description.setPlainText(data_item.get("description", ""))  # Artikelbeschreibung (BT-154)
            quantity = data_item.get("quantity", 1)
            net_unit_price = data_item.get("netUnitPrice", 0)
            if quantity < 0:  # only the price can be negative in the dialog
                quantity = -quantity
                net_unit_price = -net_unit_price
            item_dialog.dsb_item_quantity.setValue(quantity)  # Menge (BT-129)
            # Einheit (BT-130) UNIT
            set_combo_box_value(item_dialog.combo_item_quantity_unit, data_item.get("quantityUnit"), UNIT)
            self.set_net_unit_price(item_dialog, net_unit_price)  # Einzelpreis (Netto) (BT-146)
            item_dialog.dsb_item_basis_quantity.setValue(data_item.get("basisQuantity", 1))  # Basismenge zum Artikelpreis (BT-149)

        # Nachlässe
        for allowance_idx, data_allowance in enumerate(data.setdefault("allowances", [])):
            self.add_discount()
            discount_dialog: Ui_InvoiceDiscountsData = self.discount_widgets[allowance_idx]
            discount_dialog.dsb_basis_amount.setValue(data_allowance.get("basisAmount", 0))  # Grundbetrag (BT-93)
            discount_dialog.dsb_net_amount.setValue(data_allowance.get("netAmount", 0))  # Betrag (Netto) (BT-92)
            if data_allowance.get("percent"):  # optional, otherwise the net amount would be set to 0
                discount_dialog.dsb_percent.setValue(data_allowance["percent"])  # Prozent (BT-94)
            discount_dialog.le_reason.setText(data_allowance.get("reason", ""))  # Grund (BT-97)
            # Code des Grundes (BT-98)
            set_combo_box_value(discount_dialog.combo_reason_code, data_allowance.get("reasonCode"), ALLOWANCE_REASON_CODE)
            # Steuerkategorie (BT-95)
            set_combo_box_value(discount_dialog.combo_vat_code, data_allowance.get("vatCode"), VAT_CODE)
            discount_dialog.dsb_vat_rate.setValue(data_allowance.get("vatRate", self.default_tax_rate))  # Steuersatz (BT-96)

        # Zuschläge
        for charge_idx, data_charge in enumerate(data.setdefault("charges", [])):
            self.add_surcharge()
            charge_dialog: Ui_InvoiceSurchargesData = self.surcharge_widgets[charge_idx]
            charge_dialog.dsb_basis_amount.setValue(data_charge.get("basisAmount", 0))  # Grundbetrag (BT-100)
            charge_dialog.dsb_net_amount.setValue(data_charge.get("netAmount", 0))  # Betrag (Netto) (BT-99)
            if data_charge.get("percent"):  # optional, otherwise the net amount would be set to 0
                charge_dialog.dsb_percent.setValue(data_charge["percent"])  # Prozent (BT-101)
            charge_dialog.le_reason.setText(data_charge.get("reason", ""))  # Grund (BT-104)
            # Code des Grundes (BT-105)
            set_combo_box_value(charge_dialog.combo_reason_code, data_charge.get("reasonCode"), CHARGE_REASON_CODE)
            # Steuerkategorie (BT-102)
            set_combo_box_value(charge_dialog.combo_vat_code, data_charge.get("vatCode"), VAT_CODE)
            charge_dialog.dsb_vat_rate.setValue(data_charge.get("vatRate", self.default_tax_rate))  # Steuersatz (BT-103)

        self.update_tax_widgets(data)  # update taxes to write exemption reason to UI

        data_totals = data.setdefault("totals", {})
        dialog.dsb_paid_amount.setValue(data_totals.get("paidAmount", 0) or 0)  # Vorauszahlungsbetrag (BT-113)
        dialog.dsb_rounding_amount.setValue(data_totals.get("roundingAmount", 0) or 0)  # Rundungsbetrag (BT-114)
