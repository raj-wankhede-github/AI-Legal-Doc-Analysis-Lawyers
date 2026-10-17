"""Single source of truth for the fictional Verdictum demo case.

Every party identifier, date and amount that appears in more than one sample
document is defined here exactly once.  The HTML templates reference these
values through ``{{dotted.key}}`` placeholders, the DOCX builder imports them
directly, and ``manifest.json`` ``key_facts`` are derived from them, so the five
documents cannot drift apart.

All data is FICTIONAL.  Identifiers are deliberately chosen so that they can
never belong to a real entity:

* tax numbers (adószám) and bank accounts fail the Hungarian 9-7-3-1 check-digit
  rule (see ``verify_samples.py``),
* company registration numbers use the ``99xxxx`` sequence range,
* every e-mail address and web address uses the reserved ``.example`` TLD
  (RFC 2606), the bank ("Minta Bank Zrt.") does not exist, and no phone
  numbers are used at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Final

HU_MONTHS: Final[tuple[str, ...]] = (
    "január",
    "február",
    "március",
    "április",
    "május",
    "június",
    "július",
    "augusztus",
    "szeptember",
    "október",
    "november",
    "december",
)
HU_WEEKDAYS: Final[tuple[str, ...]] = (
    "hétfő",
    "kedd",
    "szerda",
    "csütörtök",
    "péntek",
    "szombat",
    "vasárnap",
)

VAT_RATE_PERCENT: Final[int] = 27


def hu_date(d: date) -> str:
    """Format a date the Hungarian way: ``2026. február 10.``."""
    return f"{d.year}. {HU_MONTHS[d.month - 1]} {d.day}."


def hu_weekday(d: date) -> str:
    """Hungarian weekday name (lowercase), e.g. ``csütörtök``."""
    return HU_WEEKDAYS[d.weekday()]


def hu_number(n: int) -> str:
    """Group digits with a plain space (Hungarian style): ``48 500 000``."""
    sign = "-" if n < 0 else ""
    return sign + f"{abs(n):,}".replace(",", " ")


def hu_ft(n: int) -> str:
    """Amount in forints: ``48 500 000 Ft``."""
    return f"{hu_number(n)} Ft"


_UNITS: Final[tuple[str, ...]] = ("", "egy", "kettő", "három", "négy", "öt", "hat", "hét", "nyolc", "kilenc")
_TENS_ALONE: Final[tuple[str, ...]] = (
    "",
    "tíz",
    "húsz",
    "harminc",
    "negyven",
    "ötven",
    "hatvan",
    "hetven",
    "nyolcvan",
    "kilencven",
)
_TENS_PREFIX: Final[tuple[str, ...]] = (
    "",
    "tizen",
    "huszon",
    "harminc",
    "negyven",
    "ötven",
    "hatvan",
    "hetven",
    "nyolcvan",
    "kilencven",
)


def _below_thousand(n: int, *, final_group: bool) -> str:
    """Words for 1..999.  ``final_group`` selects ``kettő`` (final) vs ``két``."""
    hundreds, rest = divmod(n, 100)
    tens, units = divmod(rest, 10)
    out = ""
    if hundreds:
        out += ("két" if hundreds == 2 else _UNITS[hundreds] if hundreds > 1 else "") + "száz"
    if tens and units:
        out += _TENS_PREFIX[tens]
    elif tens:
        out += _TENS_ALONE[tens]
    if units:
        out += "kettő" if (units == 2 and final_group) else ("két" if units == 2 else _UNITS[units])
    return out


def hu_number_words(n: int) -> str:
    """Spell out a positive integer in Hungarian (AkH. 12 rules).

    Numbers above 2000 are hyphenated between the non-zero groups of three
    digits, e.g. ``43116500`` -> ``negyvenhárommillió-száztizenhatezer-ötszáz``.
    """
    if n <= 0 or n >= 10**12:
        raise ValueError("supported range is 1..999 999 999 999")
    names = ("", "ezer", "millió", "milliárd")
    groups: list[int] = []
    rest = n
    while rest:
        rest, g = divmod(rest, 1000)
        groups.append(g)
    parts: list[str] = []
    for idx in range(len(groups) - 1, -1, -1):
        g = groups[idx]
        if not g:
            continue
        words = _below_thousand(g, final_group=idx == 0)
        if idx == 1 and g == 1 and n < 2000:
            words = ""  # "ezer" rather than "egyezer" for 1000..1999
        parts.append(words + names[idx])
    return ("-" if n > 2000 else "").join(parts)


@dataclass(frozen=True)
class Company:
    """A fictional company as it appears in the documents."""

    name: str
    seat: str
    reg_no: str
    tax_no: str
    bank_account: str
    bank: str
    email_domain: str


# --------------------------------------------------------------------------------------
# Parties and people
# --------------------------------------------------------------------------------------
VALLALKOZO: Final[Company] = Company(
    name="Építő-Mester Kft.",
    seat="1158 Budapest, Habarcs utca 14.",
    reg_no="01-09-987654",
    tax_no="29876543-2-42",
    bank_account="19900017-20045617-00000000",
    bank="Minta Bank Zrt.",
    email_domain="epito-mester.example",
)
MEGRENDELO: Final[Company] = Company(
    name="Lakóház Beruházó Zrt.",
    seat="1123 Budapest, Képzelet utca 8.",
    reg_no="01-10-998877",
    tax_no="28765431-2-43",
    bank_account="19900024-30078425-00000000",
    bank="Minta Bank Zrt.",
    email_domain="lakohaz-beruhazo.example",
)

# --------------------------------------------------------------------------------------
# Money (integers in HUF; derived values are computed, never typed twice)
# --------------------------------------------------------------------------------------
PRICE_NET: Final[int] = 48_500_000
PRICE_VAT: Final[int] = PRICE_NET * VAT_RATE_PERCENT // 100
PRICE_GROSS: Final[int] = PRICE_NET + PRICE_VAT
ADVANCE_NET: Final[int] = PRICE_NET * 30 // 100
ADVANCE_VAT: Final[int] = ADVANCE_NET * VAT_RATE_PERCENT // 100
ADVANCE_GROSS: Final[int] = ADVANCE_NET + ADVANCE_VAT
FINAL_NET: Final[int] = PRICE_NET - ADVANCE_NET
FINAL_VAT: Final[int] = FINAL_NET * VAT_RATE_PERCENT // 100
FINAL_GROSS: Final[int] = FINAL_NET + FINAL_VAT
PENALTY_DAILY: Final[int] = PRICE_NET * 5 // 1000  # 0,5 % of the net price per day
PENALTY_CAP: Final[int] = PRICE_NET * 10 // 100
PENALTY_CLAIMED_DAYS: Final[int] = 14
PENALTY_CLAIMED: Final[int] = PENALTY_DAILY * PENALTY_CLAIMED_DAYS
EXTRA_WORK_NET: Final[int] = 2_400_000

# --------------------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------------------
CONTRACT_DATE: Final[date] = date(2026, 2, 10)
ADVANCE_INVOICE_DATE: Final[date] = date(2026, 2, 11)
PLANS_DEADLINE: Final[date] = date(2026, 3, 1)
PLANS_DELIVERED_PER_VALLALKOZO: Final[date] = date(2026, 3, 18)
PLANS_DELIVERED_PER_MEGRENDELO: Final[date] = date(2026, 2, 26)
DEADLINE_ORIGINAL: Final[date] = date(2026, 6, 30)
PLANS_DELAY_DAYS: Final[int] = (PLANS_DELIVERED_PER_VALLALKOZO - PLANS_DEADLINE).days
DEADLINE_EXTENDED: Final[date] = date.fromordinal(DEADLINE_ORIGINAL.toordinal() + PLANS_DELAY_DAYS)
COMPLETION_REPORTED: Final[date] = date(2026, 7, 8)
HANDOVER_DATE: Final[date] = date(2026, 7, 14)
INVOICE_ISSUE_DATE: Final[date] = date(2026, 7, 15)
INVOICE_DUE_DATE: Final[date] = date(2026, 8, 14)
DEFECTS_DEADLINE: Final[date] = date(2026, 7, 31)
DEFECTS_FIXED_PER_VALLALKOZO: Final[date] = date(2026, 7, 29)
EMAIL_A_DATE: Final[date] = date(2026, 8, 20)
EMAIL_B_DATE: Final[date] = date(2026, 8, 25)
EMAIL_C_DATE: Final[date] = date(2026, 8, 27)
EXPORT_DATE: Final[date] = date(2026, 9, 2)
DEMAND_DATE: Final[date] = date(2026, 9, 10)
INTEREST_FROM: Final[date] = date(2026, 8, 15)

CONTRACT_NO: Final[str] = "LB-VSZ-2026/004"
INVOICE_NO: Final[str] = "EM-2026/0147"
ADVANCE_INVOICE_NO: Final[str] = "EM-2026/0031"
LAW_FIRM_FILE_NO: Final[str] = "KT/2026/0412"
CASE_TITLE: Final[str] = "Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj megfizetése"


def _assert_internal_consistency() -> None:
    """Fail fast if the arithmetic or the calendar facts ever drift."""
    assert PRICE_GROSS == 61_595_000
    assert (ADVANCE_NET, ADVANCE_VAT, ADVANCE_GROSS) == (14_550_000, 3_928_500, 18_478_500)
    assert (FINAL_NET, FINAL_VAT, FINAL_GROSS) == (33_950_000, 9_166_500, 43_116_500)
    assert ADVANCE_GROSS + FINAL_GROSS == PRICE_GROSS
    assert PENALTY_DAILY == 242_500 and PENALTY_CLAIMED == 3_395_000 and PENALTY_CAP == 4_850_000
    assert PLANS_DELAY_DAYS == 17 and date(2026, 7, 17) == DEADLINE_EXTENDED
    assert (HANDOVER_DATE - DEADLINE_ORIGINAL).days == PENALTY_CLAIMED_DAYS
    assert HANDOVER_DATE < DEADLINE_EXTENDED
    assert (INVOICE_DUE_DATE - INVOICE_ISSUE_DATE).days == 30
    assert (INTEREST_FROM - INVOICE_DUE_DATE).days == 1
    assert DEFECTS_FIXED_PER_VALLALKOZO <= DEFECTS_DEADLINE
    assert hu_number_words(PRICE_NET) == "negyvennyolcmillió-ötszázezer"
    assert hu_number_words(PRICE_GROSS) == "hatvanegymillió-ötszázkilencvenötezer"
    assert hu_number_words(FINAL_GROSS) == "negyvenhárommillió-száztizenhatezer-ötszáz"
    assert hu_number_words(1002) == "ezerkettő" and hu_number_words(2_222) == "kétezer-kétszázhuszonkettő"


_assert_internal_consistency()


def _email(local: str, company: Company) -> str:
    return f"{local}@{company.email_domain}"


PEOPLE: Final[dict[str, dict[str, str]]] = {
    "megrendelo_ceo": {
        "name": "dr. Lakatos Ilona",
        "name_cap": "Dr. Lakatos Ilona",
        "title": "vezérigazgató",
        "email": _email("lakatos.ilona", MEGRENDELO),
    },
    "megrendelo_tech": {
        "name": "Fehér Tamás",
        "title": "műszaki igazgató",
        "email": _email("feher.tamas", MEGRENDELO),
    },
    "megrendelo_pm": {
        "name": "Tóth Krisztina",
        "title": "projektmenedzser",
        "email": _email("toth.krisztina", MEGRENDELO),
    },
    "vallalkozo_md": {
        "name": "Mester Gábor",
        "title": "ügyvezető",
        "email": _email("mester.gabor", VALLALKOZO),
    },
    "vallalkozo_site": {
        "name": "Kiss Bence",
        "title": "építésvezető",
        "email": _email("kiss.bence", VALLALKOZO),
        "reg_no": "MV-É-01-99147",
    },
    "vallalkozo_finance": {
        "name": "Szalai Judit",
        "title": "pénzügyi ügyintéző",
        "email": _email("szamlazas", VALLALKOZO),
    },
    "inspector": {
        "name": "Bodnár Zoltán",
        "title": "műszaki ellenőr",
        "firm": "Bodnár Mérnökiroda Kft.",
        "reg_no": "ME-É-01-99088",
    },
    "lawyer": {
        "name": "dr. Kovács Anna",
        "name_cap": "Dr. Kovács Anna",
        "title": "ügyvéd",
        "kasz": "99000412",
    },
}

PROJECT: Final[dict[str, str]] = {
    "name": "Mintakert Lakópark",
    "building": "12 lakásos társasház",
    "address": "1117 Budapest, Mintakert utca 21.",
    "hrsz": "4321/17",
    "permit": "BP-11/0456-9/2025.",
}

LAW_FIRM: Final[dict[str, str]] = {
    "name": "Kovács & Társai Ügyvédi Iroda",
    "address": "1055 Budapest, Paragrafus utca 5.",
    "email": "iroda@kovacs-tarsai.example",
    "web": "www.kovacs-tarsai.example",
}

FICTION_NOTICE_HU: Final[str] = "Fiktív mintadokumentum – kizárólag bemutató és tesztelési célra."


def placeholders() -> dict[str, str]:
    """Flat ``dotted.key -> text`` map used by the HTML templates."""
    p = PEOPLE
    values: dict[str, str] = {
        "case.title": CASE_TITLE,
        "fiction.notice": FICTION_NOTICE_HU,
        "contract.no": CONTRACT_NO,
        "contract.date": hu_date(CONTRACT_DATE),
        "project.name": PROJECT["name"],
        "project.building": PROJECT["building"],
        "project.address": PROJECT["address"],
        "project.hrsz": PROJECT["hrsz"],
        "project.permit": PROJECT["permit"],
        "price.net": hu_ft(PRICE_NET),
        "price.net_number": hu_number(PRICE_NET),
        "price.net_words": hu_number_words(PRICE_NET) + " forint",
        "price.vat": hu_ft(PRICE_VAT),
        "price.vat_number": hu_number(PRICE_VAT),
        "price.gross": hu_ft(PRICE_GROSS),
        "price.gross_number": hu_number(PRICE_GROSS),
        "price.gross_words": hu_number_words(PRICE_GROSS) + " forint",
        "vat.rate": f"{VAT_RATE_PERCENT}%",
        "advance.net": hu_ft(ADVANCE_NET),
        "advance.net_number": hu_number(ADVANCE_NET),
        "advance.vat_number": hu_number(ADVANCE_VAT),
        "advance.gross_number": hu_number(ADVANCE_GROSS),
        "advance.invoice_no": ADVANCE_INVOICE_NO,
        "advance.invoice_date": hu_date(ADVANCE_INVOICE_DATE),
        "final.net": hu_ft(FINAL_NET),
        "final.net_number": hu_number(FINAL_NET),
        "final.vat": hu_ft(FINAL_VAT),
        "final.vat_number": hu_number(FINAL_VAT),
        "final.gross": hu_ft(FINAL_GROSS),
        "final.gross_number": hu_number(FINAL_GROSS),
        "final.gross_words": hu_number_words(FINAL_GROSS) + " forint",
        "invoice.no": INVOICE_NO,
        "invoice.issue_date": hu_date(INVOICE_ISSUE_DATE),
        "invoice.performance_date": hu_date(HANDOVER_DATE),
        "invoice.due_date": hu_date(INVOICE_DUE_DATE),
        "plans.deadline": hu_date(PLANS_DEADLINE),
        "deadline.original": hu_date(DEADLINE_ORIGINAL),
        "handover.date": hu_date(HANDOVER_DATE),
        "demand.date": hu_date(DEMAND_DATE),
        "demand.interest_from": hu_date(INTEREST_FROM),
        "penalty.claimed": hu_ft(PENALTY_CLAIMED),
        "law_firm.name": LAW_FIRM["name"],
        "law_firm.address": LAW_FIRM["address"],
        "law_firm.email": LAW_FIRM["email"],
        "law_firm.web": LAW_FIRM["web"],
        "law_firm.file_no": LAW_FIRM_FILE_NO,
    }
    for prefix, company in (("vallalkozo", VALLALKOZO), ("megrendelo", MEGRENDELO)):
        values[f"{prefix}.name"] = company.name
        values[f"{prefix}.seat"] = company.seat
        values[f"{prefix}.reg_no"] = company.reg_no
        values[f"{prefix}.tax_no"] = company.tax_no
        values[f"{prefix}.bank_account"] = company.bank_account
        values[f"{prefix}.bank"] = company.bank
    for key, person in p.items():
        for field, text in person.items():
            values[f"people.{key}.{field}"] = text
    return values
