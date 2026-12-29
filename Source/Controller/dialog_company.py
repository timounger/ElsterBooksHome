"""!
********************************************************************************
@file   dialog_company.py
@brief  Dialog for creating and editing company profile data.
********************************************************************************
"""

import copy
import os
import re
import logging
from functools import partial
from typing import Any, TYPE_CHECKING
import shutil

from PyQt6.QtCore import QDate, Qt, QTimer
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import QLineEdit, QFileDialog, QRadioButton

from Source.Util.app_data import EAiType, write_ai_type, thread_dialog
from Source.Util.app_data import ICON_OLLAMA_LIGHT, ICON_OLLAMA_DARK, ICON_OPEN_AI_LIGHT, ICON_OPEN_AI_DARK, \
    ICON_GEMINI, ICON_MISTRAL, ICON_GROQ  # pylint: disable=wrong-import-position
from Source.Model.data_handler import COUNTRY_GERMANY, COMPANY_LOGO_TYPES, is_json_data_changed, is_valid_iban  # pylint: disable=wrong-import-position
from Source.Model.ZUGFeRD.drafthorse_data import COUNTRY_CODE  # pylint: disable=wrong-import-position
from Source.Controller.input_dialog import InputDialog, set_combo_entries, set_combo_text  # pylint: disable=wrong-import-position
from Source.Views.dialogs.dialog_company_ui import Ui_DialogCompany  # pylint: disable=wrong-import-position
from Source.Model.company import ECompanyFields, add_company, LOGO_PNG_PATH, COMPANY_TEMPLATE, DEFAULT_TAX_RATES, \
    COMPANY_ADDRESS_FIELD, COMPANY_CONTACT_FIELD, COMPANY_PAYMENT_FIELD, COMPANY_BOOKING_FIELD, COMPANY_DEFAULT_FIELD  # pylint: disable=wrong-import-position
from Source.Model.invoice_number import get_pattern_error, create_example_number  # pylint: disable=wrong-import-position
from Source.Model.ZUGFeRD.drafthorse_import import set_combo_box_items  # pylint: disable=wrong-import-position
from Source.Worker.vat_validation import VatValidation, get_vat_format_error, normalize_vat_id  # pylint: disable=wrong-import-position
from Source.Worker.base_ai import BaseAIWorker  # pylint: disable=wrong-import-position
from Source.Worker.open_ai import DEFAULT_GPT_MODEL  # pylint: disable=wrong-import-position
from Source.Worker.gemini_ai import DEFAULT_GEMINI_MODEL  # pylint: disable=wrong-import-position
from Source.Worker.mistral_ai import DEFAULT_MISTRAL_MODEL  # pylint: disable=wrong-import-position
from Source.Worker.groq_ai import DEFAULT_GROQ_MODEL  # pylint: disable=wrong-import-position
from Source.Worker.ollama_ai import DEFAULT_OLLAMA_MODEL  # pylint: disable=wrong-import-position
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

WINDOW_SETTINGS_NAME = "company_"  # name to store size and position of the dialog
MAX_TAX_RATE = 100  # in percent
AI_CHECK_DELAY = 1000  # ms after the last input until the AI settings are checked


def parse_tax_rates(text: str) -> list[int | float]:
    """!
    @brief Read the tax rates, e.g. "19 7 0", "19, 7, 0" or "19 % 7 % 0 %". A ValueError with the user message is raised if a tax rate is not valid.
    @param text : entered tax rates, separated by spaces, commas or semicolons.
    @return tax rates in percent without duplicates, the default tax rates if nothing is entered.
    """
    tax_rates: list[int | float] = []
    for entry in re.split(r"[\s;%]+", text):
        parts = entry.strip(",").split(",")
        if len(parts) == 2:  # may be two tax rates or decimal digits
            raise ValueError(f"Steuersätze „{entry}“ nicht eindeutig. Bitte mit Leerzeichen trennen und Nachkommastellen mit Punkt eingeben.")
        for part in filter(None, parts):
            if not re.fullmatch(r"[0-9]+(\.[0-9]+)?", part) or (float(part) > MAX_TAX_RATE):
                raise ValueError(f"Ungültiger Steuersatz „{part}“. Beispiel für die Eingabe: 19 7 0")
            tax_rate = float(part)
            tax_rates.append(int(tax_rate) if tax_rate.is_integer() else tax_rate)
    return list(dict.fromkeys(tax_rates)) or list(DEFAULT_TAX_RATES)


