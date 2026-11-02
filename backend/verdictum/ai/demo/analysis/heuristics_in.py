"""Generic heuristics for India-profile firms (``extras["legal_profile"] == "in"``).

English prose whatever the case language (design D15); ``dd.mm.yyyy``, English, Hindi and Marathi dates
with ASCII or Devanagari digits, rupee amounts with lakh grouping, Indian party roles, and issue outlines
whose legal bases all carry "(to be verified)".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from datetime import date

from verdictum.ai.demo.analysis.common import (
    _MAX_AMOUNTS,
    _MAX_CLAIMS,
    _MAX_EVIDENCE_ITEMS,
    _MAX_PARTIES,
    _MAX_TIMELINE,
    DocumentPassages,
    SentenceRef,
    _in_fold,
    _IssueTemplate,
    _matches_name,
    _sentence_containing,
    _sentences_with,
    group_by_document,
    iter_sentences,
)
from verdictum.ai.demo.analysis.guidance import NOTE_TEXTS, _common_notes, rank_by_guidance
from verdictum.ai.demo.text import DEVA_DIGITS, INDIA_PROFILE, shorten
from verdictum.ai.provider import DemoContext, Passage
from verdictum.ai.schemas.analysis import (
    Amount,
    Claim,
    DatePrecision,
    DocumentOverview,
    EvidenceItem,
    EvidenceOutput,
    FactsOutput,
    Issue,
    IssuesOutput,
    MissingEvidence,
    Party,
    Point,
    TimelineEvent,
)
from verdictum.ai.verification import normalize_for_match
from verdictum.languages import MONTH_NAMES

# =========================================================================== generic heuristics (India)
# India-profile documents in English, Hindi and Marathi. The prose is English (design D15) whatever the case
# language; dates and amounts are read in the forms Indian documents use, with ASCII or Devanagari digits.
_DIGIT = "[0-9०-९]"
_NOT_DIGIT_BEFORE = "(?<![0-9०-९.])"
_YEAR = f"(?P<y>(?:19|20|१९|२०){_DIGIT}{{2}})(?![0-9०-९])"
_IN_DATE_NUMERIC_RE = re.compile(
    rf"{_NOT_DIGIT_BEFORE}(?P<d>{_DIGIT}{{1,2}})[./-](?P<m>{_DIGIT}{{1,2}})[./-]{_YEAR}"
)
_EN_MONTHS: dict[str, int] = {
    **{name.casefold(): number for number, name in enumerate(MONTH_NAMES["en"], start=1)},
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
    "nov": 11, "dec": 12,
}  # fmt: skip
_EN_MONTH_ALT = "|".join(sorted(_EN_MONTHS, key=len, reverse=True))
_IN_DATE_EN_DMY_RE = re.compile(
    rf"(?<![\w.])(?P<d>[0-3]?\d)(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_EN_MONTH_ALT})\.?,?\s+{_YEAR}",
    re.IGNORECASE,
)
_IN_DATE_EN_MDY_RE = re.compile(
    rf"(?<![\w.])(?P<m>{_EN_MONTH_ALT})\.?\s+(?P<d>[0-3]?\d)(?:st|nd|rd|th)?,\s+{_YEAR}", re.IGNORECASE
)
_IN_DATE_EN_MONTH_RE = re.compile(rf"(?<![\w.])(?P<m>{_EN_MONTH_ALT})\.?,?\s+{_YEAR}", re.IGNORECASE)
_DEVA_MONTHS: dict[str, int] = {
    **{name: number for number, name in enumerate(MONTH_NAMES["hi"], start=1)},
    **{name: number for number, name in enumerate(MONTH_NAMES["mr"], start=1)},
    "फरवरी": 2, "सितम्बर": 9, "अक्तूबर": 10, "नवम्बर": 11, "दिसम्बर": 12, "आगस्ट": 8,
}  # fmt: skip
_DEVA_WORD_CHARS = "ऀ-ॣ०-ॿ"
_IN_DATE_DEVA_RE = re.compile(
    rf"(?<![{_DEVA_WORD_CHARS}\w])(?:(?P<d>{_DIGIT}{{1,2}})\s+)?"
    rf"(?P<m>{'|'.join(sorted(_DEVA_MONTHS, key=len, reverse=True))})(?![{_DEVA_WORD_CHARS}])\s*,?\s*{_YEAR}"
)
_IN_NUMBER = r"[0-9०-९]+(?:,[0-9०-९]{2,3})*(?:\.[0-9०-९]{1,2})?"
_IN_AMOUNT_PREFIX_RE = re.compile(
    rf"(?P<cur>₹|(?<![\w{_DEVA_WORD_CHARS}])(?:Rs\.?|INR|रु\.|रू\.))\s?(?P<num>{_IN_NUMBER})(?:/-)?",
    re.IGNORECASE,
)
_IN_AMOUNT_SUFFIX_RE = re.compile(
    rf"(?<![0-9०-९,.])(?P<num>{_IN_NUMBER})(?:/-)?\s?(?P<cur>रुपये|रुपए|रुपया|rupees)", re.IGNORECASE
)
# The currency word before the number ("रक्कम रुपये ४,५०,०००/-", "Rupees 1,25,000/-"), the usual drafting form.
# Tried after the suffix pattern, so in "५०,००० रुपये २० जुलै" the word stays with the amount before it.
_IN_AMOUNT_WORD_PREFIX_RE = re.compile(
    rf"(?<![\w{_DEVA_WORD_CHARS}])(?P<cur>रुपये|रुपए|रुपया|rupees)\s?(?P<num>{_IN_NUMBER})(?:/-)?", re.IGNORECASE
)
_IN_COMPANY_RE = re.compile(
    r"(?:[A-Z][\w&'’.-]*\s+){0,5}?[A-Z][\w&'’-]*\s+(?:Pvt\.\s+Ltd\.|Private\s+Limited|Ltd\.|Limited|LLP)"
)
_IN_PERSON_RE = re.compile(
    r"(?<![\w.])(?:Mr|Ms|Mrs|Shri|Smt)\.?\s+(?P<name>[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})"
)
_IN_LEADING_WORDS_RE = re.compile(r"^(?:(?:For|To|By|With|Of|The|And|From|M/s\.?|Messrs\.?)\s+)+")
_IN_ROLE_WORDS: tuple[str, ...] = (
    "complainant", "accused", "plaintiff", "defendant", "petitioner", "respondent", "applicant",
    "opposite party", "payee", "drawer", "drawee", "holder", "supplier", "customer", "proprietor",
    "director", "landlord", "tenant", "employer", "employee", "site supervisor", "supervisor",
    "accounts manager", "banker",
)  # fmt: skip
_IN_ROLE_RE = re.compile(r"\b(" + "|".join(_IN_ROLE_WORDS) + r")\b", re.IGNORECASE)
_IN_PARTY_MARKER_RE = re.compile(
    r"\b(?:complainant|accused|plaintiff|defendant|petitioner|respondent|applicant|payee|drawer|"
    r"our client|your client|my client)\b|\b(?:Pvt\. Ltd|Ltd|LLP)\.|अशील|अशिल|मुवक्किल|आरोपी|फिर्यादी|"
    r"परिवादी|वादी|प्रतिवादी",
    re.IGNORECASE,
)
_IN_CLAIM_RE = re.compile(
    r"call upon|demand|liable|liabilit|den(?:y|ies|ied)|disput|claim|\bowe|payable|refund|compensation|"
    r"damages|withdraw|reject|मागणी|नाकार|मान्य नाही|मांग|दावा|इनकार|अस्वीकार|जबाबदार|देणे लागत",
    re.IGNORECASE,
)
_IN_AMOUNT_KINDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("cheque", "चेक", "धनादेश"), "Cheque amount"),
    (("balance",), "Balance due"),
    (("cash", "रोख", "नकद"), "Cash amount"),
    (("invoice", "बिल"), "Invoice amount"),
    (("total", "कुल", "एकूण"), "Total amount"),
    (("interest", "ब्याज", "व्याज"), "Interest"),
    (("compensation", "मुआवज", "भरपाई"), "Compensation"),
    (("fee",), "Fee"),
    (("salary", "wages", "वेतन", "पगार"), "Salary"),
    (("loan", "ऋण", "कर्ज"), "Loan amount"),
    (("debit", "credit"), "Account entry"),
)
_IN_DOC_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("legal notice", "legal_notice", "notice under section", "कानूनी नोटिस", "कायदेशीर नोटीस"),
        "legal notice",
    ),
    (("reply", "उत्तर", "जवाब"), "reply"),
    (("return memo", "return_memo", "परत ज्ञापन"), "cheque return memo"),
    (("statement of account", "statement_of_account", "ledger", "खाते उतारा"), "statement of account"),
    (("receipt", "पावती", "रसीद"), "receipt"),
    (("invoice", "बिल"), "invoice"),
    (("complaint", "फिर्याद", "परिवाद", "शिकायत"), "complaint"),
    (("plaint", "वादपत्र"), "plaint"),
    (("written statement", "लिखित कथन", "लेखी कैफियत"), "written statement"),
    (("affidavit", "शपथपत्र", "प्रतिज्ञापत्र"), "affidavit"),
    (("bail", "जमानत", "जामीन"), "bail application"),
    (("agreement", "contract", "करार", "अनुबंध"), "agreement"),
    (("judgment", "judgement", "order", "निर्णय", "आदेश", "निकाल"), "court order or judgment"),
    (("e-mail", "from:", "subject:"), "correspondence"),
)
_IN_UNKNOWN = "not determined (to be verified)"


def _parse_in_date(match: re.Match[str], months: dict[str, int] | None) -> tuple[str, DatePrecision] | None:
    month_text = match.group("m")
    if months is _EN_MONTHS and month_text == "may":
        return None  # the modal verb, not the month
    try:
        year = int(match.group("y"))
        month = months[month_text.casefold().rstrip(".")] if months is not None else int(month_text)
        day_text = match.group("d")
        if day_text:
            return date(year, month, int(day_text)).isoformat(), "day"
        date(year, month, 1)
    except (KeyError, ValueError):
        return None
    return f"{year:04d}-{month:02d}", "month"


def _in_dates_in(text: str, offset: int) -> list[tuple[str, DatePrecision, int, int]]:
    """``(iso date, precision, start, end)`` of the dates in ``text`` (offsets shifted by ``offset``)."""
    found: list[tuple[str, DatePrecision, int, int]] = []
    taken: list[tuple[int, int]] = []
    patterns: tuple[tuple[re.Pattern[str], dict[str, int] | None], ...] = (
        (_IN_DATE_NUMERIC_RE, None),
        (_IN_DATE_EN_DMY_RE, _EN_MONTHS),
        (_IN_DATE_EN_MDY_RE, _EN_MONTHS),
        (_IN_DATE_DEVA_RE, _DEVA_MONTHS),
        (_IN_DATE_EN_MONTH_RE, _EN_MONTHS),
    )
    for regex, months in patterns:
        for match in regex.finditer(text):
            if any(match.start() < end and start < match.end() for start, end in taken):
                continue
            parsed = _parse_in_date(match, months)
            if parsed is None:
                continue
            taken.append((match.start(), match.end()))
            found.append((parsed[0], parsed[1], offset + match.start(), offset + match.end()))
    return sorted(found, key=lambda item: item[2])


def _in_amounts_in(text: str, offset: int) -> list[tuple[str, int, int]]:
    """``(amount with ASCII digits, start, end)`` of the rupee amounts in ``text`` (a currency sign or word
    is required: a bare number in a table is not taken for an amount)."""
    found: list[tuple[str, int, int]] = []
    for regex in (_IN_AMOUNT_PREFIX_RE, _IN_AMOUNT_SUFFIX_RE, _IN_AMOUNT_WORD_PREFIX_RE):
        for match in regex.finditer(text):
            if any(match.start() < end - offset and start - offset < match.end() for _, start, end in found):
                continue
            number = match.group("num").translate(DEVA_DIGITS).rstrip(".,")
            if not any(ch.isdigit() for ch in number):
                continue
            found.append((number, offset + match.start(), offset + match.end()))
    return sorted(found, key=lambda item: item[1])


def _in_amount_description(sentence: SentenceRef) -> str:
    lowered = _in_fold(sentence.text)
    kind = next(
        (label for needles, label in _IN_AMOUNT_KINDS if any(n in lowered for n in needles)), "Amount"
    )
    passage = sentence.passage
    return (
        f"{kind} in document {passage.document_ref} ({passage.page_label}); its nature must be checked in "
        "the context."
    )


def _in_role_near(text: str, start: int, end: int) -> str | None:
    after = _IN_ROLE_RE.search(text, end, min(len(text), end + 60))
    if after:
        return after.group(1).casefold()
    before = list(_IN_ROLE_RE.finditer(text, max(0, start - 40), start))
    return before[-1].group(1).casefold() if before else None


def _in_party_names(text: str) -> Iterator[tuple[str, int, int]]:
    """Companies (``… Pvt. Ltd.``, ``Ltd.``, ``LLP``) and persons with a title (``Mr.``, ``Shri`` …)."""
    for match in _IN_COMPANY_RE.finditer(text):
        yield _IN_LEADING_WORDS_RE.sub("", " ".join(match.group(0).split())), match.start(), match.end()
    for match in _IN_PERSON_RE.finditer(text):
        yield match.group("name"), match.start(), match.end()


def _generic_parties_in(ctx: DemoContext) -> list[Party]:
    client = str(ctx.case.get("client_name") or "").strip()
    opposing = str(ctx.case.get("opposing_party") or "").strip()
    parties: dict[str, Party] = {}
    for passage in ctx.passages:
        for name, start, end in _in_party_names(passage.text):
            key = normalize_for_match(name)
            if len(key) < 4 or any(key == known or key in known or known in key for known in parties):
                continue
            notes: list[str] = []
            if client and _matches_name(name, client):
                role = "client of the firm"
                notes.append("The firm's client according to the case record.")
            elif opposing and _matches_name(name, opposing):
                role = "opposing party"
                notes.append("The opposing party according to the case record.")
            else:
                role = _in_role_near(passage.text, start, end) or "party (role not determined)"
            notes.append("Name and role were picked out by keywords; to be verified.")
            sentence = _sentence_containing(passage, start, profile=INDIA_PROFILE)
            parties[key] = Party(
                name=name, role=role, details=" ".join(notes), sources=[sentence.quote((start, end))]
            )
            if len(parties) >= _MAX_PARTIES:
                break
        if len(parties) >= _MAX_PARTIES:
            break
    result = list(parties.values())
    for name, label in ((client, "client of the firm"), (opposing, "opposing party")):
        if name and not any(_matches_name(party.name, name) for party in result):
            result.append(
                Party(
                    name=name,
                    role=label,
                    details="Named in the case record; not found in the processed passages.",
                    sources=[],
                )
            )
    return result


def _generic_timeline_in(ctx: DemoContext) -> list[TimelineEvent]:
    events: list[tuple[str, int, TimelineEvent]] = []
    seen: set[tuple[str, str]] = set()
    for order, sentence in enumerate(iter_sentences(ctx.passages, profile=INDIA_PROFILE)):
        for iso, precision, start, end in _in_dates_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (iso, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            passage = sentence.passage
            description = f"{passage.document_ref} ({passage.page_label}): {shorten(sentence.text, 240)}"
            events.append(
                (
                    iso,
                    order,
                    TimelineEvent(
                        date=iso, date_precision=precision, description=description, sources=[source]
                    ),
                )
            )
    events.sort(key=lambda item: (item[0], item[1]))
    return [event for _, _, event in events[:_MAX_TIMELINE]]


def _generic_amounts_in(ctx: DemoContext) -> list[Amount]:
    amounts: list[Amount] = []
    seen: set[tuple[str, str]] = set()
    for sentence in iter_sentences(ctx.passages, profile=INDIA_PROFILE):
        for number, start, end in _in_amounts_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (number, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            amounts.append(
                Amount(
                    amount=number,
                    currency="INR",
                    description=_in_amount_description(sentence),
                    sources=[source],
                )
            )
            if len(amounts) >= _MAX_AMOUNTS:
                return amounts
    return amounts


def _claim_sentences_in(passages: Iterable[Passage]) -> Iterator[SentenceRef]:
    for sentence in iter_sentences(passages, profile=INDIA_PROFILE):
        text = sentence.text
        if _IN_CLAIM_RE.search(text) and (_IN_PARTY_MARKER_RE.search(text) or _in_amounts_in(text, 0)):
            yield sentence


def _claimant_in(sentence: SentenceRef, parties: Sequence[Party]) -> str:
    """The client or the opposing party named in the sentence, else a role word, else "not determined"."""
    for party in parties:
        if (
            party.role in ("client of the firm", "opposing party")
            and party.name
            and party.name in sentence.text
        ):
            return party.name
    role = _IN_ROLE_RE.search(sentence.text)
    return role.group(1) if role else _IN_UNKNOWN


def _generic_claims_in(ctx: DemoContext, parties: Sequence[Party]) -> list[Claim]:
    claims: list[Claim] = []
    seen: set[str] = set()
    for sentence in _claim_sentences_in(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        claims.append(
            Claim(
                description=f"Passage indicating a claim or position: “{shorten(sentence.text, 220)}” – a "
                "party's assertion, not an established fact; it needs the advocate's assessment.",
                claimant=_claimant_in(sentence, parties),
                sources=[source],
            )
        )
        if len(claims) >= _MAX_CLAIMS:
            break
    return claims


def _doc_type_in(document: DocumentPassages) -> str:
    haystack = _in_fold(document.filename + " " + " ".join(p.text[:400] for p in document.passages[:2]))
    for needles, label in _IN_DOC_TYPES:
        if any(needle in haystack for needle in needles):
            return label
    return "other document"


def _generic_overview_in(document: DocumentPassages) -> DocumentOverview:
    first = document.passages[0].text if document.passages else ""
    count = len(document.passages)
    return DocumentOverview(
        document_ref=document.ref,
        doc_type=_doc_type_in(document),
        summary=(
            f"{document.filename}: {count} {'passage was' if count == 1 else 'passages were'} analysed. "
            f"Beginning of the document: “{shorten(first, 160)}” (automatic excerpt, not a summary of its "
            "content)."
        ),
    )


def generic_facts_in(ctx: DemoContext) -> FactsOutput:
    """India profile: dates, rupee amounts, parties and claim passages, with English prose."""
    documents = group_by_document(ctx.passages)
    parties = _generic_parties_in(ctx)
    timeline = _generic_timeline_in(ctx)
    amounts = _generic_amounts_in(ctx)
    claims = _generic_claims_in(ctx, parties)
    title = str(ctx.case.get("title") or "").strip() or "the case"
    summary = (
        "Demo mode – a rule-based extract, not a statement of facts prepared by a language model. From "
        f"{len(documents)} document(s) of “{shorten(title, 120)}”, {len(ctx.passages)} passage(s) were "
        f"processed. The system picked out {len(timeline)} event(s) with a date, {len(amounts)} amount(s), "
        f"{len(parties)} party/parties and {len(claims)} passage(s) indicating a claim or position; every "
        "one has a verifiable source. The demo generator does not assess the legal significance of the "
        "events or how they relate, so the statement of facts must be prepared by the advocate."
    )
    open_questions = [
        "The legal relationship between the parties and the points in dispute cannot be determined "
        "automatically from the extracted passages – the advocate must review them."
    ]
    if not ctx.passages:
        open_questions.append("The case has no processed document, so no statement of facts can be prepared.")
    if ctx.passages and not timeline:
        open_questions.append("The documents contain no recognisable date; the order of events is unknown.")
    if ctx.passages and not amounts:
        open_questions.append("The documents contain no recognisable amount in rupees.")
    if ctx.passages and not [p for p in parties if p.sources]:
        open_questions.append("The parties cannot be identified automatically from the documents.")
    texts = NOTE_TEXTS["en"]
    open_questions.extend(_common_notes(ctx, texts, guidance_note=texts.guidance))
    return FactsOutput(
        case_summary=summary,
        parties=parties,
        timeline=timeline,
        amounts=amounts,
        claims=claims,
        documents=[_generic_overview_in(document) for document in documents],
        open_questions=open_questions,
    )


# Issue outlines keyed by words in the documents (English, and folded Hindi/Marathi). Every legal basis is a
# starting point only and carries "(to be verified)" (an Indian advocate must confirm it).
_IN_ISSUE_TEMPLATES: tuple[_IssueTemplate, ...] = (
    _IssueTemplate(
        ("cheque", "चेक", "धनादेश", "dishonour", "funds insufficient"),
        "Dishonour of a cheque",
        "The documents refer to a cheque and its dishonour. Whether the cheque was issued for a legally "
        "enforceable debt and whether the statutory conditions of a complaint are met must be examined.",
        (
            "Negotiable Instruments Act, 1881 s.138 (to be verified)",
            "Negotiable Instruments Act, 1881 s.139 presumption (to be verified)",
        ),
        (
            "The original cheque and the bank's return memo.",
            "Proof that the cheque was issued for a debt or liability (invoices, ledger, acknowledgments).",
        ),
    ),
    _IssueTemplate(
        ("notice", "नोटिस", "नोटीस", "नोटिशी"),
        "Statutory notice, its service and limitation",
        "The documents refer to a notice. When it was sent and served, and which time limits run from that "
        "date, must be examined.",
        (
            "Negotiable Instruments Act, 1881 s.138 provisos (b) and (c) (to be verified)",
            "Negotiable Instruments Act, 1881 s.142(1)(b) (to be verified)",
        ),
        ("Postal receipts and the tracking report or acknowledgment card of the notice.",),
    ),
    _IssueTemplate(
        ("invoice", "बिल", "balance due", "outstanding", "recovery", "भुगतान", "देणे", "बकाया"),
        "Recovery of the amount due",
        "The documents refer to invoices, payments or a balance due. Whether the amount is due, from when, "
        "and in which amount it can be recovered must be examined.",
        (
            "Indian Contract Act, 1872 s.73 (to be verified)",
            "CPC Order XXXVII summary suit (to be verified)",
            "Limitation Act, 1963 (to be verified)",
        ),
        ("Invoices, delivery receipts and the statement of account.",),
    ),
    _IssueTemplate(
        ("security", "सुरक्षा"),
        "Cheque given as security",
        "The documents say that a cheque was given as security. Whether a liability existed on the date of "
        "presentation must be examined.",
        ("Negotiable Instruments Act, 1881 s.139 presumption (to be verified)",),
        ("Documents showing when the liability arose and when the cheque was handed over.",),
    ),
    _IssueTemplate(
        ("cash", "रोख", "नकद", "part payment", "part-payment"),
        "Alleged payment",
        "The documents mention a payment, possibly in cash. Whether it was made, and how it affects the "
        "amount due and the amount demanded, must be examined.",
        ("Negotiable Instruments Act, 1881 s.56 endorsement of part payment (to be verified)",),
        ("The payee's cash book and bank statements; any receipt for the alleged payment.",),
    ),
    _IssueTemplate(
        ("quality", "defect", "inferior", "निकृष्ट", "खराबी", "दर्जा", "गुणवत्ता"),
        "Quality of the goods or services",
        "The documents refer to the quality of goods or services. Whether the goods were accepted and "
        "whether a complaint was made in time must be examined.",
        ("Sale of Goods Act, 1930 ss.41-42 acceptance (to be verified)",),
        ("Delivery receipts, inspection records and any written complaint about quality.",),
    ),
    _IssueTemplate(
        ("consumer", "ग्राहक", "उपभोक्ता", "deficiency in service"),
        "Consumer dispute",
        "The documents refer to a consumer relationship. The forum, the pecuniary jurisdiction and the "
        "remedies must be examined.",
        ("Consumer Protection Act, 2019 (to be verified)",),
        ("Proof of purchase, the complaint to the seller and its response.",),
    ),
    _IssueTemplate(
        ("bail", "जमानत", "जामीन", "arrest", "custody"),
        "Bail",
        "The documents refer to an arrest or bail. The applicable provisions and conditions must be "
        "examined.",
        ("Bharatiya Nagarik Suraksha Sanhita, 2023 s.480 (to be verified)",),
        ("The FIR, the arrest memo and the record of custody.",),
    ),
    _IssueTemplate(
        ("jurisdiction", "competent court", "court at", "न्यायालय"),
        "Jurisdiction of the court",
        "The documents name a court or a place. Territorial and pecuniary jurisdiction must be examined.",
        (
            "Negotiable Instruments Act, 1881 s.142(2) for cheque cases (to be verified)",
            "CPC ss.15-20 for civil suits (to be verified)",
        ),
        ("Documents showing where the payee's bank account is kept or where the cause of action arose.",),
    ),
    _IssueTemplate(
        ("interest", "ब्याज", "व्याज"),
        "Interest",
        "The documents refer to interest. Its basis, rate and starting date must be examined.",
        ("CPC s.34 (to be verified)",),
        ("The agreement or invoices that state the interest terms.",),
    ),
    _IssueTemplate(
        ("salary", "wages", "termination", "employment", "वेतन", "पगार"),
        "Employment claims",
        "The documents refer to employment. The claims and their time limits must be examined.",
        (),
        ("The appointment letter, salary slips and the termination letter.",),
    ),
)
_IN_COUNTER_ARGUMENT_TEXT = (
    "The demo generator does not identify the opposing party's possible arguments; the advocate must work "
    "them out."
)


def generic_issues_in(ctx: DemoContext) -> IssuesOutput:
    """India profile: keyword-driven issue outlines, English prose, every legal basis "(to be verified)"."""
    issues: list[Issue] = []
    for template in _IN_ISSUE_TEMPLATES:
        hits = _sentences_with(ctx.passages, template.needles, 2, profile=INDIA_PROFILE)
        if not hits:
            continue
        issues.append(
            Issue(
                title=template.title,
                description=template.description,
                legal_basis=list(template.legal_basis),
                position_strength="unclear",
                supporting_points=[
                    Point(
                        text=f"Relevant passage: {hit.passage.document_ref}, {hit.passage.page_label}. Its "
                        "content must be assessed by the advocate.",
                        sources=[hit.quote()],
                    )
                    for hit in hits
                ],
                counter_arguments=[Point(text=_IN_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=list(template.evidence_needed),
            )
        )
    if not issues:
        first = next(iter_sentences(ctx.passages, profile=INDIA_PROFILE), None)
        issues.append(
            Issue(
                title="Subject matter of the dispute",
                description=(
                    "The system found no keyword of a known legal issue in the documents; the advocate must "
                    "determine what the dispute is about."
                ),
                legal_basis=[],
                position_strength="unclear",
                supporting_points=(
                    [Point(text="The opening passage of the documents.", sources=[first.quote()])]
                    if first
                    else []
                ),
                counter_arguments=[Point(text=_IN_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=["The complete case file and the client's account of the facts."],
            )
        )
    issues, guidance_note = rank_by_guidance(issues, ctx, language="en")
    notes = _common_notes(ctx, NOTE_TEXTS["en"], guidance_note=guidance_note)
    assessment = (
        "Demo mode – a preliminary, automatically generated outline, not a legal opinion. The rule-based "
        "generator does not classify anything legally: the issues below are selected by keywords found in "
        "the documents, the statutory references are only starting points (to be verified), and the strength "
        "of each position is therefore “unclear”. Assessing the issues is the advocate's task."
    )
    if notes:
        assessment += "".join(f" {note}" for note in notes)
    return IssuesOutput(overall_assessment=assessment, issues=issues)


def generic_evidence_in(ctx: DemoContext) -> EvidenceOutput:
    """India profile: claim passages as partly supported items, and the usual missing evidence."""
    items: list[EvidenceItem] = []
    seen: set[str] = set()
    for sentence in _claim_sentences_in(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            EvidenceItem(
                claim=f"“{shorten(sentence.text, 240)}”",
                status="partially_supported",
                sources=[source],
                gap=(
                    "The passage only shows that the statement was made (it may be the party's own "
                    "statement); no independent evidence supports it automatically."
                ),
                recommended_evidence="Documents, witness statements or an expert report supporting it.",
            )
        )
        if len(items) >= _MAX_EVIDENCE_ITEMS:
            break
    if not items:
        items.append(
            EvidenceItem(
                claim="No statement to be proved could be picked out of the documents automatically.",
                status="unsupported",
                sources=[],
                gap="The demo generator found no passage indicating a claim or position.",
                recommended_evidence="The client's account of the facts and the documents supporting it.",
            )
        )
    text = _in_fold(" ".join(passage.text for passage in ctx.passages))
    missing: list[MissingEvidence] = []
    if any(needle in text for needle in ("cheque", "चेक", "धनादेश")):
        missing.append(
            MissingEvidence(
                description="The original cheque and the bank's cheque return memo.",
                why_needed="A complaint about a dishonoured cheque is filed with the originals.",
                priority="high",
            )
        )
        missing.append(
            MissingEvidence(
                description=(
                    "Proof of delivery of the statutory notice (postal tracking report or acknowledgment "
                    "card)."
                ),
                why_needed="The time for payment and the cause of action run from the date of service.",
                priority="high",
            )
        )
    if any(needle in text for needle in ("invoice", "बिल", "payment", "भुगतान", "देणे")):
        missing.append(
            MissingEvidence(
                description="The invoices, delivery receipts and the statement of account.",
                why_needed="To prove the debt or liability and the amount due.",
                priority="high",
            )
        )
    missing.append(
        MissingEvidence(
            description="The complete correspondence between the parties and all annexures.",
            why_needed="To review the parties' positions and the terms they agreed in full.",
            priority="medium",
        )
    )
    missing.append(
        MissingEvidence(
            description="A comparison of the documents for contradictions.",
            why_needed=(
                "The demo generator does not compare documents; the advocate must look for contradictions."
            ),
            priority="low",
        )
    )
    return EvidenceOutput(items=items, missing_evidence=missing, contradictions=[])
