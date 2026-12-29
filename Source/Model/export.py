"""!
********************************************************************************
@file   export.py
@brief  Generate financial reports and data exports in XLSX and CSV.
********************************************************************************
"""

import os
import logging
import enum
from typing import Any, TYPE_CHECKING
import copy
import csv
from datetime import datetime
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.drawing.image import Image
from openpyxl.utils import get_column_letter
from openpyxl.chart import BarChart, Reference

from Source.version import APP_NAME, APP_DESCRIPTION, __version__, __copyright__
from Source.Util.app_data import get_computer_name
from Source.Util.openpyxl_util import XLSCreator, NUMBER_FORMAT_EUR, NUMBER_FORMAT_PERCENT, NUMBER_FORMAT_DATETIME, \
    NUMBER_FORMAT_EUR_INT, COLOR_YELLOW, COLOR_RED, COLOR_GREEN, COLOR_GREY
from Source.Model.company import LOGO_PNG_PATH, ECompanyFields, COMPANY_ADDRESS_FIELD, COMPANY_BOOKING_FIELD
from Source.Model.data_handler import EReceiptFields, EReceiptGroup, MONTHS_IN_YEAR, \
    DATE_FORMAT_JSON, DATE_TIME_FORMAT, MONTH_NAMES_SHORT, is_date_format, split_vat_rates, round_amount, convert_to_rate, \
    is_ust_receipt, get_relevant_year, get_ust_va_year
if TYPE_CHECKING:
    from Source.Controller.main_window import MainWindow

log = logging.getLogger(__name__)

TOOL_INFO_NAME = "ToolInfo"

GROUP_NAME_UNASSIGNED = "Ohne Kategorie"  # replacement for receipts without category

DATEV_INCOME_FILE = "Rechnungsausgangsbelege.csv"
DATEV_EXPENDITURE_FILE = "Rechnungseingangsbelege.csv"

EUR_INCOME_LINES = {  # line of the EÜR form for each group
    2025: {
        EReceiptGroup.COLLECTED_VAT.value: 17,
        EReceiptGroup.UST_VA.value: 18,
        EReceiptGroup.UST.value: 18
    },
    2026: {
        EReceiptGroup.COLLECTED_VAT.value: 17,
        EReceiptGroup.UST_VA.value: 18,
        EReceiptGroup.UST.value: 18
    }
}
EUR_EXPENDITURE_LINES = {
    2025: {
        EReceiptGroup.PAID_INPUT_TAX.value: 57,
        EReceiptGroup.UST_VA.value: 58,
        EReceiptGroup.UST.value: 58,
        EReceiptGroup.HOMEOFFICE_FLAT_RATE.value: 66,
        EReceiptGroup.TRAVEL_EXPENSES.value: 71
    },
    2026: {
        EReceiptGroup.PAID_INPUT_TAX.value: 58,
        EReceiptGroup.UST_VA.value: 59,
        EReceiptGroup.UST.value: 59,
        EReceiptGroup.HOMEOFFICE_FLAT_RATE.value: 67,
        EReceiptGroup.TRAVEL_EXPENSES.value: 72
    }
}

FONT_SIZE = 11
FONT_SIZE_SMALL = 9
FONT_NAME = "Calibri"


class EReportType(str, enum.Enum):
    """!
    @brief Available tax report and export types (UST-VA, UST, EÜR, GuV, total overview, DATEV).
    """
    UST_VA = "Umsatzsteuer-Voranmeldung"
    UST = "Umsatzsteuererklärung"
    EUR = "Einnahmenüberschussrechnung"
    GUV = "Gewinn- und Verlustrechnung"
    EXPORT_TOTAL = "Übersicht Gesamt"
    DATEV = "DATEV-Export"


class EReportSheet(str, enum.Enum):
    """!
    @brief Worksheet categories within an export report (overview, income, expenditure, etc.).
    """
    OVERVIEW = "Übersicht"
    INCOME = "Einnahmen"
    EXPENDITURE = "Ausgaben"
    UST_PREPAID = "Vorsteuer"


def get_eur_form_year(year: int | None) -> int:
    """!
    @brief Get the year of the EÜR form with known line numbers that fits best to a report.
    @param year : year of the report, None for all years.
    @return the same year if its form is known, otherwise the nearest one. The latest one for all years.
    """
    latest_year = max(EUR_EXPENDITURE_LINES)
    return latest_year if (year is None) else min(max(year, min(EUR_EXPENDITURE_LINES)), latest_year)


class ReportDataError(Exception):
    """!
    @brief A receipt of the report has invalid data. The message is shown to the user.
    """


