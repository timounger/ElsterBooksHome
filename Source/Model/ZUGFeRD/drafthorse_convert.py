"""!
********************************************************************************
@file   drafthorse_convert.py
@brief  Convert and normalize values for ZUGFeRD invoice processing.
********************************************************************************
"""

# pylint: disable=protected-access
from datetime import date, datetime
from typing import Any
from decimal import Decimal, ROUND_HALF_UP
from drafthorse.models.document import Document

from Source.Model.data_handler import DATE_FORMAT_XML

ADDRESS_STRUCTURE = dict.fromkeys(("line1", "line2", "line3", "postCode", "city", "countryCode", "region"), str)
CONTACT_STRUCTURE = dict.fromkeys(("name", "email", "phone", "fax"), str)
REFERENCE_STRUCTURE = {"id": str, "issueDate": date}
PARTY_STRUCTURE = dict.fromkeys(("name", "tradeName", "id", "tradeId", "vatId", "taxId", "weeeId", "legalInfo", "electronicAddress", "websiteText", "logoData"), str) \
    | {"address": ADDRESS_STRUCTURE, "contact": CONTACT_STRUCTURE}
ALLOWANCE_CHARGE_STRUCTURE = dict.fromkeys(("basisAmount", "netAmount", "percent", "vatRate"), float) | dict.fromkeys(("reason", "reasonCode", "vatCode"), str)
ITEM_STRUCTURE = dict.fromkeys(("quantity", "netUnitPrice", "vatRate", "basisQuantity"), float) \
    | dict.fromkeys(("name", "id", "description", "vatCode", "quantityUnit", "orderPosition"), str) \
    | {"billingPeriodStart": date, "billingPeriodEnd": date, "objectReferences": [REFERENCE_STRUCTURE]}
TAX_STRUCTURE = dict.fromkeys(("rate", "netAmount", "vatAmount"), float) | dict.fromkeys(("code", "exemptionReason", "exemptionReasonCode"), str)
# fields of a template that are used by the import with their type, a list contains the structure of its entries
TEMPLATE_STRUCTURE = dict.fromkeys(("title", "typeCode", "currencyCode", "note", "introText"), str) | {
    "receivingAdviceReference": REFERENCE_STRUCTURE,
    "despatchAdviceReference": REFERENCE_STRUCTURE,
    "tenderReferences": [REFERENCE_STRUCTURE],
    "objectReferences": [REFERENCE_STRUCTURE],
    "buyerAccountingAccounts": [REFERENCE_STRUCTURE],
    "invoiceReferences": [REFERENCE_STRUCTURE],
    "seller": PARTY_STRUCTURE,
    "buyer": PARTY_STRUCTURE,
    "payment": {"methods": [dict.fromkeys(("typeCode", "accountName", "iban", "bic", "bankName"), str)]},
    "delivery": {"recipientName": str, "locationId": str, "address": ADDRESS_STRUCTURE},
    "items": [ITEM_STRUCTURE],
    "allowances": [ALLOWANCE_CHARGE_STRUCTURE],
    "charges": [ALLOWANCE_CHARGE_STRUCTURE],
    "totals": dict.fromkeys(("grossAmount", "paidAmount", "roundingAmount"), float)
}


class TemplateError(Exception):
    """!
    @brief A file is no invoice template or has invalid data. The message is shown to the user.
    """


def remove_empty_entries(data: Any) -> Any:
    """!
    @brief Remove all entries that are None, the import uses the default values for missing entries.
    @param data : JSON data.
    @return data without None entries.
    """
    if isinstance(data, dict):
        data = {key: remove_empty_entries(value) for key, value in data.items() if value is not None}
    elif isinstance(data, list):
        data = [remove_empty_entries(value) for value in data if value is not None]
    return data


def is_date_text(data: Any) -> bool:
    """!
    @brief Check if an entry of a template is a date.
    @param data : entry to check.
    @return True for a valid date text or an empty text.
    """
    is_valid = isinstance(data, str)
    if is_valid and data:
        try:
            datetime.strptime(data, DATE_FORMAT_XML)
        except ValueError:
            is_valid = False
    return is_valid


