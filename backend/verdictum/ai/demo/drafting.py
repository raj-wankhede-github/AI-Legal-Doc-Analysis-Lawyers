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

India-profile firms (``extras["legal_profile"] == "in"``, design D15) take a separate path that writes the
draft's output language (``en``, ``hi``, ``mr``): :class:`InFacts` reads Indian cheque-dishonour documents in
English, Hindi and Marathi (ASCII or Devanagari digits, the danda-aware sentence split), ``IN_COMPOSERS``
write the sections of the s.138 complaint in English and Marathi (the seeded templates T4 and T5), every other
section gets the language-aware generic composer, and revise mode applies the feedback in the draft language.
Missing data becomes ``[[MISSING: …]]`` in the draft language; quotes stay verbatim in their original script.
The Hungarian path above is unchanged.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
from typing import Any

from verdictum.ai.demo import register_structured
from verdictum.ai.demo.analysis import DEVA_DIGITS, INDIA_PROFILE, legal_profile, term_keys
from verdictum.ai.demo.analysis import split_sentences as split_sentences_by_profile
from verdictum.ai.output_text import draft_texts
from verdictum.ai.provider import DemoContext, Passage
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.schemas.drafting import DraftParagraph, DraftSectionOutput, missing_markers
from verdictum.ai.verification import match_score
from verdictum.languages import UNCERTAIN_MARKERS, missing_marker, page_label, parse_page_label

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
    """Lines and sentences of the passages, in document order. ``profile="in"``: India-profile documents
    (the danda-aware sentence split and the Indian samples' fictional-notice footers)."""

    def __init__(self, passages: Sequence[Passage], *, profile: str = "hu") -> None:
        self.passages = list(passages)
        self.profile = profile
        self.units: list[Unit] = []
        self.lines_by_passage: dict[str, list[Unit]] = {}
        india = profile == INDIA_PROFILE
        footer = IN_FOOTER_RE if india else FOOTER_RE
        sentences_of = split_sentences_in if india else split_sentences
        seen: set[tuple[str, str]] = set()
        for passage in self.passages:
            lines: list[Unit] = []
            blocks: list[list[str]] = [[]]
            for line_no, raw in enumerate(passage.text.replace("\r\n", "\n").replace("\r", "\n").split("\n")):
                if not raw.strip() or footer.search(raw):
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
                for sentence in sentences_of(joined):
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
    language: str = "hu"
    """Language of the default review notes (the draft's output language)."""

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
        if flagged and note is None and self.language != "hu":
            note = draft_texts(self.language).marker_note if markers else IN_REVIEW_NOTES[self.language]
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
def _keep_current_paragraphs(ctx: DemoContext, w: Writer) -> set[str]:
    """Revise mode: copy the paragraphs of the current section into ``w``; returns the quotes they cite."""
    current = ctx.extras.get("current_section") or {}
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
    return cited


def revise(s: Section, w: Writer) -> None:
    cited = _keep_current_paragraphs(s.ctx, w)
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


# =========================================================================== India profile (design D15)
# India-profile firms (extras["legal_profile"] == "in") get dedicated composers for the two seeded s.138
# complaint templates only (objective cheque_complaint, English T4 and Marathi T5: IN_COMPOSERS), a
# language-aware generic composer for every other section and a language-aware revise mode, all writing in
# the draft's output language. Facts come from InFacts (patterns of Indian cheque-dishonour documents in
# English, Hindi and Marathi, read with ASCII or Devanagari digits); every paragraph that states a fact cites
# verbatim units, and a fact the documents lack becomes a [[MISSING: …]] marker. Names, banks and the reason
# for return are written as the documents give them, dates as dd.mm.yyyy and amounts as "₹ 4,50,000/-".
# Statutory references are hints marked "(to be verified)" in the output language (verify with an advocate);
# the Marathi text is machine-written (native review pending).
IN_FOOTER_RE = re.compile(
    r"Fictional sample document|काल्पनिक नमूना दस्तावेज़|काल्पनिक नमुना दस्तऐवज|\bPage \d+ of \d+\b"
)
IN_REVIEW_NOTES: dict[str, str] = {"en": "To be checked.", "hi": "जाँच आवश्यक।", "mr": "तपासणी आवश्यक."}
_IN_D = "[0-9०-९]"
IN_DATE_RE = re.compile(
    rf"(?<![0-9०-९.])({_IN_D}{{1,2}})[./-]({_IN_D}{{1,2}})[./-]((?:19|20|१९|२०){_IN_D}{{2}})(?![0-9०-९])"
)
IN_AMOUNT_RE = re.compile(
    r"(?:₹|(?<![\wऀ-ॿ])(?:Rs\.?|INR|रु\.|रू\.))\s?"
    r"([0-9०-९]+(?:,[0-9०-९]{2,3})*(?:\.[0-9०-९]{1,2})?)(?:/-)?"
)
IN_CHEQUE_NO_RE = re.compile(
    r"(?:Cheque|cheque|CHQ|चेक|धनादेश)\s*(?:No\.?|Number|क्र\.|क्रमांक|नं\.|संख्या)?\s*([0-9०-९]{6})(?![0-9०-९])"
)
IN_INVOICE_RE = re.compile(r"(?<![\w/-])([A-Z]{1,6}/\d{4}-\d{2}/\d{3,6})(?![\w/])")
_IN_GROUPED_RE = re.compile(r"(?<![\d,.])(\d{1,3}(?:,\d{2})*,\d{3})(?![\d,])")
_BANK_NAME = r"[A-Z][^,;\n]*?(?:Ltd\.|Limited|Bank(?: Ltd\.| Limited)?)(?: \(fictional\))?"
_BRANCH = r"(?:,\s*([A-Z][\w-]*(?: [A-Z][\w-]*)* Branch))?"
DRAWN_ON_RE = re.compile(rf"drawn on ({_BANK_NAME}){_BRANCH}")
COLLECTING_BANK_RE = re.compile(
    rf"(?:through its banker|account No\.[^,;]*? with),?\s+({_BANK_NAME}){_BRANCH}"
)
RETURN_REASON_RE = re.compile(
    r"remark\s+[\"“]([^\"”]{3,60})[\"”]"
    r"|[\"“]((?:Funds Insufficient|Exceeds Arrangement|Account Closed|Payment Stopped|Signature Differs)"
    r"[^\"”]{0,30})[\"”]"
    r"|(अपुरा निधी|अपर्याप्त निधि|अपर्याप्त राशि)",
    re.IGNORECASE,
)
REGISTERED_OFFICE_RE = re.compile(r"(?:registered office|office) at\s+(.{5,160}?[–-]\s?\d{6})")
REPRESENTATIVE_IN_RE = re.compile(
    r"acting through its ([A-Z][a-z]+(?: [A-Z][a-z]+)*),\s+"
    r"((?:Mr|Ms|Mrs|Shri|Smt)\.?\s+[A-Z][a-z]+(?: [A-Z][a-z]+){0,2})"
)
COURT_PLACE_RE = re.compile(r"competent court at ([A-Z][a-z]+)")
_IN_PIN_RE = re.compile(r"[–-]\s?\d{6}")
_DATE_LINE_RE = re.compile(
    r"^(?:दि\.|दिनांक|पावती दिनांक|Date|Dated|Statement date)\s*:?\s*" + IN_DATE_RE.pattern
)
_NOTICE_MODES: tuple[tuple[str, str, str, str], ...] = (
    # (needle, English, Hindi, Marathi)
    ("registered post", "Registered Post A.D.", "पंजीकृत डाक ए.डी.", "नोंदणीकृत पोस्ट (पोचपावतीसह)"),
    ("speed post", "Speed Post", "स्पीड पोस्ट", "स्पीड पोस्ट"),
    ("courier", "courier", "कूरियर", "कुरिअर"),
    ("e-mail", "e-mail", "ई-मेल", "ई-मेल"),
)
_REPRESENTATIVE_TITLES_MR: dict[str, str] = {"Director": "संचालक", "Partner": "भागीदार", "Manager": "व्यवस्थापक"}
# Words of section titles, instructions and feedback that say what to write, not what to look for.
_IN_INSTRUCTION_WORDS = frozenset(
    {
        "add", "state", "mention", "include", "write", "insert", "describe", "set", "out", "cite", "each",
        "every", "exactly", "documents", "document", "paragraph", "paragraphs", "numbered", "section",
        "missing", "placeholder", "needs_review", "review_note", "advocate", "lawyer", "guidance", "verify",
        "verified", "output", "language", "fact", "facts", "source", "sources", "never", "only", "one",
        "line", "item", "items", "list", "short", "description", "statutory", "references",
    }
)  # fmt: skip


def _missing(description: str) -> str:
    return f"[[MISSING: {description}]]"


def split_sentences_in(text: str) -> list[str]:
    """India-profile sentence split (``analysis.sentence_spans(profile="in")``), whitespace collapsed."""
    return [s for s in (collapse(x) for x in split_sentences_by_profile(text, profile=INDIA_PROFILE)) if s]


