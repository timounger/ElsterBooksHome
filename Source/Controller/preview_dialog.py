"""!
********************************************************************************
@file   preview_dialog.py
@brief  Base class for dialogs with PDF preview and AI detection.
********************************************************************************
"""

import logging
from typing import Any, TYPE_CHECKING

from PyQt6.QtGui import QContextMenuEvent, QCursor, QIcon, QKeyEvent, QKeySequence, QMouseEvent, QShortcut, QTextCursor, QWheelEvent
from PyQt6.QtWidgets import QAbstractScrollArea, QAbstractSlider, QApplication, QDateEdit, QDoubleSpinBox, QGroupBox, QLabel, QLineEdit, \
    QMenu, QPlainTextEdit, QSplitter, QToolButton, QVBoxLayout, QWidget
from PyQt6.QtCore import QDate, QEvent, QObject, QPointF, QRectF, Qt, QTimer
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtPdfWidgets import QPdfView
from PyQt6 import sip

from Source.Util.app_data import ICON_ARROW_LEFT_LIGHT, ICON_ARROW_LEFT_DARK, ICON_ARROW_RIGHT_LIGHT, ICON_ARROW_RIGHT_DARK, \
    read_window_state, write_window_state
from Source.Controller.input_dialog import InputDialog
from Source.Controller.pdf_search_bar import PdfSearchBar
from Source.Controller.pdf_text_selection import PdfTextSelection, POINTS_PER_INCH
from Source.Model.data_handler import QT_DATE_FORMAT, PDF_TYPE, get_pdf_error, open_file, parse_amount, parse_date
from Source.Model.ai_data import AIData, InvoiceData
from Source.Worker.base_ai import BaseAIWorker
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

ZOOM_STEP = 1.2  # zoom change per mouse wheel step
ZOOM_MIN = 0.25
ZOOM_MAX = 4.0  # limits the memory for rendered pages
WHEEL_STEP = 120  # angle delta of one mouse wheel step
SCROLL_INTERVAL = 30  # in ms, scrolling while text is selected at the edge of the view
SCROLL_MARGIN = 15  # in pixel, distance to the edge of the view at which scrolling starts
SCROLL_MAX = 30  # in pixel per interval


