"""!
********************************************************************************
@file   text_completer.py
@brief  Suggestions while typing in a multi-line text field.
********************************************************************************
"""

import logging

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QKeyEvent, QTextCursor
from PyQt6.QtWidgets import QAbstractItemView, QCompleter, QPlainTextEdit

log = logging.getLogger(__name__)


class TextCompleter(QCompleter):
    """!
    @brief Suggests entries for the whole content of a multi-line text field. Qt only supports this for single-line fields.
    @param text_field : text field to show suggestions for.
    @param entries : entries to suggest.
    """
    entry_popup: QAbstractItemView | None = None  # Qt already calls the event filter before the popup is available

    def __init__(self, text_field: QPlainTextEdit, entries: list[str]) -> None:
        super().__init__(entries, text_field)
        self.text_field = text_field
        self.setWidget(text_field)
        self.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setFilterMode(Qt.MatchFlag.MatchContains)
        self.activated.connect(self.insert_entry)
        text_field.textChanged.connect(self.show_entries)
        popup = self.popup()
        assert popup is not None
        popup.installEventFilter(self)  # called before the filter of Qt, which would insert a line break by the enter key
        self.entry_popup = popup

    def show_entries(self) -> None:
        """!
        @brief Show the entries that contain the entered text. Nothing is shown if the text has not been typed by the user.
        """
        text = " ".join(self.text_field.toPlainText().split())
        is_shown = False
        if text and self.text_field.hasFocus():
            self.setCompletionPrefix(text)
            is_shown = (self.completionCount() > 1) or ((self.completionCount() == 1) and (self.currentCompletion() != text))
        if is_shown:
            area = self.text_field.cursorRect()
            area.setLeft(0)
            area.setWidth(self.text_field.width())
            self.complete(area)
        elif self.entry_popup is not None:
            self.entry_popup.hide()

    def insert_entry(self, entry: str) -> None:
        """!
        @brief Replace the content of the text field by the selected entry. The old content can be restored by undo.
        @param entry : selected entry.
        """
        cursor = self.text_field.textCursor()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(entry)
        if self.entry_popup is not None:
            self.entry_popup.hide()

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:  # pylint: disable=invalid-name
        """!
        @brief Use the selected entry by the enter and tab key.
        @param watched : object that receives the event.
        @param event : event to filter.
        @return True if the event has been handled.
        """
        is_handled = False
        if (self.entry_popup is not None) and (watched is self.entry_popup) and isinstance(event, QKeyEvent) and (event.type() == QEvent.Type.KeyPress):
            index = self.entry_popup.currentIndex()
            if index.isValid() and (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab)):
                self.insert_entry(str(index.data()))
                is_handled = True
        return is_handled or super().eventFilter(watched, event)
