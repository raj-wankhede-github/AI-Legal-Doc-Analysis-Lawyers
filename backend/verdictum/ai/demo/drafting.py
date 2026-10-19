"""Offline demo generator for template-based drafting (``DraftSectionOutput``).

Deterministic and grounded like the real model is required to be:

* the case passages are cut into units (lines and sentences, footers dropped); every source quote is a
  verbatim excerpt of one unit and is checked with :func:`verdictum.ai.verification.match_score` before it is
  emitted, so server-side verification passes;
* facts (contract, invoice, handover, set-off, deadline extension, party identifiers, bank account …) are
  extracted with patterns tuned to Hungarian legal documents, and paragraphs only state what the quoted units
  say; anything a section needs but the documents lack becomes a ``[[HIÁNYZÓ: …]]`` marker;
* the sections of the default payment-demand and statement-of-claim templates get dedicated composers
  (rich output for the sample case in ``samples/``); every other section gets a generic composer that
  quotes the most relevant passages and marks the data its instructions ask for (court, fee, case number);
* revise mode keeps the current paragraphs and visibly applies the lawyer's feedback (an added, flagged
  paragraph grounded in the most relevant passage, cited by the document's name and exhibit number, or a
  marker when the documents have nothing to offer);
* amounts are written with no-break spaces between the digit groups and before ``Ft`` (Hungarian typography;
  an amount never wraps in the middle).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
from typing import Any

from verdictum.ai.demo import register_structured
from verdictum.ai.provider import DemoContext, Passage
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.schemas.drafting import DraftParagraph, DraftSectionOutput, missing_markers
from verdictum.ai.verification import match_score

MAX_QUOTE = 300
NBSP = "\u00a0"
MONTHS = (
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
_MONTH_ALT = "|".join(MONTHS)
DATE_RE = re.compile(rf"(?<!\d)(\d{{4}})\. ?({_MONTH_ALT}) (\d{{1,2}})\.?(?:-[a-záéíóöőúüű]{{1,6}})?(?![\w])")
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
FOOTER_RE = re.compile(r"Fiktív mintadokumentum|\|\s*\d+\.\s*oldal\s*/\s*\d+")
_HYPHEN_BREAK_RE = re.compile(r"(?<=\w)[-‐‑][^\S\n]*\n\s*(?=\w)")
_WS_RE = re.compile(r"\s+")
_SENTENCE_END_RE = re.compile(r"[.!?…][\"”’)]*(\s+)")
_CLAUSE_NO_RE = re.compile(r"\d{1,2}(?:\.\d{1,2})*\.\s")
_WORD_RE = re.compile(r"\w+")
ABBREVIATIONS = frozenset(
    {
        "kft", "zrt", "bt", "nyrt", "kkt", "ptk", "pp", "mt", "itv", "dr", "pl", "stb", "ún", "u", "sz", "kb",
        "cg", "korm", "tv", "törv", "ill", "vö", "ifj", "id", "özv", "hrsz", "ker", "krt", "em", "db", "tel",
        "jan", "febr", "márc", "ápr", "jún", "júl", "aug", "szept", "okt", "nov", "dec", "s.k", "sk", "ld",
    }
)  # fmt: skip
_STOPWORDS = frozenset(
    {
        "hogy", "egy", "nem", "van", "volt", "mint", "vagy", "csak", "már", "még", "meg", "ami", "aki",
        "amely",
        "ezt", "azt", "itt", "ott", "pedig", "illetve", "valamint", "továbbá", "szerint", "alapján", "között",
        "után", "előtt", "miatt", "kell", "lehet", "kérem", "kérjük", "legyen", "részletesebben", "írd",
        "írja", "szakasz", "szakaszt", "bekezdés", "the", "and", "for", "with", "that", "this", "from", "are",
    }
)  # fmt: skip
_VOWELS = "aáeéiíoóöőuúüű"
_VOWEL_SOUNDING_LETTERS = "AÁEÉIÍOÓÖŐUÚÜŰFLMNRSX"


# =========================================================================== small helpers
def collapse(text: str) -> str:
    return _WS_RE.sub(" ", text).strip()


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


def parse_date(match: re.Match[str] | None) -> date | None:
    if match is None:
        return None
    try:
        return date(int(match.group(1)), MONTHS.index(match.group(2)) + 1, int(match.group(3)))
    except (ValueError, IndexError):
        return None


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


def stems(text: str) -> set[str]:
    result: set[str] = set()
    for word in _WORD_RE.findall(text.casefold()):
        if word in _STOPWORDS or len(word) < 4 or word.isdigit():
            continue
        result.add(word[:6])
    return result


def sentence_case(text: str) -> str:
    lowered = text.lower()
    return lowered[:1].upper() + lowered[1:]


def is_heading(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return (
        6 <= len(text) <= 90 and len(letters) >= 5 and sum(c.isupper() for c in letters) / len(letters) > 0.7
    )


def split_sentences(text: str) -> list[str]:
    """Hungarian-aware sentence split: abbreviations, dates and ``15.)`` style numbers end no sentence."""
    parts: list[str] = []
    start = 0
    for match in _SENTENCE_END_RE.finditer(text):
        nxt = text[match.end() : match.end() + 1]
        if not nxt:
            continue
        rest = text[match.end() :]
        if nxt.isdigit():
            if not _CLAUSE_NO_RE.match(rest):
                continue
        elif not (nxt.isupper() or nxt in '„"('):
            continue
        before = text[start : match.start()]
        token_match = re.search(r"(\S+)$", before)
        token = token_match.group(1).lstrip('(„"').lower() if token_match else ""
        # Abbreviations, roman numerals and anything ending in a digit (dates "2026. július 14.",
        # references "191/2009.", clause numbers "4.4.") do not end a sentence.
        if token in ABBREVIATIONS or re.fullmatch(r"[ivxlc]+", token) or token[-1:].isdigit():
            continue
        parts.append(text[start : match.start(1)])
        start = match.end()
    parts.append(text[start:])
    return [p for p in (collapse(x) for x in parts) if p]


# =========================================================================== corpus
@dataclass(frozen=True)
class Unit:
    order: int
    passage: Passage
    text: str
    kind: str  # "line" | "sentence"
    line_no: int = -1


@dataclass(frozen=True)
class Hit:
    unit: Unit
    spans: tuple[tuple[int, int], ...]
    matches: tuple[re.Match[str], ...]

    @property
    def text(self) -> str:
        return self.unit.text

    def captured(self, index: int = 0, group: int = 1) -> str:
        """Capture ``group`` of the match of the ``index``-th find() pattern."""
        return self.matches[index].group(group)

    def date_near(self, anchor: Pattern) -> date | None:
        """The date in the unit closest to the first match of ``anchor`` (e.g. the date the plans arrived,
        not the contractual deadline mentioned in the same sentence)."""
        anchor_match = _compile(anchor).search(self.unit.text)
        dates = list(DATE_RE.finditer(self.unit.text))
        if not dates:
            return None
        if anchor_match is None:
            return parse_date(dates[0])
        center = (anchor_match.start() + anchor_match.end()) // 2
        best = min(dates, key=lambda m: abs((m.start() + m.end()) // 2 - center))
        return parse_date(best)

    def quote(self) -> str:
        text = self.unit.text
        if len(text) <= MAX_QUOTE:
            return text
        start = min(s for s, _ in self.spans)
        end = max(e for _, e in self.spans)
        if end - start > MAX_QUOTE:
            start, end = self.spans[0]
        slack = MAX_QUOTE - (end - start)
        left = max(0, start - slack // 2)
        right = min(len(text), left + MAX_QUOTE)
        left = max(0, right - MAX_QUOTE)
        if left > 0:
            space = text.find(" ", left)
            left = space + 1 if 0 <= space < start else left
        if right < len(text):
            space = text.rfind(" ", end, right)
            right = space if space > end else right
        return text[left:right].strip()

    def source(self) -> SourceRef | None:
        for candidate in (self.quote(), self.unit.text[:MAX_QUOTE]):
            verified, _ = match_score(candidate, self.unit.passage.text)
            if verified:
                return SourceRef(ref=self.unit.passage.ref, quote=candidate)
        return None


Pattern = re.Pattern[str] | str


def _compile(pattern: Pattern) -> re.Pattern[str]:
    return pattern if isinstance(pattern, re.Pattern) else re.compile(pattern, re.IGNORECASE)


class Corpus:
    """Lines and sentences of the passages, in document order."""

    def __init__(self, passages: Sequence[Passage]) -> None:
        self.passages = list(passages)
        self.units: list[Unit] = []
        self.lines_by_passage: dict[str, list[Unit]] = {}
        seen: set[tuple[str, str]] = set()
        for passage in self.passages:
            lines: list[Unit] = []
            blocks: list[list[str]] = [[]]
            for line_no, raw in enumerate(passage.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
                if not raw.strip() or FOOTER_RE.search(raw):
                    blocks.append([])
                    continue
                blocks[-1].append(raw)
                text = collapse(raw)
                if len(text) >= 3 and (passage.ref, text) not in seen:
                    unit = Unit(len(self.units), passage, text, "line", line_no)
                    self.units.append(unit)
                    lines.append(unit)
                    seen.add((passage.ref, text))
            self.lines_by_passage[passage.ref] = lines
            for block in blocks:
                if not block:
                    continue
                joined = _HYPHEN_BREAK_RE.sub("", "\n".join(block))
                for sentence in split_sentences(joined):
                    if len(sentence) >= 3 and (passage.ref, sentence) not in seen:
                        self.units.append(Unit(len(self.units), passage, sentence, "sentence"))
                        seen.add((passage.ref, sentence))
        # Units are appended passage by passage, so ``order`` is document order.

    def find(
        self,
        *patterns: Pattern,
        prefer: Sequence[Pattern] = (),
        exclude: Pattern | None = None,
        units: Iterable[Unit] | None = None,
    ) -> Hit | None:
        """Best unit matching all ``patterns`` (scored by ``prefer`` matches, short units, document order)."""
        compiled = [_compile(p) for p in patterns]
        preferred = [_compile(p) for p in prefer]
        excluded = _compile(exclude) if exclude is not None else None
        best: tuple[tuple[int, int, int], Hit] | None = None
        for unit in units if units is not None else self.units:
            if excluded is not None and excluded.search(unit.text):
                continue
            matches = [p.search(unit.text) for p in compiled]
            if not all(matches):
                continue
            found = tuple(m for m in matches if m is not None)
            score = sum(1 for p in preferred if p.search(unit.text))
            key = (-score, int(len(unit.text) > MAX_QUOTE), unit.order)
            if best is None or key < best[0]:
                best = (key, Hit(unit, tuple((m.start(), m.end()) for m in found), found))
        return best[1] if best is not None else None

    def units_of(self, document_ref: str) -> list[Unit]:
        return [u for u in self.units if u.passage.document_ref == document_ref]

    def document_refs(self) -> list[str]:
        return list(dict.fromkeys(p.document_ref for p in self.passages))

    def relevant(self, terms: set[str], *, exclude: Iterable[str] = (), limit: int = 3) -> list[Hit]:
        """Complete sentences with the largest stem overlap with ``terms`` (ties: document order).

        Wrapped PDF lines, headings and over-long units are skipped, and a sentence that contains (or is
        contained in) an already chosen one or an ``exclude`` text is not repeated.
        """
        scored: list[tuple[int, int, Unit]] = []
        for unit in self.units:
            if unit.kind != "sentence" or not 40 <= len(unit.text) <= 350 or is_heading(unit.text):
                continue
            overlap = len(terms & stems(unit.text))
            if overlap:
                scored.append((-overlap, unit.order, unit))
        scored.sort(key=lambda item: (item[0], item[1]))
        chosen: list[str] = [collapse(x).casefold() for x in exclude if x]
        hits: list[Hit] = []
        for _, _, unit in scored:
            key = unit.text.casefold()
            if any(key in other or other in key for other in chosen):
                continue
            chosen.append(key)
            hits.append(Hit(unit, ((0, min(len(unit.text), MAX_QUOTE)),), ()))
            if len(hits) >= limit:
                break
        return hits


# =========================================================================== facts
@dataclass(frozen=True)
class Value:
    text: str
    hit: Hit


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


# =========================================================================== output builder
@dataclass
class Writer:
    paragraphs: list[DraftParagraph] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def add(
        self,
        text: str,
        *hits: Hit | None,
        needs_review: bool = False,
        note: str | None = None,
    ) -> None:
        sources: list[SourceRef] = []
        seen: set[tuple[str, str]] = set()
        for hit in hits:
            if hit is None:
                continue
            source = hit.source()
            if source is not None and (source.ref, source.quote) not in seen:
                seen.add((source.ref, source.quote))
                sources.append(source)
        markers = missing_markers(text)
        for marker in markers:
            if marker not in self.missing:
                self.missing.append(marker)
        flagged = needs_review or bool(markers)
        if flagged and note is None:
            note = "Hiányzó adatot tartalmaz." if markers else "Ellenőrizendő."
        self.paragraphs.append(
            DraftParagraph(
                text=text, sources=sources, needs_review=flagged, review_note=note if flagged else None
            )
        )

    def output(self) -> DraftSectionOutput:
        return DraftSectionOutput(paragraphs=self.paragraphs, missing_information=self.missing)


def _v(value: Value | None, marker: str) -> str:
    return value.text if value is not None else f"[[HIÁNYZÓ: {marker}]]"


def _h(value: Value | None) -> Hit | None:
    return value.hit if value is not None else None


def _assertion(hit: Hit | None) -> bool:
    return (
        hit is not None
        and re.search(
            r"tájékoztatása szerint|állítása szerint|álláspontunk szerint|álláspontja szerint",
            hit.text,
            re.IGNORECASE,
        )
        is not None
    )


@dataclass
class Section:
    key: str
    title: str
    instructions: str
    objective: str | None
    ctx: DemoContext
    corpus: Corpus
    facts: Facts

    @property
    def client(self) -> str:
        return self.facts.client or "[[HIÁNYZÓ: az ügyfél neve]]"

    @property
    def opponent(self) -> str:
        return self.facts.opponent or "[[HIÁNYZÓ: az ellenérdekű fél neve]]"

    @property
    def firm_name(self) -> str:
        return str(self.ctx.extras.get("firm_name") or "az iroda")

    def deadline_days(self, default: int) -> int:
        match = re.search(r"(\d{1,2})\s*(?:napon|nap)", str(self.ctx.extras.get("lawyer_instructions") or ""))
        return int(match.group(1)) if match and 1 <= int(match.group(1)) <= 90 else default


Composer = Callable[[Section, Writer], None]
_DAYS = {8: "8 (nyolc)", 15: "15 (tizenöt)", 30: "30 (harminc)"}


# ====================================================================== payment demand (fizetési felszólítás)
def ff_addressee(s: Section, w: Writer) -> None:
    party = s.facts.opponent_party
    lines = [s.opponent]
    if party.representative is not None:
        rep = party.representative.text
        lines.append(f"{rep[:1].upper()}{rep[1:]} részére")
    lines.append(_v(party.seat, "a címzett székhelye"))
    lines.append("Tértivevényes ajánlott küldeményként")
    w.add("\n".join(lines), _h(party.seat), _h(party.representative))


def ff_subject(s: Section, w: Writer) -> None:
    invoice = s.facts.invoice_no
    if invoice is not None:
        w.add(
            f"Tárgy: Fizetési felszólítás – {with_article(invoice.text)} számú végszámla kiegyenlítése",
            invoice.hit,
        )
        return
    contract = s.facts.contract_no
    if contract is not None:
        w.add(
            f"Tárgy: Fizetési felszólítás – {with_article(contract.text)} számú szerződésből eredő tartozás",
            contract.hit,
        )
        return
    w.add("Tárgy: Fizetési felszólítás – [[HIÁNYZÓ: a követelés jogcíme (számla vagy szerződés száma)]]")


def ff_intro(s: Section, w: Writer) -> None:
    party = s.facts.client_party
    representative = s.facts.opponent_party.representative
    w.add("Tisztelt Hölgyem/Uram!" if representative else "Tisztelt Címzett!", _h(representative))
    w.add(
        f"Alulírott, {with_article(s.firm_name)} ügyvédje, {with_article(s.client)} (székhely: "
        f"{_v(party.seat, 'az ügyfél székhelye')}; cégjegyzékszám: "
        f"{_v(party.reg_no, 'az ügyfél cégjegyzékszáma')}; "
        "a továbbiakban: Ügyfelem) meghatalmazott jogi képviselőjeként, a mellékelt meghatalmazás alapján az "
        "alábbiakról tájékoztatom Önöket.",
        _h(party.seat),
        _h(party.reg_no),
    )


def _contract_sentence(s: Section, subject: str | None = None) -> tuple[str, list[Hit | None]]:
    facts = s.facts
    if subject is None:
        subject = f"Ügyfelem és {with_article(s.opponent)} (a továbbiakban: Társaság)"
    details = [
        f"szerződésszám: {_v(facts.contract_no, 'a szerződés száma')}",
        f"kelt: {_v(facts.contract_date, 'a szerződés kelte')}",
    ]
    joined = "; ".join(details)
    text = f"{subject} között vállalkozási szerződés jött létre ({joined}; a továbbiakban: Szerződés)"
    if facts.net_price is not None:
        price = facts.net_price.text
        text += f", amelyben a felek nettó {price} vállalkozói díjban állapodtak meg"
    return text + ".", [_h(facts.contract_no), _h(facts.contract_date), _h(facts.net_price)]


def ff_facts(s: Section, w: Writer) -> None:
    facts = s.facts
    text, hits = _contract_sentence(s)
    w.add(text, *hits)

    handover = facts.handover
    performance = (
        f"Ügyfelem a Szerződés szerinti munkát elvégezte, a műszaki átadás-átvételre {handover.text} napján "
        "került sor."
        if handover is not None
        else "Ügyfelem a Szerződés szerinti munkát elvégezte; az átadás-átvétel napja: "
        "[[HIÁNYZÓ: az átadás-átvétel "
        "napja]]."
    )
    hits = [_h(handover)]
    if facts.acceptance is not None:
        performance += (
            " A Társaság a munkát a hiánypótlási listában foglaltak teljesítésének feltételével vette át."
        )
        hits.append(facts.acceptance)
    w.add(performance, *hits)

    if facts.defects_fixed is not None:
        match = DATE_RE.search(facts.defects_fixed.text)
        when = match.group(0) if match else "a kitűzött határidőn belül"
        w.add(
            f"Ügyfelem tájékoztatása szerint a hiánypótlási listában szereplő hiányosságokat {when} "
            "kijavította.",
            facts.defects_fixed,
            needs_review=True,
            note=(
                "Az ügyfél nyilatkozatán alapul; a kijavítást rögzítő közös bejárási jegyzőkönyv beszerzendő."
            ),
        )

    invoice, amount, issued, due = (
        facts.invoice_no,
        facts.invoice_amount,
        facts.invoice_issued,
        facts.due_date,
    )
    if invoice is not None:
        details = [
            f"kiállítás: {issued.text}" if issued else None,
            f"fizetési határidő: {hu_date(due[0])}" if due else None,
        ]
        joined = "; ".join(d for d in details if d)
        w.add(
            f"Ügyfelem {with_article(invoice.text)} számú végszámlát bruttó "
            f"{_v(amount, 'a számla összege')} összegről állította ki{f' ({joined})' if joined else ''}.",
            invoice.hit,
            due[1] if due else None,
        )
    else:
        w.add(
            "Ügyfelem a teljesítést követően végszámlát állított ki: [[HIÁNYZÓ: a végszámla száma, kelte és "
            "összege]]."
        )

    if (
        facts.nonpayment is not None
        and not _assertion(facts.nonpayment)
        and "megtagad" not in facts.nonpayment.text
    ):
        w.add(
            "A Társaság a végszámla ellenértékét a fizetési határidő lejártáig nem fizette meg, és azt a mai "
            "napig sem "
            "egyenlítette ki.",
            facts.nonpayment,
        )
    elif facts.nonpayment is not None:
        w.add("A Társaság a végszámla teljes összegének megfizetését megtagadta.", facts.nonpayment)
    else:
        w.add(
            "Ügyfelem tájékoztatása szerint a Társaság a végszámla ellenértékét a mai napig nem fizette meg.",
            needs_review=True,
            note=(
                "Az ügyfél nyilatkozatán alapul; a nemfizetést a dokumentumok nem igazolják "
                "(folyószámla-kivonat)."
            ),
        )


def ff_objections(s: Section, w: Writer) -> None:
    facts = s.facts
    raised = False
    if facts.setoff is not None:
        raised = True
        w.add(
            f"A Társaság a teljesítési határidő elmulasztására hivatkozva {facts.setoff.text} összegű "
            "késedelmi "
            "kötbért számított be a végszámla összegébe.",
            facts.setoff.hit,
            facts.delay_claim,
        )
        if facts.extension is not None:
            w.add(
                "A beszámítást Ügyfelem nevében vitatom, mivel a kötbérkövetelés nem áll fenn: a kiviteli "
                "tervek "
                "késedelmes átadása miatt a teljesítési határidő a Szerződés alapján "
                f"{facts.extension.text.removesuffix('.')}-ig meghosszabbodott, így az átadás-átvétel "
                "határidőben "
                "történt.",
                facts.extension_clause,
                facts.extension.hit,
                _h(facts.plans_late),
                needs_review=True,
                note=(
                    "A tervek átadásának időpontja vitatott"
                    + (" (a Társaság korábbi átadásra hivatkozik)" if facts.plans_disputed else "")
                    + "; az átadás-átvételi elismervényt vagy az e-napló bejegyzést be kell szerezni."
                ),
            )
        else:
            w.add(
                "A beszámítást Ügyfelem nevében vitatom; a kötbérkövetelés alaptalanságát alátámasztó "
                "körülmény: "
                "[[HIÁNYZÓ: a határidő-módosítást vagy a késedelem kimentését igazoló adat]].",
            )
    if facts.defects_disputed is not None:
        raised = True
        w.add(
            "A Társaság arra is hivatkozik, hogy a hiánypótlási listában rögzített hiányosságok kijavítását "
            "Ügyfelem "
            "nem igazolta.",
            facts.defects_disputed,
        )
        w.add(
            "Ügyfelem álláspontja szerint a hiányosságokat határidőben kijavította; ennek igazolására "
            "[[HIÁNYZÓ: a hiánypótlás elvégzését igazoló közös bejárási jegyzőkönyv]] szükséges.",
            facts.defects_fixed,
            needs_review=True,
            note="A kijavítás igazolása hiányzik; a Szerződés közös bejárási jegyzőkönyvet ír elő.",
        )
    if not raised:
        w.add(
            "A rendelkezésre álló dokumentumok alapján a Társaság a követeléssel szemben kifogást nem "
            "terjesztett elő.",
            needs_review=True,
            note="Ellenőrizendő: a dokumentumokból kifogás nem azonosítható.",
        )


def ff_demand(s: Section, w: Writer) -> None:
    facts = s.facts
    days = s.deadline_days(8)
    invoice, amount, due = facts.invoice_no, facts.invoice_amount, facts.due_date
    principal = (
        f"{with_article(invoice.text)} számú végszámla szerinti {_v(amount, 'a tőkeösszeg')} tőkeösszeget"
        if invoice is not None
        else "[[HIÁNYZÓ: a tőkeösszeg és jogcíme]] tőkeösszeget"
    )
    start = (
        f"{hu_date(due[0] + timedelta(days=1))} napjától"
        if due
        else "[[HIÁNYZÓ: a késedelem kezdő napja]] napjától"
    )
    items = [
        f"a) {principal};",
        f"b) a tőkeösszeg után {start} a kifizetés napjáig járó, a Ptk. 6:155. §-a szerinti késedelmi "
        "kamatot;",
        "c) a behajtási költségátalányról szóló 2016. évi IX. törvény szerinti, 40 eurónak megfelelő "
        "forintösszegű "
        "behajtási költségátalányt.",
    ]
    w.add(
        "Mindezek alapján Ügyfelem nevében felszólítom a Társaságot, hogy a jelen levél kézhezvételétől "
        "számított "
        f"{_DAYS.get(days, str(days))} napon belül fizesse meg Ügyfelem részére\n" + "\n".join(items),
        _h(invoice),
        due[1] if due else None,
        facts.interest,
        facts.lump_sum,
    )
    reference = f", a közleményben {with_article(invoice.text)} számlaszám feltüntetésével" if invoice else ""
    w.add(
        f"A fenti összegeket Ügyfelem {_v(facts.bank, 'az ügyfél bankszámlaszáma')} számú bankszámlájára "
        "kérem "
        f"átutalni{reference}.",
        _h(facts.bank),
    )


def ff_attachments(s: Section, w: Writer) -> None:
    lines = ["Mellékletek:", "1. ügyvédi meghatalmazás (másolat)"]
    hits: list[Hit | None] = []
    for number, (label, hit) in enumerate(s.facts.documents, start=2):
        lines.append(f"{number}. {label} (másolat)")
        hits.append(hit)
    if not hits:
        lines.append("2. [[HIÁNYZÓ: a követelést igazoló okiratok]]")
    w.add("\n".join(lines), *hits)


# ======================================================================== statement of claim (keresetlevél)
def _attachment_numbers(s: Section) -> dict[str, str]:
    """``document_ref -> "A/n."`` (A/1. is the power of attorney)."""
    numbers: dict[str, str] = {}
    for index, (_, hit) in enumerate(s.facts.documents, start=2):
        numbers.setdefault(hit.unit.passage.document_ref, f"A/{index}.")
    return numbers


def _evidence(s: Section, *hits: Hit | None) -> str:
    numbers = _attachment_numbers(s)
    labels = dict((h.unit.passage.document_ref, label) for label, h in s.facts.documents)
    refs = list(dict.fromkeys(h.unit.passage.document_ref for h in hits if h is not None))
    items = [f"{labels.get(ref, 'okirat')} – {numbers[ref]} melléklet" for ref in refs if ref in numbers]
    return f" (Bizonyíték: {'; '.join(items)})" if items else ""


def _claim_value(s: Section) -> tuple[int | None, Hit | None]:
    amount = s.facts.invoice_amount
    if amount is None:
        return None, None
    return amount_value(amount.text), amount.hit


def soc_court(s: Section, w: Writer) -> None:
    value, value_hit = _claim_value(s)
    seat = s.facts.opponent_party.seat
    note = (
        "Az eljáró bíróság a pertárgyérték (hatáskör, Pp. 20. § – ellenőrizendő) és az alperes székhelye "
        "alapján határozandó meg."
    )
    if value is not None:
        level = "törvényszéki" if value > 30_000_000 else "járásbírósági"
        note += f" A dokumentált követelés összege alapján {level} hatáskör valószínű"
        note += f"; az alperes székhelye: {sentence_end(seat.text)}" if seat is not None else "."
    w.add(
        "[[HIÁNYZÓ: az eljáró bíróság megnevezése]] részére\nÜgyszám: (a bíróság tölti ki)",
        value_hit,
        _h(seat),
        needs_review=True,
        note=note,
    )


def _party_block(w: Writer, label: str, name: str, party: Party, extra: str | None) -> None:
    who = "a felperes" if label == "Felperes" else "az alperes"
    lines = [
        f"{label}: {name}",
        f"székhely: {_v(party.seat, f'{who} székhelye')}",
        f"cégjegyzékszám: {_v(party.reg_no, f'{who} cégjegyzékszáma')}",
        f"adószám: {_v(party.tax_no, f'{who} adószáma')}",
    ]
    if party.representative is not None:
        lines.append(f"képviseli: {party.representative.text}")
    if extra:
        lines.append(extra)
    w.add("\n".join(lines), _h(party.seat), _h(party.reg_no), _h(party.tax_no), _h(party.representative))


def soc_parties(s: Section, w: Writer) -> None:
    _party_block(
        w,
        "Felperes",
        s.client,
        s.facts.client_party,
        f"jogi képviselője: {s.firm_name} (meghatalmazás: A/1. melléklet)",
    )
    _party_block(w, "Alperes", s.opponent, s.facts.opponent_party, None)


def soc_right(s: Section, w: Writer) -> None:
    facts = s.facts
    contract = facts.contract_no
    basis = (
        f"{with_article(contract.text)} számú vállalkozási szerződésből eredő"
        if contract is not None
        else "a felek között létrejött vállalkozási szerződésből eredő"
    )
    w.add(
        f"A felperes az alperessel szemben {basis} vállalkozói díj és járulékai megfizetése iránt indít "
        "pert.",
        _h(contract),
    )
    amount = facts.invoice_amount
    if amount is not None and facts.invoice_no is not None:
        w.add(
            f"A pertárgy értéke {amount.text}, amely {with_article(facts.invoice_no.text)} "
            "számú végszámla kiegyenlítetlen bruttó összege; a késedelmi kamat és a perköltség a pertárgy "
            "értékébe nem "
            "számít bele.",
            amount.hit,
        )
    else:
        w.add("A pertárgy értéke: [[HIÁNYZÓ: a pertárgy értéke és számítási módja]].")


def soc_relief(s: Section, w: Writer) -> None:
    facts = s.facts
    amount, due = facts.invoice_amount, facts.due_date
    start = (
        f"{hu_date(due[0] + timedelta(days=1))} napjától"
        if due
        else "[[HIÁNYZÓ: a késedelmi kamat kezdő napja]] napjától"
    )
    w.add(
        "Kérem, hogy a Tisztelt Bíróság kötelezze az alperest, hogy 15 napon belül fizessen meg a "
        "felperesnek "
        f"{_v(amount, 'a tőkeösszeg')} tőkét, ennek {start} a kifizetés napjáig járó, a Ptk. 6:155. §-a "
        "szerinti "
        "késedelmi kamatát, 40 eurónak megfelelő forintösszegű behajtási költségátalányt, valamint a "
        "perköltséget.",
        _h(amount),
        due[1] if due else None,
        facts.interest,
    )


def soc_facts(s: Section, w: Writer) -> None:
    facts = s.facts
    number = 0

    def add(text: str, *hits: Hit | None, needs_review: bool = False, note: str | None = None) -> None:
        nonlocal number
        number += 1
        w.add(f"{number}. {text}{_evidence(s, *hits)}", *hits, needs_review=needs_review, note=note)

    text, hits = _contract_sentence(s, "A felperes és az alperes")
    add(text, *hits)
    if facts.handover is not None:
        add(
            f"A felperes a munkát elvégezte; a műszaki átadás-átvételre {facts.handover.text} napján került "
            "sor.",
            facts.handover.hit,
            facts.acceptance,
        )
    if facts.invoice_no is not None:
        due = facts.due_date
        add(
            f"A felperes {with_article(facts.invoice_no.text)} számú végszámlát bruttó "
            f"{_v(facts.invoice_amount, 'a számla összege')} összegről állította ki"
            + (f", {hu_date(due[0])} fizetési határidővel." if due else "."),
            facts.invoice_no.hit,
            due[1] if due else None,
        )
    if facts.nonpayment is not None:
        add("Az alperes a végszámla ellenértékét nem fizette meg.", facts.nonpayment)
    if facts.setoff is not None:
        add(
            f"Az alperes {facts.setoff.text} összegű késedelmi kötbérkövetelést számított be a végszámla "
            "összegébe.",
            facts.setoff.hit,
        )
        if facts.extension is not None:
            add(
                "A felperes álláspontja szerint a kiviteli tervek késedelmes átadása miatt a teljesítési "
                "határidő "
                f"{facts.extension.text.removesuffix('.')}-ig meghosszabbodott, ezért késedelem nem áll "
                "fenn.",
                facts.extension_clause,
                facts.extension.hit,
                _h(facts.plans_late),
                needs_review=True,
                note=(
                    "A tervátadás időpontja vitatott; átadás-átvételi elismervény vagy e-napló bejegyzés "
                    "szükséges."
                ),
            )
    if facts.defects_fixed is not None:
        add(
            "A felperes előadása szerint a hiánypótlási listában rögzített hiányosságokat határidőben "
            "kijavította.",
            facts.defects_fixed,
            needs_review=True,
            note="Bizonyítandó: a kijavítást rögzítő közös bejárási jegyzőkönyv nem áll rendelkezésre.",
        )
    if facts.demand_letter is not None:
        when = f" ({facts.demand_date.text})" if facts.demand_date else ""
        add(
            f"A felperes jogi képviselője útján fizetési felszólítást küldött az alperesnek{when}, amely "
            "eredménytelen "
            "maradt.",
            facts.demand_letter,
            _h(facts.demand_date),
        )
    if number == 0:
        w.add("[[HIÁNYZÓ: a keresetet megalapozó tények és bizonyítékok]]")


def soc_legal(s: Section, w: Writer) -> None:
    facts = s.facts
    w.add(
        "A felek között vállalkozási szerződés jött létre, amely alapján a felperes a mű elkészítésére, az "
        "alperes "
        "a vállalkozói díj megfizetésére köteles (Ptk. 6:238. § – ellenőrizendő). A felperes a munkát "
        "elvégezte és "
        "átadta, ezért a vállalkozói díj esedékessé vált.",
        _h(facts.contract_no),
        _h(facts.handover),
        needs_review=True,
        note="A díj esedékességére vonatkozó Ptk.-szakaszok pontos megjelölése ellenőrizendő.",
    )
    w.add(
        "Az alperes a fizetési határidő elmulasztásával késedelembe esett, ezért a tőkeösszeg után a Ptk. "
        "6:155. §-a "
        "szerinti késedelmi kamatot, továbbá a behajtási költségátalányról szóló 2016. évi IX. törvény "
        "szerinti "
        "behajtási költségátalányt is köteles megfizetni.",
        facts.interest,
        facts.due_date[1] if facts.due_date else None,
    )
    if facts.setoff is not None:
        w.add(
            "Az alperes által beszámított késedelmi kötbér (Ptk. 6:186. §) nem áll fenn, mert a teljesítési "
            "határidő a "
            "Szerződés alapján meghosszabbodott; nem létező követeléssel beszámítani nem lehet (Ptk. 6:49. § "
            "– "
            "ellenőrizendő).",
            facts.extension_clause,
            needs_review=True,
            note="A beszámítás és a kötbér szabályainak hivatkozása ellenőrizendő.",
        )


def soc_jurisdiction(s: Section, w: Writer) -> None:
    value, value_hit = _claim_value(s)
    seat = s.facts.opponent_party.seat
    if value is not None:
        level = "a törvényszék" if value > 30_000_000 else "a járásbíróság"
        comparison = "meghaladja" if value > 30_000_000 else "nem haladja meg"
        w.add(
            f"A pertárgy értéke ({thousands(value)}{NBSP}Ft) {comparison} a harmincmillió forintot, ezért a "
            f"per {level} hatáskörébe tartozik (Pp. 20. § – ellenőrizendő).",
            value_hit,
            needs_review=True,
            note="A hatásköri szabály ellenőrizendő.",
        )
    else:
        w.add("A hatáskör a pertárgy értékétől függ: [[HIÁNYZÓ: a pertárgy értéke]].")
    w.add(
        "Az illetékesség az alperes székhelyéhez igazodik (általános illetékesség); az alperes székhelye: "
        f"{sentence_end(_v(seat, 'az alperes székhelye'))}",
        _h(seat),
        s.facts.forum_clause,
        needs_review=True,
        note="Az illetékes bíróság megnevezése ellenőrizendő.",
    )


def soc_fee(s: Section, w: Writer) -> None:
    value, value_hit = _claim_value(s)
    w.add(
        "Az eljárási illeték összege [[HIÁNYZÓ: az eljárási illeték összege]], amelyet a felperes a "
        "keresetlevél "
        "benyújtásával egyidejűleg elektronikus úton fizet meg.",
        needs_review=True,
        note="Az illetéket az ügyvédnek kell kiszámítania.",
    )
    if value is not None:
        w.add(f"Az illeték alapja a pertárgy értéke: {thousands(value)}{NBSP}Ft.", value_hit)


def soc_other(s: Section, w: Writer) -> None:
    facts = s.facts
    if facts.demand_letter is not None:
        when = f" ({facts.demand_date.text})" if facts.demand_date else ""
        w.add(
            "A felperes a per megindítását megelőzően jogi képviselője útján írásban felszólította az "
            "alperest a "
            f"teljesítésre{when}; a felszólítás eredménytelen maradt.",
            facts.demand_letter,
            _h(facts.demand_date),
        )
    else:
        w.add("A per előtti egyeztetés: [[HIÁNYZÓ: a fizetési felszólítás és kézbesítésének napja]].")
    w.add(
        "A felperes jogi képviselővel jár el; a bírósággal jogi képviselője útján elektronikus úton tart "
        "kapcsolatot."
    )


def soc_attachments(s: Section, w: Writer) -> None:
    lines = ["A/1. ügyvédi meghatalmazás"]
    hits: list[Hit | None] = []
    numbers = _attachment_numbers(s)
    for label, hit in s.facts.documents:
        lines.append(f"{numbers[hit.unit.passage.document_ref]} {label}")
        hits.append(hit)
    lines.append(f"A/{len(s.facts.documents) + 2}. [[HIÁNYZÓ: az illeték megfizetésének igazolása]]")
    w.add("\n".join(lines), *hits)


# =========================================================================== shared / generic
def documents_reviewed(s: Section, w: Writer) -> None:
    documents = s.facts.documents
    if not documents:
        w.add("[[HIÁNYZÓ: a vizsgált dokumentumok]]")
        return
    w.add(
        "\n".join(f"{i}. {label}" for i, (label, _) in enumerate(documents, start=1)),
        *(h for _, h in documents),
    )
    w.add("A jogi vélemény kizárólag a fenti dokumentumokon és az ügyfél által közölt információkon alapul.")


# Data a template marks as possibly missing that the documents can visibly contain: the example marker is
# only emitted when no such value occurs in the passages.
_DETECTABLE: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cégjegyzékszám", REG_NO_RE),
    ("adószám", TAX_NO_RE),
    ("székhely", POSTAL_RE),
    ("bankszámla", BANK_RE),
)


def instruction_markers(s: Section) -> list[str]:
    """The ``[[HIÁNYZÓ: …]]`` examples of the section instructions that the documents do not resolve."""
    result: list[str] = []
    for description in missing_markers(s.instructions):
        if not description or description == "…" or "short Hungarian" in description:
            continue
        lowered = description.lower()
        resolved = any(
            word in lowered and any(pattern.search(u.text) for u in s.corpus.units)
            for word, pattern in _DETECTABLE
        )
        if not resolved and description not in result:
            result.append(description)
    return result


def document_label(s: Section, passage: Passage) -> str:
    labels = {hit.unit.passage.document_ref: label for label, hit in s.facts.documents}
    label = labels.get(passage.document_ref, passage.filename)
    return label[:1].upper() + label[1:]


def revision_source(s: Section, passage: Passage) -> str:
    """How a revision paragraph names its source inside a sentence: ``a Vállalkozási szerződés
    (LB-VSZ-2026/004; A/2. melléklet, 2. oldal)`` — the document's name and exhibit, never a file name."""
    labels = {hit.unit.passage.document_ref: label for label, hit in s.facts.documents}
    label = labels.get(passage.document_ref)
    if label is None:
        return f"{with_article(passage.filename)} ({passage.page_label})"
    exhibit = _attachment_numbers(s).get(passage.document_ref)
    where = f"{exhibit} melléklet, {passage.page_label}" if exhibit else passage.page_label
    named = label if label.casefold().startswith(("a ", "az ")) else with_article(label)
    if named.endswith(")"):
        return f"{named[:-1]}; {where})"
    return f"{named} ({where})"


