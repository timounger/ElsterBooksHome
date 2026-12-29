"""!
********************************************************************************
@file   payment_matching.py
@brief  Match bank transactions with unpaid receipts.
********************************************************************************
"""

import re
import logging
import unicodedata
from typing import Any, NamedTuple, TYPE_CHECKING
from datetime import timedelta

from Source.Model.data_handler import EReceiptFields, DATE_FORMAT_JSON, convert_to_de_amount, get_json_date, is_date_format
if TYPE_CHECKING:
    from Source.Model.fin_ts import TransactionItem

log = logging.getLogger(__name__)

MIN_NUMBER_LENGTH = 4  # shorter invoice numbers must be a separate word, otherwise e.g. a part of a date matches
MIN_COMPACT_NUMBER_LENGTH = 6  # shorter invoice numbers are not compared without separators
MIN_NAME_LENGTH = 3  # shorter words of a name are not significant
MAX_PAYMENT_DAYS = 60  # a payment of the trade partner with the same amount is only reliable within this time
COMMON_NAME_WORDS = {"gmbh", "mbh", "ohg", "gbr", "inc", "ltd", "llc", "und", "and", "der", "die", "das", "the", "fur", "von", "sarl", "cie", "limited",
                     "europe", "europa", "deutschland", "germany", "international", "service", "services", "online", "shop", "store", "group", "holding", "company"}


class PaymentMatch(NamedTuple):
    """!
    @brief Bank transaction that belongs to a receipt.
    """
    receipt: dict[EReceiptFields, Any]
    transaction: "TransactionItem"
    is_reliable: bool  # False: only the amount matches or the payment of the trade partner is not close to the invoice date


def get_match_text(match: PaymentMatch) -> str:
    """!
    @brief Get the description of a match for the user.
    @param match : match of receipt and transaction.
    @return data of the receipt and of the transaction in two lines.
    """
    receipt = match.receipt
    transaction = match.transaction
    receipt_parts = [receipt[EReceiptFields.TRADE_PARTNER], receipt[EReceiptFields.DESCRIPTION], receipt[EReceiptFields.INVOICE_NUMBER]]
    transaction_parts = [transaction.applicant_name, " ".join(transaction.purpose.split())]  # the purpose may contain line breaks
    return f"{convert_to_de_amount(receipt[EReceiptFields.GROSS_AMOUNT])} €  Beleg vom {receipt[EReceiptFields.INVOICE_DATE]}: {', '.join(part for part in receipt_parts if part)}\n" \
        f"    Zahlung vom {transaction.date.strftime(DATE_FORMAT_JSON)}: {', '.join(part for part in transaction_parts if part)}"


def get_cents(amount: float) -> int:
    """!
    @brief Convert an amount to cents to compare it without rounding differences.
    @param amount : amount in euro.
    @return amount in cents.
    """
    return round(amount * 100)