def find_invalid_entry(data: Any, structure: Any, name: str = "") -> str | None:
    """!
    @brief Find the first entry of a template that has not the expected type. Missing and unknown entries are allowed.
    @param data : data to check.
    @param structure : expected type, structure of a dictionary or list with the structure of its entries.
    @param name : name of the checked entry.
    @return name of the invalid entry or None if the data is valid.
    """
    invalid_entry = None
    if isinstance(structure, dict):
        entries = [(data[key], entry_structure, f"{name}.{key}".strip(".")) for key, entry_structure in structure.items() if key in data] if isinstance(data, dict) else None
    elif isinstance(structure, list):
        entries = [(entry, structure[0], f"{name} {idx}") for idx, entry in enumerate(data, start=1)] if isinstance(data, list) else None
    elif structure is float:
        entries = [] if (isinstance(data, (int, float)) and not isinstance(data, bool)) else None
    elif structure is date:
        entries = [] if is_date_text(data) else None
    else:
        entries = [] if isinstance(data, structure) else None
    if entries is None:
        invalid_entry = name
    else:
        for entry in entries:
            invalid_entry = find_invalid_entry(*entry)
            if invalid_entry is not None:
                break
    return invalid_entry


def prepare_template(data: Any) -> dict[str, Any]:
    """!
    @brief Check the content of a JSON file before it is imported as invoice template and complete its tax entries.
    @param data : content of the file, None if it is not readable.
    @return data of the template without None entries. A TemplateError is raised if the data is not usable.
    """
    template = remove_empty_entries(data)
    if not isinstance(template, dict) or not isinstance(template.get("items"), list):  # e.g. the file of a receipt
        raise TemplateError("Die Datei ist beschädigt oder keine Rechnungsvorlage.")
    taxes = template.get("taxes", {})
    invalid_entry = find_invalid_entry(template, TEMPLATE_STRUCTURE)
    if (invalid_entry is None) and isinstance(taxes, dict):
        invalid_entry = find_invalid_entry(list(taxes.values()), [TAX_STRUCTURE], "taxes")
    elif invalid_entry is None:
        invalid_entry = "taxes"
    if invalid_entry is not None:
        raise TemplateError(f"Die Vorlage hat einen ungültigen Wert bei „{invalid_entry}“ und wurde nicht importiert.")
    template["taxes"] = {key: {"code": "", "rate": 0, "netAmount": 0, "vatAmount": 0, "exemptionReason": "", "exemptionReasonCode": ""} | tax_data for key, tax_data in taxes.items()}
    return template


def normalize_decimal(value: Any, max_decimals: int = 4) -> Decimal:
    """!
    @brief Normalize a number to a Decimal with a maximum number of decimal places.
    @param value : numeric value to normalize.
    @param max_decimals : maximum number of decimal places.
    @return normalized Decimal with trailing zeros removed.
    """
    d = Decimal(str(value)).quantize(Decimal(f"1.{'0' * max_decimals}"), rounding=ROUND_HALF_UP)
    s = format(d.normalize(), "f")  # Convert to f-format to avoid exponents
    if "." in s:  # If there is a decimal point, remove only superfluous decimal places.
        s = s.rstrip("0").rstrip(".")
    return Decimal(s)  # convert back to decimal


def get_vat_key(vat_code: str, vat_rate: Any) -> str:
    """!
    @brief Get the key of an entry in the tax breakdown.
    @param vat_code : tax category.
    @param vat_rate : tax rate in percent.
    @return key with tax category and rate, e.g. "S-19".
    """
    return f"{vat_code}-{normalize_decimal(vat_rate)}"


def convert_to_amount(entry: Any) -> float | None:
    """!
    @brief Convert an XML entry to a float amount.
    @param entry : XML value to convert.
    @return float amount or None if empty. Zero is a valid amount.
    """
    if (entry is not None) and str(entry).strip():
        return float(entry)
    return None


