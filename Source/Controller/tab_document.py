"""!
********************************************************************************
@file   tab_document.py
@brief  Tab for managing and viewing documents.
********************************************************************************
"""

import os
import logging
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog

from Source.Util.app_data import KEY_DOCUMENT_COLUMN
from Source.Controller.table_filter import TableFilter, CellData, ATTACH, DESCRIPTION
from Source.Controller.dialog_document import DocumentDialog
from Source.Model.document import read_documents, DOCUMENT_ATTACHMENT_FOLDER, EDocumentFields, add_document, delete_document
from Source.Model.data_handler import INVOICE_FILE_TYPES, find_file
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

COLUMN_NAMES = ["Datum", ATTACH, DESCRIPTION, "Kommentar", "ID"]
ATTACH_IDX = COLUMN_NAMES.index(ATTACH)
DESCRIPTION_IDX = COLUMN_NAMES.index(DESCRIPTION)


class TabDocument:
    """!
    @brief Controller for the Documents tab.
    @param ui : main window
    @param tab_idx : Index of this tab in the tab widget
    """

    def __init__(self, ui: "MainWindow", tab_idx: int) -> None:
        self.ui = ui
        title = "Dokumente"
        ui.tabWidget.setTabText(tab_idx, title)
        self.table_filter = TableFilter(ui, ui.tabWidget, tab_idx, title, folder_path=DOCUMENT_ATTACHMENT_FOLDER,
                                        btn_1_name="Dokument erfassen", btn_1_cb=self.new_document,
                                        table_double_click_func=self.on_item_double_clicked, table_header=COLUMN_NAMES,
                                        sort_idx=0, is_ascending=False, fill_column_idx=DESCRIPTION_IDX,
                                        delete_func=delete_document, update_table_func=self.set_table_data,
                                        import_func=self.new_document,
                                        column_setting_key=KEY_DOCUMENT_COLUMN)
        self.documents: list[dict[EDocumentFields, str]] = []

    def set_table_data(self, rewrite_files: bool = False, rename_files: bool = False, update_dashboard: bool = True) -> None:
        """!
        @brief Read document data and update the table.
        @param rewrite_files : write all data files again with the current structure
        @param rename_files : rename the files to match their data, only used if the files are written again
        @param update_dashboard : update dashboard
        """
        self.documents = read_documents(self.ui.model.data_path)
        rows = []
        for document in self.documents:
            if rewrite_files:
                add_document(self.ui.model.data_path, self.ui.model.is_git_add_enabled, document, document[EDocumentFields.ID], rename=rename_files)
            row = [
                CellData(text=document[EDocumentFields.DOCUMENT_DATE], right_align=True, is_date=True),
                CellData(icon=self.table_filter.get_attach_icon(document[EDocumentFields.ATTACHMENT])),
                CellData(text=document[EDocumentFields.DESCRIPTION]),
                CellData(text=document[EDocumentFields.COMMENT]),
                CellData(text=document[EDocumentFields.ID]),
            ]
            rows.append(row)
        self.table_filter.update_table(rows)
        self.table_filter.table.setColumnHidden(len(COLUMN_NAMES) - 1, True)
        if update_dashboard:
            self.ui.tab_dashboard.update_dashboard_data()

    def on_item_double_clicked(self, row: int, col: int, _value: str) -> None:
        """!
        @brief Callback for double-click events on table entries.
        @param row : clicked row index
        @param col : clicked column index
        @param _value : value of clicked cell
        """
        model = self.table_filter.table.model()
        assert model is not None
        uid_index = model.index(row, len(COLUMN_NAMES) - 1)
        uid = model.data(uid_index, Qt.ItemDataRole.DisplayRole)

        if uid:
            if col == ATTACH_IDX:
                self.open_document_file(uid)
            else:
                self.open_document(uid)

    def open_document(self, uid: str) -> None:
        """!
        @brief Open the dialog of the document with the given UID.
        @param uid : Unique document identifier.
        """
        found_doc = next((doc for doc in self.documents if doc[EDocumentFields.ID] == uid), None)
        if found_doc is not None:
            DocumentDialog(self.ui, found_doc, uid)
            self.set_table_data()
        else:
            self.ui.set_status("Dokument nicht gefunden", highlight=True)  # state not possible

    def open_document_file(self, uid: str) -> None:
        """!
        @brief Open the attached document file for the given UID.
        @param uid : Unique document identifier, the first 8 characters are sufficient.
        """
        document_path = os.path.join(self.ui.model.data_path, DOCUMENT_ATTACHMENT_FOLDER)
        file_name = next((document[EDocumentFields.ATTACHMENT] for document in self.documents if document[EDocumentFields.ID] == uid), None)
        attachment_file = find_file(document_path, uid, file_name=file_name)
        if attachment_file:
            self.ui.open_attachment(attachment_file)
        else:
            self.ui.set_status("Die Datei zu diesem Dokument fehlt.", highlight=True)

    def new_document(self, import_file: str | None = None) -> None:
        """!
        @brief Open the dialog to record a file as new document.
        @param import_file : file to record, None to select it in a file dialog.
        """
        if import_file:
            file_path = import_file  # the file type was already checked
        else:
            file_path, _ = QFileDialog.getOpenFileName(parent=self.ui, caption="Dokument erfassen",
                                                       directory=self.ui.model.get_last_path(),
                                                       filter=INVOICE_FILE_TYPES)
        if file_path:
            self.ui.model.set_last_path(os.path.dirname(file_path))
            DocumentDialog(self.ui, file_path=file_path)
            self.set_table_data()