def generic(s: Section, w: Writer) -> None:
    # Template instructions may be written in English; their Hungarian legal terms (words with Hungarian
    # accents, e.g. "beszámítás", "kötbér") and the section title drive the passage selection.
    hungarian_terms = " ".join(re.findall(r"\b\w*[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]\w*\b", s.instructions))
    terms = stems(s.title) | stems(hungarian_terms)
    hits = s.corpus.relevant(terms, limit=3)
    for hit in hits:
        passage = hit.unit.passage
        w.add(f"{document_label(s, passage)} ({passage.page_label}) szerint: „{hit.quote()}”", hit)
    markers = instruction_markers(s)
    for marker in markers:
        w.add(f"[[HIÁNYZÓ: {marker}]]")
    if not hits and not markers:
        w.add(f"[[HIÁNYZÓ: a(z) „{s.title}” szakaszhoz szükséges adatok a dokumentumokban nem találhatók]]")


# ====================================================================== defence (ellenkérelem) / opinion
def defence_court(s: Section, w: Writer) -> None:
    w.add(
        "[[HIÁNYZÓ: az eljáró bíróság megnevezése]]\nÜgyszám: [[HIÁNYZÓ: a bírósági ügyszám]]",
        needs_review=True,
        note="A bíróság és az ügyszám a kézbesített keresetlevélből vagy végzésből töltendő ki.",
    )


