"""!
********************************************************************************
@file   vat_validation.py
@brief  VAT ID validation using regex and EU VIES web service.
********************************************************************************
"""

import logging
from typing import Any
import re
from zeep import Client
from zeep.transports import Transport

from PyQt6.QtCore import QThread, pyqtSignal

log = logging.getLogger(__name__)

VIES_WSDL = "https://ec.europa.eu/taxation_customs/vies/checkVatService.wsdl"
VIES_TIMEOUT = 15  # in seconds, otherwise the validation never ends if the server does not answer
VAT_COUNTRY_ERROR = "Umsatzsteuer-ID kann für dieses Land nicht geprüft werden."

# Rules for valid VAT IDs: https://de.wikipedia.org/wiki/Umsatzsteuer-Identifikationsnummer
VAT_PATTERNS = {
    "AT": r"^ATU[0-9]{8}$",  # Austria
    "BE": r"^BE[01]?[0-9]{9}$",  # Belgium, the leading digit is missing in the old format
    "BG": r"^BG[0-9]{9,10}$",  # Bulgaria
    "CY": r"^CY(?!12)[013459][0-9]{7}[A-Z]$",  # Cyprus
    "CZ": r"^CZ[0-9]{8,10}$",  # Czech Republic
    "DE": r"^DE[0-9]{9}$",  # Germany
    "DK": r"^DK[0-9]{8}$",  # Denmark
    "EE": r"^EE[0-9]{9}$",  # Estonia
    "GR": r"^EL[0-9]{9}$",  # Greece
    "ES": r"^ES[A-Z0-9][0-9]{7}[A-Z0-9]$",  # Spain
    "FI": r"^FI[0-9]{8}$",  # Finland
    "FR": r"^FR[A-HJ-NP-Z0-9]{2}[0-9]{9}$",  # France
    "HR": r"^HR[0-9]{11}$",  # Croatia
    "HU": r"^HU[0-9]{8}$",  # Hungary
    "IE": r"^IE(?:[0-9][0-9A-Z+*][0-9]{5}[A-Z]|[0-9]{7}[A-W][A-I])$",  # Ireland
    "IT": r"^IT[0-9]{11}$",  # Italy
    "LT": r"^LT([0-9]{9}|[0-9]{12})$",  # Lithuania
    "LU": r"^LU[0-9]{8}$",  # Luxembourg
    "LV": r"^LV[0-9]{11}$",  # Latvia
    "MT": r"^MT[0-9]{8}$",  # Malta
    "NL": r"^NL[0-9]{9}B[0-9]{2}$",  # Netherlands
    "PL": r"^PL[0-9]{10}$",  # Poland
    "PT": r"^PT[0-9]{9}$",  # Portugal
    "RO": r"^RO[0-9]{2,10}$",  # Romania
    "SE": r"^SE[0-9]{12}$",  # Sweden
    "SI": r"^SI[0-9]{8}$",  # Slovenia
    "SK": r"^SK[0-9]{10}$",  # Slovakia
    "XI": r"^XI([0-9]{9}|[0-9]{12}|GD[0-9]{3}|HA[0-9]{3})$",  # Northern Ireland
    # Non-EU countries
    "GB": r"^GB([0-9]{9}|[0-9]{12}|GD[0-9]{3}|HA[0-9]{3})$",  # UK / Isle of Man
    "SM": r"^SM([0-9]{3}|[0-9]{5})$",  # San Marino
}

COUNTRIES_WITHOUT_VIES = ("GB", "SM")  # the EU service does not know the VAT IDs of these countries


def is_vat_format_valid(vat_id: str, pattern: str | None = None) -> bool:
    """!
    @brief Check if VAT ID format is valid for a given country.
    @param vat_id : VAT ID to validate.
    @param pattern : optional regex pattern, overrides default country patterns.
    @return True if valid, False otherwise.
    """
    if pattern:
        return re.match(pattern, vat_id) is not None
    prefix = vat_id[:2]
    country_code = "GR" if prefix == "EL" else prefix  # Greek VAT IDs do not start with the country code
    country_pattern = VAT_PATTERNS.get(country_code)
    return (country_pattern is not None) and (re.match(country_pattern, vat_id) is not None)


