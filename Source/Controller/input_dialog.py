"""!
********************************************************************************
@file   input_dialog.py
@brief  Base classes and helper functions for dialogs, e.g. to edit and save an entry.
********************************************************************************
"""

import logging
from collections.abc import Callable
from typing import Any, TYPE_CHECKING

from PyQt6.QtGui import QCloseEvent, QKeySequence, QShortcut, QWheelEvent
from PyQt6.QtWidgets import QAbstractSpinBox, QCheckBox, QComboBox, QCompleter, QDateEdit, QDialog, QDoubleSpinBox, QGridLayout, QLabel, QLineEdit, QMessageBox, \
    QPlainTextEdit, QPushButton, QRadioButton, QSpinBox, QWidget
from PyQt6.QtCore import QDate, Qt

from Source.Util.app_data import read_window_state, write_window_state
from Source.Model.data_handler import EReceiptFields, find_duplicate_receipt, get_file_error_text, get_json_date, is_date_format

if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

QT_INTERNAL_PREFIX = "qt_"  # object names of widgets inside of Qt widgets, e.g. the year of a calendar


def ignore_wheel_event(event: QWheelEvent | None) -> None:
    """!
    @brief Reject a mouse wheel event so that the widget below can scroll instead.
    @param event : wheel event to reject.
    """
    if event is not None:
        event.ignore()


def disable_wheel(widget: QWidget) -> None:
    """!
    @brief Disable mouse wheel events on a widget to prevent accidental value changes.
    @param widget : widget to disable wheel events on.
    """
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.wheelEvent = ignore_wheel_event  # type: ignore[method-assign]


def set_combo_text(combo_box: QComboBox, text: str) -> None:
    """!
    @brief Set the text of an editable combo box. A text that is not in the list is shown too.
    @param combo_box : editable combo box.
    @param text : text to set.
    """
    combo_box.setCurrentIndex(combo_box.findText(text, Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchCaseSensitive))
    combo_box.setEditText(text)


def set_combo_entries(combo_box: QComboBox, entries: list[str]) -> None:
    """!
    @brief Set the entries of an editable combo box and suggest matching entries while typing. The current text is kept.
    @param combo_box : editable combo box.
    @param entries : entries of the list, empty and duplicate entries are skipped.
    """
    text = combo_box.currentText()
    combo_box.clear()
    combo_box.addItems(list(dict.fromkeys(entry for entry in entries if entry)))
    set_combo_text(combo_box, text)
    completer = combo_box.completer()
    if completer is not None:
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)


def ask_despite_warnings(parent: QWidget, warnings: list[str], action: str) -> bool:
    """!
    @brief Ask if an action shall be executed although there are warnings.
    @param parent : parent widget of the question.
    @param warnings : warnings to show, no question is asked if empty.
    @param action : name of the action, e.g. "speichern".
    @return True if the action shall be executed.
    """
    is_confirmed = True
    if warnings:
        message_box = QMessageBox(QMessageBox.Icon.Warning, f"Trotzdem {action}?", "\n\n".join(warnings), parent=parent)
        message_box.setTextFormat(Qt.TextFormat.PlainText)
        btn_continue = message_box.addButton(f"Trotzdem {action}", QMessageBox.ButtonRole.AcceptRole)
        btn_back = message_box.addButton("Zurück", QMessageBox.ButtonRole.RejectRole)
        message_box.setDefaultButton(btn_back)
        message_box.setEscapeButton(btn_back)
        message_box.exec()
        is_confirmed = message_box.clickedButton() is btn_continue
    return is_confirmed


def get_receipt_title(receipt: dict[EReceiptFields, Any]) -> str:
    """!
    @brief Get a short text to recognize a receipt.
    @param receipt : receipt data.
    @return invoice number, invoice date and trade partner. The description is used if there is no trade partner.
    """
    return (f"{receipt[EReceiptFields.INVOICE_NUMBER] or 'ohne Rechnungsnummer'} vom {receipt[EReceiptFields.INVOICE_DATE]}, "
            f"{receipt[EReceiptFields.TRADE_PARTNER] or receipt[EReceiptFields.DESCRIPTION]}")


def confirm_invoice(parent: QWidget, receipts: list[dict[EReceiptFields, Any]], invoice_number: str, gross_amount: float,
                    invoice_warnings: list[str] | None = None) -> bool:
    """!
    @brief Ask if an invoice shall be created although there are warnings, e.g. its number is already used by an income or its amount is zero.
    @param parent : parent widget of the question.
    @param receipts : existing incomes.
    @param invoice_number : number of the new invoice.
    @param gross_amount : gross amount of the new invoice.
    @param invoice_warnings : further warnings about the new invoice.
    @return True if there is nothing conspicuous or the invoice shall be created anyway.
    """
    warnings = list(invoice_warnings or [])
    if not round(gross_amount, 2):
        warnings.append("Der Rechnungsbetrag ist 0,00 €.")
    duplicate = find_duplicate_receipt(receipts, invoice_number)
    if duplicate is not None:
        warnings.append(f"Diese Rechnungsnummer gibt es schon bei den Einnahmen: {get_receipt_title(duplicate)}.")
    return ask_despite_warnings(parent, warnings, "erstellen")