def defence_parties(s: Section, w: Writer) -> None:
    _party_block(w, "Felperes", s.opponent, s.facts.opponent_party, None)
    _party_block(
        w,
        "Alperes",
        s.client,
        s.facts.client_party,
        f"jogi képviselője: {s.firm_name} (meghatalmazás: B/1. melléklet)",
    )


def defence_intro(s: Section, w: Writer) -> None:
    w.add(
        "Az alperes jogi képviselője útján a felperes keresetlevelére a Tisztelt Bíróság által kitűzött "
        "határidőn belül az alábbi írásbeli ellenkérelmet terjeszti elő. A keresetlevél kézbesítésének "
        "napja: "
        "[[HIÁNYZÓ: a keresetlevél kézbesítésének napja]]."
    )


def defence_objection(s: Section, w: Writer) -> None:
    w.add(
        "Az alperes a rendelkezésre álló dokumentumok alapján pergátló kifogást nem terjeszt elő.",
        needs_review=True,
        note="Ellenőrizendő: a dokumentumokból perakadály nem azonosítható.",
    )


def defence_request(s: Section, w: Writer) -> None:
    w.add(
        "Kérem, hogy a Tisztelt Bíróság a keresetet utasítsa el, és kötelezze a felperest az alperes "
        "perköltségének megfizetésére.",
        needs_review=True,
        note="Ellenőrizendő, hogy az alperes a követelés bármely részét elismeri-e.",
    )