def get_vat_format_error(vat_id: str) -> str:
    """!
    @brief Get the reason why a VAT ID can not be validated.
    @param vat_id : normalized VAT ID.
    @return user message, empty if the validation is possible.
    """
    prefix = vat_id[:2].upper()
    is_country_code = (len(prefix) == 2) and prefix.isalpha()
    if is_vat_format_valid(vat_id):
        error_text = VAT_COUNTRY_ERROR if prefix in COUNTRIES_WITHOUT_VIES else ""
    elif is_country_code and (prefix != "EL") and (prefix not in VAT_PATTERNS):
        error_text = VAT_COUNTRY_ERROR
    else:
        error_text = "Umsatzsteuer-ID hat ein ungültiges Format."
    return error_text


def normalize_vat_id(vat_id: str) -> str:
    """!
    @brief Correct the spelling of a VAT ID, e.g. "de 123 456 789" to "DE123456789".
    @param vat_id : entered VAT ID.
    @return VAT ID without spaces in upper case. Unknown formats are not changed.
    """
    normalized_vat_id = "".join(vat_id.split()).upper()
    return normalized_vat_id if is_vat_format_valid(normalized_vat_id) else vat_id.strip()


class VatValidation(QThread):
    """!
    @brief Threaded VAT validation using EU VIES service.
           Only the result of the last requested VAT ID is reported, the user interface is never blocked.
    """
    finish_signal = pyqtSignal(dict)

    def __init__(self) -> None:
        super().__init__()
        self.vat_id: str = ""  # requested VAT ID, empty if no result is required
        self.checked_vat_id: str = ""  # VAT ID the result belongs to
        self.result: dict[str, Any] = {}
        self.finished.connect(self.validation_finished)

    def request_validation(self, vat_id: str) -> None:
        """!
        @brief Validate a VAT ID in the background. A running validation of another VAT ID is discarded.
        @param vat_id : VAT ID to validate.
        """
        self.vat_id = vat_id
        self.start()  # ignored if still running, then started again by validation_finished

    def cancel_validation(self) -> None:
        """!
        @brief Discard the result of a running validation.
        """
        self.vat_id = ""

    def validation_finished(self) -> None:
        """!
        @brief Report the result, or start again if another VAT ID has been requested in the meantime.
        """
        if self.vat_id:
            if self.checked_vat_id == self.vat_id:
                self.finish_signal.emit(self.result)
            else:
                self.start()

    def validate_vat(self, vat_id: str) -> dict[str, Any]:
        """!
        @brief Validate VAT ID with EU VIES web service.
        @param vat_id : VAT ID to validate.
        @return dict with keys valid/name/address on success, or error on failure.
        """
        vat_result: dict[str, Any] = {}

        country_code = vat_id[:2]
        vat_number = vat_id[2:]

        try:
            # Suppress zeep warning about forcing soap:address to HTTPS
            logging.getLogger("zeep.wsdl.bindings.soap").setLevel(logging.ERROR)
            client = Client(VIES_WSDL, transport=Transport(timeout=VIES_TIMEOUT, operation_timeout=VIES_TIMEOUT))
            result = client.service.checkVat(
                countryCode=country_code,
                vatNumber=vat_number
            )
            vat_result = {
                "valid": result.valid,
                "name": result.name,
                "address": result.address
            }
        except Exception as e:
            vat_result = {"error": str(e)}
            log.warning("VAT validation error for %s: %s", vat_id, e)

        return vat_result

    def run(self) -> None:
        """!
        @brief Run VAT validation. The result is reported by validation_finished.
        """
        vat_id = self.vat_id
        self.result = self.validate_vat(vat_id) if vat_id else {}
        self.checked_vat_id = vat_id