class ExportReport:
    """!
    @brief Financial report export generator.
    @param ui : main window object.
    @param report_type : report type.
    @param year : fiscal year.
    @param months : list of months to include.
    @param period : period label for display.
    """

    def __init__(self, ui: "MainWindow", report_type: EReportType, year: int | None = None,
                 months: list[int] | None = None, period: str | None = None) -> None:
        self.ui = ui
        self.report_type = report_type
        self.year = year
        self.months = months
        self.period = period
        self.sheet_overview: Worksheet | None = None
        self.income_sum_row = 1
        self.expenditure_sum_row = 1
        self.ust_prepaid_sum_row = 1
        self.income_groups: dict[str, int | float] = {}
        self.expenditure_groups: dict[str, int | float] = {}
        self.income_groups_gross: dict[str, int | float] = {}
        self.expenditure_groups_gross: dict[str, int | float] = {}
        self.income_month: dict[int, int | float] = {}
        self.expenditure_month: dict[int, int | float] = {}
        self.income_year: dict[int, int | float] = {}
        self.expenditure_year: dict[int, int | float] = {}
        self.file_path = ""
        self.income_vat_rate_sum_cells: dict[int | float, tuple[int, int]] = {}  # vat_value: (column_number, row_number)
        self.tax_rates = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.TAX_RATES]
        self.is_small_business = bool(self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.SMALL_BUSINESS_REGULATION])
        self.date_field = self.get_relevant_date_field()
        self.split_income_count = 0  # number of incomes with two tax rates

    def get_relevant_date_field(self) -> EReceiptFields:
        """!
        @brief Get relevant date field based on report type.
        @return receipt date field to use for filtering.
        """
        match self.report_type:
            case EReportType.UST | EReportType.UST_VA:  # for UST is setting in Elster relevant
                agreed_cost = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.AGREED_COST]
                if agreed_cost:  # vereinbarte Entgeld
                    field = EReceiptFields.INVOICE_DATE
                else:  # vereinnahmte Entgeld
                    field = EReceiptFields.PAYMENT_DATE
            case EReportType.EUR:  # for EUR is payment date relevant "Zuflussprinzip"
                field = EReceiptFields.PAYMENT_DATE
            case EReportType.GUV:
                field = EReceiptFields.INVOICE_DATE
            case EReportType.DATEV:  # same date as in the profit report of the company
                is_guv = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.PROFIT_CALCULATION_CAPITAL]
                field = EReceiptFields.INVOICE_DATE if is_guv else EReceiptFields.PAYMENT_DATE
            case _:  # for other use payment date
                field = EReceiptFields.PAYMENT_DATE
        return field

    def get_sheet_date_field(self, sheet_type: EReportSheet) -> EReceiptFields:
        """!
        @brief Get relevant date field of a sheet. The input tax is deductible by invoice date, even if the VAT for incomes is calculated by payment date.
        @param sheet_type : report sheet type.
        @return receipt date field to use for filtering.
        """
        is_input_tax = (self.report_type in (EReportType.UST, EReportType.UST_VA)) and (sheet_type == EReportSheet.EXPENDITURE)
        return EReceiptFields.INVOICE_DATE if is_input_tax else self.date_field

    def is_input_tax_excluded(self, sheet_type: EReportSheet) -> bool:
        """!
        @brief Check if the gross amount is relevant for expenditures, because small businesses can not deduct the input tax.
        @param sheet_type : report sheet type.
        @return True if the input tax is not deductible in this tax report.
        """
        is_tax_report = self.report_type in (EReportType.UST, EReportType.UST_VA, EReportType.EUR, EReportType.GUV)
        return self.is_small_business and is_tax_report and (sheet_type == EReportSheet.EXPENDITURE)

    def is_vat_excluded(self) -> bool:
        """!
        @brief Check if the report only includes net amounts. The VAT does not change the profit of the GuV, neither when it is invoiced nor when it is paid.
               Small businesses have no VAT to exclude.
        @return True if VAT and its payments are not part of the report.
        """
        return (self.report_type == EReportType.GUV) and not self.is_small_business

    def create_xlsx_report(self, file_path: str) -> None:
        """!
        @brief Create xlsx sales report file or CSV for DATEV export.
        @param file_path : path of the report file.
        """
        self.file_path = file_path
        xls_creator = XLSCreator(font_name=FONT_NAME, font_size=FONT_SIZE)
        self.create_overview_sheet(xls_creator)
        self.income_sum_row = self.create_receipt_sheet(xls_creator, EReportSheet.INCOME, self.ui.tab_income.receipts, tab_color=COLOR_GREEN)
        self.expenditure_sum_row = self.create_receipt_sheet(xls_creator, EReportSheet.EXPENDITURE, self.ui.tab_expenditure.receipts, tab_color=COLOR_RED)

        if self.report_type != EReportType.DATEV:
            if self.report_type == EReportType.UST:
                self.ust_prepaid_sum_row = self.create_receipt_sheet(xls_creator, EReportSheet.UST_PREPAID, self.ui.tab_expenditure.receipts,
                                                                     inverted_receipts=self.ui.tab_income.receipts, tab_color=COLOR_YELLOW)

            self.fill_overview_sheet(xls_creator)  # finish overview after other tabs
            self.create_tool_info(xls_creator)

            log.debug("Create File %s", file_path)
            xls_creator.save(filename=file_path)
        else:
            pass  # CSV File already written in function create_receipt_sheet()

    def create_overview_sheet(self, xls_creator: XLSCreator) -> None:
        """!
        @brief Create overview worksheet with company info and period header.
        @param xls_creator : XLS creator instance.
        """
        worksheet = xls_creator.workbook.active
        self.sheet_overview = worksheet
        worksheet.title = EReportSheet.OVERVIEW.value
        worksheet.sheet_properties.tabColor = COLOR_GREY
        xls_creator.set_page_margins(worksheet, left=1.8, right=0.8, top=1.2, bottom=0.8)
        worksheet.column_dimensions["A"].width = 26
        worksheet.column_dimensions["B"].width = 15
        worksheet.column_dimensions["C"].width = 15
        worksheet.column_dimensions["D"].width = 15
        worksheet.column_dimensions["E"].width = 21
        img_path = os.path.join(self.ui.model.data_path, LOGO_PNG_PATH)
        if os.path.exists(img_path):
            img = Image(img_path)
            if img.width <= 150:
                worksheet.add_image(img, "E1")
            else:
                worksheet.add_image(img, "D1")
        company = self.ui.tab_settings.company_data
        company_address = company[COMPANY_ADDRESS_FIELD]
        xls_creator.set_cell(worksheet, 1, 1, company[ECompanyFields.NAME], italic=True, font_size=14)
        xls_creator.set_cell(worksheet, 2, 1, company_address[ECompanyFields.STREET_1])
        xls_creator.set_cell(worksheet, 3, 1, f"{company_address[ECompanyFields.PLZ]} {company_address[ECompanyFields.CITY]}")
        if company[ECompanyFields.TAX_ID]:
            xls_creator.set_cell(worksheet, 4, 1, f"Steuernummer: {company[ECompanyFields.TAX_ID]}")
        xls_creator.set_cell(worksheet, 6, 1, self.report_type.value, bold=True, font_size=24)
        title = "Zeitraum:"
        if self.year is not None:
            title += f" {self.year}"
        if self.period is not None:
            title += f" {self.period}"
        if (self.year is None) and (self.period is None):
            title += " Gesamt"
        xls_creator.set_cell(worksheet, 7, 1, title, bold=True)

    def is_data_relevant(self, data: dict[EReceiptFields, str], sheet_type: EReportSheet) -> bool:
        """!
        @brief Check if a receipt entry is relevant for the current report.
        @param data : receipt data dictionary.
        @param sheet_type : report sheet type.
        @return True if data is relevant for the report.
        """
        if sheet_type == EReportSheet.UST_PREPAID:
            is_relevant = (self.year is not None) and (get_ust_va_year(data) == self.year)
        else:
            date_string = data[self.get_sheet_date_field(sheet_type)]
            if date_string and is_date_format(date_string):  # check date format for invalid data
                data_date = datetime.strptime(date_string, DATE_FORMAT_JSON)
                is_ust_hidden = (self.report_type in (EReportType.UST_VA, EReportType.UST)) or self.is_vat_excluded()
                is_hidden = is_ust_hidden and is_ust_receipt(data)
                if self.year is not None:
                    is_invoice_year = (self.report_type == EReportType.DATEV) and (self.date_field == EReceiptFields.INVOICE_DATE)  # VAT payments are not moved to the year before
                    relevant_year = data_date.year if is_invoice_year else get_relevant_year(data, data_date)
                    is_year_relevant = bool(relevant_year == self.year)
                else:
                    is_year_relevant = True
                if self.months is not None:
                    is_month_relevant = bool(data_date.month in self.months)
                else:
                    is_month_relevant = True
                is_relevant = (not is_hidden) and is_year_relevant and is_month_relevant
            else:
                is_relevant = False
        return is_relevant

    def get_net_amounts(self, entry: dict[EReceiptFields, Any], sheet_type: EReportSheet) -> dict[int | float, float]:
        """!
        @brief Get the net amounts of a receipt for each tax rate. Two tax rates are only relevant for incomes, for expenditures only the total tax is required.
        @param entry : receipt data.
        @param sheet_type : report sheet type.
        @return net amount for each tax rate.
        """
        tax_rates = self.tax_rates if (sheet_type == EReportSheet.INCOME) else []
        return split_vat_rates(entry[EReceiptFields.GROSS_AMOUNT], entry[EReceiptFields.NET_AMOUNT], tax_rates)

    def create_receipt_sheet(self, xls_creator: XLSCreator, sheet_type: EReportSheet, receipt_data: list[dict[EReceiptFields, Any]],
                             inverted_receipts: list[dict[EReceiptFields, Any]] | None = None, tab_color: str | None = None) -> int:
        """!
        @brief Create receipt worksheet with data rows and summary and collect the sums for the overview. For DATEV the CSV file is written here too.
               A ReportDataError is raised if a receipt has invalid data.
        @param xls_creator : XLS creator instance.
        @param sheet_type : report sheet type.
        @param receipt_data : list of receipt data dictionaries.
        @param inverted_receipts : receipts of the other type, their amounts are inverted for the UST prepayments.
        @param tab_color : worksheet tab color.
        @return row number of the sum line.
        """
        sheet_title = sheet_type.value
        worksheet = xls_creator.workbook.create_sheet(sheet_title)
        worksheet.title = sheet_title
        if tab_color is not None:
            worksheet.sheet_properties.tabColor = tab_color
        Worksheet.set_printer_settings(worksheet, paper_size=9, orientation="landscape")
        xls_creator.set_page_margins(worksheet, left=1.5, right=1.5, top=1.0, bottom=1.0)
        worksheet.column_dimensions["A"].width = 10  # INVOICE_DATE
        worksheet.column_dimensions["B"].width = 10  # INVOICE_NUMBER
        worksheet.column_dimensions["C"].width = 18  # TRADE_PARTNER
        worksheet.column_dimensions["D"].width = 18  # DESCRIPTION
        worksheet.column_dimensions["E"].width = 16  # PAYMENT_DATE
        worksheet.column_dimensions["F"].width = 4  # CASH
        worksheet.column_dimensions["G"].width = 10  # GROUP
        worksheet.column_dimensions["H"].width = 17  # COMMENT
        worksheet.column_dimensions["I"].width = 17  # DELIVERY_DATE
        worksheet.column_dimensions["J"].width = 14  # GROSS_AMOUNT
        worksheet.column_dimensions["K"].width = 14  # NET_AMOUNT
        worksheet.column_dimensions["L"].width = 14  # USt (calculated)
        worksheet.column_dimensions["M"].width = 6  # % USt (calculated)
        worksheet.column_dimensions["N"].width = 36  # ID

        if self.report_type != EReportType.EXPORT_TOTAL:
            worksheet.column_dimensions["H"].hidden = True  # COMMENT
            worksheet.column_dimensions["I"].hidden = True  # DELIVERY_DATE
            worksheet.column_dimensions["N"].hidden = True  # ID

        datev_rows = [["Datum", "Belegnummer", "Handelspartner", "Beschreibung", "Bezahlt", "Kategorie", "Netto", "Brutto"]]

        xls_creator.set_cell(worksheet, 1, 1, sheet_title, bold=True, font_size=28)

        records = [(entry, False) for entry in copy.deepcopy(receipt_data)]
        if inverted_receipts is not None:  # only for UST prepayments not None
            records += [(entry, True) for entry in copy.deepcopy(inverted_receipts)]

        # Get relevant data
        date_field = self.get_sheet_date_field(sheet_type)
        vat_rate_breakdown: dict[float | int, float | int] = {}
        for tax_rate in self.tax_rates:
            vat_rate_breakdown[tax_rate] = 0
        relevant_data = []
        for entry, is_inverted in records:
            if (self.report_type == EReportType.EXPORT_TOTAL) or self.is_data_relevant(entry, sheet_type):
                if not all(isinstance(entry[field], (int, float)) for field in (EReceiptFields.GROSS_AMOUNT, EReceiptFields.NET_AMOUNT)):
                    parts = [entry[field] for field in (EReceiptFields.INVOICE_DATE, EReceiptFields.TRADE_PARTNER, EReceiptFields.DESCRIPTION) if entry[field]]
                    raise ReportDataError(f"Beleg ohne gültigen Betrag: {', '.join(parts)}")
                if entry[date_field] and not is_date_format(entry[date_field]):
                    parts = [entry[field] for field in (EReceiptFields.INVOICE_NUMBER, EReceiptFields.TRADE_PARTNER, EReceiptFields.DESCRIPTION) if entry[field]]
                    raise ReportDataError(f"Beleg mit ungültigem Datum \"{entry[date_field]}\": {', '.join(parts)}")
                if is_inverted:
                    entry[EReceiptFields.GROSS_AMOUNT] = -entry[EReceiptFields.GROSS_AMOUNT]
                    entry[EReceiptFields.NET_AMOUNT] = -entry[EReceiptFields.NET_AMOUNT]
                if self.is_input_tax_excluded(sheet_type):
                    entry[EReceiptFields.NET_AMOUNT] = entry[EReceiptFields.GROSS_AMOUNT]
                relevant_data.append(entry)
                # Vat Rate breakdown
                for vat_rate in self.get_net_amounts(entry, sheet_type):
                    vat_rate_breakdown[vat_rate] = 0  # create empty vat to know present rates for sort
        vat_rate_breakdown_sorted = dict(sorted(vat_rate_breakdown.items(), key=lambda item: item[0], reverse=True))

        relevant_data.sort(key=lambda e: datetime.strptime(e[date_field], DATE_FORMAT_JSON) if e[date_field] else datetime.min)

        receipt_idx = 0
        row = receipt_idx
        for entry in relevant_data:
            row = receipt_idx + 3
            xls_creator.set_cell(worksheet, row, 1, entry[EReceiptFields.INVOICE_DATE], number_format=NUMBER_FORMAT_DATETIME)
            xls_creator.set_cell(worksheet, row, 2, entry[EReceiptFields.INVOICE_NUMBER])
            xls_creator.set_cell(worksheet, row, 3, entry[EReceiptFields.TRADE_PARTNER])
            xls_creator.set_cell(worksheet, row, 4, entry[EReceiptFields.DESCRIPTION])
            xls_creator.set_cell(worksheet, row, 5, entry[EReceiptFields.PAYMENT_DATE], number_format=NUMBER_FORMAT_DATETIME)
            if entry[EReceiptFields.CASH]:
                xls_creator.set_cell(worksheet, row, 6, "X")
            xls_creator.set_cell(worksheet, row, 7, entry[EReceiptFields.GROUP])
            xls_creator.set_cell(worksheet, row, 8, entry[EReceiptFields.COMMENT])
            xls_creator.set_cell(worksheet, row, 9, entry[EReceiptFields.DELIVERY_DATE])
            xls_creator.set_cell(worksheet, row, 10, entry[EReceiptFields.GROSS_AMOUNT], number_format=NUMBER_FORMAT_EUR)
            xls_creator.set_cell(worksheet, row, 11, entry[EReceiptFields.NET_AMOUNT], number_format=NUMBER_FORMAT_EUR)
            xls_creator.set_cell(worksheet, row, 12, f"=(J{row}-K{row})", number_format=NUMBER_FORMAT_EUR, is_formula=True)
            xls_creator.set_cell(worksheet, row, 13, f"=(IF(K{row}=0, 0, (J{row}/K{row})-1))", number_format=NUMBER_FORMAT_PERCENT, is_formula=True)
            xls_creator.set_cell(worksheet, row, 14, entry[EReceiptFields.ID])
            # Vat Rate breakdown
            if sheet_type in [EReportSheet.INCOME, EReportSheet.EXPENDITURE]:
                net_amounts = self.get_net_amounts(entry, sheet_type)
                remaining_tax = entry[EReceiptFields.GROSS_AMOUNT] - entry[EReceiptFields.NET_AMOUNT]
                if len(net_amounts) > 1:
                    self.split_income_count += 1
                for idx, (vat_rate, net_amount) in enumerate(net_amounts.items(), start=1):
                    is_last = idx == len(net_amounts)
                    tax_amount = remaining_tax if is_last else round_amount(net_amount * vat_rate / 100)
                    remaining_tax = round(remaining_tax - tax_amount, 2)
                    vat_rate_breakdown_sorted[vat_rate] = vat_rate_breakdown_sorted.get(vat_rate, 0) + net_amount
                    vat_column = 15 + (2 * list(vat_rate_breakdown_sorted.keys()).index(vat_rate))
                    xls_creator.set_cell(worksheet, row, vat_column, net_amount, number_format=NUMBER_FORMAT_EUR)
                    xls_creator.set_cell(worksheet, row, vat_column + 1, tax_amount, number_format=NUMBER_FORMAT_EUR)
            receipt_idx += 1
            # add group data with gross values for total export (independent of date, missing data possible)
            if self.report_type == EReportType.EXPORT_TOTAL:
                group = entry[EReceiptFields.GROUP] or GROUP_NAME_UNASSIGNED
                match sheet_type:
                    case EReportSheet.INCOME:
                        self.income_groups_gross[group] = self.income_groups_gross.get(group, 0) + entry[EReceiptFields.GROSS_AMOUNT]
                    case EReportSheet.EXPENDITURE:
                        self.expenditure_groups_gross[group] = self.expenditure_groups_gross.get(group, 0) + entry[EReceiptFields.GROSS_AMOUNT]
            # add group, month and year data for EÜR, GuV and total export
            if self.report_type in [EReportType.EUR, EReportType.GUV, EReportType.EXPORT_TOTAL]:
                if entry[self.date_field]:  # missing data for total export possible
                    group = entry[EReceiptFields.GROUP] or GROUP_NAME_UNASSIGNED
                    data_date = datetime.strptime(entry[self.date_field], DATE_FORMAT_JSON)
                    month = data_date.month if (data_date.year == self.year) else 12
                    year = get_relevant_year(entry, data_date)
                    month_amount = entry[EReceiptFields.NET_AMOUNT if self.is_vat_excluded() else EReceiptFields.GROSS_AMOUNT]
                    match sheet_type:
                        case EReportSheet.INCOME:
                            if self.report_type in [EReportType.EUR, EReportType.GUV]:
                                self.income_groups[group] = self.income_groups.get(group, 0) + entry[EReceiptFields.NET_AMOUNT]
                                self.income_month[month] = self.income_month.get(month, 0) + month_amount
                            if self.report_type == EReportType.EXPORT_TOTAL:
                                self.income_year[year] = self.income_year.get(year, 0) + entry[EReceiptFields.GROSS_AMOUNT]
                        case EReportSheet.EXPENDITURE:
                            if self.report_type in [EReportType.EUR, EReportType.GUV]:
                                self.expenditure_groups[group] = self.expenditure_groups.get(group, 0) + entry[EReceiptFields.NET_AMOUNT]
                                self.expenditure_month[month] = self.expenditure_month.get(month, 0) + month_amount
                            if self.report_type == EReportType.EXPORT_TOTAL:
                                self.expenditure_year[year] = self.expenditure_year.get(year, 0) + entry[EReceiptFields.GROSS_AMOUNT]
            # set data for CSV export
            if self.report_type == EReportType.DATEV:
                # use only first word of group if is number
                group = entry[EReceiptFields.GROUP]
                words = group.split()
                if words and words[0].isdigit():
                    group = words[0]
                row_data = [
                    entry[EReceiptFields.INVOICE_DATE],  # Datum
                    entry[EReceiptFields.INVOICE_NUMBER],  # Belegnummer
                    entry[EReceiptFields.TRADE_PARTNER],  # Handelspartner
                    entry[EReceiptFields.DESCRIPTION],  # Beschreibung
                    entry[EReceiptFields.PAYMENT_DATE],  # Bezahlt
                    group,  # Kategorie
                    f"{entry[EReceiptFields.NET_AMOUNT]:.2f}".replace(".", ","),  # Netto
                    f"{entry[EReceiptFields.GROSS_AMOUNT]:.2f}".replace(".", ","),  # Brutto
                ]
                datev_rows.append(row_data)

        if receipt_idx == 0:  # set correct row if no data
            receipt_idx = 1
            row = receipt_idx + 2

        # set title after iterate over entry for known column because vat rate breakdown
        header = ["Datum", "Re-Nr.", "Handelspartner", "Beschreibung", "Zahlungsdatum", "Bar", "Kategorie", "Kommentar", "Lieferzeitraum", "Brutto", "Netto", "USt.", "% USt.", "ID"]
        if sheet_type in [EReportSheet.INCOME, EReportSheet.EXPENDITURE]:
            group_letter_start = get_column_letter(len(header) + 1)
            for vat_rate in vat_rate_breakdown_sorted:
                net_column = len(header) + 1
                net_letter = get_column_letter(net_column)
                tax_column = net_column + 1
                tax_letter = get_column_letter(tax_column)
                worksheet.column_dimensions[net_letter].width = 20
                worksheet.column_dimensions[tax_letter].width = 20
                worksheet.merge_cells(f"{net_letter}1:{tax_letter}1")
                xls_creator.set_cell(worksheet, 1, net_column, f"Steuersatz {convert_to_rate(vat_rate)}", bold=True, italic=True, align="center", align_vert="bottom")
                header += [f"Grundbetrag zu {convert_to_rate(vat_rate)}", f"Steuerbetrag zu {convert_to_rate(vat_rate)}"]
                if sheet_type == EReportSheet.INCOME:
                    self.income_vat_rate_sum_cells[vat_rate] = (net_column, row + 1)
            if vat_rate_breakdown_sorted:
                worksheet.column_dimensions.group(group_letter_start, tax_letter, hidden=True)
        for i, title in enumerate(header):
            xls_creator.set_cell(worksheet, 2, i + 1, title, bold=True)

        if self.report_type == EReportType.DATEV:
            datev_file_name = None
            export_dir = os.path.dirname(self.file_path)
            match sheet_type:
                case EReportSheet.INCOME:  # outgoing invoices
                    datev_file_name = f"{export_dir}/{DATEV_INCOME_FILE}"
                case EReportSheet.EXPENDITURE:  # incoming invoices
                    datev_file_name = f"{export_dir}/{DATEV_EXPENDITURE_FILE}"
            if datev_file_name is not None:
                with open(datev_file_name, mode="w", encoding="utf-8-sig", newline="") as file:  # utf-8-sig for umlauts
                    writer = csv.writer(file, delimiter=";")
                    for datev_entry in datev_rows:
                        writer.writerow(datev_entry)
        xls_creator.set_table(worksheet, max_col=len(header), max_row=receipt_idx + 2, min_col=1, min_row=2)

        row += 1
        sum_line = [""] * len(header)
        sum_line[0] = "Summe"
        sum_line[9] = f"=SUM({sheet_title}[Brutto])"
        sum_line[10] = f"=SUM({sheet_title}[Netto])"
        sum_line[11] = f"=SUM({sheet_title}[USt.])"
        if len(sum_line) > 14:
            for column in range(14, len(sum_line)):  # cell range because the column names may contain a comma
                column_letter = get_column_letter(column + 1)
                sum_line[column] = f"=SUM({column_letter}3:{column_letter}{receipt_idx + 2})"
        for i, title in enumerate(sum_line):
            xls_creator.set_cell(worksheet, row, i + 1, title, bold=True, number_format=NUMBER_FORMAT_EUR, fill_color=COLOR_YELLOW, is_formula=True)

        return row

    def add_group_breakdown_to_overview_sheet(self, xls_creator: XLSCreator, worksheet: Worksheet, row: int, title: str,
                                              groups: dict[str, int | float]) -> int:
        """!
        @brief Write a category breakdown block with gross sums to the overview sheet.
        @param xls_creator : XLS creator instance.
        @param worksheet : overview worksheet.
        @param row : first row to write.
        @param title : title of the breakdown block.
        @param groups : gross sum per category.
        @return row number of the written sum line.
        """
        xls_creator.set_cell(worksheet, row, 1, f"{title} nach Kategorie", bold=True)
        xls_creator.set_cell(worksheet, row, 2, "Brutto", bold=True)
        row += 1
        start_row = row
        groups_sorted = dict(sorted(groups.items(), key=lambda item: item[0].lower()))
        for group, gross_amount in groups_sorted.items():
            xls_creator.set_cell(worksheet, row, 1, group)
            xls_creator.set_cell(worksheet, row, 2, gross_amount, number_format=NUMBER_FORMAT_EUR)
            row += 1
        xls_creator.set_cell(worksheet, row, 1, "Summe", bold=True)
        group_sum = f"=SUM(B{start_row}:B{row - 1})" if groups_sorted else 0
        xls_creator.set_cell(worksheet, row, 2, group_sum, bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)
        return row

    def fill_overview_sheet(self, xls_creator: XLSCreator) -> None:
        """!
        @brief Write the results of the report to the overview sheet: tax for UST, profit for EÜR and GuV, otherwise the sums. Charts are added except for UST.
        @param xls_creator : XLS creator instance.
        """
        assert self.sheet_overview is not None
        worksheet = self.sheet_overview
        row = 9
        match self.report_type:
            case EReportType.UST_VA | EReportType.UST:
                sum_column = 5
                sum_column_letter = get_column_letter(sum_column)
                xls_creator.set_cell(worksheet, row, 1, "Art der Besteuerung:")
                agreed_cost = self.ui.tab_settings.company_data[COMPANY_BOOKING_FIELD][ECompanyFields.AGREED_COST]
                tax_method = "Soll-Versteuerung (bei Rechnungsstellung)" if agreed_cost else "Ist-Versteuerung (bei Eingang der Zahlung)"
                if self.is_small_business:
                    tax_method = "Kleinunternehmer (§ 19 UStG), kein Vorsteuerabzug"
                xls_creator.set_cell(worksheet, row, 2, tax_method)
                row += 2
                # income
                xls_creator.set_cell(worksheet, row, 1, "Steuerpflichtige Umsätze", underline="single")
                xls_creator.set_cell(worksheet, row, sum_column - 2, "Bemessungsgrundlage")
                xls_creator.set_cell(worksheet, row, sum_column, "Steuer")
                tax_sum_row_start = row + 1
                for vat_rate, cell_position in self.income_vat_rate_sum_cells.items():
                    column_number, row_number = cell_position
                    row += 1
                    tax_sum_row_end = row
                    net_value_cell = f"{get_column_letter(column_number)}{row_number}"
                    xls_creator.set_cell(worksheet, row, 1, f"zum Steuersatz von {convert_to_rate(vat_rate)}")
                    xls_creator.set_cell(worksheet, row, sum_column - 1, f"=TRUNC(ROUND({EReportSheet.INCOME.value}!{net_value_cell},2))", number_format=NUMBER_FORMAT_EUR_INT, is_formula=True)
                    net_col_letter = get_column_letter(sum_column - 1)
                    xls_creator.set_cell(worksheet, row, sum_column, f"={net_col_letter}{row}*{vat_rate}/100", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                if self.split_income_count:
                    xls_creator.set_cell(worksheet, row + 1, 1, f"Auf zwei Steuersätze aufgeteilte Einnahmen: {self.split_income_count}", italic=True, font_size=FONT_SIZE_SMALL)
                # input tax
                row += 2
                xls_creator.set_cell(worksheet, row, 1, "Abziehbare Vorsteuerbeträge", underline="single")
                row += 1
                input_tax_row = row
                xls_creator.set_cell(worksheet, row, 1, "Vorsteuerbeträge aus Rechnungen von anderen Unternehmern")
                xls_creator.set_cell(worksheet, row, sum_column, f"={EReportSheet.EXPENDITURE.value}!L{self.expenditure_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                # pre pay
                tax_name = "Umsatzsteuer-Vorauszahlung / Überschuss (Steuer)" if (self.report_type == EReportType.UST_VA) else "Umsatzsteuer"
                row += 2
                ust_row = row
                is_ust_va = self.report_type == EReportType.UST_VA
                xls_creator.set_cell(worksheet, row, 1, tax_name, bold=is_ust_va)
                xls_creator.set_cell(worksheet, row, sum_column,
                                     f"=SUM({sum_column_letter}{tax_sum_row_start}:{sum_column_letter}{tax_sum_row_end})-{sum_column_letter}{input_tax_row}",
                                     number_format=NUMBER_FORMAT_EUR, bold=is_ust_va, is_formula=True)
                if self.report_type == EReportType.UST:
                    row += 2
                    ust_prepaid_row = row
                    xls_creator.set_cell(worksheet, row, 1, "Bereits entrichtete Umsatzsteuer-Vorauszahlungen")
                    xls_creator.set_cell(worksheet, row, sum_column, f"={EReportSheet.UST_PREPAID.value}!J{self.ust_prepaid_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                    row += 2
                    xls_creator.set_cell(worksheet, row, 1, "Noch an die Finanzkasse zu entrichten", bold=True)
                    xls_creator.set_cell(worksheet, row, sum_column, f"=({sum_column_letter}{ust_row}-{sum_column_letter}{ust_prepaid_row})",
                                         number_format=NUMBER_FORMAT_EUR, bold=True, is_formula=True)
            case EReportType.EUR | EReportType.GUV:
                sum_column = 3
                sum_column_letter = get_column_letter(sum_column)
                special_groups = [EReceiptGroup.UST_VA, EReceiptGroup.UST]  # write special groups at end
                form_line_column = sum_column + 1
                form_year = get_eur_form_year(self.year)
                income_form_lines = EUR_INCOME_LINES[form_year]
                expenditure_form_lines = EUR_EXPENDITURE_LINES[form_year]
                if self.report_type == EReportType.EUR:
                    xls_creator.set_cell(worksheet, row, form_line_column, f"Anlage EÜR {form_year} Zeile", align="right", font_size=FONT_SIZE_SMALL)
                # income
                xls_creator.set_cell(worksheet, row, 1, "1. Betriebseinnahmen (einschl. steuerfreier Betriebseinnahmen)", bold=True)
                row += 1
                start_row = row
                income_groups_sorted = dict(sorted(self.income_groups.items(), key=lambda item: (item[0] in special_groups, item[0].lower())))
                for income_group, income_net in income_groups_sorted.items():
                    xls_creator.set_cell(worksheet, row, 1, income_group)
                    xls_creator.set_cell(worksheet, row, sum_column, income_net, number_format=NUMBER_FORMAT_EUR)
                    if self.report_type == EReportType.EUR and income_group in income_form_lines:
                        xls_creator.set_cell(worksheet, row, form_line_column, income_form_lines[income_group], align="right", font_size=FONT_SIZE_SMALL)
                    row += 1
                if not self.is_vat_excluded():
                    xls_creator.set_cell(worksheet, row, 1, EReceiptGroup.COLLECTED_VAT.value)
                    xls_creator.set_cell(worksheet, row, sum_column, f"={EReportSheet.INCOME.value}!L{self.income_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                    if self.report_type == EReportType.EUR:
                        xls_creator.set_cell(worksheet, row, form_line_column, income_form_lines[EReceiptGroup.COLLECTED_VAT.value], align="right", font_size=FONT_SIZE_SMALL)
                    row += 1
                income_sum_overview_row = row
                income_sum = f"=SUM({sum_column_letter}{start_row}:{sum_column_letter}{row - 1})" if (row > start_row) else 0  # the sum must not include itself
                xls_creator.set_cell(worksheet, row, 1, "Summe", bold=True)
                xls_creator.set_cell(worksheet, row, sum_column, income_sum, bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)
                # expenditure
                row += 2
                xls_creator.set_cell(worksheet, row, 1, "2. Betriebsausgaben (einschl. auf steuerfreie Betriebseinnahmen entfallende Betriebsausgaben)", bold=True)
                row += 1
                start_row = row
                expenditure_groups_sorted = dict(sorted(self.expenditure_groups.items(), key=lambda item: (item[0] in special_groups, item[0].lower())))
                for expenditure_group, expenditure_net in expenditure_groups_sorted.items():
                    xls_creator.set_cell(worksheet, row, 1, expenditure_group)
                    xls_creator.set_cell(worksheet, row, sum_column, expenditure_net, number_format=NUMBER_FORMAT_EUR)
                    if self.report_type == EReportType.EUR and expenditure_group in expenditure_form_lines:
                        xls_creator.set_cell(worksheet, row, form_line_column, expenditure_form_lines[expenditure_group], align="right", font_size=FONT_SIZE_SMALL)
                    row += 1
                if not self.is_vat_excluded():
                    xls_creator.set_cell(worksheet, row, 1, EReceiptGroup.PAID_INPUT_TAX.value)
                    xls_creator.set_cell(worksheet, row, sum_column, f"={EReportSheet.EXPENDITURE.value}!L{self.expenditure_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                    if self.report_type == EReportType.EUR:
                        xls_creator.set_cell(worksheet, row, form_line_column, expenditure_form_lines[EReceiptGroup.PAID_INPUT_TAX.value], align="right", font_size=FONT_SIZE_SMALL)
                    row += 1
                expenditure_sum_overview_row = row
                expenditure_sum = f"=SUM({sum_column_letter}{start_row}:{sum_column_letter}{row - 1})" if (row > start_row) else 0  # the sum must not include itself
                xls_creator.set_cell(worksheet, row, 1, "Summe", bold=True)
                xls_creator.set_cell(worksheet, row, sum_column, expenditure_sum, bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)
                # profit
                row += 2
                xls_creator.set_cell(worksheet, row, 1, "3. Ermittlung des Gewinns", bold=True)
                row += 1
                xls_creator.set_cell(worksheet, row, 1, "Summe", bold=True)
                xls_creator.set_cell(worksheet, row, sum_column, f"={sum_column_letter}{income_sum_overview_row}-{sum_column_letter}{expenditure_sum_overview_row}",
                                     bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)

                # create chart with monthly data
                row += 3
                xls_creator.set_cell(worksheet, row, 1, "Monat")
                xls_creator.set_cell(worksheet, row, 2, "Einnahmen")
                xls_creator.set_cell(worksheet, row, 3, "Ausgaben")
                xls_creator.set_cell(worksheet, row, 4, "Differenz")
                row += 1
                for month in range(MONTHS_IN_YEAR):
                    xls_creator.set_cell(worksheet, row + month, 1, MONTH_NAMES_SHORT[month])
                    income_month_sum = self.income_month.get(month + 1, 0)
                    xls_creator.set_cell(worksheet, row + month, 2, income_month_sum, number_format=NUMBER_FORMAT_EUR)
                    expenditure_month_sum = - self.expenditure_month.get(month + 1, 0)  # use negative for diagram view
                    xls_creator.set_cell(worksheet, row + month, 3, expenditure_month_sum, number_format=NUMBER_FORMAT_EUR)
                    xls_creator.set_cell(worksheet, row + month, 4, f"=B{row + month}+C{row + month}", number_format=NUMBER_FORMAT_EUR, is_formula=True)

                chart = BarChart()
                chart.type = "col"
                chart.style = 10
                chart.title = self.report_type.value
                if chart.x_axis is not None:
                    chart.x_axis.title = "Monat"
                if chart.y_axis is not None:
                    chart.y_axis.title = "Summe"
                chart.height = 10
                chart.width = 17.5
                chart.legend = None

                month_data = Reference(worksheet, min_col=1, min_row=row, max_row=row + 11, max_col=1)

                income_data = Reference(worksheet, min_col=2, min_row=row, max_row=row + 11, max_col=2)
                chart.add_data(income_data, titles_from_data=False)

                expenditure_data = Reference(worksheet, min_col=3, min_row=row, max_row=row + 11, max_col=3)
                chart.add_data(expenditure_data, titles_from_data=False)

                # set color
                income_series = chart.series[0]
                income_series.graphicalProperties.solidFill = COLOR_GREEN
                expenditure_series = chart.series[1]
                expenditure_series.graphicalProperties.solidFill = COLOR_RED

                chart.set_categories(month_data)
                chart.shape = 4
                worksheet.add_chart(chart, f"A{row + 12}")
            case _:
                xls_creator.set_cell(worksheet, row, 2, "Brutto")
                xls_creator.set_cell(worksheet, row, 3, "Netto")
                xls_creator.set_cell(worksheet, row, 4, "Steuer")
                row += 1
                income_row = row
                xls_creator.set_cell(worksheet, row, 1, EReportSheet.INCOME.value)
                xls_creator.set_cell(worksheet, row, 2, f"={EReportSheet.INCOME.value}!J{self.income_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                xls_creator.set_cell(worksheet, row, 3, f"={EReportSheet.INCOME.value}!K{self.income_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                xls_creator.set_cell(worksheet, row, 4, f"={EReportSheet.INCOME.value}!L{self.income_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                row += 1
                expenditure_row = row
                xls_creator.set_cell(worksheet, row, 1, EReportSheet.EXPENDITURE.value)
                xls_creator.set_cell(worksheet, row, 2, f"={EReportSheet.EXPENDITURE.value}!J{self.expenditure_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                xls_creator.set_cell(worksheet, row, 3, f"={EReportSheet.EXPENDITURE.value}!K{self.expenditure_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                xls_creator.set_cell(worksheet, row, 4, f"={EReportSheet.EXPENDITURE.value}!L{self.expenditure_sum_row}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                row += 1
                xls_creator.set_cell(worksheet, row, 1, "Differenz", bold=True)
                xls_creator.set_cell(worksheet, row, 2, f"=B{income_row}-B{expenditure_row}", bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)
                xls_creator.set_cell(worksheet, row, 3, f"=C{income_row}-C{expenditure_row}", bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)
                xls_creator.set_cell(worksheet, row, 4, f"=D{income_row}-D{expenditure_row}", bold=True, number_format=NUMBER_FORMAT_EUR, is_formula=True)

                # breakdown per category with gross values
                if self.income_groups_gross or self.expenditure_groups_gross:
                    row += 2
                    row = self.add_group_breakdown_to_overview_sheet(xls_creator, worksheet, row, EReportSheet.INCOME.value, self.income_groups_gross)
                    row += 2
                    row = self.add_group_breakdown_to_overview_sheet(xls_creator, worksheet, row, EReportSheet.EXPENDITURE.value, self.expenditure_groups_gross)

                # create chart with year data
                if self.income_year or self.expenditure_year:
                    row += 3
                    xls_creator.set_cell(worksheet, row, 1, "Jahr")
                    xls_creator.set_cell(worksheet, row, 2, "Einnahmen")
                    xls_creator.set_cell(worksheet, row, 3, "Ausgaben")
                    xls_creator.set_cell(worksheet, row, 4, "Differenz")
                    row += 1
                    income_min_year = min(self.income_year.keys()) if self.income_year else None
                    expenditure_min_year = min(self.expenditure_year.keys()) if self.expenditure_year else None
                    if income_min_year is None:
                        income_min_year = expenditure_min_year
                    if expenditure_min_year is None:
                        expenditure_min_year = income_min_year
                    assert income_min_year is not None and expenditure_min_year is not None
                    income_max_year = max(self.income_year.keys()) if self.income_year else income_min_year
                    expenditure_max_year = max(self.expenditure_year.keys()) if self.expenditure_year else expenditure_min_year
                    min_year = min(income_min_year, expenditure_min_year)
                    max_year = max(income_max_year, expenditure_max_year)
                    year_idx = 0
                    for year in range(min_year, max_year + 1):
                        xls_creator.set_cell(worksheet, row + year_idx, 1, year)
                        income_year_sum = self.income_year.get(year, 0)
                        xls_creator.set_cell(worksheet, row + year_idx, 2, income_year_sum, number_format=NUMBER_FORMAT_EUR)
                        expenditure_year_sum = - self.expenditure_year.get(year, 0)  # use negative for diagram view
                        xls_creator.set_cell(worksheet, row + year_idx, 3, expenditure_year_sum, number_format=NUMBER_FORMAT_EUR)
                        xls_creator.set_cell(worksheet, row + year_idx, 4, f"=B{row + year_idx}+C{row + year_idx}", number_format=NUMBER_FORMAT_EUR, is_formula=True)
                        year_idx += 1

                    chart = BarChart()
                    chart.type = "col"
                    chart.style = 10
                    chart.title = self.report_type.value
                    if chart.x_axis is not None:
                        chart.x_axis.title = "Jahr"
                    if chart.y_axis is not None:
                        chart.y_axis.title = "Summe"
                    chart.height = 15
                    chart.width = 30
                    chart.legend = None

                    year_data = Reference(worksheet, min_col=1, min_row=row, max_row=row + year_idx - 1, max_col=1)

                    income_data = Reference(worksheet, min_col=2, min_row=row, max_row=row + year_idx - 1, max_col=2)
                    chart.add_data(income_data, titles_from_data=False)

                    expenditure_data = Reference(worksheet, min_col=3, min_row=row, max_row=row + year_idx - 1, max_col=3)
                    chart.add_data(expenditure_data, titles_from_data=False)

                    # set color
                    income_series = chart.series[0]
                    income_series.graphicalProperties.solidFill = COLOR_GREEN
                    expenditure_series = chart.series[1]
                    expenditure_series.graphicalProperties.solidFill = COLOR_RED

                    chart.set_categories(year_data)
                    chart.shape = 4
                    worksheet.add_chart(chart, f"A{row + year_idx}")

    def create_tool_info(self, xls_creator: XLSCreator) -> None:
        """!
        @brief Write a hidden sheet with application version and creation timestamp.
        @param xls_creator : XLS workbook builder instance.
        """
        ws = xls_creator.workbook.create_sheet(TOOL_INFO_NAME)
        ws.sheet_state = "hidden"
        create_time = datetime.now().strftime(DATE_TIME_FORMAT)
        xls_creator.set_cell(ws, 1, 1, f"This export was generated on {create_time} with:")
        xls_creator.set_cell(ws, 3, 1, APP_NAME, bold=True)
        xls_creator.set_cell(ws, 4, 1, APP_DESCRIPTION)
        xls_creator.set_cell(ws, 5, 1, f"Version: {__version__}")
        xls_creator.set_cell(ws, 6, 1, __copyright__)
        xls_creator.set_cell(ws, 8, 1, f"Device name: {get_computer_name()}")
        ws.column_dimensions["A"].width = 55
