"""!
********************************************************************************
@file   ubl_convert.py
@brief  Read XRechnung invoices and credit notes in the UBL syntax. drafthorse only supports the CII syntax.
********************************************************************************
"""

import re
from datetime import datetime
from typing import Any
from lxml import etree

from Source.Model.data_handler import DATE_FORMAT_XML
from Source.Model.ZUGFeRD.drafthorse_convert import convert_facturx_to_json, convert_to_amount, get_vat_key

UBL_NAMESPACE = "urn:oasis:names:specification:ubl:schema:xsd:"
NAMESPACES = {
    "cac": f"{UBL_NAMESPACE}CommonAggregateComponents-2",
    "cbc": f"{UBL_NAMESPACE}CommonBasicComponents-2"
}
UBL_ROOT_TAGS = {f"{{{UBL_NAMESPACE}{name}-2}}{name}" for name in ("Invoice", "CreditNote")}
VAT_SCHEME = "VAT"  # scheme of a VAT ID, all others are tax numbers
SEPA_SCHEME = "SEPA"  # scheme of a creditor ID, this is no identifier of the seller
TENDER_TYPE_CODE = "50"
OBJECT_TYPE_CODE = "130"
NOTE_CODE_REGEX = r"^#[A-Z]{2,3}#"  # code for the subject in front of a note (BT-21)
DATE_LENGTH = 10  # a time zone may follow after the date


def parse_ubl(xml_content: bytes) -> etree._Element | None:
    """!
    @brief Parse an XML file if it is an UBL invoice.
    @param xml_content : XML content.
    @return root element or None if the file is not readable or no UBL invoice.
    """
    try:
        root = etree.fromstring(xml_content, etree.XMLParser(resolve_entities=False, no_network=True))
    except (etree.LxmlError, ValueError):
        root = None
    return root if (root is not None) and (root.tag in UBL_ROOT_TAGS) else None


def is_ubl_invoice(xml_content: bytes) -> bool:
    """!
    @brief Check if an XML file is an invoice or credit note in the UBL syntax.
    @param xml_content : XML content.
    @return True for an UBL invoice.
    """
    return parse_ubl(xml_content) is not None


def find_elements(element: etree._Element | None, path: str) -> list[etree._Element]:
    """!
    @brief Find all elements of a path.
    @param element : parent element, None if it does not exist.
    @param path : path with the prefixes cac and cbc.
    @return found elements.
    """
    return element.findall(path, NAMESPACES) if element is not None else []


def get_element(element: etree._Element | None, path: str) -> etree._Element | None:
    """!
    @brief Get the first element of a path.
    @param element : parent element, None if it does not exist.
    @param path : path with the prefixes cac and cbc.
    @return first element or None if there is none.
    """
    return next(iter(find_elements(element, path)), None)


def get_text(element: etree._Element | None, path: str) -> str:
    """!
    @brief Get the text of the first element of a path.
    @param element : parent element, None if it does not exist.
    @param path : path with the prefixes cac and cbc.
    @return text or an empty string if there is none.
    """
    return (element.findtext(path, "", NAMESPACES) or "").strip() if element is not None else ""


def get_number(element: etree._Element | None, path: str, default: float = 0) -> float:
    """!
    @brief Get the number of the first element of a path. A ValueError is raised if the text is no number.
    @param element : parent element, None if it does not exist.
    @param path : path with the prefixes cac and cbc.
    @param default : value if there is no number.
    @return number.
    """
    return float(get_text(element, path) or default)


def get_date(element: etree._Element | None, path: str) -> str:
    """!
    @brief Get the date of the first element of a path. A ValueError is raised if the text is no date.
    @param element : parent element, None if it does not exist.
    @param path : path with the prefixes cac and cbc.
    @return date in the format YYYY-MM-DD or an empty string if there is none.
    """
    date_text = get_text(element, path)[:DATE_LENGTH]
    if date_text:
        datetime.strptime(date_text, DATE_FORMAT_XML)
    return date_text


def get_attribute(element: etree._Element | None, path: str, name: str) -> str:
    """!
    @brief Get an attribute of the first element of a path.
    @param element : parent element, None if it does not exist.
    @param path : path with the prefixes cac and cbc.
    @param name : name of the attribute.
    @return value or an empty string if there is none.
    """
    found_element = get_element(element, path)
    return (found_element.get(name) or "") if found_element is not None else ""


