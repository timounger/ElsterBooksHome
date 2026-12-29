"""!
********************************************************************************
@file   fin_ts.py
@brief  FinTS banking protocol integration.
        doc: https://python-fints.readthedocs.io/en/latest/
********************************************************************************
"""

import os
import logging
import csv
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, NamedTuple
from fints.utils import minimal_interactive_cli_bootstrap
from fints.client import FinTS3PinTanClient, NeedTANResponse, Transaction
from fints.camt_parser import camt053_to_dict
from fints.exceptions import FinTSError
from fints.hhd.flicker import terminal_flicker_unix

from PyQt6.QtWidgets import QMessageBox, QInputDialog, QPlainTextEdit

from Source.Util.app_data import EXPORT_PATH, FINTS_INSTITUTE_FILE
from Source.Util.openpyxl_util import XLSCreator, NUMBER_FORMAT_EUR, NUMBER_FORMAT_DATETIME, COLOR_RED
from Source.Model.data_handler import CURRENCY_EURO, DATE_FORMAT_JSON, delete_file, get_file_error_text
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

GUI_INPUT = True
WRITE_SESSION_DATA = False
if WRITE_SESSION_DATA:
    DATAFILE = "fints_client.dat"

PRODUCT_ID = "ECA9BC32B4506B9F36923DCE7"  # registered ID for ElsterBooks
PRODUCT_VERSION = "3.0"

TRANSACTIONS_CSV_FILE_PATH = os.path.join(EXPORT_PATH, "transactions.csv")
TRANSACTIONS_XLS_FILE_PATH = os.path.join(EXPORT_PATH, "Transaktionen.xlsx")
TRANSACTION_DATE_FORMAT = "%Y-%m-%d"
DAYS_WITHOUT_TAN = 90  # banks may waive the TAN for this period, for older transactions it is always required
COLOR_GREEN_DARK = "008000"

ONE_STEP_TAN = "999"  # security function without a second factor
SUPPORTED_TAN_PROCESS = "2"  # the only process supported by the FinTS library
PUSH_TAN_WORDS = ("push", "decoupled")  # confirmed in the app of the bank
IMAGE_TAN_WORDS = ("opt", "usb", "qr", "q1s", "ms1", "photo", "foto", "matrix")  # flicker code, picture or connected device


class FinTSInstitute(NamedTuple):
    """!
    @brief FinTS institute data.
    """
    blz: str
    bic: str
    institute: str
    url: str


class TransactionFileError(Exception):
    """!
    @brief The saved transactions are not readable. The message is shown to the user.
    """


class TransactionItem(NamedTuple):
    """!
    @brief Single bank transaction entry from FinTS with date and amount.
    """
    date: datetime
    amount: float
    purpose: str
    text: str
    applicant_name: str
    customer_reference: str


def is_tan_mechanism_supported(tan_mechanism: Any) -> bool:
    """!
    @brief Check if a TAN mechanism can be used with a text and an input field. A picture or a flicker code of the bank can not be shown.
    @param tan_mechanism : TAN mechanism of the bank.
    @return True if the TAN mechanism can be selected.
    """
    description = " ".join(str(getattr(tan_mechanism, name, "") or "") for name in ("tech_id", "zka_id", "name")).lower()
    is_push = any(word in description for word in PUSH_TAN_WORDS)
    is_image_required = any(word in description for word in IMAGE_TAN_WORDS)
    return (tan_mechanism.security_function != ONE_STEP_TAN) and (tan_mechanism.tan_process == SUPPORTED_TAN_PROCESS) and (is_push or not is_image_required)


def get_fints_institutes() -> list[FinTSInstitute]:
    """!
    @brief Read FinTS institute data from CSV file.
    @return list of FinTS institute entries.
    """
    institutes = []
    with open(FINTS_INSTITUTE_FILE, mode="r", encoding="latin1", newline="") as csv_file:
        reader = csv.reader(csv_file, delimiter=";", quotechar='"')
        next(reader)  # skip header
        for row in reader:
            blz = row[1]
            bic = row[2]
            institute = row[3]
            url = row[24]
            if blz and institute and url:
                institutes.append(FinTSInstitute(blz, bic, institute, url))
    return institutes


def read_transaction_file_rows(transaction_file: str = TRANSACTIONS_CSV_FILE_PATH) -> list[list[str]]:
    """!
    @brief Read data from transaction CSV file.
    @param transaction_file : path to transaction CSV file.
    @return rows of the file including the header row, empty if there is no file.
    """
    rows = []
    if os.path.exists(transaction_file):
        with open(transaction_file, mode="r", encoding="utf-8", newline="") as csv_file:
            reader = csv.reader(csv_file, delimiter=";", quotechar='"')
            for row in reader:
                rows.append(row)
    return rows


