"""Facts of Indian cheque-dishonour documents (:class:`InFacts`) in English, Hindi and Marathi.

Read with ASCII or Devanagari digits and the danda-aware sentence split; dates are written as
``dd.mm.yyyy`` and amounts as ``₹ 4,50,000/-``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from typing import Any

from verdictum.ai.demo.drafting.corpus import (
    MAX_QUOTE,
    Corpus,
    Hit,
    Pattern,
    Unit,
    Value,
    _compile,
    collapse,
    is_heading,
)
from verdictum.ai.demo.text import DEVA_DIGITS, term_keys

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
    """Keyword keys of ``text`` (``demo.text.term_keys``) without the words that only say what to write and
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