def convert_address(address: etree._Element | None) -> dict[str, str]:
    """!
    @brief Convert an address.
    @param address : address element, None if it does not exist.
    @return address as JSON dictionary.
    """
    return {
        "line1": get_text(address, "cbc:StreetName"),
        "line2": get_text(address, "cbc:AdditionalStreetName"),
        "line3": get_text(address, "cac:AddressLine/cbc:Line"),
        "postCode": get_text(address, "cbc:PostalZone"),
        "city": get_text(address, "cbc:CityName"),
        "countryCode": get_text(address, "cac:Country/cbc:IdentificationCode"),
        "region": get_text(address, "cbc:CountrySubentity")
    }


def convert_party(party: etree._Element | None) -> dict[str, Any]:
    """!
    @brief Convert the seller or the buyer.
    @param party : party element, None if it does not exist.
    @return party as JSON dictionary.
    """
    tax_ids = {"vatId": "", "taxId": ""}
    for tax_scheme in find_elements(party, "cac:PartyTaxScheme"):
        key = "vatId" if get_text(tax_scheme, "cac:TaxScheme/cbc:ID").upper() == VAT_SCHEME else "taxId"
        tax_ids[key] = get_text(tax_scheme, "cbc:CompanyID")
    party_ids = [(entry.text or "").strip() for entry in find_elements(party, "cac:PartyIdentification/cbc:ID") if entry.get("schemeID") != SEPA_SCHEME]
    trade_name = get_text(party, "cac:PartyName/cbc:Name")
    return {
        "name": get_text(party, "cac:PartyLegalEntity/cbc:RegistrationName") or trade_name,  # (BT-27) (BT-44)
        "tradeName": trade_name,  # (BT-28) (BT-45)
        "id": party_ids[0] if party_ids else "",  # (BT-29) (BT-46)
        "tradeId": get_text(party, "cac:PartyLegalEntity/cbc:CompanyID"),  # (BT-30) (BT-47)
        **tax_ids,  # (BT-31) (BT-32) (BT-48)
        "legalInfo": get_text(party, "cac:PartyLegalEntity/cbc:CompanyLegalForm"),  # (BT-33)
        "electronicAddress": get_text(party, "cbc:EndpointID"),  # (BT-34) (BT-49)
        "electronicAddressTypeCode": get_attribute(party, "cbc:EndpointID", "schemeID"),
        "address": convert_address(get_element(party, "cac:PostalAddress")),
        "contact": {
            "name": get_text(party, "cac:Contact/cbc:Name"),  # (BT-41) (BT-56)
            "email": get_text(party, "cac:Contact/cbc:ElectronicMail"),  # (BT-43) (BT-58)
            "phone": get_text(party, "cac:Contact/cbc:Telephone")  # (BT-42) (BT-57)
        }
    }