def get_retrieval_time() -> datetime | None:
    """!
    @brief Get the time of the last successful transaction retrieval.
    @return time of the transaction file, None if there is no file.
    """
    if os.path.exists(TRANSACTIONS_CSV_FILE_PATH):
        return datetime.fromtimestamp(os.path.getmtime(TRANSACTIONS_CSV_FILE_PATH))
    return None


def create_transaction_file(transactions: list[list[Any]]) -> None:
    """!
    @brief Create transaction CSV file.
    @param transactions : list of transaction row data.
    """
    if not os.path.exists(EXPORT_PATH):
        os.makedirs(EXPORT_PATH)
    with open(TRANSACTIONS_CSV_FILE_PATH, mode="w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, delimiter=";")
        writer.writerow(["Datum", "Betrag", "Verwendungszweck", "Buchungstext", "Auftraggeber", "Referenz"])
        for transaction in transactions:
            writer.writerow(transaction)


def create_transaction_xls_file(transactions: list[TransactionItem]) -> None:
    """!
    @brief Create transaction XLS report file.
    @param transactions : list of transaction items.
    """
    header = ["Datum", "Betrag", "Auftraggeber", "Verwendungszweck", "Buchungstext", "Referenz"]
    if not os.path.exists(EXPORT_PATH):
        os.makedirs(EXPORT_PATH)
    xls_creator = XLSCreator()
    worksheet = xls_creator.workbook.active
    worksheet.title = "Transaktionen"
    worksheet.column_dimensions["A"].width = 10  # Datum
    worksheet.column_dimensions["B"].width = 15  # Betrag
    worksheet.column_dimensions["C"].width = 30  # Auftraggeber
    worksheet.column_dimensions["D"].width = 50  # Verwendungszweck
    worksheet.column_dimensions["E"].width = 20  # Buchungstext
    worksheet.column_dimensions["F"].width = 20  # Referenz
    for i, title in enumerate(header):
        xls_creator.set_cell(worksheet, 1, i + 1, title, bold=True)
    for idx, transaction in enumerate(reversed(transactions)):
        row = idx + 2
        color = COLOR_GREEN_DARK if transaction.amount >= 0 else COLOR_RED
        xls_creator.set_cell(worksheet, row, 1, transaction.date.strftime(DATE_FORMAT_JSON), number_format=NUMBER_FORMAT_DATETIME)
        xls_creator.set_cell(worksheet, row, 2, transaction.amount, color=color, number_format=NUMBER_FORMAT_EUR)
        xls_creator.set_cell(worksheet, row, 3, str(transaction.applicant_name))
        xls_creator.set_cell(worksheet, row, 4, str(transaction.purpose))
        xls_creator.set_cell(worksheet, row, 5, str(transaction.text))
        xls_creator.set_cell(worksheet, row, 6, str(transaction.customer_reference))
    # Excel requires at least one row below the header
    xls_creator.set_table(worksheet, max_col=len(header), max_row=max(len(transactions), 1) + 1, min_col=1, min_row=1)
    xls_creator.save(TRANSACTIONS_XLS_FILE_PATH)


def get_transaction_rows(response: Any) -> list[list[Any]]:
    """!
    @brief Convert the answer of the bank to the rows of the transaction file.
    @param response : booked and pending XML data if a TAN was required, otherwise a list of transactions. Banks with MT940 format always send a list.
    @return list of transaction row data.
    """
    if isinstance(response, tuple):
        booked_streams, _pending_streams = response
        transactions = [Transaction(entry) for stream in booked_streams for entry in camt053_to_dict(stream)]
    else:
        transactions = list(response)
    rows = []
    for transaction in transactions:
        data = transaction.data
        amount_entry = data.get("amount")
        rows.append([
            data.get("date"),
            amount_entry.amount if amount_entry else None,
            data.get("purpose"),
            data.get("text") or data.get("posting_text"),  # posting_text for MT940
            data.get("applicant_name"),
            data.get("customer_reference")
        ])
    return rows


def get_fints_error_text(error: Exception) -> str:
    """!
    @brief Get an understandable text for an error of the bank connection.
    @param error : error of the FinTS client.
    @return error text.
    """
    err_msg = str(error)
    sentence = err_msg if err_msg.endswith((".", "!", "?")) else f"{err_msg}."
    match err_msg:
        case "Couldn't establish dialog with bank, Authentication data wrong?":
            text = "Die Anmeldung bei der Bank ist nicht möglich. Bitte FinTS-URL, Benutzername (Alias) und PIN prüfen."
        case "Bad status code 404":
            text = "Die FinTS-URL ist falsch."
        case "Error during dialog initialization, PIN wrong?":
            text = "Die Zugangsdaten sind falsch. Bitte Benutzername (Alias) und PIN prüfen."
        case "Could not find system_id":
            text = "Die Bankleitzahl ist falsch."  # or product ID not valid
        case _:
            if err_msg.startswith("Could not connect to FinTS endpoint"):
                text = "Keine Verbindung zur Bank. Bitte Internetverbindung und FinTS-URL prüfen."
            elif err_msg.startswith("Error during dialog initialization, could not fetch BPD"):
                text = "Bankleitzahl und FinTS-URL passen nicht zusammen."
            elif isinstance(error, (FinTSError, ValueError)):
                text = f"FinTS-Fehler: {sentence}"
            else:
                text = f"Unbekannter Fehler: {sentence}"
    return text


def delete_transaction_files() -> list[str]:
    """!
    @brief Delete transaction CSV and XLS files.
    @return names of the files that could not be deleted, e.g. because they are still open.
    """
    return [os.path.basename(file_path) for file_path in (TRANSACTIONS_CSV_FILE_PATH, TRANSACTIONS_XLS_FILE_PATH) if not delete_file(file_path)]


class FinTSClient:
    """!
    @brief FinTS client for retrieving bank transaction data.
    @param ui : main window instance.
    @param pte_output : text widget for result output.
    """

    def __init__(self, ui: "MainWindow", pte_output: QPlainTextEdit) -> None:
        self.ui = ui
        self.pte_output = pte_output
        self.fints_institutes = get_fints_institutes()
        self.bank_code = ""
        self.fints_url = ""
        self.user_id = ""
        self.pin = ""
        self.iban = ""
        self.tan_mechanism = ""
        self.client: FinTS3PinTanClient | None = None

    def read_saved_transactions(self) -> list[TransactionItem]:
        """!
        @brief Parse transactions from CSV file. A TransactionFileError is raised if the file is not readable, e.g. because it has been saved with Excel.
        @return list of parsed transaction items.
        """
        transactions = []
        try:
            raw_data = read_transaction_file_rows()
            for row in raw_data[1:]:  # skip header
                amount_text = row[1].replace(CURRENCY_EURO, "").strip()
                if not (row[0] and amount_text):
                    log.warning("Transaction without date or amount skipped")
                    continue
                amount = float(amount_text)
                transaction = TransactionItem(datetime.strptime(row[0], TRANSACTION_DATE_FORMAT), amount,
                                              row[2], row[3], row[4], row[5])
                transactions.append(transaction)
        except (OSError, ValueError, IndexError, csv.Error) as e:  # ValueError: other format of numbers, dates or characters
            log.warning("Transaction file not readable: %s", e)
            raise TransactionFileError("Die Datei mit den Transaktionen ist nicht lesbar. Bitte Transaktionen neu abrufen.") from e
        return transactions

    def ask_for_tan(self, client: FinTS3PinTanClient, response: NeedTANResponse) -> Any | None:
        """!
        @brief Prompt user for TAN input and send it to the bank. Ask again as long as the bank requires a confirmation.
        @param client : FinTS client instance.
        @param response : TAN response from the bank.
        @return answer of the bank after the TAN was accepted, None if the user canceled.
        """
        result: Any = response
        hint = ""
        while isinstance(result, NeedTANResponse):
            self.pte_output.setPlainText(result.challenge)
            if getattr(result, "challenge_hhduc", None):
                if GUI_INPUT:
                    pass  # self.pte_output.setPlainText(result.challenge_hhduc)  # TODO in GUI not work
                else:
                    try:
                        terminal_flicker_unix(result.challenge_hhduc)
                    except KeyboardInterrupt:
                        pass
            if result.decoupled:
                tan = ""  # not required, confirmed in the app
                if GUI_INPUT:
                    choice = QMessageBox.information(self.ui, "Fortfahren", f"{hint}Bitte klicken Sie OK, nachdem Sie die Transaktion bestätigt haben.",
                                                     QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
                    is_confirmed = choice == QMessageBox.StandardButton.Ok
                else:
                    input("Please press enter after confirming the transaction in your app:")
                    is_confirmed = True
                hint = "Die Bestätigung ist noch nicht bei der Bank angekommen.\n"
            else:
                if GUI_INPUT:
                    tan, is_confirmed = QInputDialog.getText(self.ui, "TAN-Verfahren", "Bitte geben Sie die TAN ein.")
                else:
                    tan = input("Please enter TAN:")
                    is_confirmed = True
                tan = tan.strip()
                is_confirmed = is_confirmed and bool(tan)  # an empty TAN counts as failed attempt
            if not is_confirmed:
                return None
            result = client.send_tan(result, tan)
        return result

    def connect_client(self) -> tuple[bool, str]:
        """!
        @brief Connect to FinTS bank server.
        @return success status and status text.
        """
        is_successful = False
        # load existing client states
        client_data = None
        if WRITE_SESSION_DATA:
            if os.path.exists(DATAFILE):
                with open(DATAFILE, mode="rb") as f:
                    client_data = f.read()
        try:
            self.client = FinTS3PinTanClient(
                bank_identifier=self.bank_code,
                user_id=self.user_id,
                pin=self.pin,
                server=self.fints_url,
                from_data=client_data,
                product_id=PRODUCT_ID,
                product_version=PRODUCT_VERSION,
            )

            if not GUI_INPUT:
                minimal_interactive_cli_bootstrap(self.client)

            self.client.get_sepa_accounts()  # call account data to check connection

        except Exception as e:
            status_text = get_fints_error_text(e)
        else:
            status_text = "Erfolgreich verbunden"
            is_successful = True

        return is_successful, status_text

    def get_accounts(self) -> dict[str, str]:
        """!
        @brief Get available bank accounts.
        @return mapping of display label to IBAN.
        """
        account_map = {}
        assert self.client is not None
        with self.client:
            info = self.client.get_information()
            info_accounts = info.get("accounts")
            for account in info_accounts:
                iban = account.get("iban")
                product_name = account.get("product_name")
                account_map[f"{iban} {product_name}"] = iban
        return account_map

    def get_tan_mechanisms(self) -> dict[str, str]:
        """!
        @brief Get the TAN mechanisms of the bank that are supported by the application.
        @return mapping of security function code to display name.
        """
        mechanism_map = {}
        assert self.client is not None
        with self.client:
            tan_mechanisms = self.client.get_tan_mechanisms()
            for tan_mechanism in tan_mechanisms.values():
                if is_tan_mechanism_supported(tan_mechanism):
                    mechanism_map[tan_mechanism.security_function] = f"{tan_mechanism.security_function} {tan_mechanism.name}"
        return mechanism_map

    def fetch_and_save_transactions(self, days: int | None = None) -> tuple[bool, str]:
        """!
        @brief Retrieve transactions from bank and save to CSV file.
        @param days : number of days to retrieve including today, None for all available transactions.
        @return success status and status text.
        """
        is_successful = False
        assert self.client is not None
        start_date = date.today() - timedelta(days=days - 1) if days is not None else None
        try:
            if self.tan_mechanism:
                self.client.set_tan_mechanism(self.tan_mechanism)

            with self.client:
                selected_account = next((account for account in self.client.get_sepa_accounts() if account.iban == self.iban), None)
                if selected_account is None:
                    status_text = "Das Konto wurde nicht gefunden."
                else:
                    response = self.client.get_transactions(selected_account, start_date=start_date)
                    if isinstance(response, NeedTANResponse):
                        response = self.ask_for_tan(self.client, response)
                    else:
                        log.debug("No TAN required")

                    if response is None:
                        status_text = "TAN-Eingabe abgebrochen. Es wurden keine Transaktionen abgerufen."
                    else:
                        transactions = get_transaction_rows(response)
                        create_transaction_file(transactions)
                        is_successful = True
                        status_text = f"Es wurden {len(transactions)} Transaktionen für das Konto {selected_account.iban} gefunden."

                        if WRITE_SESSION_DATA:
                            client_blob = self.client.deconstruct(including_private=True)
                            with open(DATAFILE, mode="wb") as f:
                                f.write(client_blob)
        except OSError as e:  # connection errors are reported as FinTSError
            is_successful = False
            status_text = f"Transaktionen konnten nicht gespeichert werden: {get_file_error_text(e)}"
        except Exception as e:
            log.error("Transactions not received: %s", e)
            self.client = None  # the session with the bank is not usable anymore
            is_successful = False
            status_text = f"{get_fints_error_text(e)} Bitte neu verbinden."
        return is_successful, status_text
