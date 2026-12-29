"""!
********************************************************************************
@file   tab_dashboard.py
@brief  Tab for displaying dashboard information.
********************************************************************************
"""

import os
import logging
import math
import html
from collections import Counter
from collections.abc import Callable
from functools import partial
from typing import Any, NamedTuple, TYPE_CHECKING
from datetime import datetime

from PyQt6.QtCharts import QBarCategoryAxis, QBarSet, QChart, QChartView, QStackedBarSeries, QValueAxis
from PyQt6.QtCore import QPointF, Qt, QTimer, QUrl
from PyQt6.QtGui import QPainter, QColor, QPixmap, QFont
from PyQt6.QtWidgets import QGraphicsSceneMouseEvent, QGraphicsSimpleTextItem, QLabel

from Source.Util.app_data import ETab, open_explorer
from Source.Model.company import COMPANY_BOOKING_FIELD, COMPANY_DEFAULT_FIELD, ECompanyFields, LOGO_PNG_PATH, COMPANY_FOLDER, COMPANY_TEMPLATE, validate_company
from Source.Model.data_handler import AMOUNT_TOLERANCE, EReceiptFields, EReceiptGroup, EStatus, get_json_date, MONTH_NAMES_SHORT, MONTHS_IN_YEAR, \
    convert_to_de_amount, get_payment_status, get_relevant_year, get_ust_va_year, get_invalid_fields, get_valid_amount, is_ust_receipt, read_json_folder, \
    RECEIPT_TEMPLATE
from Source.Model.income import INCOME_FOLDER, get_income_attachment_names, validate_income
from Source.Model.expenditure import EXPENDITURE_FOLDER, get_expenditure_attachment_names, validate_expenditure
from Source.Model.article import ARTICLE_FOLDER, ARTICLE_TEMPLATE
from Source.Model.contacts import CONTACT_FOLDER, CONTACT_TEMPLATE, EContactFields, validate_contact
from Source.Model.document import DOCUMENT_FOLDER, DOCUMENT_TEMPLATE, EDocumentFields, get_document_attachment_names, validate_document
from Source.Model.ZUGFeRD.drafthorse_import import set_spin_box_read_only
from Source.Controller.input_dialog import get_receipt_title
from Source.Controller.table_filter import TableFilter
from Source.Views.tabs.tab_dashboard_ui import Ui_Dashboard
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

ALL_YEARS_NAME = "Gesamt"
LAST_MONTHS_NAME = "Letzte 12 Monate"

DATA_TEMPLATES: dict[str, dict[Any, Any]] = {  # template of the files in each data folder
    COMPANY_FOLDER: COMPANY_TEMPLATE,
    INCOME_FOLDER: RECEIPT_TEMPLATE,
    EXPENDITURE_FOLDER: RECEIPT_TEMPLATE,
    CONTACT_FOLDER: CONTACT_TEMPLATE,
    DOCUMENT_FOLDER: DOCUMENT_TEMPLATE,
    ARTICLE_FOLDER: ARTICLE_TEMPLATE
}

LABEL_SPACE_FACTOR = 0.15  # space in the chart for the amounts above and below the bars, part of the total height
AXIS_INTERVALS = 5  # maximum number of steps on the axis without the space for the amounts
LABEL_Z_VALUE = 100  # show the amounts in front of the bars


class DashboardWarning(NamedTuple):
    """!
    @brief Warning with the function to open the affected entry.
    """
    text: str
    open_func: Callable[[], None]


class ChartData(NamedTuple):
    """!
    @brief Stacked part of all bars with the receipts of each bar.
    """
    name: str
    color: QColor
    sign: int  # expenditure are negative
    tab: ETab
    table: TableFilter
    receipts: list[list[dict[EReceiptFields, Any]]]
    changes: list[str] | None = None  # change to the previous year for each bar

    def get_values(self) -> list[float]:
        """!
        @brief Get the height of each bar.
        @return gross sum for each bar.
        """
        return [self.sign * calc_sum(receipts, EReceiptFields.GROSS_AMOUNT) for receipts in self.receipts]


