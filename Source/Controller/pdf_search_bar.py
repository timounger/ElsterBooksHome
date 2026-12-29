"""!
********************************************************************************
@file   pdf_search_bar.py
@brief  Search bar to find text inside a PDF view.
********************************************************************************
"""

import logging

from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QToolButton, QWidget
from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtPdf import QPdfDocument, QPdfSearchModel
from PyQt6.QtPdfWidgets import QPdfView
from PyQt6 import sip

log = logging.getLogger(__name__)

SEARCH_DELAY = 200  # in ms, wait for further input before searching


class PdfSearchBar(QWidget):
    """!
    @brief Search bar for a PDF view. The view marks all results, the current result is highlighted.
    @param pdf_view : PDF view.
    @param pdf_document : document of the PDF view.
    """
    result_selected = pyqtSignal(int, QRectF)  # page index and area of the current result in PDF points

    def __init__(self, pdf_view: QPdfView, pdf_document: QPdfDocument) -> None:
        super().__init__()
        self.pdf_view = pdf_view
        self.pdf_document = pdf_document
        self.current_index = 0
        self.result_count = 0
        self.search_model = QPdfSearchModel(self)
        self.search_model.setDocument(pdf_document)
        pdf_view.setSearchModel(self.search_model)

        self.le_search = QLineEdit()
        self.le_search.setPlaceholderText("Im PDF suchen")
        self.lbl_result = QLabel()
        self.btn_previous = QToolButton()
        self.btn_previous.setArrowType(Qt.ArrowType.UpArrow)
        self.btn_previous.setToolTip("Vorheriger Treffer (Umschalt + Enter)")
        self.btn_next = QToolButton()
        self.btn_next.setArrowType(Qt.ArrowType.DownArrow)
        self.btn_next.setToolTip("Nächster Treffer (Enter)")
        self.btn_close = QToolButton()
        self.btn_close.setText("✕")
        self.btn_close.setToolTip("Suche schließen (Esc)")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 4)
        for widget in (self.le_search, self.lbl_result, self.btn_previous, self.btn_next, self.btn_close):
            layout.addWidget(widget)

        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_DELAY)
        self.search_timer.timeout.connect(self.search)
        self.le_search.textChanged.connect(self.search_timer.start)
        self.btn_previous.clicked.connect(lambda: self.change_result(-1))
        self.btn_next.clicked.connect(lambda: self.change_result(1))
        self.btn_close.clicked.connect(self.close_search)
        self.update_result()
        self.hide()

    def keyPressEvent(self, event: QKeyEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Change the result by the enter key and close the search by the escape key.
        @param event : key event.
        """
        match event.key() if (event is not None) else None:
            case Qt.Key.Key_Return | Qt.Key.Key_Enter:
                assert event is not None
                if self.search_timer.isActive():
                    self.search()  # search immediately and show the first result
                else:
                    self.change_result(-1 if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1)
            case Qt.Key.Key_Escape:
                self.close_search()
            case _:
                super().keyPressEvent(event)

    def open_search(self, text: str) -> None:
        """!
        @brief Show the search bar and activate the input.
        @param text : text to search for, empty to keep the last input.
        """
        self.show()
        if text:
            self.le_search.setText(text)
        self.le_search.setFocus()
        self.le_search.selectAll()
        self.search()

    def close_search(self) -> None:
        """!
        @brief Hide the search bar and remove all marked results. The input is kept for the next search.
        """
        self.search_timer.stop()
        self.search_model.setSearchString("")
        self.hide()
        self.pdf_view.setFocus()

    def search(self) -> None:
        """!
        @brief Search the whole document and show the first result.
        """
        self.search_timer.stop()
        self.search_model.setSearchString(self.le_search.text().strip())
        # the model searches page by page in the background, reading the results completes the search immediately
        self.result_count = sum(len(self.search_model.resultsOnPage(page)) for page in range(self.pdf_document.pageCount()))
        self.current_index = 0
        self.update_result()

    def change_result(self, step: int) -> None:
        """!
        @brief Go to another result. The first result follows the last one.
        @param step : number of results to move, negative to go back.
        """
        if self.result_count > 0:
            self.current_index = (self.current_index + step) % self.result_count
            self.update_result()

    def update_result(self) -> None:
        """!
        @brief Show the current result and the number of results.
        """
        has_result = self.result_count > 0
        self.btn_previous.setEnabled(has_result)
        self.btn_next.setEnabled(has_result)
        if has_result:
            self.lbl_result.setText(f"{self.current_index + 1}/{self.result_count}")
            self.lbl_result.setStyleSheet("")
            self.pdf_view.setCurrentSearchResultIndex(self.current_index)
            result = self.search_model.resultAtIndex(self.current_index)
            if result.rectangles():
                self.result_selected.emit(result.page(), result.rectangles()[0])
        else:
            self.lbl_result.setText("Keine Treffer" if self.le_search.text().strip() else "")
            self.lbl_result.setStyleSheet("color: red;")

    def release(self) -> None:
        """!
        @brief Delete the search model. Has to be called after the PDF view and before the document is deleted, because both are connected to the model.
        """
        self.search_timer.stop()
        sip.delete(self.search_model)