def opinion_questions(s: Section, w: Writer) -> None:
    guidance = [
        line.strip(" -•\t")
        for line in str(s.ctx.extras.get("lawyer_instructions") or "").splitlines()
        if line.strip(" -•\t")
    ]
    intro = f"Jelen jogi véleményt {with_article(s.client)} megbízásából, az alábbi kérdésekben készítettük:"
    if guidance:
        questions = "\n".join(f"{i}. {q}" for i, q in enumerate(guidance[:10], start=1))
        w.add(f"{intro}\n{questions}")
    else:
        w.add(
            f"{intro}\n1. [[HIÁNYZÓ: a megbízó által feltett jogkérdések]]",
            needs_review=True,
            note="A vélemény tárgyát (kérdéseit) az ügyvédnek kell rögzítenie.",
        )


COMPOSERS: dict[tuple[str | None, str], Composer] = {
    ("fizetesi_felszolitas", "cimzett"): ff_addressee,
    ("fizetesi_felszolitas", "targy"): ff_subject,
    ("fizetesi_felszolitas", "bevezetes"): ff_intro,
    ("fizetesi_felszolitas", "tenyallas"): ff_facts,
    ("fizetesi_felszolitas", "kifogasok"): ff_objections,
    ("fizetesi_felszolitas", "felszolitas"): ff_demand,
    ("fizetesi_felszolitas", "mellekletek"): ff_attachments,
    ("keresetlevel", "birosag"): soc_court,
    ("keresetlevel", "felek"): soc_parties,
    ("keresetlevel", "erveny_jog"): soc_right,
    ("keresetlevel", "kereseti_kerelem"): soc_relief,
    ("keresetlevel", "tenyek"): soc_facts,
    ("keresetlevel", "jogi_indokolas"): soc_legal,
    ("keresetlevel", "hataskor_illetekesseg"): soc_jurisdiction,
    ("keresetlevel", "illetek"): soc_fee,
    ("keresetlevel", "egyeb_nyilatkozatok"): soc_other,
    ("keresetlevel", "mellekletek"): soc_attachments,
    ("ellenkerelem", "birosag"): defence_court,
    ("ellenkerelem", "felek"): defence_parties,
    ("ellenkerelem", "bevezetes"): defence_intro,
    ("ellenkerelem", "perakadaly"): defence_objection,
    ("ellenkerelem", "erdemi_ellenkerelem"): defence_request,
    ("jogi_velemeny", "kerdesek"): opinion_questions,
    (None, "dokumentumok"): documents_reviewed,
    (None, "mellekletek"): ff_attachments,
}


