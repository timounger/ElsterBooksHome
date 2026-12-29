"""!
********************************************************************************
@file   customer_dialog.py
@brief  Base class for dialogs to create an invoice for a customer.
********************************************************************************
"""

import logging
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QCompleter, QToolButton

from Source.Controller.input_dialog import UnsavedChangesDialog
from Source.Model.contacts import EContactFields
from Source.Model.data_handler import normalize_text

log = logging.getLogger(__name__)


class CustomerDialog(UnsavedChangesDialog):
    """!
    @brief Base class for dialogs with a customer that is selected from the contacts.
           The user interface of the derived class has to provide the widgets declared here.
    """
    combo_contact_template: QComboBox
    btn_new_contact: QToolButton
    customer: dict[Any, Any] | None

    def init_customer_selection(self, uid: str | None, is_first_selected: bool = False) -> None:
        """!
        @brief Fill the selection of the customer.
        @param uid : UID of the contact to select, None to start without a customer.
        @param is_first_selected : True to select the first contact if there is no UID.
        """
        self.combo_contact_template.setEditable(True)
        self.combo_contact_template.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        contact_completer = self.combo_contact_template.completer()
        if contact_completer is not None:
            contact_completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            contact_completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.combo_contact_template.activated.connect(self.contact_template_activated)
        self.btn_new_contact.clicked.connect(self.new_contact_clicked)
        contacts = self.ui.tab_contacts.contacts
        if (not uid) and is_first_selected and contacts:
            uid = contacts[0][EContactFields.ID]
        self.fill_customers(uid)

    def fill_customers(self, uid: str | None) -> None:
        """!
        @brief Fill the list of customers with the contacts and select a customer.
        @param uid : UID of the contact to select, None to select nothing.
        """
        index_to_set = -1
        self.combo_contact_template.clear()
        for i, contact in enumerate(self.ui.tab_contacts.contacts):
            self.combo_contact_template.addItem(contact[EContactFields.NAME].replace("\n", " "), contact)  # show in single row
            if uid and (contact[EContactFields.ID] == uid):
                index_to_set = i
        self.combo_contact_template.setCurrentIndex(index_to_set)
        if index_to_set >= 0:
            self.contact_template_activated(index_to_set)

    def new_contact_clicked(self) -> None:
        """!
        @brief Open the dialog to create a contact and select the new contact as customer. Nothing is changed if no contact has been saved.
        """
        known_uids = {contact[EContactFields.ID] for contact in self.ui.tab_contacts.contacts}
        self.ui.tab_contacts.new_contact()
        new_uid = next((contact[EContactFields.ID] for contact in self.ui.tab_contacts.contacts if contact[EContactFields.ID] not in known_uids), None)
        if new_uid is not None:
            self.clear_error()
            self.combo_contact_template.setStyleSheet("border: 1px solid palette(dark);")
            self.fill_customers(new_uid)

    def get_customer_error(self) -> str:
        """!
        @brief Check that the visible text is the selected customer. The previous customer stays selected
               if another name is entered without choosing it from the list.
        @return error text, empty if a customer is selected.
        """
        combo_box = self.combo_contact_template
        text = normalize_text(combo_box.currentText())
        if not text:
            error = "Kein Kunde ausgewählt."
        elif (combo_box.currentIndex() < 0) or (text != normalize_text(combo_box.itemText(combo_box.currentIndex()))):
            error = f"Kunde „{combo_box.currentText().strip()}“ ist nicht ausgewählt. Bitte einen Kunden aus der Liste wählen."
        else:
            error = ""
        return error

    def contact_template_activated(self, _index: int) -> None:
        """!
        @brief Contact was selected as customer. Has to be implemented by the derived class.
        @param _index : index of the selected contact.
        """
        raise NotImplementedError