class WindowSizeDialog(QDialog):
    """!
    @brief Base class for dialogs that restore the last size and position and show errors.
    """
    ui: "MainWindow"
    settings_name: str = ""  # name to store size and position of the dialog
    lbl_error: QLabel | None = None  # created with the first error

    def restore_window_size(self, settings_name: str) -> None:
        """!
        @brief Restore the last size and position of the dialog.
        @param settings_name : name to store size and position of the dialog.
        """
        self.settings_name = settings_name
        geometry, _state = read_window_state(settings_name)
        if geometry is not None:
            self.restoreGeometry(geometry)

    def store_window_size(self) -> None:
        """!
        @brief Store size and position of the dialog. Call this after the dialog has been closed.
        """
        write_window_state(self.saveGeometry(), name=self.settings_name)

    def show_error(self, text: str) -> None:
        """!
        @brief Show why an action is not possible at the bottom of the dialog and in the main window.
        @param text : error text.
        """
        if self.lbl_error is None:
            self.lbl_error = QLabel()
            self.lbl_error.setWordWrap(True)
            self.lbl_error.setTextFormat(Qt.TextFormat.PlainText)
            self.lbl_error.setStyleSheet("color: red; font-weight: bold;")
            layout = self.layout()
            assert layout is not None
            if isinstance(layout, QGridLayout):
                layout.addWidget(self.lbl_error, layout.rowCount(), 0, 1, -1)
            else:
                layout.addWidget(self.lbl_error)
        self.lbl_error.setText(text)
        self.lbl_error.show()
        self.ui.set_status(text, highlight=True)

    def clear_error(self) -> None:
        """!
        @brief Hide the last error.
        """
        if self.lbl_error is not None:
            self.lbl_error.hide()


class UnsavedChangesDialog(WindowSizeDialog):
    """!
    @brief Base class for dialogs with input fields. Asks before entered data gets lost.
    """
    saved_state: dict[str, Any] | None = None  # content of the input fields without changes by the user, None if the dialog has not been shown
    is_close_confirmed: bool = False  # True if the dialog can be closed without asking for unsaved changes
    option_fields: tuple[str, ...] = ()  # names of fields that only contain options, changing them is no loss of data

    def get_field_container(self) -> QWidget:
        """!
        @brief Get the widget that contains the input fields.
        @return widget with all input fields.
        """
        return self

    def get_field_state(self) -> dict[str, Any]:
        """!
        @brief Get the content of all input fields.
        @return content for each field name. Fields with the same name, e.g. in several invoice items, are numbered.
                Fields that only contain options are not included.
        """
        container = self.get_field_container()
        contents: list[tuple[QWidget, Any]] = []
        contents += [(text_field, text_field.toPlainText()) for text_field in container.findChildren(QPlainTextEdit)]
        contents += [(date_field, date_field.date()) for date_field in container.findChildren(QDateEdit)]
        contents += [(amount_field, amount_field.value()) for amount_field in container.findChildren(QDoubleSpinBox)]
        contents += [(number_field, number_field.value()) for number_field in container.findChildren(QSpinBox)]
        contents += [(check_box, check_box.isChecked()) for check_box in container.findChildren(QCheckBox)]
        contents += [(radio_button, radio_button.isChecked()) for radio_button in container.findChildren(QRadioButton)]
        contents += [(combo_box, combo_box.currentText()) for combo_box in container.findChildren(QComboBox)]
        contents += [(line_edit, line_edit.text()) for line_edit in container.findChildren(QLineEdit)
                     if not isinstance(line_edit.parent(), (QAbstractSpinBox, QComboBox))]  # already included
        state: dict[str, Any] = {}
        counter: dict[str, int] = {}
        for field, content in contents:
            name = field.objectName()
            if not name.startswith(QT_INTERNAL_PREFIX) and (name not in self.option_fields):
                counter[name] = counter.get(name, 0) + 1
                state[name if (counter[name] == 1) else f"{name}#{counter[name]}"] = content
        return state

    def mark_as_saved(self) -> None:
        """!
        @brief Treat the current content of the input fields as saved. Changes by the user are detected from now on.
        """
        self.saved_state = self.get_field_state()

    def update_fields(self, update: Callable[[], None]) -> None:
        """!
        @brief Update input fields automatically without treating this as a change by the user.
        @param update : function that updates the fields.
        """
        old_state = self.get_field_state()
        update()
        if self.saved_state is not None:
            self.saved_state.update({name: value for name, value in self.get_field_state().items() if value != old_state[name]})

    def has_unsaved_changes(self) -> bool:
        """!
        @brief Check if the user has changed input fields.
        @return True if there are unsaved changes.
        """
        return (self.saved_state is not None) and (self.saved_state != self.get_field_state())

    def get_changed_fields(self) -> set[str]:
        """!
        @brief Get the input fields that have been changed by the user.
        @return names of the fields, see get_field_state.
        """
        saved_state = self.saved_state or {}
        state = self.get_field_state()
        return {name for name in saved_state.keys() | state.keys() if saved_state.get(name) != state.get(name)}

    def confirm_close(self) -> bool:
        """!
        @brief Ask if the dialog shall be closed although there are unsaved changes.
        @return True if the dialog shall be closed.
        """
        message_box = QMessageBox(QMessageBox.Icon.Question, "Eingaben verwerfen?", "Die Eingaben gehen verloren, wenn das Fenster geschlossen wird.", parent=self)
        btn_discard = message_box.addButton("Verwerfen", QMessageBox.ButtonRole.DestructiveRole)
        btn_back = message_box.addButton("Zurück", QMessageBox.ButtonRole.RejectRole)
        message_box.setDefaultButton(btn_back)
        message_box.setEscapeButton(btn_back)
        message_box.exec()
        return message_box.clickedButton() is btn_discard

    def close_without_question(self) -> None:
        """!
        @brief Close the dialog without asking for unsaved changes.
        """
        self.is_close_confirmed = True
        self.close()

    def reject(self) -> None:
        """!
        @brief Close the dialog by the escape key the same way as by the close button.
        """
        self.close()

    def stop_workers(self) -> None:
        """!
        @brief Stop background workers of the dialog before it is closed. Can be implemented by the derived class.
        """

    def closeEvent(self, event: QCloseEvent | None) -> None:  # pylint: disable=invalid-name
        """!
        @brief Handle dialog close event. Asks first if there are unsaved changes.
        @param event : Close event.
        """
        is_accepted = self.is_close_confirmed or not self.has_unsaved_changes() or self.confirm_close()
        if is_accepted:
            self.stop_workers()
        if event is not None:
            event.setAccepted(is_accepted)


