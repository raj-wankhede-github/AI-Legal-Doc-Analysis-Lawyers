"""Generic heuristics for Hungarian-profile firms (any documents other than the sample case).

Facts are sentences with dates, amounts and party markers; issues and evidence are conservative
keyword-driven outlines that mark everything as preliminary and list what a lawyer must still examine.
The prose is Hungarian.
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
    _IssueTemplate,
    _matches_name,
    _sentence_containing,
    _sentences_with,
    group_by_document,
    iter_sentences,
)
from verdictum.ai.demo.analysis.guidance import (
    DEMO_GUIDANCE_NOTE,
    NOTE_TEXTS,
    _common_notes,
    rank_by_guidance,
)
from verdictum.ai.demo.text import shorten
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

# =========================================================================== generic heuristics
_MONTHS: dict[str, int] = {
    "január": 1, "február": 2, "március": 3, "április": 4, "május": 5, "június": 6, "július": 7,
    "augusztus": 8, "szeptember": 9, "október": 10, "november": 11, "december": 12,
}  # fmt: skip
_MONTH_ALTERNATION = "|".join(_MONTHS)
_DATE_TEXT_RE = re.compile(
    rf"(?<!\d)(?P<y>(?:19|20)\d{{2}})\.\s*(?P<m>{_MONTH_ALTERNATION})(?:\s+(?P<d>[0-3]?\d)(?=[.\-\s,;:)]|$))?",
    re.IGNORECASE,
)
_DATE_NUMERIC_RE = re.compile(
    r"(?<![\d.])(?P<y>(?:19|20)\d{2})\.\s?(?P<m>[01]?\d)\.\s?(?P<d>[0-3]?\d)\.?(?![\d])"
)
_DATE_ISO_RE = re.compile(r"(?<!\d)(?P<y>(?:19|20)\d{2})-(?P<m>[01]\d)-(?P<d>[0-3]\d)(?!\d)")
_NUMBER = r"\d{1,3}(?:[   .]\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_AMOUNT_SUFFIX_RE = re.compile(
    rf"(?<![\w.,])(?P<num>{_NUMBER})\s?(?P<cur>Ft\b|HUF\b|forint\w*|EUR\b|€|eur[oó]\w*|USD\b|\$)",
    re.IGNORECASE,
)
_AMOUNT_PREFIX_RE = re.compile(rf"(?P<cur>EUR|HUF|USD|€|\$)\s?(?P<num>{_NUMBER})(?![\d])")
_COMPANY_RE = re.compile(
    r"(?:[A-ZÁÉÍÓÖŐÚÜŰ][\w&'’-]*\.?\s+){0,5}[A-ZÁÉÍÓÖŐÚÜŰ][\w&'’-]*\s+(?:Nonprofit\s+)?(?:Kft|Zrt|Nyrt|Bt|Kkt|Rt)\."
)
_LEADING_ARTICLE_RE = re.compile(r"^(?:A|Az|Egy)\s+")
_ROLE_WORDS: tuple[str, ...] = (
    "megrendelő", "vállalkozó", "felperes", "alperes", "eladó", "vevő", "bérbeadó", "bérlő", "megbízó",
    "megbízott", "munkáltató", "munkavállaló", "kölcsönadó", "kölcsönvevő", "hitelező", "adós",
)  # fmt: skip
_ROLE_RE = re.compile(r"\b(" + "|".join(_ROLE_WORDS) + r")", re.IGNORECASE)
_PARTY_MARKER_RE = re.compile(
    r"\b(?:Megrendelő|Vállalkozó|Felperes|Alperes|Eladó|Vevő|Bérbeadó|Bérlő|Megbízó|Munkáltató|Munkavállaló)\w*"
    r"|\b(?:Kft|Zrt|Nyrt|Bt|Kkt)\.",
)
_CLAIM_RE = re.compile(
    r"követel|igény|felszólít|fizesse\s+meg|megfizetés|kérjük|kérem|kéri|beszámít|vitat|nem\s+ismer|"
    r"elutasít|visszatart|megtagad|kötbér|kártérítés|elál|felmond",
    re.IGNORECASE,
)
_AMOUNT_KINDS: tuple[tuple[str, str], ...] = (
    ("kötbér", "kötbér"),
    ("kamat", "kamat"),
    ("előleg", "előleg"),
    ("pótmunk", "pótmunka ellenértéke"),
    ("kártérítés", "kártérítés"),
    ("végszámla", "végszámla összege"),
    ("számla", "számla szerinti összeg"),
    ("díj", "díj"),
    ("munkabér", "munkabér"),
    ("kölcsön", "kölcsönösszeg"),
    ("tartozás", "tartozás"),
    ("követel", "követelés"),
)
_DOC_TYPES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("keresetlevél", "keresetlevel"), "keresetlevél"),
    (("ellenkérelem", "ellenkerelem"), "ellenkérelem"),
    (("fellebbezés", "fellebbezes"), "fellebbezés"),
    (("ítélet", "itelet", "végzés", "vegzes"), "bírósági határozat"),
    (("fizetési felszólítás", "fizetesi_felszolitas", "felszólítás", "felszolitas"), "fizetési felszólítás"),
    (("jegyzőkönyv", "jegyzokonyv"), "jegyzőkönyv"),
    (("szakvélemény", "szakvelemeny"), "szakvélemény"),
    (("számla", "szamla"), "számla"),
    (("szerződés", "szerzodes"), "szerződés"),
    (("levelezés", "levelezes", "e-mail", "feladó:", "tárgy:"), "levelezés"),
    (("meghatalmazás", "meghatalmazas"), "meghatalmazás"),
)


def _parse_date(match: re.Match[str], *, textual: bool) -> tuple[str, DatePrecision] | None:
    year = int(match.group("y"))
    month = _MONTHS[match.group("m").casefold()] if textual else int(match.group("m"))
    day_text = match.group("d")
    try:
        if day_text:
            return date(year, month, int(day_text)).isoformat(), "day"
        date(year, month, 1)
    except ValueError:
        return None
    return f"{year:04d}-{month:02d}", "month"


def _dates_in(text: str, offset: int) -> list[tuple[str, DatePrecision, int, int]]:
    found: list[tuple[str, DatePrecision, int, int]] = []
    taken: list[tuple[int, int]] = []
    for regex, textual in ((_DATE_TEXT_RE, True), (_DATE_NUMERIC_RE, False), (_DATE_ISO_RE, False)):
        for match in regex.finditer(text):
            if any(match.start() < end and start < match.end() for start, end in taken):
                continue
            parsed = _parse_date(match, textual=textual)
            if parsed is None:
                continue
            taken.append((match.start(), match.end()))
            found.append((parsed[0], parsed[1], offset + match.start(), offset + match.end()))
    return sorted(found, key=lambda item: item[2])


def _currency(raw: str) -> str:
    value = raw.casefold()
    if value.startswith(("ft", "huf", "forint")):
        return "HUF"
    if value.startswith(("eur", "€")):
        return "EUR"
    return "USD"


def _amounts_in(text: str, offset: int) -> list[tuple[str, str, int, int]]:
    found: list[tuple[str, str, int, int]] = []
    for regex in (_AMOUNT_SUFFIX_RE, _AMOUNT_PREFIX_RE):
        for match in regex.finditer(text):
            if any(
                match.start() < end - offset and start - offset < match.end() for _, _, start, end in found
            ):
                continue
            found.append(
                (
                    match.group("num").strip(),
                    _currency(match.group("cur")),
                    offset + match.start(),
                    offset + match.end(),
                )
            )
    return sorted(found, key=lambda item: item[2])


def _amount_description(sentence: SentenceRef, start: int) -> str:
    lowered = sentence.text.casefold()
    kind = next((label for needle, label in _AMOUNT_KINDS if needle in lowered), "pénzösszeg")
    before = sentence.passage.text[max(sentence.start, start - 30) : start].casefold()
    qualifier = " (nettó)" if "nettó" in before else " (bruttó)" if "bruttó" in before else ""
    return (
        f"{kind.capitalize()}{qualifier} a(z) {sentence.passage.document_ref} jelű dokumentumban "
        f"({sentence.passage.page_label}); a jellegét a szövegkörnyezet alapján ellenőrizni kell."
    )


def _clean_company(raw: str) -> str:
    name = " ".join(raw.split())
    previous = None
    while previous != name:
        previous = name
        name = _LEADING_ARTICLE_RE.sub("", name)
    return name


def _role_near(text: str, start: int, end: int) -> str | None:
    """Role word right after the name ("… Kft. mint vállalkozó (a továbbiakban: Vállalkozó)"), else the
    closest one shortly before it ("Megrendelő: … Kft.")."""
    after = _ROLE_RE.search(text, end, min(len(text), end + 120))
    if after:
        return after.group(1).casefold()
    before = list(_ROLE_RE.finditer(text, max(0, start - 40), start))
    return before[-1].group(1).casefold() if before else None


def _generic_parties(ctx: DemoContext) -> list[Party]:
    client = str(ctx.case.get("client_name") or "").strip()
    opposing = str(ctx.case.get("opposing_party") or "").strip()
    parties: dict[str, Party] = {}
    for passage in ctx.passages:
        for match in _COMPANY_RE.finditer(passage.text):
            name = _clean_company(match.group(0))
            key = normalize_for_match(name)
            if len(key) < 4 or any(
                key == known or key.endswith(" " + known) or known.endswith(" " + key) for known in parties
            ):
                continue  # duplicates, and "Ügyfelem Minta Bank Zrt." style captures of a known name
            role = _role_near(passage.text, match.start(), match.end())
            notes: list[str] = []
            if client and _matches_name(name, client):
                notes.append("Az ügy adatlapja szerint az iroda ügyfele.")
                role = role or "ügyfél"
            elif opposing and _matches_name(name, opposing):
                notes.append("Az ügy adatlapja szerint ellenérdekű fél.")
                role = role or "ellenérdekű fél"
            notes.append("A nevet és a szerepet a rendszer kulcsszavak alapján emelte ki; ellenőrizendő.")
            sentence = _sentence_containing(passage, match.start())
            parties[key] = Party(
                name=name,
                role=role or "érintett fél (szerepe nem állapítható meg)",
                details=" ".join(notes),
                sources=[sentence.quote((match.start(), match.end()))],
            )
            if len(parties) >= _MAX_PARTIES:
                break
        if len(parties) >= _MAX_PARTIES:
            break
    result = list(parties.values())
    for name, label in ((client, "ügyfél"), (opposing, "ellenérdekű fél")):
        if name and not any(_matches_name(party.name, name) for party in result):
            result.append(
                Party(
                    name=name,
                    role=label,
                    details="Az ügy adatlapján szerepel, a feldolgozott szövegrészekben nem található.",
                    sources=[],
                )
            )
    return result


def _generic_timeline(ctx: DemoContext) -> list[TimelineEvent]:
    events: list[tuple[str, int, TimelineEvent]] = []
    seen: set[tuple[str, str]] = set()
    for order, sentence in enumerate(iter_sentences(ctx.passages)):
        for iso, precision, start, end in _dates_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (iso, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            events.append(
                (
                    iso,
                    order,
                    TimelineEvent(
                        date=iso,
                        date_precision=precision,
                        description=f"{sentence.passage.document_ref} ({sentence.passage.page_label}): "
                        f"{shorten(sentence.text, 240)}",
                        sources=[source],
                    ),
                )
            )
    events.sort(key=lambda item: (item[0], item[1]))
    return [event for _, _, event in events[:_MAX_TIMELINE]]


def _generic_amounts(ctx: DemoContext) -> list[Amount]:
    amounts: list[Amount] = []
    seen: set[tuple[str, str, str]] = set()
    for sentence in iter_sentences(ctx.passages):
        for number, currency, start, end in _amounts_in(sentence.text, sentence.start):
            source = sentence.quote((start, end))
            key = (number, currency, normalize_for_match(source.quote))
            if key in seen:
                continue
            seen.add(key)
            amounts.append(
                Amount(
                    amount=number,
                    currency=currency,
                    description=_amount_description(sentence, start),
                    sources=[source],
                )
            )
            if len(amounts) >= _MAX_AMOUNTS:
                return amounts
    return amounts


def _claimant(sentence: SentenceRef, parties: Sequence[Party]) -> str:
    text = sentence.text
    for party in parties:
        if party.name and party.name in text:
            return party.name
    role = _PARTY_MARKER_RE.search(text)
    if role and not role.group(0).endswith("."):
        return role.group(0)
    return "nem állapítható meg (ellenőrizendő)"


def _claim_sentences(passages: Iterable[Passage]) -> Iterator[SentenceRef]:
    for sentence in iter_sentences(passages):
        text = sentence.text
        if _CLAIM_RE.search(text) and (_PARTY_MARKER_RE.search(text) or _amounts_in(text, 0)):
            yield sentence


def _generic_claims(ctx: DemoContext, parties: Sequence[Party]) -> list[Claim]:
    claims: list[Claim] = []
    seen: set[str] = set()
    for sentence in _claim_sentences(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        claims.append(
            Claim(
                description=f"Igényre vagy álláspontra utaló szöveghely: „{shorten(sentence.text, 220)}” – "
                "a fél állítása, nem megállapított tény; ügyvédi értékelést igényel.",
                claimant=_claimant(sentence, parties),
                sources=[source],
            )
        )
        if len(claims) >= _MAX_CLAIMS:
            break
    return claims


def _doc_type(document: DocumentPassages) -> str:
    haystack = (document.filename + " " + " ".join(p.text[:400] for p in document.passages[:2])).casefold()
    for needles, label in _DOC_TYPES:
        if any(needle in haystack for needle in needles):
            return label
    return "egyéb irat"


def _generic_overview(document: DocumentPassages) -> DocumentOverview:
    first = document.passages[0].text if document.passages else ""
    return DocumentOverview(
        document_ref=document.ref,
        doc_type=_doc_type(document),
        summary=(
            f"{document.filename}: {len(document.passages)} szövegrész került az elemzésbe. "
            f"A dokumentum eleje: „{shorten(first, 160)}” (automatikus kivonat, nem tartalmi összefoglaló)."
        ),
    )


def generic_facts(ctx: DemoContext) -> FactsOutput:
    documents = group_by_document(ctx.passages)
    parties = _generic_parties(ctx)
    timeline = _generic_timeline(ctx)
    amounts = _generic_amounts(ctx)
    claims = _generic_claims(ctx, parties)
    title = str(ctx.case.get("title") or "").strip() or "az ügy"
    summary = (
        "Demó mód – szabályalapú kivonat, nem nyelvi modell által készített tényállás. "
        f"A(z) „{shorten(title, 120)}” ügy {len(documents)} dokumentumából {len(ctx.passages)} "
        f"szövegrész került feldolgozásra. A rendszer {len(timeline)} dátumot tartalmazó eseményt, "
        f"{len(amounts)} pénzösszeget, {len(parties)} felet és {len(claims)} igényre utaló szöveghelyet "
        "emelt ki; mindegyik hivatkozása ellenőrizhető. Az események jogi jelentőségét és összefüggéseit a "
        "demó generátor nem értékeli, ezért a tényállást ügyvédnek kell összeállítania."
    )
    open_questions = [
        "A felek közötti jogviszony pontos tartalma és a vitás kérdések köre a kiemelt szöveghelyekből "
        "automatikusan nem állapítható meg – ügyvédi áttekintés szükséges."
    ]
    if not ctx.passages:
        open_questions.append("Az ügyben nincs feldolgozott dokumentum, ezért tényállás nem készíthető.")
    if ctx.passages and not timeline:
        open_questions.append(
            "A dokumentumokban nincs felismerhető dátum; az események időrendje nem állapítható meg."
        )
    if ctx.passages and not amounts:
        open_questions.append("A dokumentumokban nincs felismerhető pénzösszeg.")
    if ctx.passages and not [p for p in parties if p.sources]:
        open_questions.append("A dokumentumokból a felek automatikusan nem azonosíthatók.")
    open_questions.extend(_common_notes(ctx, NOTE_TEXTS["hu"], guidance_note=DEMO_GUIDANCE_NOTE))
    return FactsOutput(
        case_summary=summary,
        parties=parties,
        timeline=timeline,
        amounts=amounts,
        claims=claims,
        documents=[_generic_overview(document) for document in documents],
        open_questions=open_questions,
    )


_ISSUE_TEMPLATES: tuple[_IssueTemplate, ...] = (
    _IssueTemplate(
        ("díj", "számla", "megfizet", "fizetési", "tartozás", "ellenérték"),
        "Fizetési kötelezettség fennállása és esedékessége",
        "A dokumentumok fizetési kötelezettségre vagy követelésre utalnak. Vizsgálandó, hogy a követelés "
        "fennáll-e, mikor vált esedékessé, és milyen összegben érvényesíthető.",
        ("Ptk. 6:130. § (ellenőrizendő)",),
        (
            "A teljesítést igazoló okiratok (teljesítésigazolás, átadás-átvételi jegyzőkönyv).",
            "A számlák és kézbesítésük igazolása, fizetési előzmények (bankszámlakivonat).",
        ),
    ),
    _IssueTemplate(
        ("késedelem", "késedelm", "határidő"),
        "Késedelem és a teljesítési határidő",
        "A dokumentumok határidőket vagy késedelmet említenek. Vizsgálandó, melyik fél esett késedelembe, "
        "és felelős-e érte.",
        ("Ptk. 6:153. § (ellenőrizendő)",),
        ("A határidők módosítására és a teljesítés időpontjára vonatkozó iratok.",),
    ),
    _IssueTemplate(
        ("kötbér",),
        "Kötbér",
        "A dokumentumok kötbérre utalnak. Vizsgálandó a kötbérkikötés érvényessége, a felróhatóság és az "
        "összeg számítása.",
        ("Ptk. 6:186. § (ellenőrizendő)",),
        ("A kötbérkikötést tartalmazó szerződéses rendelkezés és a kötbérigény közlése.",),
    ),
    _IssueTemplate(
        ("beszámít",),
        "Beszámítás",
        "A dokumentumok beszámításra utalnak. Vizsgálandó, hogy a beszámított ellenkövetelés fennáll-e és "
        "lejárt-e.",
        ("Ptk. 6:49. § (ellenőrizendő)",),
        ("A beszámító nyilatkozat és az ellenkövetelés alapjául szolgáló iratok.",),
    ),
    _IssueTemplate(
        ("hibás", "hiány", "hiba", "jótállás", "szavatoss"),
        "Hibás teljesítés és jogkövetkezményei",
        "A dokumentumok hibára, hiányra vagy jótállásra utalnak. Vizsgálandó a hiba jellege, közlése és a "
        "jogkövetkezmények.",
        ("Ptk. 6:157. § (ellenőrizendő)",),
        ("A hibák közlését és kijavítását igazoló iratok, szükség esetén szakértői vélemény.",),
    ),
    _IssueTemplate(
        ("kamat",),
        "Késedelmi kamat",
        "A dokumentumok kamatkövetelésre utalnak. Vizsgálandó a kamat jogalapja, mértéke és kezdőnapja.",
        ("Ptk. 6:48. § vagy 6:155. § (ellenőrizendő)",),
        ("A késedelembe esés időpontját igazoló iratok.",),
    ),
    _IssueTemplate(
        ("felmond", "elállás", "elállt", "megszüntet"),
        "A szerződés megszüntetése",
        "A dokumentumok a jogviszony megszüntetésére utalnak. Vizsgálandó a megszüntetés jogszerűsége és "
        "joghatásai.",
        (),
        ("A megszüntető nyilatkozat és kézbesítésének igazolása.",),
    ),
    _IssueTemplate(
        ("munkaviszony", "munkáltató", "munkavállaló", "munkabér"),
        "Munkajogi igények",
        "A dokumentumok munkaviszonyra utalnak. Vizsgálandók a munkajogi igények és határidők.",
        (),
        ("Munkaszerződés, munkaköri leírás, bérjegyzékek, a munkáltatói intézkedések iratai.",),
    ),
    _IssueTemplate(
        ("kártérítés", "kárigény", "kárát", "kárt "),
        "Kártérítési felelősség",
        "A dokumentumok kárra vagy kártérítésre utalnak. Vizsgálandó a felelősség jogalapja, a kár és az "
        "okozati összefüggés.",
        ("Ptk. 6:142. § (ellenőrizendő)",),
        ("A kár összegét és az okozati összefüggést igazoló iratok, szükség esetén szakértői vélemény.",),
    ),
)
_COUNTER_ARGUMENT_TEXT = (
    "Az ellenérdekű fél lehetséges érveit a demó generátor nem azonosítja; ezeket ügyvédnek kell feltárnia."
)


def generic_issues(ctx: DemoContext) -> IssuesOutput:
    issues: list[Issue] = []
    for template in _ISSUE_TEMPLATES:
        hits = _sentences_with(ctx.passages, template.needles, 2)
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
                        text=f"Releváns szöveghely: {hit.passage.document_ref}, {hit.passage.page_label}. "
                        "A tartalmát ügyvédnek kell értékelnie.",
                        sources=[hit.quote()],
                    )
                    for hit in hits
                ],
                counter_arguments=[Point(text=_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=list(template.evidence_needed),
            )
        )
    if not issues:
        first = next(iter_sentences(ctx.passages), None)
        issues.append(
            Issue(
                title="A jogvita tárgyának meghatározása",
                description=(
                    "A dokumentumokban a rendszer nem talált ismert jogi kérdésre utaló kulcsszót; a vita "
                    "tárgyát ügyvédnek kell meghatároznia."
                ),
                legal_basis=[],
                position_strength="unclear",
                supporting_points=(
                    [Point(text="A dokumentumok kezdő szöveghelye.", sources=[first.quote()])]
                    if first
                    else []
                ),
                counter_arguments=[Point(text=_COUNTER_ARGUMENT_TEXT, sources=[])],
                evidence_needed=["Az ügy teljes iratanyaga és az ügyfél tényelőadása."],
            )
        )
    issues, guidance_note = rank_by_guidance(issues, ctx)
    notes = _common_notes(ctx, NOTE_TEXTS["hu"], guidance_note=guidance_note)
    assessment = (
        "Demó mód – előzetes, automatikusan generált vázlat, nem jogi vélemény. A szabályalapú generátor "
        "nem végez jogi minősítést: az alábbi kérdéseket a dokumentumokban talált kulcsszavak jelölik ki, a "
        "jogszabályhelyek csak kiindulópontok (ellenőrizendők), az álláspont erőssége ezért mindenhol „nem "
        "megítélhető”. A kérdések érdemi értékelése ügyvédi feladat."
    )
    if notes:
        assessment += "".join(f" {note}" for note in notes)
    return IssuesOutput(overall_assessment=assessment, issues=issues)


def generic_evidence(ctx: DemoContext) -> EvidenceOutput:
    items: list[EvidenceItem] = []
    seen: set[str] = set()
    for sentence in _claim_sentences(ctx.passages):
        source = sentence.quote()
        key = normalize_for_match(source.quote)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            EvidenceItem(
                claim=f"„{shorten(sentence.text, 240)}”",
                status="partially_supported",
                sources=[source],
                gap=(
                    "A szöveghely csak azt igazolja, hogy az állítás elhangzott (lehet a fél saját "
                    "nyilatkozata); valóságát független bizonyíték automatikusan nem támasztja alá."
                ),
                recommended_evidence="Az állítást alátámasztó okirat, tanúvallomás vagy szakértői vélemény.",
            )
        )
        if len(items) >= _MAX_EVIDENCE_ITEMS:
            break
    if not items:
        items.append(
            EvidenceItem(
                claim="A feltöltött dokumentumokból nem emelhető ki automatikusan bizonyítandó állítás.",
                status="unsupported",
                sources=[],
                gap="A demó generátor nem talált igényre vagy álláspontra utaló szöveghelyet.",
                recommended_evidence="Az ügyfél tényelőadása és az állításait alátámasztó iratok.",
            )
        )
    text = " ".join(passage.text for passage in ctx.passages).casefold()
    missing: list[MissingEvidence] = []
    if any(needle in text for needle in ("díj", "számla", "megfizet", "tartozás")):
        missing.append(
            MissingEvidence(
                description=(
                    "A teljesítést igazoló okiratok (teljesítésigazolás, átadás-átvételi jegyzőkönyv)."
                ),
                why_needed="A fizetési követelés esedékességének bizonyításához.",
                priority="high",
            )
        )
        missing.append(
            MissingEvidence(
                description="A számlák és a fizetési felszólítások kézbesítésének igazolása.",
                why_needed="A fizetési határidő és a késedelem kezdetének megállapításához.",
                priority="high",
            )
        )
    missing.append(
        MissingEvidence(
            description="A felek teljes levelezése és a szerződés valamennyi melléklete.",
            why_needed="A felek álláspontjainak és a szerződéses feltételeknek a teljes körű áttekintéséhez.",
            priority="medium",
        )
    )
    missing.append(
        MissingEvidence(
            description="Az iratok tartalmi összevetése (ellentmondás-vizsgálat).",
            why_needed=(
                "A demó generátor nem végez ellentmondás-vizsgálatot; az ellentmondásokat ügyvédnek "
                "kell feltárnia."
            ),
            priority="low",
        )
    )
    return EvidenceOutput(items=items, missing_evidence=missing, contradictions=[])