def get_words(text: str) -> list[str]:
    """!
    @brief Split a text in lower case words without accents and special characters.
    @param text : text to split.
    @return words of the text.
    """
    text = unicodedata.normalize("NFKD", text.lower().replace("ß", "ss").replace("ae", "a").replace("oe", "o").replace("ue", "u"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.findall(r"[a-z0-9]+", text)


def is_number_in_purpose(invoice_number: str, purpose: str) -> bool:
    """!
    @brief Check if the purpose of a transaction contains the invoice number.
    @param invoice_number : invoice number of the receipt.
    @param purpose : purpose of the transaction.
    @return True if the invoice number is included.
    """
    number = invoice_number.strip().lower()
    purpose = purpose.lower()
    compact_number = re.sub(r"[\W_]", "", number)
    is_included = bool(number) and (number in purpose.split())
    if not is_included and any(char.isdigit() for char in number):
        if len(number) >= MIN_NUMBER_LENGTH:
            is_included = re.search(rf"(?<![^\W_]){re.escape(number)}(?![^\W_])", purpose) is not None
        if not is_included and (len(compact_number) >= MIN_COMPACT_NUMBER_LENGTH):  # e.g. a line break within the number
            start = r"(?<!\d)" if compact_number[0].isdigit() else ""
            end = r"(?!\d)" if compact_number[-1].isdigit() else ""  # RE-2026-1 is not included in RE-2026-12
            is_included = re.search(f"{start}{r'[\W_]*'.join(compact_number)}{end}", purpose) is not None
    return is_included


def is_partner_in_transaction(trade_partner: str, transaction: "TransactionItem") -> bool:
    """!
    @brief Check if a transaction names the trade partner.
    @param trade_partner : trade partner of the receipt.
    @param transaction : bank transaction.
    @return True if a significant word of the name is included.
    """
    names = {word for word in get_words(trade_partner) if (len(word) >= MIN_NAME_LENGTH) and not word.isdigit() and (word not in COMMON_NAME_WORDS)}
    return not names.isdisjoint(get_words(f"{transaction.applicant_name} {transaction.purpose}"))


def find_payments(receipts: list[dict[EReceiptFields, Any]], transactions: list["TransactionItem"], is_expenditure: bool, max_prepaid_days: int = 0) -> list[PaymentMatch]:
    """!
    @brief Find the bank transactions of the unpaid receipts. Every transaction is only used for one receipt.
           A match is reliable if the transaction contains the invoice number or if a payment to the trade partner is close to the invoice date.
    @param receipts : all receipts. The paid ones are required to know the transactions that are already used.
    @param transactions : bank transactions.
    @param is_expenditure : True for expenditures, False for incomes. Incomes are only matched by the invoice number.
    @param max_prepaid_days : number of days the payment may be before the invoice date.
    @return matches, sorted by the reliability.
    """
    sign = -1 if is_expenditure else 1
    free_transactions = list(transactions)
    open_receipts = []
    for receipt in receipts:
        if not receipt[EReceiptFields.CASH] and isinstance(receipt[EReceiptFields.GROSS_AMOUNT], (int, float)) and (receipt[EReceiptFields.GROSS_AMOUNT] != 0):
            if is_date_format(receipt[EReceiptFields.PAYMENT_DATE]):
                payment_date = get_json_date(receipt[EReceiptFields.PAYMENT_DATE])
                cents = sign * get_cents(receipt[EReceiptFields.GROSS_AMOUNT])
                same_payments = [item for item in free_transactions if (item.date == payment_date) and (get_cents(item.amount) == cents)]
                if same_payments:
                    # several payments with the same amount on one day: prefer the one of this receipt
                    used = next((item for item in same_payments if is_number_in_purpose(receipt[EReceiptFields.INVOICE_NUMBER], item.purpose)), None) \
                        or next((item for item in same_payments if is_partner_in_transaction(receipt[EReceiptFields.TRADE_PARTNER], item)), same_payments[0])
                    free_transactions.remove(used)
            elif not receipt[EReceiptFields.PAYMENT_DATE] and is_date_format(receipt[EReceiptFields.INVOICE_DATE]):  # the overview shows a warning for invalid dates
                open_receipts.append(receipt)

    # all possible pairs, the best ones first
    pairs = []
    for receipt_idx, receipt in enumerate(open_receipts):
        invoice_date = get_json_date(receipt[EReceiptFields.INVOICE_DATE])
        cents = sign * get_cents(receipt[EReceiptFields.GROSS_AMOUNT])
        for transaction_idx, transaction in enumerate(free_transactions):
            if (get_cents(transaction.amount) == cents) and (transaction.date >= (invoice_date - timedelta(days=max_prepaid_days))):
                distance = abs((transaction.date - invoice_date).days)
                if is_number_in_purpose(receipt[EReceiptFields.INVOICE_NUMBER], transaction.purpose):
                    pairs.append((0, distance, receipt_idx, transaction_idx))
                elif is_expenditure:
                    is_partner = is_partner_in_transaction(receipt[EReceiptFields.TRADE_PARTNER], transaction)
                    rank = 1 if (is_partner and (distance <= MAX_PAYMENT_DAYS)) else 2 if is_partner else 3
                    pairs.append((rank, distance, receipt_idx, transaction_idx))

    matches = []
    used_receipts: set[int] = set()
    used_transactions: set[int] = set()
    for rank, _distance, receipt_idx, transaction_idx in sorted(pairs):
        if (receipt_idx not in used_receipts) and (transaction_idx not in used_transactions):
            used_receipts.add(receipt_idx)
            used_transactions.add(transaction_idx)
            matches.append(PaymentMatch(open_receipts[receipt_idx], free_transactions[transaction_idx], is_reliable=rank <= 1))
    return matches
