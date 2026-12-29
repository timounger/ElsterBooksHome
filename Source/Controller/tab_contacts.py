"""!
********************************************************************************
@file   tab_contacts.py
@brief  Tab for managing contacts.
********************************************************************************
"""

import logging
from typing import Any, TYPE_CHECKING
import re
from urllib.parse import quote

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import QDesktopServices

from Source.Util.app_data import ICON_CONTACT_LIGHT, ICON_CONTACT_DARK, KEY_CONTACTS_COLUMN
from Source.Controller.table_filter import TableFilter, CellData
from Source.Controller.dialog_contact import ContactDialog, EMAIL_REGEX
from Source.Model.contacts import read_contacts, EContactFields, add_contact, delete_contact, \
    CONTACT_CONTACT_FIELD, CONTACT_ADDRESS_FIELD
from Source.Model.company import ECompanyFields, COMPANY_ADDRESS_FIELD, COMPANY_CONTACT_FIELD, \
    COMPANY_DEFAULT_FIELD, COMPANY_PAYMENT_FIELD
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

EMAIL = "E-Mail"
COLUMN_NAMES = ["Handelspartner", "Kontaktperson", "Straße", "PLZ", "Ort", EMAIL, "ID"]
EMAIL_IDX = COLUMN_NAMES.index(EMAIL)


