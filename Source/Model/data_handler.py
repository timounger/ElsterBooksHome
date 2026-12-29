"""!
********************************************************************************
@file   data_handler.py
@brief  Core data handling, JSON file operations, and data validation utilities.
********************************************************************************
"""

# autopep8: off
import os
import errno
import json
import logging
import enum
import uuid
import shutil
import tempfile
import copy
from functools import cache, lru_cache
from typing import Any
from pathlib import Path
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import subprocess
from subprocess import CompletedProcess
import re
import pymupdf  # PyMuPDF

from Source.version import APP_NAME
from Source.Util.text_util import remove_control_chars_from_data, remove_control_chars
from Source.Util.app_data import ICON_CIRCLE_GREEN, ICON_CIRCLE_RED, ICON_CIRCLE_ORANGE, ICON_CIRCLE_WHITE, \
    DATA_PATH, TOOLS_FOLDER, run_subprocess, open_subprocess, GIT_REPO_PATH, \
    FONT_LIBERATION_SANS_REGULAR, FONT_LIBERATION_SANS_BOLD, FONT_LIBERATION_SANS_ITALIC, FONT_LIBERATION_SANS_BOLD_ITALIC
# autopep8: on

log = logging.getLogger(__name__)

###########################
##      Tools Paths      ##
###########################

# GIT
PORTABLE_GIT_EXE = os.path.abspath(f"{TOOLS_FOLDER}/PortableGit/bin/git.exe")
# Only valid for the called command: readable umlauts in file names and access to the data folder if it belongs to another Windows user, e.g. on a USB stick
GIT_OPTIONS = ["-c", "core.quotepath=off", "-c", "safe.directory=*"]
WIN_ERROR_NO_PROGRAM = 1155  # Windows error code if no program is assigned to a file type
GIT_REMOTE = "origin"  # name of the remote repository

# Tortoise GIT
TORTOISE_GIT_EXE = os.path.abspath(f"{TOOLS_FOLDER}/TortoiseGit/bin/TortoiseGitProc.exe")

# LibreOffice
LIBRE_OFFICE_EXE = f"{TOOLS_FOLDER}/LibreOfficePortable/App/libreoffice/program/soffice.exe"
LIBRE_OFFICE_FONT_FOLDER = "../share/fonts/truetype"  # relative to the folder of the executable
INVOICE_FONTS = [FONT_LIBERATION_SANS_REGULAR, FONT_LIBERATION_SANS_BOLD, FONT_LIBERATION_SANS_ITALIC, FONT_LIBERATION_SANS_BOLD_ITALIC]


def get_libre_office_path() -> str:
    """!
    @brief Get LibreOffice executable path.
    @return LibreOffice executable path or empty string if not found.
    """
    exe_path = LIBRE_OFFICE_EXE
    if not os.path.isfile(exe_path):
        exe_path = ""  # use invalid path if not exists or invalid
    return exe_path


###########################
##     Receipt data      ##
###########################

JSON_VERSION_RECEIPT = "01.00.00"
# metadata fields filled by the exporter and not by the dialogs; ignored when detecting changes, required in each data file
JSON_META_FIELDS = ("json_type", "json_version", "id")
FILE_CACHE_SIZE = 50000  # number of data files whose content is kept in memory

MAX_FILE_TITLE_LENGTH = 100  # Windows only allows 260 characters for the complete path
TEMP_TYPE = ".tmp"  # added to the file name while a file is written
MIN_PRICE_DECIMALS = 2
MAX_PRICE_DECIMALS = 6  # a net unit price can require more decimals to get the correct gross total
COUNTRY_GERMANY = "DE"  # default country, code of the list COUNTRY_CODE
CURRENCY_EURO = "EUR"  # default currency, code of the list CURRENCY
FORMER_TAX_RATES = (16, 5)  # valid in the second half of 2020
MIN_SPLIT_AMOUNT = 1.0  # smaller net amounts of a second tax rate are caused by rounding

PDF_TYPE = ".pdf"
XML_TYPE = ".xml"
JSON_TYPE = ".json"
JSON_FILE_TYPES = "JSON-Dateien (*.json)"
PDF_FILE_TYPES = "PDF-Dateien (*.pdf)"
EXCEL_FILE_TYPES = "Excel-Dateien (*.xlsx *.xlsm)"
INVOICE_FILE_TYPES = "PDF- und XML-Dateien (*.pdf *.xml)"
INVOICE_TEMPLATE_FILE_TYPES = "PDF-, XML- und JSON-Dateien (*.pdf *.xml *.json)"
IMAGE_FILE_TYPES = "Bilder (*.png *.jpg *.jpeg *.bmp *.gif)"
COMPANY_LOGO_TYPES = "Bilder (*.png)"
INVOICE_FILE_EXTENSIONS = [PDF_TYPE, XML_TYPE]
AMOUNT_TOLERANCE = 0.02  # amounts may differ by one cent because of rounding, so the difference must be less than 2 cents
FILE_TIME_TOLERANCE = 0.1  # in seconds, file times are less precise than the system time
QT_DATE_FORMAT = "dd.MM.yyyy"
DATE_FORMAT_JSON = "%d.%m.%Y"
FILE_DATE_PATTERN = re.compile(  # date at the beginning of a file name: 2026_03_05, 2026-03-05, 20260305 or 05.03.2026
    r"(?:(?P<year>\d{4})[-_](?P<month>\d{2})[-_](?P<day>\d{2})"
    r"|(?P<compact_year>(?:19|20)\d{2})(?P<compact_month>\d{2})(?P<compact_day>\d{2})"
    r"|(?P<de_day>\d{1,2})\.(?P<de_month>\d{1,2})\.(?P<de_year>\d{4}))"
    r"(?:[\s_-]+|$)")
DATE_FORMAT_XML = "%Y-%m-%d"
QT_DATE_FORMAT_XML = "yyyy-MM-dd"
DATE_TIME_FORMAT = "%Y/%m/%d %H:%M:%S"
NO_TAX_RATE = 0  # in percent
IBAN_REGEX = r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}"
GERMAN_IBAN_LENGTH = 22

MONTH_NAMES_SHORT = ["Jan", "Feb", "März", "April", "Mai", "Juni", "Juli", "Aug", "Sep", "Okt", "Nov", "Dez"]
MONTH_NAMES = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"]
MONTHS_IN_YEAR = len(MONTH_NAMES)

UST_REGULATION_DAYS = 10  # 10 days limit for pretax: verrechnete Umsatzsteuer (Die Regelung zum 10- Tageszeitraum nach § 11 Abs. 2 Satz 2 EStG ist zu beachten.)


class EReceiptGroup(str, enum.Enum):
    """!
    @brief Receipt group identifiers.
    """
    UST_VA = "Umsatzsteuer-Voranmeldung"
    UST = "Umsatzsteuererklärung"
    TRAVEL_EXPENSES = "Fahrtkosten"
    HOMEOFFICE_FLAT_RATE = "Homeoffice-Pauschale"
    COLLECTED_VAT = "Vereinnahmte Umsatzsteuer"
    PAID_INPUT_TAX = "Gezahlte Vorsteuerbeträge"


PREDEFINED_RECEIPT_GROUPS = {
    EReceiptGroup.UST_VA: "",
    EReceiptGroup.UST: ""
}


class EReceiptFields(str, enum.Enum):
    """!
    @brief Receipt data field identifiers.
    """
    JSON_TYPE = "json_type"
    JSON_VERSION = "json_version"
    ID = "id"
    TRADE_PARTNER = "trade_partner"
    DESCRIPTION = "description"
    INVOICE_NUMBER = "invoice_number"
    INVOICE_DATE = "invoice_date"
    DELIVERY_DATE = "deliver_date"
    GROSS_AMOUNT = "amount_gross"
    NET_AMOUNT = "amount_net"
    PAYMENT_DATE = "payment_date"
    CASH = "bar"
    GROUP = "group"
    COMMENT = "comment"
    ATTACHMENT = "attachment"


