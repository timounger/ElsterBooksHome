"""!
********************************************************************************
@file   tab_income.py
@brief  Tab for managing income.
********************************************************************************
"""

import logging
from typing import Any, TYPE_CHECKING

from Source.Util.app_data import KEY_INCOME_COLUMN, ICON_INVOICE_LIGHT, ICON_INVOICE_DARK
from Source.Controller.table_filter import INVOICE_NUMBER_IDX
from Source.Controller.dialog_receipt import EReceiptType
from Source.Controller.tab_receipt_base import TabReceiptBase
from Source.Controller.dialog_invoice import InvoiceDialog
from Source.Model.income import read_incomes, INCOME_ATTACHMENT_FOLDER, add_income, delete_income
from Source.Model.income import find_income_payments
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)


class TabIncome(TabReceiptBase):
    """!
    @brief Controller for the Income tab.
    @param ui : main window
    @param tab_idx : Index of this tab in the tab widget
    """

    def __init__(self, ui: "MainWindow", tab_idx: int) -> None:
        find_payments_func = find_income_payments
        super().__init__(ui, tab_idx,
                         title="Einnahmen",
                         attachment_folder=INCOME_ATTACHMENT_FOLDER,
                         column_setting_key=KEY_INCOME_COLUMN,
                         btn_1_name="Einnahme erfassen",
                         receipt_type=EReceiptType.INCOME,
                         read_func=read_incomes,
                         add_func=add_income,
                         delete_func=delete_income,
                         find_payments_func=find_payments_func,
                         date_right_align=True,
                         table_filter_kwargs={
                             "btn_2_name": "Rechnung erstellen",
                             "btn_2_icon": (ICON_INVOICE_LIGHT, ICON_INVOICE_DARK),
                             "btn_2_cb": self.create_invoice,
                             "pre_sort_idx": INVOICE_NUMBER_IDX,
                         })

    def create_invoice(self, uid: str | None = None) -> None:
        """!
        @brief Open an invoice creation dialog.
        @param uid : Unique identifier of the contact.
        """
        invoice_dialog: Any = None
        if invoice_dialog is None:
            invoice_dialog = InvoiceDialog(self.ui, uid)

    def new_income(self, import_file: str | None = None) -> None:
        """!
        @brief Open the dialog to record a file as new income.
        @param import_file : file to record, None to select it in a file dialog.
        """
        self._new_receipt(import_file)
