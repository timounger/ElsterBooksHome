"""!
********************************************************************************
@file   table_filter.py
@brief  Table filter controller: Manages tabular data display, filtering, and context menus
********************************************************************************
"""

import os
import logging
from typing import NamedTuple, TYPE_CHECKING, Any
from collections.abc import Callable
from enum import Enum

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt, QDate, QPoint, QObject, QEvent, QModelIndex, QSortFilterProxyModel, QTimer
from PyQt6.QtWidgets import QHeaderView, QAbstractItemView, QTabWidget, QMenu, QLabel
from PyQt6.QtGui import QIcon, QMouseEvent, QShortcut, QKeySequence, QAction, QStandardItemModel, QStandardItem

from Source.Util.app_data import ICON_ATTACH_LIGHT, ICON_ATTACH_DARK, ICON_PDF_LIGHT, ICON_PDF_DARK, ICON_XML_LIGHT, ICON_XML_DARK, \
    ICON_DELETE_LIGHT, ICON_DELETE_DARK, IMG_DROP_FILE, write_table_column, read_table_column, ICON_CONFIG_LIGHT, ICON_CONFIG_DARK, \
    open_explorer, ICON_OPEN_FOLDER_LIGHT, ICON_OPEN_FOLDER_DARK, ICON_INVOICE_LIGHT, ICON_INVOICE_DARK
from Source.Model.data_handler import QT_DATE_FORMAT, PDF_TYPE, XML_TYPE, INVOICE_FILE_EXTENSIONS, get_delete_status
from Source.Views.tabs.tab_table_filter_ui import Ui_TableFilter
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

ATTACH = "Anhang"
DESCRIPTION = "Beschreibung"
DATE = "Datum"
INVOICE_NUMBER = "Re-Nr."
PAYMENT_DATE = "Zahlungsdatum"
DELIVERY_PERIOD = "Lieferzeitraum"
CATEGORY = "Kategorie"
RECEIPT_COLUMN_NAMES = ["Status", PAYMENT_DATE, DATE, INVOICE_NUMBER, DELIVERY_PERIOD, CATEGORY, ATTACH, "Handelspartner", DESCRIPTION, "Kommentar", "Netto", "Brutto", "ID"]
ATTACH_IDX = RECEIPT_COLUMN_NAMES.index(ATTACH)
DESCRIPTION_IDX = RECEIPT_COLUMN_NAMES.index(DESCRIPTION)
DATE_IDX = RECEIPT_COLUMN_NAMES.index(DATE)
INVOICE_NUMBER_IDX = RECEIPT_COLUMN_NAMES.index(INVOICE_NUMBER)

DEFAULT_COLUMN_VISIBILITY = {
    # receipt
    PAYMENT_DATE: False,
    INVOICE_NUMBER: True,
    DELIVERY_PERIOD: False,
    CATEGORY: False,
    "Kommentar": False,
    ATTACH: True,
    "Netto": False,
    "Brutto": True,
    # contacts
    "Kontaktperson": True,
    "E-Mail": True
}
FORMER_COLUMN_NAMES = {PAYMENT_DATE: "Zahldatum", DELIVERY_PERIOD: "Lieferdatum", CATEGORY: "Gruppe"}  # the visibility is stored with the column name, until v0.6.1

log = logging.getLogger(__name__)


class DropFilter(QObject):
    """!
    @brief Drop filter for drag-and-drop imports.
    @param label : QLabel to accept drops.
    @param callback : Callback function to handle dropped file path.
    """

    def __init__(self, label: QLabel, callback: Callable[[str], None]) -> None:
        super().__init__()
        self.label = label
        self.callback = callback
        self.label.setAcceptDrops(True)

    def import_files(self, file_paths: list[str]) -> None:
        """!
        @brief Import the dropped files one after the other.
        @param file_paths : Paths of the dropped files.
        """
        for file_path in file_paths:
            self.callback(file_path)

    def eventFilter(self, obj: Any, event: Any) -> bool:
        """!
        @brief Filter drag-and-drop events for file import.
        @param obj : Label object.
        @param event : Event to filter.
        @return Whether the event was handled.
        """
        if obj is self.label:
            if event.type() == QEvent.Type.DragEnter:
                if event.mimeData().hasUrls():
                    event.acceptProposedAction()
                    return True
            elif event.type() == QEvent.Type.Drop:
                file_paths = [url.toLocalFile() for url in event.mimeData().urls()]
                event.acceptProposedAction()
                QTimer.singleShot(0, lambda: self.import_files(file_paths))  # the source, e.g. the explorer, is blocked until the event has been handled
                return True
        return False