# =========================================================================== revise
def revise(s: Section, w: Writer) -> None:
    current = s.ctx.extras.get("current_section") or {}
    cited: set[str] = set()
    for paragraph in current.get("paragraphs", []) if isinstance(current, Mapping) else []:
        if not isinstance(paragraph, Mapping):
            continue
        sources = [
            SourceRef(ref=str(src["ref"]), quote=str(src.get("quote", "")))
            for src in paragraph.get("sources", [])
            if isinstance(src, Mapping) and src.get("ref")
        ]
        cited.update(src.quote for src in sources)
        text = str(paragraph.get("text", ""))
        needs = bool(paragraph.get("needs_review"))
        note = paragraph.get("review_note")
        w.paragraphs.append(
            DraftParagraph(
                text=text,
                sources=sources,
                needs_review=needs,
                review_note=str(note) if needs and note else None,
            )
        )
        for marker in missing_markers(text):
            if marker not in w.missing:
                w.missing.append(marker)
    feedback = collapse(str(s.ctx.extras.get("feedback") or ""))
    hits = s.corpus.relevant(stems(feedback), exclude=cited, limit=1)
    if hits:
        hit = hits[0]
        w.add(
            "Az ügyvédi észrevételnek megfelelően kiegészítésként rögzítendő, hogy "
            f"{revision_source(s, hit.unit.passage)} szerint: „{hit.quote()}”",
            hit,
            needs_review=True,
            note="Az ügyvédi észrevétel alapján beillesztett kiegészítés – ellenőrizendő.",
        )
    else:
        excerpt = feedback if len(feedback) <= 80 else feedback[:77].rstrip() + "…"
        w.add(
            f"[[HIÁNYZÓ: az észrevételben („{excerpt}”) kért kiegészítéshez szükséges adat a dokumentumokban "
            "nem "
            "található]]"
        )


