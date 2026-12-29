"""!
********************************************************************************
@file   dialog_banking.py
@brief  Banking configuration and FinTS connection dialog
********************************************************************************
"""

import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any
from collections.abc import Iterator

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QLineEdit

from Source.Util.app_data import thread_dialog, write_fints_blz, read_fints_blz, write_fints_url, read_fints_url, \
    write_fints_auth_data, read_fints_auth_data, write_fints_iban, read_fints_iban, write_fints_tan_mechanism, read_fints_tan_mechanism
from Source.Controller.input_dialog import WindowSizeDialog
from Source.Views.dialogs.dialog_banking_ui import Ui_DialogBanking
from Source.Model.data_handler import DATE_FORMAT_JSON, get_file_error_text
from Source.Model.fin_ts import FinTSClient, FinTSInstitute, create_transaction_xls_file, DAYS_WITHOUT_TAN, delete_transaction_files, get_fints_error_text, \
    get_retrieval_time, TransactionFileError
from Source.Model.payment_matching import get_match_text
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

WINDOW_SETTINGS_NAME = "banking_"  # name to store size and position of the dialog
UNKNOWN_INSTITUTE_NAME = "Unbekannt"


def build_institute_name(fints_institute: FinTSInstitute) -> str:
    """!
    @brief Build the display name of a FinTS institute entry.
    @param fints_institute : FinTS institute object.
    @return Formatted institute name including bank code (BLZ)
    """
    return f"{fints_institute.institute} (BLZ: {fints_institute.blz})"


