"""!
********************************************************************************
@file   dialog_article.py
@brief  Dialog for selecting, creating, editing, and deleting article templates.
********************************************************************************
"""

import copy
import logging
from functools import partial
from typing import Any, TYPE_CHECKING

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit, \
    QDoubleSpinBox, QPlainTextEdit, QComboBox, QGroupBox, QGridLayout, \
    QTabWidget, QWidget

from Source.Util.app_data import read_beverage_mode
from Source.Model.article import EArticleFields, ARTICLE_TEMPLATE, read_articles, add_article, delete_article
from Source.Model.company import ECompanyFields, COMPANY_BOOKING_FIELD
from Source.Model.data_handler import convert_to_de_amount, convert_to_de_unit_price, convert_to_rate, get_delete_status, get_price_decimals, \
    is_json_data_changed, round_amount, MAX_PRICE_DECIMALS, NO_TAX_RATE
from Source.Model.ZUGFeRD.drafthorse_data import UNIT, VAT_CODE
from Source.Model.ZUGFeRD.drafthorse_invoice import SMALL_BUSINESS_VAT_CODE
from Source.Model.ZUGFeRD.drafthorse_import import set_combo_box_items, set_combo_box_value
from Source.Controller.input_dialog import InputDialog, WindowSizeDialog
from Source.Controller.table_filter import TableFilter, CellData

if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

SELECT_WINDOW_SETTINGS_NAME = "article_select_"  # name to store size and position of the article list
EDIT_WINDOW_SETTINGS_NAME = "article_edit_"  # name to store size and position of the edit dialog


ARTICLE_COLUMN_NAMES = ["Artikel-Nr.", "Name", "Einzelpreis (Netto)", "Einheit", "USt.-%", "Gebinde", "Pfand", "ID"]
ARTICLE_NAME_IDX = 1


