"""!
********************************************************************************
@file   tab_receipt_base.py
@brief  Base class for income and expenditure tabs.
********************************************************************************
"""

import os
import logging
from typing import Any, TYPE_CHECKING
from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog
from PyQt6.QtWidgets import QWidget

from Source.Controller.table_filter import TableFilter, CellData, RECEIPT_COLUMN_NAMES, ATTACH_IDX, DESCRIPTION_IDX, \
    DATE_IDX
from Source.Controller.dialog_receipt import ReceiptDialog, EReceiptType
from Source.Model.data_handler import INVOICE_FILE_TYPES, EReceiptFields, get_payment_status, \
    find_file, convert_to_de_amount, DATE_FORMAT_JSON
from Source.Model.company import ECompanyFields, COMPANY_DEFAULT_FIELD
from Source.Model.payment_matching import PaymentMatch
from Source.Model.fin_ts import TransactionItem
from Source.Controller.dialog_payment_match import PaymentMatchDialog
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)


class TabReceiptBase:
    """!
    @brief Base controller for receipt tabs (income/expenditure).
    @param ui : main window
    @param tab_idx : Index of this tab in the tab widget
    @param title : display title of the tab
    @param attachment_folder : attachment folder relative to the data path
    @param column_setting_key : settings key of the table columns
    @param btn_1_name : name of the button to record a receipt
    @param receipt_type : type of the receipts
    @param read_func : function to read all receipts
    @param add_func : function to save a receipt
    @param delete_func : function to delete a receipt
    @param find_payments_func : function to find the bank payments of the receipts, None if not supported
    @param date_right_align : True to align the dates to the right
    @param table_filter_kwargs : additional arguments for the table
    """

    def __init__(self, ui: "MainWindow", tab_idx: int, *,
                 title: str, attachment_folder: str, column_setting_key: str,
                 btn_1_name: str, receipt_type: EReceiptType,
                 read_func: Callable[..., Any], add_func: Callable[..., Any],
                 delete_func: Callable[..., Any],
                 find_payments_func: Callable[..., Any] | None = None,
                 date_right_align: bool = False,
                 table_filter_kwargs: dict[str, Any] | None = None) -> None:
        self.ui = ui
        self._attachment_folder = attachment_folder
        self._receipt_type = receipt_type
        self._read_func = read_func
        self._add_func = add_func
        self._find_payments_func = find_payments_func
        self._date_right_align = date_right_align
        ui.tabWidget.setTabText(tab_idx, title)
        extra_kwargs = table_filter_kwargs or {}
        self.table_filter = TableFilter(ui, ui.tabWidget, tab_idx, title, folder_path=attachment_folder,
                                        btn_1_name=btn_1_name, btn_1_cb=self._new_receipt,
                                        table_double_click_func=self.on_item_double_clicked,
                                        table_header=RECEIPT_COLUMN_NAMES,
                                        sort_idx=DATE_IDX, is_ascending=False, fill_column_idx=DESCRIPTION_IDX,
                                        delete_func=delete_func, update_table_func=self.set_table_data,
                                        import_func=self._new_receipt,
                                        column_setting_key=column_setting_key,
                                        **extra_kwargs)
        self.receipts: list[dict[EReceiptFields, Any]] = []

    def set_table_data(self, rewrite_files: bool = False, rename_files: bool = False, update_dashboard: bool = True) -> None:
        """!
        @brief Read receipt data and update the table.
        @param rewrite_files : write all data files again with the current structure
        @param rename_files : rename the files to match their data, only used if the files are written again
        @param update_dashboard : Whether to update the dashboard.
        """
        self.receipts = self._read_func(self.ui.model.data_path)
        rows = []
        for receipt in self.receipts:
            if rewrite_files:
                self._add_func(self.ui.model.data_path, self.ui.model.is_git_add_enabled, receipt, receipt[EReceiptFields.ID], rename=rename_files)
            status, icon = get_payment_status(receipt, self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.PAYMENT_DAYS])
            if isinstance(receipt[EReceiptFields.NET_AMOUNT], (float, int)):
                net_cell = CellData(text=f"{convert_to_de_amount(receipt[EReceiptFields.NET_AMOUNT])} €", right_align=True, sort_value=receipt[EReceiptFields.NET_AMOUNT])
            else:
                net_cell = CellData(text="", right_align=True)
            if isinstance(receipt[EReceiptFields.GROSS_AMOUNT], (float, int)):
                gross_cell = CellData(text=f"{convert_to_de_amount(receipt[EReceiptFields.GROSS_AMOUNT])} €", right_align=True, sort_value=receipt[EReceiptFields.GROSS_AMOUNT])
            else:
                gross_cell = CellData(text="", right_align=True)
            row = [
                CellData(text=status, icon=icon),
                CellData(text=receipt[EReceiptFields.PAYMENT_DATE], right_align=self._date_right_align, is_date=True),
                CellData(text=receipt[EReceiptFields.INVOICE_DATE], right_align=self._date_right_align, is_date=True),
                CellData(text=receipt[EReceiptFields.INVOICE_NUMBER]),
                CellData(text=receipt[EReceiptFields.DELIVERY_DATE]),
                CellData(text=receipt[EReceiptFields.GROUP]),
                CellData(icon=self.table_filter.get_attach_icon(receipt[EReceiptFields.ATTACHMENT])),
                CellData(text=receipt[EReceiptFields.TRADE_PARTNER]),
                CellData(text=receipt[EReceiptFields.DESCRIPTION]),
                CellData(text=receipt[EReceiptFields.COMMENT]),
                net_cell,
                gross_cell,
                CellData(text=receipt[EReceiptFields.ID]),
            ]
            rows.append(row)
        self.table_filter.update_table(rows)
        self.table_filter.table.setColumnHidden(len(RECEIPT_COLUMN_NAMES) - 1, True)
        if update_dashboard:
            self.ui.tab_dashboard.update_dashboard_data()

    def match_payments(self, transactions: list[TransactionItem], parent: QWidget | None = None) -> list[PaymentMatch]:
        """!
        @brief Match bank transactions to mark receipts as paid. Matches that are not reliable must be confirmed.
        @param transactions : List of bank transactions to match.
        @param parent : Parent window for the confirmation.
        @return Saved matches.
        """
        saved_matches: list[PaymentMatch] = []
        if self._find_payments_func:
            matches = self._find_payments_func(self.ui.model.data_path, transactions)
            selected_matches = [match for match in matches if match.is_reliable]
            uncertain_matches = [match for match in matches if not match.is_reliable]
            if uncertain_matches:
                selected_matches += PaymentMatchDialog(self.ui, uncertain_matches, parent).get_selected_matches()
            try:
                for match in selected_matches:
                    match.receipt[EReceiptFields.PAYMENT_DATE] = match.transaction.date.strftime(DATE_FORMAT_JSON)
                    self._add_func(self.ui.model.data_path, False, match.receipt, match.receipt[EReceiptFields.ID])
                    saved_matches.append(match)
            finally:
                self.set_table_data()  # show also the receipts that have been saved before an error
        return saved_matches

    def on_item_double_clicked(self, row: int, col: int, _value: str) -> None:
        """!
        @brief Callback for double-click events on table entries.
        @param row : clicked row index
        @param col : clicked column index
        @param _value : Value of the clicked cell.
        """
        model = self.table_filter.table.model()
        assert model is not None
        uid_index = model.index(row, len(RECEIPT_COLUMN_NAMES) - 1)
        uid = model.data(uid_index, Qt.ItemDataRole.DisplayRole)

        if uid is not None:
            if col == ATTACH_IDX:
                self.open_receipt_file(uid)
            else:
                self.open_receipt(uid)

    def open_receipt(self, uid: str) -> None:
        """!
        @brief Open the dialog of the receipt with the given UID.
        @param uid : Unique receipt identifier.
        """
        found_receipt = next((r for r in self.receipts if r[EReceiptFields.ID] == uid), None)
        if found_receipt is not None:
            ReceiptDialog(self.ui, found_receipt, uid, receipt_type=self._receipt_type)
            self.set_table_data()
        else:
            self.ui.set_status("Beleg nicht gefunden", highlight=True)

    def open_receipt_file(self, uid: str) -> None:
        """!
        @brief Open the attached file of the receipt with the given UID.
        @param uid : Unique receipt identifier, the first 8 characters are sufficient.
        """
        receipt_path = os.path.join(self.ui.model.data_path, self._attachment_folder)
        file_name = next((receipt[EReceiptFields.ATTACHMENT] for receipt in self.receipts if receipt[EReceiptFields.ID] == uid), None)
        attachment_file = find_file(receipt_path, uid, file_name=file_name)
        if attachment_file:
            self.ui.open_attachment(attachment_file)
        else:
            self.ui.set_status("Der Anhang zu diesem Beleg fehlt.", highlight=True)

    def _new_receipt(self, import_file: str | None = None) -> None:
        """!
        @brief Open the dialog to record a file as new receipt.
        @param import_file : file to record, None to select it in a file dialog.
        """
        if import_file:
            file_path = import_file  # the file type was already checked
        else:
            caption = f"{self._receipt_type.value} erfassen"
            file_path, _ = QFileDialog.getOpenFileName(parent=self.ui, caption=caption,
                                                       directory=self.ui.model.get_last_path(),
                                                       filter=INVOICE_FILE_TYPES)
        if file_path:
            self.ui.model.set_last_path(os.path.dirname(file_path))
            ReceiptDialog(self.ui, file_path=file_path, receipt_type=self._receipt_type)
            self.set_table_data()