class TabContacts:
    """!
    @brief Controller for the Contacts tab.
    @param ui : main window
    @param tab_idx : Index of the tab in the tab widget.
    """

    def __init__(self, ui: "MainWindow", tab_idx: int) -> None:
        self.ui = ui
        title = "Kontakte"
        ui.tabWidget.setTabText(tab_idx, title)
        self.table_filter = TableFilter(ui, ui.tabWidget, tab_idx, title,
                                        btn_1_name="Kontakt anlegen", btn_1_cb=self.new_contact,
                                        table_double_click_func=self.on_item_double_clicked, table_header=COLUMN_NAMES,
                                        sort_idx=0, is_ascending=True, fill_column_idx=len(COLUMN_NAMES) - 3,
                                        delete_func=delete_contact, update_table_func=self.set_table_data,
                                        column_setting_key=KEY_CONTACTS_COLUMN,
                                        is_invoice_creation_enabled=True)
        self.contacts: list[dict[EContactFields | str, Any]] = []
        self.table_filter.lbl_drag.setText("")  # contacts can not drop file

    def set_table_data(self, rewrite_files: bool = False, rename_files: bool = False, update_dashboard: bool = True) -> None:
        """!
        @brief Populate the contacts table with data.
        @param rewrite_files : write all data files again with the current structure
        @param rename_files : rename the files to match their data, only used if the files are written again
        @param update_dashboard : update dashboard
        """
        self.contacts = read_contacts(self.ui.model.data_path)
        icon = ICON_CONTACT_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_CONTACT_DARK
        rows = []
        for contact in self.contacts:
            contact_contact = contact[CONTACT_CONTACT_FIELD]
            contact_address = contact[CONTACT_ADDRESS_FIELD]
            if rewrite_files:
                add_contact(self.ui.model.data_path, self.ui.model.is_git_add_enabled, contact, contact[EContactFields.ID], rename=rename_files)
            person = " ".join(filter(None, [contact_contact[EContactFields.FIRST_NAME], contact_contact[EContactFields.LAST_NAME]]))
            row = [
                CellData(text=contact[EContactFields.NAME], icon=icon),
                CellData(text=person),
                CellData(text=contact_address[EContactFields.STREET_1]),
                CellData(text=contact_address[EContactFields.PLZ], right_align=True),
                CellData(text=contact_address[EContactFields.CITY]),
                CellData(text=contact_contact[EContactFields.MAIL]),
                CellData(text=contact[EContactFields.ID]),
            ]
            rows.append(row)
        self.table_filter.update_table(rows)
        self.table_filter.table.setColumnHidden(len(COLUMN_NAMES) - 1, True)
        if update_dashboard:
            self.ui.tab_dashboard.update_dashboard_data()

    def fill_mail_template(self, template: str) -> str:
        """!
        @brief Replace placeholder fields in the mail template with company data.
        @param template : Mail template text with placeholders.
        @return Mail text with resolved placeholders.
        """

        company = self.ui.tab_settings.company_data
        company_address = company[COMPANY_ADDRESS_FIELD]
        company_contact = company[COMPANY_CONTACT_FIELD]
        company_payment = company[COMPANY_PAYMENT_FIELD]

        text_blocks = {
            "name": company[ECompanyFields.NAME],
            "tradeName": company[ECompanyFields.TRADE_NAME],
            "tradeId": company[ECompanyFields.TRADE_ID],
            "vatId": company[ECompanyFields.VAT_ID],
            "taxId": company[ECompanyFields.TAX_ID],
            "legalInfo": company[ECompanyFields.LEGAL_INFO],
            "electronicAddress": company[ECompanyFields.ELECTRONIC_ADDRESS],
            "websiteText": company[ECompanyFields.WEBSITE_TEXT],
            "line1": company_address[ECompanyFields.STREET_1],
            "line2": company_address[ECompanyFields.STREET_2],
            "postCode": company_address[ECompanyFields.PLZ],
            "city": company_address[ECompanyFields.CITY],
            "countryCode": company_address[ECompanyFields.COUNTRY],
            "firstName": company_contact[ECompanyFields.FIRST_NAME],
            "lastName": company_contact[ECompanyFields.LAST_NAME],
            "email": company_contact[ECompanyFields.MAIL],
            "phone": company_contact[ECompanyFields.PHONE],
            "bankName": company_payment[ECompanyFields.BANK_NAME],
            "iban": company_payment[ECompanyFields.BANK_IBAN],
            "bic": company_payment[ECompanyFields.BANK_BIC],
            "accountName": company_payment[ECompanyFields.ACCOUNT_HOLDER]
        }
        for text_block, text_value in text_blocks.items():
            template = template.replace(f"[%{text_block}%]", text_value)  # format: [%TEXT_BLOCK%]
        return template

    def on_item_double_clicked(self, row: int, col: int, value: str) -> None:
        """!
        @brief Handle double-click events on a table entry. A valid e-mail address opens the mail program, all other cells open the contact.
        @param row : clicked row index
        @param col : clicked column index
        @param value : value of clicked cell
        """
        if (col == EMAIL_IDX) and value and (re.match(EMAIL_REGEX, value) is not None):
            subject = self.fill_mail_template(self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.MAIL_SUBJECT])
            body = self.fill_mail_template(self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.MAIL_TEXT])
            company = self.ui.tab_settings.company_data
            company_contact = company[COMPANY_CONTACT_FIELD]
            sender_mail = company_contact[ECompanyFields.MAIL]
            parameters = {"from": sender_mail, "subject": subject, "body": body.replace("\n", "\r\n")}
            query = "&".join(f"{name}={quote(text, safe='')}" for name, text in parameters.items())  # e.g. "&" and "#" would end the text otherwise
            url = QUrl(f"mailto:{quote(value, safe='@')}?{query}")
            QDesktopServices.openUrl(url)
        else:
            model = self.table_filter.table.model()
            assert model is not None
            uid_index = model.index(row, len(COLUMN_NAMES) - 1)
            uid = model.data(uid_index, Qt.ItemDataRole.DisplayRole)

            if uid:
                self.open_contact(uid)

    def open_contact(self, uid: str) -> None:
        """!
        @brief Open the dialog of the contact with the given UID.
        @param uid : Unique contact identifier.
        """
        found_contact = next((contact for contact in self.contacts if contact[EContactFields.ID] == uid), None)
        if found_contact is not None:
            ContactDialog(self.ui, found_contact, uid)
            self.set_table_data()
        else:
            self.ui.set_status("Kontakt nicht gefunden", highlight=True)  # state not possible

    def new_contact(self) -> None:
        """!
        @brief Open the dialog to create a new contact.
        """
        ContactDialog(self.ui)
        self.set_table_data()
