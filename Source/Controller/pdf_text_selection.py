"""!
********************************************************************************
@file   pdf_text_selection.py
@brief  Select and copy text inside a PDF view.
********************************************************************************
"""

import logging

from PyQt6.QtGui import QColor, QPainter, QPaintEvent
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtCore import QPointF, QRectF, QSizeF, Qt
from PyQt6.QtPdf import QPdfDocument, QPdfSelection
from PyQt6.QtPdfWidgets import QPdfView

log = logging.getLogger(__name__)

SELECTION_COLOR = QColor(0, 120, 215, 80)
POINTS_PER_INCH = 72


class PdfTextSelection(QWidget):
    """!
    @brief Transparent layer above the pages of a PDF view that marks the selected text. A selection is limited to one page.
           QPdfView has no text selection and does not provide the page positions, they are calculated here the same way.
    @param pdf_view : PDF view with all pages below each other.
    @param pdf_document : document of the PDF view.
    """

    def __init__(self, pdf_view: QPdfView, pdf_document: QPdfDocument) -> None:
        super().__init__(pdf_view.viewport())
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.pdf_view = pdf_view
        self.pdf_document = pdf_document
        self.text_areas: dict[int, list[QRectF]] = {}  # areas with text per page, read on demand
        self.selection: QPdfSelection | None = None
        self.page = 0  # page of the selection
        self.start_index = 0  # character index at which the selection has been started

    def paintEvent(self, _event: QPaintEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Mark the selected text.
        @param _event : paint event.
        """
        if self.selection is not None:
            page_rect, zoom = self.get_page_layout()[self.page]
            painter = QPainter(self)
            painter.translate(page_rect.topLeft())
            painter.scale(zoom, zoom)
            for polygon in self.selection.bounds():
                painter.fillRect(polygon.boundingRect(), SELECTION_COLOR)
            painter.end()

    def get_page_layout(self) -> list[tuple[QRectF, float]]:
        """!
        @brief Calculate the position of all pages in the view.
        @return area in the view and pixels per PDF point for each page.
        """
        viewport = self.pdf_view.viewport()
        horizontal_bar = self.pdf_view.horizontalScrollBar()
        vertical_bar = self.pdf_view.verticalScrollBar()
        assert (viewport is not None) and (horizontal_bar is not None) and (vertical_bar is not None)
        margins = self.pdf_view.documentMargins()
        resolution = self.pdf_view.logicalDpiX() / POINTS_PER_INCH
        sizes = []
        for page in range(self.pdf_document.pageCount()):
            size = self.pdf_document.pagePointSize(page) * resolution
            if self.pdf_view.zoomMode() == QPdfView.ZoomMode.FitToWidth:
                size = QSizeF(size.toSize())
                size = QSizeF((size * ((viewport.width() - margins.left() - margins.right()) / size.width())).toSize())
            else:
                size = QSizeF((size * self.pdf_view.zoomFactor()).toSize())
            sizes.append(size)
        total_width = max([size.width() + margins.left() + margins.right() for size in sizes] + [viewport.width()])
        layout = []
        y = margins.top() - vertical_bar.value()
        for page, size in enumerate(sizes):
            x = (total_width - size.width()) // 2 - horizontal_bar.value()
            layout.append((QRectF(QPointF(x, y), size), size.width() / self.pdf_document.pagePointSize(page).width()))
            y += int(size.height()) + self.pdf_view.pageSpacing()
        return layout

    def get_text_areas(self, page: int) -> list[QRectF]:
        """!
        @brief Get the areas of a page that contain text.
        @param page : page index.
        @return text areas in PDF points, empty for scanned pages without text.
        """
        if page not in self.text_areas:
            self.text_areas[page] = [polygon.boundingRect() for polygon in self.pdf_document.getAllText(page).bounds()]
        return self.text_areas[page]

    def is_text_at(self, position: QPointF) -> bool:
        """!
        @brief Check if there is text at the position.
        @param position : position in the view.
        @return True if there is text, otherwise False.
        """
        for page, (page_rect, zoom) in enumerate(self.get_page_layout()):
            if page_rect.contains(position):
                point = (position - page_rect.topLeft()) / zoom
                return any(area.contains(point) for area in self.get_text_areas(page))
        return False

    def get_text_index(self, page: int, position: QPointF) -> int:
        """!
        @brief Get the character index next to the position. Positions outside of the text use the nearest text.
        @param page : page index, the page must contain text.
        @param position : position in the view.
        @return index of the character in front of which the text cursor would be.
        """
        page_rect, zoom = self.get_page_layout()[page]
        point = (position - page_rect.topLeft()) / zoom
        areas = self.get_text_areas(page)
        area = min(areas, key=lambda rect: (max(rect.top() - point.y(), point.y() - rect.bottom(), 0), max(rect.left() - point.x(), point.x() - rect.right(), 0)))
        point = QPointF(max(area.left() + 0.5, min(area.right() - 0.5, point.x())), area.center().y())
        # the document only provides the character at a position as start or end of a selection
        first_point = QPointF(areas[0].left() + 0.5, areas[0].center().y())
        last_point = QPointF(areas[-1].right() - 0.5, areas[-1].center().y())
        index = 0
        selection = self.pdf_document.getSelection(page, first_point, point)
        if selection.isValid():
            index = selection.endIndex()
        else:
            selection = self.pdf_document.getSelection(page, point, last_point)
            if selection.isValid():
                index = selection.startIndex()
        bounds = self.pdf_document.getSelectionAtIndex(page, index, 1).bounds()
        if bounds and (point.x() > bounds[0].boundingRect().center().x()):
            index += 1
        return index

    def start(self, position: QPointF) -> bool:
        """!
        @brief Start a new selection. It may start beside the text, the nearest text is used then.
        @param position : position in the view.
        @return True if a selection has been started, False outside of the pages or if the page has no text.
        """
        self.clear()
        for page, (page_rect, _) in enumerate(self.get_page_layout()):
            if page_rect.contains(position) and self.get_text_areas(page):
                self.page = page
                self.start_index = self.get_text_index(page, position)
                return True
        return False

    def extend(self, position: QPointF) -> None:
        """!
        @brief Extend the started selection to the position.
        @param position : position in the view.
        """
        index = self.get_text_index(self.page, position)
        selection = self.pdf_document.getSelectionAtIndex(self.page, min(self.start_index, index), abs(index - self.start_index))
        self.selection = selection if selection.isValid() else None
        self.update()

    def select_page(self, page: int) -> None:
        """!
        @brief Select the whole text of a page.
        @param page : page index.
        """
        selection = self.pdf_document.getAllText(page)
        self.page = page
        self.selection = selection if selection.isValid() else None
        self.update()

    def get_text(self) -> str:
        """!
        @brief Get the selected text.
        @return selected text without surrounding spaces and line breaks, empty without selection.
        """
        return self.selection.text().replace("\r\n", "\n").strip() if (self.selection is not None) else ""

    def clear(self) -> None:
        """!
        @brief Remove the selection.
        """
        self.selection = None
        self.update()

    def copy(self) -> None:
        """!
        @brief Copy the selected text to the clipboard. The clipboard remains unchanged without selection.
        """
        clipboard = QApplication.clipboard()
        text = self.get_text()
        if text and (clipboard is not None):
            clipboard.setText(text)
