"""!
********************************************************************************
@file   company.py
@brief  Manage company data persistence and validation.
********************************************************************************
"""

import os
import errno
import enum
import logging
from typing import Any

from Source.Model.data_handler import COUNTRY_GERMANY, validate_data, read_json_files, \
    add_json, fill_data, set_general_json_data, JSON_TYPE

log = logging.getLogger(__name__)

JSON_VERSION_COMPANY = "03.00.00"

COMPANY_FOLDER = "company"
COMPANY_TYPE = "company"
COMPANY_SCHEMA_FILE = "company_schema.json"
COMPANY_FILE_TITLE = "company_data"

LOGO_PNG_PATH = f"{COMPANY_FOLDER}/logo.png"
LOGO_SVG_PATH = f"{COMPANY_FOLDER}/logo.svg"

COMPANY_ADDRESS_FIELD = "address"
COMPANY_CONTACT_FIELD = "contact"
COMPANY_PAYMENT_FIELD = "payment"
COMPANY_BOOKING_FIELD = "booking"
COMPANY_DEFAULT_FIELD = "default"


class ECompanyFields(str, enum.Enum):
    """!
    @brief Company data field identifiers.
    """
    JSON_TYPE = "json_type"
    JSON_VERSION = "json_version"
    ID = "id"
    # company
    NAME = "name"
    TRADE_NAME = "tradeName"
    TRADE_ID = "tradeId"
    VAT_ID = "vatId"
    TAX_ID = "taxId"
    LEGAL_INFO = "legalInfo"
    ELECTRONIC_ADDRESS = "electronicAddress"
    WEBSITE_TEXT = "websiteText"
    # address
    STREET_1 = "line1"
    STREET_2 = "line2"
    PLZ = "postCode"
    CITY = "city"
    COUNTRY = "countryCode"
    # contact
    FIRST_NAME = "firstName"
    LAST_NAME = "lastName"
    MAIL = "email"
    PHONE = "phone"
    # payment
    BANK_NAME = "bankName"
    BANK_IBAN = "iban"
    BANK_BIC = "bic"
    ACCOUNT_HOLDER = "accountName"
    # booking
    SMALL_BUSINESS_REGULATION = "small_business_regulation"  # True: no UST; False: regular with UST
    PROFIT_CALCULATION_CAPITAL = "profit_calculation_capital"  # True: GuV; False: EÜR
    AGREED_COST = "agreed_cost"  # True: vereinbarte Entgelte (Soll); False: vereinnahmte Entgelte (Ist)
    TAX_RATES = "tax_rates"  # list with typical tax rates. first used as default
    # default
    QUARTERLY_SALES_TAX = "quarterly_sales_tax"  # True: quarterly UST; False: monthly UST
    PAID = "paid"  # default paid status for receipt
    CASH_PAID = "bar_paid"  # default cash paid status for receipt
    INCOME_GROUP = "income_group"  # default income group
    EXPENDITURE_GROUP = "expenditure_group"  # default expenditure group
    GROUPS = "groups"  # receipt groups
    INVOICE_NUMBER = "invoice_number"  # pattern for new invoice numbers
    PAYMENT_DAYS = "payment_days"  # payment days
    PAYMENT_PURPOSE = "payment_purpose"  # payment purpose
    MAIL_SUBJECT = "mail_subject"  # mail subject
    MAIL_TEXT = "mail_text"  # mail text


DEFAULT_TAX_RATES = [19, 7, 0]
DEFAULT_MAIL_SUBJECT = "Rechnung <Betreff>"
DEFAULT_MAIL_TEXT = """Hallo <Name>,

<Text>

Mit freundlichen Grüßen

[%name%]
[%line1%]
[%postCode%] [%city%]
[%phone%]
"""