class CompanyDialog(InputDialog, Ui_DialogCompany):
    """!
    @brief Dialog for viewing and editing company data.
    @param ui : main window.
    @param company_data : Existing company data (optional).
    @param uid : Company UID (optional).
    """

    def __init__(self, ui: "MainWindow", company_data: dict[str, Any] | None = None, uid: str | None = None,  # pylint: disable=keyword-arg-before-vararg
                 *args: Any, **kwargs: Any) -> None:
        super().__init__(parent=ui, *args, **kwargs)
        self.setupUi(self)
        self.setWindowFlags(Qt.WindowType.Window)  # set all window buttons (e.g max window size)
        self.setMinimumWidth(600)
        self.setMinimumHeight(500)
        self.ui = ui
        self.company_data = copy.deepcopy(company_data)  # the data in use is only changed if it has been saved
        self.original_company_data = copy.deepcopy(company_data) if company_data is not None else None  # to detect unchanged data on save
        self.uid = uid
        self.is_auto_city_locked = False
        self.is_city_auto_change = False
        self.logo_path: str | None = None  # path to import
        self.shown_ai_worker: BaseAIWorker | None = None  # AI of the visible input fields
        self.ai_inputs: dict[BaseAIWorker, tuple[str, str]] = {}  # entered API key and model of each selected AI, kept until they are saved

        self.lbl_vat_status.setText("")
        self.lbl_vat_status.hide()
        self.vat_validator = VatValidation()
        self.vat_validator.finish_signal.connect(self.vat_result)
        self.le_vat.textChanged.connect(self.vat_id_changed)

        thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Initialize dialog widgets and display the dialog modally.
        """
        log.debug("Starting Company dialog")

        self.ui.model.theme_manager.apply_dialog_theme(self)

        if self.company_data is None:
            self.company_data = copy.deepcopy(COMPANY_TEMPLATE)  # copy to keep the global template unchanged
        else:
            self.is_auto_city_locked = bool(self.company_data[COMPANY_ADDRESS_FIELD][ECompanyFields.CITY])

        company: dict[str, Any] = self.company_data
        company_address = company[COMPANY_ADDRESS_FIELD]
        company_contact = company[COMPANY_CONTACT_FIELD]
        company_payment = company[COMPANY_PAYMENT_FIELD]
        company_booking = company[COMPANY_BOOKING_FIELD]
        company_default = company[COMPANY_DEFAULT_FIELD]
        # company
        self.pte_name.setPlainText(company[ECompanyFields.NAME])
        self.le_trade_name.setText(company[ECompanyFields.TRADE_NAME])
        self.le_register_number.setText(company[ECompanyFields.TRADE_ID])
        self.le_vat.setText(company[ECompanyFields.VAT_ID])
        self.le_tax_number.setText(company[ECompanyFields.TAX_ID])
        self.pte_legal_info.setPlainText(company[ECompanyFields.LEGAL_INFO])
        self.le_electronic_address.setText(company[ECompanyFields.ELECTRONIC_ADDRESS])
        self.le_website.setText(company[ECompanyFields.WEBSITE_TEXT])
        # address
        self.le_street_1.setText(company_address[ECompanyFields.STREET_1])
        self.le_street_2.setText(company_address[ECompanyFields.STREET_2])
        self.le_plz.setText(company_address[ECompanyFields.PLZ])
        self.le_city.setText(company_address[ECompanyFields.CITY])
        set_combo_box_items(self.combo_country, company_address[ECompanyFields.COUNTRY], COUNTRY_CODE)
        # contact
        self.le_first_name.setText(company_contact[ECompanyFields.FIRST_NAME])
        self.le_last_name.setText(company_contact[ECompanyFields.LAST_NAME])
        self.le_mail.setText(company_contact[ECompanyFields.MAIL])
        self.le_phone.setText(company_contact[ECompanyFields.PHONE])
        # payment
        self.le_bank_name.setText(company_payment[ECompanyFields.BANK_NAME])
        self.le_iban.setText(company_payment[ECompanyFields.BANK_IBAN])
        self.le_bic.setText(company_payment[ECompanyFields.BANK_BIC])
        self.le_account_holder.setText(company_payment[ECompanyFields.ACCOUNT_HOLDER])
        # booking
        if company_booking[ECompanyFields.SMALL_BUSINESS_REGULATION]:
            self.rb_ust_no.setChecked(True)
        else:
            self.rb_ust_default.setChecked(True)
        if company_booking[ECompanyFields.PROFIT_CALCULATION_CAPITAL]:
            self.rb_profit_guv.setChecked(True)
        else:
            self.rb_profit_eur.setChecked(True)
        if company_booking[ECompanyFields.AGREED_COST]:
            self.rb_tax_soll.setChecked(True)
        else:
            self.rb_tax_ist.setChecked(True)
        self.le_tax_rates.setText(" ".join(str(i) for i in company_booking[ECompanyFields.TAX_RATES]))
        # default
        if company_default[ECompanyFields.QUARTERLY_SALES_TAX]:
            self.rb_ustva_quarterly.setChecked(True)
        else:
            self.rb_ustva_monthly.setChecked(True)
        self.cb_paid.setChecked(company_default[ECompanyFields.PAID])
        self.cb_cash_paid.setChecked(company_default[ECompanyFields.CASH_PAID])
        self.pte_group_list.setPlainText("\n".join(company_default[ECompanyFields.GROUPS]))
        self.update_default_groups()
        self.pte_group_list.textChanged.connect(self.update_default_groups)
        set_combo_text(self.combo_default_group_income, company_default[ECompanyFields.INCOME_GROUP])
        set_combo_text(self.combo_default_group_expenditure, company_default[ECompanyFields.EXPENDITURE_GROUP])
        self.le_invoice_number.setText(company_default[ECompanyFields.INVOICE_NUMBER])
        self.invoice_number_help = self.lbl_invoice_number_help.text()
        self.show_invoice_number_example()
        self.le_invoice_number.textChanged.connect(self.show_invoice_number_example)
        self.sb_payment_days.setValue(company_default[ECompanyFields.PAYMENT_DAYS])
        self.le_payment_purpose.setText(company_default[ECompanyFields.PAYMENT_PURPOSE])
        self.le_mail_subject.setText(company_default[ECompanyFields.MAIL_SUBJECT])
        self.pte_mail_template.setPlainText(company_default[ECompanyFields.MAIL_TEXT])
        # AI
        match self.ui.model.ai_type:
            case EAiType.DEACTIVATED:
                self.rb_ai_deactivated.setChecked(True)
            case EAiType.OPEN_AI:
                self.rb_ai_chatgpt.setChecked(True)
            case EAiType.GEMINI:
                self.rb_ai_gemini.setChecked(True)
            case EAiType.MISTRAL:
                self.rb_ai_mistral.setChecked(True)
            case EAiType.GROQ:
                self.rb_ai_groq.setChecked(True)
            case EAiType.OLLAMA:
                self.rb_ai_ollama.setChecked(True)
            case _:
                log.warning("Invalid AI type: %s", self.ui.model.ai_type)
        # logo
        is_light_theme = self.ui.model.theme_manager.is_light_theme()
        self.rb_ai_chatgpt.setIcon(QIcon(ICON_OPEN_AI_LIGHT if is_light_theme else ICON_OPEN_AI_DARK))
        self.rb_ai_gemini.setIcon(QIcon(ICON_GEMINI))
        self.rb_ai_mistral.setIcon(QIcon(ICON_MISTRAL))
        self.rb_ai_groq.setIcon(QIcon(ICON_GROQ))
        self.rb_ai_ollama.setIcon(QIcon(ICON_OLLAMA_LIGHT if is_light_theme else ICON_OLLAMA_DARK))
        # callback
        self.rb_ai_deactivated.toggled.connect(self.ai_changed)
        self.rb_ai_chatgpt.toggled.connect(self.ai_changed)
        self.rb_ai_gemini.toggled.connect(self.ai_changed)
        self.rb_ai_mistral.toggled.connect(self.ai_changed)
        self.rb_ai_groq.toggled.connect(self.ai_changed)
        self.rb_ai_ollama.toggled.connect(self.ai_changed)
        # API key
        self.le_ai_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        # AI status
        self.ai_check_timer = QTimer(self)
        self.ai_check_timer.setSingleShot(True)
        self.ai_check_timer.setInterval(AI_CHECK_DELAY)
        self.ai_check_timer.timeout.connect(self.start_ai_check)
        self.le_ai_api_key.textChanged.connect(self.ai_input_changed)
        self.le_ai_model.textChanged.connect(self.ai_input_changed)
        self.ui.model.ai_access_check.finished.connect(self.ai_check_finished)
        self.ai_changed()  # update ai widgets depend on model
        # External tools
        self.line_external_tools.hide()
        self.lbl_external_tools.hide()
        self.lbl_libre_office_description.hide()
        self.lbl_libre_office_path.hide()
        self.le_libre_office_path.hide()
        # logo
        self.btn_change_logo.clicked.connect(self.select_logo)
        logo_path = os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)
        self.select_logo(logo_path)

        self.setWindowTitle("Persönliche Daten")
        self.le_plz.textChanged.connect(self.plz_changed)
        self.le_city.textChanged.connect(self.city_changed)
        self.combo_country.currentIndexChanged.connect(self.plz_changed)
        self.btn_save.clicked.connect(self.save_clicked)
        self.btn_cancel.clicked.connect(self.close)

        self.restore_window_size(WINDOW_SETTINGS_NAME)
        self.show_input_dialog(active_field=self.pte_name if (self.uid is None) else None)
        self.exec()
        self.store_window_size()
        self.ai_check_timer.stop()
        self.ui.model.ai_access_check.finished.disconnect(self.ai_check_finished)

    def update_default_groups(self) -> None:
        """!
        @brief Offer the entered groups in the lists of the default groups.
        """
        groups = self.pte_group_list.toPlainText().splitlines()
        set_combo_entries(self.combo_default_group_income, groups)
        set_combo_entries(self.combo_default_group_expenditure, groups)

    def has_unsaved_changes(self) -> bool:
        """!
        @brief Check if the user has changed input fields, selected a new logo or entered settings for another AI.
        @return True if there are unsaved changes.
        """
        has_changes = super().has_unsaved_changes() or (self.logo_path is not None)
        self.store_ai_input()
        has_changes = has_changes or any(ai_input != (ai_worker.api_key, ai_worker.model) for ai_worker, ai_input in self.ai_inputs.items())
        return has_changes

    def stop_workers(self) -> None:
        """!
        @brief Stop a running VAT validation before the dialog is closed.
        """
        self.vat_validator.cancel_validation()

    def vat_id_changed(self, vat_id: str) -> None:
        """!
        @brief Triggered when the VAT ID text changes.
        @param vat_id : Entered VAT number.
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
        @brief Handle result of VAT validation service.
        @param result : Dictionary containing validation data.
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

    def select_logo(self, fixed_logo_path: str | None = None) -> None:
        """!
        @brief Select a company logo file and update preview.
        @param fixed_logo_path : Optional path to logo file (no dialog opened if set).
        """
        if fixed_logo_path:
            logo_path = fixed_logo_path
        else:
            logo_path, _ = QFileDialog.getOpenFileName(parent=self.ui, caption="Logo auswählen",
                                                       directory=self.ui.model.get_last_path(),
                                                       filter=COMPANY_LOGO_TYPES)
        pixmap = QPixmap(logo_path)
        if logo_path and not fixed_logo_path and pixmap.isNull():
            self.show_error(f"Das Bild ist nicht lesbar: {os.path.basename(logo_path)}")
        elif logo_path:
            self.lbl_logo_preview.setText("")
            self.lbl_logo_preview.setPixmap(pixmap)
            if not fixed_logo_path:  # select only if changed by user, the button click passes False
                self.logo_path = logo_path

    def city_changed(self) -> None:
        """!
        @brief Triggered when the city text field changes. Used to control automatic PLZ -> city updates.
        """
        if self.is_city_auto_change:
            self.is_auto_city_locked = False
        else:
            self.is_auto_city_locked = bool(self.le_city.text().strip())

    def plz_changed(self) -> None:
        """!
        @brief Triggered when the postal code or the country changes. Automatically updates the city field unless the user has entered a city.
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

    def get_selected_ai_worker(self) -> BaseAIWorker | None:
        """!
        @brief Get the AI that is selected in the dialog.
        @return AI worker, None if the AI is deactivated.
        """
        ai_workers: list[tuple[QRadioButton, BaseAIWorker]] = [
            (self.rb_ai_chatgpt, self.ui.model.open_ai),
            (self.rb_ai_gemini, self.ui.model.gemini_ai),
            (self.rb_ai_mistral, self.ui.model.mistral_ai),
            (self.rb_ai_groq, self.ui.model.groq_ai),
            (self.rb_ai_ollama, self.ui.model.ollama_ai),
        ]
        return next((ai_worker for radio_button, ai_worker in ai_workers if radio_button.isChecked()), None)

    def store_ai_input(self) -> None:
        """!
        @brief Remember the entered API key and model of the visible AI. Copied spaces are removed.
        """
        if self.shown_ai_worker is not None:
            self.ai_inputs[self.shown_ai_worker] = (self.le_ai_api_key.text().strip(), self.le_ai_model.text().strip())

    def ai_changed(self) -> None:
        """!
        @brief Update AI-related widgets based on selected AI provider. The input of the previous provider is kept.
        """
        self.store_ai_input()
        ai_worker = self.get_selected_ai_worker()
        self.shown_ai_worker = ai_worker
        if ai_worker is not None:
            api_key, model = self.ai_inputs.get(ai_worker, (ai_worker.api_key, ai_worker.model))
            self.le_ai_api_key.setText(api_key)
            self.le_ai_model.setText(model)
        show_model = False
        show_api_key = False
        if self.rb_ai_deactivated.isChecked():
            self.le_ai_model.setPlaceholderText("")
        elif self.rb_ai_chatgpt.isChecked():
            self.le_ai_model.setPlaceholderText(f"Standard: {DEFAULT_GPT_MODEL}")
            show_model = True
            show_api_key = True
        elif self.rb_ai_gemini.isChecked():
            self.le_ai_model.setPlaceholderText(f"Standard: {DEFAULT_GEMINI_MODEL}")
            show_model = True
            show_api_key = True
        elif self.rb_ai_mistral.isChecked():
            self.le_ai_model.setPlaceholderText(f"Standard: {DEFAULT_MISTRAL_MODEL}")
            show_model = True
            show_api_key = True
        elif self.rb_ai_groq.isChecked():
            self.le_ai_model.setPlaceholderText(f"Standard: {DEFAULT_GROQ_MODEL}")
            show_model = True
            show_api_key = True
        elif self.rb_ai_ollama.isChecked():
            self.le_ai_model.setPlaceholderText(f"Standard: {DEFAULT_OLLAMA_MODEL}")
            show_model = True
        else:
            log.warning("Invalid AI checkbox selected")
        self.le_ai_model.setVisible(show_model)
        self.lbl_ai_model.setVisible(show_model)
        self.le_ai_api_key.setVisible(show_api_key)
        self.lbl_ai_api_key.setVisible(show_api_key)
        self.ai_check_timer.stop()  # provider changed: check without delay
        self.start_ai_check()

    def get_ai_check_request(self) -> tuple[BaseAIWorker, str, str] | None:
        """!
        @brief Get the AI settings currently entered in the dialog.
        @return AI worker, API key and model, None if the AI is deactivated.
        """
        ai_worker = self.get_selected_ai_worker()
        return None if (ai_worker is None) else (ai_worker, self.le_ai_api_key.text().strip(), self.le_ai_model.text().strip())

    def show_ai_status(self, text: str, color: str) -> None:
        """!
        @brief Show the status of the entered AI settings.
        @param text : Status text.
        @param color : Text color.
        """
        self.lbl_ai_status.setText(text)
        self.lbl_ai_status.setStyleSheet(f"color: {color};")

    def ai_input_changed(self) -> None:
        """!
        @brief Triggered when the API key or model changes. The check starts after a delay to not send every single character.
        """
        self.show_ai_status("Überprüfung läuft…", "grey")
        self.ai_check_timer.start()

    def start_ai_check(self) -> None:
        """!
        @brief Check the entered AI settings in the background.
        """
        request = self.get_ai_check_request()
        self.lbl_ai_status.setVisible(request is not None)
        if request is not None:
            self.show_ai_status("Überprüfung läuft…", "grey")
            ai_check = self.ui.model.ai_access_check
            if not ai_check.isRunning():  # otherwise ai_check_finished starts the check of the new settings
                ai_check.request = request
                ai_check.start()

    def ai_check_finished(self) -> None:
        """!
        @brief Show the result of the AI check, or check again if the settings have been changed in the meantime.
        """
        ai_check = self.ui.model.ai_access_check
        ai_check.wait()  # the signal is emitted shortly before the thread has ended
        if not self.ai_check_timer.isActive():  # otherwise the timer starts the next check
            if ai_check.request != self.get_ai_check_request():
                self.start_ai_check()
            elif ai_check.error_text:
                self.show_ai_status(ai_check.error_text, "red")
            else:
                self.show_ai_status("KI bereit" if self.rb_ai_ollama.isChecked() else "API-Key und Modell gültig", "green")

    def get_external_settings(self) -> tuple[Any, ...]:
        """!
        @brief Collect the settings that are stored outside the company JSON file, to detect changes of them.
        @return Tuple with the current AI settings.
        """
        settings: list[Any] = []
        settings += [self.ui.model.ai_type,
                     self.ui.model.open_ai.model, self.ui.model.open_ai.api_key,
                     self.ui.model.gemini_ai.model, self.ui.model.gemini_ai.api_key,
                     self.ui.model.mistral_ai.model, self.ui.model.mistral_ai.api_key,
                     self.ui.model.groq_ai.model, self.ui.model.groq_ai.api_key,
                     self.ui.model.ollama_ai.model]
        return tuple(settings)

    def show_invoice_number_example(self) -> None:
        """!
        @brief Show an example for the entered pattern of the invoice number below its description.
        """
        pattern = self.le_invoice_number.text()
        if not pattern.strip():
            example = "kein Vorschlag"
        elif get_pattern_error(pattern):
            example = "Muster ungültig"
        else:
            example = create_example_number(pattern, QDate.currentDate())
        self.lbl_invoice_number_help.setText(f"{self.invoice_number_help}\nBeispiel: {example}")

    def save_clicked(self) -> None:
        """!
        @brief Save button handler. Writes data and closes dialog, skipping the JSON write when nothing changed.
        """
        external_settings = self.get_external_settings()
        self.clear_error()
        self.le_tax_rates.setStyleSheet("border: 1px solid palette(dark);")
        try:
            parse_tax_rates(self.le_tax_rates.text())
        except ValueError as e:
            self.le_tax_rates.setStyleSheet("border: 2px solid red;")
            self.show_error(str(e))
            return
        self.le_invoice_number.setStyleSheet("border: 1px solid palette(dark);")
        pattern_error = get_pattern_error(self.le_invoice_number.text())
        if pattern_error:
            self.le_invoice_number.setStyleSheet("border: 2px solid red;")
            self.show_error(pattern_error)
            return
        if not self.confirm_save(self.get_save_warnings()):
            return
        if not self.try_save(self.apply_input):  # e.g. the logo can not be copied
            return
        if self.company_data is None:
            log.warning("Save company settings clicked without data")
        else:
            changed = is_json_data_changed(self.original_company_data, self.company_data)
            if changed and not self.try_save(partial(add_company, self.ui.model.data_path, self.ui.model.is_git_add_enabled, self.company_data, self.uid)):
                return
            if changed or (self.logo_path is not None) or (external_settings != self.get_external_settings()):
                self.ui.set_status("Persönliche Daten gespeichert")
            else:
                self.ui.set_status("Persönliche Daten unverändert")
            self.close_without_question()

    def get_save_warnings(self) -> list[str]:
        """!
        @brief Check the IBAN if it has been changed.
        @return warnings, empty if there is nothing conspicuous.
        """
        iban = self.le_iban.text().strip()
        saved_iban = self.original_company_data[COMPANY_PAYMENT_FIELD][ECompanyFields.BANK_IBAN] if (self.original_company_data is not None) else ""
        is_iban_changed = bool(iban) and (iban != saved_iban.strip())
        return [f"Die IBAN {iban} ist ungültig. Bitte auf Tippfehler prüfen, sie steht auf jeder Rechnung."] if (is_iban_changed and not is_valid_iban(iban)) else []

    def apply_input(self) -> None:
        """!
        @brief Collect values from the dialog and store them in the company data structure.
               The AI settings and a new logo are written immediately. An OSError is raised if the logo can not be copied.
        """
        assert self.company_data is not None
        company = self.company_data
        company_address = company[COMPANY_ADDRESS_FIELD]
        company_contact = company[COMPANY_CONTACT_FIELD]
        company_payment = company[COMPANY_PAYMENT_FIELD]
        company_booking = company[COMPANY_BOOKING_FIELD]
        company_default = company[COMPANY_DEFAULT_FIELD]
        # company
        company[ECompanyFields.NAME] = self.pte_name.toPlainText().strip()
        company[ECompanyFields.TRADE_NAME] = self.le_trade_name.text().strip()
        company[ECompanyFields.TRADE_ID] = self.le_register_number.text().strip()
        company[ECompanyFields.VAT_ID] = normalize_vat_id(self.le_vat.text())
        company[ECompanyFields.TAX_ID] = self.le_tax_number.text().strip()
        company[ECompanyFields.LEGAL_INFO] = self.pte_legal_info.toPlainText().strip()
        company[ECompanyFields.ELECTRONIC_ADDRESS] = self.le_electronic_address.text().strip()
        company[ECompanyFields.WEBSITE_TEXT] = self.le_website.text().strip()
        # address
        company_address[ECompanyFields.STREET_1] = self.le_street_1.text().strip()
        company_address[ECompanyFields.STREET_2] = self.le_street_2.text().strip()
        company_address[ECompanyFields.PLZ] = self.le_plz.text().strip()
        company_address[ECompanyFields.CITY] = self.le_city.text().strip()
        company_address[ECompanyFields.COUNTRY] = self.combo_country.currentData()
        # contact
        company_contact[ECompanyFields.FIRST_NAME] = self.le_first_name.text().strip()
        company_contact[ECompanyFields.LAST_NAME] = self.le_last_name.text().strip()
        company_contact[ECompanyFields.MAIL] = self.le_mail.text().strip()
        company_contact[ECompanyFields.PHONE] = self.le_phone.text().strip()
        # payment
        company_payment[ECompanyFields.BANK_NAME] = self.le_bank_name.text().strip()
        company_payment[ECompanyFields.BANK_IBAN] = self.le_iban.text().strip()
        company_payment[ECompanyFields.BANK_BIC] = self.le_bic.text().strip()
        company_payment[ECompanyFields.ACCOUNT_HOLDER] = self.le_account_holder.text().strip()
        # booking
        company_booking[ECompanyFields.SMALL_BUSINESS_REGULATION] = self.rb_ust_no.isChecked()
        company_booking[ECompanyFields.PROFIT_CALCULATION_CAPITAL] = self.rb_profit_guv.isChecked()
        company_booking[ECompanyFields.AGREED_COST] = self.rb_tax_soll.isChecked()
        company_booking[ECompanyFields.TAX_RATES] = parse_tax_rates(self.le_tax_rates.text())
        # default
        company_default[ECompanyFields.QUARTERLY_SALES_TAX] = self.rb_ustva_quarterly.isChecked()
        company_default[ECompanyFields.PAID] = self.cb_paid.isChecked()
        company_default[ECompanyFields.CASH_PAID] = self.cb_cash_paid.isChecked()
        company_default[ECompanyFields.INCOME_GROUP] = self.combo_default_group_income.currentText().strip()
        company_default[ECompanyFields.EXPENDITURE_GROUP] = self.combo_default_group_expenditure.currentText().strip()
        company_default[ECompanyFields.GROUPS] = [group.strip() for group in self.pte_group_list.toPlainText().splitlines() if group.strip()]
        company_default[ECompanyFields.INVOICE_NUMBER] = self.le_invoice_number.text().strip()
        company_default[ECompanyFields.PAYMENT_DAYS] = self.sb_payment_days.value()
        company_default[ECompanyFields.PAYMENT_PURPOSE] = self.le_payment_purpose.text().strip()
        company_default[ECompanyFields.MAIL_SUBJECT] = self.le_mail_subject.text().strip()
        company_default[ECompanyFields.MAIL_TEXT] = self.pte_mail_template.toPlainText().strip()
        # AI settings
        if self.rb_ai_deactivated.isChecked():
            ai_type = EAiType.DEACTIVATED
        elif self.rb_ai_chatgpt.isChecked():
            ai_type = EAiType.OPEN_AI
        elif self.rb_ai_gemini.isChecked():
            ai_type = EAiType.GEMINI
        elif self.rb_ai_mistral.isChecked():
            ai_type = EAiType.MISTRAL
        elif self.rb_ai_groq.isChecked():
            ai_type = EAiType.GROQ
        elif self.rb_ai_ollama.isChecked():
            ai_type = EAiType.OLLAMA
        else:
            ai_type = EAiType.DEACTIVATED
            log.warning("Invalid AI type: %s", self.ui.model.ai_type)
        self.store_ai_input()
        for ai_worker, (api_key, model) in self.ai_inputs.items():
            ai_worker.set_model(model)
            ai_worker.set_api_key(api_key)
        selected_ai_worker = self.get_selected_ai_worker()
        if selected_ai_worker is not None:
            selected_ai_worker.restart_check()
        self.ui.model.ai_type = ai_type
        write_ai_type(ai_type)
        # logo
        if self.logo_path:
            logo_path = os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)
            os.makedirs(os.path.dirname(logo_path), exist_ok=True)  # does not exist at the first start
            if not (os.path.exists(logo_path) and os.path.samefile(self.logo_path, logo_path)):
                shutil.copyfile(self.logo_path, logo_path)