RECEIPT_TEMPLATE = {
    EReceiptFields.JSON_TYPE: "",
    EReceiptFields.JSON_VERSION: "",
    EReceiptFields.ID: "",
    EReceiptFields.TRADE_PARTNER: "",
    EReceiptFields.DESCRIPTION: "",
    EReceiptFields.INVOICE_NUMBER: "",
    EReceiptFields.INVOICE_DATE: "",
    EReceiptFields.DELIVERY_DATE: "",
    EReceiptFields.GROSS_AMOUNT: "",
    EReceiptFields.NET_AMOUNT: "",
    EReceiptFields.PAYMENT_DATE: "",
    EReceiptFields.CASH: False,
    EReceiptFields.GROUP: "",
    EReceiptFields.COMMENT: "",
    EReceiptFields.ATTACHMENT: ""
}


class EStatus(str, enum.Enum):
    """!
    @brief Invoice payment status values.
    """
    DRAFT = "Entwurf"
    NO_PRICE = "Null-Betrag"
    PAID = "Bezahlt"
    PARTLY_PAID = "Teilbezahlt"
    PENDING = "Ausstehend"
    DUE = "Fällig"


def add_libre_office_fonts(libre_office_path: str) -> None:
    """!
    @brief Copy the invoice fonts to LibreOffice if they are missing. LibreOffice Portable does not include them
           and would use other fonts, so that invoices would look different on each computer and become larger.
    @param libre_office_path : LibreOffice executable path.
    """
    font_folder = os.path.normpath(os.path.join(os.path.dirname(libre_office_path), LIBRE_OFFICE_FONT_FOLDER))
    try:
        os.makedirs(font_folder, exist_ok=True)
        for font in INVOICE_FONTS:
            destination = os.path.join(font_folder, os.path.basename(font))
            if not os.path.isfile(destination) or (os.path.getsize(destination) != os.path.getsize(font)):
                shutil.copyfile(font, destination)
    except OSError as e:
        log.warning("Fonts could not be added to LibreOffice, a replacement font is used: %s", e)


def convert_xlsx_to_pdf(xls_file: str) -> str:
    """!
    @brief Convert Excel file to PDF using LibreOffice. An existing PDF is only replaced if the new one has been created.
    @param xls_file : Excel file path to convert.
    @return user message why the PDF could not be created, empty on success.
    """
    error_text = "LibreOffice wurde nicht gefunden."
    libre_office_path = get_libre_office_path()
    if libre_office_path:
        error_text = "LibreOffice hat keine PDF erstellt.\nBitte LibreOffice schließen und erneut versuchen."
        add_libre_office_fonts(libre_office_path)
        pdf_file = f"{os.path.splitext(xls_file)[0]}{PDF_TYPE}"
        with tempfile.TemporaryDirectory(dir=os.path.dirname(xls_file), ignore_cleanup_errors=True) as temp_dir:
            new_pdf_file = os.path.join(temp_dir, os.path.basename(pdf_file))
            try:
                run_subprocess([libre_office_path, "--headless", "--convert-to", "pdf:writer_pdf_Export:SelectPdfVersion=3", xls_file, "--outdir", temp_dir])
                if os.path.isfile(new_pdf_file):  # LibreOffice does not report every failure
                    os.replace(new_pdf_file, pdf_file)
                    error_text = ""
            except subprocess.CalledProcessError as e:
                log.error("PDF not created by LibreOffice: %s", e.stderr)
            except PermissionError as e:
                log.warning("PDF not replaced: %s", e)
                error_text = "Bitte schließen Sie die geöffnete Rechnung."
    return error_text


def get_created_file(file_path: str | None, start_time: float) -> str | None:
    """!
    @brief Check that a file has really been created. The PDF is missing or an old one is still present if LibreOffice failed.
    @param file_path : path of the file to check, None if the creation failed.
    @param start_time : time at which the creation was started.
    @return path of the created file or None on failure.
    """
    is_created = (file_path is not None) and os.path.isfile(file_path) and (os.path.getmtime(file_path) >= start_time - FILE_TIME_TOLERANCE)
    return file_path if is_created else None


@cache  # there are many receipts with the same dates and each date is required several times
def get_json_date(date_string: str) -> datetime:
    """!
    @brief Convert a date of the JSON data. A ValueError or TypeError is raised if it is invalid.
    @param date_string : date in format DD.MM.YYYY.
    @return date.
    """
    return datetime.strptime(date_string, DATE_FORMAT_JSON)


def is_date_format(string: str) -> bool:
    """!
    @brief Check if string matches JSON date format.
    @param string : string to check.
    @return True if string is a valid JSON date format.
    """
    try:
        datetime.strptime(string, DATE_FORMAT_JSON)
        return True
    except ValueError:
        return False


def is_ust_receipt(receipt: dict[EReceiptFields, Any]) -> bool:
    """!
    @brief Check if the receipt is a payment or refund of VAT.
    @param receipt : receipt data.
    @return True if the receipt belongs to a VAT declaration or pre-declaration.
    """
    return receipt[EReceiptFields.GROUP] in [EReceiptGroup.UST_VA, EReceiptGroup.UST]


def get_relevant_year(receipt: dict[EReceiptFields, Any], date: datetime) -> int:
    """!
    @brief Get the year a receipt belongs to. VAT payments in the first days of January belong to the year before.
    @param receipt : receipt data.
    @param date : relevant date of the receipt.
    @return relevant year.
    """
    is_year_before = is_ust_receipt(receipt) and (date.month == 1) and (date.day <= UST_REGULATION_DAYS)
    return date.year - 1 if is_year_before else date.year


def get_ust_va_year(receipt: dict[EReceiptFields, Any]) -> int | None:
    """!
    @brief Get the year of a VAT pre-declaration, the description has to start with e.g. "Umsatzsteuer-Voranmeldung 2026".
    @param receipt : receipt data.
    @return declared year, None if the description is different.
    """
    match = re.match(rf"{EReceiptGroup.UST_VA.value} (\d{{4}})", receipt[EReceiptFields.DESCRIPTION])
    return int(match[1]) if match is not None else None


def parse_date(text: str) -> str:
    """!
    @brief Find the first date in a text, e.g. "Datum: 5. März 2026", "05.03.26" or "2026-03-05".
    @param text : text that contains the date.
    @return date in the format dd.mm.yyyy, empty if there is no valid date.
    """
    match = re.search(r"(?<!\d)(?:(?P<iso_year>\d{4})-(?P<iso_month>\d{1,2})-(?P<iso_day>\d{1,2})"
                      r"|(?P<day>\d{1,2})(?:\s?[./-]\s?(?P<month>\d{1,2})\s?[./-]\s?|\.?\s*(?P<name>[A-Za-zÄä]{3,9})\.?\s*)(?P<year>\d{4}|\d{2}))(?!\d)", text)
    date = ""
    if match is not None:
        year = int(match["iso_year"] or match["year"])
        if match["name"]:
            name = match["name"].lower().replace("mrz", "mär")
            month = next((number for number, month_name in enumerate(MONTH_NAMES, start=1) if month_name.lower().startswith(name) or (name == "sept" and number == 9)), 0)
        else:
            month = int(match["iso_month"] or match["month"])
        try:
            date = datetime(year if (year >= 100) else (2000 + year), month, int(match["iso_day"] or match["day"])).strftime(DATE_FORMAT_JSON)
        except ValueError:
            log.debug("No valid date: %s", text)
    return date


def parse_amount(text: str) -> float | None:
    """!
    @brief Read the amount of a text with German or English number format, e.g. "Brutto: 1.234,56 EUR".
    @param text : text that contains the amount.
    @return amount, None if the text does not contain exactly one amount.
    """
    amount = None
    match = re.fullmatch(r"(?P<prefix>\D*?)(?P<sign>(?:^|(?<=\s))[-\u2212]\s?)?"
                         r"(?P<number>\d{1,3}(?:(?P<group>[.,'\s])\d{3}(?:(?P=group)\d{3})*)?|\d+)(?:[.,](?P<cent>\d{1,2}))?(?P<suffix>\D*)", text.strip())
    if match is not None:
        number = re.sub(r"\D", "", match["number"])
        if (number == "0") or not number.startswith("0"):  # numbers with leading zeros are no amounts
            amount = float(f"{number}.{match['cent'] or 0}")
            if match["sign"] or match["suffix"].startswith("-"):
                amount = -amount
    return amount


