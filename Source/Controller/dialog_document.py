"""!
********************************************************************************
@file   dialog_document.py
@brief  Dialog for creating and editing document entries.
********************************************************************************
"""

import copy
import logging
import os
from functools import partial
from typing import Any, TYPE_CHECKING

from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import QDate, Qt

from Source.Util.app_data import thread_dialog
from Source.Controller.preview_dialog import PreviewDialog
from Source.Views.dialogs.dialog_document_ui import Ui_DialogDocument
from Source.Model.document import delete_document, add_document, EDocumentFields, DOCUMENT_TEMPLATE, DOCUMENT_ATTACHMENT_FOLDER
from Source.Model.data_handler import QT_DATE_FORMAT, PDF_TYPE, find_file, get_delete_status, split_file_name, is_json_data_changed
from Source.Model.ai_data import DocumentData, EMPTY_DOCUMENT_DATA
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

WINDOW_SETTINGS_NAME = "document_"  # name to store size and position of the dialog


class DocumentDialog(PreviewDialog, Ui_DialogDocument):
    """!
    @brief Dialog for creating or editing a document entry.
    @param ui : main window.
    @param data : Existing document data (optional).
    @param uid : UID of the related document (optional).
    @param file_path : Path to the attached document file (optional).
    """

    def __init__(self, ui: "MainWindow", data: dict[EDocumentFields, Any] | None = None, uid: str | None = None,  # pylint: disable=keyword-arg-before-vararg
                 file_path: str | None = None, *args: Any, **kwargs: Any) -> None:
        super().__init__(parent=ui, *args, **kwargs)
        self.setupUi(self)
        self.setMinimumWidth(900)
        self.setMinimumHeight(500)
        self.setWindowFlags(Qt.WindowType.Window)  # set all window buttons (e.g max window size)
        self.ui = ui
        self.data = data
        self.original_data = copy.deepcopy(data) if data is not None else None  # to detect unchanged documents on save
        self.uid = uid
        self.file_path = file_path
        self._is_delete_pending = False

        self.init_pdf_view(self.page_pdf)
        self.init_splitter([300, 700], WINDOW_SETTINGS_NAME)

        thread_dialog(self)

    def show_dialog(self) -> None:
        """!
        @brief Initialize the dialog fields and display the dialog modally.
        """
        log.debug("Starting Document dialog")

        self.ui.model.theme_manager.apply_dialog_theme(self)
        self.lbl_ai_assist_status.setText("")
        preview_file = self.file_path

        if self.data is not None:
            # document date
            self.set_stored_date(self.de_document_date, self.data[EDocumentFields.DOCUMENT_DATE], "Datum")
            # description
            self.pte_description.setPlainText(self.data[EDocumentFields.DESCRIPTION])
            # comment
            self.pte_comment.setPlainText(self.data[EDocumentFields.COMMENT])
            if (preview_file is None) and (self.uid is not None):
                document_path = os.path.join(self.ui.model.data_path, DOCUMENT_ATTACHMENT_FOLDER)
                preview_file = find_file(document_path, self.uid, file_name=self.data[EDocumentFields.ATTACHMENT])
        else:
            self.btn_delete.hide()
            self.de_document_date.setDate(QDate.currentDate())
            if self.file_path is not None:
                use_file_name_for_content = True
                use_file_name_for_content = not self.start_ai_detection(self.file_path, DocumentData)
                if use_file_name_for_content:
                    self.set_file_name_data()
        # preview
        is_pdf = (preview_file is not None) and preview_file.lower().endswith(PDF_TYPE)
        if (preview_file is not None) and is_pdf:
            self.load_preview(preview_file)
        else:
            self.lbl_ai_assist_status.setText("Keine Vorschau verfügbar")
            self.lbl_ai_assist_status.setStyleSheet("color: grey;")
        self.init_page_navigation(is_pdf)

        self.setWindowTitle("Dokument")
        self.btn_save.clicked.connect(self.save_clicked)
        self.btn_delete.clicked.connect(self.delete_clicked)
        self.btn_cancel.clicked.connect(self.close)
        self.check_dates(self.de_document_date)  # show an invalid date already when the dialog is opened
        self.show_input_dialog()
        self.exec()
        self.release_preview()
        # Execute pending delete after the preview has released the file
        if self._is_delete_pending and self.uid is not None:
            is_deleted = delete_document(self.ui.model.data_path, self.uid)
            self.ui.set_status(get_delete_status("Dokument", is_deleted, has_file=True), highlight=not is_deleted)

    def get_text_fields(self) -> list[tuple[str, QWidget]]:
        """!
        @brief Get the input fields that can be filled with text selected in the PDF preview.
        @return name and input field.
        """
        return [("Datum", self.de_document_date), ("Beschreibung", self.pte_description), ("Kommentar", self.pte_comment)]

    def set_empty_fields(self, date: str | None, description: str | None) -> None:
        """!
        @brief Set date and description, but only if the user has not entered own data yet.
        @param date : document date, empty or None if unknown.
        @param description : document description, empty or None if unknown.
        """
        if date and (self.de_document_date.date() == QDate.currentDate()):
            self.de_document_date.setDate(QDate.fromString(date, QT_DATE_FORMAT))
        if description and not self.pte_description.toPlainText():
            self.pte_description.setPlainText(description)

    def set_file_name_data(self, date: str = "", description: str = "") -> None:
        """!
        @brief Fill the fields the user has not edited yet. The file name is used for data that is not given.
        @param date : detected document date, empty if unknown.
        @param description : detected document description, empty if unknown.
        """
        if self.file_path is not None:
            file_date, file_description = split_file_name(self.file_path)
            self.set_empty_fields(date or file_date, description or file_description)

    def set_detected_data(self, ai_data: DocumentData) -> None:
        """!
        @brief Fill detected document data into the dialog fields. The file name is used for data that has not been detected.
        @param ai_data : Detected document data.
        """
        self.set_file_name_data(ai_data.document_date, ai_data.document_name)
        if ai_data == EMPTY_DOCUMENT_DATA:
            self.lbl_ai_assist_status.setText("Keine Dokumentdaten erkannt")
            self.lbl_ai_assist_status.setStyleSheet("color: orange;")
        else:
            self.lbl_ai_assist_status.setText("Erkennung abgeschlossen")
            self.lbl_ai_assist_status.setStyleSheet("color: green;")

    def show_ai_error(self, error_text: str) -> None:
        """!
        @brief Show that the AI detection failed and use the file name instead.
        @param error_text : Error message to display.
        """
        super().show_ai_error(error_text)
        self.set_file_name_data()

    def delete_clicked(self) -> None:
        """!
        @brief Handler for the delete button. Marks the document for deletion after a confirmation and closes the dialog to release the file lock.
        """
        if self.uid is not None:
            if self.confirm_delete("Dokument", has_file=True):
                self._is_delete_pending = True
                self.close_without_question()
        else:
            log.warning("Delete file clicked without UID")

    def save_clicked(self) -> None:
        """!
        @brief Handler for the save button. Validates and writes document data, skipping the write when nothing changed.
        """
        is_valid = self.apply_input()
        if is_valid:
            if self.data is None:
                log.warning("Save file clicked without data")
            else:
                is_saved = True
                if is_json_data_changed(self.original_data, self.data):
                    is_saved = self.try_save(partial(add_document, self.ui.model.data_path, self.ui.model.is_git_add_enabled, self.data, self.uid, self.file_path))
                    status = "Dokument erfasst" if self.uid is None else "Dokument gespeichert"
                else:
                    status = "Dokument unverändert"  # unchanged document: do not create a new version
                if is_saved:
                    self.ui.set_status(status)
                    self.close_without_question()

    def apply_input(self) -> bool:
        """!
        @brief Read dialog input fields and update the document data structure.
        @return True if the data is valid and can be saved, otherwise False.
        """
        self.clear_error()
        self.pte_description.setStyleSheet("border: 1px solid palette(dark);")
        description = self.pte_description.toPlainText().strip()
        attachment: str = self.data.get(EDocumentFields.ATTACHMENT, "") if (self.data is not None) else ""
        if not self.check_dates(self.de_document_date):
            is_valid = False
        elif description:
            self.data = copy.deepcopy(DOCUMENT_TEMPLATE)
            self.data[EDocumentFields.DESCRIPTION] = description
            self.data[EDocumentFields.DOCUMENT_DATE] = self.de_document_date.date().toString(QT_DATE_FORMAT)
            self.data[EDocumentFields.COMMENT] = self.pte_comment.toPlainText().strip()
            self.data[EDocumentFields.ATTACHMENT] = attachment
            is_valid = True
        else:
            self.pte_description.setStyleSheet("border: 2px solid red;")
            self.show_error("Keine Beschreibung vorhanden.")
            is_valid = False
        return is_valid