def convert_references(root: etree._Element) -> dict[str, Any]:
    """!
    @brief Convert the references to other documents.
    @param root : root element of the invoice.
    @return references as JSON dictionary.
    """
    additional_references = [(get_text(entry, "cbc:DocumentTypeCode"), get_text(entry, "cbc:ID")) for entry in find_elements(root, "cac:AdditionalDocumentReference")]
    tender_id = get_text(root, "cac:OriginatorDocumentReference/cbc:ID")
    project_id = get_text(root, "cac:ProjectReference/cbc:ID")
    if not project_id:  # a credit note has no own element for the project
        project_id = next((reference_id for type_code, reference_id in additional_references if type_code == TENDER_TYPE_CODE), "")
    invoice_reference = get_element(root, "cac:BillingReference/cac:InvoiceDocumentReference")
    return {
        "projectReference": project_id,  # Projektnummer (BT-11)
        "contractReference": get_text(root, "cac:ContractDocumentReference/cbc:ID"),  # Vertragsnummer (BT-12)
        "purchaseOrderReference": get_text(root, "cac:OrderReference/cbc:ID"),  # Bestellnummer (BT-13)
        "salesOrderReference": get_text(root, "cac:OrderReference/cbc:SalesOrderID"),  # Auftragsnummer (BT-14)
        "receivingAdviceReference": {"id": get_text(root, "cac:ReceiptDocumentReference/cbc:ID"),  # Wareneingangsmeldung (BT-15)
                                     "issueDate": get_date(root, "cac:ReceiptDocumentReference/cbc:IssueDate")},
        "despatchAdviceReference": {"id": get_text(root, "cac:DespatchDocumentReference/cbc:ID"),  # Versandanzeige (BT-16)
                                    "issueDate": get_date(root, "cac:DespatchDocumentReference/cbc:IssueDate")},
        "tenderReferences": [{"id": tender_id, "typeCode": TENDER_TYPE_CODE}] if tender_id else [],  # Ausschreibung/Los (BT-17)
        "objectReferences": [{"id": reference_id, "typeCode": type_code} for type_code, reference_id in additional_references if type_code == OBJECT_TYPE_CODE],  # (BT-18)
        "buyerAccountingAccounts": [{"id": get_text(root, "cbc:AccountingCost")}],  # Buchungskonto des Käufers (BT-19)
        "invoiceReferences": [{"id": get_text(invoice_reference, "cbc:ID"), "issueDate": get_date(invoice_reference, "cbc:IssueDate")}]  # (BT-25) (BT-26)
    }


def convert_payment(root: etree._Element) -> dict[str, Any]:
    """!
    @brief Convert the payment details.
    @param root : root element of the invoice.
    @return payment details as JSON dictionary.
    """
    methods = []
    for payment in find_elements(root, "cac:PaymentMeans"):
        account = get_element(payment, "cac:PayeeFinancialAccount")
        methods.append({
            "typeCode": get_text(payment, "cbc:PaymentMeansCode"),  # Zahlungsart (BT-81)
            "accountName": get_text(account, "cbc:Name"),  # Kontoinhaber (BT-85)
            "iban": get_text(account, "cbc:ID"),  # IBAN (BT-84)
            "bic": get_text(account, "cac:FinancialInstitutionBranch/cbc:ID")  # BIC (BT-86)
        })
    return {
        "methods": methods,
        "reference": get_text(root, "cac:PaymentMeans/cbc:PaymentID"),  # Verwendungszweck (BT-83)
        "terms": get_text(root, "cac:PaymentTerms/cbc:Note")  # Zahlungsbedingungen (BT-20)
    }


def convert_allowance_charges(element: etree._Element, has_tax: bool) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """!
    @brief Convert the allowances and charges of the invoice or of an item.
    @param element : root element or element of the item.
    @param has_tax : True if the entries have their own tax rate, this is only the case for the whole invoice.
    @return allowances and charges as JSON dictionaries.
    """
    allowances = []
    charges = []
    for entry in find_elements(element, "cac:AllowanceCharge"):
        data: dict[str, Any] = {
            "basisAmount": get_number(entry, "cbc:BaseAmount"),
            "percent": get_number(entry, "cbc:MultiplierFactorNumeric"),
            "netAmount": get_number(entry, "cbc:Amount"),
            "reason": get_text(entry, "cbc:AllowanceChargeReason"),
            "reasonCode": get_text(entry, "cbc:AllowanceChargeReasonCode")
        }
        if has_tax:
            data["vatRate"] = get_number(entry, "cac:TaxCategory/cbc:Percent")
            data["vatCode"] = get_text(entry, "cac:TaxCategory/cbc:ID")
        if get_text(entry, "cbc:ChargeIndicator").lower() in ("true", "1"):
            charges.append(data)
        else:
            allowances.append(data)
    return allowances, charges