class BarLabel(QGraphicsSimpleTextItem):
    """!
    @brief Clickable amount of a bar. Small bars are hard to hit.
    @param text : text to show.
    @param change : change to the previous year, can be empty.
    @param chart : chart of the bar.
    @param click_func : function to call for a click.
    """

    def __init__(self, text: str, change: str, chart: QChart, click_func: Callable[[], None]) -> None:
        super().__init__(text, chart)
        self.amount_text = text
        self.change_text = f"({change})" if change else ""
        self.click_func = click_func
        self.setFont(QFont("Arial", 8, weight=QFont.Weight.Bold))
        self.setZValue(LABEL_Z_VALUE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def update_text(self, is_two_lines: bool) -> None:
        """!
        @brief Write the change behind or below the amount.
        @param is_two_lines : True to write the change below the amount.
        """
        if self.change_text:
            self.setText(f"{self.amount_text}{"\n" if is_two_lines else " "}{self.change_text}")

    def mousePressEvent(self, event: QGraphicsSceneMouseEvent | None) -> None:
        """!
        @brief Label was clicked.
        @param event : mouse event.
        """
        if event is not None:
            event.accept()
        self.click_func()


def get_axis_step(height: float) -> int:
    """!
    @brief Get a readable step for the axis (1, 2 or 5 and multiples of ten).
    @param height : total height of the values to show.
    @return step of the axis.
    """
    min_step = max(height / AXIS_INTERVALS, 1)
    decade = int(10 ** math.floor(math.log10(min_step)))
    return next(factor * decade for factor in (1, 2, 5, 10) if factor * decade >= min_step)


def get_receipt_day(receipt: dict[EReceiptFields, Any], date_field: EReceiptFields) -> tuple[int, int, int] | None:
    """!
    @brief Get the day a receipt belongs to. By payment date (EÜR), VAT payments in the first days of January belong to the end of December like in the export.
    @param receipt : receipt data.
    @param date_field : field of the relevant date.
    @return year, month and day or None if the date is missing or invalid.
    """
    try:
        date = get_json_date(receipt[date_field])
    except (ValueError, TypeError):
        receipt_day = None
    else:
        year = get_relevant_year(receipt, date) if (date_field == EReceiptFields.PAYMENT_DATE) else date.year
        receipt_day = (year, date.month, date.day) if (year == date.year) else (year, MONTHS_IN_YEAR, 31)
    return receipt_day


def get_receipt_month(receipt: dict[EReceiptFields, Any], date_field: EReceiptFields) -> tuple[int, int] | None:
    """!
    @brief Get the month a receipt belongs to.
    @param receipt : receipt data.
    @param date_field : field of the relevant date.
    @return year and month or None if the date is missing or invalid.
    """
    receipt_day = get_receipt_day(receipt, date_field)
    return None if (receipt_day is None) else receipt_day[:2]


def filter_receipts(receipts: list[dict[EReceiptFields, Any]], months: list[tuple[int, int]], date_field: EReceiptFields) -> list[dict[EReceiptFields, Any]]:
    """!
    @brief Get the receipts of a period.
    @param receipts : receipts to filter.
    @param months : year and month of all months in the period.
    @param date_field : field of the relevant date.
    @return receipts that belong to the period.
    """
    return [receipt for receipt in receipts if get_receipt_month(receipt, date_field) in months]


def filter_receipts_until_today(receipts: list[dict[EReceiptFields, Any]], months: list[tuple[int, int]], date_field: EReceiptFields, years_before: int) -> list[dict[EReceiptFields, Any]]:
    """!
    @brief Get the receipts of a period or of the same period some years before. The current month is only included up to the current day.
    @param receipts : receipts to filter.
    @param months : year and month of all months in the period.
    @param date_field : field of the relevant date.
    @param years_before : number of years to go back.
    @return receipts that belong to the period.
    """
    today = datetime.today()
    period_receipts = []
    for receipt in receipts:
        receipt_day = get_receipt_day(receipt, date_field)
        if receipt_day is not None:
            year, month, day = receipt_day
            year += years_before
            if ((year, month) in months) and ((year, month, day) <= (today.year, today.month, today.day)):
                period_receipts.append(receipt)
    return period_receipts


def calc_sum(receipts: list[dict[EReceiptFields, Any]], field: EReceiptFields) -> float:
    """!
    @brief Calculate the sum of an amount. Invalid amounts are skipped.
    @param receipts : receipts to sum up.
    @param field : field of the amount.
    @return sum of the amounts.
    """
    return float(sum(receipt[field] for receipt in receipts if isinstance(receipt[field], (float, int))))


def calc_profit_sums(incomes: list[dict[EReceiptFields, Any]], expenditures: list[dict[EReceiptFields, Any]], is_small_business: bool) -> tuple[float, float]:
    """!
    @brief Calculate the net sums for the profit. The net amounts do not include any VAT, so payments and refunds of VAT must not be included either.
           Small businesses can not deduct the input tax, their expenditures count with the gross amount.
    @param incomes : incomes to sum up.
    @param expenditures : expenditures to sum up.
    @param is_small_business : True for a small business without VAT.
    @return net sum of the incomes and of the expenditures.
    """
    if is_small_business:
        sums = calc_sum(incomes, EReceiptFields.NET_AMOUNT), calc_sum(expenditures, EReceiptFields.GROSS_AMOUNT)
    else:
        income_net, expenditure_net = (calc_sum([receipt for receipt in receipts if not is_ust_receipt(receipt)], EReceiptFields.NET_AMOUNT)
                                       for receipts in (incomes, expenditures))
        sums = income_net, expenditure_net
    return sums


def get_change_text(value: float, previous_value: float) -> str:
    """!
    @brief Get the change to a previous value in percent.
    @param value : current value.
    @param previous_value : value to compare with.
    @return change in percent, empty if there is no positive previous value.
    """
    return f"{round((value - previous_value) / previous_value * 100):+d} %" if (previous_value > 0) else ""


def get_chart_months(year: int | None) -> list[tuple[int, int]]:
    """!
    @brief Get the months to show in the chart.
    @param year : year to show, None for the last 12 months.
    @return year and month of each bar.
    """
    today = datetime.today()
    last_month = (today.year * MONTHS_IN_YEAR + today.month - 1) if (year is None) else (year * MONTHS_IN_YEAR + MONTHS_IN_YEAR - 1)
    return [(month // MONTHS_IN_YEAR, month % MONTHS_IN_YEAR + 1) for month in range(last_month - MONTHS_IN_YEAR + 1, last_month + 1)]


def add_bar_labels(chart: QChart, series: QStackedBarSeries, chart_data: list[ChartData], click_func: Callable[[ChartData, int], None]) -> None:
    """!
    @brief Write the amounts above and below the stacked bars. The labels of Qt overlap for small amounts.
    @param chart : chart with the series and its axes.
    @param series : series of the bars.
    @param chart_data : stacked parts of the bars.
    @param click_func : function to call with the part and the index of the clicked bar.
    """
    bar_labels: list[tuple[QPointF, list[BarLabel]]] = []  # end of the bar and its labels, starting next to the bar
    for bar_idx, bar_values in enumerate(zip(*(data.get_values() for data in chart_data))):
        for is_positive in (True, False):
            labels = []
            bar_height = 0.0
            for data, value in zip(chart_data, bar_values):  # same order as the stacked bars
                if value and ((value > 0) == is_positive):
                    text = convert_to_de_amount(value).removesuffix(",00")
                    change = data.changes[bar_idx] if data.changes else ""
                    labels.append(BarLabel(text, change, chart, partial(click_func, data, bar_idx)))
                    bar_height += value
            bar_labels.append((QPointF(bar_idx, bar_height), labels))

    def update_positions() -> None:
        """!
        @brief Move the labels to their bars, required for every size of the chart.
        """
        max_width = chart.plotArea().width() * 2 / len(bar_labels)  # two entries for each bar
        all_labels = [label for _bar_end, labels in bar_labels for label in labels]
        for label in all_labels:
            label.update_text(False)
        if any(label.boundingRect().width() > max_width for label in all_labels):  # same style for all bars
            for label in all_labels:
                label.update_text(True)
        for bar_end, labels in bar_labels:
            position = chart.mapToPosition(bar_end, series)
            y_pos = position.y()
            for label in labels:
                size = label.boundingRect()
                if bar_end.y() > 0:
                    y_pos -= size.height()
                    label.setPos(position.x() - size.width() / 2, y_pos)
                else:
                    label.setPos(position.x() - size.width() / 2, y_pos)
                    y_pos += size.height()

    chart.plotAreaChanged.connect(update_positions)
    update_positions()


def get_open_receipts(receipts: list[dict[EReceiptFields, Any]], payment_days: int) -> list[dict[EReceiptFields, Any]]:
    """!
    @brief Get all unpaid receipts.
    @param receipts : receipts to filter.
    @param payment_days : number of days until due.
    @return pending and overdue receipts.
    """
    return [receipt for receipt in receipts if get_payment_status(receipt, payment_days)[0] in (EStatus.DUE.value, EStatus.PENDING.value)]


class TabDashboard:
    """!
    @brief Controller for the Dashboard tab.
    @param ui : main window
    @param tab_idx : Index of this tab in the tab widget
    """

    def __init__(self, ui: "MainWindow", tab_idx: int) -> None:
        self.ui = ui
        title = "Übersicht"
        tab = ui.tabWidget.widget(tab_idx)
        self.tab = tab
        self.ui_dashboard = Ui_Dashboard()
        self.ui_dashboard.setupUi(tab)
        self.ui_dashboard.lbl_title.setText(title)
        self.ui_dashboard.dashboard_text.setFont(QFont("Consolas", 14))
        ui.tabWidget.setTabText(tab_idx, title)

        self.ui_dashboard.dashboard_text.setReadOnly(True)
        self.ui_dashboard.dashboard_text.setOpenLinks(False)
        self.ui_dashboard.dashboard_text.anchorClicked.connect(self.warning_clicked)
        self.warnings: list[DashboardWarning] = []
        self.selected_period: str = str(datetime.today().year)  # name of the entry in the list, a year or one of the names above
        self.ui_dashboard.combo_period.activated.connect(self.period_selected)
        self.ui_dashboard.btn_open_income.clicked.connect(lambda: self.show_open_receipts(ETab.INCOME))
        self.ui_dashboard.btn_open_expenditure.clicked.connect(lambda: self.show_open_receipts(ETab.EXPENDITURE))

    def warning_clicked(self, url: QUrl) -> None:
        """!
        @brief Open the entry of the clicked warning.
        @param url : link with the index of the warning.
        """
        warning = self.warnings[int(url.toString())]
        QTimer.singleShot(0, warning.open_func)  # the text is replaced afterwards, finish the click before

    def get_date_field(self) -> EReceiptFields:
        """!
        @brief Get the relevant date depending on the profit calculation of the company like in the export.
        @return field of the invoice date for GuV, field of the payment date for EÜR.
        """
        is_guv = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.PROFIT_CALCULATION_CAPITAL]
        return EReceiptFields.INVOICE_DATE if is_guv else EReceiptFields.PAYMENT_DATE

    def get_selected_year(self) -> int | None:
        """!
        @brief Get the selected year.
        @return year or None if no single year is selected.
        """
        return int(self.selected_period) if self.selected_period.isdigit() else None

    def period_selected(self, _index: int) -> None:
        """!
        @brief Another period was selected. Update the sums and the chart.
        @param _index : index of the selected entry.
        """
        self.selected_period = self.ui_dashboard.combo_period.currentText()
        self.update_sums()
        self.update_chart()

    def get_years(self) -> list[int]:
        """!
        @brief Get all years with receipts and the current year.
        @return sorted years, latest year first.
        """
        date_field = self.get_date_field()
        years = {datetime.today().year}
        for receipt in self.ui.tab_income.receipts + self.ui.tab_expenditure.receipts:
            receipt_month = get_receipt_month(receipt, date_field)
            if receipt_month is not None:
                years.add(receipt_month[0])
        return sorted(years, reverse=True)

    def update_periods(self) -> None:
        """!
        @brief Update the list of periods. The current year is used if the selected year has no receipts any more.
        """
        periods = [ALL_YEARS_NAME, LAST_MONTHS_NAME] + [str(year) for year in self.get_years()]
        if self.selected_period not in periods:
            self.selected_period = str(datetime.today().year)
        combo_period = self.ui_dashboard.combo_period
        combo_period.clear()
        combo_period.addItems(periods)
        combo_period.setCurrentText(self.selected_period)

    def update_open_receipts(self) -> None:
        """!
        @brief Update number and amount of unpaid receipts. They are shown for all years.
        """
        payment_days = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.PAYMENT_DAYS]
        for name, receipts, button in (("Einnahmen", self.ui.tab_income.receipts, self.ui_dashboard.btn_open_income),
                                       ("Ausgaben", self.ui.tab_expenditure.receipts, self.ui_dashboard.btn_open_expenditure)):
            open_receipts = get_open_receipts(receipts, payment_days)
            due_receipts = [receipt for receipt in open_receipts if get_payment_status(receipt, payment_days)[0] == EStatus.DUE.value]
            if open_receipts:
                text = f"{name}: {len(open_receipts)} offen, {convert_to_de_amount(calc_sum(open_receipts, EReceiptFields.GROSS_AMOUNT))} €"
            else:
                text = f"{name}: nichts offen"
            if due_receipts:
                text += f"\ndavon {len(due_receipts)} überfällig, {convert_to_de_amount(calc_sum(due_receipts, EReceiptFields.GROSS_AMOUNT))} €"
            button.setText(text)

    def show_open_receipts(self, tab: ETab) -> None:
        """!
        @brief Show the unpaid receipts in their tab. Only the tab is changed if there are none.
        @param tab : tab for income or expenditure.
        """
        receipt_tab = self.ui.tab_income if (tab == ETab.INCOME) else self.ui.tab_expenditure
        payment_days = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.PAYMENT_DAYS]
        open_receipts = get_open_receipts(receipt_tab.receipts, payment_days)
        if open_receipts:
            receipt_tab.table_filter.show_entries("offen", {receipt[EReceiptFields.ID] for receipt in open_receipts})
        self.ui.tabWidget.setCurrentIndex(tab)

    def update_sums(self) -> None:
        """!
        @brief Update the sums of the selected period.
        """
        date_field = self.get_date_field()
        if self.selected_period == ALL_YEARS_NAME:
            months = [month for year in self.get_years() for month in get_chart_months(year)]
        else:
            months = get_chart_months(self.get_selected_year())
        incomes = filter_receipts(self.ui.tab_income.receipts, months, date_field)
        expenditures = filter_receipts(self.ui.tab_expenditure.receipts, months, date_field)
        income_gross = calc_sum(incomes, EReceiptFields.GROSS_AMOUNT)
        expenditure_gross = calc_sum(expenditures, EReceiptFields.GROSS_AMOUNT)
        is_small_business = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.SMALL_BUSINESS_REGULATION]
        income_net, expenditure_net = calc_profit_sums(incomes, expenditures, is_small_business)
        set_spin_box_read_only(self.ui_dashboard.dsb_income_gross, income_gross)
        set_spin_box_read_only(self.ui_dashboard.dsb_expenditure_gross, expenditure_gross)
        set_spin_box_read_only(self.ui_dashboard.dsb_profit_gross, income_gross - expenditure_gross)
        set_spin_box_read_only(self.ui_dashboard.dsb_income_net, income_net)
        set_spin_box_read_only(self.ui_dashboard.dsb_expenditure_net, expenditure_net)
        set_spin_box_read_only(self.ui_dashboard.dsb_profit_net, income_net - expenditure_net)
        if date_field == EReceiptFields.INVOICE_DATE:
            text = "Wie in der GuV nach Rechnungsdatum,\nauch mit unbezahlten Belegen."
        else:
            text = "Wie in der EÜR nach Zahlungsdatum,\nohne unbezahlte Belege."
        self.ui_dashboard.lbl_calculation.setText(text)
        self.update_comparison(months, date_field)

    def update_comparison(self, months: list[tuple[int, int]], date_field: EReceiptFields) -> None:
        """!
        @brief Compare the gross sums with the same period of the previous year. A running period is compared up to the current day.
        @param months : year and month of all months in the period.
        @param date_field : field of the relevant date.
        """
        sums = []
        for years_before in (0, 1):
            income, expenditure = (calc_sum(filter_receipts_until_today(receipts, months, date_field, years_before), EReceiptFields.GROSS_AMOUNT)
                                   for receipts in (self.ui.tab_income.receipts, self.ui.tab_expenditure.receipts))
            sums.append((income, expenditure, income - expenditure))
        labels: tuple[QLabel, ...] = (self.ui_dashboard.lbl_income_change, self.ui_dashboard.lbl_expenditure_change, self.ui_dashboard.lbl_profit_change)
        is_visible = self.selected_period != ALL_YEARS_NAME  # there is no period before
        self.ui_dashboard.lbl_change.setVisible(is_visible)
        today = datetime.today()
        period = f"Vorjahr bis {today.day:02}.{today.month:02}.{today.year - 1}" if ((today.year, today.month) in months) else "Vorjahr"
        for label, value, previous_value in zip(labels, *sums):
            label.setVisible(is_visible)
            label.setText(get_change_text(value, previous_value) or "–")
            label.setToolTip(f"{period}: {convert_to_de_amount(previous_value)} € brutto")

    def update_dashboard_data(self) -> None:
        """!
        @brief Check all data and update the dashboard values, warnings and chart.
        """
        self.ui_dashboard.company_logo.setPixmap(QPixmap(os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)))
        self.check_data()
        self.update_periods()
        self.update_sums()
        self.update_open_receipts()
        if self.warnings:
            links = [f'<a href="{idx}" style="color: orange; text-decoration: none">➜ {html.escape(warning.text).replace("\n", "<br>")}</a>' for idx, warning in enumerate(self.warnings)]
            self.ui_dashboard.dashboard_text.setHtml("<br>".join(links))
            self.ui.set_data_warning("Falsche Daten vorhanden")
        else:
            color = "black" if self.ui.model.theme_manager.is_light_theme() else "white"
            self.ui_dashboard.dashboard_text.setHtml(f'<span style="color: {color}">✅ Alles in Ordnung</span>')
            self.ui.set_data_warning("")
        self.update_chart()

    def get_open_receipts_per_bar(self, receipts: list[dict[EReceiptFields, Any]], bars: list[list[tuple[int, int]]]) -> list[list[dict[EReceiptFields, Any]]]:
        """!
        @brief Get all unpaid receipts for the bar of the current month. They can be paid in this month at the earliest.
        @param receipts : receipts to filter.
        @param bars : year and month of all months that are included in each bar.
        @return receipts for each bar, empty for all bars without the current month.
        """
        today = datetime.today()
        payment_days = self.ui.tab_settings.company_data[COMPANY_DEFAULT_FIELD][ECompanyFields.PAYMENT_DAYS]
        open_receipts = get_open_receipts(receipts, payment_days)
        return [open_receipts if ((today.year, today.month) in months) else [] for months in bars]

    def bar_clicked(self, data: ChartData, bar_idx: int) -> None:
        """!
        @brief Show the receipts of a bar in their tab.
        @param data : clicked part of the bar.
        @param bar_idx : index of the bar.
        """
        receipts = data.receipts[bar_idx]
        if self.selected_period == ALL_YEARS_NAME:
            period = str(self.get_years()[::-1][bar_idx])
        else:
            year, month = get_chart_months(self.get_selected_year())[bar_idx]
            period = f"{MONTH_NAMES_SHORT[month - 1]} {year}"
        data.table.show_entries(f"{data.name} {period}", {receipt[EReceiptFields.ID] for receipt in receipts})
        self.ui.tabWidget.setCurrentIndex(data.tab)

    def get_year_changes(self, receipts: list[dict[EReceiptFields, Any]], bars: list[list[tuple[int, int]]], date_field: EReceiptFields) -> list[str] | None:
        """!
        @brief Get the change to the previous year for each bar. The current year is compared up to the current day.
        @param receipts : receipts to compare.
        @param bars : year and month of all months that are included in each bar.
        @param date_field : field of the relevant date.
        @return change in percent for each bar, None if the bars are no years.
        """
        changes = None
        if self.selected_period == ALL_YEARS_NAME:
            changes = [get_change_text(*(calc_sum(filter_receipts_until_today(receipts, months, date_field, years_before), EReceiptFields.GROSS_AMOUNT)
                                         for years_before in (0, 1))) for months in bars]
        return changes

    def get_chart_data(self, bars: list[list[tuple[int, int]]], date_field: EReceiptFields) -> list[ChartData]:
        """!
        @brief Get the stacked parts of all bars.
        @param bars : year and month of all months that are included in each bar.
        @param date_field : field of the relevant date.
        @return income and expenditure, unpaid receipts only if there are any.
        """
        is_light_theme = self.ui.model.theme_manager.is_light_theme()
        income_color = QColor(0x40, 0xC0, 0x57) if is_light_theme else QColor("green")
        expenditure_color = QColor(0xFA, 0x52, 0x52) if is_light_theme else QColor("red")
        incomes = self.ui.tab_income.receipts
        expenditures = self.ui.tab_expenditure.receipts
        income_table = self.ui.tab_income.table_filter
        expenditure_table = self.ui.tab_expenditure.table_filter
        chart_data = [
            ChartData("Einnahmen", income_color, 1, ETab.INCOME, income_table, [filter_receipts(incomes, months, date_field) for months in bars],
                      self.get_year_changes(incomes, bars, date_field)),
            ChartData("Ausgaben", expenditure_color, -1, ETab.EXPENDITURE, expenditure_table, [filter_receipts(expenditures, months, date_field) for months in bars],
                      self.get_year_changes(expenditures, bars, date_field))
        ]
        if date_field == EReceiptFields.PAYMENT_DATE:  # unpaid receipts are already included for the invoice date
            open_income_color = QColor(0xB2, 0xF2, 0xBB) if is_light_theme else QColor(0x69, 0xDB, 0x7C)
            open_expenditure_color = QColor(0xFF, 0xC9, 0xC9) if is_light_theme else QColor(0xFF, 0x87, 0x87)
            open_data = [
                ChartData("Einnahmen offen", open_income_color, 1, ETab.INCOME, income_table, self.get_open_receipts_per_bar(incomes, bars)),
                ChartData("Ausgaben offen", open_expenditure_color, -1, ETab.EXPENDITURE, expenditure_table, self.get_open_receipts_per_bar(expenditures, bars))
            ]
            chart_data += [data for data in open_data if any(data.get_values())]
        return chart_data

    def update_chart(self) -> None:
        """!
        @brief Update the bar chart with income and expenditure data. Unpaid receipts are stacked on the bar of the current month.
        """
        # data
        date_field = self.get_date_field()
        if self.selected_period == ALL_YEARS_NAME:  # one bar for each year
            years = self.get_years()[::-1]
            bars = [get_chart_months(year) for year in years]
            bar_names = [str(year) for year in years]
        else:  # one bar for each month
            months = get_chart_months(self.get_selected_year())
            bars = [[month] for month in months]
            bar_names = [MONTH_NAMES_SHORT[month - 1] for _year, month in months]
        chart_data = self.get_chart_data(bars, date_field)

        # height of the stacked bars above and below zero
        bar_values = list(zip(*(data.get_values() for data in chart_data)))
        max_value = max(sum(value for value in values if value > 0) for values in bar_values)
        min_value = min(sum(value for value in values if value < 0) for values in bar_values)
        height = (max_value - min_value) or 100  # keep a valid axis without receipts
        axis_step = get_axis_step(height)
        axis_max = max_value + height * LABEL_SPACE_FACTOR
        axis_min = min_value - height * LABEL_SPACE_FACTOR if min_value else 0

        series = QStackedBarSeries()
        series.setBarWidth(0.8)
        for data in chart_data:
            bar_set = QBarSet(data.name)
            bar_set.setBrush(data.color)
            bar_set.append(data.get_values())
            bar_set.clicked.connect(partial(self.bar_clicked, data))
            series.append(bar_set)

        # Create chart
        chart = QChart()
        chart.addSeries(series)
        # chart.setTitle("Umsatz")
        chart.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)  # SeriesAnimations GridAxisAnimations AllAnimations
        chart.setAnimationDuration(1000)

        # x-axis
        axis_x = QBarCategoryAxis()
        axis_x.append(bar_names)
        # axis_x.setTitleText("Zeitraum")
        chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)
        series.attachAxis(axis_x)

        # y-axis
        axis_y = QValueAxis()
        axis_y.setLabelFormat("%d")  # hide decimal digits
        axis_y.setTickType(QValueAxis.TickType.TicksDynamic)  # always show zero
        axis_y.setTickAnchor(0)
        axis_y.setTickInterval(axis_step)
        axis_y.setRange(math.floor(axis_min / axis_step) * axis_step, math.ceil(axis_max / axis_step) * axis_step)
        axis_y.setTitleText("Betrag [€]")
        chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)
        series.attachAxis(axis_y)
        add_bar_labels(chart, series, chart_data, self.bar_clicked)

        # Create chart view
        color = QColor(0xF8, 0xF9, 0xFA) if self.ui.model.theme_manager.is_light_theme() else QColor(0xBE, 0xBE, 0xBE)  # default dark QColor(33, 33, 33)
        chart.setBackgroundBrush(QColor(color))
        chart_view = QChartView(chart)
        chart_view.setRenderHint(QPainter.RenderHint.Antialiasing)  # Antialiasing TextAntialiasing SmoothPixmapTransform
        series.hovered.connect(lambda is_hovered, _idx, _bar_set: chart_view.setCursor(Qt.CursorShape.PointingHandCursor if is_hovered else Qt.CursorShape.ArrowCursor))

        # note text
        date_name = "Rechnungsdatum" if (date_field == EReceiptFields.INVOICE_DATE) else "Zahlungsdatum"
        note = QGraphicsSimpleTextItem(f"Bruttobeträge nach {date_name}: {self.selected_period}")
        note.setFont(QFont("Segoe UI", 10, weight=QFont.Weight.Bold))
        scene = chart.scene()
        assert scene is not None
        scene.addItem(note)
        note.setPos(40, 12)  # above the legend

        # delete all old QChartView(s) before set new to prevent lagging
        for i in reversed(range(self.ui_dashboard.gridLayout_2.count())):
            item = self.ui_dashboard.gridLayout_2.itemAt(i)
            if item is None:
                continue
            widget = item.widget()
            if isinstance(widget, QChartView):
                self.ui_dashboard.gridLayout_2.takeAt(i)
                widget.deleteLater()

        # Set central widget
        self.ui_dashboard.gridLayout_2.addWidget(chart_view, 0, 0, 1, self.ui_dashboard.gridLayout_2.columnCount())

    def add_warnings(self, texts: list[Any], open_func: Callable[[], None]) -> None:
        """!
        @brief Add warnings to the overview.
        @param texts : texts or validation errors to show.
        @param open_func : function to open the affected entry.
        """
        self.warnings += [DashboardWarning(str(text), open_func) for text in texts]

    def check_attachments(self, name: str, files: list[str], titles: dict[str, str], open_func: Callable[[str], None]) -> None:
        """!
        @brief Add a warning for each entry without attached file or with several files.
        @param name : name of the entry type.
        @param files : names of all attached files without extension, they end with the short ID of their entry.
        @param titles : ID and title of all entries.
        @param open_func : function to open the entry with a given ID.
        """
        file_counts = Counter(file_name[-8:] for file_name in files)
        for uid, title in titles.items():
            file_count = file_counts[uid[:8]]
            if file_count != 1:
                problem = "Mehrere Anhänge" if file_count else "Anhang fehlt"
                self.add_warnings([f"{name}: {problem} ({' '.join(title.split())})"], partial(open_func, uid))

    def check_data(self) -> None:
        """!
        @brief Validate all stored data and collect warnings.
        """
        self.warnings = []
        ids = set()
        # damaged files
        for folder, template in DATA_TEMPLATES.items():
            for file_path, record in read_json_folder(os.path.join(self.ui.model.data_path, folder)).items():
                open_file = partial(open_explorer, os.path.abspath(file_path))
                if record is None:
                    self.add_warnings([f"Datei nicht lesbar: {folder}/{os.path.basename(file_path)}"], open_file)
                else:
                    self.add_warnings([f"Ungültiger Wert bei \"{field}\": {folder}/{os.path.basename(file_path)}" for field in get_invalid_fields(template, record)], open_file)
        # company
        self.add_warnings(validate_company(self.ui.tab_settings.company_data), self.ui.tab_settings.change_company_data)
        # income
        for income in self.ui.tab_income.receipts:
            open_entry = partial(self.ui.tab_income.open_receipt, income[EReceiptFields.ID])
            self.add_warnings(validate_income(income), open_entry)
            short_id = income[EReceiptFields.ID][:8]
            if short_id not in ids:
                ids.add(short_id)
            else:
                self.add_warnings([f"Einnahme-ID vergeben: {short_id}"], open_entry)
            if (income[EReceiptFields.GROUP] == EReceiptGroup.UST_VA) and (get_ust_va_year(income) is None):
                self.add_warnings([f"Einnahme-Beschreibung muss mit \"{EReceiptGroup.UST_VA.value} Jahr\" beginnen: {short_id}"], open_entry)
        files = get_income_attachment_names(self.ui.model.data_path)
        self.check_attachments("Einnahme", files, {income[EReceiptFields.ID]: get_receipt_title(income) for income in self.ui.tab_income.receipts}, self.ui.tab_income.open_receipt)
        for file_name in files:
            if file_name[-8:] not in ids:
                self.add_warnings([f"Einnahme-Datei ohne Metadaten: {file_name}"], partial(self.ui.tab_income.open_receipt_file, file_name[-8:]))
        # expenditure
        for expenditure in self.ui.tab_expenditure.receipts:
            open_entry = partial(self.ui.tab_expenditure.open_receipt, expenditure[EReceiptFields.ID])
            self.add_warnings(validate_expenditure(expenditure), open_entry)
            short_id = expenditure[EReceiptFields.ID][:8]
            if short_id not in ids:
                ids.add(short_id)
            else:
                self.add_warnings([f"Ausgabe-ID vergeben: {short_id}"], open_entry)
            if (expenditure[EReceiptFields.GROUP] == EReceiptGroup.UST_VA) and (get_ust_va_year(expenditure) is None):
                self.add_warnings([f"Ausgabe-Beschreibung muss mit \"{EReceiptGroup.UST_VA.value} Jahr\" beginnen: {short_id}"], open_entry)
        files = get_expenditure_attachment_names(self.ui.model.data_path)
        self.check_attachments("Ausgabe", files, {expenditure[EReceiptFields.ID]: get_receipt_title(expenditure) for expenditure in self.ui.tab_expenditure.receipts},
                               self.ui.tab_expenditure.open_receipt)
        for file_name in files:
            if file_name[-8:] not in ids:
                self.add_warnings([f"Ausgabe-Datei ohne Metadaten: {file_name}"], partial(self.ui.tab_expenditure.open_receipt_file, file_name[-8:]))
        # contacts
        for contact in self.ui.tab_contacts.contacts:
            open_entry = partial(self.ui.tab_contacts.open_contact, contact[EContactFields.ID])
            self.add_warnings(validate_contact(contact), open_entry)
            short_id = contact[EContactFields.ID][:8]
            if short_id not in ids:
                ids.add(short_id)
            else:
                self.add_warnings([f"Kontakt-ID vergeben: {short_id}"], open_entry)
        # documents
        for document in self.ui.tab_document.documents:
            open_entry = partial(self.ui.tab_document.open_document, document[EDocumentFields.ID])
            self.add_warnings(validate_document(document), open_entry)
            short_id = document[EDocumentFields.ID][:8]
            if short_id not in ids:
                ids.add(short_id)
            else:
                self.add_warnings([f"Dokument-ID vergeben: {short_id}"], open_entry)
        files = get_document_attachment_names(self.ui.model.data_path)
        document_titles = {document[EDocumentFields.ID]: f"{document[EDocumentFields.DESCRIPTION]} vom {document[EDocumentFields.DOCUMENT_DATE]}" for document in self.ui.tab_document.documents}
        self.check_attachments("Dokument", files, document_titles, self.ui.tab_document.open_document)
        for file_name in files:
            if file_name[-8:] not in ids:
                self.add_warnings([f"Dokument-Datei ohne Metadaten: {file_name}"], partial(self.ui.tab_document.open_document_file, file_name[-8:]))