def convert_to_text(entry: Any) -> str:
    """!
    @brief Convert an XML entry to a text.
    @param entry : XML value to convert.
    @return text or empty string if not set. An empty XML element has the content None.
    """
    value = str(entry)
    return "" if value == "None" else value


def convert_to_date_string(entry: Any) -> str:
    """!
    @brief Convert an XML entry to a date string.
    @param entry : XML value to convert.
    @return date string or empty string if not set.
    """
    value = str(entry)
    if value in ["None", " ", ""]:
        return ""
    return value


def convert_facturx_to_json(xml_content: bytes) -> dict[str, Any]:
    """!
    @brief Convert Factur-X XML to JSON dictionary based on PDF24 e-invoice format.
    @param xml_content : Factur-X XML content as bytes.
    @return invoice data as JSON dictionary.
    """
    doc = Document.parse(xml_content)
    data: dict[str, Any] = {}
    # data[""] = doc.context.guideline_parameter.id  # Anwendungsempfehlung (BT-24) (fix not in json) Code: urn:cen.eu:en16931:2017 Codename: Profile EN16931
    # === Rechnungsdaten ===
    header = doc.header
    data["number"] = convert_to_text(header.id)  # Rechnungsnummer (BT-1)
    data["issueDate"] = convert_to_date_string(header.issue_date_time._value)  # Rechnungsdatum (BT-2)
    data["typeCode"] = convert_to_text(header.type_code)  # Rechnungstyp (BT-3) INVOICE_TYPE
    data["currencyCode"] = convert_to_text(doc.trade.settlement.currency_code)  # Währung (BT-5) CURRENCY
    if doc.trade.settlement.terms.children:
        data["dueDate"] = convert_to_date_string(doc.trade.settlement.terms.children[0].due._value)  # Fälligkeitsdatum (BT-9)
    else:
        data["dueDate"] = ""
    data["deliveryDate"] = convert_to_date_string(doc.trade.delivery.event.occurrence._value)  # Leistungs-/Lieferdatum (BT-72)
    data["billingPeriodStartDate"] = convert_to_date_string(doc.trade.settlement.period.start)  # Leistungs-/Abrechnungszeitraum von (BT-73)
    data["billingPeriodEndDate"] = convert_to_date_string(doc.trade.settlement.period.end)  # Leistungs-/Abrechnungszeitraum bis (BT-74)
    data["buyerReference"] = convert_to_text(doc.trade.agreement.buyer_reference)  # Käuferreferenz (BT-10)
    data["projectReference"] = convert_to_text(doc.trade.agreement.procuring_project_type.id)  # Projektnummer (BT-11)
    data["contractReference"] = convert_to_text(doc.trade.agreement.contract.issuer_assigned_id._text)  # Vertragsnummer (BT-12)
    data["purchaseOrderReference"] = convert_to_text(doc.trade.agreement.buyer_order.issuer_assigned_id._text)  # Bestellnummer (BT-13)
    data["salesOrderReference"] = convert_to_text(doc.trade.agreement.seller_order.issuer_assigned_id._text)  # Auftragsnummer (BT-14)
    data_receiving_advice_reference = data.setdefault("receivingAdviceReference", {})
    data_receiving_advice_reference["id"] = convert_to_text(doc.trade.delivery.receiving_advice.issuer_assigned_id._text)  # Wareneingangsmeldung Nummer (BT-15)
    data_receiving_advice_reference["issueDate"] = convert_to_date_string(doc.trade.delivery.receiving_advice.issue_date_time._value)  # Wareneingangsmeldung Datum (BT-15)
    data_despatch_advice_reference = data.setdefault("despatchAdviceReference", {})
    data_despatch_advice_reference["id"] = convert_to_text(doc.trade.delivery.despatch_advice.issuer_assigned_id._text)  # Versandanzeige Nummer (BT-16)
    data_despatch_advice_reference["issueDate"] = convert_to_date_string(doc.trade.delivery.despatch_advice.issue_date_time._value)  # Versandanzeige Datum (BT-16)
    data_tender_references = data.setdefault("tenderReferences", [])
    data_object_references = data.setdefault("objectReferences", [])
    for child in doc.trade.agreement.additional_references.children:
        type_code = convert_to_text(child.type_code)
        reference = {}
        if type_code == "50":  # Ausschreibung/Los (BT-17)
            reference["id"] = convert_to_text(child.issuer_assigned_id._text)
            reference["typeCode"] = type_code
            data_tender_references.append(reference)
        elif type_code == "130":  # Objektreferenz (BT-18)
            reference["id"] = convert_to_text(child.issuer_assigned_id._text)
            reference["typeCode"] = type_code
            data_object_references.append(reference)
    data_buyer_accounting_accounts = data.setdefault("buyerAccountingAccounts", [])
    data_account = {}
    data_account["id"] = convert_to_text(doc.trade.settlement.accounting_account.id)  # Buchungskonto des Käufers (BT-19)
    data_buyer_accounting_accounts.append(data_account)
    data_invoice_references = data.setdefault("invoiceReferences", [])
    data_invoice_reference = {}
    data_invoice_reference["id"] = convert_to_text(doc.trade.settlement.invoice_referenced_document.issuer_assigned_id._text)  # Rechnungsreferenz ID (BT-25)
    data_invoice_reference["issueDate"] = convert_to_date_string(doc.trade.settlement.invoice_referenced_document.issue_date_time._value)  # Rechnungsreferenz Datum (BT-26)
    data_invoice_references.append(data_invoice_reference)
    notes = [note for child in header.notes.children if (note := convert_to_text(child.content))]
    data["note"] = "\n".join(notes)  # Freitext zur Rechnung (BT-22)
    # === Rechnungssteller ===
    seller = doc.trade.agreement.seller
    data_seller = data.setdefault("seller", {})
    data_seller["name"] = convert_to_text(seller.name)  # Unternehmen (BT-27)
    # Handelsname (BT-28) Ein Name, unter dem der Verkäufer bekannt ist, sofern abweichend vom Namen des Verkäufers (auch als Firmenname bekannt)
    data_seller["tradeName"] = convert_to_text(seller.legal_organization.trade_name)
    data_seller["id"] = convert_to_text(seller.id)  # Verkäuferkennung (BT-29) Kennung des Verkäufers
    data_seller["tradeId"] = convert_to_text(seller.legal_organization.id._text)  # Registernummer (BT-30)
    data_seller["taxId"] = ""
    data_seller["vatId"] = ""
    for child in seller.tax_registrations.children:
        if child.id._scheme_id == "FC":
            data_seller["taxId"] = convert_to_text(child.id._text)  # Steuernummer (BT-32)
        elif child.id._scheme_id == "VA":
            data_seller["vatId"] = convert_to_text(child.id._text)  # Umsatzsteuer-ID (BT-31)
    data_seller["legalInfo"] = convert_to_text(seller.description)  # Rechtliche Informationen (BT-33)
    data_seller["electronicAddress"] = convert_to_text(seller.electronic_address.uri_ID._text)  # Elektronische Adresse (BT-34)
    data_seller["electronicAddressTypeCode"] = convert_to_text(seller.electronic_address.uri_ID._scheme_id)  # Elektronische Adresse (schemeID) (BT-34)
    # Anschrift
    data_seller_address = data_seller.setdefault("address", {})
    data_seller_address["city"] = convert_to_text(seller.address.city_name)  # Ort (BT-37)
    data_seller_address["countryCode"] = convert_to_text(seller.address.country_id)  # Land (BT-40)
    data_seller_address["line1"] = convert_to_text(seller.address.line_one)  # Straße 1 (BT-35)
    data_seller_address["line2"] = convert_to_text(seller.address.line_two)  # Straße 2 (BT-36)
    data_seller_address["postCode"] = convert_to_text(seller.address.postcode)  # PLZ (BT-38)
    # Kontakt
    data_seller_contact = data_seller.setdefault("contact", {})
    data_seller_contact["name"] = convert_to_text(seller.contact.person_name)  # Kontakt Name (BT-41)
    data_seller_contact["email"] = convert_to_text(seller.contact.email.address)  # Kontakt E-Mail (BT-43)
    data_seller_contact["phone"] = convert_to_text(seller.contact.telephone.number)  # Kontakt Telefon (BT-42)
    # === Rechnungsempfänger ===
    buyer = doc.trade.agreement.buyer
    data_buyer = data.setdefault("buyer", {})
    data_buyer["name"] = convert_to_text(buyer.name)  # Unternehmen (BT-44)
    data_buyer["tradeName"] = convert_to_text(buyer.legal_organization.trade_name)  # Handelsname (BT-45)
    data_buyer["id"] = convert_to_text(buyer.id)  # Käuferkennung (BT-46) Kennung des Käufers
    data_buyer["tradeId"] = convert_to_text(buyer.legal_organization.id._text)  # Registernummer (BT-47)
    data_buyer["vatId"] = ""
    for child in buyer.tax_registrations.children:
        if child.id._scheme_id == "VA":
            data_buyer["vatId"] = convert_to_text(child.id._text)  # Umsatzsteuer-ID (BT-48)
    data_buyer["electronicAddress"] = convert_to_text(buyer.electronic_address.uri_ID._text)  # Elektronische Adresse (BT-49)
    data_buyer["electronicAddressTypeCode"] = convert_to_text(buyer.electronic_address.uri_ID._scheme_id)  # Elektronische Adresse (schemeID) (BT-49)
    # Anschrift
    data_buyer_address = data_buyer.setdefault("address", {})
    data_buyer_address["city"] = convert_to_text(buyer.address.city_name)  # Ort (BT-52)
    data_buyer_address["countryCode"] = convert_to_text(buyer.address.country_id)  # Land (BT-55)
    data_buyer_address["line1"] = convert_to_text(buyer.address.line_one)  # Straße 1 (BT-50)
    data_buyer_address["line2"] = convert_to_text(buyer.address.line_two)  # Straße 2 (BT-51)
    data_buyer_address["postCode"] = convert_to_text(buyer.address.postcode)  # PLZ (BT-53)
    # Kontakt
    data_buyer_contact = data_buyer.setdefault("contact", {})
    data_buyer_contact["name"] = convert_to_text(buyer.contact.person_name)  # Kontakt Name (BT-56)
    data_buyer_contact["email"] = convert_to_text(buyer.contact.email.address)  # Kontakt E-Mail (BT-58)
    data_buyer_contact["phone"] = convert_to_text(buyer.contact.telephone.number)  # Kontakt Telefon (BT-57)
    # === Zahlungsdetails ===
    data_payment = data.setdefault("payment", {})
    data_methods = data_payment.setdefault("methods", [])
    for payment in doc.trade.settlement.payment_means.children:
        data_method = {}
        data_method["typeCode"] = convert_to_text(payment.type_code)  # Zahlungsart (BT-81)
        data_method["accountName"] = convert_to_text(payment.payee_account.account_name)  # Kontoinhaber (BT-85)
        data_method["iban"] = convert_to_text(payment.payee_account.iban)  # IBAN (BT-84)
        data_method["bic"] = convert_to_text(payment.payee_institution.bic)  # BIC (BT-86)
        data_methods.append(data_method)  # several payment methods are possible
    # ---
    data_payment["reference"] = convert_to_text(doc.trade.settlement.payment_reference)  # Verwendungszweck (BT-83)
    if doc.trade.settlement.terms.children:
        data_payment["terms"] = convert_to_text(doc.trade.settlement.terms.children[0].description)  # Zahlungsbedingungen (BT-20)
    else:
        data_payment["terms"] = ""
    # === Lieferdetails ===
    delivery = doc.trade.delivery
    data_delivery = data.setdefault("delivery", {})
    data_delivery["recipientName"] = convert_to_text(delivery.ship_to.name)  # Name des Empfängers (BT-70)
    data_delivery["locationId"] = convert_to_text(delivery.ship_to.id)  # Kennung des Lieferorts (BT-71)
    # Lieferadresse
    data_delivery_address = data_delivery.setdefault("address", {})
    data_delivery_address["line1"] = convert_to_text(delivery.ship_to.address.line_one)  # Straße 1 (BT-75)
    data_delivery_address["line2"] = convert_to_text(delivery.ship_to.address.line_two)  # Straße 2 (BT-76)
    data_delivery_address["line3"] = convert_to_text(delivery.ship_to.address.line_three)  # Zusatz (BT-165)
    data_delivery_address["postCode"] = convert_to_text(delivery.ship_to.address.postcode)  # PLZ (BT-78)
    data_delivery_address["city"] = convert_to_text(delivery.ship_to.address.city_name)  # Ort (BT-77)
    data_delivery_address["countryCode"] = convert_to_text(delivery.ship_to.address.country_id)  # Land (BT-80)
    data_delivery_address["region"] = convert_to_text(delivery.ship_to.address.country_subdivision)  # Region (BT-79)
    # Positionen
    data_items = data.setdefault("items", [])
    for child in doc.trade.items.children:
        data_item: dict[str, Any] = {}
        # str(child.document.line_id) Position (BT-126) is index in array
        data_item["name"] = convert_to_text(child.product.name)  # Name (BT-153)
        data_item["vatRate"] = float(child.settlement.trade_tax.rate_applicable_percent._value or 0)  # Steuersatz (BT-152)
        data_item["vatCode"] = convert_to_text(child.settlement.trade_tax.category_code)  # Steuerkategorie (BT-151)
        data_item["id"] = convert_to_text(child.product.seller_assigned_id._text)  # Artikel-Nr. (BT-155)
        data_item["billingPeriodStart"] = convert_to_date_string(child.settlement.period.start)  # Startdatum (BT-134)
        data_item["billingPeriodEnd"] = convert_to_date_string(child.settlement.period.end)  # Enddatum (BT-135)
        data_item["orderPosition"] = convert_to_text(child.agreement.buyer_order.line_id)  # Auftragsposition (BT-132)
        data_item_object_references = data_item.setdefault("objectReferences", [])
        data_object = {}
        data_object["id"] = convert_to_text(child.settlement.additional_referenced_document.issuer_assigned_id._text)  # Objektreferenz (BT-128)
        data_object["typeCode"] = convert_to_text(child.settlement.additional_referenced_document.type_code)  # Objektreferenz (BT-128)
        data_item_object_references.append(data_object)
        data_item["description"] = convert_to_text(child.product.description)  # Beschreibung (BT-154)
        data_item["quantity"] = float(child.delivery.billed_quantity._amount or 0)  # Menge (BT-129)
        data_item["quantityUnit"] = convert_to_text(child.delivery.billed_quantity._unit_code)  # Einheit (BT-130) UNIT
        data_item["netUnitPrice"] = float(child.agreement.net.amount._value or 0)  # Einzelpreis (Netto) (BT-146)
        data_item["basisQuantity"] = float(child.agreement.net.basis_quantity._amount or 1)  # Basismenge (BT-149) note: or with 1 if value is empty use 1
        data_item["netAmount"] = float(child.settlement.monetary_summation.total_amount._value or 0)  # Gesamtpreis (Netto) (BT-131)
        # Nachlässe/Zuschläge
        data_item_charges = data_item.setdefault("charges", [])
        data_item_allowances = data_item.setdefault("allowances", [])
        for ac_child in child.settlement.allowance_charge.children:
            data_item_charge: dict[str, Any] = {}
            data_item_charge["basisAmount"] = float(ac_child.basis_amount._value or 0)  # Grundbetrag (nicht in PDF24 aber in xml)
            data_item_charge["percent"] = float(ac_child.calculation_percent._value or 0)  # Prozent (BT-138) (BT-143)
            data_item_charge["netAmount"] = float(ac_child.actual_amount._value or 0)  # Betrag (Netto) (BT-136) (BT-141)
            data_item_charge["reason"] = convert_to_text(ac_child.reason)  # Grund (BT-139) (BT-144)
            data_item_charge["reasonCode"] = convert_to_text(ac_child.reason_code._text)  # Code des Grundes (BT-140) (BT-145)
            is_charge = ac_child.indicator._value  # False: allowance; True: charge
            if is_charge:
                data_item_charges.append(data_item_charge)
            else:
                data_item_allowances.append(data_item_charge)
        data_items.append(data_item)
    # Nachlässe/Zuschläge
    data_charges = data.setdefault("charges", [])
    data_allowances = data.setdefault("allowances", [])
    for child in doc.trade.settlement.allowance_charge.children:
        data_charge: dict[str, Any] = {}
        data_charge["basisAmount"] = float(child.basis_amount._value or 0)  # Grundbetrag (BT-93) (BT-100)
        data_charge["percent"] = float(child.calculation_percent._value or 0)  # Prozent (BT-94) (BT-101)
        data_charge["netAmount"] = float(child.actual_amount._value or 0)  # Betrag (Netto) (BT-92) (BT-99)
        data_charge["reason"] = convert_to_text(child.reason)  # Grund (BT-97) (BT-104)
        data_charge["reasonCode"] = convert_to_text(child.reason_code._text)  # Code des Grundes (BT-98) (BT-105)
        data_charge["vatRate"] = float(child.trade_tax.rate_applicable_percent._value or 0)  # Steuersatz (BT-96) (BT-103)
        data_charge["vatCode"] = convert_to_text(child.trade_tax.category_code)  # Steuerkategorie (BT-95) (BT-102)
        is_charge = child.indicator._value  # False: allowance; True: charge
        if is_charge:
            data_charges.append(data_charge)
        else:
            data_allowances.append(data_charge)
    # Steuern
    data_taxes = data.setdefault("taxes", {})
    for child in doc.trade.settlement.trade_tax.children:
        tax_data: dict[str, Any] = {}
        vat_code = convert_to_text(child.category_code)
        tax_data["code"] = vat_code  # Steuerkategorie (BT-118)
        tax_data["exemptionReason"] = convert_to_text(child.exemption_reason)  # Befreiungsgrund (BT-120)
        tax_data["exemptionReasonCode"] = convert_to_text(child.exemption_reason_code)  # Code für Befreiungsgrund (BT-121)
        tax_data["netAmount"] = float(child.basis_amount._value or 0)  # Gesamt (Netto) (BT-116)
        vat_rate = float(child.rate_applicable_percent._value or 0)
        tax_data["rate"] = vat_rate  # Steuersatz (BT-119)
        tax_data["vatAmount"] = float(child.calculated_amount._value or 0)  # Steuerbetrag (BT-117)
        vat_key = get_vat_key(vat_code, vat_rate)
        data_taxes[vat_key] = tax_data
    # Gesamtsummen
    monetary_summation = doc.trade.settlement.monetary_summation
    data_totals = data.setdefault("totals", {})
    data_totals["itemsNetAmount"] = convert_to_amount(monetary_summation.line_total._value)  # Summe Positionen (Netto) (BT-106)
    data_totals["chargesNetAmount"] = convert_to_amount(monetary_summation.charge_total._value)  # Summe Zuschläge (Netto) (BT-108)
    data_totals["allowancesNetAmount"] = convert_to_amount(monetary_summation.allowance_total._value)  # Summe Nachlässe (Netto) (BT-107)
    data_totals["netAmount"] = convert_to_amount(monetary_summation.tax_basis_total._amount)  # Gesamt (Netto) (BT-109)
    data_totals["vatAmount"] = convert_to_amount(monetary_summation.tax_total._amount)  # Summe Umsatzsteuer (BT-110)
    data_totals["grossAmount"] = convert_to_amount(monetary_summation.grand_total._amount)  # Gesamt (Brutto) (BT-112)
    data_totals["paidAmount"] = convert_to_amount(monetary_summation.prepaid_total._value)  # Gezahlter Betrag (BT-113)
    data_totals["roundingAmount"] = convert_to_amount(monetary_summation.rounding_amount._value)  # Rundungsbetrag (BT-114)
    data_totals["dueAmount"] = convert_to_amount(monetary_summation.due_amount._value)  # Fälliger Betrag (BT-115)

    return data