def convert_item(line: etree._Element) -> dict[str, Any]:
    """!
    @brief Convert an item.
    @param line : line element of an invoice or credit note.
    @return item as JSON dictionary.
    """
    quantity_path = "cbc:InvoicedQuantity" if get_element(line, "cbc:InvoicedQuantity") is not None else "cbc:CreditedQuantity"
    allowances, charges = convert_allowance_charges(line, has_tax=False)
    return {
        "name": get_text(line, "cac:Item/cbc:Name"),  # Name (BT-153)
        "vatRate": get_number(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:Percent"),  # Steuersatz (BT-152)
        "vatCode": get_text(line, "cac:Item/cac:ClassifiedTaxCategory/cbc:ID"),  # Steuerkategorie (BT-151)
        "id": get_text(line, "cac:Item/cac:SellersItemIdentification/cbc:ID"),  # Artikel-Nr. (BT-155)
        "billingPeriodStart": get_date(line, "cac:InvoicePeriod/cbc:StartDate"),  # Startdatum (BT-134)
        "billingPeriodEnd": get_date(line, "cac:InvoicePeriod/cbc:EndDate"),  # Enddatum (BT-135)
        "orderPosition": get_text(line, "cac:OrderLineReference/cbc:LineID"),  # Auftragsposition (BT-132)
        "objectReferences": [{"id": get_text(line, "cac:DocumentReference/cbc:ID"),  # Objektreferenz (BT-128)
                              "typeCode": get_text(line, "cac:DocumentReference/cbc:DocumentTypeCode")}],
        "description": get_text(line, "cac:Item/cbc:Description"),  # Beschreibung (BT-154)
        "quantity": get_number(line, quantity_path),  # Menge (BT-129)
        "quantityUnit": get_attribute(line, quantity_path, "unitCode"),  # Einheit (BT-130)
        "netUnitPrice": get_number(line, "cac:Price/cbc:PriceAmount"),  # Einzelpreis (Netto) (BT-146)
        "basisQuantity": get_number(line, "cac:Price/cbc:BaseQuantity") or 1.0,  # Basismenge (BT-149)
        "netAmount": get_number(line, "cbc:LineExtensionAmount"),  # Gesamtpreis (Netto) (BT-131)
        "allowances": allowances,
        "charges": charges
    }


def convert_taxes(root: etree._Element) -> dict[str, dict[str, Any]]:
    """!
    @brief Convert the tax breakdown.
    @param root : root element of the invoice.
    @return tax breakdown as JSON dictionary.
    """
    taxes = {}
    for subtotal in find_elements(root, "cac:TaxTotal/cac:TaxSubtotal"):
        category = get_element(subtotal, "cac:TaxCategory")
        vat_code = get_text(category, "cbc:ID")  # Steuerkategorie (BT-118)
        vat_rate = get_number(category, "cbc:Percent")  # Steuersatz (BT-119)
        taxes[get_vat_key(vat_code, vat_rate)] = {
            "code": vat_code,
            "exemptionReason": get_text(category, "cbc:TaxExemptionReason"),  # Befreiungsgrund (BT-120)
            "exemptionReasonCode": get_text(category, "cbc:TaxExemptionReasonCode"),  # Code für Befreiungsgrund (BT-121)
            "netAmount": get_number(subtotal, "cbc:TaxableAmount"),  # Gesamt (Netto) (BT-116)
            "rate": vat_rate,
            "vatAmount": get_number(subtotal, "cbc:TaxAmount")  # Steuerbetrag (BT-117)
        }
    return taxes


def convert_totals(root: etree._Element, currency_code: str) -> dict[str, float | None]:
    """!
    @brief Convert the totals.
    @param root : root element of the invoice.
    @param currency_code : currency of the invoice. The tax may be given in a second currency too.
    @return totals as JSON dictionary.
    """
    totals = get_element(root, "cac:LegalMonetaryTotal")
    tax_amounts = [entry for entry in find_elements(root, "cac:TaxTotal/cbc:TaxAmount") if entry.get("currencyID", currency_code) == currency_code]
    return {
        "itemsNetAmount": convert_to_amount(get_text(totals, "cbc:LineExtensionAmount")),  # Summe Positionen (Netto) (BT-106)
        "chargesNetAmount": convert_to_amount(get_text(totals, "cbc:ChargeTotalAmount")),  # Summe Zuschläge (Netto) (BT-108)
        "allowancesNetAmount": convert_to_amount(get_text(totals, "cbc:AllowanceTotalAmount")),  # Summe Nachlässe (Netto) (BT-107)
        "netAmount": convert_to_amount(get_text(totals, "cbc:TaxExclusiveAmount")),  # Gesamt (Netto) (BT-109)
        "vatAmount": convert_to_amount(tax_amounts[0].text) if tax_amounts else None,  # Summe Umsatzsteuer (BT-110)
        "grossAmount": convert_to_amount(get_text(totals, "cbc:TaxInclusiveAmount")),  # Gesamt (Brutto) (BT-112)
        "paidAmount": convert_to_amount(get_text(totals, "cbc:PrepaidAmount")),  # Gezahlter Betrag (BT-113)
        "roundingAmount": convert_to_amount(get_text(totals, "cbc:PayableRoundingAmount")),  # Rundungsbetrag (BT-114)
        "dueAmount": convert_to_amount(get_text(totals, "cbc:PayableAmount"))  # Fälliger Betrag (BT-115)
    }


def convert_ubl_to_json(xml_content: bytes) -> dict[str, Any]:
    """!
    @brief Convert an UBL invoice or credit note to the same JSON structure as convert_facturx_to_json.
    @param xml_content : XML content.
    @return invoice data as JSON dictionary. A ValueError is raised if the file is no UBL invoice or has invalid data.
    """
    root = parse_ubl(xml_content)
    if root is None:
        raise ValueError("File is no UBL invoice")
    issue_date = get_date(root, "cbc:IssueDate")
    if not issue_date:
        raise ValueError("Issue date is missing")
    currency_code = get_text(root, "cbc:DocumentCurrencyCode")
    delivery = get_element(root, "cac:Delivery")
    allowances, charges = convert_allowance_charges(root, has_tax=True)
    return {
        "number": get_text(root, "cbc:ID"),  # Rechnungsnummer (BT-1)
        "issueDate": issue_date,  # Rechnungsdatum (BT-2)
        "typeCode": get_text(root, "cbc:InvoiceTypeCode") or get_text(root, "cbc:CreditNoteTypeCode"),  # Rechnungstyp (BT-3)
        "currencyCode": currency_code,  # Währung (BT-5)
        "dueDate": get_date(root, "cbc:DueDate") or get_date(root, "cac:PaymentMeans/cbc:PaymentDueDate"),  # Fälligkeitsdatum (BT-9)
        "deliveryDate": get_date(delivery, "cbc:ActualDeliveryDate"),  # Leistungs-/Lieferdatum (BT-72)
        "billingPeriodStartDate": get_date(root, "cac:InvoicePeriod/cbc:StartDate"),  # Abrechnungszeitraum von (BT-73)
        "billingPeriodEndDate": get_date(root, "cac:InvoicePeriod/cbc:EndDate"),  # Abrechnungszeitraum bis (BT-74)
        "buyerReference": get_text(root, "cbc:BuyerReference"),  # Käuferreferenz (BT-10)
        **convert_references(root),
        "note": "\n".join(re.sub(NOTE_CODE_REGEX, "", (note.text or "").strip()) for note in find_elements(root, "cbc:Note")),  # Bemerkung (BT-22)
        "seller": convert_party(get_element(root, "cac:AccountingSupplierParty/cac:Party")),
        "buyer": convert_party(get_element(root, "cac:AccountingCustomerParty/cac:Party")),
        "payment": convert_payment(root),
        "delivery": {
            "recipientName": get_text(delivery, "cac:DeliveryParty/cac:PartyName/cbc:Name"),  # Name des Empfängers (BT-70)
            "locationId": get_text(delivery, "cac:DeliveryLocation/cbc:ID"),  # Kennung des Lieferorts (BT-71)
            "address": convert_address(get_element(delivery, "cac:DeliveryLocation/cac:Address"))
        },
        "items": [convert_item(line) for line in find_elements(root, "cac:InvoiceLine") + find_elements(root, "cac:CreditNoteLine")],
        "allowances": allowances,
        "charges": charges,
        "taxes": convert_taxes(root),
        "totals": convert_totals(root, currency_code)
    }


def convert_invoice_to_json(xml_content: bytes) -> dict[str, Any]:
    """!
    @brief Convert an e-invoice in the UBL or CII syntax to a JSON dictionary.
    @param xml_content : XML content.
    @return invoice data as JSON dictionary.
    """
    return convert_ubl_to_json(xml_content) if is_ubl_invoice(xml_content) else convert_facturx_to_json(xml_content)