class ArticleSelectDialog(WindowSizeDialog):
    """!
    @brief Dialog for managing article templates and for selecting one to fill into an invoice item.
    """

    def __init__(self, ui: "MainWindow", is_select_mode: bool = False) -> None:
        """!
        @brief Initialize article selection dialog.
        @param ui : main window reference.
        @param is_select_mode : True for article selection (invoice), False for management only (settings).
        """
        super().__init__(parent=ui)
        self.ui = ui
        self.is_select_mode = is_select_mode
        self.selected_article: dict[EArticleFields, Any] | None = None
        self.articles: list[dict[EArticleFields, Any]] = []
        self._setup_ui()
        self._load_articles()
        self.restore_window_size(SELECT_WINDOW_SETTINGS_NAME)
        self.finished.connect(self.store_window_size)

    def _setup_ui(self) -> None:
        """!
        @brief Build the dialog layout using TableFilter for consistent look and search.
        """
        self.setWindowTitle("Artikel auswählen" if self.is_select_mode else "Artikel verwalten")
        self.setMinimumSize(700, 400)
        layout = QVBoxLayout(self)

        # create a container tab widget for TableFilter
        self._tab_widget = QTabWidget()
        self._tab_widget.addTab(QWidget(), "")
        tab_bar = self._tab_widget.tabBar()
        if tab_bar is not None:
            tab_bar.hide()

        double_click_func = self._on_double_click_select if self.is_select_mode else self._on_double_click_edit
        self.table_filter = TableFilter(
            self.ui, self._tab_widget, 0,
            title="Artikel auswählen" if self.is_select_mode else "Artikel verwalten",
            btn_1_name="Neu",
            btn_1_cb=self._new_article,
            btn_2_name="Bearbeiten",
            btn_2_cb=self._edit_article,
            btn_3_name="Löschen",
            btn_3_cb=self._delete_article,
            table_double_click_func=double_click_func,
            table_header=ARTICLE_COLUMN_NAMES,
            sort_idx=ARTICLE_NAME_IDX,
            is_ascending=True,
            fill_column_idx=ARTICLE_NAME_IDX,
            delete_func=self._delete_by_uid,
            update_table_func=self._load_articles,
        )
        self.table_filter.btn_open_folder.hide()
        self.table_filter.lbl_drag.hide()
        layout.addWidget(self._tab_widget)

        # bottom buttons
        if self.is_select_mode:
            btn_layout = QHBoxLayout()
            btn_layout.addStretch()
            self.btn_select = QPushButton("Übernehmen")
            self.btn_select.clicked.connect(self._accept_selection)
            btn_layout.addWidget(self.btn_select)
            btn_close = QPushButton("Schließen")
            btn_close.clicked.connect(self.reject)
            btn_layout.addWidget(btn_close)
            layout.addLayout(btn_layout)

    def _load_articles(self) -> None:
        """!
        @brief Load articles from disk and populate the table.
        """
        self.articles = read_articles(self.ui.model.data_path)
        is_beverage = read_beverage_mode()
        rows = []
        for article in self.articles:
            deposit = article[EArticleFields.DEPOSIT]
            row = [
                CellData(text=str(article[EArticleFields.ARTICLE_NUMBER])),
                CellData(text=str(article[EArticleFields.NAME])),
                CellData(text=f"{convert_to_de_unit_price(article[EArticleFields.NET_UNIT_PRICE])} €", right_align=True, sort_value=article[EArticleFields.NET_UNIT_PRICE]),
                CellData(text=str(UNIT.get(article[EArticleFields.QUANTITY_UNIT], article[EArticleFields.QUANTITY_UNIT]))),
                CellData(text=convert_to_rate(article[EArticleFields.VAT_RATE]), right_align=True, sort_value=article[EArticleFields.VAT_RATE]),
                CellData(text=str(article[EArticleFields.CONTAINER_TYPE])),
                CellData(text=f"{convert_to_de_amount(deposit)} €" if deposit else "", right_align=True, sort_value=deposit),
                CellData(text=str(article[EArticleFields.ID])),
            ]
            rows.append(row)
        self.table_filter.update_table(rows)
        # hide columns
        self.table_filter.table.setColumnHidden(7, True)  # ID
        if not is_beverage:
            self.table_filter.table.setColumnHidden(5, True)  # Gebinde
            self.table_filter.table.setColumnHidden(6, True)  # Pfand

    def _get_selected_uid(self) -> str | None:
        """!
        @brief Get the UID of the currently selected row.
        @return UID string or None.
        """
        index = self.table_filter.table.currentIndex()
        if not index.isValid():
            return None
        model = self.table_filter.table.model()
        assert model is not None
        uid_index = model.index(index.row(), len(ARTICLE_COLUMN_NAMES) - 1)
        uid = model.data(uid_index, Qt.ItemDataRole.DisplayRole)
        return None if uid is None else str(uid)

    def _get_selected_article(self) -> dict[EArticleFields, Any] | None:
        """!
        @brief Get the currently selected article from the table.
        @return Selected article data or None.
        """
        uid = self._get_selected_uid()
        if uid:
            return next((a for a in self.articles if str(a[EArticleFields.ID]) == uid), None)
        return None

    def _accept_selection(self) -> None:
        """!
        @brief Accept the selected article and close the dialog.
        """
        self.selected_article = self._get_selected_article()
        if self.selected_article is not None:
            self.accept()

    def _on_double_click_select(self, _row: int, _col: int, _value: str) -> None:
        """!
        @brief Handle double-click in select mode - accept the selection.
        @param _row : clicked row index.
        @param _col : clicked column index.
        @param _value : value of clicked cell.
        """
        self._accept_selection()

    def _on_double_click_edit(self, _row: int, _col: int, _value: str) -> None:
        """!
        @brief Handle double-click in manage mode - open edit dialog.
        @param _row : clicked row index.
        @param _col : clicked column index.
        @param _value : value of clicked cell.
        """
        self._edit_article()

    def _new_article(self) -> None:
        """!
        @brief Open article edit dialog for creating a new article.
        """
        if ArticleEditDialog(self.ui, parent=self).edit():
            self._load_articles()

    def _edit_article(self) -> None:
        """!
        @brief Open article edit dialog for editing the selected article.
        """
        article = self._get_selected_article()
        if article is not None:
            if ArticleEditDialog(self.ui, article=article, parent=self).edit():
                self._load_articles()

    def _delete_article(self) -> None:
        """!
        @brief Delete the selected article.
        """
        article = self._get_selected_article()
        if article is not None:
            is_deleted = delete_article(self.ui.model.data_path, article[EArticleFields.ID])
            self.ui.set_status(get_delete_status("Artikel", is_deleted), highlight=not is_deleted)
            self._load_articles()

    def _delete_by_uid(self, _path: str, uid: str) -> bool:
        """!
        @brief Delete article by UID (for context menu).
        @param _path : unused, provided by TableFilter interface.
        @param uid : article ID to delete.
        @return True if the file was deleted, False if it is still in use.
        """
        return delete_article(self.ui.model.data_path, uid)


