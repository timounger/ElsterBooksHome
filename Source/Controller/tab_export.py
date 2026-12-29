"""!
********************************************************************************
@file   tab_export.py
@brief  Tab for reports, backups, PDF and banking functions, data maintenance and Git.
********************************************************************************
"""

import os
import logging
import subprocess
from datetime import datetime
import shutil
from pathlib import Path
from typing import TYPE_CHECKING
import pymupdf  # PyMuPDF

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap, QIcon
from PyQt6.QtWidgets import QFileDialog, QMessageBox, QInputDialog

from Source.Util.app_data import EXPORT_PATH, DATA_PATH, open_explorer, run_subprocess, GIT_IGNORE_FILE, GIT_REPO_PATH, \
    ICON_OPEN_FOLDER_LIGHT, ICON_OPEN_FOLDER_DARK, ICON_GIT_COMMIT, ICON_GIT_PULL, ICON_GIT_PUSH, ICON_CREATE_REPO
from Source.Model.data_handler import PDF_FILE_TYPES, MONTH_NAMES, create_repo, check_git_changes, commit_all_changes, \
    PORTABLE_GIT_EXE, is_git_repo_valid, git_add, git_delete, MONTHS_IN_YEAR, get_file_error_text, \
    delete_file, EReceiptFields, get_git_branch, has_git_commits, is_git_branch_linked, get_git_address, set_git_address, get_git_address_error, \
    hide_credentials, is_git_repo_available, GitStatusError
from Source.Model.company import LOGO_PNG_PATH, COMPANY_BOOKING_FIELD, COMPANY_DEFAULT_FIELD, ECompanyFields
from Source.Model.document import find_orphaned_documents
from Source.Model.income import find_orphaned_incomes
from Source.Model.expenditure import find_orphaned_expenditures
from Source.Model.export import ExportReport, ReportDataError, EReportType, DATEV_INCOME_FILE, DATEV_EXPENDITURE_FILE
from Source.Views.tabs.tab_export_ui import Ui_Export
from Source.Worker.tools_downloader import ToolsDownloader
from Source.Worker.git_sync import GitSync, EGitAction
from Source.Controller.dialog_commit import CommitDialog
from Source.Controller.dialog_tools_download import ToolsDownloadDialog
from Source.Controller.dialog_banking import BankingDialog
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

NO_SPEC = "Keine Angabe"
QUARTER_NAMES = ["I. Kalendervierteljahr", "II. Kalendervierteljahr", "III. Kalendervierteljahr", "IV. Kalendervierteljahr"]
UST_VA_DAY_LIMIT = 10
MAX_LISTED_FILES = 10  # maximum number of file names in a message
TRANSFER_STATUS_TIME = 60 * 60 * 1000  # the status is replaced after the transfer


def get_file_list_text(file_paths: list[str]) -> str:
    """!
    @brief Get a list of file names for a message.
    @param file_paths : files to list.
    @return file names line by line, long lists are shortened.
    """
    lines = [os.path.basename(file_path) for file_path in file_paths[:MAX_LISTED_FILES]]
    if len(file_paths) > MAX_LISTED_FILES:
        lines.append(f"… und {len(file_paths) - MAX_LISTED_FILES} weitere")
    return "\n".join(lines)