class InputDialog(UnsavedChangesDialog):
    """!
    @brief Base class for dialogs to edit an entry. Provides keyboard operation and offers to save changes before the dialog is closed.
           The user interface of the derived class has to provide the widgets declared here.
    """
    btn_save: QPushButton

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.date_errors: dict[QDateEdit, str] = {}  # date fields whose stored date can not be shown

    def set_stored_date(self, date_field: QDateEdit, date_text: str, name: str) -> None:
        """!
        @brief Show a stored date. A date field can not show an invalid or missing date, so it is marked until the user enters a date.
               Otherwise the default date of the field would be saved unnoticed.
        @param date_field : date field.
        @param date_text : stored date.
        @param name : name of the date for the error text.
        """
        date = QDate()
        if is_date_format(date_text):
            stored_date = get_json_date(date_text)
            date = QDate(stored_date.year, stored_date.month, stored_date.day)
        date_field.setDate(date)
        if date_field.date() != date:
            self.date_errors[date_field] = f"{name} „{date_text}“ ist ungültig, bitte das richtige Datum eintragen." if date_text else f"{name} fehlt, bitte eintragen."
            date_field.setStyleSheet("border: 2px solid red;")
            date_field.dateChanged.connect(lambda: self.clear_date_error(date_field))

    def clear_date_error(self, date_field: QDateEdit) -> None:
        """!
        @brief Remove the mark of an invalid date after the user has entered a date.
        @param date_field : date field.
        """
        if self.date_errors.pop(date_field, None) is not None:
            date_field.setStyleSheet("")
            self.clear_error()

    def check_dates(self, *date_fields: QDateEdit) -> bool:
        """!
        @brief Check if stored dates are invalid and have not been corrected yet. An error is shown in this case.
        @param date_fields : date fields to check.
        @return True if all dates can be saved.
        """
        errors = [self.date_errors[date_field] for date_field in date_fields if date_field in self.date_errors]
        if errors:
            self.show_error("\n".join(errors))
        return not errors

    def show_input_dialog(self, active_field: QWidget | None = None) -> None:
        """!
        @brief Show the dialog without a button that is triggered by the enter key.
               This prevents data from being changed or discarded by mistake.
        @param active_field : input field to activate, None to open the dialog without an active input field.
        """
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)
        self.init_input_fields()
        self.setModal(True)  # must be set before show, otherwise exec does not block the main window
        self.show()
        if active_field is None:
            self.setFocus()  # Qt activates the first input field on show
        else:
            active_field.setFocus()

    def init_input_fields(self) -> None:
        """!
        @brief Set up input fields and keyboard shortcuts after the fields have been filled. Changes by the user are detected from now on.
        """
        container = self.get_field_container()
        for text_field in container.findChildren(QPlainTextEdit):
            text_field.setTabChangesFocus(True)
        for date_field in container.findChildren(QDateEdit):
            date_field.setCalendarPopup(True)
            self.add_today_button(date_field)
        for wheel_type in (QDateEdit, QDoubleSpinBox, QSpinBox, QComboBox):
            for field in container.findChildren(wheel_type):
                if not field.objectName().startswith(QT_INTERNAL_PREFIX):
                    disable_wheel(field)
        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.Save), self)
        shortcut.activated.connect(self.btn_save.click)
        self.mark_as_saved()

    def add_today_button(self, date_field: QDateEdit) -> None:
        """!
        @brief Add a button below the calendar that selects the current date and closes the calendar.
        @param date_field : date field with calendar.
        """
        calendar = date_field.calendarWidget()
        assert calendar is not None
        calendar_layout = calendar.layout()
        assert calendar_layout is not None
        btn_today = QPushButton("Heute")
        btn_today.setAutoDefault(False)
        btn_today.clicked.connect(lambda: calendar.clicked.emit(QDate.currentDate()))  # same as a click on the day
        calendar.setMinimumHeight(calendar.sizeHint().height() + btn_today.sizeHint().height())  # the size hint only includes the days
        calendar_layout.addWidget(btn_today)

    def ask_unsaved_changes(self) -> bool | None:
        """!
        @brief Ask how to continue with unsaved changes.
        @return True to save, False to discard the changes, None to continue editing.
        """
        message_box = QMessageBox(QMessageBox.Icon.Question, "Änderungen speichern?", "Es gibt nicht gespeicherte Änderungen. Sollen sie gespeichert werden?", parent=self)
        btn_save = message_box.addButton("Speichern", QMessageBox.ButtonRole.AcceptRole)
        btn_discard = message_box.addButton("Verwerfen", QMessageBox.ButtonRole.DestructiveRole)
        btn_back = message_box.addButton("Zurück", QMessageBox.ButtonRole.RejectRole)
        message_box.setDefaultButton(btn_save)
        message_box.setEscapeButton(btn_back)
        message_box.exec()
        clicked_button = message_box.clickedButton()
        return None if (clicked_button not in (btn_save, btn_discard)) else (clicked_button is btn_save)

    def confirm_close(self) -> bool:
        """!
        @brief Offer to save the changes before the dialog is closed.
        @return True if the dialog shall be closed. False to continue editing or if the data has not been saved.
        """
        is_save = self.ask_unsaved_changes()
        if is_save:
            self.save_clicked()
            is_confirmed = self.is_close_confirmed  # not set if the data has not been saved
        else:
            is_confirmed = is_save is not None
        return is_confirmed

    def confirm_delete(self, name: str, has_file: bool) -> bool:
        """!
        @brief Ask if the entry shall be deleted.
        @param name : name of the entry type.
        @param has_file : True if an attached file is deleted too.
        @return True if the entry shall be deleted.
        """
        file_text = " mit angehängter Datei" if has_file else ""
        message_box = QMessageBox(QMessageBox.Icon.Warning, f"{name} löschen?", f"{name}{file_text} wirklich löschen?", parent=self)
        btn_delete = message_box.addButton("Löschen", QMessageBox.ButtonRole.DestructiveRole)
        btn_back = message_box.addButton("Abbrechen", QMessageBox.ButtonRole.RejectRole)
        message_box.setDefaultButton(btn_back)
        message_box.setEscapeButton(btn_back)
        message_box.exec()
        return message_box.clickedButton() is btn_delete

    def confirm_save(self, warnings: list[str]) -> bool:
        """!
        @brief Ask if the entry shall be saved although there are warnings.
        @param warnings : warnings to show, no question is asked if empty.
        @return True if the entry shall be saved.
        """
        return ask_despite_warnings(self, warnings, "speichern")

    def try_save(self, save_func: Callable[[], None]) -> bool:
        """!
        @brief Save the data and show an error if this is not possible.
        @param save_func : function to write the data.
        @return True if the data has been saved. The dialog has to stay open otherwise.
        """
        try:
            save_func()
            is_saved = True
        except OSError as e:
            log.error("Save failed: %s", e)
            self.show_error(f"Speichern fehlgeschlagen: {get_file_error_text(e)}")
            is_saved = False
        return is_saved

    def save_clicked(self) -> None:
        """!
        @brief Save the data and close the dialog if the data is valid. Has to be implemented by the derived class.
        """
        raise NotImplementedError