COMPANY_TEMPLATE = {
    ECompanyFields.JSON_TYPE: "",
    ECompanyFields.JSON_VERSION: "",
    ECompanyFields.ID: "",
    ECompanyFields.NAME: "",  # Unternehmen (BT-27)
    ECompanyFields.TRADE_NAME: "",  # Handelsname (BT-28)
    ECompanyFields.TRADE_ID: "",  # Registernummer (BT-30)
    ECompanyFields.VAT_ID: "",  # Umsatzsteuer-ID (BT-31)
    ECompanyFields.TAX_ID: "",  # Steuernummer (BT-32)
    ECompanyFields.LEGAL_INFO: "",  # Rechtliche Informationen (BT-33)
    ECompanyFields.ELECTRONIC_ADDRESS: "",  # Elektronische Adresse (BT-34)
    ECompanyFields.WEBSITE_TEXT: "",  # Webseite Text
    COMPANY_ADDRESS_FIELD: {
        ECompanyFields.STREET_1: "",  # Straße 1 (BT-35)
        ECompanyFields.STREET_2: "",  # Straße 2 (BT-36)
        ECompanyFields.PLZ: "",  # PLZ (BT-38)
        ECompanyFields.CITY: "",  # Ort (BT-37)
        ECompanyFields.COUNTRY: COUNTRY_GERMANY  # Land (BT-40)
    },
    COMPANY_CONTACT_FIELD: {
        ECompanyFields.FIRST_NAME: "",  # Name (BT-41) first
        ECompanyFields.LAST_NAME: "",  # Name (BT-41) last
        ECompanyFields.MAIL: "",  # E-Mail (BT-43)
        ECompanyFields.PHONE: ""  # Telefon (BT-42)
    },
    COMPANY_PAYMENT_FIELD: {
        ECompanyFields.BANK_NAME: "",  # Name der Bank
        ECompanyFields.BANK_IBAN: "",  # IBAN (BT-84)
        ECompanyFields.BANK_BIC: "",  # BIC (BT-86)
        ECompanyFields.ACCOUNT_HOLDER: ""  # Kontoinhaber (BT-85)
    },
    COMPANY_BOOKING_FIELD: {
        ECompanyFields.SMALL_BUSINESS_REGULATION: False,  # True: no UST; False: regular with UST
        ECompanyFields.PROFIT_CALCULATION_CAPITAL: False,  # True: GuV; False: EÜR
        ECompanyFields.AGREED_COST: True,  # True: vereinbarte Entgelte (Soll); False: vereinnahmte Entgelte (Ist)
        ECompanyFields.TAX_RATES: DEFAULT_TAX_RATES  # list with typical tax rates. first used as default
    },
    COMPANY_DEFAULT_FIELD: {
        ECompanyFields.QUARTERLY_SALES_TAX: True,  # True: quarterly UST; False: monthly UST
        ECompanyFields.PAID: False,  # default paid status for receipt
        ECompanyFields.CASH_PAID: False,  # default cash paid status for receipt
        ECompanyFields.INCOME_GROUP: "",  # default income group
        ECompanyFields.EXPENDITURE_GROUP: "",  # default expenditure group
        ECompanyFields.GROUPS: [],  # receipt groups
        ECompanyFields.INVOICE_NUMBER: "",  # pattern for new invoice numbers
        ECompanyFields.PAYMENT_DAYS: 14,  # payment days
        ECompanyFields.PAYMENT_PURPOSE: "",  # payment purpose
        ECompanyFields.MAIL_SUBJECT: DEFAULT_MAIL_SUBJECT,  # mail subject
        ECompanyFields.MAIL_TEXT: DEFAULT_MAIL_TEXT  # mail text
    }
}


def validate_company(data: dict[str, Any]) -> list[Any]:
    """!
    @brief Validate company data against schema.
    @param data : company data to validate.
    @return List of validation errors.
    """
    _, errors = validate_data(data, COMPANY_SCHEMA_FILE)
    return errors


def read_company(path: str) -> dict[str, Any] | None:
    """!
    @brief Read company data.
    @param path : data directory path.
    @return Company data dictionary or None if not found.
    """
    companies = read_json_files(os.path.join(path, COMPANY_FOLDER), COMPANY_TEMPLATE)
    return companies[0] if companies else None  # only one company data possible


def add_company(path: str, is_git_add_enabled: bool, company: dict[Any, Any], company_id: str | None = None, rename: bool = False) -> None:
    """!
    @brief Add or update company data. An existing file that is not readable is not overwritten, an OSError is raised instead.
    @param path : data directory path.
    @param is_git_add_enabled : whether to git-add a new file.
    @param company : company data to export.
    @param company_id : unique company identifier.
    @param rename : whether to rename the file to the default name company_data.json.
    """
    company_file = os.path.join(path, COMPANY_FOLDER, f"{COMPANY_FILE_TITLE}{JSON_TYPE}")
    if (company_id is None) and os.path.exists(company_file):
        raise FileExistsError(errno.EEXIST, "Company data already exists", company_file)
    uid = set_general_json_data(company, COMPANY_TYPE, ECompanyFields.JSON_TYPE,
                                ECompanyFields.JSON_VERSION, JSON_VERSION_COMPANY,
                                ECompanyFields.ID, company_id)
    instance = fill_data(COMPANY_TEMPLATE, company)
    id_field = ECompanyFields.ID if (company_id is not None) else None
    add_json(is_git_add_enabled, instance, COMPANY_FILE_TITLE, uid, os.path.join(path, COMPANY_FOLDER), id_field=id_field, rename=rename)