class TabExport:
    """!
    @brief Controller for the Export tab.
    @param ui : main window
    @param tab_idx : Index of this tab in the tab widget
    """

    def __init__(self, ui: "MainWindow", tab_idx: int) -> None:
        self.ui = ui
        self.is_quarterly_tax: bool | None = None  # setting for which the period has been selected
        title = "Export"
        tab = ui.tabWidget.widget(tab_idx)
        self.ui.tabWidget.setTabText(tab_idx, title)
        self.ui_export = Ui_Export()
        self.ui_export.setupUi(tab)
        self.ui_export.lbl_title.setText(title)
        # open folder button
        self.ui_export.btn_open_folder.setText("")
        self.update_icons()
        self.ui_export.btn_open_folder.clicked.connect(self.open_export_folder_btn_clicked)
        # tax buttons
        self.ui_export.btn_ust_va.setText(EReportType.UST_VA)
        self.ui_export.btn_ust_va.clicked.connect(self.ust_va_btn_clicked)
        self.ui_export.btn_ust.setText(EReportType.UST)
        self.ui_export.btn_ust.clicked.connect(self.ust_btn_clicked)
        self.update_profit_report_btn()
        self.ui_export.btn_profit_report.clicked.connect(self.profit_report_btn_clicked)
        self.ui_export.btn_datev.setText(EReportType.DATEV)
        self.ui_export.btn_datev.clicked.connect(self.datev_btn_clicked)
        self.ui_export.btn_homeoffice_flat_rate.hide()
        self.ui_export.btn_travel_expenses.hide()
        # export buttons
        self.ui_export.btn_export.setText(EReportType.EXPORT_TOTAL)
        self.ui_export.btn_export.clicked.connect(self.export_btn_clicked)
        self.ui_export.btn_backup.clicked.connect(self.create_backup)
        # Transactions
        self.ui_export.btn_transactions.clicked.connect(self.transactions_btn_clicked)
        # PDF buttons
        self.ui_export.btn_pdf_combine.clicked.connect(self.pdf_combine_btn_clicked)
        # data update buttons
        self.ui_export.btn_update_data.clicked.connect(self.update_btn_clicked)
        self.ui_export.btn_update_data_rename.clicked.connect(self.update_rename_btn_clicked)
        self.ui_export.btn_data_clean.clicked.connect(self.clean_data_clicked)
        # git buttons
        self.ui_export.btn_git_commit.setIcon(QIcon(ICON_GIT_COMMIT))
        self.ui_export.btn_git_push.setIcon(QIcon(ICON_GIT_PUSH))
        self.ui_export.btn_git_pull.setIcon(QIcon(ICON_GIT_PULL))
        self.ui_export.btn_git_create_repo.setIcon(QIcon(ICON_CREATE_REPO))
        self.ui_export.btn_git_commit.clicked.connect(self.git_commit_btn_clicked)
        self.ui_export.btn_git_push.clicked.connect(self.git_push_btn_clicked)
        self.ui_export.btn_git_pull.clicked.connect(self.git_pull_btn_clicked)
        self.ui_export.btn_git_create_repo.clicked.connect(self.git_create_repo_btn_clicked)
        # tool buttons
        self.ui_export.btn_download_tools.clicked.connect(self.download_tools_btn_clicked)

        current_year = datetime.now().year
        current_month = datetime.now().month
        current_day = datetime.now().day
        # set period values
        self.ui_export.combo_period.addItem(NO_SPEC, None)
        for month_number, month_name in enumerate(MONTH_NAMES, start=1):
            self.ui_export.combo_period.addItem(month_name, [month_number])
        for quarter_idx, quarter_name in enumerate(QUARTER_NAMES):
            self.ui_export.combo_period.addItem(quarter_name, [(quarter_idx * 3) + i for i in range(1, 4)])
        self.update_default_period()
        # set year
        active_year = current_year
        if (current_month == 1) and (current_day <= UST_VA_DAY_LIMIT):
            active_year -= 1
        self.ui_export.sb_year.setValue(active_year)

        self.tools_downloader = ToolsDownloader()
        self.tools_download_dialog: ToolsDownloadDialog | None = None
        self.tools_downloader.finish_signal.connect(self.download_tools_finish)

        self.git_sync = GitSync()
        self.git_sync.finish_signal.connect(self.git_sync_finish)
        self.git_sync.error_signal.connect(self.git_sync_error)

        self.update_export_tab()

        # TODO disable while line unused
        self.ui_export.line_data_update.hide()

    def update_default_period(self) -> None:
        """!
        @brief Select the relevant month or quarter for the tax pre-declaration. The selection of the user is kept as long as the setting has not been changed.
        """
        is_quarterly = bool(self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.QUARTERLY_SALES_TAX])
        if is_quarterly != self.is_quarterly_tax:
            self.is_quarterly_tax = is_quarterly
            now = datetime.now()
            if now.day > UST_VA_DAY_LIMIT:  # tax pre-declaration is relevant up to this days for last month
                relevant_month = now.month
            else:
                relevant_month = MONTHS_IN_YEAR if (now.month == 1) else now.month - 1
            months_in_quarter = MONTHS_IN_YEAR // len(QUARTER_NAMES)
            period_name = QUARTER_NAMES[(relevant_month - 1) // months_in_quarter] if is_quarterly else MONTH_NAMES[relevant_month - 1]
            self.ui_export.combo_period.setCurrentIndex(self.ui_export.combo_period.findText(period_name))

    def update_icons(self) -> None:
        """!
        @brief Update the icons depending on the active theme.
        """
        self.ui_export.btn_open_folder.setIcon(QIcon(ICON_OPEN_FOLDER_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_OPEN_FOLDER_DARK))

    def update_export_tab(self) -> None:
        """!
        @brief Update UI elements and buttons for the export tab.
        """
        self.ui_export.company_logo.setPixmap(QPixmap(os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)))

        if os.path.isfile(PORTABLE_GIT_EXE):
            self.ui_export.groupBox_git.setVisible(True)
            if is_git_repo_valid():
                self.ui_export.btn_git_create_repo.hide()
                self.ui_export.line_git_actions.show()
                self.ui_export.btn_git_commit.show()
                self.ui_export.btn_git_push.show()
                self.ui_export.btn_git_pull.show()
            else:
                self.ui_export.btn_git_create_repo.show()
                self.ui_export.line_git_actions.hide()
                self.ui_export.btn_git_commit.hide()
                self.ui_export.btn_git_push.hide()
                self.ui_export.btn_git_pull.hide()
            self.ui_export.groupBox_tools.setVisible(False)
        else:
            self.ui_export.groupBox_git.setVisible(False)
            self.ui_export.groupBox_tools.setVisible(True)

    def update_profit_report_btn(self) -> None:
        """!
        @brief Update the EUR/GUV button text depending on profit calculation settings.
        """
        btn_text = EReportType.GUV if (self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.PROFIT_CALCULATION_CAPITAL]) else EReportType.EUR
        self.ui_export.btn_profit_report.setText(btn_text)

    def create_export(self, report_type: EReportType) -> None:
        """!
        @brief Create the selected export report.
        @param report_type : Report type.
        """
        year = None
        months = None
        period = None
        match report_type:
            case EReportType.UST_VA:
                period = self.ui_export.combo_period.currentText()
                months = self.ui_export.combo_period.currentData()
                year = self.ui_export.sb_year.value()
            case EReportType.UST | EReportType.EUR | EReportType.GUV | EReportType.DATEV:
                year = self.ui_export.sb_year.value()

        export_report = ExportReport(self.ui, report_type, year=year, months=months, period=period)
        self.ui.block_ui()
        if not os.path.exists(EXPORT_PATH):
            os.makedirs(EXPORT_PATH)
        file_path = f"{EXPORT_PATH}/{report_type.value}"
        if year is not None:
            file_path += f"_{year}"
        if period is not None:
            file_path += f"_{period}"
        file_path += ".xlsx"
        try:
            export_report.create_xlsx_report(file_path)
            error_text = ""
        except OSError as e:
            error_text = get_file_error_text(e)
        except ReportDataError as e:
            error_text = str(e)
        finally:
            self.ui.unblock_ui()  # clears the status
        if error_text:
            self.ui.set_status(f"Export nicht möglich: {error_text}", highlight=True)
        elif report_type == EReportType.DATEV:
            is_by_payment = export_report.date_field == EReceiptFields.PAYMENT_DATE  # otherwise the unpaid receipts are included
            unpaid_count = self.count_unpaid_receipts(self.ui_export.sb_year.value()) if is_by_payment else 0
            unpaid_text = f" Nicht enthalten, weil unbezahlt: {unpaid_count}" if unpaid_count else ""
            self.ui.set_status(f"Dateien wurden erstellt: {DATEV_INCOME_FILE} und {DATEV_EXPENDITURE_FILE}.{unpaid_text}", highlight=bool(unpaid_count))
            open_explorer(f"{EXPORT_PATH}/{DATEV_INCOME_FILE}")
        else:
            is_split = (report_type in (EReportType.UST_VA, EReportType.UST)) and (export_report.split_income_count > 0)
            split_text = f". Auf zwei Steuersätze aufgeteilte Einnahmen, bitte prüfen: {export_report.split_income_count}" if is_split else ""
            self.ui.set_status(f"Datei wurde erstellt: {file_path}{split_text}", highlight=is_split)
            self.ui.open_created_file(file_path)

    def count_unpaid_receipts(self, year: int) -> int:
        """!
        @brief Count the receipts that are missing in reports by payment date.
        @param year : year of the invoice date.
        @return number of incomes and expenditures without payment date.
        """
        receipts = self.ui.tab_income.receipts + self.ui.tab_expenditure.receipts
        return sum(not receipt[EReceiptFields.PAYMENT_DATE] and receipt[EReceiptFields.INVOICE_DATE].endswith(str(year)) for receipt in receipts)

    def create_backup(self) -> None:
        """!
        @brief Create a ZIP backup of the data folder, copy the ZIP file to the clipboard and show it in the explorer.
        """
        source_folder = Path(DATA_PATH)
        if source_folder.exists():
            self.ui.block_ui()
            now = datetime.now()
            suffix = now.strftime("%Y-%m-%d_%Hh%Mm%Ss")
            out_path = f"{EXPORT_PATH}/Backup_{suffix}"
            error_text = ""
            try:
                shutil.make_archive(out_path, "zip", source_folder)
            except OSError as e:
                error_text = get_file_error_text(e)
            finally:
                self.ui.unblock_ui()  # clears the status
            out_path += ".zip"
            if error_text:
                delete_file(out_path)  # an incomplete backup must not be mistaken for a valid one
                self.ui.set_status(f"Sicherung nicht möglich: {error_text}", highlight=True)
            else:
                # copy the ZIP file to the clipboard
                try:
                    run_subprocess(["powershell", "Set-Clipboard", "-LiteralPath", out_path])
                except (OSError, subprocess.CalledProcessError) as e:  # the backup itself has been created
                    log.warning("Backup not copied to the clipboard: %s", e)
                open_explorer(out_path)
                self.ui.set_status(f"Sicherung wurde erstellt: {out_path}")
        else:
            self.ui.set_status(f"Der Ordner existiert nicht: {source_folder}", highlight=True)

    def combine_pdf(self) -> None:
        """!
        @brief Combine multiple PDF files into a single PDF.
        """
        selected_files, _ = QFileDialog.getOpenFileNames(parent=self.ui, caption="PDF kombinieren",
                                                         directory=self.ui.model.get_last_path(),
                                                         filter=PDF_FILE_TYPES)
        if selected_files:
            self.ui.model.set_last_path(os.path.dirname(selected_files[0]))
            now = datetime.now()
            suffix = now.strftime("%Y-%m-%d_%Hh%Mm%Ss")
            _path, file_name = os.path.split(selected_files[0])
            file_name, _file_type = os.path.splitext(file_name)
            out_file = os.path.join(EXPORT_PATH, f"{file_name}_Kombiniert_{suffix}.pdf")
            content = b""
            error_text = ""
            with pymupdf.open() as combined_pdf:
                for pdf_file in selected_files:
                    try:
                        with pymupdf.open(pdf_file) as current_pdf:
                            if current_pdf.needs_pass:
                                error_text = f"{os.path.basename(pdf_file)} ist mit einem Passwort geschützt."
                                break
                            combined_pdf.insert_pdf(current_pdf)
                    except (OSError, RuntimeError, ValueError) as e:
                        log.warning("PDF not possible to read: %s", e)
                        error_text = f"{os.path.basename(pdf_file)} ist beschädigt oder nicht lesbar."
                        break
                if not error_text:
                    content = combined_pdf.tobytes()
            if not error_text:
                try:
                    os.makedirs(EXPORT_PATH, exist_ok=True)
                    with open(out_file, mode="wb") as file:
                        file.write(content)
                except OSError as e:
                    error_text = get_file_error_text(e)
            if error_text:
                self.ui.set_status(f"PDF-Dateien nicht kombiniert: {error_text}", highlight=True)
            else:
                self.ui.set_status(f"Datei wurde erstellt: {out_file}")
                open_explorer(out_file)

    def ust_va_btn_clicked(self) -> None:
        """!
        @brief Generate Umsatzsteuervoranmeldung (VAT pre-declaration) report for the selected month or quarter.
        """
        self.create_export(EReportType.UST_VA)

    def ust_btn_clicked(self) -> None:
        """!
        @brief Generate annual Umsatzsteuererklärung (VAT declaration) report.
        """
        self.create_export(EReportType.UST)

    def profit_report_btn_clicked(self) -> None:
        """!
        @brief Generate EÜR (Einnahmenüberschussrechnung) or GuV (Gewinn- und Verlustrechnung) report.
        """
        report_type = EReportType.EUR if (self.ui_export.btn_profit_report.text() == EReportType.EUR) else EReportType.GUV
        self.create_export(report_type)

    def export_btn_clicked(self) -> None:
        """!
        @brief Generate an overview of all incomes and expenditures of all years.
        """
        self.create_export(EReportType.EXPORT_TOTAL)

    def datev_btn_clicked(self) -> None:
        """!
        @brief Create CSV lists with the receipts of a year for the tax consultant. They are no posting batch in the DATEV format.
        """
        self.create_export(EReportType.DATEV)

    def open_export_folder_btn_clicked(self) -> None:
        """!
        @brief Open the export folder in the file explorer.
        """
        if not os.path.exists(EXPORT_PATH):
            os.makedirs(EXPORT_PATH)
        open_explorer(EXPORT_PATH, open_folder=True)

    def transactions_btn_clicked(self) -> None:
        """!
        @brief Open the banking dialog.
        """
        BankingDialog(self.ui)

    def pdf_combine_btn_clicked(self) -> None:
        """!
        @brief Call the PDF combine routine.
        """
        self.combine_pdf()

    def update_btn_clicked(self) -> None:
        """!
        @brief Write all data files again with the current structure without renaming them.
        """
        self.update_data(False, "Daten aktualisiert")

    def update_rename_btn_clicked(self) -> None:
        """!
        @brief Write all data files again with the current structure and rename them to match their data.
        """
        self.update_data(True, "Daten aktualisiert und Dateien umbenannt")

    def update_data(self, rename_files: bool, status: str) -> None:
        """!
        @brief Write all data files again and show an error if this is not possible.
        @param rename_files : True to rename the files too.
        @param status : status to show on success.
        """
        try:
            self.ui.update_all_tabs(rewrite_files=True, rename_files=rename_files)
            self.ui.set_status(status)
        except OSError as e:
            self.ui.update_all_tabs()  # show the data that has been written before the error
            self.ui.set_status(f"Daten nicht vollständig aktualisiert: {get_file_error_text(e)}", highlight=True)

    def get_git_changes(self) -> tuple[bool | None, str]:
        """!
        @brief Get the uncommitted changes and show an error if the repository is not readable.
        @return True if there are changes, None if this is unknown because of an error, and the summary of the changes.
        """
        has_changes: bool | None = None
        changes_summary = ""
        try:
            has_changes, changes_summary = check_git_changes()
        except GitStatusError as e:
            self.show_message(QMessageBox.Icon.Warning, "Git nicht möglich", str(e))
        return has_changes, changes_summary

    def git_commit_btn_clicked(self) -> None:
        """!
        @brief Open commit dialog and commit changes if confirmed.
        """
        has_changes, changes_summary = self.get_git_changes()
        if has_changes:
            self.commit_changes(changes_summary)
        elif has_changes is not None:
            self.ui.set_status("Keine Änderungen vorhanden", highlight=True)

    def commit_changes(self, changes_summary: str) -> bool:
        """!
        @brief Open commit dialog and commit changes if confirmed.
        @param changes_summary : Git change summary text.
        @return True if the changes are committed.
        """
        is_committed = False
        commit_dialog = CommitDialog(self.ui, changes_summary)
        if commit_dialog.is_confirmed:
            is_committed = commit_all_changes(commit_dialog.commit_message)
            if is_committed:
                self.ui.set_status("Daten committed")
            else:
                self.ui.set_status("Commit fehlgeschlagen. Die Daten sind gespeichert, aber es wurde keine Revision erstellt.", warning=True)
        return is_committed

    def git_push_btn_clicked(self) -> None:
        """!
        @brief Commit all changes and push the current branch to the remote Git repository.
        """
        branch = get_git_branch()
        if self.check_git_remote(branch) and (is_git_branch_linked(branch) or self.confirm_first_push(branch)):
            has_changes, changes_summary = self.get_git_changes()
            if (has_changes is not None) and (not has_changes or self.commit_changes(changes_summary)):
                if has_git_commits():
                    self.start_git_sync(EGitAction.PUSH)
                else:
                    self.ui.set_status("Es gibt noch keine Daten zum Übertragen.", highlight=True)

    def git_pull_btn_clicked(self) -> None:
        """!
        @brief Pull changes from the remote Git repository. Own changes are committed before, so that they are not lost.
        """
        if self.check_git_remote(get_git_branch()):
            has_changes, changes_summary = self.get_git_changes()
            # a new repository without commit takes over the data of the server
            if (has_changes is not None) and (not has_changes or not has_git_commits() or self.commit_changes(changes_summary)):
                self.start_git_sync(EGitAction.PULL)

    def check_git_remote(self, branch: str) -> bool:
        """!
        @brief Check if a branch is active and ask for the address of the remote repository if there is none.
        @param branch : current branch.
        @return True if the data can be transferred.
        """
        if branch:
            is_ready = bool(get_git_address()) or self.ask_git_address()
        else:
            is_ready = False
            self.show_message(QMessageBox.Icon.Warning, "Übertragung nicht möglich", "Im Git-Repository ist kein Branch aktiv.")
        return is_ready

    def ask_git_address(self) -> bool:
        """!
        @brief Ask for the address of the remote repository and save it.
        @return True if a valid address has been entered.
        """
        address = hide_credentials(get_git_address())
        error = ""
        is_valid = False
        is_ok = True
        while is_ok and not is_valid:
            text = "Adresse des Git-Repositorys, z. B. https://github.com/Name/Repository.git\n\n" \
                "Verwenden Sie nur ein privates Repository. Es werden alle Belege, Kontakte und Ihre persönlichen Daten übertragen."
            address, is_ok = QInputDialog.getText(self.ui, "Git-Repository", f"{error}\n\n{text}" if error else text, text=address)
            if is_ok:
                address = address.strip()
                error = get_git_address_error(address)
                is_valid = not error
        if is_valid:
            set_git_address(address)
        return is_valid

    def confirm_first_push(self, branch: str) -> bool:
        """!
        @brief Ask if the data shall be transferred to the remote repository for the first time.
        @param branch : branch to push.
        @return True if the data shall be transferred.
        """
        message_box = QMessageBox(QMessageBox.Icon.Question, "Daten zum Server übertragen?",
                                  f"Der Branch '{branch}' wird zum ersten Mal übertragen an:\n{hide_credentials(get_git_address())}\n\n"
                                  "Das Repository enthält alle Belege, Kontakte und Ihre persönlichen Daten und sollte privat sein.", parent=self.ui)
        message_box.setTextFormat(Qt.TextFormat.PlainText)
        btn_push = message_box.addButton("Übertragen", QMessageBox.ButtonRole.AcceptRole)
        btn_back = message_box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        message_box.setDefaultButton(btn_back)
        message_box.setEscapeButton(btn_back)
        message_box.exec()
        return message_box.clickedButton() is btn_push

    def start_git_sync(self, action: EGitAction) -> None:
        """!
        @brief Start the transfer in the background. The window is disabled until it is finished.
        @param action : action to execute.
        """
        self.ui.set_ui_enabled(False)
        self.ui.set_status(f"Git {action} läuft. Gegebenenfalls im Browser anmelden…", timeout=TRANSFER_STATUS_TIME)
        self.git_sync.start_action(action)

    def git_sync_finish(self, status: str) -> None:
        """!
        @brief Called when the transfer was successful.
        @param status : status text.
        """
        self.ui.set_ui_enabled(True)
        if self.git_sync.action == EGitAction.PULL:
            self.ui.tab_settings.reload_company_data()
            self.update_export_tab()
        self.ui.set_status(status)

    def git_sync_error(self, text: str, is_address_issue: bool) -> None:
        """!
        @brief Called when the transfer failed. Shows the reason and allows to change the address.
        @param text : error text.
        @param is_address_issue : True if another address can solve the problem.
        """
        self.ui.set_ui_enabled(True)
        self.ui.set_status(f"Git {self.git_sync.action} fehlgeschlagen", highlight=True)
        message_box = QMessageBox(QMessageBox.Icon.Warning, f"Git {self.git_sync.action} fehlgeschlagen", text, parent=self.ui)
        message_box.setTextFormat(Qt.TextFormat.PlainText)
        btn_ok = message_box.addButton(QMessageBox.StandardButton.Ok)
        btn_address = message_box.addButton("Adresse ändern", QMessageBox.ButtonRole.ActionRole) if is_address_issue else None
        message_box.setDefaultButton(btn_ok)
        message_box.setEscapeButton(btn_ok)
        message_box.exec()
        if (btn_address is not None) and (message_box.clickedButton() is btn_address) and self.ask_git_address():
            self.ui.set_status("Adresse gespeichert")

    def git_create_repo_btn_clicked(self) -> None:
        """!
        @brief Create a new Git repository and write a .gitignore template.
               The template is written first, because without it all files of the application would be committed.
               Nothing is created if another .gitignore exists and shall not be replaced.
        """
        error_text = ""
        is_confirmed = True
        try:
            if not is_git_repo_available():
                with open(GIT_IGNORE_FILE, mode="r", encoding="utf-8") as file:
                    git_ignore_content = file.read()
                git_ignore_file_path = os.path.join(GIT_REPO_PATH, ".gitignore")
                is_confirmed = self.confirm_git_ignore(git_ignore_file_path, git_ignore_content)
                if is_confirmed:
                    with open(git_ignore_file_path, mode="w", encoding="utf-8") as file:
                        file.write(git_ignore_content)
                    create_repo()
                    git_add(git_ignore_file_path)
            else:
                error_text = "Es gibt schon ein Repository, das nicht lesbar ist."
        except OSError as e:
            error_text = get_file_error_text(e)
        except subprocess.CalledProcessError as e:
            log.error("Git init failed: %s", e.stderr)
            error_text = (e.stderr or "").strip()
        if error_text:
            self.ui.set_status(f"Repository konnte nicht erstellt werden: {error_text}", highlight=True)
        elif is_confirmed:
            self.ui.set_status("Git-Repository erstellt")
        else:
            self.ui.set_status("Es wurde kein Repository erstellt.")
        self.update_export_tab()

    def confirm_git_ignore(self, file_path: str, content: str) -> bool:
        """!
        @brief Ask if an existing .gitignore file with other content shall be replaced.
        @param file_path : path of the .gitignore file.
        @param content : new content.
        @return True if the file can be written.
        """
        is_confirmed = True
        if os.path.exists(file_path):
            with open(file_path, mode="r", encoding="utf-8", errors="replace") as file:
                is_different = file.read() != content
            if is_different:
                message_box = QMessageBox(QMessageBox.Icon.Warning, ".gitignore ersetzen?",
                                          f"Im Ordner gibt es schon eine andere .gitignore-Datei. Für das Repository muss sie ersetzt werden.\n\n{os.path.abspath(file_path)}", parent=self.ui)
                message_box.setTextFormat(Qt.TextFormat.PlainText)
                btn_replace = message_box.addButton("Ersetzen", QMessageBox.ButtonRole.DestructiveRole)
                btn_back = message_box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
                message_box.setDefaultButton(btn_back)
                message_box.setEscapeButton(btn_back)
                message_box.exec()
                is_confirmed = message_box.clickedButton() is btn_replace
        return is_confirmed

    def clean_data_clicked(self) -> None:
        """!
        @brief Delete data files without attachment and attachments without data file after a confirmation.
               Nothing is deleted if a data file is not readable.
        """
        orphaned_files = []
        unreadable_files = []
        for find_func in (find_orphaned_incomes, find_orphaned_expenditures, find_orphaned_documents):
            orphaned, unreadable = find_func(self.ui.model.data_path)
            orphaned_files += orphaned
            unreadable_files += unreadable
        if unreadable_files:
            self.show_message(QMessageBox.Icon.Warning, "Es wurde nichts gelöscht",
                              f"Diese Dateien sind nicht lesbar, deshalb ist nicht sicher, welche Anhänge dazu gehören:\n\n{get_file_list_text(unreadable_files)}")
            self.ui.set_status("Es wurde nichts gelöscht, weil Dateien nicht lesbar sind.", highlight=True)
        elif not orphaned_files:
            self.ui.set_status("Keine unvollständigen Daten vorhanden")
        elif self.confirm_clean(orphaned_files):
            remaining_files = [file_path for file_path in orphaned_files if not git_delete(file_path)]
            if remaining_files:
                self.show_message(QMessageBox.Icon.Warning, "Nicht alles gelöscht",
                                  f"Diese Dateien konnten nicht gelöscht werden, z. B. weil sie noch geöffnet sind:\n\n{get_file_list_text(remaining_files)}")
            self.ui.set_status(f"{len(orphaned_files) - len(remaining_files)} von {len(orphaned_files)} unvollständigen Dateien gelöscht", highlight=bool(remaining_files))
        else:
            self.ui.set_status("Es wurde nichts gelöscht.")
        self.ui.update_all_tabs()

    def show_message(self, icon: QMessageBox.Icon, title: str, text: str) -> None:
        """!
        @brief Show a message box with plain text.
        @param icon : icon of the message.
        @param title : title of the message.
        @param text : text of the message.
        """
        message_box = QMessageBox(icon, title, text, parent=self.ui)
        message_box.setTextFormat(Qt.TextFormat.PlainText)
        message_box.exec()

    def confirm_clean(self, file_paths: list[str]) -> bool:
        """!
        @brief Ask if the incomplete data shall be deleted.
        @param file_paths : files to delete.
        @return True if the files shall be deleted.
        """
        count_text = "1 Datei hat" if (len(file_paths) == 1) else f"{len(file_paths)} Dateien haben"
        message_box = QMessageBox(QMessageBox.Icon.Warning, "Unvollständige Daten löschen?",
                                  f"{count_text} kein passendes Gegenstück (Anhang oder Daten). Wirklich löschen?\n\n{get_file_list_text(file_paths)}", parent=self.ui)
        message_box.setTextFormat(Qt.TextFormat.PlainText)
        btn_delete = message_box.addButton("Löschen", QMessageBox.ButtonRole.DestructiveRole)
        btn_back = message_box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        message_box.setDefaultButton(btn_back)
        message_box.setEscapeButton(btn_back)
        message_box.exec()
        return message_box.clickedButton() is btn_delete

    def download_tools_btn_clicked(self) -> None:
        """!
        @brief Start downloading external tools and show the progress in a dialog.
        """
        self.ui_export.btn_download_tools.setEnabled(False)
        self.tools_download_dialog = ToolsDownloadDialog(self.ui, self.tools_downloader)
        self.tools_download_dialog.show()
        self.tools_downloader.start()

    def download_tools_finish(self, status: str, is_error: bool) -> None:
        """!
        @brief Called when tool download finishes and updates UI. An error is shown in the dialog as long as it is open.
        @param status : result of the download.
        @param is_error : True if the tools have not been installed because of an error.
        """
        dialog = self.tools_download_dialog
        if is_error and (dialog is not None) and dialog.isVisible():
            dialog.show_error(status)
        else:
            if (dialog is not None) and dialog.isVisible():
                dialog.close()
            self.ui.set_status(status, highlight=is_error)
        self.ui_export.btn_download_tools.setEnabled(True)
        self.update_export_tab()