def calc_vat_rate(gross: float, net: float, tax_rates: list[int | float]) -> int | float:
    """!
    @brief Calculate VAT rate and return as integer if possible. The rate is not exact for small amounts, a typical rate that results in the same amounts is preferred.
    @param gross : gross amount.
    @param net : net amount.
    @param tax_rates : typical tax rates.
    @return VAT rate as integer or float.
    """
    selected_vat_rate: int | float = 0
    if net != 0:
        vat_rate = round(((gross / net) - 1) * 100, 4)
        vat_rate_int = int(round(vat_rate, 0))
        gross_reference = net * (1 + (vat_rate_int / 100))
        diff = abs(gross - gross_reference)
        if diff < AMOUNT_TOLERANCE:
            selected_vat_rate = vat_rate_int
        else:
            selected_vat_rate = vat_rate
        typical_rates = [rate for rate in tax_rates if (gross != net) and (round_amount(net * (1 + (rate / 100))) == round_amount(gross))]
        if typical_rates:
            selected_vat_rate = min(typical_rates, key=lambda rate: abs(rate - vat_rate))
    return selected_vat_rate


def split_vat_rates(gross: float, net: float, tax_rates: list[int | float]) -> dict[int | float, float]:
    """!
    @brief Split the net amount of a receipt with two tax rates, e.g. 7 % and 19 %. The amounts can be calculated because the total tax is known.
    @param gross : gross amount.
    @param net : net amount.
    @param tax_rates : typical tax rates.
    @return net amount for each tax rate. Only the calculated rate if it is a typical one or if the amounts are not clear.
    """
    vat_rate = calc_vat_rate(gross, net, tax_rates)
    net_amounts: dict[int | float, float] = {vat_rate: net}
    lower_rates = [rate for rate in tax_rates if 0 < rate < vat_rate]
    upper_rates = [rate for rate in tax_rates if rate > vat_rate]
    if (vat_rate not in (*tax_rates, *FORMER_TAX_RATES)) and lower_rates and upper_rates:
        lower_rate = max(lower_rates)
        upper_rate = min(upper_rates)
        upper_net = round((gross - net - (net * lower_rate / 100)) / ((upper_rate - lower_rate) / 100), 2)
        lower_net = round(net - upper_net, 2)
        if min(lower_net, upper_net) >= MIN_SPLIT_AMOUNT:
            net_amounts = {upper_rate: upper_net, lower_rate: lower_net}
    return net_amounts


def convert_amount(string: str) -> int | float:
    """!
    @brief Convert amount string to numeric value.
    @param string : amount string to convert.
    @return Converted amount as integer or float.
    """
    string_value = string.replace(" €", "").replace(",", ".")
    last_point_index = string_value.rfind(".")
    if last_point_index != -1:
        string_value = string_value[:last_point_index].replace(".", "") + string_value[last_point_index:]
    float_value = float(string_value)
    amount: int | float = float_value
    if float_value % 1 == 0:
        amount = int(float_value)
    return amount