class NumericSortProxy(QSortFilterProxyModel):
    """!
    @brief Proxy model that sorts by UserRole (numeric) when available, otherwise by DisplayRole, and searches texts, amounts and dates.
        Optionally only the entries with the given UIDs are shown.
    @param uids : UIDs of the entries to show, None for all entries.
    """

    def __init__(self, uids: set[str] | None = None) -> None:
        super().__init__()
        self.uids = uids
        self.search_text = ""

    def set_search_text(self, search_text: str) -> None:
        """!
        @brief Show only rows that contain the text.
        @param search_text : text to search, empty for all rows.
        """
        self.search_text = search_text
        self.setFilterFixedString(search_text)

    def is_amount_found(self, source_row: int, source_parent: QModelIndex) -> bool:
        """!
        @brief Search the amounts without thousands separator, with decimal comma or point.
        @param source_row : row in the source model.
        @param source_parent : parent index in the source model.
        @return True if an amount of the row contains the text.
        """
        model = self.sourceModel()
        assert model is not None
        search_text = self.search_text.replace(",", ".")
        amounts = (model.index(source_row, col, source_parent).data(Qt.ItemDataRole.UserRole) for col in range(model.columnCount()))
        return any(search_text in f"{amount:.2f}" for amount in amounts if amount is not None)

    def is_date_found(self, source_row: int, source_parent: QModelIndex) -> bool:
        """!
        @brief Search the dates as they are shown in the table. Qt itself only finds them in the format YYYY-MM-DD.
        @param source_row : row in the source model.
        @param source_parent : parent index in the source model.
        @return True if a date of the row contains the text.
        """
        model = self.sourceModel()
        assert model is not None
        values = (model.index(source_row, col, source_parent).data(Qt.ItemDataRole.DisplayRole) for col in range(model.columnCount()))
        return any(self.search_text in value.toString(QT_DATE_FORMAT) for value in values if isinstance(value, QDate))

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        """!
        @brief Check if a row matches the UIDs and the search text.
        @param source_row : row in the source model.
        @param source_parent : parent index in the source model.
        @return True if the row is shown.
        """
        model = self.sourceModel()
        if (self.uids is not None) and (model is not None):
            uid = model.index(source_row, model.columnCount() - 1, source_parent).data(Qt.ItemDataRole.DisplayRole)  # UID is the last column
            if uid not in self.uids:
                return False
        return super().filterAcceptsRow(source_row, source_parent) or self.is_amount_found(source_row, source_parent) or self.is_date_found(source_row, source_parent)

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        """!
        @brief Compare two items for sorting.
        @param left : left model index.
        @param right : right model index.
        @return True if left is less than right.
        """
        left_sort = left.data(Qt.ItemDataRole.UserRole)
        right_sort = right.data(Qt.ItemDataRole.UserRole)
        if left_sort is not None and right_sort is not None:
            return bool(left_sort < right_sort)
        return super().lessThan(left, right)


class CellData(NamedTuple):
    """!
    @brief Container for table cell data.
    """
    text: str = ""
    icon: str | None = None
    right_align: bool = False
    is_date: bool = False
    sort_value: float | None = None


