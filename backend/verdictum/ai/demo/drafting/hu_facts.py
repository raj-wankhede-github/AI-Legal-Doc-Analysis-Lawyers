"""Facts of a typical Hungarian payment dispute (:class:`Facts`), and Hungarian typography.

Patterns tuned to Hungarian legal documents: the contract, invoice, handover, set-off, deadline extension,
party identifiers and bank account, each with the unit that proves it. Amounts are written with no-break
spaces between the digit groups and before ``Ft``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from typing import Any

from verdictum.ai.demo.drafting.corpus import (
    _WS_RE,
    DATE_RE,
    MAX_QUOTE,
    MONTHS,
    Corpus,
    Hit,
    Unit,
    Value,
    is_heading,
    parse_date,
)

NBSP = "\u00a0"
AMOUNT_RE = re.compile(r"(?<![\d,.])(\d{1,3}(?:[  ]\d{3})+|\d{4,})\s?(?:Ft|forint|HUF)(?!\w)")
GROSS_RE = re.compile(r"bruttó\s+(\d{1,3}(?:[  ]\d{3})+|\d{4,})\s?(?:Ft|forint|HUF)(?!\w)")
NET_RE = re.compile(r"nettó\s+(\d{1,3}(?:[  ]\d{3})+|\d{4,})\s?(?:Ft|forint|HUF)(?!\w)")
INVOICE_RE = re.compile(r"(?<![A-Za-z0-9/-])([A-Z]{1,5}-\d{4}/\d{2,6})(?![\w/])")
CONTRACT_NO_RE = re.compile(r"(?<![A-Za-z0-9/-])([A-Z]{1,5}-[A-Z]{1,5}-\d{4}/\d{2,6})(?![\w/])")
BANK_RE = re.compile(r"(?<![\d-])(\d{8}-\d{8}(?:-\d{8})?)(?![\d-])")
REG_NO_RE = re.compile(r"(?<![\d-])(\d{2}-\d{2}-\d{6})(?![\d-])")
TAX_NO_RE = re.compile(r"(?<![\d-])(\d{8}-\d-\d{2})(?![\d-])")
POSTAL_RE = re.compile(
    r"(?<!\d)(\d{4} [A-ZÁÉÍÓÖŐÚÜŰ][\wáéíóöőúüű.-]*(?: [IVX]+\. kerület)?, "
    r"[^,;()\n]{2,60}?\d+(?:/[A-Za-z0-9]+)?\.?)"
    r"(?=[\s,;)]|$)"
)
REPRESENTATIVE_RE = re.compile(r"képviseli:\s*([^;(\n]{3,80}?)\s*(?:[;(]|$)")
DUE_RE = re.compile(
    rf"(?:({DATE_RE.pattern})[^.;]{{0,15}}fizetési határid)|(?:fizetési "
    rf"határid\w*:?\s+(?:\w+\s+){{0,3}}?({DATE_RE.pattern}))"
)
_VOWELS = "aáeéiíoóöőuúüű"
_VOWEL_SOUNDING_LETTERS = "AÁEÉIÍOÓÖŐUÚÜŰFLMNRSX"


# =========================================================================== Hungarian typography
def article(word: str) -> str:
    """Hungarian definite article for ``word`` (``a`` / ``az``), incl. acronyms and numerals."""
    w = word.lstrip("„\"'([ ")
    if not w:
        return "a"
    first = w[0]
    if first.lower() in _VOWELS:
        return "az"
    if first.isdigit():
        return "az" if first == "5" or (first == "1" and (len(w) == 1 or not w[1].isdigit())) else "a"
    acronym = (len(w) > 1 and w[1].isupper()) or (len(w) > 1 and w[1] in "-/")
    if acronym and first.isupper() and first in _VOWEL_SOUNDING_LETTERS:
        return "az"
    return "a"


def with_article(word: str, *, capital: bool = False) -> str:
    art = article(word)
    return f"{art.capitalize() if capital else art} {word}"


def hu_date(value: date) -> str:
    return f"{value.year}. {MONTHS[value.month - 1]} {value.day}."


def amount_text(raw: str) -> str:
    """``43 116 500`` (any spacing) → ``43 116 500 Ft`` with no-break spaces."""
    return _WS_RE.sub(NBSP, raw.strip()) + NBSP + "Ft"


def thousands(value: int) -> str:
    """``43116500`` → ``43 116 500`` (Hungarian digit grouping, no-break spaces)."""
    return f"{value:,}".replace(",", NBSP)


def sentence_end(text: str) -> str:
    """``text`` ending in exactly one full stop (addresses already end with one)."""
    return text.rstrip(" .") + "."


def amount_value(raw: str) -> int:
    return int(re.sub(r"\D", "", raw) or 0)


def sentence_case(text: str) -> str:
    lowered = text.lower()
    return lowered[:1].upper() + lowered[1:]


# =========================================================================== facts
@dataclass
class Party:
    name: str
    seat: Value | None = None
    reg_no: Value | None = None
    tax_no: Value | None = None
    representative: Value | None = None
    bank: Value | None = None


class Facts:
    """Facts of a typical Hungarian payment dispute, each with the unit that proves it."""

    def __init__(self, corpus: Corpus, case: Mapping[str, Any]) -> None:
        self.corpus = corpus
        self.client = str(case.get("client_name") or "").strip()
        self.opponent = str(case.get("opposing_party") or "").strip()

    # ----------------------------------------------------------------- parties
    def party(self, name: str) -> Party:
        result = Party(name=name)
        if not name:
            return result
        key = name.casefold()
        other = (self.opponent if name == self.client else self.client).casefold()
        # 1) "Name" line followed by "székhely: …", "cégjegyzékszám: …" lines (contract headers).
        for lines in self.corpus.lines_by_passage.values():
            for index, line in enumerate(lines):
                if line.text.casefold() != key and not (
                    line.text.casefold().startswith(key) and len(line.text) <= len(name) + 6
                ):
                    continue
                for follower in lines[index + 1 : index + 9]:
                    lowered = follower.text.casefold()
                    if (other and other in lowered) or lowered.startswith(("mint ", "másrészről")):
                        break
                    self._fill(result, follower)
        # 2) Inline: "Name (székhely: 1158 Budapest, …; cégjegyzékszám: …)".
        for unit in self.corpus.units:
            lowered = unit.text.casefold()
            position = lowered.find(key)
            if position < 0:
                continue
            tail_end = len(unit.text)
            if other:
                other_pos = lowered.find(other, position + len(key))
                tail_end = other_pos if other_pos >= 0 else tail_end
            tail = unit.text[position + len(name) : min(tail_end, position + len(name) + 260)]
            if not tail.lstrip().startswith(("(", ",", ":")):
                continue
            self._fill(result, unit, region=(position, position + len(name) + len(tail)))
        return result

    @staticmethod
    def _fill(party: Party, unit: Unit, region: tuple[int, int] | None = None) -> None:
        text = unit.text
        lo, hi = region if region is not None else (0, len(text))

        def search(pattern: re.Pattern[str]) -> re.Match[str] | None:
            match = pattern.search(text, lo, hi)
            return match

        lowered = text.casefold()
        if party.seat is None and ("székhely" in lowered or region is not None):
            match = search(POSTAL_RE)
            if match:
                party.seat = Value(match.group(1), Hit(unit, ((match.start(), match.end()),), (match,)))
        if party.reg_no is None and ("cégjegyzékszám" in lowered or "cg." in lowered):
            match = search(REG_NO_RE)
            if match:
                party.reg_no = Value(match.group(1), Hit(unit, ((match.start(), match.end()),), (match,)))
        if party.tax_no is None and "adószám" in lowered:
            match = search(TAX_NO_RE)
            if match:
                party.tax_no = Value(match.group(1), Hit(unit, ((match.start(), match.end()),), (match,)))
        if party.representative is None and region is None:
            match = REPRESENTATIVE_RE.search(text)
            if match:
                party.representative = Value(
                    match.group(1).strip(), Hit(unit, ((match.start(), match.end()),), (match,))
                )
        if party.bank is None and "bankszámla" in lowered:
            match = search(BANK_RE)
            if match:
                party.bank = Value(match.group(1), Hit(unit, ((match.start(), match.end()),), (match,)))

    @cached_property
    def client_party(self) -> Party:
        return self.party(self.client)

    @cached_property
    def opponent_party(self) -> Party:
        return self.party(self.opponent)

    # ----------------------------------------------------------------- contract & money
    @cached_property
    def contract(self) -> Hit | None:
        return self.corpus.find(CONTRACT_NO_RE, r"szerződés", DATE_RE, prefer=[r"kelt|létrejött|jött létre"])

    @cached_property
    def contract_no(self) -> Value | None:
        hit = self.contract or self.corpus.find(CONTRACT_NO_RE, r"szerződés")
        if hit is None:
            return None
        match = CONTRACT_NO_RE.search(hit.text)
        return Value(match.group(1), hit) if match else None

    @cached_property
    def contract_date(self) -> Value | None:
        hit = self.contract
        if hit is not None:
            match = DATE_RE.search(hit.text)
            if match and (parsed := parse_date(match)):
                return Value(hu_date(parsed), hit)
        signed = self.corpus.find(r"^Kelt:", DATE_RE)
        if signed is not None and (parsed := parse_date(DATE_RE.search(signed.text))):
            return Value(hu_date(parsed), signed)
        return None

    @cached_property
    def net_price(self) -> Value | None:
        hit = self.corpus.find(NET_RE, r"díj", exclude=r"előleg|kötbér|pótmunk")
        if hit is None:
            return None
        match = NET_RE.search(hit.text)
        return Value(amount_text(match.group(1)), hit) if match else None

    @cached_property
    def invoice(self) -> Hit | None:
        return self.corpus.find(
            INVOICE_RE,
            r"számla|számlá",
            AMOUNT_RE,
            prefer=[r"bruttó", r"kiállít", r"fizetési határid", DATE_RE],
            exclude=r"kötbér|beszámít|előleg",
        )

    @cached_property
    def invoice_no(self) -> Value | None:
        hit = self.invoice or self.corpus.find(INVOICE_RE, r"számla|számlá", exclude=r"előleg")
        if hit is None:
            return None
        match = INVOICE_RE.search(hit.text)
        return Value(match.group(1), hit) if match else None

    @cached_property
    def invoice_amount(self) -> Value | None:
        hit = self.invoice
        if hit is None:
            return None
        match = GROSS_RE.search(hit.text) or AMOUNT_RE.search(hit.text)
        return Value(amount_text(match.group(1)), hit) if match else None

    @cached_property
    def invoice_issued(self) -> Value | None:
        hit = self.invoice
        if hit is not None and re.search(r"kiállít", hit.text, re.IGNORECASE):
            parsed = hit.date_near(r"kiállít")
            if parsed is not None:
                return Value(hu_date(parsed), hit)
        return None

    @cached_property
    def due_date(self) -> tuple[date, Hit] | None:
        candidates: list[Hit | None] = [self.invoice, self.corpus.find(DUE_RE)]
        for hit in candidates:
            if hit is None:
                continue
            match = DUE_RE.search(hit.text)
            if match is None:
                continue
            inner = DATE_RE.search(match.group(0))
            parsed = parse_date(inner)
            if parsed is not None:
                return parsed, hit
        return None

    @cached_property
    def bank(self) -> Value | None:
        if self.client_party.bank is not None:
            return self.client_party.bank
        if self.client:
            hit = self.corpus.find(BANK_RE, re.escape(self.client), prefer=[r"bankszámlá"])
            if hit is not None:
                return Value(hit.captured(), hit)
        hit = self.corpus.find(BANK_RE, r"Ügyfelem|Vállalkozó\b", r"bankszámlá")
        return Value(hit.captured(), hit) if hit is not None else None

    # ----------------------------------------------------------------- events
    @cached_property
    def handover(self) -> Value | None:
        hit = self.corpus.find(
            r"átadás-átvétel",
            DATE_RE,
            prefer=[r"került sor", r"elvégezte"],
            exclude=r"határidő\b|köteles|kell|legkésőbb",
        )
        parsed = hit.date_near(r"átadás-átvétel") if hit is not None else None
        return Value(hu_date(parsed), hit) if hit is not None and parsed else None

    @cached_property
    def acceptance(self) -> Hit | None:
        return self.corpus.find(r"feltételével", r"átvesz|átvette|átveszi")

    @cached_property
    def defects_fixed(self) -> Hit | None:
        return self.corpus.find(
            r"kijavít",
            r"hiány",
            DATE_RE,
            prefer=[r"kijavította|kijavítottuk"],
            exclude=r"vállalja|köteles|legkésőbb",
        )

    @cached_property
    def defects_disputed(self) -> Hit | None:
        return self.corpus.find(r"hiányosság", r"nem igazolták|nem kerültek kijavításra|nem javította")

    @cached_property
    def nonpayment(self) -> Hit | None:
        return self.corpus.find(
            r"nem fizette meg|nem egyenlítette ki|nem fizették meg|megfizetését megtagad|nem teljesítette",
            prefer=[r"nem fizette meg|nem egyenlítette ki"],
        )

    @cached_property
    def setoff(self) -> Value | None:
        hit = self.corpus.find(r"beszámít", r"kötbér", AMOUNT_RE, exclude=r"vitat")
        if hit is None:
            return None
        match = AMOUNT_RE.search(hit.text)
        return Value(amount_text(match.group(1)), hit) if match else None

    @cached_property
    def delay_claim(self) -> Hit | None:
        return self.corpus.find(r"\d+ napos késedelem", exclude=r"tervek|érkeztek")

    @cached_property
    def extension(self) -> Value | None:
        hit = self.corpus.find(r"meghosszabbod", DATE_RE)
        parsed = hit.date_near(r"meghosszabbod|határidő") if hit is not None else None
        return Value(hu_date(parsed), hit) if hit is not None and parsed else None

    @cached_property
    def extension_clause(self) -> Hit | None:
        return self.corpus.find(r"meghosszabbod", r"késedelem napjainak|határidőn túl")

    @cached_property
    def plans_late(self) -> Value | None:
        hit = self.corpus.find(r"kiviteli terv", r"érkeztek meg|késéssel", DATE_RE)
        parsed = hit.date_near(r"érkeztek meg|késéssel") if hit is not None else None
        return Value(hu_date(parsed), hit) if hit is not None and parsed else None

    @cached_property
    def plans_disputed(self) -> Hit | None:
        return self.corpus.find(r"kiviteli terv", r"személyesen átadtuk|vitatjuk")

    @cached_property
    def interest(self) -> Hit | None:
        return self.corpus.find(r"6:155", prefer=[r"késedelmi kamat"])

    @cached_property
    def lump_sum(self) -> Hit | None:
        return self.corpus.find(r"behajtási költségátalány", prefer=[r"2016\. évi IX", r"40 euró"])

    @cached_property
    def demand_letter(self) -> Hit | None:
        return self.corpus.find(r"felszólít", r"napon belül", prefer=[r"kézhezvétel"])

    @cached_property
    def demand_date(self) -> Value | None:
        letter = self.demand_letter
        if letter is None:
            return None
        hit = self.corpus.find(
            r"^Budapest, |^Kelt", DATE_RE, units=self.corpus.units_of(letter.unit.passage.document_ref)
        )
        if hit is None:
            return None
        parsed = parse_date(DATE_RE.search(hit.text))
        return Value(hu_date(parsed), hit) if parsed else None

    @cached_property
    def forum_clause(self) -> Hit | None:
        return self.corpus.find(
            r"hatáskörrel és illetékességgel rendelkező bíróság|illetékes bíróság|alávetik"
        )

    # ----------------------------------------------------------------- documents
    @cached_property
    def documents(self) -> list[tuple[str, Hit]]:
        """A label for each case document (for attachment lists), with the unit that identifies it."""
        result: list[tuple[str, Hit]] = []
        for document_ref in self.corpus.document_refs():
            units = self.corpus.units_of(document_ref)
            if not units:
                continue
            label = self._document_label(units)
            if label is not None:
                result.append(label)
        return result

    def _document_label(self, units: list[Unit]) -> tuple[str, Hit] | None:
        find = self.corpus.find
        subject = find(r"^Tárgy: Fizetési felszólítás", units=units)
        if subject is not None:
            when = find(r"^Budapest, |^Kelt", DATE_RE, units=units)
            parsed = parse_date(DATE_RE.search(when.text)) if when else None
            return (
                f"ügyvédi fizetési felszólítás ({hu_date(parsed)})" if parsed else "fizetési felszólítás"
            ), subject
        mails = [u for u in units if u.text.startswith(("Feladó:", "Elküldve:"))]
        if len(mails) >= 2:
            dates = [parse_date(DATE_RE.search(u.text)) for u in units if u.text.startswith("Elküldve:")]
            dated = [d for d in dates if d is not None]
            span = f" ({hu_date(min(dated))} – {hu_date(max(dated))})" if len(dated) >= 2 else ""
            return f"a felek elektronikus levelezése{span}", Hit(mails[0], ((0, len(mails[0].text)),), ())
        # An invoice names itself in its first lines ("Számla sorszáma: EM-…"; OCR may drop the accents),
        # before any capitalised block heading such as "ELADÓ (SZÁLLÍTÓ)".
        own_invoice = find(INVOICE_RE, r"sz[aá]mla", units=units[:6])
        if own_invoice is not None:
            return f"{own_invoice.captured()} számú számla", own_invoice
        heading = next((u for u in units if u.kind == "line" and is_heading(u.text)), None)
        if heading is not None:
            label = sentence_case(heading.text)
            number = CONTRACT_NO_RE.search(" ".join(u.text for u in units[:12]))
            if "szerződés" in label.lower() and number:
                label = f"{label} ({number.group(1)})"
            elif "jegyzőkönyv" in label.lower():
                dated_hit = find(DATE_RE, r"időpont|kelt|^Budapest", units=units)
                parsed = parse_date(DATE_RE.search(dated_hit.text)) if dated_hit else None
                label = f"{label} ({hu_date(parsed)})" if parsed else label
            return label, Hit(heading, ((0, len(heading.text)),), ())
        invoice = find(INVOICE_RE, r"számla", units=units)
        if invoice is not None:
            return f"{invoice.captured()} számú számla", invoice
        first = units[0]
        filename = re.sub(r"^\d+[_ -]*", "", first.passage.filename.rsplit(".", 1)[0]).replace("_", " ")
        return filename or first.passage.filename, Hit(first, ((0, min(len(first.text), MAX_QUOTE)),), ())