# =========================================================================== entry point
@register_structured(DraftSectionOutput)
def draft_section(ctx: DemoContext, instruction: str) -> DraftSectionOutput:
    """Demo output for one template section (generation or revision)."""
    raw_section = ctx.extras.get("section")
    raw_template = ctx.extras.get("template")
    section_info: Mapping[str, Any] = raw_section if isinstance(raw_section, Mapping) else {}
    template_info: Mapping[str, Any] = raw_template if isinstance(raw_template, Mapping) else {}
    key = str(section_info.get("key") or "")
    corpus = Corpus(ctx.passages)
    section = Section(
        key=key,
        title=str(section_info.get("title") or key or "Szakasz"),
        instructions=str(section_info.get("instructions") or ""),
        objective=str(template_info.get("objective")) if template_info.get("objective") else None,
        ctx=ctx,
        corpus=corpus,
        facts=Facts(corpus, ctx.case),
    )
    writer = Writer()
    if ctx.extras.get("mode") == "revise":
        revise(section, writer)
    else:
        composer = COMPOSERS.get((section.objective, key)) or COMPOSERS.get((None, key)) or generic
        composer(section, writer)
    if not writer.paragraphs:
        writer.add(f"[[HIÁNYZÓ: a(z) „{section.title}” szakasz tartalma]]")
    return writer.output()


__all__ = ["COMPOSERS", "Corpus", "Facts", "article", "draft_section", "split_sentences"]