class UnitPriceSpinBox(QDoubleSpinBox):
    """!
    @brief Input field for a unit price. More than two decimals are only shown if they are required.
    """

    def textFromValue(self, value: float) -> str:  # pylint: disable=invalid-name
        """!
        @brief Get the text of a price.
        @param value : price.
        @return price without unnecessary zeros.
        """
        locale = self.locale()
        return locale.toString(value, "f", get_price_decimals(value)).replace(locale.groupSeparator(), "")


class ArticleEditDialog(InputDialog):
    """!
    @brief Dialog for creating or editing an article template.
    """

    def __init__(self, ui: "MainWindow", article: dict[EArticleFields, Any] | None = None,
                 parent: QWidget | None = None) -> None:
        """!
        @brief Initialize article edit dialog.
        @param ui : main window reference.
        @param article : existing article data for editing, or None for new article.
        @param parent : parent widget.
        """
        super().__init__(parent=parent)
        self.ui = ui
        self.article = article
        self.uid = article[EArticleFields.ID] if article else None
        self.is_gross_price = False  # True=gross price entered; False=net price entered
        self.is_price_update_locked = False
        self._setup_ui()
        if article is not None:
            self._load_data(article)
        self.restore_window_size(EDIT_WINDOW_SETTINGS_NAME)

    def edit(self) -> bool:
        """!
        @brief Show the dialog until the article has been saved or the dialog has been closed.
        @return True if the article has been saved.
        """
        self.show_input_dialog(active_field=self.le_name if (self.article is None) else None)
        is_saved = self.exec() == QDialog.DialogCode.Accepted
        self.store_window_size()
        return is_saved

    def _setup_ui(self) -> None:
        """!
        @brief Build the edit form layout.
        """
        self.setWindowTitle("Artikel bearbeiten" if self.article else "Neuer Artikel")
        self.setMinimumWidth(450)
        layout = QGridLayout(self)

        group = QGroupBox("Artikeldaten")
        grid = QGridLayout(group)
        row = 0

        # Name (BT-153)
        grid.addWidget(QLabel("Name:"), row, 0)
        self.le_name = QLineEdit()
        grid.addWidget(self.le_name, row, 1)
        row += 1

        # Artikel-Nr. (BT-155)
        grid.addWidget(QLabel("Artikel-Nr.:"), row, 0)
        self.le_article_id = QLineEdit()
        grid.addWidget(self.le_article_id, row, 1)
        row += 1

        # Beschreibung (BT-154)
        grid.addWidget(QLabel("Beschreibung:"), row, 0)
        self.pte_description = QPlainTextEdit()
        self.pte_description.setMaximumHeight(60)
        grid.addWidget(self.pte_description, row, 1)
        row += 1

        # Einzelpreis (Netto) (BT-146)
        grid.addWidget(QLabel("Einzelpreis (Netto):"), row, 0)
        self.dsb_net_price = UnitPriceSpinBox()
        self.dsb_net_price.setMaximum(999999.99)
        self.dsb_net_price.setDecimals(MAX_PRICE_DECIMALS)
        self.dsb_net_price.setSuffix(" €")
        grid.addWidget(self.dsb_net_price, row, 1)
        row += 1

        # Einzelpreis (Brutto)
        grid.addWidget(QLabel("Einzelpreis (Brutto):"), row, 0)
        self.dsb_gross_price = QDoubleSpinBox()
        self.dsb_gross_price.setMaximum(999999.99)
        self.dsb_gross_price.setDecimals(2)
        self.dsb_gross_price.setSuffix(" €")
        self.dsb_gross_price.setToolTip("Wird hier ein Preis eingetragen, rechnet die Rechnung genau mit diesem Bruttopreis.")
        grid.addWidget(self.dsb_gross_price, row, 1)
        row += 1

        # Einheit (BT-130)
        grid.addWidget(QLabel("Einheit:"), row, 0)
        self.combo_unit = QComboBox()
        set_combo_box_items(self.combo_unit, "H87", UNIT)
        grid.addWidget(self.combo_unit, row, 1)
        row += 1

        # Steuersatz (BT-152)
        grid.addWidget(QLabel("Steuersatz:"), row, 0)
        self.dsb_vat_rate = QDoubleSpinBox()
        self.dsb_vat_rate.setMaximum(100.0)
        self.dsb_vat_rate.setDecimals(2)
        self.dsb_vat_rate.setSuffix(" %")
        company_booking = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD]
        is_small_business = bool(company_booking[ECompanyFields.SMALL_BUSINESS_REGULATION])
        default_tax_rate = NO_TAX_RATE if is_small_business else company_booking[ECompanyFields.TAX_RATES][0]
        self.dsb_vat_rate.setValue(default_tax_rate)
        grid.addWidget(self.dsb_vat_rate, row, 1)
        row += 1

        # Steuerkategorie (BT-151)
        grid.addWidget(QLabel("Steuerkategorie:"), row, 0)
        self.combo_vat_code = QComboBox()
        set_combo_box_items(self.combo_vat_code, SMALL_BUSINESS_VAT_CODE if is_small_business else "S", VAT_CODE)
        grid.addWidget(self.combo_vat_code, row, 1)
        row += 1

        # Gebindeart (nur im Getränkehändler-Modus)
        is_beverage_mode = read_beverage_mode()

        self.lbl_container_type = QLabel("Gebindeart:")
        grid.addWidget(self.lbl_container_type, row, 0)
        self.combo_container_type = QComboBox()
        self.combo_container_type.setEditable(True)
        self.combo_container_type.addItem("")
        # add container types of existing articles as suggestions with their deposit value
        self._container_deposits: dict[str, float] = {}
        for a in read_articles(self.ui.model.data_path):
            ct = str(a[EArticleFields.CONTAINER_TYPE])
            deposit = float(a[EArticleFields.DEPOSIT])
            if ct and ct not in self._container_deposits:
                self._container_deposits[ct] = deposit
                self.combo_container_type.addItem(ct)
            elif ct and not self._container_deposits[ct]:  # prefer an article with deposit
                self._container_deposits[ct] = deposit
        self.combo_container_type.currentTextChanged.connect(self._on_container_type_changed)
        grid.addWidget(self.combo_container_type, row, 1)
        row += 1

        self.lbl_deposit = QLabel("Pfand pro Einheit:")
        grid.addWidget(self.lbl_deposit, row, 0)
        self.dsb_deposit = QDoubleSpinBox()
        self.dsb_deposit.setMaximum(999.99)
        self.dsb_deposit.setDecimals(2)
        self.dsb_deposit.setSuffix(" €")
        grid.addWidget(self.dsb_deposit, row, 1)

        if not is_beverage_mode:
            self.lbl_container_type.setVisible(False)
            self.combo_container_type.setVisible(False)
            self.lbl_deposit.setVisible(False)
            self.dsb_deposit.setVisible(False)

        # connect signals for auto price calculation
        self.dsb_net_price.valueChanged.connect(lambda: self._price_changed(False))
        self.dsb_gross_price.valueChanged.connect(lambda: self._price_changed(True))
        self.dsb_vat_rate.valueChanged.connect(lambda: self._price_changed(None))

        layout.addWidget(group, 0, 0)

        # buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        self.btn_save = QPushButton("Speichern")
        self.btn_save.clicked.connect(self.save_clicked)
        btn_layout.addWidget(self.btn_save)
        self.btn_cancel = QPushButton("Abbrechen")
        self.btn_cancel.clicked.connect(self.close)
        btn_layout.addWidget(self.btn_cancel)
        layout.addLayout(btn_layout, 1, 0)

    def _price_changed(self, is_gross_price: bool | None) -> None:
        """!
        @brief Calculate the gross price from the net price or the other way round. The entered price is kept if the VAT rate changes.
        @param is_gross_price : True=gross price entered, False=net price entered, None=VAT rate changed.
        """
        if not self.is_price_update_locked:
            self.is_price_update_locked = True
            if is_gross_price is not None:
                self.is_gross_price = is_gross_price
            factor = 1 + (self.dsb_vat_rate.value() / 100)
            if self.is_gross_price:
                self.dsb_net_price.setValue(round_amount(self.dsb_gross_price.value() / factor))
            else:
                self.dsb_gross_price.setValue(round_amount(self.dsb_net_price.value() * factor))
            self.is_price_update_locked = False

    def _on_container_type_changed(self, text: str) -> None:
        """!
        @brief Auto-fill deposit value when a known container type is selected.
        @param text : selected container type.
        """
        if text in self._container_deposits:
            self.dsb_deposit.setValue(self._container_deposits[text])

    def _load_data(self, article: dict[EArticleFields, Any]) -> None:
        """!
        @brief Populate form fields from existing article data.
        @param article : article data dictionary.
        """
        self.le_name.setText(str(article[EArticleFields.NAME]))
        self.le_article_id.setText(str(article[EArticleFields.ARTICLE_NUMBER]))
        self.pte_description.setPlainText(str(article[EArticleFields.DESCRIPTION]))
        self.dsb_vat_rate.setValue(float(article[EArticleFields.VAT_RATE]))
        gross_price = float(article[EArticleFields.GROSS_UNIT_PRICE])
        if gross_price > 0:
            self.dsb_gross_price.setValue(gross_price)
        else:
            self.dsb_net_price.setValue(float(article[EArticleFields.NET_UNIT_PRICE]))
        set_combo_box_value(self.combo_unit, str(article[EArticleFields.QUANTITY_UNIT]), UNIT)
        set_combo_box_value(self.combo_vat_code, str(article[EArticleFields.VAT_CODE]), VAT_CODE)
        container_type = str(article[EArticleFields.CONTAINER_TYPE])
        self.combo_container_type.setCurrentText(container_type)
        self.dsb_deposit.setValue(float(article[EArticleFields.DEPOSIT]))

    def save_clicked(self) -> None:
        """!
        @brief Validate and save the article data, skipping the write when nothing changed.
        """
        self.clear_error()
        self.le_name.setStyleSheet("border: 1px solid palette(dark);")
        name = self.le_name.text().strip()
        if not name:
            self.le_name.setStyleSheet("border: 2px solid red;")
            self.show_error("Kein Artikelname vorhanden.")
            self.le_name.setFocus()
        else:
            data: dict[EArticleFields, Any] = copy.deepcopy(ARTICLE_TEMPLATE)
            data[EArticleFields.NAME] = name
            data[EArticleFields.ARTICLE_NUMBER] = self.le_article_id.text().strip()
            data[EArticleFields.DESCRIPTION] = self.pte_description.toPlainText().strip()
            data[EArticleFields.NET_UNIT_PRICE] = self.dsb_net_price.value()
            data[EArticleFields.GROSS_UNIT_PRICE] = self.dsb_gross_price.value() if self.is_gross_price else 0.0
            data[EArticleFields.QUANTITY_UNIT] = self.combo_unit.currentData()
            data[EArticleFields.VAT_RATE] = self.dsb_vat_rate.value()
            data[EArticleFields.VAT_CODE] = self.combo_vat_code.currentData()
            data[EArticleFields.CONTAINER_TYPE] = self.combo_container_type.currentText()
            data[EArticleFields.DEPOSIT] = self.dsb_deposit.value()

            is_saved = True
            if is_json_data_changed(self.article, data):  # unchanged article: do not create a new version
                is_saved = self.try_save(partial(add_article, self.ui.model.data_path, self.ui.model.is_git_add_enabled, data, article_id=self.uid, rename=self.uid is not None))
            if is_saved:
                self.is_close_confirmed = True
                self.accept()
