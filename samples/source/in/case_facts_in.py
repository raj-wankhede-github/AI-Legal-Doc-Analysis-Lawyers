"""Single source of truth for the fictional Indian Verdictum demo case (``samples/in``).

A cheque-dishonour matter under section 138 of the Negotiable Instruments Act, 1881, in Pune. Every name,
date, amount and every sentence of the five documents that the demo quotes is defined here exactly once.
The HTML templates reference these values through ``{{dotted.key}}`` placeholders, the DOCX builders import
them, ``manifest.json`` ``key_facts`` are derived from them, and the demo fixtures
(``backend/verdictum/ai/demo/fixtures/in_sample_case_*.json``) quote them verbatim.

All data is FICTIONAL (see ``samples/in/README.md`` for the organisation-name collision check):

* organisations in a negative story carry invented names: ``Udaharan`` (उदाहरण, "example") and ``Namuna``
  (नमुना, "sample") signal fiction, and banks, the site and the consumer-case defendant are suffixed
  "(fictional)";
* PAN-like values have an invalid 4th character (``X``), GSTIN-like values a failing check character,
  IFSC-like codes start with ``FICT`` and account numbers are suffixed "(fictional)";
* there are no 12-digit numbers (nothing Aadhaar-like), no phone numbers, and every e-mail address uses the
  reserved ``.example`` TLD (RFC 2606); the only PIN code is 411000 (not a real Pune PIN; verify).

Hindi and Marathi text is machine-authored and awaits review by a native speaker (verify). Every string is
NFC, and Marathi sentences end with the full stop ``.`` (Hindi ones with the danda ``।``); module-level
checks enforce both.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, fields
from datetime import date, timedelta
from typing import Final

# --------------------------------------------------------------------------------------
# Fiction notices (5.0) - every page and every document carries the one of its language
# --------------------------------------------------------------------------------------
FICTION_NOTICE: Final[dict[str, str]] = {
    "en": "Fictional sample document – Verdictum demo",
    "hi": "काल्पनिक नमूना दस्तावेज़ – Verdictum डेमो",
    "mr": "काल्पनिक नमुना दस्तऐवज – Verdictum डेमो",
}
MANIFEST_NOTICE: Final[dict[str, str]] = {
    "en": "Fictional data — any resemblance to real persons, companies or banks is coincidental.",
    "hi": "काल्पनिक आँकड़े — वास्तविक व्यक्तियों, कंपनियों या बैंकों से कोई भी समानता संयोग मात्र है।",
    "mr": "काल्पनिक माहिती — खऱ्या व्यक्ती, कंपन्या किंवा बँका यांच्याशी कोणतेही साम्य योगायोग समजावा.",
}

DEVANAGARI_DIGITS: Final[str] = "०१२३४५६७८९"
# Sentence punctuation: Hindi ends a sentence with the danda, Marathi with the full stop (never a danda).
DANDAS: Final[str] = "\N{DEVANAGARI DANDA}\N{DEVANAGARI DOUBLE DANDA}"


def deva_digits(text: str) -> str:
    """Replace the ASCII digits of ``text`` with Devanagari digits (``24.07.2026`` -> ``२४.०७.२०२६``)."""
    return text.translate(str.maketrans("0123456789", DEVANAGARI_DIGITS))


def dmy(d: date) -> str:
    """Indian numeric date: ``10.08.2026``."""
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def in_number(n: int) -> str:
    """Indian digit grouping (lakh/crore): ``450000`` -> ``4,50,000``."""
    if n < 0:
        raise ValueError("negative amounts are not used")
    digits = str(n)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join([*groups, tail])


def rupees(n: int, *, suffix: bool = True) -> str:
    """Amount as written in legal correspondence: ``₹ 4,50,000/-``."""
    return f"₹ {in_number(n)}" + ("/-" if suffix else "")


_EN_UNITS: Final[tuple[str, ...]] = (
    "",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
)
_EN_TENS: Final[tuple[str, ...]] = (
    "",
    "",
    "Twenty",
    "Thirty",
    "Forty",
    "Fifty",
    "Sixty",
    "Seventy",
    "Eighty",
    "Ninety",
)


def _en_below_hundred(n: int) -> str:
    if n < 20:
        return _EN_UNITS[n]
    tens, units = divmod(n, 10)
    return _EN_TENS[tens] + (f"-{_EN_UNITS[units]}" if units else "")


def en_indian_words(n: int) -> str:
    """English words in the Indian system: ``450000`` -> ``Four Lakh Fifty Thousand``."""
    if not 0 < n < 10**9:
        raise ValueError("supported range is 1..99,99,99,999")
    parts: list[str] = []
    crore, rest = divmod(n, 10**7)
    lakh, rest = divmod(rest, 10**5)
    thousand, rest = divmod(rest, 1000)
    hundred, rest = divmod(rest, 100)
    for value, name in ((crore, "Crore"), (lakh, "Lakh"), (thousand, "Thousand")):
        if value:
            parts.append(f"{_EN_UNITS[value] if value < 20 else _en_below_hundred(value)} {name}")
    if hundred:
        parts.append(f"{_EN_UNITS[hundred]} Hundred")
    if rest:
        parts.append(_en_below_hundred(rest))
    return " ".join(parts)


def rupees_in_words(n: int) -> str:
    """``Rupees Four Lakh Fifty Thousand only``."""
    return f"Rupees {en_indian_words(n)} only"


EN_MONTHS: Final[tuple[str, ...]] = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def en_date(d: date) -> str:
    """``10 September 2026``."""
    return f"{d.day} {EN_MONTHS[d.month - 1]} {d.year}"


# --------------------------------------------------------------------------------------
# Organisations and people (5.1). Names were collision-checked before generation; the record and
# the pre-agreed fallbacks are in samples/in/README.md. Tests import these, never re-type them.
# --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Name:
    """A name as written in English, Hindi and Marathi documents."""

    en: str
    hi: str
    mr: str


PIN_CODE: Final[str] = "411000"  # not a real Pune PIN (verify); the only PIN code in the samples

LAW_FIRM: Final[Name] = Name(
    en="Deshpande & Associates, Advocates",
    hi="देशपांडे एंड एसोसिएट्स, अधिवक्ता",
    mr="देशपांडे अँड असोसिएट्स, वकील",
)
LAW_FIRM_FALLBACK: Final[str] = "Kalpit Legal Chambers"
LAW_FIRM_ADDRESS: Final[str] = f"Office No. 7, Karve Road, Kothrud, Pune – {PIN_CODE}"
LAW_FIRM_EMAIL: Final[str] = "office@deshpande-advocates.example"
LAW_FIRM_FILE_NO: Final[str] = "DA/2026/0138"

CLIENT: Final[Name] = Name(
    en="Mulshi Valley Building Supplies Pvt. Ltd.",
    hi="मुलशी वैली बिल्डिंग सप्लाइज़ प्रा. लि.",
    mr="मुळशी व्हॅली बिल्डिंग सप्लाइज प्रा. लि.",
)
CLIENT_SHORT: Final[Name] = Name(en="Mulshi Valley", hi="मुलशी वैली", mr="मुळशी व्हॅली")
CLIENT_FALLBACK: Final[str] = "Udaharan Building Supplies Pvt. Ltd."
CLIENT_ADDRESS: Final[str] = f"Gat No. 12, Paud Road, Pirangut, Taluka Mulshi, Pune – {PIN_CODE}"
CLIENT_EMAIL: Final[str] = "accounts@mulshi-valley.example"
CLIENT_PAN: Final[str] = "AAJXM4821Q"  # 4th character X: not a valid PAN holder type
CLIENT_GSTIN: Final[str] = f"27{CLIENT_PAN}1ZA"  # check character deliberately wrong (verify_in.gstin_check_ok)
CLIENT_DIRECTOR: Final[str] = "Ms. Anjali Kale"
CLIENT_ACCOUNTS_MANAGER: Final[str] = "Anil Shinde"

DRAWER: Final[Name] = Name(en="Vikram Kulkarni", hi="विक्रम कुलकर्णी", mr="विक्रम कुलकर्णी")
# The pre-agreed fallback name (5.1): the first choice, a generic "<surname> Constructions", was replaced
# because a small business of that name may exist and this one appears in a dishonoured-cheque story.
DRAWER_BUSINESS: Final[Name] = Name(
    en="Kalpit Constructions",
    hi="कल्पित कंस्ट्रक्शन्स",
    mr="कल्पित कन्स्ट्रक्शन्स",
)
DRAWER_ADDRESS: Final[str] = f"Shop No. 3, Baner Road, Pune – {PIN_CODE}"
DRAWER_EMAIL: Final[str] = "vikram.kulkarni@kalpit-constructions.example"
DRAWER_PAN: Final[str] = "AFKXK7310R"
DRAWER_GSTIN: Final[str] = f"27{DRAWER_PAN}1ZB"

SITE: Final[Name] = Name(
    en="Kalpit Residency, Hinjewadi (fictional)",
    hi="कल्पित रेज़िडेंसी, हिंजवडी (काल्पनिक)",
    mr="कल्पित रेसिडेन्सी, हिंजवडी (काल्पनिक)",
)
SUPERVISOR: Final[Name] = Name(en="Rajesh Yadav", hi="राजेश यादव", mr="राजेश यादव")

DRAWEE_BANK: Final[Name] = Name(
    en="Udaharan Sahakari Bank Ltd. (fictional)",
    hi="उदाहरण सहकारी बैंक लि. (काल्पनिक)",
    mr="उदाहरण सहकारी बँक लि. (काल्पनिक)",
)
DRAWEE_BRANCH: Final[Name] = Name(en="Hinjewadi Branch", hi="हिंजवडी शाखा", mr="हिंजवडी शाखा")
DRAWEE_IFSC: Final[str] = "FICT0UDH014"
DRAWER_ACCOUNT: Final[str] = "4405100273 (fictional)"
COLLECTING_BANK: Final[Name] = Name(
    en="Namuna Urban Co-operative Bank Ltd. (fictional)",
    hi="नमूना अर्बन को-ऑपरेटिव बैंक लि. (काल्पनिक)",
    mr="नमुना अर्बन को-ऑपरेटिव्ह बँक लि. (काल्पनिक)",
)
COLLECTING_BRANCH: Final[Name] = Name(en="Kothrud Branch", hi="कोथरूड शाखा", mr="कोथरूड शाखा")
COLLECTING_IFSC: Final[str] = "FICT0NUC021"
CLIENT_ACCOUNT: Final[str] = "3012004519 (fictional)"  # 10 digits, not phone-like (no leading 6-9)

DRAWER_ADVOCATE: Final[Name] = Name(
    en="Adv. S. More (fictional)",
    hi="एड. एस. मोरे (काल्पनिक)",
    mr="ॲड. एस. मोरे (काल्पनिक)",
)
DRAWER_ADVOCATE_ADDRESS_MR: Final[str] = f"शिवाजीनगर, पुणे – {PIN_CODE}"
DRAWER_ADVOCATE_EMAIL: Final[str] = "s.more@more-law.example"

CONSUMER_CASE_DEFENDANT: Final[str] = "Namuna Motors (fictional)"

# Demo firm FIRM_C (5.1): the seed (WP9) and e2e/support/demo.ts copy these values; tests compare them.
DEMO_FIRM: Final[dict[str, object]] = {
    "name": "Deshpande & Associates, Advocates",
    "slug": "deshpande-advocates",
    "email_domain": "deshpande-advocates.example",
    "city": "Pune",
    "legal_profile": "in",
    "default_content_language": "en",
    "ocr_vision_fallback": False,
    "monthly_ai_budget_usd": "30.00",
    "users": (
        {"email": "admin@deshpande-advocates.example", "name": "Adv. Meera Deshpande", "role": "admin", "locale": "en"},
        {"email": "advocate@deshpande-advocates.example", "name": "Adv. Rohan Patil", "role": "lawyer", "locale": "mr"},
        {"email": "clerk@deshpande-advocates.example", "name": "Sunita Jadhav", "role": "assistant", "locale": "hi"},
    ),
    "pending_invitation": {"email": "junior@deshpande-advocates.example", "role": "lawyer"},
    "metadata_only_cases": (
        "Joshi v. Namuna Motors (fictional) – defective vehicle",
        "State v. Amit Pawar – regular bail",
        "Mulshi Valley v. Kulkarni – summary suit (alternative remedy)",
    ),
}
ADVOCATE_NAME: Final[str] = "Adv. Meera Deshpande"
ADVOCATE_NAME_MR: Final[str] = "ॲड. मीरा देशपांडे"

# --------------------------------------------------------------------------------------
# Money (integers in rupees; derived values are computed, never typed twice)
# --------------------------------------------------------------------------------------
STEEL_RATE_PER_TONNE: Final[int] = 60_000
CEMENT_RATE_PER_BAG: Final[int] = 450


@dataclass(frozen=True)
class Invoice:
    no: str
    issued: date
    description_en: str
    quantity_en: str
    description_hi: str
    quantity_hi: str
    amount: int


INVOICES: Final[tuple[Invoice, ...]] = (
    Invoice(
        no="MV/2026-27/0411",
        issued=date(2026, 7, 10),
        description_en="TMT steel bars Fe 500D, 12 mm",
        quantity_en="2.7 t",
        description_hi="TMT स्टील सरिया Fe 500D, 12 मिमी",
        quantity_hi="2.7 टन",
        amount=27 * STEEL_RATE_PER_TONNE // 10,
    ),
    Invoice(
        no="MV/2026-27/0418",
        issued=date(2026, 7, 17),
        description_en="Cement OPC 53 grade, 50 kg bags",
        quantity_en="330 bags",
        description_hi="सीमेंट OPC 53 ग्रेड, 50 किलो बैग",
        quantity_hi="330 बैग",
        amount=330 * CEMENT_RATE_PER_BAG,
    ),
    Invoice(
        no="MV/2026-27/0426",
        issued=date(2026, 7, 24),
        description_en="TMT steel bars Fe 500D, 8 mm, and cement OPC 53 grade",
        quantity_en="1.5 t; 110 bags",
        description_hi="TMT स्टील सरिया Fe 500D, 8 मिमी; सीमेंट OPC 53 ग्रेड",
        quantity_hi="1.5 टन; 110 बैग",
        amount=15 * STEEL_RATE_PER_TONNE // 10 + 110 * CEMENT_RATE_PER_BAG,
    ),
)
INVOICE_TOTAL: Final[int] = sum(inv.amount for inv in INVOICES)
CHEQUE_AMOUNT: Final[int] = INVOICE_TOTAL
ALLEGED_CASH: Final[int] = 50_000
BALANCE_IF_CASH_PROVED: Final[int] = CHEQUE_AMOUNT - ALLEGED_CASH
AMOUNT_WORDS_HI: Final[str] = "चार लाख पचास हज़ार रुपये"

# --------------------------------------------------------------------------------------
# Dates (5.2)
# --------------------------------------------------------------------------------------
DELIVERY_DATES: Final[tuple[date, ...]] = tuple(inv.issued for inv in INVOICES)
RECEIPT_DATE: Final[date] = DELIVERY_DATES[-1]
SECURITY_CHEQUE_MONTH: Final[str] = "July 2026"  # the drawer's version
CHEQUE_NO: Final[str] = "004512"
CHEQUE_DATE: Final[date] = date(2026, 8, 10)
CHEQUE_PRESENTED: Final[date] = date(2026, 8, 12)
CHEQUE_RETURNED: Final[date] = date(2026, 8, 14)
MEMO_RECEIVED: Final[date] = date(2026, 8, 17)
CASH_ALLEGED_DATE: Final[date] = date(2026, 8, 20)
NOTICE_DATE: Final[date] = date(2026, 9, 10)
NOTICE_DELIVERED: Final[date] = date(2026, 9, 14)
NOTICE_PAYMENT_DAYS: Final[int] = 15
PAYMENT_DEADLINE: Final[date] = NOTICE_DELIVERED + timedelta(days=NOTICE_PAYMENT_DAYS)
CAUSE_OF_ACTION: Final[date] = PAYMENT_DEADLINE + timedelta(days=1)
REPLY_DATE: Final[date] = date(2026, 9, 22)
STATEMENT_DATE: Final[date] = date(2026, 9, 30)
STATEMENT_FROM: Final[date] = date(2026, 7, 1)
# s.142(1)(b): within one month of the cause of action. Both candidate last dates are "(to be verified)":
# the conservative reading, and the later date when the day the cause of action arises is excluded
# (Saketh India v. India Securities, 1999; Econ Antri v. Rom Industries, 2014 - verify).
COMPLAINT_LAST_DATE_CONSERVATIVE: Final[date] = date(2026, 10, 29)
COMPLAINT_LAST_DATE_LATER: Final[date] = date(2026, 10, 30)

CASE_TITLE: Final[str] = f"{CLIENT.en} v. {DRAWER.en} (Cheque No. {CHEQUE_NO})"
CASE_TYPE: Final[str] = "cheque_dishonour"
PROCEDURAL_STAGE: Final[str] = "pre_litigation"
CASE_DESCRIPTION: Final[str] = (
    f"{CLIENT.en} (complainant/payee) supplied TMT steel and cement worth {rupees(INVOICE_TOTAL)} to the "
    f"construction site of {DRAWER_BUSINESS.en} in July 2026. Cheque No. {CHEQUE_NO} for the full amount, "
    f"drawn by the proprietor {DRAWER.en}, was returned unpaid on {dmy(CHEQUE_RETURNED)} for insufficient "
    f"funds. A statutory notice under section 138(b) of the Negotiable Instruments Act was served on "
    f"{dmy(NOTICE_DELIVERED)}; the drawer's Marathi reply calls the cheque a blank security cheque, alleges a "
    f"cash part-payment of {rupees(ALLEGED_CASH)} without a receipt, complains about the steel quality and "
    f"denies the debt. The complaint is due within one month of the cause of action ({dmy(CAUSE_OF_ACTION)})."
)


def _assert_internal_consistency() -> None:
    """Fail fast if the arithmetic or the calendar facts ever drift."""
    assert [inv.amount for inv in INVOICES] == [162_000, 148_500, 139_500]
    assert INVOICE_TOTAL == CHEQUE_AMOUNT == 450_000
    assert BALANCE_IF_CASH_PROVED == 400_000
    assert in_number(CHEQUE_AMOUNT) == "4,50,000" and in_number(50_000) == "50,000" and in_number(999) == "999"
    assert in_number(1_23_45_678) == "1,23,45,678"
    assert rupees(CHEQUE_AMOUNT) == "₹ 4,50,000/-"
    assert rupees_in_words(CHEQUE_AMOUNT) == "Rupees Four Lakh Fifty Thousand only"
    assert en_indian_words(ALLEGED_CASH) == "Fifty Thousand"
    assert (date(2026, 7, 10), date(2026, 7, 17), date(2026, 7, 24)) == DELIVERY_DATES
    assert CHEQUE_DATE < CHEQUE_PRESENTED < CHEQUE_RETURNED < MEMO_RECEIVED < CASH_ALLEGED_DATE < NOTICE_DATE
    # s.138(b): the demand within 30 days of receiving information of the dishonour.
    assert (NOTICE_DATE - MEMO_RECEIVED).days <= 30
    # s.138(c): 15 days after the notice is received; the cause of action arises the next day.
    assert date(2026, 9, 29) == PAYMENT_DEADLINE and date(2026, 9, 30) == CAUSE_OF_ACTION
    assert NOTICE_DELIVERED < REPLY_DATE < CAUSE_OF_ACTION == STATEMENT_DATE
    assert COMPLAINT_LAST_DATE_CONSERVATIVE < COMPLAINT_LAST_DATE_LATER
    assert deva_digits(dmy(RECEIPT_DATE)) == "२४.०७.२०२६"
    assert len(CHEQUE_NO) == 6 and CHEQUE_NO.isdigit()


_assert_internal_consistency()


# --------------------------------------------------------------------------------------
# 01 - Legal notice under section 138(b), English (Chrome-printed text PDF)
# --------------------------------------------------------------------------------------
INVOICE_NOS: Final[str] = f"{INVOICES[0].no}, {INVOICES[1].no} and {INVOICES[2].no}"
DELIVERY_DMY: Final[str] = f"{dmy(DELIVERY_DATES[0])}, {dmy(DELIVERY_DATES[1])} and {dmy(DELIVERY_DATES[2])}"

NOTICE_SUBJECT: Final[str] = (
    f"Sub.: Legal notice under Section 138(b) of the Negotiable Instruments Act, 1881 – dishonour of Cheque "
    f"No. {CHEQUE_NO} dated {dmy(CHEQUE_DATE)} for {rupees(CHEQUE_AMOUNT)}"
)
NOTICE_INTRO: Final[str] = (
    f"Under instructions from and on behalf of our client, {CLIENT.en}, having its registered office at "
    f"{CLIENT_ADDRESS}, acting through its Director, {CLIENT_DIRECTOR}, we hereby serve upon you the following "
    "legal notice:"
)
# Numbered paragraphs of the notice (the number is rendered by the template, not part of the sentence).
NOTICE_PARAGRAPHS: Final[tuple[str, ...]] = (
    "Our client is engaged in the business of supplying building materials, including TMT steel bars and "
    "cement, to builders and contractors in and around Pune.",
    f"At your request, our client supplied TMT steel bars and cement to your construction site, {SITE.en}, on "
    f"{DELIVERY_DMY} against Invoice Nos. {INVOICE_NOS}.",
    f"The total value of the goods supplied under the said three invoices is {rupees(INVOICE_TOTAL)} "
    f"({rupees_in_words(INVOICE_TOTAL)}).",
    f"The goods were received at the site by your site supervisor, Mr. {SUPERVISOR.en}, who acknowledged in "
    f"writing on {dmy(RECEIPT_DATE)} that all the goods had been received in good condition.",
    f"Towards discharge of the said liability, you issued Cheque No. {CHEQUE_NO} dated {dmy(CHEQUE_DATE)} for "
    f"{rupees(CHEQUE_AMOUNT)} drawn on {DRAWEE_BANK.en}, {DRAWEE_BRANCH.en}, in favour of our client.",
    "You assured our client that the said cheque would be honoured on presentation.",
    f"Our client presented the said cheque for collection on {dmy(CHEQUE_PRESENTED)} through its banker, "
    f"{COLLECTING_BANK.en}, {COLLECTING_BRANCH.en}.",
    f'The said cheque was returned unpaid on {dmy(CHEQUE_RETURNED)} with the remark "Funds Insufficient", and '
    f"our client received the cheque return memo from its banker on {dmy(MEMO_RECEIVED)}.",
    "The said cheque was issued by you in discharge of a legally enforceable debt, and its dishonour for want "
    "of sufficient funds constitutes an offence punishable under Section 138 of the Negotiable Instruments "
    "Act, 1881.",
    f"We therefore call upon you to pay the said amount of {rupees(CHEQUE_AMOUNT)} to our client within 15 "
    "(fifteen) days of the receipt of this notice.",
    f"Payment may be made by demand draft or by bank transfer to our client's account No. {CLIENT_ACCOUNT} "
    f"with {COLLECTING_BANK.en}, {COLLECTING_BRANCH.en}, IFSC {COLLECTING_IFSC}.",
    "Take notice that if you fail to pay the said amount within the said period, our client shall be "
    "constrained to file a complaint under Sections 138 and 142 of the Negotiable Instruments Act, 1881 "
    "before the competent court at Pune, at your risk as to costs and consequences.",
    "Our client also reserves its right to initiate civil proceedings for the recovery of the said amount "
    "with interest.",
    "This notice is issued without prejudice to all other rights and remedies available to our client in law.",
)
NOTICE_CLOSING: Final[str] = "A copy of this notice is retained in our office for record and further action."
NOTICE_SENT_LINE: Final[str] = f"Sent by Speed Post and by e-mail to {DRAWER_EMAIL} on {dmy(NOTICE_DATE)}."


# --------------------------------------------------------------------------------------
# 02 - Goods receipt, Hindi (DOCX). Some numbers use Devanagari digits on purpose.
# --------------------------------------------------------------------------------------
RECEIPT_TITLE_HI: Final[str] = "माल प्राप्ति पावती"
RECEIPT_FIELDS_HI: Final[tuple[tuple[str, str], ...]] = (
    ("आपूर्तिकर्ता", f"{CLIENT.en}, Pirangut, Pune"),
    ("प्राप्तकर्ता", f"{DRAWER_BUSINESS.hi} (प्रोप्राइटर श्री {DRAWER.hi})"),
    ("साइट", SITE.hi),
    ("पावती दिनांक", deva_digits(dmy(RECEIPT_DATE))),
)
RECEIPT_SENTENCES_HI: Final[tuple[str, ...]] = (
    f"मैं, {SUPERVISOR.hi}, {SITE.hi} साइट पर {DRAWER_BUSINESS.hi} का साइट सुपरवाइज़र हूँ।",
    "मैं पुष्टि करता हूँ कि नीचे दी गई तालिका में लिखा सारा माल साइट पर प्राप्त हुआ है।",
    "सारा माल अच्छी हालत में प्राप्त हुआ है और किसी भी सामान में कोई कमी या खराबी नहीं पाई गई।",
    "स्टील और सीमेंट की गुणवत्ता की जाँच माल उतारते समय साइट पर ही की गई।",
    f"अंतिम खेप दिनांक {deva_digits(dmy(RECEIPT_DATE))} को बिल क्रमांक {INVOICES[-1].no} के साथ प्राप्त हुई।",
    f"तीनों बिलों की कुल राशि ₹{in_number(INVOICE_TOTAL)} ({AMOUNT_WORDS_HI}) है।",
    "यह पावती आपूर्तिकर्ता के अनुरोध पर साइट पर ही तैयार की गई और इसकी एक प्रति आपूर्तिकर्ता को दी गई।",
)
RECEIPT_TABLE_HEADER_HI: Final[tuple[str, ...]] = ("क्र.", "दिनांक", "बिल क्रमांक", "माल का विवरण", "मात्रा", "राशि (₹)")
RECEIPT_TOTAL_LABEL_HI: Final[str] = "कुल"
RECEIPT_SIGNATURE_HI: Final[tuple[str, ...]] = (
    f"प्राप्तकर्ता: {SUPERVISOR.hi} (हस्ताक्षर)",
    f"पद: साइट सुपरवाइज़र, {DRAWER_BUSINESS.hi}",
    "स्थान: हिंजवडी, पुणे",
)


# --------------------------------------------------------------------------------------
# 04 - The drawer's reply, Marathi (DOCX): negations, Devanagari digits, abbreviations, full-stop ends
# --------------------------------------------------------------------------------------
REPLY_REF_MR: Final[str] = "जा. क्र. SM/2026/77"
REPLY_HEADER_MR: Final[tuple[str, ...]] = (
    DRAWER_ADVOCATE.mr,
    f"वकील, {DRAWER_ADVOCATE_ADDRESS_MR}",
    f"ई-मेल: {DRAWER_ADVOCATE_EMAIL}",
)
REPLY_ADDRESSEE_MR: Final[tuple[str, ...]] = (
    "प्रति,",
    f"{ADVOCATE_NAME_MR},",
    f"{LAW_FIRM.mr},",
    f"कर्वे रोड, कोथरूड, पुणे – {PIN_CODE}.",
)
REPLY_SUBJECT_MR: Final[str] = (
    f"विषय: आपली दि. {deva_digits(dmy(NOTICE_DATE))} ची नोटीस – धनादेश क्र. {deva_digits(CHEQUE_NO)} बाबत उत्तर."
)
REPLY_REFERENCE_MR: Final[str] = f"संदर्भ: आपला संदर्भ क्र. {LAW_FIRM_FILE_NO}"
REPLY_SALUTATION_MR: Final[str] = "महोदया,"
REPLY_INTRO_MR: Final[str] = (
    f"माझे अशील श्री. {DRAWER.mr}, प्रोप्रायटर, {DRAWER_BUSINESS.mr}, बाणेर रोड, पुणे यांच्या सूचनेनुसार व "
    "त्यांच्या वतीने मी आपल्या नोटिशीस खालीलप्रमाणे उत्तर देत आहे."
)
# Numbered paragraphs (the number "१." etc. is rendered by the builder, not part of the sentences).
REPLY_PARAGRAPHS_MR: Final[tuple[tuple[str, ...], ...]] = (
    (f"माझ्या अशिलांना आपली नोटीस दिनांक {deva_digits(dmy(NOTICE_DELIVERED))} रोजी मिळाली, हे माझे अशील मान्य करतात.",),
    (
        "नोटिशीतील मजकूर माझ्या अशिलांना मान्य नाही.",
        "नोटिशीतील जो मजकूर या उत्तरात स्पष्टपणे मान्य केलेला नाही, तो सर्व नाकारण्यात येत आहे.",
    ),
    (
        f"आपल्या अशिलांनी जुलै २०२६ मध्ये {SITE.mr} या साइटवर स्टील व सिमेंटचा पुरवठा केला, हे खरे आहे.",
        "मात्र पुरवलेल्या मालाचे प्रमाण व दर याबाबत माझ्या अशिलांचा वाद आहे.",
    ),
    (
        f"धनादेश क्रमांक {deva_digits(CHEQUE_NO)} हा माझ्या अशिलांनी जुलै २०२६ मध्ये केवळ सुरक्षा म्हणून कोरा व सही करून दिला होता.",
        "सदर धनादेश कोणत्याही कायदेशीर देण्यापोटी देण्यात आला नव्हता.",
        "धनादेशावरील रक्कम व दिनांक माझ्या अशिलांनी लिहिलेले नाहीत.",
    ),
    (
        f"माझ्या अशिलांनी दि. {deva_digits(dmy(CASH_ALLEGED_DATE))} रोजी आपल्या अशिलांच्या प्रतिनिधीस रोख रु. "
        f"{deva_digits(in_number(ALLEGED_CASH))}/- दिले होते.",
        "सदर रकमेची पावती माझ्या अशिलांना देण्यात आली नाही.",
        f"त्यामुळे नोटिशीत मागितलेली रु. {deva_digits(in_number(CHEQUE_AMOUNT))}/- ही रक्कम चुकीची व वाढवून मागितलेली आहे.",
    ),
    (
        "आपल्या अशिलांनी पुरवलेले TMT स्टील निकृष्ट दर्जाचे होते व ते बांधकामासाठी योग्य नव्हते.",
        "स्टीलच्या दर्जाबाबत माझ्या अशिलांनी आपल्या अशिलांकडे तोंडी तक्रार केली होती, परंतु त्याची दखल घेण्यात आली नाही.",
    ),
    (
        f"साइटवरील पर्यवेक्षक श्री. {SUPERVISOR.mr} यांना माझ्या अशिलांच्या वतीने माल स्वीकारण्याचा किंवा कोणतीही "
        "पावती देण्याचा अधिकार नव्हता.",
    ),
    (
        "माझे अशील आपल्या अशिलांचे कोणतेही कायदेशीर देणे लागत नाहीत.",
        "त्यामुळे निगोशिएबल इन्स्ट्रुमेंट्स ॲक्ट, १८८१ च्या कलम १३८ अन्वये कोणताही गुन्हा घडलेला नाही.",
    ),
    ("आपल्या अशिलांनी माझ्या अशिलांविरुद्ध खोटी फिर्याद दाखल केल्यास, त्यास होणाऱ्या खर्चास व परिणामांस आपले अशील जबाबदार राहतील.",),
    ("माझ्या अशिलांचे इतर सर्व हक्क व अधिकार राखून ठेवण्यात येत आहेत.",),
)
REPLY_DEMAND_MR: Final[str] = "आपल्या अशिलांनी आपली नोटीस त्वरित मागे घ्यावी, अशी माझ्या अशिलांची मागणी आहे."
REPLY_SIGNATURE_MR: Final[tuple[str, ...]] = (
    "आपला विश्वासू,",
    DRAWER_ADVOCATE.mr,
    f"श्री. {DRAWER.mr} यांचे वकील",
    f"पुणे, दि. {deva_digits(dmy(REPLY_DATE))}",
)
REPLY_COPY_MR: Final[str] = f"प्रत: श्री. {DRAWER.mr}, {DRAWER_BUSINESS.mr}, बाणेर रोड, पुणे – {PIN_CODE} (माहितीसाठी)."


def reply_sentences_mr() -> tuple[str, ...]:
    """Every sentence of the numbered reply paragraphs, in document order."""
    return tuple(sentence for paragraph in REPLY_PARAGRAPHS_MR for sentence in paragraph)


# --------------------------------------------------------------------------------------
# 05 - Statement of account, English (DOCX)
# --------------------------------------------------------------------------------------
STATEMENT_TITLE: Final[str] = "STATEMENT OF ACCOUNT"
STATEMENT_FIELDS: Final[tuple[tuple[str, str], ...]] = (
    ("Customer", f"{DRAWER_BUSINESS.en} (Proprietor: Mr. {DRAWER.en}), {DRAWER_ADDRESS}"),
    ("Customer GSTIN", f"{DRAWER_GSTIN} (fictional)"),
    ("Period", f"{dmy(STATEMENT_FROM)} to {dmy(STATEMENT_DATE)}"),
    ("Statement date", dmy(STATEMENT_DATE)),
)
STATEMENT_HEADER: Final[tuple[str, ...]] = ("Date", "Particulars", "Ref. No.", "Debit (₹)", "Credit (₹)", "Balance (₹)")
CHEQUE_DEPOSIT_TEXT: Final[str] = f"Cheque No. {CHEQUE_NO} deposited ({DRAWEE_BANK.en}, {DRAWEE_BRANCH.en})"
CHEQUE_RETURN_TEXT: Final[str] = f'Cheque No. {CHEQUE_NO} returned unpaid – "Funds Insufficient"'


def statement_rows() -> tuple[tuple[str, str, str, str, str, str], ...]:
    """Ledger rows: date, particulars, reference, debit, credit, running balance."""
    rows: list[tuple[str, str, str, str, str, str]] = [
        (dmy(STATEMENT_FROM), "Opening balance", "–", "", "", "0"),
    ]
    balance = 0
    for inv in INVOICES:
        balance += inv.amount
        rows.append(
            (
                dmy(inv.issued),
                f"Sales: {inv.description_en} ({inv.quantity_en})",
                inv.no,
                in_number(inv.amount),
                "",
                f"{in_number(balance)} Dr",
            )
        )
    balance -= CHEQUE_AMOUNT
    rows.append((dmy(CHEQUE_PRESENTED), CHEQUE_DEPOSIT_TEXT, f"CHQ {CHEQUE_NO}", "", in_number(CHEQUE_AMOUNT), "0"))
    balance += CHEQUE_AMOUNT
    rows.append(
        (
            dmy(CHEQUE_RETURNED),
            CHEQUE_RETURN_TEXT,
            f"CHQ {CHEQUE_NO}",
            in_number(CHEQUE_AMOUNT),
            "",
            f"{in_number(balance)} Dr",
        )
    )
    rows.append((dmy(STATEMENT_DATE), "Closing balance", "", "", "", f"{in_number(balance)} Dr"))
    return tuple(rows)


STATEMENT_TOTALS: Final[str] = (
    f"Total debits: {rupees(INVOICE_TOTAL + CHEQUE_AMOUNT, suffix=False)}; total credits: "
    f"{rupees(CHEQUE_AMOUNT, suffix=False)}; balance due as on {dmy(STATEMENT_DATE)}: {rupees(CHEQUE_AMOUNT)} "
    f"({rupees_in_words(CHEQUE_AMOUNT)})."
)
STATEMENT_NOTES: Final[tuple[str, ...]] = (
    f"No cash receipt recorded for the customer between {dmy(STATEMENT_FROM)} and {dmy(STATEMENT_DATE)}.",
    f"No payment of any kind has been received from the customer after the return of Cheque No. {CHEQUE_NO} on "
    f"{dmy(CHEQUE_RETURNED)}.",
    "Bank charges levied on the returned cheque are not included in this statement.",
    "Copies of the invoices are available with the Accounts Department on request.",
    "This statement has been prepared from the books of account maintained by the company in the ordinary "
    "course of business.",
)
STATEMENT_SIGNATURE: Final[tuple[str, ...]] = (
    f"For {CLIENT.en}",
    CLIENT_ACCOUNTS_MANAGER,
    "Accounts Manager",
    f"Pune, {dmy(STATEMENT_DATE)}",
)


# --------------------------------------------------------------------------------------
# 03 - Cheque return memo, Marathi/English (scanned, image-only). Never quoted (D15); the ground
# truth is these lines, one per rendered line.
# --------------------------------------------------------------------------------------
MEMO_TITLE: Final[str] = "धनादेश परत ज्ञापन / Cheque Return Memo"
MEMO_LINES: Final[tuple[str, ...]] = (
    COLLECTING_BANK.mr,
    COLLECTING_BANK.en,
    f"{COLLECTING_BRANCH.mr}, पुणे / {COLLECTING_BRANCH.en}, Pune",
    f"IFSC: {COLLECTING_IFSC}",
    MEMO_TITLE,
    f"दिनांक / Date: {dmy(CHEQUE_RETURNED)}",
    f"धनादेश क्रमांक / Cheque No.: {CHEQUE_NO}",
    f"धनादेशाचा दिनांक / Cheque Date: {dmy(CHEQUE_DATE)}",
    f"रक्कम / Amount: {rupees(CHEQUE_AMOUNT)}",
    f"देणारा (खातेदार) / Drawer: {DRAWER_BUSINESS.en}",
    f"अदाकर्ता बँक / Drawee Bank: {DRAWEE_BANK.en}",
    f"शाखा / Branch: {DRAWEE_BRANCH.en}",
    f"लाभार्थी / Payee: {CLIENT.en}",
    f"लाभार्थीचे खाते / Payee A/c No.: {CLIENT_ACCOUNT}",
    f"सादर केल्याचा दिनांक / Presented on: {dmy(CHEQUE_PRESENTED)}",
    "परत करण्याचे कारण / Reason for return: अपुरा निधी / Funds Insufficient",
    "वरील धनादेश वरील कारणास्तव न वटता परत करण्यात येत आहे.",
    "The above cheque is returned unpaid for the reason stated above.",
    "अधिकृत स्वाक्षरी / Authorised Signatory",
    f"{FICTION_NOTICE['mr']} / {FICTION_NOTICE['en']}",
)


# --------------------------------------------------------------------------------------
# Fragmented-text-layer fixture (5.3): one Chrome-printed Marathi page, the NFC source one line per
# paragraph. The sentences come from the reply above. The sentence with "तोंडी" is left out on purpose:
# PDFium (pypdfium2 5.14, Chrome 155) returned that word twice ("तोंडीतोंडी") in the first build, and this
# fixture must differ from its source by spacing only (checked again with Noto Serif Devanagari).
# --------------------------------------------------------------------------------------
FRAGMENTATION_PARAGRAPHS_MR: Final[tuple[str, ...]] = (
    REPLY_PARAGRAPHS_MR[0][0],
    " ".join(REPLY_PARAGRAPHS_MR[3][:2]),
    " ".join(REPLY_PARAGRAPHS_MR[4][:2]),
    REPLY_PARAGRAPHS_MR[5][0],
    REPLY_PARAGRAPHS_MR[6][0],
    " ".join(REPLY_PARAGRAPHS_MR[7]),
    FICTION_NOTICE["mr"],
)


# --------------------------------------------------------------------------------------
# Template placeholders
# --------------------------------------------------------------------------------------
def placeholders() -> dict[str, str]:
    """Flat ``dotted.key -> text`` map used by the IN HTML templates."""
    values: dict[str, str] = {
        "notice.en": FICTION_NOTICE["en"],
        "notice.hi": FICTION_NOTICE["hi"],
        "notice.mr": FICTION_NOTICE["mr"],
        "firm.name": LAW_FIRM.en,
        "firm.name_upper": LAW_FIRM.en.upper(),
        "firm.address": LAW_FIRM_ADDRESS,
        "firm.email": LAW_FIRM_EMAIL,
        "firm.file_no": LAW_FIRM_FILE_NO,
        "advocate.name": ADVOCATE_NAME,
        "notice.date": dmy(NOTICE_DATE),
        "notice.subject": NOTICE_SUBJECT,
        "notice.intro": NOTICE_INTRO,
        "notice.closing": NOTICE_CLOSING,
        "notice.sent": NOTICE_SENT_LINE,
        "drawer.name": DRAWER.en,
        "drawer.business": DRAWER_BUSINESS.en,
        "drawer.address": DRAWER_ADDRESS,
        "drawer.email": DRAWER_EMAIL,
        "client.name": CLIENT.en,
        "memo.title": MEMO_TITLE,
    }
    for index, paragraph in enumerate(NOTICE_PARAGRAPHS, start=1):
        values[f"notice.p{index}"] = paragraph
    for index, line in enumerate(MEMO_LINES, start=1):
        values[f"memo.l{index}"] = line
    for index, paragraph in enumerate(FRAGMENTATION_PARAGRAPHS_MR, start=1):
        values[f"frag.p{index}"] = paragraph
    return values


def all_source_strings() -> tuple[str, ...]:
    """Every text constant of this module (used for the NFC check and by the tests)."""
    out: list[str] = [*FICTION_NOTICE.values(), *MANIFEST_NOTICE.values(), CASE_TITLE, CASE_DESCRIPTION]
    for name in (
        LAW_FIRM,
        CLIENT,
        CLIENT_SHORT,
        DRAWER,
        DRAWER_BUSINESS,
        SITE,
        SUPERVISOR,
        DRAWEE_BANK,
        DRAWEE_BRANCH,
        COLLECTING_BANK,
        COLLECTING_BRANCH,
        DRAWER_ADVOCATE,
    ):
        out.extend(getattr(name, field.name) for field in fields(name))
    out.extend((NOTICE_SUBJECT, NOTICE_INTRO, *NOTICE_PARAGRAPHS, NOTICE_CLOSING, NOTICE_SENT_LINE))
    out.extend((RECEIPT_TITLE_HI, *(v for pair in RECEIPT_FIELDS_HI for v in pair), *RECEIPT_SENTENCES_HI))
    out.extend((*RECEIPT_TABLE_HEADER_HI, RECEIPT_TOTAL_LABEL_HI, *RECEIPT_SIGNATURE_HI))
    for inv in INVOICES:
        out.extend((inv.description_en, inv.quantity_en, inv.description_hi, inv.quantity_hi))
    out.extend((*REPLY_HEADER_MR, *REPLY_ADDRESSEE_MR, REPLY_SUBJECT_MR, REPLY_REFERENCE_MR, REPLY_SALUTATION_MR))
    out.extend((REPLY_INTRO_MR, *reply_sentences_mr(), REPLY_DEMAND_MR, *REPLY_SIGNATURE_MR, REPLY_COPY_MR))
    out.append(REPLY_REF_MR)
    out.extend((STATEMENT_TITLE, *(v for pair in STATEMENT_FIELDS for v in pair), *STATEMENT_HEADER))
    out.extend((*(cell for row in statement_rows() for cell in row), STATEMENT_TOTALS, *STATEMENT_NOTES))
    out.extend((*STATEMENT_SIGNATURE, *MEMO_LINES, *FRAGMENTATION_PARAGRAPHS_MR))
    return tuple(out)


def _text_strings(value: object) -> tuple[str, ...]:
    """The strings of a text constant: a ``str`` or (nested) tuples of ``str``."""
    if isinstance(value, str):
        return (value,)
    if isinstance(value, tuple):
        return tuple(s for item in value for s in _text_strings(item))
    raise TypeError(f"not a text constant: {value!r}")


def marathi_source_strings() -> tuple[str, ...]:
    """Every Marathi text constant, derived from the module so that a new one cannot be left out: the Marathi
    notices, the Marathi form of every :class:`Name`, every module-level ``*_MR`` constant and the bilingual
    memo lines."""
    names = globals()
    out: list[str] = [FICTION_NOTICE["mr"], MANIFEST_NOTICE["mr"]]
    out.extend(value.mr for value in names.values() if isinstance(value, Name))
    for key in sorted(names):
        if key.endswith("_MR"):
            out.extend(_text_strings(names[key]))
    out.extend(MEMO_LINES)
    return tuple(out)


def _assert_nfc() -> None:
    bad = [s for s in all_source_strings() if not unicodedata.is_normalized("NFC", s)]
    assert not bad, f"source strings must be NFC: {bad[:3]!r}"


def _assert_marathi_full_stop() -> None:
    """Modern Marathi ends a sentence with the full stop "."; the danda is Hindi punctuation here."""
    bad = [s for s in marathi_source_strings() if any(ch in s for ch in DANDAS)]
    assert not bad, f"Marathi strings must end sentences with '.', not a danda: {bad[:3]!r}"


_assert_nfc()
_assert_marathi_full_stop()