def dmy(value: date) -> str:
    """``10.08.2026`` (the date form of the Indian documents)."""
    return f"{value.day:02d}.{value.month:02d}.{value.year}"


def rupees(number: str) -> str:
    """``₹ 4,50,000/-`` for the digits ``4,50,000`` or ``४,५०,०००``."""
    return f"₹ {number.translate(DEVA_DIGITS)}/-"


def _in_date(match: re.Match[str] | None) -> date | None:
    if match is None:
        return None
    try:
        return date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    except ValueError:
        return None


def in_date_near(hit: Hit | None, anchor: Pattern) -> date | None:
    """The date in the unit closest to the first match of ``anchor`` (the first date without one)."""
    if hit is None:
        return None
    dates = list(IN_DATE_RE.finditer(hit.text))
    if not dates:
        return None
    anchor_match = _compile(anchor).search(hit.text)
    if anchor_match is None:
        return _in_date(dates[0])
    center = (anchor_match.start() + anchor_match.end()) // 2
    return _in_date(min(dates, key=lambda m: abs((m.start() + m.end()) // 2 - center)))


def in_dates_of(text: str) -> set[str]:
    """Every date of ``text`` as ``dd.mm.yyyy`` (Devanagari digits read as ASCII)."""
    return {dmy(parsed) for match in IN_DATE_RE.finditer(text) if (parsed := _in_date(match)) is not None}


def in_terms(text: str) -> set[str]:
    """Keyword keys of ``text`` (``analysis.term_keys``) without the words that only say what to write and
    without short numbers (the day, month and year of a date match everywhere; dates count apart)."""
    return {
        term
        for term in term_keys(text)
        if term not in _IN_INSTRUCTION_WORDS and not (term.isdigit() and len(term) < 5)
    }


def _hit_of(unit: Unit) -> Hit:
    return Hit(unit, ((0, min(len(unit.text), MAX_QUOTE)),), ())


def _complete_units(corpus: Corpus) -> list[Unit]:
    """Sentence units, and line units that are not part of a sentence unit of their passage (a one-sentence
    Word paragraph is stored once, as a line); never a wrapped PDF line, which is a piece of a sentence."""
    sentences: dict[str, list[str]] = {}
    for unit in corpus.units:
        if unit.kind == "sentence":
            sentences.setdefault(unit.passage.ref, []).append(unit.text)
    return [
        unit
        for unit in corpus.units
        if unit.kind == "sentence" or not any(unit.text in s for s in sentences.get(unit.passage.ref, []))
    ]


def relevant_in(
    corpus: Corpus, terms: set[str], dates: set[str], *, exclude: Iterable[str] = (), limit: int = 3
) -> list[Hit]:
    """:meth:`Corpus.relevant` for India-profile text: keyword overlap plus a date the request names (weighted
    three times: a date points at the passage that records it, in whatever language)."""
    scored: list[tuple[int, int, Unit]] = []
    for unit in _complete_units(corpus):
        if not 30 <= len(unit.text) <= 350 or is_heading(unit.text):
            continue
        score = len(terms & in_terms(unit.text)) + 3 * len(dates & in_dates_of(unit.text))
        if score:
            scored.append((-score, unit.order, unit))
    scored.sort(key=lambda item: (item[0], item[1]))
    chosen: list[str] = [collapse(x).casefold() for x in exclude if x]
    hits: list[Hit] = []
    for _, _, unit in scored:
        key = unit.text.casefold()
        if any(key in other or other in key for other in chosen):
            continue
        chosen.append(key)
        hits.append(_hit_of(unit))
        if len(hits) >= limit:
            break
    return hits


@dataclass(frozen=True)
class InInvoice:
    no: str
    issued: str | None
    amount: str | None
    hit: Hit


@dataclass(frozen=True)
class InDocument:
    """A case document as a draft names it: its kind, its date and the unit that identifies it."""

    kind: str  # notice | reply | memo | statement | receipt | invoice | other
    date: str | None
    hit: Hit


_IN_DOC_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("reply", re.compile(r"बाबत उत्तर|in reply to|reply to (?:your|the)|नोटिस का उत्तर|नोटिशीस उत्तर", re.I)),
    ("notice", re.compile(r"LEGAL NOTICE|Legal notice under Section|कानूनी नोटिस|कायदेशीर नोटीस", re.I)),
    ("memo", re.compile(r"return memo|परत ज्ञापन|वापसी ज्ञापन", re.I)),
    ("statement", re.compile(r"statement of account|ledger|खाते उतारा|खाता विवरण", re.I)),
    ("receipt", re.compile(r"पावती|goods receipt|delivery receipt|रसीद", re.I)),
    ("invoice", re.compile(r"tax invoice|invoice no|बीजक", re.I)),
)
_IN_DOC_LABELS: dict[str, dict[str, tuple[str, str]]] = {
    # kind -> language -> (label with {date}, label without a date); English labels without the article.
    "notice": {
        "en": (
            "legal notice dated {date} under Section 138(b) of the Negotiable Instruments Act, 1881",
            "legal notice under Section 138(b) of the Negotiable Instruments Act, 1881",
        ),
        "hi": (
            "परक्राम्य लिखत अधिनियम, 1881 की धारा 138(b) के अंतर्गत दिनांक {date} का कानूनी नोटिस",
            "कानूनी नोटिस",
        ),
        "mr": (
            "परक्राम्य संलेख अधिनियम, 1881 च्या कलम 138(b) अन्वये दिनांक {date} ची कायदेशीर नोटीस",
            "कायदेशीर नोटीस",
        ),
    },
    "reply": {
        "en": ("reply of the accused dated {date}", "reply of the accused"),
        "hi": ("आरोपी का दिनांक {date} का उत्तर", "आरोपी का उत्तर"),
        "mr": ("आरोपीचे दिनांक {date} चे उत्तर", "आरोपीचे उत्तर"),
    },
    "memo": {
        "en": ("cheque return memo dated {date}", "cheque return memo"),
        "hi": ("दिनांक {date} का चेक वापसी ज्ञापन", "चेक वापसी ज्ञापन"),
        "mr": ("दिनांक {date} चे धनादेश परत ज्ञापन", "धनादेश परत ज्ञापन"),
    },
    "statement": {
        "en": ("statement of account dated {date}", "statement of account"),
        "hi": ("दिनांक {date} का खाता विवरण", "खाता विवरण"),
        "mr": ("दिनांक {date} चा खाते उतारा", "खाते उतारा"),
    },
    "receipt": {
        "en": ("goods receipt dated {date}", "goods receipt"),
        "hi": ("दिनांक {date} की माल प्राप्ति पावती", "माल प्राप्ति पावती"),
        "mr": ("दिनांक {date} ची माल प्राप्ती पावती", "माल प्राप्ती पावती"),
    },
    "invoice": {
        "en": ("invoice dated {date}", "invoice"),
        "hi": ("दिनांक {date} का बिल", "बिल"),
        "mr": ("दिनांक {date} चे बीजक", "बीजक"),
    },
}


def in_document_label(document: InDocument, language: str) -> str:
    """How a draft in ``language`` names ``document`` (English without the article)."""
    labels = _IN_DOC_LABELS.get(document.kind, {}).get(language if language in ("en", "hi", "mr") else "en")
    if labels is None:
        filename = document.hit.unit.passage.filename
        return re.sub(r"^\d+[_ -]*", "", filename.rsplit(".", 1)[0]).replace("_", " ") or filename
    with_date, without_date = labels
    return with_date.format(date=document.date) if document.date else without_date


class InFacts:
    """Facts of an Indian cheque-dishonour matter, each with the unit that proves it."""

    def __init__(self, corpus: Corpus, case: Mapping[str, Any]) -> None:
        self.corpus = corpus
        self.client = str(case.get("client_name") or "").strip()
        self.opponent = str(case.get("opposing_party") or "").strip()

    # ----------------------------------------------------------------- cheque
    @cached_property
    def cheque(self) -> Hit | None:
        return self.corpus.find(IN_CHEQUE_NO_RE, IN_DATE_RE, IN_AMOUNT_RE, prefer=[r"drawn on", r"issued"])

    @cached_property
    def cheque_no(self) -> Value | None:
        hit = self.cheque or self.corpus.find(IN_CHEQUE_NO_RE)
        match = IN_CHEQUE_NO_RE.search(hit.text) if hit is not None else None
        return Value(match.group(1).translate(DEVA_DIGITS), hit) if hit is not None and match else None

    @cached_property
    def cheque_date(self) -> Value | None:
        parsed = in_date_near(self.cheque, r"dated|दिनांक")
        return Value(dmy(parsed), self.cheque) if self.cheque is not None and parsed else None

    @cached_property
    def cheque_amount(self) -> Value | None:
        hit = self.cheque
        match = IN_AMOUNT_RE.search(hit.text) if hit is not None else None
        return Value(rupees(match.group(1)), hit) if hit is not None and match else None

    @cached_property
    def drawee_bank(self) -> Value | None:
        hit = self.corpus.find(DRAWN_ON_RE, prefer=[IN_CHEQUE_NO_RE])
        match = DRAWN_ON_RE.search(hit.text) if hit is not None else None
        return Value(_bank_text(match), hit) if hit is not None and match else None

    # ----------------------------------------------------------------- presentation and dishonour
    @cached_property
    def presentation(self) -> Hit | None:
        return self.corpus.find(
            r"presented|deposited",
            IN_DATE_RE,
            prefer=[r"through its banker", r"for collection"],
            exclude=r"returned",
        )

    @cached_property
    def presented_on(self) -> Value | None:
        parsed = in_date_near(self.presentation, r"presented|deposited|collection")
        return Value(dmy(parsed), self.presentation) if self.presentation is not None and parsed else None

    @cached_property
    def collecting_bank(self) -> Value | None:
        for hit in (self.presentation, self.corpus.find(COLLECTING_BANK_RE)):
            match = COLLECTING_BANK_RE.search(hit.text) if hit is not None else None
            if hit is not None and match:
                return Value(_bank_text(match), hit)
        return None

    @cached_property
    def account(self) -> Hit | None:
        return self.corpus.find(r"account No\.", COLLECTING_BANK_RE)

    @cached_property
    def dishonour(self) -> Hit | None:
        return self.corpus.find(
            r"returned unpaid|dishonou?red|bounced|न वटता|अनादरित",
            IN_DATE_RE,
            prefer=[r"remark|reason", r"memo"],
        )

    @cached_property
    def returned_on(self) -> Value | None:
        parsed = in_date_near(self.dishonour, r"returned|dishonou?r|bounced|अनादर|परत")
        return Value(dmy(parsed), self.dishonour) if self.dishonour is not None and parsed else None

    @cached_property
    def return_reason(self) -> Value | None:
        hit = self.dishonour
        match = RETURN_REASON_RE.search(hit.text) if hit is not None else None
        if hit is None or match is None:
            return None
        return Value(next(group for group in match.groups() if group), hit)

    @cached_property
    def memo_received(self) -> Value | None:
        hit = self.dishonour
        if hit is None or not re.search(r"received|मिळाले|प्राप्त", hit.text) or self.returned_on is None:
            return None
        parsed = in_date_near(hit, r"received|मिळाले|प्राप्त")
        return Value(dmy(parsed), hit) if parsed and dmy(parsed) != self.returned_on.text else None

    # ----------------------------------------------------------------- statutory notice
    @cached_property
    def notice_sent(self) -> Hit | None:
        return self.corpus.find(
            r"\b[Ss]ent by|dispatched by|पाठविली|भेजा गया",
            IN_DATE_RE,
            prefer=[r"Speed Post|Registered|e-mail"],
        )

    @cached_property
    def notice_date(self) -> Value | None:
        parsed = in_date_near(self.notice_sent, r" on |दिनांक")
        if self.notice_sent is not None and parsed:
            return Value(dmy(parsed), self.notice_sent)
        notice = next((d for d in self.documents if d.kind == "notice"), None)
        if notice is not None and notice.date:
            return Value(notice.date, notice.hit)
        return None

    @cached_property
    def notice_modes(self) -> list[tuple[str, str, str]]:
        """``(English, Hindi, Marathi)`` names of the ways the notice was sent."""
        text = self.notice_sent.text.casefold() if self.notice_sent is not None else ""
        return [(en, hi, mr) for needle, en, hi, mr in _NOTICE_MODES if needle in text]

    @cached_property
    def demand(self) -> Hit | None:
        return self.corpus.find(r"call upon|calls upon|मागणी करण्यात", IN_AMOUNT_RE, prefer=[r"15|fifteen"])

    @cached_property
    def notice_received(self) -> Value | None:
        hit = self.corpus.find(
            r"notice|नोटीस|नोटिस",
            IN_DATE_RE,
            r"received|served|delivered|मिळाली|प्राप्त",
            exclude=r"return memo|cheque return|[Ss]ent by",
        )
        parsed = in_date_near(hit, r"received|served|delivered|मिळाली|प्राप्त")
        return Value(dmy(parsed), hit) if hit is not None and parsed else None

    @cached_property
    def tracking(self) -> Hit | None:
        return self.corpus.find(r"tracking report|tracking|acknowledge?ment card|A\.D\. card|ट्रॅकिंग")

    @cached_property
    def reply_date(self) -> Value | None:
        reply = next((d for d in self.documents if d.kind == "reply"), None)
        return Value(reply.date, reply.hit) if reply is not None and reply.date else None

    @cached_property
    def no_payment(self) -> Hit | None:
        return self.corpus.find(r"No payment|no payment|not been paid|not paid|कोई भुगतान नहीं")

    # ----------------------------------------------------------------- debt
    @cached_property
    def invoices(self) -> list[InInvoice]:
        """Invoices of the documents: table rows with number, date and amount first, then numbers in prose."""
        found: dict[str, InInvoice] = {}
        for unit in self.corpus.units:
            numbers = IN_INVOICE_RE.findall(unit.text)
            if unit.kind != "line" or "|" not in unit.text or len(numbers) != 1 or numbers[0] in found:
                continue
            issued = _in_date(IN_DATE_RE.search(unit.text))
            tail = unit.text[unit.text.index(numbers[0]) + len(numbers[0]) :]
            amount = _IN_GROUPED_RE.search(tail)
            found[numbers[0]] = InInvoice(
                no=numbers[0],
                issued=dmy(issued) if issued else None,
                amount=f"₹ {amount.group(1)}" if amount else None,
                hit=_hit_of(unit),
            )
        for unit in self.corpus.units:
            for number in IN_INVOICE_RE.findall(unit.text):
                if number not in found:
                    found[number] = InInvoice(no=number, issued=None, amount=None, hit=_hit_of(unit))
        return sorted(found.values(), key=lambda invoice: invoice.no)

    @cached_property
    def supply(self) -> Hit | None:
        return self.corpus.find(r"supplied|आपूर्ति|पुरवठा", IN_INVOICE_RE, prefer=[IN_DATE_RE])

    @cached_property
    def total(self) -> Value | None:
        hit = self.corpus.find(
            r"total value|total|कुल राशि", IN_AMOUNT_RE, prefer=[r"invoices|बिलों", r"goods"], exclude=r"debits"
        )
        match = IN_AMOUNT_RE.search(hit.text) if hit is not None else None
        return Value(rupees(match.group(1)), hit) if hit is not None and match else None

    @cached_property
    def acknowledgment(self) -> Hit | None:
        return self.corpus.find(r"good condition", IN_DATE_RE)

    @cached_property
    def acknowledgment_local(self) -> Hit | None:
        return self.corpus.find(r"अच्छी हालत|सुस्थितीत|चांगल्या स्थितीत")

    @cached_property
    def balance(self) -> Value | None:
        hit = self.corpus.find(r"balance due|outstanding", IN_AMOUNT_RE)
        if hit is None:
            return None
        position = re.search(r"balance due|outstanding", hit.text)
        match = IN_AMOUNT_RE.search(hit.text, position.end() if position else 0)
        return Value(rupees(match.group(1)), hit) if match else None

    @cached_property
    def enforceable_debt(self) -> Hit | None:
        return self.corpus.find(r"legally enforceable debt")

    @cached_property
    def defences(self) -> list[Hit]:
        """Passages of the accused's defences: security cheque, cash payment, quality, authority."""
        patterns: tuple[tuple[str, str | None], ...] = (
            (r"सुरक्षा|security cheque|as (?:a )?security", None),
            (r"रोख|नकद|in cash", r"No cash receipt"),
            (r"निकृष्ट|inferior|poor quality|substandard|घटिया", None),
            (r"अधिकार नव्हता|no authority|not authori[sz]ed|अधिकार नहीं", None),
        )
        found = [self.corpus.find(pattern, exclude=exclude) for pattern, exclude in patterns]
        return [hit for hit in found if hit is not None]

    # ----------------------------------------------------------------- parties and court
    @cached_property
    def client_office(self) -> Value | None:
        hit = self.corpus.find(REGISTERED_OFFICE_RE, prefer=[re.escape(self.client)] if self.client else [])
        match = REGISTERED_OFFICE_RE.search(hit.text) if hit is not None else None
        return Value(match.group(1).strip(), hit) if hit is not None and match else None

    @cached_property
    def client_representative(self) -> tuple[str, Value] | None:
        hit = self.corpus.find(REPRESENTATIVE_IN_RE)
        match = REPRESENTATIVE_IN_RE.search(hit.text) if hit is not None else None
        return (match.group(1), Value(match.group(2), hit)) if hit is not None and match else None

    @cached_property
    def opponent_business(self) -> tuple[Value | None, Value | None]:
        """``(business, address)`` of a proprietor accused: a "Proprietor, …" line after the name (letter
        heads) or "Business (Proprietor: Name), address" (ledgers)."""
        if not self.opponent:
            return None, None
        key = self.opponent.casefold()
        for lines in self.corpus.lines_by_passage.values():
            for index, line in enumerate(lines):
                if key not in line.text.casefold() or len(line.text) > len(self.opponent) + 12:
                    continue
                business: Value | None = None
                address: Value | None = None
                for follower in lines[index + 1 : index + 5]:
                    proprietor = re.match(r"Proprietor[,:]?\s+(.+?)[,.]?$", follower.text)
                    if proprietor and business is None:
                        business = Value(proprietor.group(1), _hit_of(follower))
                    elif _IN_PIN_RE.search(follower.text) and address is None:
                        address = Value(follower.text.rstrip(" .,"), _hit_of(follower))
                if business is not None:
                    return business, address
        inline = re.compile(
            rf"([A-Z][\w&.' -]{{2,60}}?)\s*\(Proprietor:?\s*(?:Mr\.|Shri)?\s*{re.escape(self.opponent)}\),\s*"
            r"([^()\n]{5,120}?[–-]\s?\d{6})"
        )
        hit = self.corpus.find(inline)
        match = inline.search(hit.text) if hit is not None else None
        if hit is None or match is None:
            return None, None
        business_name = re.sub(r"^\w+:\s*", "", match.group(1)).strip()
        return Value(business_name, hit), Value(match.group(2).strip(), hit)

    @cached_property
    def court_place(self) -> Value | None:
        hit = self.corpus.find(COURT_PLACE_RE)
        match = COURT_PLACE_RE.search(hit.text) if hit is not None else None
        return Value(match.group(1), hit) if hit is not None and match else None

    # ----------------------------------------------------------------- documents
    @cached_property
    def documents(self) -> list[InDocument]:
        result: list[InDocument] = []
        for document_ref in self.corpus.document_refs():
            units = self.corpus.units_of(document_ref)
            if not units:
                continue
            head = units[:16]
            kind, hit = "other", _hit_of(units[0])
            for name, pattern in _IN_DOC_KINDS:
                matched = next((u for u in head if pattern.search(u.text)), None)
                if matched is not None or pattern.search(units[0].passage.filename.replace("_", " ")):
                    kind, hit = name, _hit_of(matched or units[0])
                    break
            result.append(InDocument(kind=kind, date=self._document_date(kind, units), hit=hit))
        return result

    def _document_date(self, kind: str, units: list[Unit]) -> str | None:
        if kind == "notice" and self.notice_sent is not None and self.notice_sent.unit in units:
            parsed = in_date_near(self.notice_sent, r" on ")
            if parsed:
                return dmy(parsed)
        for unit in units:
            match = _DATE_LINE_RE.match(unit.text)
            if match:
                parsed = _in_date(IN_DATE_RE.search(unit.text))
                if parsed:
                    return dmy(parsed)
        first = next((_in_date(IN_DATE_RE.search(u.text)) for u in units if IN_DATE_RE.search(u.text)), None)
        return dmy(first) if first else None


def _bank_text(match: re.Match[str]) -> str:
    return f"{match.group(1)}, {match.group(2)}" if match.group(2) else match.group(1)


@dataclass
class InSection:
    key: str
    title: str
    instructions: str
    objective: str | None
    language: str
    ctx: DemoContext
    corpus: Corpus
    facts: InFacts

    def pick(self, en: str, mr: str) -> str:
        """The text of the draft language (the dedicated composers write English or Marathi)."""
        return mr if self.language == "mr" else en

    def missing(self, en: str, mr: str) -> str:
        return f"[[MISSING: {self.pick(en, mr)}]]"

    def value(self, value: Value | None, en: str, mr: str) -> str:
        return value.text if value is not None else self.missing(en, mr)

    @property
    def client(self) -> str:
        return self.facts.client or self.missing("name of the complainant", "फिर्यादीचे नाव")

    @property
    def opponent(self) -> str:
        return self.facts.opponent or self.missing("name of the accused", "आरोपीचे नाव")

    def verify(self) -> str:
        """The uncertainty marker of the draft language: ``(to be verified)`` / ``(पडताळणी आवश्यक)``."""
        return UNCERTAIN_MARKERS["mr" if self.language == "mr" else "en"]

    def verify_bare(self) -> str:
        """The marker without its parentheses, for use inside a parenthesis."""
        return self.verify().strip("()")


InComposer = Callable[[InSection, Writer], None]


def _mode_text(s: InSection) -> str:
    modes = s.facts.notice_modes
    if not modes:
        return s.missing("mode of dispatch of the notice", "नोटीस पाठविण्याची पद्धत")
    names = [mr if s.language == "mr" else en for en, _, mr in modes]
    joiner = s.pick(" and ", " व ")
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + joiner + names[-1]


def _served(s: InSection) -> date | None:
    value = s.facts.notice_received
    if value is None:
        return None
    day, month, year = (int(part) for part in value.text.split("."))
    return date(year, month, day)


def _plus_one_month(value: date) -> date:
    year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
    for day in range(value.day, 27, -1):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, min(value.day, 28))


def in_synopsis(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    no = s.value(f.cheque_no, "cheque number", "धनादेश क्रमांक")
    cheque_date = s.value(f.cheque_date, "date of the cheque", "धनादेशाचा दिनांक")
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    bank = s.value(f.drawee_bank, "drawee bank and branch", "धनादेश ज्या बँकेवर काढला ती बँक व शाखा")
    presented = s.value(f.presented_on, "date of presentation", "धनादेश सादर केल्याचा दिनांक")
    collecting = s.value(f.collecting_bank, "collecting bank", "फिर्यादीची बँक")
    returned = s.value(f.returned_on, "date of the return memo", "धनादेश परत आल्याचा दिनांक")
    reason = s.value(f.return_reason, "reason for return", "परत येण्याचे कारण")
    informed = s.value(f.memo_received, "date of receipt of the return memo", "परत ज्ञापन मिळाल्याचा दिनांक")
    notice = s.value(f.notice_date, "date of the statutory notice", "वैधानिक नोटिशीचा दिनांक")
    served = s.value(f.notice_received, "date of service of the notice", "नोटीस मिळाल्याचा दिनांक")
    reply = s.value(f.reply_date, "date of the reply", "उत्तराचा दिनांक")
    service = _served(s)
    if service is not None:
        deadline, cause = service + timedelta(days=15), service + timedelta(days=16)
        expiry = s.pick(
            f"8. Expiry of the 15 days for payment: {dmy(deadline)}; cause of action: {dmy(cause)} (computed "
            "from "
            f"the date of service – {vb}).",
            f"8. रक्कम अदा करण्याची 15 दिवसांची मुदत संपली: {dmy(deadline)}; फिर्यादीचे कारण उद्भवले: {dmy(cause)} "
            f"(नोटीस मिळाल्याच्या दिनांकावरून गणना – {vb}).",
        )
    else:
        expiry = s.pick(
            "8. Expiry of the 15 days for payment and cause of action: "
            + _missing("date of service of the notice, from which both are computed")
            + ".",
            "8. 15 दिवसांची मुदत संपण्याचा व फिर्यादीचे कारण उद्भवण्याचा दिनांक: "
            + _missing("नोटीस मिळाल्याचा दिनांक, ज्यावरून दोन्हींची गणना होते")
            + ".",
        )
    lines = [
        s.pick("SYNOPSIS OF DATES AND EVENTS", "तारखा व घटनांचा सारांश"),
        s.pick(
            f"1. Parties: {s.client} (complainant) v. {s.opponent} (accused).",
            f"1. पक्षकार: {s.client} (फिर्यादी) विरुद्ध {s.opponent} (आरोपी).",
        ),
        s.pick(
            f"2. Cheque: No. {no} dated {cheque_date} for {amount}, drawn on {bank}.",
            f"2. धनादेश: क्रमांक {no}, दिनांक {cheque_date}, रक्कम {amount}, {bank} वर काढलेला.",
        ),
        s.pick(
            f"3. Presented for collection: {presented}, through {collecting}.",
            f"3. वटविण्यासाठी सादर: दिनांक {presented}, {collecting} मार्फत.",
        ),
        s.pick(
            f"4. Returned unpaid: {returned}, reason “{reason}”.",
            f"4. न वटता परत: दिनांक {returned}, कारण “{reason}”.",
        ),
        s.pick(
            f"5. Information of dishonour (return memo) received: {informed}.",
            f"5. अनादराची माहिती (परत ज्ञापन) मिळाल्याचा दिनांक: {informed}.",
        ),
        s.pick(
            f"6. Statutory notice: dated {notice}, sent by {_mode_text(s)}; received by the accused on "
            f"{served}.",
            f"6. वैधानिक नोटीस: दिनांक {notice}, {_mode_text(s)} द्वारे पाठविली; आरोपीस दिनांक {served} रोजी "
            "मिळाली.",
        ),
        s.pick(f"7. Reply of the accused: {reply}.", f"7. आरोपीचे उत्तर: दिनांक {reply}."),
        expiry,
    ]
    w.add(
        "\n".join(lines),
        f.cheque,
        _h(f.drawee_bank),
        f.presentation,
        f.dishonour,
        _h(f.notice_date),
        _h(f.notice_received),
        _h(f.reply_date),
        needs_review=True,
        note=s.pick(
            "Sanjabij Tari v. Kishore S. Borcar (2025): check the prescribed synopsis format and the "
            "court's "
            f"practice {v}; the dates after item 7 are computed.",
            f"Sanjabij Tari v. Kishore S. Borcar (2025): सारांशाचा विहित नमुना व न्यायालयाची पद्धत तपासा {v}; "
            "मुद्दा 7 नंतरचे दिनांक गणनेने काढलेले आहेत.",
        ),
    )


def _constitution(name: str, language: str) -> str | None:
    if re.search(r"Pvt\.? Ltd\.?|Private Limited", name):
        return "खाजगी मर्यादित कंपनी" if language == "mr" else "a private limited company"
    if re.search(r"\bLtd\.?$|\bLimited$", name):
        return "कंपनी" if language == "mr" else "a company"
    if re.search(r"\bLLP$", name):
        return "मर्यादित दायित्व भागीदारी संस्था" if language == "mr" else "a limited liability partnership"
    return None


def in_parties(s: InSection, w: Writer) -> None:
    f = s.facts
    constitution = _constitution(f.client, s.language)
    office = s.value(f.client_office, "registered office of the complainant", "फिर्यादीचे नोंदणीकृत कार्यालय")
    authorisation = s.missing(
        "board resolution or power of attorney authorising the representative",
        "प्रतिनिधीस अधिकार देणारा संचालक मंडळाचा ठराव किंवा मुखत्यारपत्र",
    )
    representative = f.client_representative
    if representative is not None:
        title, name = representative
        acts = s.pick(
            f"acts through its {title}, {name.text}, whose authority is filed with the complaint: "
            f"{authorisation}",
            f"आपल्या {_REPRESENTATIVE_TITLES_MR.get(title, title)}, {name.text}, यांच्यामार्फत ही फिर्याद दाखल "
            "करीत "
            f"आहे; त्यांच्या अधिकाराचा पुरावा: {authorisation}",
        )
    else:
        acts = s.pick(
            "acts through its authorised representative "
            + _missing("name and designation of the representative")
            + f", whose authority is filed with the complaint: {authorisation}",
            "आपल्या अधिकृत प्रतिनिधीमार्फत ("
            + _missing("प्रतिनिधीचे नाव व पद")
            + f") ही फिर्याद दाखल करीत आहे; त्यांच्या अधिकाराचा पुरावा: {authorisation}",
        )
    kind = constitution or s.missing("constitution of the complainant", "फिर्यादीचे स्वरूप")
    w.add(
        s.pick(
            f"1. The complainant, {s.client}, is {kind} having its registered office at {office}, and "
            f"{acts}.",
            f"1. फिर्यादी {s.client} ही {kind} असून तिचे नोंदणीकृत कार्यालय {office} येथे आहे. फिर्यादी {acts}.",
        ),
        _h(f.client_office),
        _h(representative[1] if representative is not None else None),
    )
    business, address = f.opponent_business
    if business is not None:
        where = s.value(address, "address of the accused", "आरोपीचा पत्ता")
        w.add(
            s.pick(
                f"2. The accused, {s.opponent}, is the proprietor of {business.text}, {where}, and the "
                "drawer of "
                "the cheque in question.",
                f"2. आरोपी {s.opponent} हे {business.text} या व्यवसायाचे मालक (प्रोप्रायटर) असून त्यांचा पत्ता "
                f"{where} असा आहे. आरोपी हे प्रस्तुत धनादेशाचे आहरणकर्ता आहेत.",
            ),
            business.hit,
            _h(address),
        )
    else:
        w.add(
            s.pick(
                f"2. The accused, {s.opponent}, is the drawer of the cheque in question: "
                + _missing("constitution and address of the accused")
                + ".",
                f"2. आरोपी {s.opponent} हे प्रस्तुत धनादेशाचे आहरणकर्ता आहेत: "
                + _missing("आरोपीचे स्वरूप व पत्ता")
                + ".",
            ),
            f.cheque,
        )


def _invoice_list(s: InSection) -> tuple[str, list[Hit | None]]:
    invoices = s.facts.invoices
    if not invoices:
        return s.missing("invoice numbers and dates", "बीजक क्रमांक व दिनांक"), []
    parts = []
    for invoice in invoices:
        details = ", ".join(x for x in (invoice.issued, invoice.amount) if x)
        parts.append(f"{invoice.no} ({details})" if details else invoice.no)
    joiner = s.pick(" and ", " व ")
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + joiner + parts[-1]
    return text, [invoice.hit for invoice in invoices]


def in_debt_and_cheque(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    invoices, invoice_hits = _invoice_list(s)
    w.add(
        s.pick(
            f"1. The complainant supplied goods to the accused under Invoice Nos. {invoices}.",
            f"1. फिर्यादीने बीजक क्रमांक {invoices} अन्वये आरोपीस माल पुरविला.",
        ),
        f.supply,
        *invoice_hits,
    )
    if f.total is not None:
        w.add(
            s.pick(
                f"2. The total value of the goods supplied is {f.total.text}.",
                f"2. पुरविलेल्या मालाचे एकूण मूल्य {f.total.text} आहे.",
            ),
            f.total.hit,
        )
    if f.acknowledgment is not None or f.acknowledgment_local is not None:
        when = in_date_near(f.acknowledgment, r"acknowledged|writing")
        on = dmy(when) if when else s.missing("date of the acknowledgment", "पोचपावतीचा दिनांक")
        w.add(
            s.pick(
                f"3. The accused's site supervisor acknowledged in writing on {on} that the goods were "
                "received "
                "in good condition.",
                f"3. आरोपीच्या साइट पर्यवेक्षकाने दिनांक {on} रोजी सर्व माल सुस्थितीत मिळाल्याचे लेखी मान्य केले.",
            ),
            f.acknowledgment,
            f.acknowledgment_local,
        )
    if f.balance is not None:
        w.add(
            s.pick(
                f"4. According to the complainant's statement of account, {f.balance.text} is due from the "
                "accused.",
                f"4. फिर्यादीच्या खाते उताऱ्यानुसार आरोपीकडून {f.balance.text} इतकी रक्कम येणे बाकी आहे.",
            ),
            f.balance.hit,
        )
    defences = f.defences
    no = s.value(f.cheque_no, "cheque number", "धनादेश क्रमांक")
    on = s.value(f.cheque_date, "date of the cheque", "धनादेशाचा दिनांक")
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    bank = s.value(f.drawee_bank, "drawee bank and branch", "बँक व शाखा")
    reply = next((d for d in f.documents if d.kind == "reply"), None)
    label = in_document_label(reply, s.language) if reply is not None else None
    raised_by = s.pick(f"The {label}" if label else "The documents", f"{label} यात" if label else "कागदपत्रांत")
    w.add(
        s.pick(
            f"5. Towards discharge of the said liability, the accused issued Cheque No. {no} dated {on} for "
            f"{amount}, drawn on {bank}, in favour of the complainant.",
            f"5. सदर देण्याच्या फेडीसाठी आरोपीने फिर्यादीच्या नावे {bank} वर काढलेला धनादेश क्रमांक {no}, दिनांक "
            f"{on}, रक्कम {amount} दिला.",
        ),
        f.cheque,
        _h(f.drawee_bank),
        needs_review=bool(defences),
        note=(
            s.pick(
                f"{raised_by} raises defences (security cheque, cash payment, quality, the supervisor's "
                "authority, as far as stated there): decide how to meet them; on security cheques see "
                "Sripati "
                f"Singh v. State of Jharkhand, 2021 {v}.",
                f"{raised_by} आरोपीचे बचाव आहेत (सुरक्षा धनादेश, रोख रक्कम, मालाचा दर्जा, पर्यवेक्षकाचा अधिकार – "
                "जेथे नमूद आहेत): त्यांना कसे उत्तर द्यायचे ते ठरवा; सुरक्षा धनादेशाबाबत Sripati Singh v. State "
                f"of Jharkhand, 2021 पाहा {v}.",
            )
            if defences
            else None
        ),
    )
    w.add(
        s.pick(
            "6. The cheque was issued for the discharge of a legally enforceable debt or liability; under "
            "Section "
            "139 of the Negotiable Instruments Act, 1881 the holder is presumed to have received it for the "
            f"discharge of a debt or liability {v}.",
            "6. सदर धनादेश कायदेशीररीत्या वसूलपात्र कर्ज किंवा दायित्वाच्या फेडीसाठी देण्यात आला होता; परक्राम्य "
            "संलेख अधिनियम, 1881 च्या कलम 139 अन्वये धारकाने तो कर्ज किंवा दायित्वाच्या फेडीसाठी स्वीकारला असे "
            f"गृहीत धरले जाते {v}.",
        ),
        f.enforceable_debt,
    )


def in_dishonour_and_notice(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    presented = s.value(f.presented_on, "date of presentation", "धनादेश सादर केल्याचा दिनांक")
    collecting = s.value(f.collecting_bank, "collecting bank", "फिर्यादीची बँक")
    w.add(
        s.pick(
            f"1. The complainant presented the cheque for collection on {presented} through its banker, "
            f"{collecting}.",
            f"1. फिर्यादीने सदर धनादेश दिनांक {presented} रोजी आपल्या बँकेमार्फत, {collecting}, वटविण्यासाठी सादर "
            "केला.",
        ),
        f.presentation,
    )
    returned = s.value(f.returned_on, "date of the return memo", "धनादेश परत आल्याचा दिनांक")
    reason = s.value(f.return_reason, "reason for return", "परत येण्याचे कारण")
    informed = s.value(f.memo_received, "date of receipt of the return memo", "परत ज्ञापन मिळाल्याचा दिनांक")
    w.add(
        s.pick(
            f"2. The cheque was returned unpaid on {returned} with the remark “{reason}”, and the "
            "complainant "
            f"received the cheque return memo on {informed}.",
            f"2. सदर धनादेश दिनांक {returned} रोजी “{reason}” या शेऱ्यासह न वटता परत आला आणि फिर्यादीस धनादेश "
            f"परत ज्ञापन दिनांक {informed} रोजी मिळाले.",
        ),
        f.dishonour,
    )
    notice = s.value(f.notice_date, "date of the statutory notice", "वैधानिक नोटिशीचा दिनांक")
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    w.add(
        s.pick(
            f"3. By its advocate's notice dated {notice} under Section 138(b) of the Negotiable Instruments "
            "Act, "
            f"1881, sent within 30 days of receiving the information of dishonour {v}, the complainant "
            "called "
            f"upon the accused to pay {amount} within 15 days of the receipt of the notice.",
            f"3. अनादराची माहिती मिळाल्यापासून 30 दिवसांच्या आत {v} फिर्यादीने वकिलांमार्फत दिनांक {notice} रोजी "
            f"परक्राम्य संलेख अधिनियम, 1881 च्या कलम 138(b) अन्वये नोटीस पाठवून नोटीस मिळाल्यापासून 15 दिवसांच्या "
            f"आत {amount} इतकी रक्कम अदा करण्याची मागणी केली.",
        ),
        _h(f.notice_date),
        f.demand,
        needs_review=True,
        note=s.pick(
            "Check that the notice was sent within 30 days of the information of dishonour (proviso (b) to "
            "Section 138).",
            "अनादराची माहिती मिळाल्यापासून 30 दिवसांच्या आत नोटीस पाठविली हे तपासा (कलम 138 चे परंतुक (b)).",
        ),
    )
    when = in_date_near(f.notice_sent, r" on |दिनांक")
    sent_on = dmy(when) if when else notice
    w.add(
        s.pick(
            f"4. The notice was sent by {_mode_text(s)} on {sent_on}.",
            f"4. सदर नोटीस दिनांक {sent_on} रोजी {_mode_text(s)} द्वारे पाठविण्यात आली.",
        ),
        f.notice_sent,
    )
    if f.tracking is not None:
        w.add(
            s.pick(
                "5. The delivery of the notice is shown by the postal record in the file.",
                "5. नोटीस पोहोचल्याचे पोस्टाच्या अभिलेखावरून दिसते.",
            ),
            f.tracking,
        )
    else:
        w.add(
            s.pick(
                "5. Proof of delivery of the notice: "
                + _missing("India Post tracking report showing the delivery of the notice")
                + ".",
                "5. नोटीस पोहोचल्याचा पुरावा: " + _missing("नोटीस पोहोचल्याचा इंडिया पोस्ट ट्रॅकिंग अहवाल") + ".",
            ),
            needs_review=True,
            note=s.pick(
                "No postal tracking report or acknowledgment card is in the file; the date of service "
                "decides "
                "the cause of action.",
                "फाइलमध्ये पोस्टाचा ट्रॅकिंग अहवाल किंवा पोचपावती नाही; नोटीस मिळाल्याच्या दिनांकावर फिर्यादीचे "
                "कारण अवलंबून आहे.",
            ),
        )
    if f.reply_date is not None:
        w.add(
            s.pick(
                f"6. The accused sent a reply dated {f.reply_date.text} through his advocate.",
                f"6. आरोपीने आपल्या वकिलांमार्फत दिनांक {f.reply_date.text} रोजी उत्तर पाठविले.",
            ),
            f.reply_date.hit,
        )
    if f.no_payment is not None:
        w.add(
            s.pick(
                "7. No payment has been received from the accused after the return of the cheque.",
                "7. धनादेश परत आल्यानंतर आरोपीकडून कोणतीही रक्कम मिळालेली नाही.",
            ),
            f.no_payment,
        )


def in_cause_of_action(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    service = _served(s)
    if service is None or f.notice_received is None:
        w.add(
            s.pick(
                "1. The date on which the accused received the notice: "
                + _missing("date of service of the notice; the cause of action is computed from it")
                + ".",
                "1. आरोपीस नोटीस मिळाल्याचा दिनांक: "
                + _missing("नोटीस मिळाल्याचा दिनांक; त्यावरून फिर्यादीच्या कारणाची गणना होते")
                + ".",
            ),
            needs_review=True,
        )
        return
    deadline, cause = service + timedelta(days=15), service + timedelta(days=16)
    later = _plus_one_month(cause)
    conservative = later - timedelta(days=1)
    w.add(
        s.pick(
            f"1. The accused received the notice on {f.notice_received.text}.",
            f"1. आरोपीस नोटीस दिनांक {f.notice_received.text} रोजी मिळाली.",
        ),
        f.notice_received.hit,
    )
    w.add(
        s.pick(
            "2. The period of 15 days for payment under proviso (c) to Section 138 expired on "
            f"{dmy(deadline)} "
            f"without payment, and the cause of action arose on {dmy(cause)} (computed from the date of "
            "receipt "
            f"of the notice – {vb}).",
            f"2. कलम 138 च्या परंतुक (c) प्रमाणे रक्कम अदा करण्याची 15 दिवसांची मुदत दिनांक {dmy(deadline)} रोजी "
            f"संपली व रक्कम अदा न झाल्याने फिर्यादीचे कारण दिनांक {dmy(cause)} रोजी उद्भवले (नोटीस मिळाल्याच्या "
            f"दिनांकावरून गणना – {vb}).",
        ),
        f.notice_received.hit,
        f.no_payment,
        needs_review=True,
        note=s.pick(
            "Computed by the demo from the documented date of service; verify.",
            "नोंदलेल्या दिनांकावरून डेमोने केलेली गणना; पडताळा.",
        ),
    )
    w.add(
        s.pick(
            "3. Under Section 142(1)(b) of the Negotiable Instruments Act, 1881 the complaint must be filed "
            "within "
            f"one month of the date on which the cause of action arises {v}. Courts exclude the day on which "
            "the "
            "cause of action arises when computing the month (Saketh India Ltd. v. India Securities Ltd., "
            "1999; "
            f"Econ Antri Ltd. v. Rom Industries Ltd., 2014 – {vb}): the last date is {dmy(conservative)} on "
            "the "
            f"conservative reading and {dmy(later)} when that day is excluded (both {vb}). The complaint "
            "should "
            f"therefore be filed by {dmy(conservative)}.",
            "3. परक्राम्य संलेख अधिनियम, 1881 च्या कलम 142(1)(b) प्रमाणे फिर्यादीचे कारण उद्भवल्यापासून एका "
            f"महिन्याच्या आत फिर्याद दाखल करणे आवश्यक आहे {v}. महिन्याची गणना करताना फिर्यादीचे कारण उद्भवल्याचा "
            "दिवस वगळला जातो (Saketh India Ltd. v. India Securities Ltd., 1999; Econ Antri Ltd. v. Rom "
            "Industries "
            f"Ltd., 2014 – {vb}): काटेकोर गणनेनुसार शेवटचा दिनांक {dmy(conservative)} व तो दिवस वगळल्यास "
            f"{dmy(later)} आहे (दोन्ही {vb}). त्यामुळे फिर्याद {dmy(conservative)} पर्यंत दाखल करावी.",
        ),
        needs_review=True,
        note=s.pick(
            "Both candidate last dates are computed; confirm the limitation with the advocate.",
            "दोन्ही संभाव्य शेवटचे दिनांक गणनेने काढलेले आहेत; मुदतीची वकिलांकडून खात्री करा.",
        ),
    )
    w.add(
        s.pick(
            "4. The present complaint is filed within one month of the date on which the cause of action "
            "arose "
            f"and is within limitation {v}.",
            f"4. प्रस्तुत फिर्याद फिर्यादीचे कारण उद्भवल्यापासून एका महिन्याच्या आत, मुदतीत दाखल केली जात आहे {v}.",
        ),
        needs_review=True,
        note=s.pick(
            "Confirm the filing date against the last date above.",
            "दाखल करण्याचा दिनांक वरील शेवटच्या दिनांकाशी पडताळा.",
        ),
    )


def in_jurisdiction(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    if f.collecting_bank is None:
        w.add(
            s.pick(
                "1. Territorial jurisdiction under Section 142(2)(a) of the Negotiable Instruments Act, 1881 "
                f"{v}: " + _missing("branch of the bank where the complainant maintains its account") + ".",
                f"1. परक्राम्य संलेख अधिनियम, 1881 च्या कलम 142(2)(a) प्रमाणे अधिकारक्षेत्र {v}: "
                + _missing("फिर्यादीचे खाते असलेली बँकेची शाखा")
                + ".",
            ),
            needs_review=True,
        )
        return
    bank = f.collecting_bank.text
    w.add(
        s.pick(
            f"1. The complainant delivered the cheque for collection through its account with {bank}. Under "
            f"Section 142(2)(a) of the Negotiable Instruments Act, 1881, as amended in 2015 {v}, the "
            "complaint lies "
            "before the Court within whose local limits that branch is situated.",
            f"1. फिर्यादीने सदर धनादेश {bank} येथील आपल्या खात्यामार्फत वटविण्यासाठी सादर केला. परक्राम्य संलेख "
            f"अधिनियम, 1881 च्या कलम 142(2)(a) प्रमाणे (2015 ची सुधारणा – {vb}) ज्या न्यायालयाच्या स्थानिक हद्दीत ती "
            "शाखा आहे, त्या न्यायालयास प्रस्तुत फिर्याद चालविण्याचे अधिकारक्षेत्र आहे.",
        ),
        f.collecting_bank.hit,
        f.account,
        needs_review=True,
        note=s.pick(
            "Confirm that the branch lies within the local limits of this Court.",
            "ती शाखा या न्यायालयाच्या स्थानिक हद्दीत असल्याची खात्री करा.",
        ),
    )
    if f.court_place is not None:
        w.add(
            s.pick(
                "2. The statutory notice states that the complaint would be filed before the competent "
                "court at "
                f"{f.court_place.text}.",
                f"2. वैधानिक नोटिशीत फिर्याद {f.court_place.text} येथील सक्षम न्यायालयात दाखल करण्यात येईल असे "
                "नमूद आहे.",
            ),
            f.court_place.hit,
        )


def in_reliefs(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    w.add(
        s.pick(
            "It is therefore most respectfully prayed that this Hon'ble Court may be pleased to:\n"
            "(a) take cognizance of the offence punishable under Section 138 of the Negotiable Instruments "
            "Act, "
            "1881 and issue process against the accused;\n"
            "(b) try and punish the accused under Section 138 of the said Act;\n"
            "(c) direct the accused to pay interim compensation under Section 143A of the said Act (up to "
            "20% of "
            f"the cheque amount of {amount});\n"
            "(d) award compensation to the complainant under Section 357 CrPC / Section 395 BNSS (which of "
            "them "
            f"applies: {vb});\n"
            "(e) pass any other order this Hon'ble Court deems fit in the interest of justice.",
            "सबब, माननीय न्यायालयास नम्र प्रार्थना की:\n"
            "(a) परक्राम्य संलेख अधिनियम, 1881 च्या कलम 138 अन्वये शिक्षापात्र गुन्ह्याची दखल घेऊन आरोपीविरुद्ध "
            "आदेशिका काढावी;\n"
            "(b) आरोपीविरुद्ध कलम 138 अन्वये खटला चालवून त्यास शिक्षा द्यावी;\n"
            f"(c) कलम 143A अन्वये आरोपीस अंतरिम भरपाई देण्याचा आदेश द्यावा (धनादेशाच्या {amount} या रकमेच्या "
            "कमाल 20%);\n"
            "(d) फौजदारी प्रक्रिया संहितेचे कलम 357 / भारतीय नागरिक सुरक्षा संहितेचे कलम 395 अन्वये फिर्यादीस "
            f"भरपाई मंजूर करावी (कोणती संहिता लागू – {vb});\n"
            "(e) न्यायहितास्तव योग्य वाटेल असा अन्य आदेश द्यावा.",
        ),
        f.cheque,
        needs_review=True,
        note=s.pick(
            "Under the proviso to Section 223(1) BNSS no cognizance is to be taken without giving the "
            "accused an "
            "opportunity of being heard; High Courts differ on whether this applies to s.138 complaints "
            f"{v}.",
            "भारतीय नागरिक सुरक्षा संहितेच्या कलम 223(1) च्या परंतुकानुसार आरोपीस सुनावणीची संधी दिल्याशिवाय दखल "
            "घेऊ नये; हे कलम 138 च्या फिर्यादींना लागू होते की नाही याबाबत उच्च न्यायालयांचे मत भिन्न आहे "
            f"{v}.",
        ),
    )


def in_list_of_documents(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    documents = {d.kind: d for d in f.documents}
    hits: list[Hit | None] = []

    def present(kind: str, missing_en: str, missing_mr: str, suffix_en: str = "", suffix_mr: str = "") -> str:
        document = documents.get(kind)
        if document is None:
            fallback = _IN_DOC_LABELS[kind]["mr" if s.language == "mr" else "en"][1]
            return f"{_capital(fallback)}: {s.missing(missing_en, missing_mr)}"
        hits.append(document.hit)
        return _capital(in_document_label(document, s.language)) + s.pick(suffix_en, suffix_mr)

    no = s.value(f.cheque_no, "cheque number", "धनादेश क्रमांक")
    on = s.value(f.cheque_date, "date of the cheque", "धनादेशाचा दिनांक")
    invoices = ", ".join(invoice.no for invoice in f.invoices) or s.missing("invoice numbers", "बीजक क्रमांक")
    lines = [
        s.pick("LIST OF DOCUMENTS", "कागदपत्रांची यादी"),
        s.pick(
            "1. Authorisation of the complainant's representative: "
            + _missing("board resolution or power of attorney"),
            "1. फिर्यादीच्या अधिकृत प्रतिनिधीचा अधिकार: " + _missing("संचालक मंडळाचा ठराव किंवा मुखत्यारपत्र"),
        ),
        s.pick(
            f"2. Original Cheque No. {no} dated {on}: " + _missing("the original cheque"),
            f"2. मूळ धनादेश क्रमांक {no}, दिनांक {on}: " + _missing("मूळ धनादेश"),
        ),
        "3. "
        + present(
            "memo",
            "the bank's cheque return memo",
            "बँकेचे धनादेश परत ज्ञापन",
            " (scanned copy; the original is needed)",
            " (स्कॅन प्रत; मूळ आवश्यक)",
        ),
        "4. " + present("notice", "copy of the statutory notice", "वैधानिक नोटिशीची प्रत", " (copy)", " (प्रत)"),
        s.pick(
            "5. Postal receipts and proof of delivery of the notice: "
            + _missing("postal receipts and the proof of delivery"),
            "5. नोटीस पाठविल्याच्या पावत्या व पोहोचल्याचा पुरावा: " + _missing("पोस्टाच्या पावत्या व पोहोच पुरावा"),
        ),
        "6. " + present("reply", "reply of the accused, if any", "आरोपीचे उत्तर (असल्यास)"),
        "7. " + present("receipt", "acknowledgment of delivery of the goods", "माल मिळाल्याची पोचपावती"),
        "8. " + present("statement", "statement of account", "खाते उतारा"),
        s.pick(
            f"9. Invoices {invoices}: " + _missing("copies of the invoices"),
            f"9. बीजके {invoices}: " + _missing("बीजकांच्या प्रती"),
        ),
        s.pick(
            "10. Affidavit of evidence of the complainant (Section 145 of the Negotiable Instruments Act "
            f"– {vb}): "
            "to be filed",
            f"10. फिर्यादीचे पुराव्याचे शपथपत्र (परक्राम्य संलेख अधिनियमाचे कलम 145 – {vb}): दाखल करावयाचे",
        ),
        s.pick(
            "11. Certificate under Section 63 of the Bharatiya Sakshya Adhiniyam, 2023 for the electronic "
            "records "
            f"(e-mail, ledger print-out) {v}: to be filed",
            "11. इलेक्ट्रॉनिक अभिलेखांसाठी (ई-मेल, खाते उताऱ्याची प्रत) भारतीय साक्ष्य अधिनियम, 2023 च्या कलम 63 "
            f"अन्वये प्रमाणपत्र {v}: दाखल करावयाचे",
        ),
    ]
    w.add("\n".join(lines), *hits)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


IN_COMPOSERS: dict[tuple[str, str], InComposer] = {
    ("cheque_complaint", "synopsis"): in_synopsis,
    ("cheque_complaint", "parties"): in_parties,
    ("cheque_complaint", "debt_and_cheque"): in_debt_and_cheque,
    ("cheque_complaint", "dishonour_and_notice"): in_dishonour_and_notice,
    ("cheque_complaint", "cause_of_action_limitation"): in_cause_of_action,
    ("cheque_complaint", "jurisdiction"): in_jurisdiction,
    ("cheque_complaint", "reliefs"): in_reliefs,
    ("cheque_complaint", "list_of_documents"): in_list_of_documents,
}
"""Composers of the s.138 complaint (T4 English, T5 Marathi), keyed by (objective, section key)."""
IN_COMPOSER_LANGUAGES = frozenset({"en", "mr"})
"""Languages the dedicated composers write; any other language gets the generic composer."""

# Texts of the generic composer and of revise mode, per draft language (Hindi and Marathi machine-written).
_IN_QUOTE_LEAD: dict[str, str] = {
    "en": "According to {source}: “{quote}”",
    "hi": "{source} के अनुसार: “{quote}”",
    "mr": "{source} नुसार: “{quote}”",
}
_IN_NOTHING_FOUND: dict[str, str] = {
    "en": "data for the section “{title}” not found in the documents",
    "hi": "“{title}” खंड के लिए आवश्यक जानकारी दस्तावेज़ों में नहीं मिली",
    "mr": "“{title}” विभागासाठी आवश्यक माहिती कागदपत्रांत सापडली नाही",
}
_IN_REVISION_LEAD: dict[str, str] = {
    "en": "Further, {source} records: “{quote}”",
    "hi": "इसके अतिरिक्त, {source} में दर्ज है: “{quote}”",
    "mr": "याशिवाय, {source} मध्ये नमूद आहे: “{quote}”",
}
_IN_REVISION_NOTE: dict[str, str] = {
    "en": "Added in line with the advocate's feedback – to be checked.",
    "hi": "अधिवक्ता की टिप्पणी के अनुसार जोड़ा गया – जाँच आवश्यक।",
    "mr": "वकिलांच्या सूचनेनुसार जोडले – तपासणी आवश्यक.",
}
_IN_REVISION_NOTHING: dict[str, str] = {
    "en": "the data needed for the addition requested in the feedback (“{excerpt}”) is not in the documents",
    "hi": "टिप्पणी (“{excerpt}”) में माँगी गई जानकारी दस्तावेज़ों में नहीं मिली",
    "mr": "सूचनेत (“{excerpt}”) मागितलेली माहिती कागदपत्रांत सापडली नाही",
}


def _in_text_language(language: str) -> str:
    return language if language in ("en", "hi", "mr") else "en"


def in_page_label(label: str, language: str) -> str:
    """A stored page label as a draft in ``language`` writes it: the page label is stored in the document's
    language, so an English document's ``Page 1`` is ``पृष्ठ 1`` in a Hindi draft, as in the sources list of the
    Word export. DOCX block labels (``¶ 1–30``) stay as stored."""
    page_no = parse_page_label(label)
    return page_label(language, page_no) if page_no is not None else label


def in_source_name(s: InSection, passage: Passage) -> str:
    """How a paragraph names its source: the document's kind and date and the page label in the draft
    language, never a file name when the kind is known (``the reply of the accused dated 22.09.2026
    (¶ 1–12)``)."""
    language = _in_text_language(s.language)
    document = next(
        (d for d in s.facts.documents if d.hit.unit.passage.document_ref == passage.document_ref), None
    )
    label = in_document_label(document, language) if document is not None else passage.filename
    if language == "en" and document is not None and document.kind != "other":
        label = f"the {label}"
    return f"{label} ({in_page_label(passage.page_label, language)})"


def _earlier_text(ctx: DemoContext) -> str:
    """The paragraphs of the sections written before this one (``extras["previous_sections"]``), collapsed and
    case-folded, for spotting a quote an earlier section already gave."""
    texts: list[str] = []
    for section in ctx.extras.get("previous_sections") or []:
        if isinstance(section, Mapping):
            texts.extend(collapse(str(text)).casefold() for text in section.get("paragraphs") or [])
    return "\n".join(texts)


def generic_in(s: InSection, w: Writer) -> None:
    """Any India-profile section without a dedicated composer: the most relevant passages, quoted verbatim
    with a lead-in in the draft language, or a marker when the documents have nothing for the section.

    A passage an earlier section of the draft already quotes is left out, so the sections do not repeat the
    same quotes; only when every relevant passage was quoted before does the section quote the best one again.
    """
    language = _in_text_language(s.language)
    terms = in_terms(s.title) | in_terms(s.instructions)
    hits = relevant_in(s.corpus, terms, set(), limit=12)
    earlier = _earlier_text(s.ctx)
    fresh = [hit for hit in hits if collapse(hit.quote()).casefold() not in earlier] if earlier else hits
    for hit in fresh[:3] if fresh else hits[:1]:
        w.add(
            _IN_QUOTE_LEAD[language].format(source=in_source_name(s, hit.unit.passage), quote=hit.quote()),
            hit,
        )
    if not w.paragraphs:
        w.add(missing_marker(language, _IN_NOTHING_FOUND[language].format(title=s.title)))


def revise_in(s: InSection, w: Writer) -> None:
    """Revise mode for India-profile drafts: the current paragraphs are kept and the feedback is applied as
    a flagged paragraph quoting the passage it points at (its keywords, and a date it names), in the draft
    language; a marker when the documents have nothing to offer."""
    language = _in_text_language(s.language)
    cited = _keep_current_paragraphs(s.ctx, w)
    feedback = collapse(str(s.ctx.extras.get("feedback") or ""))
    hits = relevant_in(s.corpus, in_terms(feedback), in_dates_of(feedback), exclude=cited, limit=1)
    if hits:
        hit = hits[0]
        w.add(
            _IN_REVISION_LEAD[language].format(source=in_source_name(s, hit.unit.passage), quote=hit.quote()),
            hit,
            needs_review=True,
            note=_IN_REVISION_NOTE[language],
        )
    else:
        excerpt = feedback if len(feedback) <= 80 else feedback[:77].rstrip() + "…"
        w.add(missing_marker(language, _IN_REVISION_NOTHING[language].format(excerpt=excerpt)))


def draft_section_in(
    ctx: DemoContext, section_info: Mapping[str, Any], template_info: Mapping[str, Any]
) -> DraftSectionOutput:
    """India-profile drafting: the dedicated composers for the s.138 complaint in English and Marathi, the
    generic composer otherwise, revise mode; everything written in the draft's output language."""
    language = str(ctx.extras.get("output_language") or template_info.get("language") or "en")
    key = str(section_info.get("key") or "")
    corpus = Corpus(ctx.passages, profile=INDIA_PROFILE)
    section = InSection(
        key=key,
        title=str(section_info.get("title") or key or "Section"),
        instructions=str(section_info.get("instructions") or ""),
        objective=str(template_info.get("objective")) if template_info.get("objective") else None,
        language=language,
        ctx=ctx,
        corpus=corpus,
        facts=InFacts(corpus, ctx.case),
    )
    writer = Writer(language=_in_text_language(language))
    if ctx.extras.get("mode") == "revise":
        revise_in(section, writer)
    else:
        composer = (
            IN_COMPOSERS.get((section.objective or "", key)) if language in IN_COMPOSER_LANGUAGES else None
        )
        (composer or generic_in)(section, writer)
    if not writer.paragraphs:
        text_language = _in_text_language(language)
        writer.add(
            missing_marker(text_language, _IN_NOTHING_FOUND[text_language].format(title=section.title))
        )
    return writer.output()


# =========================================================================== entry point
@register_structured(DraftSectionOutput)
def draft_section(ctx: DemoContext, instruction: str) -> DraftSectionOutput:
    """Demo output for one template section (generation or revision)."""
    raw_section = ctx.extras.get("section")
    raw_template = ctx.extras.get("template")
    section_info: Mapping[str, Any] = raw_section if isinstance(raw_section, Mapping) else {}
    template_info: Mapping[str, Any] = raw_template if isinstance(raw_template, Mapping) else {}
    if legal_profile(ctx) == INDIA_PROFILE:
        return draft_section_in(ctx, section_info, template_info)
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


__all__ = [
    "COMPOSERS",
    "IN_COMPOSERS",
    "Corpus",
    "Facts",
    "InFacts",
    "article",
    "draft_section",
    "draft_section_in",
    "split_sentences",
    "split_sentences_in",
]