class BankingDialog(WindowSizeDialog, Ui_DialogBanking):
    """!
    @brief Dialog for configuring banking data and connecting via FinTS.
    @param ui : main window
    """

    def __init__(self, ui: "MainWindow", *args: Any, **kwargs: Any) -> None:
        super().__init__(parent=ui, *args, **kwargs)  # type: ignore
        self.setupUi(self)
        self.setWindowFlags(Qt.WindowType.Window)  # set all window buttons (e.g max window size)
        self.setMinimumWidth(600)
        self.setMinimumHeight(500)
        self.ui = ui
        self.fin_ts = FinTSClient(self.ui, self.pte_text)
        thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Initialize dialog content and display the banking dialog modally.
        """
        log.debug("Starting Banking dialog")

        self.ui.model.theme_manager.apply_dialog_theme(self)

        # read last data
        blz = read_fints_blz()
        url = read_fints_url()
        user_id, pin = read_fints_auth_data()
        iban = read_fints_iban()
        tan_mechanism = read_fints_tan_mechanism()
        self.fin_ts.bank_code = blz
        self.fin_ts.fints_url = url
        self.fin_ts.user_id = user_id
        self.fin_ts.pin = pin
        self.fin_ts.iban = iban
        self.fin_ts.tan_mechanism = tan_mechanism

        # bank data
        fints_institutes_sorted = sorted(self.fin_ts.fints_institutes, key=lambda x: x.institute)
        used_institutes: set[str] = set()
        self.combo_institutes.addItem(UNKNOWN_INSTITUTE_NAME, None)
        for fints_institute in fints_institutes_sorted:
            institute_text = build_institute_name(fints_institute)
            if institute_text not in used_institutes:
                self.combo_institutes.addItem(institute_text, fints_institute)
                used_institutes.add(institute_text)
        self.combo_institutes.activated.connect(self.institute_activated)
        self.le_blz.setText(self.fin_ts.bank_code)
        self.le_url.setText(self.fin_ts.fints_url)
        self.le_user_id.setText(self.fin_ts.user_id)
        self.le_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.le_pin.setText(self.fin_ts.pin)
        self.le_blz.textChanged.connect(self.bank_data_changed)
        self.le_url.textChanged.connect(self.bank_data_changed)
        self.bank_data_changed()  # select the institute of the stored bank data

        # account data
        self.combo_period.addItem(f"Letzte {DAYS_WITHOUT_TAN} Tage", DAYS_WITHOUT_TAN)
        self.combo_period.addItem("Alle Umsätze", None)
        self.pte_text.setPlainText("")

        # buttons
        self.btn_get_transactions.setEnabled(False)
        self.btn_clear.clicked.connect(self.clear_btn_clicked)
        self.btn_connect.clicked.connect(self.connect_btn_clicked)
        self.btn_get_transactions.clicked.connect(self.get_transactions_btn_clicked)
        self.btn_match_payments.clicked.connect(self.match_payments_btn_clicked)

        self.setWindowTitle("Bankverbindung")
        self.btn_connect.setFocus()

        self.restore_window_size(WINDOW_SETTINGS_NAME)
        self.exec()
        self.store_window_size()

    def closeEvent(self, event: QCloseEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Handle dialog close event.
        @param event : Close event.
        """
        if event is not None:
            event.accept()

    def institute_activated(self, _index: int) -> None:
        """!
        @brief Triggered when a bank institute is selected. Updates BLZ and FinTS URL fields accordingly.
        @param _index : Index of the selected entry.
        """
        institute = self.combo_institutes.currentData()
        if institute is not None:
            blz = institute.blz
            url = institute.url
        else:
            blz = ""
            url = ""
        self.le_blz.setText(blz)
        self.le_url.setText(url)

    def bank_data_changed(self) -> None:
        """!
        @brief Called when BLZ or URL fields change. Selects the matching FinTS institute and fills an empty URL if the BLZ is known.
        """
        blz = self.le_blz.text().strip()
        url = self.le_url.text().strip()

        is_found = False
        if blz:
            for fints_institute in self.fin_ts.fints_institutes:
                if fints_institute.blz == blz:
                    if url:
                        if fints_institute.url == url:
                            self.combo_institutes.setCurrentText(build_institute_name(fints_institute))
                            is_found = True
                            break
                    else:
                        self.le_url.setText(fints_institute.url)
                        self.combo_institutes.setCurrentText(build_institute_name(fints_institute))
                        is_found = True
                        break
        if not is_found:
            self.combo_institutes.setCurrentText(UNKNOWN_INSTITUTE_NAME)

    def reset_field_borders(self) -> None:
        """!
        @brief Reset the borders of the fields that have been marked as invalid.
        """
        self.le_blz.setStyleSheet("border: 1px solid palette(dark);")
        self.le_url.setStyleSheet("border: 1px solid palette(dark);")
        self.le_user_id.setStyleSheet("border: 1px solid palette(dark);")
        self.le_pin.setStyleSheet("border: 1px solid palette(dark);")

    def clear_btn_clicked(self) -> None:
        """!
        @brief Clear all stored FinTS configuration and delete cached transactions. Shows an error if a transaction file is still open.
        """
        blz = ""
        url = ""
        user_id = ""
        pin = ""
        self.le_blz.setText(blz)
        self.le_url.setText(url)
        self.le_user_id.setText(user_id)
        self.le_pin.setText(pin)
        self.pte_text.clear()
        self.clear_error()
        self.reset_field_borders()
        write_fints_blz(blz)
        write_fints_url(url)
        write_fints_auth_data(user_id, pin)
        write_fints_iban("")
        write_fints_tan_mechanism("")
        self.fin_ts.iban = ""
        self.fin_ts.tan_mechanism = ""
        self.fin_ts.client = None
        self.combo_accounts.clear()
        self.combo_tan_mechanisms.clear()
        self.btn_get_transactions.setEnabled(False)
        remaining_files = delete_transaction_files()
        if remaining_files:
            self.show_error(f"Nicht gelöscht, weil noch in einem anderen Programm geöffnet: {', '.join(remaining_files)}. Bitte schließen und erneut löschen.")

    @contextmanager
    def show_progress(self, text: str) -> Iterator[None]:
        """!
        @brief Show that the dialog is waiting for the bank. The window does not react during this time.
        @param text : description of the running action.
        """
        self.pte_text.setPlainText(text)
        self.setCursor(Qt.CursorShape.WaitCursor)  # only for this dialog, not for the TAN input
        self.repaint()  # show the text before the window is blocked
        try:
            yield
        finally:
            self.unsetCursor()

    def show_result(self, is_successful: bool, text: str) -> None:
        """!
        @brief Show the result of an action in the dialog. Errors are shown in red as in the other dialogs.
        @param is_successful : True if the action was successful.
        @param text : result or error text.
        """
        self.pte_text.setPlainText(text if is_successful else "")
        if not is_successful:
            self.show_error(text)

    def connect_btn_clicked(self) -> None:
        """!
        @brief Connect to the bank using the entered FinTS credentials.
               Validates inputs, stores credentials, and retrieves account information.
        """
        self.clear_error()
        blz = self.le_blz.text().strip()
        url = self.le_url.text().strip()
        user_id = self.le_user_id.text().strip()
        pin = self.le_pin.text()

        self.reset_field_borders()
        if not blz:
            self.le_blz.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine Bankleitzahl vorhanden.")
        elif not url:
            self.le_url.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine FinTS-URL vorhanden.")
        elif not user_id:
            self.le_user_id.setStyleSheet("border: 2px solid red;")
            self.show_error("Kein Benutzername (Alias) vorhanden.")
        elif not pin:
            self.le_pin.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine PIN vorhanden.")
        else:
            write_fints_blz(blz)
            write_fints_url(url)
            write_fints_auth_data(user_id, pin)
            self.fin_ts.bank_code = blz
            self.fin_ts.fints_url = url
            self.fin_ts.user_id = user_id
            self.fin_ts.pin = pin
            self.btn_get_transactions.setEnabled(False)
            accounts: dict[str, str] = {}
            tan_mechanisms: dict[str, str] = {}
            with self.show_progress("Verbindung zur Bank wird aufgebaut…"):
                is_successful, status_text = self.fin_ts.connect_client()
                if is_successful:
                    try:
                        accounts = self.fin_ts.get_accounts()
                        tan_mechanisms = self.fin_ts.get_tan_mechanisms()
                    except Exception as e:
                        log.error("Bank data not received: %s", e)
                        is_successful = False
                        status_text = get_fints_error_text(e)
            self.show_result(is_successful, status_text)
            if is_successful:
                # accounts
                self.combo_accounts.clear()
                for i, (account_name, iban) in enumerate(accounts.items()):
                    self.combo_accounts.addItem(account_name, iban)
                    if iban == self.fin_ts.iban:
                        self.combo_accounts.setCurrentIndex(i)
                if accounts:
                    self.btn_get_transactions.setEnabled(True)
                    self.btn_get_transactions.setFocus()
                # tan mechanism
                self.combo_tan_mechanisms.clear()
                for i, (mechanism_key, mechanism_name) in enumerate(tan_mechanisms.items()):
                    self.combo_tan_mechanisms.addItem(mechanism_name, mechanism_key)
                    if mechanism_key == self.fin_ts.tan_mechanism:
                        self.combo_tan_mechanisms.setCurrentIndex(i)

    def get_transactions_btn_clicked(self) -> None:
        """!
        @brief Retrieve transactions for the selected account and store them locally as CSV and Excel file.
        """
        self.clear_error()
        iban = self.combo_accounts.currentData()
        tan_mechanism = self.combo_tan_mechanisms.currentData()

        write_fints_iban(iban)
        write_fints_tan_mechanism(tan_mechanism)
        self.fin_ts.iban = iban
        self.fin_ts.tan_mechanism = tan_mechanism

        with self.show_progress("Transaktionen werden abgerufen…"):
            is_successful, status_text = self.fin_ts.fetch_and_save_transactions(self.combo_period.currentData())

        self.show_result(is_successful, status_text)
        self.btn_get_transactions.setEnabled(self.fin_ts.client is not None)
        if is_successful:
            try:
                create_transaction_xls_file(self.fin_ts.read_saved_transactions())
            except OSError as e:  # the payments can be assigned without this file
                self.show_error(f"Excel-Datei mit den Transaktionen nicht erstellt: {get_file_error_text(e)}")
            except TransactionFileError as e:
                self.show_error(str(e))
            self.btn_match_payments.setFocus()

    def match_payments_btn_clicked(self) -> None:
        """!
        @brief Match the stored transactions with unpaid incomes and expenditures and save the payment date of the matched receipts.
               Matches that are not reliable must be confirmed.
        """
        self.clear_error()
        try:
            transactions = self.fin_ts.read_saved_transactions()
        except TransactionFileError as e:
            self.show_result(False, str(e))
            return
        if not transactions:
            self.show_result(False, "Keine Transaktionen vorhanden. Bitte zuerst Transaktionen abrufen.")
            return
        retrieval_time = get_retrieval_time()
        retrieval_text = f"Transaktionen abgerufen am {retrieval_time.strftime(f'{DATE_FORMAT_JSON} %H:%M')} Uhr" if retrieval_time is not None else ""
        try:
            matched_income = self.ui.tab_income.match_payments(transactions, self)
            matched_expenditure = self.ui.tab_expenditure.match_payments(transactions, self)
            matches = matched_income + matched_expenditure
            status = f"{len(matches)} Zahlungen zugeordnet ({len(matched_income)} Einnahmen, {len(matched_expenditure)} Ausgaben)"
            self.pte_text.setPlainText("\n\n".join([f"{status}\n{retrieval_text}".strip(), *(get_match_text(match) for match in matches)]))
            self.ui.set_status(status)
        except OSError as e:
            self.show_result(False, f"Zahlungen nicht vollständig zugeordnet: {get_file_error_text(e)}")