def round_amount(amount: int | float) -> float:
    """!
    @brief Round an amount to cents. Half a cent is always rounded away from zero (commercial rounding), round() would often round it to the other side.
    @param amount : amount to round.
    @return rounded amount.
    """
    exact_amount = Decimal(str(round(amount, 8)))  # remove inaccuracy of the float calculation, e.g. 0.5249999999999999 for 1.5 * 0.35
    return float(exact_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def convert_to_de_amount(amount: int | float) -> str:
    """!
    @brief Convert amount to German formatted string.
    @param amount : amount to convert.
    @return German formatted amount string.
    """
    formatted = f"{amount:,.2f}"  # equals: 1,234,567.89
    amount_string = formatted.replace(",", "X").replace(".", ",").replace("X", ".")
    return amount_string


def get_price_decimals(price: int | float) -> int:
    """!
    @brief Get the number of decimals that are required to show a unit price.
    @param price : unit price.
    @return number of decimals, at least two.
    """
    exact_price = round(price, MAX_PRICE_DECIMALS)
    return next(decimals for decimals in range(MIN_PRICE_DECIMALS, MAX_PRICE_DECIMALS + 1) if round(exact_price, decimals) == exact_price)


def convert_to_de_unit_price(price: int | float) -> str:
    """!
    @brief Convert a unit price to a German formatted string. More than two decimals are only shown if they are required.
    @param price : unit price to convert.
    @return German formatted price string.
    """
    return f"{price:,.{get_price_decimals(price)}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def convert_to_rate(rate: int | float) -> str:
    """!
    @brief Convert rate to display string with percent sign.
    @param rate : rate value.
    @return Formatted rate string.
    """
    if isinstance(rate, float) and rate.is_integer():
        rate = int(rate)
    return f"{rate} %".replace(".", ",")


def convert_to_de_date(date_string: str) -> str:
    """!
    @brief Convert XML date to German date format.
    @param date_string : date in format YYYY-MM-DD.
    @return Converted date in format DD.MM.YYYY.
    """
    date_datetime = datetime.strptime(str(date_string), DATE_FORMAT_XML)
    converted_date = date_datetime.strftime(DATE_FORMAT_JSON)
    return converted_date


def is_valid_type(key: Any, default_value: Any, value: Any) -> bool:
    """!
    @brief Check if a value of the JSON data has the same type as the default value of its template.
    @param key : name of the field.
    @param default_value : default value of the template.
    @param value : value to check.
    @return True if the value can be used. Amounts of receipts are always kept, an invalid one is reported by the reports.
    """
    if key in (EReceiptFields.GROSS_AMOUNT, EReceiptFields.NET_AMOUNT):
        is_valid = True
    elif isinstance(default_value, (bool, str, dict)):
        is_valid = isinstance(value, type(default_value))
    elif isinstance(default_value, list):  # numbers with at least one entry or texts
        is_valid = isinstance(value, list) and (bool(value) or not default_value) and all(is_valid_type(key, default_value[0] if default_value else "", entry) for entry in value)
    else:
        is_valid = isinstance(value, (int, float)) and not isinstance(value, bool)
    return is_valid


def get_invalid_fields(template: dict[Any, Any], data: dict[Any, Any]) -> list[str]:
    """!
    @brief Get the fields of a JSON record that have a wrong type, e.g. a number instead of a text. Missing and unknown fields are ignored.
    @param template : default template dictionary.
    @param data : record to check.
    @return names of the fields.
    """
    invalid_fields = []
    for name, value in data.items():
        if name in template:
            if not is_valid_type(name, template[name], value):
                invalid_fields.append(name)
            elif isinstance(value, dict):
                invalid_fields += get_invalid_fields(template[name], value)
    return invalid_fields


def get_valid_amount(amount: Any) -> int | float:
    """!
    @brief Get an amount that can be used for calculations.
    @param amount : amount of a receipt, may be invalid in a file that was edited by hand.
    @return amount, 0 if it is no number.
    """
    return amount if is_valid_type("", 0, amount) else 0


def fill_data(template: dict[Any, Any], data: dict[Any, Any]) -> dict[Any, Any]:
    """!
    @brief Fill data into template dictionary. A value of a wrong type is converted to a text or replaced by the default value.
    @param template : default template dictionary.
    @param data : data dictionary to merge into template.
    @return Filled data dictionary.
    """
    filled_data = {}
    for key, default_value in template.items():
        if isinstance(default_value, dict):
            if isinstance(data.get(key), dict):
                filled_data[key] = fill_data(default_value, data[key])
            else:
                filled_data[key] = fill_data(default_value, {})
        else:
            value = data.get(key, default_value)
            if not is_valid_type(key, default_value, value):
                value = str(value) if (isinstance(default_value, str) and (value is not None)) else default_value
            filled_data[key] = value
    return filled_data


def get_file_name(title_data: str | list[str], uid: str | None = None) -> str:
    """!
    @brief Build a valid file name from title data with optional UID suffix.
    @param title_data : title string or list of title parts.
    @param uid : UUID to append as short suffix.
    @return Sanitized file name string.
    """
    if not isinstance(title_data, list):
        title_data = [title_data]
    parts = [re.sub(r"\s", " ", remove_control_chars(data)).strip() for data in title_data if data != ""]
    title = "_".join(parts)
    title = re.sub(r"[^\w\s.-]", "", title)
    title = title[:MAX_FILE_TITLE_LENGTH].rstrip()
    if uid is not None:
        title = f"{title}_{uid[:8]}"
    return title


def split_file_name(file_path: str) -> tuple[str | None, str | None]:
    """!
    @brief Split a file name into date and description. The date has to be at the beginning, see FILE_DATE_PATTERN.
    @param file_path : file path.
    @return Tuple of file date (None if there is no valid date) and file name without date prefix.
    """
    file_date = None
    file_description = os.path.splitext(os.path.basename(file_path))[0]
    match = FILE_DATE_PATTERN.match(file_description)
    if match is not None:
        year = match["year"] or match["compact_year"] or match["de_year"]
        month = match["month"] or match["compact_month"] or match["de_month"]
        day = match["day"] or match["compact_day"] or match["de_day"]
        try:
            file_date = datetime(int(year), int(month), int(day)).strftime(DATE_FORMAT_JSON)
            file_description = file_description[match.end():]
        except ValueError:
            log.debug("No valid date in file name: %s", file_description)
    return file_date, file_description


def remove_spaces(text: str) -> str:
    """!
    @brief Remove all spaces, e.g. of an IBAN that is entered in groups.
    @param text : text with spaces.
    @return text without spaces.
    """
    return "".join(text.split())


def get_pdf_error(pdf_path: str) -> str:
    """!
    @brief Check if the content of a PDF file is readable.
    @param pdf_path : PDF file path.
    @return user message why the file is not readable, empty if everything is fine.
    """
    error_text = ""
    try:
        with pymupdf.open(pdf_path) as pdf_document:
            if pdf_document.needs_pass:
                error_text = "Die PDF ist mit einem Passwort geschützt. Keine Vorschau und Erkennung möglich."
            elif pdf_document.page_count == 0:
                error_text = "Die PDF ist leer oder beschädigt."
    except (RuntimeError, ValueError, OSError) as e:
        log.warning("PDF not readable: %s", e)
        error_text = "Die PDF ist leer oder beschädigt."
    return error_text


def get_pdf_text(pdf_path: str, max_pages: int = 0) -> str:
    """!
    @brief Extract text content from PDF file.
    @param pdf_path : PDF file path.
    @param max_pages : Maximum number of pages to extract. 0 for all pages.
    @return Extracted text.
    """
    with pymupdf.open(pdf_path) as pdf_document:
        page_count = pdf_document.page_count if max_pages == 0 else min(pdf_document.page_count, max_pages)
        pages = [pdf_document[page_num].get_text() for page_num in range(page_count)]
    return "\n".join(pages)


###########################
##     Data functions    ##
###########################


def validate_data(_data: dict[Any, Any], _schema_file: str) -> tuple[bool, list[Any]]:
    """!
    @brief Validate data against JSON schema.
    @param _data : data to validate.
    @param _schema_file : file name of the JSON schema as reference.
    @return Tuple of validation result and list of validation errors.
    """
    validation_errors: list[Any] = []
    is_valid = len(validation_errors) == 0
    return is_valid, validation_errors


def get_file_names_in_folder(folder: str) -> list[str]:
    """!
    @brief Get file names without extension in folder.
    @param folder : folder path.
    @return List of file names without extension.
    """
    files = []
    if os.path.exists(folder):
        for file_name in os.listdir(folder):
            name, _ = os.path.splitext(file_name)
            files.append(name)
    return files


@lru_cache(maxsize=FILE_CACHE_SIZE)
def read_text_file(file_path: str, _file_id: int, _modification_time: int, _size: int) -> str:
    """!
    @brief Read a text file. The content is kept until the file changes.
    @param file_path : file path.
    @param _file_id : current ID of the file, it changes if the file has been replaced.
    @param _modification_time : current modification time of the file in ns.
    @param _size : current size of the file.
    @return content of the file.
    """
    with open(file_path, mode="r", encoding="utf-8") as file:
        return file.read()


def read_json_file(file_path: str) -> Any:
    """!
    @brief Read JSON file content. A file that has not been changed is not read from the disk again.
    @param file_path : JSON file path.
    @return Parsed JSON data or None on error.
    """
    try:
        file_state = os.stat(file_path)
        data = json.loads(read_text_file(file_path, file_state.st_ino, file_state.st_mtime_ns, file_state.st_size))
    except (OSError, ValueError) as e:  # ValueError: the content is no JSON or no text
        log.error("File not possible to read: %s", e)
        data = None
    return data


def convert_old_json(data: dict[str, Any]) -> None:
    """!
    @brief Convert the data of an old version with breaking changes to the current structure.
    @param data : JSON data to convert.
    """
    # Compatible Mode for breaking changes
    match data["json_type"]:
        case "contact":
            if data["json_version"] == "01.00.00":  # until 22.06.2025 (changing break)
                old_data = copy.deepcopy(data)
                data["json_version"] = "02.00.00"
                data["name"] = old_data["organization"]
                data["address"] = {
                    "line1": f"{old_data['street']} {old_data['house_number']}",
                    "postCode": old_data["plz"],
                    "city": old_data["city"],
                }
                data["contact"] = {
                    "firstName": old_data["first_name"],
                    "lastName": old_data["last_name"],
                    "email": old_data["mail"],
                }
        case "company":
            if data["json_version"] == "01.00.00":  # until 28.06.2025 (changing break)
                old_data = copy.deepcopy(data)
                data["json_version"] = "02.00.00"
                data["name"] = f"{old_data['first_name']} {old_data['last_name']} {old_data['description']}"
                data["taxId"] = old_data["tax_number"]
                data["websiteText"] = old_data.get("website", "")
                data["address"] = {
                    "line1": f"{old_data['street']} {old_data['house_number']}",
                    "postCode": old_data["plz"],
                    "city": old_data["city"],
                }
                data["contact"] = {
                    "firstName": old_data["first_name"],
                    "lastName": old_data["last_name"],
                    "email": old_data["mail"],
                    "phone": old_data["phone"],
                }
                data["payment"] = {
                    "bankName": old_data["bank_name"],
                    "iban": old_data["bank_iban"],
                    "bic": old_data["bank_bic"],
                    "accountName": old_data["bank_owner"],
                }
                data["booking"] = {
                    "small_business_regulation": old_data["settings"].get("small_business_regulation", False),
                    "profit_calculation_capital": old_data["settings"].get("profit_calculation_capital", False),
                    "agreed_cost": old_data["settings"].get("agreed_cost", True),
                }
                data["default"] = {
                    "quarterly_sales_tax": old_data["settings"].get("quarterly_sales_tax", True),
                    "payed": old_data["settings"].get("payed", False),
                    "bar_payed": old_data["settings"].get("bar_payed", False),
                    "income_group": old_data["settings"].get("income_group", ""),
                    "expenditure_group": old_data["settings"].get("expenditure_group", ""),
                    "groups": old_data["settings"].get("groups", []),
                }
            if data["json_version"].startswith("02."):  # until 29.12.2026 (changing break)
                data["json_version"] = "03.00.00"
                default_data = data.get("default")
                if isinstance(default_data, dict):
                    for old_key, new_key in (("payed", "paid"), ("bar_payed", "bar_paid")):
                        if old_key in default_data:
                            default_data[new_key] = default_data.pop(old_key)


def read_json_record(file_path: str) -> dict[Any, Any] | None:
    """!
    @brief Read a JSON data file and convert it to the current structure.
    @param file_path : JSON file path.
    @return JSON data or None if the file is locked, damaged or no data file.
    """
    record = None
    data = read_json_file(file_path)
    if isinstance(data, dict) and all(data.get(field) and isinstance(data[field], str) for field in JSON_META_FIELDS):
        try:
            convert_old_json(data)
            record = data
        except (KeyError, TypeError, AttributeError) as e:
            log.error("Field is missing or invalid in %s: %s", file_path, e)
    return record


def read_json_folder(path: str) -> dict[str, dict[Any, Any] | None]:
    """!
    @brief Read all JSON data files of a folder.
    @param path : directory path to read from.
    @return JSON data dictionary of each file path, None if the file is not readable.
    """
    records = {}
    if os.path.exists(path):
        for filename in os.listdir(path):
            if filename.endswith(JSON_TYPE):
                file_path = os.path.join(path, filename)
                record = read_json_record(file_path)
                if record is None:
                    log.warning("Could not read JSON file: %s", file_path)
                records[file_path] = record
    return records


def read_json_files(path: str, template: dict[Any, Any] | None = None) -> list[dict[Any, Any]]:
    """!
    @brief Read all JSON files from directory. The directory is created if it is missing. Files that are not readable are skipped, see get_unreadable_files.
    @param path : directory path to read from.
    @param template : JSON template to fill data at read.
    @return List of JSON data dictionaries.
    """
    if not os.path.exists(path):
        os.makedirs(path)
        log.debug("Data folder created: %s", path)
    records = [record for record in read_json_folder(path).values() if record is not None]
    if template is not None:
        records = [fill_data(template, record) for record in records]
    return records


def get_unreadable_files(path: str) -> list[str]:
    """!
    @brief Get the JSON data files of a folder that are locked, damaged or no data files.
    @param path : directory path to search in.
    @return paths of the files that are not readable.
    """
    return [file_path for file_path, record in read_json_folder(path).items() if record is None]


def write_json_file(file_path: str, data: dict[str, Any] | list[dict[str, Any]]) -> None:
    """!
    @brief Write JSON data to file. An existing file is only replaced after the new data has been written completely.
           An OSError is raised if the file can not be written, the existing file is kept in this case.
    @param file_path : JSON file path to write to.
    @param data : data to serialize as JSON.
    """
    if not file_path.endswith(JSON_TYPE):
        raise TypeError("File is no JSON type")
    content = json.dumps(remove_control_chars_from_data(data), ensure_ascii=False, indent=2)
    os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
    temp_file_path = f"{file_path}{TEMP_TYPE}"
    try:
        with open(temp_file_path, mode="w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())  # the data must be on the disk before the old file is replaced
        os.replace(temp_file_path, file_path)
    except OSError as e:
        log.error("File not possible to write: %s", e)
        delete_file(temp_file_path)
        raise


def get_file_error_text(error: OSError) -> str:
    """!
    @brief Get an understandable reason why a file could not be written.
    @param error : error of the file access.
    @return reason with the name of the affected file.
    """
    if isinstance(error, PermissionError):
        reason = "Kein Zugriff. Die Datei ist schreibgeschützt oder in einem anderen Programm geöffnet"
    elif isinstance(error, FileExistsError):
        reason = "Die vorhandene Datei ist nicht lesbar und wird nicht überschrieben"
    elif isinstance(error, FileNotFoundError):
        reason = "Datei oder Ordner nicht gefunden oder nicht lesbar"
    elif error.errno == errno.ENOSPC:
        reason = "Kein Speicherplatz frei"
    else:
        reason = error.strerror or str(error)
    file_path = error.filename2 or error.filename
    file_text = f" ({os.path.basename(str(file_path)).removesuffix(TEMP_TYPE)})" if file_path else ""
    return f"{reason}{file_text}."


def open_file(file_path: str) -> str:
    """!
    @brief Open a file with the default program of the system.
    @param file_path : file to open.
    @return user message why the file can not be opened, empty if it has been opened.
    """
    error_text = ""
    try:
        os.startfile(os.path.abspath(file_path))
    except OSError as e:
        log.warning("File not possible to open: %s", e)
        if e.winerror == WIN_ERROR_NO_PROGRAM:
            error_text = f"Zum Öffnen ist kein passendes Programm installiert ({os.path.basename(file_path)})."
        else:
            error_text = f"Öffnen nicht möglich: {get_file_error_text(e)}"
    return error_text


def get_delete_status(name: str, is_deleted: bool, has_file: bool = False) -> str:
    """!
    @brief Get the status text after an entry has been deleted.
    @param name : name of the entry type.
    @param is_deleted : False if a file is still in use.
    @param has_file : True if the entry has an attached file.
    @return status text.
    """
    if is_deleted:
        text = f"{name} gelöscht"
    else:
        text = f"{name} nicht vollständig gelöscht: Eine Datei ist noch in einem anderen Programm geöffnet."
        if has_file:
            text += " Nach dem Schließen im Export „Unvollständige Daten löschen“ wählen."
    return text


def delete_file(file_path: str) -> bool:
    """!
    @brief Delete file from filesystem.
    @param file_path : file path to delete.
    @return True if file was deleted or does not exist.
    """
    if not os.path.exists(file_path):
        return True
    try:
        os.remove(file_path)
    except OSError as e:
        log.error("Delete failed %s", e)
        return False
    return True


def find_file(path: str, uid: str, file_name: str | None = None, file_type: str | None = None) -> str | None:
    """!
    @brief Find file by UID suffix in file name.
    @param path : directory to search in.
    @param uid : unique identifier to match.
    @param file_name : expected attachment file name.
    @param file_type : file type filter, None for any type.
    @return Found file path or None.
    """
    found_file = None
    if os.path.exists(path):
        if file_name is not None:
            file_path = os.path.join(path, file_name)
            name, _file_type = os.path.splitext(file_name)
            if os.path.isfile(file_path) and name.endswith(uid[:8]):
                if (file_type is None) or file_name.endswith(file_type):
                    found_file = file_path
        if found_file is None:
            for current_file in os.listdir(path):
                if (file_type is None) or current_file.endswith(file_type):
                    name, _file_type = os.path.splitext(current_file)
                    if name.endswith(uid[:8]):
                        found_file = os.path.join(path, current_file)
                        break
    return found_file


def find_json(folder_path: str, uid: str, id_field: str) -> str | None:
    """!
    @brief Find JSON file by UID in ID field.
    @param folder_path : directory to search in.
    @param uid : unique identifier to match.
    @param id_field : ID field name in JSON data.
    @return Found JSON file path or None.
    """
    file_path = None
    for filename in os.listdir(folder_path):
        if filename.endswith(JSON_TYPE):
            current_file_path = os.path.join(folder_path, filename)
            json_data = read_json_file(current_file_path)
            if isinstance(json_data, dict) and json_data.get(id_field) == uid:
                file_path = current_file_path
                break
    return file_path


def delete_data(folder: str, uid: str, file_type: str | None = None, id_field: str | None = None) -> bool:
    """!
    @brief Delete a data file or attachment by its identifier and remove it from the Git index.
    @param folder : folder to delete file from.
    @param uid : unique identifier of the file to delete.
    @param file_type : file type filter.
    @param id_field : ID field name in JSON data, None to search for the ID in the file name.
    @return True if the file was deleted or does not exist, False if it is still in use.
    """
    is_deleted = True
    if id_field is not None:
        file = find_json(folder, uid, id_field=id_field)
    else:
        file = find_file(folder, uid, file_type=file_type)
    if file is not None:
        is_deleted = git_delete(file)
    else:
        log.error("File with id %s not found in %s to delete", uid, folder)
    return is_deleted


def add_json(is_git_add_enabled: bool, data: dict[str, Any], title: str, uid: str, json_export_path: str, id_field: str | None = None, rename: bool = False) -> None:
    """!
    @brief Add or update JSON file. An OSError is raised if the data can not be saved.
    @param is_git_add_enabled : whether to git-add a new file.
    @param data : data to write.
    @param title : file name without extension.
    @param uid : UUID to find the existing file.
    @param json_export_path : JSON export directory path.
    @param id_field : ID field name, None if JSON is new.
    @param rename : whether to rename the existing file. Requires id_field, otherwise nothing is saved.
    """
    file_path = os.path.join(json_export_path, f"{title}{JSON_TYPE}")
    if (id_field is None) and not rename:
        write_json_file(file_path, data)
        if is_git_add_enabled:
            git_add(file_path)
    else:
        if id_field is None:
            log.warning("No field to add JSON")
            return
        found_file_path = find_json(json_export_path, uid, id_field)
        if found_file_path is None:
            raise FileNotFoundError(errno.ENOENT, "No readable data file to update", file_path)
        write_json_file(found_file_path, data)
        if rename and (found_file_path != file_path):
            git_rename(found_file_path, file_path)


def add_attachment(title: str, uid: str, attachment_export_path: str, is_git_add_enabled: bool, attachment_file: str | None = None) -> None:
    """!
    @brief Add or rename attachment file.
    @param title : file title for naming.
    @param uid : UUID to find existing file.
    @param attachment_export_path : attachment export directory path.
    @param is_git_add_enabled : whether to git-add a new file.
    @param attachment_file : attachment file to add, None for rename only.
    """
    if attachment_file is not None:
        _, file_extension = os.path.splitext(attachment_file)
        file_extension = file_extension.lower()
        if not os.path.exists(attachment_export_path):
            os.makedirs(attachment_export_path)
        destination_file = os.path.join(attachment_export_path, f"{title}{file_extension}")
        shutil.copy2(attachment_file, destination_file)
        if is_git_add_enabled:
            git_add(destination_file)
    else:
        old_file_path = find_file(attachment_export_path, uid)
        if old_file_path is not None:
            _, file_extension = os.path.splitext(old_file_path)
            new_file_path = os.path.join(attachment_export_path, f"{title}{file_extension.lower()}")  # same name as in the JSON file
            if old_file_path != new_file_path:
                git_rename(old_file_path, new_file_path)
        else:
            log.error("File with this ID not found %s", uid)


def add_json_with_attachment(is_git_add_enabled: bool, data: dict[str, Any], title: str, uid: str, json_export_path: str, attachment_export_path: str,
                             id_field: str | None = None, attachment_file: str | None = None, rename: bool = False) -> None:
    """!
    @brief Add or update JSON file and its attachment. A new entry is only created completely, otherwise an OSError is raised.
    @param is_git_add_enabled : whether to git-add new files.
    @param data : data to write.
    @param title : file name without extension.
    @param uid : UUID to find the existing files.
    @param json_export_path : JSON export directory path.
    @param attachment_export_path : attachment export directory path.
    @param id_field : ID field name, None if JSON is new.
    @param attachment_file : attachment file to add, None to keep the existing attachment.
    @param rename : whether to rename existing files.
    """
    try:
        add_json(is_git_add_enabled, data, title, uid, json_export_path, id_field=id_field, rename=rename)
        if (attachment_file is not None) or rename:
            add_attachment(title, uid, attachment_export_path, is_git_add_enabled, attachment_file=attachment_file)
    except OSError:
        if (id_field is None) and (attachment_file is not None):  # remove the incomplete new entry, saving again creates a new one
            _, file_extension = os.path.splitext(attachment_file)
            delete_file(os.path.join(json_export_path, f"{title}{JSON_TYPE}"))
            delete_file(os.path.join(attachment_export_path, f"{title}{file_extension.lower()}"))
        raise


def set_general_json_data(json_data: dict[Any, Any], json_type: str, type_field: str, version_field: str,
                          version_number: str, id_field: str, uid: str | None = None) -> str:
    """!
    @brief Set general JSON metadata fields (type, version, ID).
    @param json_data : data dictionary to update.
    @param json_type : type value to write.
    @param type_field : type field name.
    @param version_field : version field name.
    @param version_number : version number value.
    @param id_field : ID field name.
    @param uid : existing UUID, None to generate new one.
    @return UUID string.
    """
    generated_uid = str(uuid.uuid4()) if uid is None else uid
    json_data[type_field] = json_type
    json_data[version_field] = version_number
    json_data[id_field] = generated_uid
    return generated_uid


def is_json_data_changed(original_data: dict[Any, Any] | None, current_data: dict[Any, Any] | None) -> bool:
    """!
    @brief Check whether data differs from the originally loaded state, ignoring the metadata fields written by the exporter.
    @param original_data : originally loaded data, None for a new record.
    @param current_data : current data collected from the dialog, None if not set.
    @return True if the data was modified or is new.
    """
    if (original_data is None) or (current_data is None):
        is_changed = True
    else:
        original = {key: value for key, value in original_data.items() if key not in JSON_META_FIELDS}
        current = {key: value for key, value in current_data.items() if key not in JSON_META_FIELDS}
        is_changed = original != current
    return is_changed


def get_date_title(date: str) -> str:
    """!
    @brief Convert date string to file title format.
    @param date : date string in dd.mm.yyyy format.
    @return Date string in yyyy_mm_dd format.
    """
    return f"{date[6:10]}_{date[3:5]}_{date[0:2]}"


def normalize_text(text: str) -> str:
    """!
    @brief Normalize text for comparison. Upper and lower case, additional spaces and line breaks are ignored.
    @param text : text to normalize.
    @return normalized text.
    """
    return " ".join(text.split()).casefold()


def is_valid_iban(iban: str) -> bool:
    """!
    @brief Check the format and the check digits of an IBAN.
    @param iban : IBAN, spaces are ignored.
    @return True if the IBAN is valid.
    """
    iban = remove_spaces(iban).upper()
    is_valid = re.fullmatch(IBAN_REGEX, iban) is not None
    if is_valid and iban.startswith(COUNTRY_GERMANY):
        is_valid = len(iban) == GERMAN_IBAN_LENGTH
    if is_valid:
        digits = "".join(str(int(character, 36)) for character in iban[4:] + iban[:4])  # A = 10, B = 11, ...
        is_valid = int(digits) % 97 == 1
    return is_valid


def find_duplicate_receipt(receipts: list[dict[EReceiptFields, Any]], invoice_number: str, trade_partner: str | None = None,
                           uid: str | None = None) -> dict[EReceiptFields, Any] | None:
    """!
    @brief Find a receipt that already uses the invoice number.
    @param receipts : receipts to search.
    @param invoice_number : invoice number to search for, nothing is found if empty.
    @param trade_partner : the trade partner has to match too, None to compare only the invoice number.
    @param uid : UID of the receipt to skip, None to search all receipts.
    @return first matching receipt or None if the invoice number is not used.
    """
    duplicate = None
    number = normalize_text(invoice_number)
    if number:
        for receipt in receipts:
            is_match = (receipt[EReceiptFields.ID] != uid) and (normalize_text(receipt[EReceiptFields.INVOICE_NUMBER]) == number)
            if is_match and ((trade_partner is None) or (normalize_text(receipt[EReceiptFields.TRADE_PARTNER]) == normalize_text(trade_partner))):
                duplicate = receipt
                break
    return duplicate


def find_similar_receipt(receipts: list[dict[EReceiptFields, Any]], receipt: dict[EReceiptFields, Any], uid: str | None = None) -> dict[EReceiptFields, Any] | None:
    """!
    @brief Find a receipt with the same trade partner, invoice date and gross amount. Only receipts are compared where at least one of the two
           invoice numbers is missing.
    @param receipts : receipts to search.
    @param receipt : receipt to compare, nothing is found without trade partner or amount.
    @param uid : UID of the receipt to skip, None to search all receipts.
    @return first matching receipt or None if there is no similar one.
    """
    duplicate = None
    trade_partner = normalize_text(receipt[EReceiptFields.TRADE_PARTNER])
    if trade_partner and receipt[EReceiptFields.GROSS_AMOUNT]:
        for other in receipts:
            is_match = (other[EReceiptFields.ID] != uid) and all(other[field] == receipt[field] for field in (EReceiptFields.INVOICE_DATE, EReceiptFields.GROSS_AMOUNT))
            is_number_missing = not (normalize_text(other[EReceiptFields.INVOICE_NUMBER]) and normalize_text(receipt[EReceiptFields.INVOICE_NUMBER]))
            if is_match and is_number_missing and (normalize_text(other[EReceiptFields.TRADE_PARTNER]) == trade_partner):
                duplicate = other
                break
    return duplicate


def get_trade_partners(receipts: list[dict[EReceiptFields, Any]]) -> list[str]:
    """!
    @brief Get the trade partners of all receipts.
    @param receipts : receipts to search.
    @return sorted trade partners, each in a single line. Different spellings by upper and lower case or spaces are only included once.
    """
    trade_partners = {}
    for receipt in receipts:
        trade_partners[normalize_text(receipt[EReceiptFields.TRADE_PARTNER])] = " ".join(receipt[EReceiptFields.TRADE_PARTNER].split())
    return [trade_partners[key] for key in sorted(trade_partners) if key]


def find_last_group(receipts: list[dict[EReceiptFields, Any]], trade_partner: str) -> str:
    """!
    @brief Find the group of the latest receipt with the same trade partner.
    @param receipts : receipts to search.
    @param trade_partner : trade partner to search for, nothing is found if empty.
    @return group or empty string if there is no receipt with a group.
    """
    last_group = ""
    last_date: list[str] = []
    partner = normalize_text(trade_partner)
    if partner:
        for receipt in receipts:
            date = receipt[EReceiptFields.INVOICE_DATE].split(".")[::-1]  # year first to compare
            if receipt[EReceiptFields.GROUP] and (date >= last_date) and (normalize_text(receipt[EReceiptFields.TRADE_PARTNER]) == partner):
                last_group = receipt[EReceiptFields.GROUP]
                last_date = date
    return last_group


def add_receipt(receipt_data: dict[EReceiptFields, Any], receipt_type: str, json_export_path: str, attachment_export_path: str, is_git_add_enabled: bool,
                uid: str | None = None, attachment_file: str | None = None, rename: bool = False, number_in_title: bool = False) -> None:
    """!
    @brief Add or update receipt data and attachment.
    @param receipt_data : receipt data to export.
    @param receipt_type : type parameter to write in JSON file.
    @param json_export_path : JSON export directory path.
    @param attachment_export_path : attachment export directory path.
    @param is_git_add_enabled : whether to git-add new files.
    @param uid : UUID of receipt, None if new.
    @param attachment_file : attachment file path to add.
    @param rename : whether to rename existing files.
    @param number_in_title : whether to include invoice number in file title.
    """
    receipt_uid = set_general_json_data(receipt_data, receipt_type, EReceiptFields.JSON_TYPE,
                                        EReceiptFields.JSON_VERSION, JSON_VERSION_RECEIPT,
                                        EReceiptFields.ID, uid)
    date = receipt_data[EReceiptFields.INVOICE_DATE]
    title_parts = [get_date_title(date)]
    if number_in_title:
        title_parts += [receipt_data[EReceiptFields.INVOICE_NUMBER]]
    title_parts += [receipt_data[EReceiptFields.TRADE_PARTNER], receipt_data[EReceiptFields.DESCRIPTION]]
    title = get_file_name(title_parts, receipt_uid)
    if (attachment_file is not None) or rename:
        if attachment_file is None:
            if receipt_data[EReceiptFields.ATTACHMENT]:
                _, file_extension = os.path.splitext(receipt_data[EReceiptFields.ATTACHMENT])
            else:
                file_extension = PDF_TYPE  # compatibility with old version without existing attachment
        else:
            _, file_extension = os.path.splitext(attachment_file)
        file_extension = file_extension.lower()
        receipt_data[EReceiptFields.ATTACHMENT] = f"{title}{file_extension}"
    id_field = EReceiptFields.ID if (uid is not None) else None
    instance = fill_data(RECEIPT_TEMPLATE, receipt_data)
    add_json_with_attachment(is_git_add_enabled, instance, title, receipt_uid, json_export_path, attachment_export_path,
                             id_field=id_field, attachment_file=attachment_file, rename=rename)


def remove_entry(json_folder: str, attachment_folder: str, uid: str, id_field: str) -> bool:
    """!
    @brief Remove the data and the attachment of an entry.
    @param json_folder : JSON directory path.
    @param attachment_folder : attachment directory path.
    @param uid : UUID of the entry to remove.
    @param id_field : ID field name in JSON data.
    @return True if the data has been deleted completely, False if a file is still in use.
    """
    is_data_deleted = delete_data(json_folder, uid, id_field=id_field)
    is_attachment_deleted = delete_data(attachment_folder, uid)
    return is_data_deleted and is_attachment_deleted


def find_orphaned_files(path: str, json_folder_name: str, attachment_folder_name: str,
                        id_field: str, attachment_field: str) -> tuple[list[str], list[str]]:
    """!
    @brief Find data files without attachment and attachments without data file.
    @param path : data directory path.
    @param json_folder_name : JSON folder name.
    @param attachment_folder_name : attachment folder name.
    @param id_field : field name of ID.
    @param attachment_field : field name of attachment.
    @return Tuple of the orphaned files and the data files that are not readable.
            Nothing is orphaned if a data file is not readable, because its attachment is unknown.
    """
    orphaned_files: list[str] = []
    json_path = os.path.join(path, json_folder_name)
    attachment_path = os.path.join(path, attachment_folder_name)
    records = read_json_folder(json_path)
    unreadable_files = [file_path for file_path, record in records.items() if record is None]
    if not unreadable_files:
        used_attachments = set()
        for record in filter(None, records.values()):
            uid = record[id_field]
            attachment = record.get(attachment_field)
            attachment_file = find_file(attachment_path, uid, file_name=attachment if isinstance(attachment, str) else None)
            if attachment_file:
                used_attachments.add(os.path.basename(attachment_file).lower())  # the file can be stored as .PDF
            else:
                json_file = find_json(json_path, uid, id_field=id_field)
                if json_file:
                    orphaned_files.append(json_file)
        if os.path.exists(attachment_path):
            for file_name in os.listdir(attachment_path):
                file_path = os.path.join(attachment_path, file_name)
                if (file_name.lower() not in used_attachments) and os.path.isfile(file_path):
                    orphaned_files.append(file_path)
    return orphaned_files, unreadable_files


###########################
##      GIT Actions      ##
###########################

def git_cmd(params: list[str]) -> CompletedProcess[str]:
    """!
    @brief Execute Git command via portable Git executable.
    @param params : Git command parameters.
    @return Git command result.
    """
    result = run_subprocess([PORTABLE_GIT_EXE, *GIT_OPTIONS, *params], encoding="utf-8")
    return result


def is_git_repo_available() -> bool:
    """!
    @brief Check if portable Git is available and a repository exists.
    @return True if Git is available and a repository exists in the data path.
    """
    git_dir = os.path.join(os.path.abspath(GIT_REPO_PATH), ".git")
    if not os.path.isfile(PORTABLE_GIT_EXE) or not os.path.exists(git_dir):
        return False
    try:
        _result = git_cmd(["--version"])
    except Exception:
        return False
    return True


def git_rename(old_file_path: str, new_file_path: str) -> None:
    """!
    @brief Rename file via Git. It is renamed without Git if there is no repository or Git fails.
    @param old_file_path : current file path.
    @param new_file_path : new file path.
    """
    if old_file_path == new_file_path:
        log.warning("File name same to rename (%s)", old_file_path)
    else:
        old_file_path = os.path.abspath(old_file_path)
        new_file_path = os.path.abspath(new_file_path)
        is_renamed = False
        if is_git_repo_available():
            try:
                git_cmd(["-C", os.path.abspath(DATA_PATH), "mv", old_file_path, new_file_path])
                is_renamed = True
            except subprocess.CalledProcessError as e:  # e.g. the file has not been added to the index
                log.warning("Git rename failed: %s", e.stderr)
        if not is_renamed:
            Path(old_file_path).rename(new_file_path)


def git_add(file_path: str) -> None:
    """!
    @brief Add file to Git index.
    @param file_path : file path to add.
    """
    file_path = os.path.abspath(file_path)
    if is_git_repo_available():
        try:
            git_cmd(["-C", os.path.abspath(DATA_PATH), "add", file_path])
        except subprocess.CalledProcessError as e:  # the file is saved and all files are added at the next commit
            log.warning("Git add failed: %s", e.stderr)


def git_delete(file_path: str) -> bool:
    """!
    @brief Delete file and remove from Git index.
    @param file_path : file path to delete.
    @return True if the file was deleted or does not exist, False if it is still in use.
    """
    file_path = os.path.abspath(file_path)
    is_deleted = delete_file(file_path)
    if is_deleted and is_git_repo_available():
        try:
            git_cmd(["-C", os.path.abspath(DATA_PATH), "rm", file_path])
        except subprocess.CalledProcessError as e:  # e.g. the file has not been added to the index
            log.warning("Git remove failed: %s", e.stderr)
    return is_deleted


class GitStatusError(Exception):
    """!
    @brief The changes of the Git repository can not be determined. The message is shown to the user.
    """


def check_git_changes() -> tuple[bool, str]:
    """!
    @brief Check for uncommitted Git changes. A GitStatusError is raised if the repository is not readable.
    @return Tuple of has_changes flag and changes summary string.
    """
    has_changes = False
    changes = ""
    if is_git_repo_available():
        try:
            result = git_cmd(["-C", os.path.abspath(DATA_PATH), "status", "--porcelain"])
        except subprocess.CalledProcessError as e:
            log.error("Git status failed: %s", e.stderr)
            raise GitStatusError(f"Das Git-Repository ist nicht lesbar, z. B. weil es beschädigt ist. Meldung von Git:\n{(e.stderr or '').strip()}") from e
        changes = result.stdout
        has_changes = bool(changes.strip())
    return has_changes, changes


def commit_all_changes(commit_message: str) -> bool:
    """!
    @brief Commit all changes to Git.
    @param commit_message : commit message text.
    @return True if the changes are committed.
    """
    is_committed = False
    if is_git_repo_available():
        repo_path = os.path.abspath(DATA_PATH)
        try:
            ensure_git_config()
            git_cmd(["-C", repo_path, "add", "--all"])  # --all also adds new files, "-u" would only add files that are already tracked
            git_cmd(["-C", repo_path, "commit", "-m", commit_message])
            is_committed = True
        except subprocess.CalledProcessError as e:
            log.error("Git commit failed: %s", e.stderr)
    return is_committed


def ensure_git_config() -> None:
    """!
    @brief Ensure that Git user name and mail address are configured, a commit requires both. A missing value is set in the repository.
    """
    repo_path = os.path.abspath(GIT_REPO_PATH)
    for key, default_value in (("user.name", APP_NAME), ("user.email", f"{APP_NAME}@local")):
        if not get_git_output(["config", key]):
            git_cmd(["-C", repo_path, "config", key, default_value])


def create_repo() -> bool:
    """!
    @brief Create Git repository if not exists.
    @return True if repository was created.
    """
    if not is_git_repo_available():  # create only if not exists
        _result = git_cmd(["-C", GIT_REPO_PATH, "init"])
        ensure_git_config()
        is_successful = True
    else:
        is_successful = False
    return is_successful


def is_git_repo_valid() -> bool:
    """!
    @brief Check if the Git repository exists and is readable by Git.
    @return True if repository exists and is valid.
    """
    if is_git_repo_available():
        try:
            _result = git_cmd(["-C", os.path.abspath(DATA_PATH), "rev-parse", "--is-inside-work-tree"])
            is_successful = True
        except subprocess.CalledProcessError:
            is_successful = False
    else:
        is_successful = False
    return is_successful


def get_git_output(params: list[str]) -> str:
    """!
    @brief Get the output of a Git command in the repository.
    @param params : Git command parameters.
    @return output or an empty string if the command fails, e.g. because the requested value does not exist.
    """
    try:
        output = git_cmd(["-C", os.path.abspath(GIT_REPO_PATH), *params]).stdout.strip()
    except subprocess.CalledProcessError:
        output = ""
    return output


def get_git_branch() -> str:
    """!
    @brief Get the name of the current branch.
    @return branch name or an empty string if no branch is active.
    """
    return get_git_output(["symbolic-ref", "--short", "-q", "HEAD"])


def has_git_commits() -> bool:
    """!
    @brief Check if the current branch has at least one commit.
    @return True if there is a commit.
    """
    return bool(get_git_output(["rev-parse", "--verify", "-q", "HEAD"]))


def is_git_branch_linked(branch: str) -> bool:
    """!
    @brief Check if a branch has already been transferred to or from the branch with the same name in the remote repository.
    @param branch : branch name.
    @return True if the branch is linked.
    """
    remote = get_git_output(["config", f"branch.{branch}.remote"])
    remote_branch = get_git_output(["config", f"branch.{branch}.merge"])
    return (remote == GIT_REMOTE) and (remote_branch == f"refs/heads/{branch}")


def hide_credentials(text: str) -> str:
    """!
    @brief Remove user names and passwords from all addresses of a text.
    @param text : text with addresses.
    @return text without credentials.
    """
    return re.sub(r"(?<=://)[^/@\s]+@", "", text)


def get_git_address() -> str:
    """!
    @brief Get the address of the remote repository.
    @return address or an empty string if there is none.
    """
    return get_git_output(["config", f"remote.{GIT_REMOTE}.url"])


def set_git_address(address: str) -> None:
    """!
    @brief Set the address of the remote repository.
    @param address : address of the remote repository.
    """
    repo_path = os.path.abspath(GIT_REPO_PATH)
    if get_git_address():
        git_cmd(["-C", repo_path, "remote", "set-url", GIT_REMOTE, address])
        branch = get_git_branch()
        if is_git_branch_linked(branch):  # the branch has not been transferred to the new address yet
            git_cmd(["-C", repo_path, "branch", "--unset-upstream", branch])
    else:
        git_cmd(["-C", repo_path, "remote", "add", GIT_REMOTE, address])


def get_git_address_error(address: str) -> str:
    """!
    @brief Get the reason why an address is not usable for the remote repository.
    @param address : address to check.
    @return error text or an empty string if the address is usable.
    """
    if re.match(r"(https|ssh)://[^/\s]*:[^/@\s]*@", address):
        error = "Bitte die Adresse ohne Passwort eingeben. Die Anmeldung erfolgt in einem eigenen Fenster."
    elif re.fullmatch(r"(https|ssh)://[^/\s]+/\S+", address) or re.fullmatch(r"[\w.-]+@[\w.-]+:\S+", address) or os.path.isdir(address):
        error = ""
    else:
        error = "Die Adresse muss mit https:// beginnen oder ein vorhandener Ordner sein."
    return error


###########################
## Tortoise GIT Actions  ##
###########################

def open_tortoise_git_changes() -> None:
    """!
    @brief Open the TortoiseGit dialog that shows the changed files.
    """
    repo_path = os.path.abspath(DATA_PATH)
    command = [TORTOISE_GIT_EXE, "/command:repostatus", f"/path:{repo_path}", "/notempfile"]
    open_subprocess(command)


###########################
##    Dialog functions   ##
###########################

def get_payment_status(invoice: dict[EReceiptFields, Any], payment_days: int) -> tuple[str, str]:
    """!
    @brief Get invoice payment status and icon.
    @param invoice : invoice data dictionary.
    @param payment_days : number of days until due.
    @return Tuple of status value and icon path.
    """
    if not invoice[EReceiptFields.INVOICE_DATE]:
        icon = ICON_CIRCLE_WHITE
        status = EStatus.DRAFT
    elif invoice[EReceiptFields.PAYMENT_DATE]:
        icon = ICON_CIRCLE_GREEN
        status = EStatus.PAID
    elif invoice[EReceiptFields.GROSS_AMOUNT] == 0:
        icon = ICON_CIRCLE_GREEN
        status = EStatus.NO_PRICE
    elif not is_date_format(invoice[EReceiptFields.INVOICE_DATE]):  # the overview shows a warning
        icon = ICON_CIRCLE_WHITE
        status = EStatus.DRAFT
    else:
        invoice_date = get_json_date(invoice[EReceiptFields.INVOICE_DATE])
        current_datetime = datetime.now()
        diff_datetime = current_datetime - invoice_date
        if diff_datetime.days > payment_days:
            icon = ICON_CIRCLE_RED
            status = EStatus.DUE
        else:
            icon = ICON_CIRCLE_ORANGE
            status = EStatus.PENDING
    return status.value, icon