class PreviewDialog(InputDialog):
    """!
    @brief Base class for dialogs that show a PDF preview and fill their fields by AI detection.
           The user interface of the derived class has to provide the widgets declared here.
    """
    ui: "MainWindow"
    groupBox: QGroupBox  # contains all input fields
    widget_right: QWidget  # contains preview and buttons
    splitter: QSplitter
    btn_left: QToolButton
    btn_right: QToolButton
    lbl_page_number: QLabel
    lbl_ai_assist_status: QLabel
    pte_comment: QPlainTextEdit
    pdf_document: QPdfDocument
    pdf_view: QPdfView
    text_selection: PdfTextSelection
    search_bar: PdfSearchBar
    drag_position: QPointF | None = None  # last mouse position while the PDF is moved
    select_position: QPointF | None = None  # last mouse position while text is selected with pressed left button
    is_selecting: bool = False  # True as soon as the mouse is moved to select text
    scroll_timer: QTimer
    ai_worker: BaseAIWorker | None = None  # worker of the detection started by this dialog

    def init_pdf_view(self, container: QWidget) -> None:
        """!
        @brief Create the PDF view inside the container widget.
        @param container : widget to fill with the PDF view.
        """
        self.pdf_document = QPdfDocument(self)
        self.pdf_view = QPdfView(self)
        self.pdf_view.setDocument(self.pdf_document)
        self.pdf_view.setPageMode(QPdfView.PageMode.MultiPage)  # all pages below each other
        navigator = self.pdf_view.pageNavigator()
        assert navigator is not None
        navigator.currentPageChanged.connect(self.show_page_number)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)  # no border
        self.search_bar = PdfSearchBar(self.pdf_view, self.pdf_document)
        self.search_bar.result_selected.connect(self.show_area)
        layout.addWidget(self.search_bar)
        layout.addWidget(self.pdf_view)
        viewport = self.pdf_view.viewport()
        assert viewport is not None
        self.text_selection = PdfTextSelection(self.pdf_view, self.pdf_document)
        viewport.installEventFilter(self)  # zoom by mouse wheel, move and select text by mouse
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setInterval(SCROLL_INTERVAL)
        self.scroll_timer.timeout.connect(self.scroll_selection)
        for key, view_callback in ((QKeySequence.StandardKey.Copy, self.text_selection.copy),
                                   (QKeySequence.StandardKey.SelectAll, lambda: self.text_selection.select_page(navigator.currentPage()))):
            shortcut = QShortcut(QKeySequence(key), self.pdf_view)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)  # input fields keep their own functions
            shortcut.activated.connect(view_callback)
        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self)
        shortcut.activated.connect(self.open_search)
        for keys, change in (("Ctrl++", ZOOM_STEP), ("Ctrl+-", 1 / ZOOM_STEP), ("Ctrl+0", None)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(lambda c=change: self.zoom_preview(c, QPointF(viewport.rect().center())))

    def init_splitter(self, sizes: list[int], settings_name: str) -> None:
        """!
        @brief Separate input fields and preview by a movable splitter and restore the last size and position of the dialog.
        @param sizes : default split ratio.
        @param settings_name : name to store size and position of the dialog.
        """
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.addWidget(self.groupBox)
        self.splitter.addWidget(self.widget_right)
        layout = self.layout()
        assert layout is not None
        layout.addWidget(self.splitter)
        self.splitter.setSizes(sizes)
        self.restore_window_size(settings_name)

    def show_input_dialog(self, active_field: QWidget | None = None) -> None:
        """!
        @brief Show the dialog and restore the last split ratio.
        @param active_field : input field to activate, None to open the dialog without an active input field.
        """
        super().show_input_dialog(active_field)
        _geometry, state = read_window_state(self.settings_name)
        if state is not None:
            self.splitter.restoreState(state)  # only after show, Qt distributes the width again on show

    def get_field_container(self) -> QWidget:
        """!
        @brief Get the widget that contains the input fields. The search and the XML view are not part of it.
        @return widget with all input fields.
        """
        return self.groupBox

    def init_input_fields(self) -> None:
        """!
        @brief Set up input fields and keyboard shortcuts, including the page keys for the preview.
        """
        super().init_input_fields()
        for page_button in (self.btn_left, self.btn_right):
            page_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # skip by tab key, the page keys have the same function
        for key, action in ((Qt.Key.Key_PageUp, QAbstractSlider.SliderAction.SliderPageStepSub), (Qt.Key.Key_PageDown, QAbstractSlider.SliderAction.SliderPageStepAdd)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(lambda a=action: self.scroll_page(a))

    def stop_workers(self) -> None:
        """!
        @brief Stop a running AI detection before the dialog is closed.
        """
        self.stop_ai_detection()

    def get_visible_view(self) -> QAbstractScrollArea:
        """!
        @brief Get the view that is scrolled by the page keys.
        @return visible view.
        """
        return self.pdf_view

    def scroll_page(self, action: QAbstractSlider.SliderAction) -> None:
        """!
        @brief Scroll the visible view by one screen page, regardless of the active input field.
        @param action : scroll action.
        """
        scroll_bar = self.get_visible_view().verticalScrollBar()
        assert scroll_bar is not None
        scroll_bar.triggerAction(action)

    def load_preview(self, preview_file: str) -> None:
        """!
        @brief Load the PDF with auto zoom and show an error if it is not readable. A double click opens the file in the default system viewer.
        @param preview_file : file to show.
        """
        if preview_file.lower().endswith(PDF_TYPE):
            pdf_error = get_pdf_error(preview_file)
            if pdf_error:
                self.show_error(pdf_error)
        self.pdf_document.load(preview_file)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.pdf_view.mouseDoubleClickEvent = lambda event: self.preview_clicked(preview_file)  # type: ignore[method-assign]

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:  # pylint: disable=invalid-name
        """!
        @brief Handle the PDF view: zoom by mouse wheel with pressed control key, horizontal scrolling with pressed shift key, mouse actions, context menu and size changes.
        @param watched : object that receives the event.
        @param event : event to filter.
        @return True if the event has been handled, otherwise False.
        """
        is_handled = False
        if watched is self.pdf_view.viewport():
            if isinstance(event, QWheelEvent):
                if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                    self.zoom_preview(ZOOM_STEP ** (event.angleDelta().y() / WHEEL_STEP), event.position())
                    is_handled = True
                elif event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    scroll_bar = self.pdf_view.horizontalScrollBar()
                    assert scroll_bar is not None
                    self.move_preview(QPointF(event.angleDelta().y() / WHEEL_STEP * QApplication.wheelScrollLines() * scroll_bar.singleStep(), 0))
                    is_handled = True
            elif isinstance(event, QMouseEvent):
                is_handled = self.handle_mouse(event)
            elif isinstance(event, QContextMenuEvent):
                self.show_text_menu(event)
                is_handled = True
            elif (event is not None) and (event.type() == QEvent.Type.Resize):
                self.text_selection.setGeometry(self.pdf_view.viewport().rect())  # type: ignore[union-attr]
        return is_handled or super().eventFilter(watched, event)

    def open_search(self) -> None:
        """!
        @brief Open the search bar if a PDF is shown. Selected text of a single line is used as search text.
        """
        if self.pdf_view.isVisible() and (self.pdf_document.pageCount() > 0):
            text = self.text_selection.get_text()
            self.search_bar.open_search("" if ("\n" in text) else text)

    def show_area(self, page: int, area: QRectF) -> None:
        """!
        @brief Scroll to an area of the PDF if it is not completely visible.
        @param page : page index.
        @param area : area in PDF points.
        """
        viewport = self.pdf_view.viewport()
        assert viewport is not None
        page_rect, zoom = self.text_selection.get_page_layout()[page]
        view_area = QRectF(page_rect.topLeft() + area.topLeft() * zoom, area.size() * zoom)
        view_rect = QRectF(viewport.rect())
        if not view_rect.contains(view_area):
            self.move_preview(view_rect.center() - view_area.center())

    def show_text_menu(self, event: QContextMenuEvent) -> None:
        """!
        @brief Show the context menu to copy the selected text or to use it for an input field.
        @param event : context menu event of the PDF view.
        """
        text = self.text_selection.get_text()
        if text:
            menu = QMenu(self)
            menu.addAction("Kopieren", self.text_selection.copy)
            menu.addSeparator()
            for name, field in self.get_text_fields():
                action = menu.addAction(f"Als {name} übernehmen", lambda f=field: self.set_field_text(f, text))
                assert action is not None
                action.setEnabled(self.is_field_text(field, text))
            menu.exec(event.globalPos())

    def get_text_fields(self) -> list[tuple[str, QWidget]]:
        """!
        @brief Get the input fields that can be filled with selected text. Has to be implemented by the derived class.
        @return name and input field.
        """
        raise NotImplementedError

    def is_field_text(self, field: QWidget, text: str) -> bool:
        """!
        @brief Check if the text can be used for the input field.
        @param field : input field.
        @param text : selected text.
        @return True if a date field gets a date and an amount field an allowed amount. Other fields accept every text.
        """
        is_valid = True
        if isinstance(field, QDateEdit):
            is_valid = bool(parse_date(text))
        elif isinstance(field, QDoubleSpinBox):
            amount = parse_amount(text)
            is_valid = (amount is not None) and (field.minimum() <= amount <= field.maximum())
        return is_valid

    def set_field_text(self, field: QWidget, text: str) -> None:
        """!
        @brief Replace the content of the input field by the text. A comment is extended instead. Text fields can be restored by undo.
        @param field : input field.
        @param text : selected text.
        """
        if isinstance(field, QDateEdit):
            field.setDate(QDate.fromString(parse_date(text), QT_DATE_FORMAT))
        elif isinstance(field, QDoubleSpinBox):
            field.setValue(parse_amount(text) or 0.0)
        elif isinstance(field, QLineEdit):
            field.selectAll()
            field.insert(" ".join(text.split()))
        elif field is self.pte_comment:
            self.pte_comment.moveCursor(QTextCursor.MoveOperation.End)
            self.pte_comment.insertPlainText(f"\n{text}" if self.pte_comment.toPlainText() else text)
        elif isinstance(field, QPlainTextEdit):
            field.selectAll()
            field.insertPlainText(" ".join(text.split()))

    def handle_mouse(self, event: QMouseEvent) -> bool:
        """!
        @brief Select text with the left mouse button. Move the PDF with pressed mouse wheel or with the left mouse button and pressed control key.
               A click without movement is left to the PDF view.
        @param event : mouse event of the PDF view.
        @return True if the event has been handled, otherwise False.
        """
        is_handled = False
        position = event.position()
        is_move_key = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        match event.type(), event.button():
            case QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton if is_move_key:
                self.drag_position = position
                is_handled = True
            case QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton:
                self.select_position = position if self.text_selection.start(position) else None
            case QEvent.Type.MouseButtonPress, Qt.MouseButton.MiddleButton:
                self.drag_position = position
                is_handled = True
            case QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton:
                is_handled = self.is_selecting or (self.drag_position is not None)  # do not open a link at the end of a movement
                self.drag_position = None
                self.select_position = None
                self.is_selecting = False
                self.scroll_timer.stop()
            case QEvent.Type.MouseButtonRelease, Qt.MouseButton.MiddleButton:
                self.drag_position = None
                is_handled = True
            case QEvent.Type.MouseMove, _:
                if self.drag_position is not None:
                    self.move_preview(position - self.drag_position)
                    self.drag_position = position
                    is_handled = True
                elif self.select_position is not None:
                    if self.is_selecting or ((position - self.select_position).manhattanLength() >= QApplication.startDragDistance()):
                        if not self.is_selecting:
                            self.is_selecting = True
                            self.scroll_timer.start()
                        self.select_position = position
                        self.text_selection.extend(position)
                    is_handled = True
        self.update_preview_cursor(position, is_move_key)
        return is_handled

    def scroll_selection(self) -> None:
        """!
        @brief Scroll the page while text is selected and the mouse is at the edge or outside of the view.
        """
        viewport = self.pdf_view.viewport()
        assert viewport is not None
        if self.select_position is not None:
            page_rect, _ = self.text_selection.get_page_layout()[self.text_selection.page]
            offsets = []
            for position, size, page_start, page_end in ((self.select_position.x(), viewport.width(), page_rect.left(), page_rect.right()),
                                                         (self.select_position.y(), viewport.height(), page_rect.top(), page_rect.bottom())):
                offset = 0.0
                if (position < SCROLL_MARGIN) and (page_start < 0):
                    offset = min(SCROLL_MARGIN - position, SCROLL_MAX)
                elif (position > size - SCROLL_MARGIN) and (page_end > size):
                    offset = max(size - SCROLL_MARGIN - position, -SCROLL_MAX)
                offsets.append(offset)
            if any(offsets):
                self.move_preview(QPointF(*offsets))
                self.text_selection.extend(self.select_position)

    def move_preview(self, distance: QPointF) -> None:
        """!
        @brief Move the visible part of the PDF.
        @param distance : distance to move the content.
        """
        for scroll_bar, offset in ((self.pdf_view.horizontalScrollBar(), distance.x()), (self.pdf_view.verticalScrollBar(), distance.y())):
            assert scroll_bar is not None
            scroll_bar.setValue(scroll_bar.value() - round(offset))

    def keyPressEvent(self, event: QKeyEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Show that the PDF can be moved as soon as the control key is pressed. The escape key closes an open search first.
        @param event : key event.
        """
        self.update_move_key(event, True)
        if (event is not None) and (event.key() == Qt.Key.Key_Escape) and self.search_bar.isVisible():
            self.search_bar.close_search()  # close the dialog only if the search is not active
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Show the normal mouse cursor again as soon as the control key is released.
        @param event : key event.
        """
        self.update_move_key(event, False)
        super().keyReleaseEvent(event)

    def update_move_key(self, event: QKeyEvent | None, is_pressed: bool) -> None:
        """!
        @brief Update the mouse cursor of the PDF view if the event belongs to the control key.
        @param event : key event.
        @param is_pressed : True if the key is pressed, False if it is released.
        """
        viewport = self.pdf_view.viewport()
        if (event is not None) and (event.key() == Qt.Key.Key_Control) and (viewport is not None):
            self.update_preview_cursor(QPointF(viewport.mapFromGlobal(QCursor.pos())), is_pressed)

    def update_preview_cursor(self, position: QPointF, is_move_key: bool) -> None:
        """!
        @brief Show a text cursor above text and a hand while the PDF is or can be moved. The cursor for links is kept.
        @param position : mouse position in the view.
        @param is_move_key : True if the control key is pressed to move the PDF.
        """
        viewport = self.pdf_view.viewport()
        assert viewport is not None
        if self.drag_position is not None:
            cursor = Qt.CursorShape.ClosedHandCursor
        elif self.is_selecting:
            cursor = Qt.CursorShape.IBeamCursor
        elif is_move_key:
            cursor = Qt.CursorShape.OpenHandCursor
        elif self.pdf_view.cursor().shape() == Qt.CursorShape.PointingHandCursor:
            cursor = Qt.CursorShape.PointingHandCursor
        elif self.text_selection.is_text_at(position):
            cursor = Qt.CursorShape.IBeamCursor
        else:
            cursor = Qt.CursorShape.ArrowCursor
        viewport.setCursor(cursor)

    def get_fit_zoom(self) -> float:
        """!
        @brief Get the zoom factor at which the current page fills the width of the view.
        @return zoom factor, 0 if no page is loaded.
        """
        viewport = self.pdf_view.viewport()
        navigator = self.pdf_view.pageNavigator()
        assert (viewport is not None) and (navigator is not None)
        margins = self.pdf_view.documentMargins()
        page_width = self.pdf_document.pagePointSize(navigator.currentPage()).width() * self.pdf_view.logicalDpiX() / POINTS_PER_INCH
        return (viewport.width() - margins.left() - margins.right()) / page_width if (page_width > 0) else 0.0

    def zoom_preview(self, change: float | None, position: QPointF) -> None:
        """!
        @brief Zoom the PDF and keep the content at the position in place.
               The view snaps to the page width if this zoom factor is reached or passed.
        @param change : factor to change the zoom, None to fill the width of the view.
        @param position : position in the view, e.g. of the mouse cursor.
        """
        fit_zoom = self.get_fit_zoom()
        if fit_zoom > 0:
            is_fit = self.pdf_view.zoomMode() == QPdfView.ZoomMode.FitToWidth
            old_zoom = fit_zoom if is_fit else self.pdf_view.zoomFactor()
            new_zoom = fit_zoom if (change is None) else max(ZOOM_MIN, min(ZOOM_MAX, old_zoom * change))
            is_new_fit = (change is None) or (not is_fit and (min(old_zoom, new_zoom) <= fit_zoom <= max(old_zoom, new_zoom)))
            if is_new_fit:
                new_zoom = fit_zoom
            scroll_bars = ((self.pdf_view.horizontalScrollBar(), position.x()), (self.pdf_view.verticalScrollBar(), position.y()))
            targets = [(scroll_bar, (scroll_bar.value() + offset) * new_zoom / old_zoom - offset) for scroll_bar, offset in scroll_bars if scroll_bar is not None]
            if is_new_fit:
                self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            else:
                self.pdf_view.setZoomFactor(new_zoom)
                self.pdf_view.setZoomMode(QPdfView.ZoomMode.Custom)
            for scroll_bar, value in targets:
                scroll_bar.setValue(round(value))

    def init_page_navigation(self, is_pdf: bool) -> None:
        """!
        @brief Show the page navigation for a PDF with several pages, otherwise hide it.
        @param is_pdf : True if a PDF is loaded.
        """
        if is_pdf and (self.pdf_document.pageCount() > 1):
            self.update_pdf_page()
            self.btn_left.clicked.connect(lambda: self.update_pdf_page(-1))
            self.btn_right.clicked.connect(lambda: self.update_pdf_page(1))
        else:
            self.hide_page_navigation()

    def hide_page_navigation(self) -> None:
        """!
        @brief Hide the arrow buttons and the page number.
        """
        self.btn_left.hide()
        self.btn_right.hide()
        self.lbl_page_number.hide()

    def release_preview(self) -> None:
        """!
        @brief Stop a running AI detection, release the Windows file handle on the PDF and store the size of the dialog.
               Call this after the dialog has been closed.
        """
        write_window_state(self.saveGeometry(), self.splitter.saveState(), self.settings_name)
        self.stop_ai_detection()
        self.scroll_timer.stop()
        viewport = self.pdf_view.viewport()
        assert viewport is not None
        viewport.removeEventFilter(self)
        sip.delete(self.pdf_view)  # Qt reports invalid connections if the document is removed from an existing view
        self.search_bar.release()
        self.pdf_document.close()
        sip.delete(self.pdf_document)

    def update_pdf_page(self, step: int = 0) -> None:
        """!
        @brief Show the page navigation and scroll to the previous or next PDF page.
        @param step : -1 = previous page, 1 = next page, 0 = only show navigation.
        """
        if self.pdf_document.pageCount() > 1:
            navigator = self.pdf_view.pageNavigator()
            assert navigator is not None
            if step == 0:
                is_light_theme = self.ui.model.theme_manager.is_light_theme()
                self.btn_left.setIcon(QIcon(ICON_ARROW_LEFT_LIGHT if is_light_theme else ICON_ARROW_LEFT_DARK))
                self.btn_right.setIcon(QIcon(ICON_ARROW_RIGHT_LIGHT if is_light_theme else ICON_ARROW_RIGHT_DARK))
                self.btn_left.show()
                self.btn_right.show()
                self.lbl_page_number.show()
            else:
                navigator.jump(navigator.currentPage() + step, QPointF(0, 0))
            self.show_page_number(navigator.currentPage())

    def show_page_number(self, page: int) -> None:
        """!
        @brief Update page number and arrow buttons. Is also called if another page is reached by scrolling.
        @param page : index of the current page, starting at 0.
        """
        total_pages = self.pdf_document.pageCount()
        self.lbl_page_number.setText(f"{page + 1}/{total_pages}")
        self.btn_left.setEnabled(page > 0)
        self.btn_right.setEnabled(page < total_pages - 1)

    def preview_clicked(self, attachment_file: str) -> None:
        """!
        @brief Open the selected attachment in the default system viewer.
        @param attachment_file : Path to the attachment file.
        """
        error_text = open_file(attachment_file)
        if error_text:
            self.show_error(error_text)

    def start_ai_detection(self, pdf_file: str, data_type: type[AIData] = InvoiceData) -> bool:
        """!
        @brief Start AI-based detection of the data from a PDF file in the background. An AI that is not available is reported by ai_error_received.
        @param pdf_file : PDF file to detect.
        @param data_type : data model to extract.
        @return True if AI detection started successfully, False otherwise.
        """
        is_ai_started = False
        if pdf_file.lower().endswith(PDF_TYPE.lower()) and not get_pdf_error(pdf_file):
            self.stop_ai_detection()  # a previous detection must not write its result into the dialog anymore
            ai_worker = self.ui.model.get_ai_worker()
            if ai_worker is None:
                log.debug("AI detection is deactivated")
            else:
                self.lbl_ai_assist_status.setText("Erkennung läuft…")
                self.lbl_ai_assist_status.setStyleSheet("color: orange;")
                ai_worker.finish_signal.connect(self.ai_data_received)
                ai_worker.error_signal.connect(self.ai_error_received)
                self.ai_worker = ai_worker
                ai_worker.start_detection(pdf_file, data_type)
                is_ai_started = True
        return is_ai_started

    def stop_ai_detection(self) -> None:
        """!
        @brief Ignore the result of the AI detection started by this dialog and disconnect its signals.
        """
        if self.ai_worker is not None:
            self.ai_worker.cancel_detection()
            self.ai_worker.finish_signal.disconnect(self.ai_data_received)
            self.ai_worker.error_signal.disconnect(self.ai_error_received)
            self.ai_worker = None

    def ai_data_received(self, ai_data: Any) -> None:
        """!
        @brief Handle the answer of the AI.
        @param ai_data : Detected data.
        """
        self.update_fields(lambda: self.set_detected_data(ai_data))

    def ai_error_received(self, error_text: str) -> None:
        """!
        @brief Handle a failed AI detection.
        @param error_text : Error message to display.
        """
        self.update_fields(lambda: self.show_ai_error(error_text))

    def show_ai_error(self, error_text: str) -> None:
        """!
        @brief Show that the AI detection failed. The dialog fields remain unchanged.
        @param error_text : Error message to display.
        """
        self.lbl_ai_assist_status.setText(error_text)
        self.lbl_ai_assist_status.setStyleSheet("color: red;")

    def set_detected_data(self, ai_data: Any) -> None:
        """!
        @brief Fill detected data into the dialog fields. Has to be implemented by the derived class.
        @param ai_data : Detected data.
        """
        raise NotImplementedError
