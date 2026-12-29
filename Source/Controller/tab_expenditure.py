"""!
********************************************************************************
@file   tab_expenditure.py
@brief  Tab for managing expenditure.
********************************************************************************
"""

import logging
from typing import TYPE_CHECKING

from Source.Util.app_data import KEY_EXPENDITURE_COLUMN
from Source.Controller.dialog_receipt import EReceiptType
from Source.Controller.tab_receipt_base import TabReceiptBase
from Source.Controller.table_filter import RECEIPT_COLUMN_NAMES
from Source.Model.expenditure import read_expenditures, EXPENDITURE_ATTACHMENT_FOLDER, add_expenditure, delete_expenditure
from Source.Model.expenditure import find_expenditure_payments
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)


class TabExpenditure(TabReceiptBase):
    """!
    @brief Controller for the Expenditure tab.
    @param ui : main window
    @param tab_idx : Index of this tab in the tab widget
    """

    def __init__(self, ui: "MainWindow", tab_idx: int) -> None:
        find_payments_func = find_expenditure_payments
        super().__init__(ui, tab_idx,
                         title="Ausgaben",
                         attachment_folder=EXPENDITURE_ATTACHMENT_FOLDER,
                         column_setting_key=KEY_EXPENDITURE_COLUMN,
                         btn_1_name="Ausgabe erfassen",
                         receipt_type=EReceiptType.EXPENDITURE,
                         read_func=read_expenditures,
                         add_func=add_expenditure,
                         delete_func=delete_expenditure,
                         find_payments_func=find_payments_func,
                         date_right_align=False,
                         table_filter_kwargs={"pre_sort_idx": RECEIPT_COLUMN_NAMES.index("Handelspartner")})
