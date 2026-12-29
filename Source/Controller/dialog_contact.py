"""!
********************************************************************************
@file   dialog_contact.py
@brief  Contact management dialog
********************************************************************************
"""

import copy
import logging
import re
from functools import partial
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import Qt

from Source.Util.app_data import thread_dialog
from Source.Controller.input_dialog import InputDialog
from Source.Views.dialogs.dialog_contact_ui import Ui_DialogContact
from Source.Model.contacts import EContactFields, add_contact, delete_contact, CONTACT_CONTACT_FIELD, \
    CONTACT_ADDRESS_FIELD, CONTACT_TEMPLATE
from Source.Model.data_handler import COUNTRY_GERMANY, get_delete_status, is_json_data_changed, normalize_text
from Source.Model.ZUGFeRD.drafthorse_data import COUNTRY_CODE
from Source.Model.ZUGFeRD.drafthorse_import import set_combo_box_items
from Source.Worker.vat_validation import VatValidation, get_vat_format_error, is_vat_format_valid, normalize_vat_id, VAT_PATTERNS
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

WINDOW_SETTINGS_NAME = "contact_"  # name to store size and position of the dialog
EMAIL_REGEX = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"


class ContactDialog(InputDialog, Ui_DialogContact):
    """!
    @brief Dialog for creating and editing contact records.
    @param ui : main window.
    @param data : Optional existing contact data to edit.
    @param uid : Optional unique ID of the contact.
    """

    def __init__(self, ui: "MainWindow", data: dict[EContactFields | str, Any] | None = None, uid: str | None = None,  # pylint: disable=keyword-arg-before-vararg
                 *args: Any, **kwargs: Any) -> None:
        super().__init__(parent=ui, *args, **kwargs)
        self.setupUi(self)
        self.setWindowFlags(Qt.WindowType.Window)  # set all window buttons (e.g max window size)
        self.setMinimumWidth(600)
        self.setMinimumHeight(500)
        self.ui = ui
        self.data = data
        self.original_data = copy.deepcopy(data) if data is not None else None  # to detect unchanged contacts on save
        self.uid = uid
        self.is_auto_city_locked = False
        self.is_city_auto_change = False

        self.lbl_vat_status.setText("")
        self.lbl_vat_status.hide()
        self.vat_validator = VatValidation()
        self.vat_validator.finish_signal.connect(self.vat_result)
        self.le_vat.textChanged.connect(self.vat_id_changed)

        thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Initialize content and display the contact dialog modally.
        """
        log.debug("Starting Contact dialog")

        self.ui.model.theme_manager.apply_dialog_theme(self)

        if self.data is not None:
            self.is_auto_city_locked = True
            self.pte_name.setPlainText(self.data[EContactFields.NAME])
            self.le_trade_name.setText(self.data[EContactFields.TRADE_NAME])
            self.le_customer_number.setText(self.data[EContactFields.CUSTOMER_NUMBER])
            self.le_register_number.setText(self.data[EContactFields.TRADE_ID])
            self.le_vat.setText(self.data[EContactFields.VAT_ID])
            self.le_electronic_address.setText(self.data[EContactFields.ELECTRONIC_ADDRESS])
            self.le_street_1.setText(self.data[CONTACT_ADDRESS_FIELD][EContactFields.STREET_1])
            self.le_street_2.setText(self.data[CONTACT_ADDRESS_FIELD][EContactFields.STREET_2])
            self.le_plz.setText(self.data[CONTACT_ADDRESS_FIELD][EContactFields.PLZ])
            self.le_city.setText(self.data[CONTACT_ADDRESS_FIELD][EContactFields.CITY])
            self.le_first_name.setText(self.data[CONTACT_CONTACT_FIELD][EContactFields.FIRST_NAME])
            self.le_last_name.setText(self.data[CONTACT_CONTACT_FIELD][EContactFields.LAST_NAME])
            self.le_mail.setText(self.data[CONTACT_CONTACT_FIELD][EContactFields.MAIL])
            self.le_phone.setText(self.data[CONTACT_CONTACT_FIELD][EContactFields.PHONE])
            country = self.data[CONTACT_ADDRESS_FIELD][EContactFields.COUNTRY]
        else:
            self.btn_copy.hide()
            self.btn_delete.hide()
            country = COUNTRY_GERMANY
        set_combo_box_items(self.combo_country, country, COUNTRY_CODE)

        self.setWindowTitle("Kontakt")
        self.le_plz.textChanged.connect(self.plz_changed)
        self.le_city.textChanged.connect(self.city_changed)
        self.combo_country.currentIndexChanged.connect(self.plz_changed)
        self.btn_save.clicked.connect(self.save_clicked)
        self.btn_copy.clicked.connect(self.copy_contact)
        self.btn_delete.clicked.connect(self.delete_clicked)
        self.btn_cancel.clicked.connect(self.close)

        self.restore_window_size(WINDOW_SETTINGS_NAME)
        self.show_input_dialog(active_field=self.pte_name if (self.data is None) else None)
        self.exec()
        self.store_window_size()

    def stop_workers(self) -> None:
        """!
        @brief Stop a running VAT validation before the dialog is closed.
        """
        self.vat_validator.cancel_validation()

    def vat_id_changed(self, vat_id: str) -> None:
        """!
        @brief Triggered when the VAT ID text changes.
               Starts format validation and background VAT verification if applicable.
        @param vat_id : Entered VAT ID.
        """
        self.vat_validator.cancel_validation()
        vat_id = normalize_vat_id(vat_id)
        if vat_id:
            format_error = get_vat_format_error(vat_id)
            self.lbl_vat_status.setText(format_error or "Überprüfung läuft…")
            self.lbl_vat_status.setStyleSheet("color: grey")
            if not format_error:
                self.vat_validator.request_validation(vat_id)
            self.lbl_vat_status.show()
        else:
            self.lbl_vat_status.setText("")
            self.lbl_vat_status.hide()

    def vat_result(self, result: dict[str, Any]) -> None:
        """!
        @brief Handle the result of the asynchronous VAT validation.
        @param result : VAT validation result dictionary.
        """
        valid_status = result.get("valid")
        if valid_status is None:
            self.lbl_vat_status.setText("Umsatzsteuer-ID nicht verifiziert")
            self.lbl_vat_status.setStyleSheet("color: grey")
        elif valid_status:
            self.lbl_vat_status.setText("Umsatzsteuer-ID verifiziert")
            self.lbl_vat_status.setStyleSheet("color: green")
        else:
            self.lbl_vat_status.setText("Umsatzsteuer-ID nicht bekannt")
            self.lbl_vat_status.setStyleSheet("color: red")
        self.lbl_vat_status.show()

    def city_changed(self) -> None:
        """!
        @brief Triggered when the city field changes. Controls automatic PLZ -> city updates.
        """
        if self.is_city_auto_change:
            self.is_auto_city_locked = False
        else:
            self.is_auto_city_locked = bool(self.le_city.text().strip())

    def plz_changed(self) -> None:
        """!
        @brief Triggered when the postal code (PLZ) or the country changes.
               Automatically updates the city field unless the user has entered a city.
               It is cleared if the postal code is unknown, only German postal codes are known.
        """
        if (not self.is_auto_city_locked) and (self.ui.model.plz_map is not None):
            plz = self.le_plz.text().strip()
            if plz:
                is_german = self.combo_country.currentData() == COUNTRY_GERMANY
                new_city_name = self.ui.model.plz_map.get(plz, "") if is_german else ""
                if new_city_name:
                    self.is_city_auto_change = True
                    self.le_city.setText(new_city_name)
                    self.is_city_auto_change = False  # no signal is sent if the city is already entered
                else:
                    self.le_city.clear()

    def delete_clicked(self) -> None:
        """!
        @brief Delete the current contact entry, if a UID exists.
        """
        if self.uid is not None:
            if self.confirm_delete("Kontakt", has_file=False):
                is_deleted = delete_contact(self.ui.model.data_path, self.uid)
                self.ui.set_status(get_delete_status("Kontakt", is_deleted), highlight=not is_deleted)
                self.close_without_question()
        else:
            log.warning("Delete file clicked without UID")

    def save_clicked(self) -> None:
        """!
        @brief Validate and save the current contact data, skipping the write when nothing changed.
        """
        is_valid = self.apply_input() and self.confirm_save(self.get_save_warnings() + self.get_vat_warnings())
        if is_valid:
            if self.data is None:
                log.warning("Save file clicked without data")
            else:
                is_saved = True
                if is_json_data_changed(self.original_data, self.data):
                    is_saved = self.try_save(partial(add_contact, self.ui.model.data_path, self.ui.model.is_git_add_enabled, self.data, self.uid))
                    status = "Neuer Kontakt angelegt" if self.uid is None else "Kontaktdaten gespeichert"
                else:
                    status = "Kontaktdaten unverändert"  # unchanged contact: do not create a new version
                if is_saved:
                    self.ui.set_status(status)
                    self.close_without_question()

    def get_save_warnings(self) -> list[str]:
        """!
        @brief Check for another contact with the same name. An existing contact is only checked if the name has been changed.
        @return warnings, empty if there is nothing conspicuous.
        """
        warnings = []
        if self.data is not None:
            name = normalize_text(self.data[EContactFields.NAME])
            is_name_kept = (self.uid is not None) and (self.original_data is not None) and (normalize_text(self.original_data[EContactFields.NAME]) == name)
            if not is_name_kept:
                for contact in self.ui.tab_contacts.contacts:
                    if (contact[EContactFields.ID] != self.uid) and (normalize_text(contact[EContactFields.NAME]) == name):
                        address = contact[CONTACT_ADDRESS_FIELD]
                        title = " ".join(contact[EContactFields.NAME].split())
                        warnings.append(f"Es gibt schon einen Kontakt mit diesem Namen: {title}, {address[EContactFields.PLZ]} {address[EContactFields.CITY]}.")
                        break
        return warnings

    def get_vat_warnings(self) -> list[str]:
        """!
        @brief Check if the VAT ID belongs to another country than the address. An existing contact is only checked if one of them has been changed.
        @return warnings, empty if there is nothing conspicuous.
        """
        warnings = []
        if self.data is not None:
            vat_id = self.data[EContactFields.VAT_ID]
            country_code = self.data[CONTACT_ADDRESS_FIELD][EContactFields.COUNTRY]
            is_unchanged = (self.uid is not None) and (self.original_data is not None) and (self.original_data[EContactFields.VAT_ID] == vat_id) \
                and (self.original_data[CONTACT_ADDRESS_FIELD][EContactFields.COUNTRY] == country_code)
            if vat_id and (not is_unchanged) and (country_code in VAT_PATTERNS) and not is_vat_format_valid(vat_id, pattern=VAT_PATTERNS[country_code]):
                warnings.append(f"Die Umsatzsteuer-ID {vat_id} gehört zu einem anderen Land als die Adresse ({country_code}).")
        return warnings

    def copy_contact(self) -> None:
        """!
        @brief Create a duplicate of the current contact and save it as a new entry.
        """
        is_valid = self.apply_input() and self.confirm_save(self.get_vat_warnings())
        if is_valid:
            if self.data is not None:
                self.data[EContactFields.NAME] += "_Kopie"
                if self.try_save(partial(add_contact, self.ui.model.data_path, self.ui.model.is_git_add_enabled, self.data, contact_id=None)):
                    self.ui.set_status("Kontaktkopie angelegt")
                    self.close_without_question()
            else:
                log.warning("Save file clicked without data")

    def apply_input(self) -> bool:
        """!
        @brief Validate all contact fields and, if valid, update the internal data structure.
        @return True if the contact data is valid and stored, otherwise False.
        """
        self.clear_error()
        organization = self.pte_name.toPlainText().strip()
        vat_id = normalize_vat_id(self.le_vat.text())
        street_1 = self.le_street_1.text().strip()
        plz = self.le_plz.text().strip()
        city = self.le_city.text().strip()
        mail = self.le_mail.text().strip()
        country_code = self.combo_country.currentData()
        # check for valid data
        self.pte_name.setStyleSheet("border: 1px solid palette(dark);")
        self.le_vat.setStyleSheet("border: 1px solid palette(dark);")
        self.le_street_1.setStyleSheet("border: 1px solid palette(dark);")
        self.le_plz.setStyleSheet("border: 1px solid palette(dark);")
        self.le_city.setStyleSheet("border: 1px solid palette(dark);")
        self.le_mail.setStyleSheet("border: 1px solid palette(dark);")
        is_valid = False
        if not organization:
            self.pte_name.setStyleSheet("border: 2px solid red;")
            self.show_error("Kein Unternehmen vorhanden.")
        elif (len(vat_id) > 0) and (country_code in VAT_PATTERNS) and not is_vat_format_valid(vat_id, pattern=VAT_PATTERNS[country_code]) \
                and not is_vat_format_valid(vat_id):  # a VAT ID of another country is possible, see get_vat_warnings
            self.le_vat.setStyleSheet("border: 2px solid red;")
            self.show_error("Ungültige Umsatzsteuer-ID vorhanden.")
        elif not street_1:
            self.le_street_1.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine Straße vorhanden.")
        elif not plz:
            self.le_plz.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine PLZ vorhanden.")
        elif (country_code == COUNTRY_GERMANY) and (not plz.isdigit() or (len(plz) != 5)):  # in DE exactly 5 digits
            self.le_plz.setStyleSheet("border: 2px solid red;")
            self.show_error("Ungültige PLZ vorhanden.")
        elif not city:
            self.le_city.setStyleSheet("border: 2px solid red;")
            self.show_error("Kein Ort vorhanden.")
        elif (len(mail) > 0) and ((re.match(EMAIL_REGEX, mail) is None) or ("\n" in mail)):
            self.le_mail.setStyleSheet("border: 2px solid red;")
            self.show_error("Ungültiges E-Mail-Format vorhanden.")
        else:
            is_valid = True
        if is_valid:
            self.data = copy.deepcopy(CONTACT_TEMPLATE)
            self.data[EContactFields.NAME] = organization
            self.data[EContactFields.TRADE_NAME] = self.le_trade_name.text().strip()
            self.data[EContactFields.CUSTOMER_NUMBER] = self.le_customer_number.text().strip()
            self.data[EContactFields.TRADE_ID] = self.le_register_number.text().strip()
            self.data[EContactFields.VAT_ID] = vat_id
            self.data[EContactFields.ELECTRONIC_ADDRESS] = self.le_electronic_address.text().strip()
            address = self.data[CONTACT_ADDRESS_FIELD]
            assert isinstance(address, dict)
            address[EContactFields.STREET_1] = street_1
            address[EContactFields.STREET_2] = self.le_street_2.text().strip()
            address[EContactFields.PLZ] = plz
            address[EContactFields.CITY] = city
            address[EContactFields.COUNTRY] = country_code
            contact = self.data[CONTACT_CONTACT_FIELD]
            assert isinstance(contact, dict)
            contact[EContactFields.FIRST_NAME] = self.le_first_name.text().strip()
            contact[EContactFields.LAST_NAME] = self.le_last_name.text().strip()
            contact[EContactFields.MAIL] = mail
            contact[EContactFields.PHONE] = self.le_phone.text().strip()
        return is_valid