class TableFilter(QtWidgets.QWidget, Ui_TableFilter):
    """!
    @brief General tab for table filtering and display.
    @param ui : main window
    @param tab_widget : QTabWidget containing this tab
    @param tab_idx : Index of this tab in the tab widget
    @param title : Tab display title
    @param folder_path : folder relative to the data path that is opened by the folder button, empty to hide the button.
    @param btn_1_name : name of button 1
    @param btn_1_icon : icon paths of button 1 (light, dark)
    @param btn_1_cb : callback function for button 1
    @param btn_2_name : name of button 2
    @param btn_2_icon : icon paths of button 2 (light, dark)
    @param btn_2_cb : callback function for button 2
    @param btn_3_name : name of button 3
    @param btn_3_icon : icon paths of button 3 (light, dark)
    @param btn_3_cb : callback function for button 3
    @param table_double_click_func : callback for double click
    @param table_header : table header
    @param sort_idx : index of the column to sort by
    @param pre_sort_idx : index of the column to sort by first, relevant for equal values in the sort column
    @param is_ascending : True to sort ascending, False to sort descending
    @param fill_column_idx : index of the column that fills the remaining width
    @param delete_func : function to delete entry
    @param update_table_func : update table data function
    @param import_func : drag function to import file
    @param column_setting_key : column setting key [KEY_CONTACTS_COLUMN, KEY_DOCUMENT_COLUMN, KEY_INCOME_COLUMN, KEY_EXPENDITURE_COLUMN]
    @param is_invoice_creation_enabled : Whether to show the create invoice context menu option.
    """

    def __init__(self, ui: "MainWindow", tab_widget: QTabWidget, tab_idx: int, title: str, folder_path: str = "",  # pylint: disable=keyword-arg-before-vararg
                 btn_1_name: str = "", btn_1_icon: tuple[str, str] | None = None, btn_1_cb: Callable[[], None] | None = None,
                 btn_2_name: str = "", btn_2_icon: tuple[str, str] | None = None, btn_2_cb: Callable[[], None] | None = None,
                 btn_3_name: str = "", btn_3_icon: tuple[str, str] | None = None, btn_3_cb: Callable[[], None] | None = None,
                 table_double_click_func: Callable[[int, int, str], None] | None = None, table_header: list[str] | None = None,
                 sort_idx: int = 0, pre_sort_idx: int | None = None, is_ascending: bool = False, fill_column_idx: int = 0,
                 delete_func: Callable[[str, str], bool] | None = None, update_table_func: Callable[[], None] | None = None,
                 import_func: Callable[[str], None] | None = None,
                 column_setting_key: str | None = None,
                 is_invoice_creation_enabled: bool = False,
                 *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.ui = ui
        tab = tab_widget.widget(tab_idx)
        self.setupUi(tab)

        # Shortcuts
        self.shortcut_find = QShortcut(QKeySequence("Ctrl+F"), tab)
        self.shortcut_find.activated.connect(self.input_filter.setFocus)
        self.shortcut_esc = QShortcut(QKeySequence("Esc"), tab)
        self.shortcut_esc.activated.connect(lambda: self.reset_filter_clicked(None))
        if btn_1_cb is not None:
            self.shortcut_new = QShortcut(QKeySequence("Ctrl+N"), tab)
            self.shortcut_new.activated.connect(btn_1_cb)

        self.folder_path = folder_path
        self.table_double_click_func = table_double_click_func
        self.table_header = table_header if (table_header is not None) else []
        self.sort_idx = sort_idx
        self.pre_sort_idx = pre_sort_idx
        self.is_ascending = is_ascending
        self.fill_column_idx = fill_column_idx
        self.delete_func = delete_func
        self.update_table_func = update_table_func
        self.import_func = import_func
        self.column_setting_key = column_setting_key
        self.is_invoice_creation_enabled = is_invoice_creation_enabled
        self.active_filter: str | None = None
        self.entry_filter: set[str] | None = None  # UIDs of the entries to show
        self.table_data: list[list[CellData]] = []
        self.is_user_sorted = False  # True as soon as the user has selected another sorting

        self.lbl_title.setText(title)
        self.btn_1.setText(btn_1_name)
        self.btn_1.setVisible(bool(btn_1_name))
        self.btn_2.setText(btn_2_name)
        self.btn_2.setVisible(bool(btn_2_name))
        self.btn_3.setText(btn_3_name)
        self.btn_3.setVisible(bool(btn_3_name))
        self.button_icons = [(self.btn_1, btn_1_icon), (self.btn_2, btn_2_icon), (self.btn_3, btn_3_icon)]  # set with every update of the table

        if folder_path:
            self.btn_open_folder.setText("")
            link_path = os.path.join(self.ui.model.data_path, folder_path)
            self.btn_open_folder.clicked.connect(lambda: open_explorer(link_path, True))
        else:
            self.btn_open_folder.hide()

        self.table.doubleClicked.connect(self.on_item_double_clicked)
        table_header_view = self.table.horizontalHeader()
        assert table_header_view is not None
        table_header_view.sectionClicked.connect(self.header_clicked)
        if btn_1_cb is not None:
            self.btn_1.clicked.connect(btn_1_cb)
        if btn_2_cb is not None:
            self.btn_2.clicked.connect(btn_2_cb)
        if btn_3_cb is not None:
            self.btn_3.clicked.connect(btn_3_cb)

        # filter input dialog
        self.input_filter.setPlaceholderText("Suchtext eingeben (Strg+F)")
        self.input_filter.returnPressed.connect(self.enter_pressed)
        self.input_filter.textChanged.connect(self._on_filter_text_changed)
        self.input_filter.setClearButtonEnabled(True)

        # clear filter label
        self.lbl_reset_filter.mousePressEvent = self.reset_filter_clicked  # type: ignore
        self.lbl_reset_filter.setEnabled(False)

        # set right click context menu
        if (self.delete_func is not None) and (self.update_table_func is not None):
            header = self.table.verticalHeader()
            if header is not None:
                header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                header.customContextMenuRequested.connect(self.show_context_menu)
            self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.table.customContextMenuRequested.connect(self.show_context_menu)

        # drag for import label
        if self.import_func is not None:
            self.lbl_drag.setText(f'<img src="{IMG_DROP_FILE}" width="16" height="16"> Zu importierende Datei hierher ziehen')
            self.drop_filter = DropFilter(self.lbl_drag, self.import_dropped_file)
            self.lbl_drag.installEventFilter(self.drop_filter)

        # table column_config
        self.column_visibility = {}
        if self.column_setting_key is not None:
            column_setting = read_table_column(self.column_setting_key)
            for column_name, status in DEFAULT_COLUMN_VISIBILITY.items():
                former_status = column_setting.get(FORMER_COLUMN_NAMES.get(column_name, column_name), status)
                self.column_visibility[column_name] = column_setting.get(column_name, former_status)

        # table column config button
        self.model = QStandardItemModel()
        self.model.setHorizontalHeaderLabels(self.table_header)  # set before create menu -> is override later
        if self.column_setting_key is not None:
            self.btn_column.setMenu(self.create_column_menu())
            self.btn_column.setText("")
        else:
            self.btn_column.hide()
        self.is_column_visibility_applied = False
        self.proxy_model = NumericSortProxy()  # set again with every update

    def header_clicked(self, _section: int) -> None:
        """!
        @brief Keep the sorting selected by the user for the next updates of the table.
        @param _section : clicked column.
        """
        self.is_user_sorted = True

    def import_dropped_file(self, file_path: str) -> None:
        """!
        @brief Import a file that was dropped on the label. Shows a message if the file type is not supported.
        @param file_path : path of the dropped file, empty if no local file was dropped.
        """
        if (self.import_func is not None) and file_path.lower().endswith(tuple(INVOICE_FILE_EXTENSIONS)):
            self.import_func(file_path)
        else:
            file_text = f": {os.path.basename(file_path)}" if file_path else "."
            self.ui.set_status(f"Es können nur PDF- und XML-Dateien erfasst werden{file_text}", highlight=True)

    def create_column_menu(self) -> QMenu:
        """!
        @brief Create the column visibility menu for the config button.
        @return Column visibility menu.
        """
        menu = QMenu(self.ui)
        self.column_actions = []
        for col in range(self.model.columnCount()):
            header = self.model.headerData(col, Qt.Orientation.Horizontal)
            if header in self.column_visibility:
                action = QAction(str(header), self)
                action.setCheckable(True)
                action.setChecked(self.column_visibility[header])
                action.toggled.connect(lambda checked, c=col: self.column_menu_callback(c, checked))
                menu.addAction(action)
                self.column_actions.append(action)
        return menu

    def column_menu_callback(self, col: int, checked: bool) -> None:
        """!
        @brief Handle column show/hide changes and save them persistently.
        @param col : Column number.
        @param checked : New visibility state.
        """
        self.table.setColumnHidden(col, not checked)  # invert state
        self.column_visibility[self.table_header[col]] = checked
        if self.column_setting_key is not None:
            write_table_column(self.column_setting_key, self.column_visibility)  # store setting persistent after change

    def show_context_menu(self, point: QPoint) -> None:
        """!
        @brief Display the context menu of a table row and execute the selected action, e.g. delete the entry.
        @param point : The position of the context menu event that the widget receives.
        """
        class EContextAction(str, Enum):
            """!
            @brief Possible context menu actions.
            """
            ACTION_CREATE_INVOICE = "Rechnung erstellen"
            ACTION_DELETE_ENTRY = "Eintrag löschen"
            ACTION_CREATE_TIMESHEET = "Stundenliste erstellen"

        index = self.table.indexAt(point)
        if index.isValid():
            is_light_theme = self.ui.model.theme_manager.is_light_theme()
            menu = QMenu(self.ui)
            if self.is_invoice_creation_enabled:
                icon = QIcon(ICON_INVOICE_LIGHT if is_light_theme else ICON_INVOICE_DARK)
                menu.addAction(icon, EContextAction.ACTION_CREATE_INVOICE.value)
            icon = QIcon(ICON_DELETE_LIGHT if is_light_theme else ICON_DELETE_DARK)
            menu.addAction(icon, EContextAction.ACTION_DELETE_ENTRY.value)
            viewport = self.table.viewport()
            assert viewport is not None
            selected_action = menu.exec(viewport.mapToGlobal(point))
            if selected_action:
                row = index.row()
                model = self.table.model()
                assert model is not None
                uid_index = model.index(row, len(self.table_header) - 1)
                uid = model.data(uid_index, Qt.ItemDataRole.DisplayRole)
                match selected_action.text():
                    case EContextAction.ACTION_CREATE_INVOICE:
                        self.ui.tab_income.create_invoice(uid)
                    case EContextAction.ACTION_DELETE_ENTRY:
                        if (self.delete_func is not None) and (self.update_table_func is not None):
                            is_deleted = self.delete_func(self.ui.model.data_path, uid)
                            self.update_table_func()
                            self.ui.set_status(get_delete_status("Eintrag", is_deleted, has_file=ATTACH in self.table_header), highlight=not is_deleted)
                    case EContextAction.ACTION_CREATE_TIMESHEET:
                        log.warning("Unknown header context menu action selected: %s", selected_action.text())
                    case _:
                        log.warning("Unknown header context menu action selected: %s", selected_action.text())

    def get_attach_icon(self, attachment_file: str) -> str:
        """!
        @brief Return icon path depending on attachment type (PDF, XML, other).
        @param attachment_file : Attachment file name.
        @return Attachment icon path.
        """
        file_name = attachment_file.lower()
        if file_name.endswith(PDF_TYPE):
            attach_icon = ICON_PDF_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_PDF_DARK
        elif file_name.endswith(XML_TYPE):
            attach_icon = ICON_XML_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_XML_DARK
        else:
            attach_icon = ICON_ATTACH_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_ATTACH_DARK
        return attach_icon

    def update_table(self, table_data: list[list[CellData]] | None = None) -> None:
        """!
        @brief Update the table model, applies filters, resizing, sorting, and column visibility.
        @param table_data : Optional new table data to display.
        """
        if table_data is not None:  # optional update data
            old_uids = {row[-1].text for row in self.table_data}
            if any(row[-1].text not in old_uids for row in table_data):
                self.clear_entry_filter()  # show new entries
            self.table_data = table_data

        # config header
        table = self.table
        header = table.horizontalHeader()
        assert header is not None
        user_sorting = (header.sortIndicatorSection(), header.sortIndicatorOrder()) if self.is_user_sorted else None  # is changed by the update
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)  # only one line can select

        # set model
        model = QStandardItemModel()  # set again to delete old entries before set new
        self.model = model
        model.setColumnCount(len(self.table_header))
        # insert all items before the model is connected, otherwise the table is updated for each row
        cell_icons: dict[str, QIcon] = {}
        for data in self.table_data:
            items = []
            for cell_data in data:
                text = cell_data.text
                if text is not None:
                    if len(text) < 50:
                        text = text.replace("\n", " ")
                item = QStandardItem(text)
                if cell_data.icon is not None:
                    if cell_data.icon not in cell_icons:
                        cell_icons[cell_data.icon] = QIcon(cell_data.icon)
                    item.setIcon(cell_icons[cell_data.icon])
                alignment = Qt.AlignmentFlag.AlignRight if cell_data.right_align else Qt.AlignmentFlag.AlignLeft
                item.setTextAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)
                if cell_data.is_date:
                    item.setData(QDate.fromString(cell_data.text, QT_DATE_FORMAT), Qt.ItemDataRole.DisplayRole)
                if cell_data.sort_value is not None:
                    item.setData(cell_data.sort_value, Qt.ItemDataRole.UserRole)
                items.append(item)
            model.appendRow(items)

        proxy = NumericSortProxy(self.entry_filter)
        proxy.setSourceModel(model)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        proxy.setFilterKeyColumn(-1)  # search all columns
        self.proxy_model = proxy
        table.setModel(proxy)

        table.setAlternatingRowColors(True)

        self._apply_filter(self.input_filter.text())

        # set header before auto size so resizeColumnsToContents includes header text width
        attach_icon = ICON_ATTACH_LIGHT if self.ui.model.theme_manager.is_light_theme() else ICON_ATTACH_DARK
        for i, value in enumerate(self.table_header):
            if value == ATTACH:
                model.setHeaderData(i, Qt.Orientation.Horizontal, QIcon(attach_icon), Qt.ItemDataRole.DecorationRole)
            else:
                model.setHeaderData(i, Qt.Orientation.Horizontal, value)

        # set auto width (disable sorting so sort indicator arrow does not affect column width)
        table.setSortingEnabled(False)
        table.resizeColumnsToContents()
        header.setSectionResizeMode(self.fill_column_idx, QHeaderView.ResizeMode.Stretch)
        header.setVisible(True)

        # sort table
        sort_dir = Qt.SortOrder.AscendingOrder if self.is_ascending else Qt.SortOrder.DescendingOrder
        if self.pre_sort_idx is not None:
            table.sortByColumn(self.pre_sort_idx, sort_dir)
        table.sortByColumn(self.sort_idx, sort_dir)
        if user_sorting is not None:
            table.sortByColumn(*user_sorting)
        table.setSortingEnabled(True)

        # update icon here for light/dark mode
        is_light_theme = self.ui.model.theme_manager.is_light_theme()
        self.btn_column.setIcon(QIcon(ICON_CONFIG_LIGHT if is_light_theme else ICON_CONFIG_DARK))
        self.btn_open_folder.setIcon(QIcon(ICON_OPEN_FOLDER_LIGHT if is_light_theme else ICON_OPEN_FOLDER_DARK))
        for button, icons in self.button_icons:
            if icons is not None:
                button.setIcon(QIcon(icons[0] if is_light_theme else icons[1]))

        # set column status initial after update data
        if not self.is_column_visibility_applied:  # TODO warum erst nach Aufruf von update_table
            self.is_column_visibility_applied = True
            for col in range(self.model.columnCount()):
                col_header = self.model.headerData(col, Qt.Orientation.Horizontal)
                if col_header is None:
                    col_header = ATTACH  # map None to ATTACH
                if col_header in self.column_visibility:
                    visible = self.column_visibility[col_header]
                    self.table.setColumnHidden(col, not visible)

    def on_item_double_clicked(self, index: QModelIndex) -> None:
        """!
        @brief Call the double-click callback with row, column, and value.
        @param index : QModelIndex of the clicked cell.
        """
        row = index.row()
        col = index.column()
        value = index.data(Qt.ItemDataRole.DisplayRole)

        if self.table_double_click_func is not None:
            self.table_double_click_func(row, col, value)

    def enter_pressed(self) -> None:
        """!
        @brief Filter table on Enter pressed in search box.
        """
        self._apply_filter(self.input_filter.text())

    def _on_filter_text_changed(self, text: str) -> None:
        """!
        @brief Auto-filter as the user types.
        @param text : current input text.
        """
        self._apply_filter(text)

    def reset_filter_clicked(self, _event: QMouseEvent) -> None:
        """!
        @brief Reset the search filter and show all table rows.
        @param _event : Mouse click event.
        """
        self.clear_entry_filter()
        self.input_filter.clear()
        self._apply_filter("")

    def show_entries(self, name: str, uids: set[str]) -> None:
        """!
        @brief Show only the given entries until the filter is reset. An active search is replaced.
        @param name : name of the selection to show.
        @param uids : UIDs of the entries.
        """
        self.entry_filter = uids
        self.proxy_model.uids = uids
        self.lbl_reset_filter.setText(f"Filter zurücksetzen ({name})")
        self.input_filter.clear()
        self._apply_filter("")

    def clear_entry_filter(self) -> None:
        """!
        @brief Remove the selection of entries. The table is updated with the next filter.
        """
        self.entry_filter = None
        self.proxy_model.uids = None
        self.lbl_reset_filter.setText("Filter zurücksetzen")

    def set_search_border(self, color: str | None) -> None:
        """!
        @brief Set the border color of the search input (green/orange/red).
        @param color : Border color to set.
        """
        if color is None:
            self.input_filter.setStyleSheet("border: 1px solid palette(dark);")  # "" or None do not work since new pyqt6 version
        else:
            self.input_filter.setStyleSheet(f"border: 2px solid {color};")

    def _apply_filter(self, filter_text: str) -> None:
        """!
        @brief Apply filter text to the proxy model.
        @param filter_text : Filter text to apply.
        """
        self.proxy_model.set_search_text(filter_text)
        if filter_text or (self.entry_filter is not None):
            self.lbl_reset_filter.setEnabled(True)
            visible = self.proxy_model.rowCount()
            total = self.model.rowCount()
            if visible == 0:
                color = "red"
            elif visible == total:
                color = "green"
            else:
                color = "orange"
        else:
            self.lbl_reset_filter.setEnabled(False)
            color = None
        self.set_search_border(color)
