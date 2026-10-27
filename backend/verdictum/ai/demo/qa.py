"""Demo question answering with citations (keyword overlap over the cited documents).

Deterministic and offline: the question is reduced to content-word stems (6-character prefixes, Hungarian
stopwords removed), every passage block of the request is scored by how many distinct question stems it
contains, and the best three blocks (above a minimum overlap) are cited — one :class:`CitedTextBlock` per
cited passage, each with a short Hungarian lead-in and the most relevant sentence of that passage. Citations
index straight into the ``documents`` of the request (block granularity, like the Claude API's
``content_block_location`` citations, whose ``cited_text`` is the full block text). The paragraph break after
a cited quote is a separate, uncited block, so the citation stays attached to the quote it supports. Running
page headers and footers (lines repeated across a document's passages) are never chosen as the quote.

India-profile firms (``extras["legal_profile"] == "in"``, design D15): the framing texts are written in the
output language (``en``, ``hi`` or ``mr``), quotes stand in “…”, and the terms are
:func:`verdictum.ai.demo.analysis.term_key` keys (``WORD_RE`` words, English, Hindi and Marathi stopwords,
Devanagari words stemmed, Devanagari digits read as ASCII digits, a small glossary across the three
languages); the best sentence is found with the danda-aware split. Two India-only refinements, because the
three languages share few words and a reply notice says "notice" and "reply" in nearly every sentence:

* blocks with the same number of question terms are ranked by how many of them one sentence holds (the
  passage that states the answer, not the one that only mentions its words apart), then by density;
* in the quote, each question term spreads one point over the sentences of the passage that contain it, so a
  sentence with the one term that is rare in the passage ("cash") beats one with two generic ones.

The lead-in names a PDF page in the answer language (``Page 1`` in an English answer, also for a Marathi
document whose stored label is ``पृष्ठ 1``); DOCX block labels (``¶ a–b``) stay as stored. Hungarian answers
are unchanged.

Hungarian-profile firms whose users read the English interface ask English questions about Hungarian
documents (the example questions of the English interface are English). The demo matches words, it does not
translate, so the English words of a question go through a small glossary (:data:`HU_QUESTION_GLOSSARY`) to
the Hungarian words of the sample case: ``handover`` asks for ``átadás`` and ``átvétel``. Only question words
are mapped; a Hungarian question has none of these words, so its answer is unchanged.

When nothing in the documents matches, the answer says so explicitly and carries no citations.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from verdictum.ai.demo import register_qa
from verdictum.ai.demo.analysis import INDIA_PROFILE, legal_profile, sentence_spans, shorten, term_counts
from verdictum.ai.provider import CitationDocument, CitedTextBlock, DemoContext, RawCitation
from verdictum.languages import page_label, parse_page_label
from verdictum.text.scripts import WORD_RE

NO_ANSWER_TEXT = "A feltöltött dokumentumok alapján erre nem található válasz."
INTRO_TEXT = "A kérdéshez a következő szöveghelyek kapcsolódnak:\n\n"
CLOSING_TEXT = "A válasz demó módban, kulcsszavas egyezéssel készült."
MAX_CITED_BLOCKS = 3
STEM_LENGTH = 6
MAX_SENTENCE_CHARS = 280
PARAGRAPH_BREAK = "\n\n"
MIN_RUNNING_LINE_CHARS = 8

_WORD_RE = re.compile(r"\w+")
_DIGITS_RE = re.compile(r"\d+")
_SENTENCE_END = (".", "!", "?", "…", "”", '"', ")")
_IN_SENTENCE_END = (*_SENTENCE_END, "।", "॥")
_QUESTION_TAG_RE = re.compile(r"<question>\s*(.*?)\s*</question>", re.DOTALL)
_STOPWORDS = frozenset(
    {
        "a", "az", "egy", "és", "vagy", "de", "hogy", "nem", "is", "van", "volt", "lesz", "mi", "mit", "mik",
        "mely", "melyik", "milyen", "mikor", "mennyi", "mennyit", "hány", "hol", "honnan", "hová", "miért",
        "hogyan", "ki", "kik", "kit", "kinek", "kivel", "mivel", "mire", "miről", "minek", "ezt", "azt",
        "ez", "ezek", "azok", "itt", "ott", "már", "még", "meg", "csak", "kell", "lehet", "szerint",
        "alapján", "között", "után", "előtt", "miatt", "illetve", "valamint", "továbbá", "pedig", "amely",
        "amelyek",
        "aki", "ami", "kérem", "kérdés", "dokumentum", "dokumentumok", "dokumentumban", "ügy", "ügyben",
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "when", "which",
        "who", "how", "why", "does", "did", "of", "to", "in", "on",
    }
)  # fmt: skip


# English question words of a Hungarian-profile case -> the Hungarian words that answer them, one tuple of
# alternatives per term (``("hiba", "hibák", "hiány")`` is one term that any of the words satisfies); an empty
# tuple drops an English filler word. Covers the example questions of the English interface and the usual
# words of a construction contract dispute; the demo matches words, it does not translate.
HU_QUESTION_GLOSSARY: dict[str, tuple[tuple[str, ...], ...]] = {
    "technical": (("műszaki",),),
    "handover": (("átadás",), ("átvétel",)),
    "acceptance": (("átvétel",),),
    "take": (),
    "place": (),
    "happen": (),
    "say": (),
    "about": (),
    "final": (),
    "contractor": (("vállalkozó", "vállalkozói"),),
    "client": (("megrendelő",),),
    "employer": (("megrendelő",),),
    "fee": (("díj",),),
    "price": (("díj", "árazott"),),
    "invoice": (("végszámla", "számla", "számlá"),),
    "due": (("esedékes", "határidő", "fizetési"),),
    "deadline": (("határidő",),),
    "payment": (("fizetés", "fizetési"),),
    "amount": (("összeg",),),
    "defects": (("hiba", "hibák", "hibákat", "hiány", "hiányosság", "hiánypótlás"),),
    "defect": (("hiba", "hibák", "hibákat", "hiány", "hiányosság", "hiánypótlás"),),
    "recorded": (("rögzít",),),
    "minutes": (("jegyzőkönyv",),),
    "contract": (("szerződés",),),
    "late": (("késedelmi", "késedelem", "késés"),),
    "delay": (("késedelmi", "késedelem", "késés"),),
    "completion": (("teljesítés", "befejezés"),),
    "penalty": (("kötbér",),),
    "additional": (("pótmunka",),),
    "extra": (("pótmunka",),),
    "work": (("munka", "munkát"),),
    "plans": (("tervek",),),
    "design": (("tervek",),),
    "warranty": (("jótállás", "szavatosság"),),
    "court": (("bíróság",),),
}
"""English question word -> Hungarian alternatives per term (Hungarian profile only, see the module docs)."""


def _term_key(word: str) -> str:
    """The Hungarian term key of one word: a number whole, any other word by its 6-character stem."""
    return word if word.isdigit() else word[:STEM_LENGTH]


def _glossary_terms(word: str) -> list[str] | None:
    """The term keys of a glossary word (alternatives joined with ``|``), or ``None`` for any other word."""
    groups = HU_QUESTION_GLOSSARY.get(word)
    if groups is None:
        return None
    return [
        "|".join(dict.fromkeys(_term_key(alternative.casefold()) for alternative in group))
        for group in groups
    ]


def term_count(term: str, found: Counter[str]) -> int:
    """How often ``term`` occurs in ``found``; a glossary term (``a|b``) counts each of its alternatives."""
    if "|" not in term:
        return found[term]
    return sum(found[part] for part in term.split("|"))


@dataclass(frozen=True)
class AnswerTexts:
    """The framing texts of a demo answer in one output language (never factual-looking, see
    ``services.qa.looks_factual``)."""

    no_answer: str
    intro: str
    closing: str
    open_quote: str
    close_quote: str


ANSWER_TEXTS: dict[str, AnswerTexts] = {
    "hu": AnswerTexts(NO_ANSWER_TEXT, INTRO_TEXT, CLOSING_TEXT, "„", "”"),
    "en": AnswerTexts(
        no_answer="The uploaded documents do not answer this question.",
        intro="The following passages relate to the question:\n\n",
        closing="Demo mode: the answer was found by keyword matching.",
        open_quote="“",
        close_quote="”",
    ),
    # Machine-written (native review pending, like the UI translations).
    "hi": AnswerTexts(
        no_answer="अपलोड किए गए दस्तावेज़ों में इस प्रश्न का उत्तर नहीं मिला।",
        intro="प्रश्न से संबंधित अंश नीचे दिए गए हैं:\n\n",
        closing="डेमो मोड: उत्तर कीवर्ड मिलान से तैयार किया गया।",
        open_quote="“",
        close_quote="”",
    ),
    "mr": AnswerTexts(
        no_answer="अपलोड केलेल्या कागदपत्रांत या प्रश्नाचे उत्तर सापडले नाही.",
        intro="प्रश्नाशी संबंधित उतारे खाली दिले आहेत:\n\n",
        closing="डेमो मोड: उत्तर कीवर्ड जुळवणीने तयार केले.",
        open_quote="“",
        close_quote="”",
    ),
}
"""Per answer language: ``hu`` (Hungarian profile) and the India output languages ``en``, ``hi``, ``mr``."""


def answer_language(ctx: DemoContext) -> str:
    """``hu`` for the Hungarian profile; for India the output language of ``extras`` (``en`` by default)."""
    if legal_profile(ctx) != INDIA_PROFILE:
        return "hu"
    language = ctx.extras.get("output_language")
    return language if language in ("en", "hi", "mr") else "en"


def terms(text: str, *, profile: str = "hu") -> Counter[str]:
    """Content-word stems of ``text`` (numbers of 2+ digits are kept whole). ``profile="in"``: the
    :func:`~verdictum.ai.demo.analysis.term_key` keys of its :data:`WORD_RE` words."""
    if profile == INDIA_PROFILE:
        return term_counts(text)
    stems: Counter[str] = Counter()
    for word in _WORD_RE.findall(text.casefold()):
        if word in _STOPWORDS:
            continue
        if word.isdigit():
            if len(word) >= 2:
                stems[word] += 1
            continue
        if len(word) >= 3:
            stems[word[:STEM_LENGTH]] += 1
    return stems


def question_terms(question: str, *, profile: str = "hu") -> Counter[str]:
    """:func:`terms` of a question. For the Hungarian profile an English word of :data:`HU_QUESTION_GLOSSARY`
    gives the Hungarian terms that answer it instead of its own stem (``handover`` -> ``átadás``,
    ``átvéte``); every other word, so every word of a Hungarian question, counts as in :func:`terms`."""
    if profile == INDIA_PROFILE:
        return terms(question, profile=profile)
    result: Counter[str] = Counter()
    for word in _WORD_RE.findall(question.casefold()):
        mapped = _glossary_terms(word)
        if mapped is None:
            result.update(terms(word))
        else:
            result.update(mapped)
    return result


def raw_question(ctx: DemoContext, prompt: str) -> str:
    """The lawyer's question: ``ctx.extras["question"]`` or, failing that, the ``<question>`` element of the
    rendered prompt (which is XML-escaped)."""
    value = ctx.extras.get("question")
    if isinstance(value, str) and value.strip():
        return value
    match = _QUESTION_TAG_RE.search(prompt)
    return html.unescape(match.group(1)) if match else prompt


@dataclass(frozen=True)
class _Candidate:
    document_index: int
    block_index: int
    distinct: int
    density: float
    cohesion: int = 0  # India profile: most question terms in one sentence of the block (0 for Hungarian)


def _required_overlap(question_terms: Counter[str]) -> int:
    return 1 if len(question_terms) <= 2 else 2


def rank_blocks(
    documents: Sequence[CitationDocument], question: str, *, profile: str = "hu"
) -> list[_Candidate]:
    """Blocks with enough overlap with ``question``: most distinct question terms first, then (India profile)
    the most question terms within one sentence, then the densest match (matched occurrences per word, so a
    focused paragraph beats a long page), then document order."""
    india = profile == INDIA_PROFILE
    word_re = WORD_RE if india else _WORD_RE
    wanted = question_terms(question, profile=profile)
    if not wanted:
        return []
    required = _required_overlap(wanted)
    candidates: list[_Candidate] = []
    for document_index, document in enumerate(documents):
        running = running_lines(document.passages) if india else frozenset()
        for block_index, text in enumerate(document.passages):
            found = terms(text, profile=profile)
            matched = [stem for stem in wanted if term_count(stem, found)]
            if len(matched) >= required:
                words = max(1, len(word_re.findall(text)))
                density = sum(term_count(stem, found) for stem in matched) / words
                cohesion = 0
                if india:
                    cohesion = max(
                        (
                            sum(1 for stem in matched if stem in sentence_terms)
                            for sentence_terms in _sentence_terms(text, running, profile)
                        ),
                        default=0,
                    )
                candidates.append(_Candidate(document_index, block_index, len(matched), density, cohesion))
    candidates.sort(key=lambda c: (-c.distinct, -c.cohesion, -c.density, c.document_index, c.block_index))
    return candidates


def _line_key(line: str) -> str:
    return _DIGITS_RE.sub("#", line.strip())


def running_lines(passages: Sequence[str]) -> frozenset[str]:
    """Running headers and footers of one document: line keys (digits ignored) that occur in three or more of
    its passages, or in two with different numbers (``2. oldal / 4``, ``3. oldal / 4``)."""
    counts: Counter[str] = Counter()
    variants: dict[str, set[str]] = {}
    for text in passages:
        lines = {line.strip() for line in text.splitlines() if len(line.strip()) >= MIN_RUNNING_LINE_CHARS}
        for key in {_line_key(line) for line in lines}:
            counts[key] += 1
        for line in lines:
            variants.setdefault(_line_key(line), set()).add(line)
    return frozenset(key for key, n in counts.items() if n >= 3 or (n >= 2 and len(variants[key]) > 1))


def _without_running(text: str, running: frozenset[str]) -> str:
    if not running:
        return text
    return "\n".join(line for line in text.splitlines() if _line_key(line) not in running)


def _sentences(text: str, running: frozenset[str], profile: str) -> list[str]:
    """The sentences of ``text`` without the lines in ``running``."""
    text = _without_running(text, running)
    return [text[start:end] for start, end in sentence_spans(text, profile=profile)]


def _sentence_terms(text: str, running: frozenset[str], profile: str) -> list[Counter[str]]:
    return [terms(sentence, profile=profile) for sentence in _sentences(text, running, profile)]


def best_sentence(
    text: str, question: str, running: frozenset[str] = frozenset(), *, profile: str = "hu"
) -> str:
    """The sentence of ``text`` sharing the most question stems, shortened. On ties a complete sentence beats
    a heading, then the first one wins. Lines in ``running`` (see :func:`running_lines`) are ignored.
    ``profile="in"``: the danda ends a sentence too, and each question term counts ``1 / n`` when ``n``
    sentences of ``text`` contain it (a term found in every sentence says little about which one answers)."""
    wanted = question_terms(question, profile=profile)
    india = profile == INDIA_PROFILE
    endings = _IN_SENTENCE_END if india else _SENTENCE_END
    sentences = _sentences(text, running, profile)
    found = [terms(sentence, profile=profile) for sentence in sentences]
    spread = {stem: sum(1 for sentence_terms in found if stem in sentence_terms) for stem in wanted}
    best = ""
    best_key: tuple[Fraction, bool] = (Fraction(-1), False)
    for sentence, sentence_terms in zip(sentences, found, strict=True):
        matched = [stem for stem in wanted if term_count(stem, sentence_terms)]
        if india:
            score = sum((Fraction(1, spread[stem]) for stem in matched), Fraction(0))
        else:
            score = Fraction(len(matched))
        key = (score, sentence.rstrip().endswith(endings))
        if key > best_key:
            best, best_key = sentence, key
    return shorten(best or _without_running(text, running), MAX_SENTENCE_CHARS)


def _labels(ctx: DemoContext, documents: Sequence[CitationDocument]) -> list[list[str]]:
    """Page labels per document/block when ``ctx.passages`` lines up with ``documents`` (else empty)."""
    grouped: list[list[str]] = []
    current: str | None = None
    for passage in ctx.passages:
        if passage.document_ref != current:
            grouped.append([])
            current = passage.document_ref
        grouped[-1].append(passage.page_label)
    if [len(g) for g in grouped] != [len(d.passages) for d in documents]:
        return [["" for _ in d.passages] for d in documents]
    return grouped


@register_qa
def answer(ctx: DemoContext, documents: list[CitationDocument], question: str) -> list[CitedTextBlock]:
    language = answer_language(ctx)
    texts = ANSWER_TEXTS[language]
    profile = "hu" if language == "hu" else INDIA_PROFILE
    query = raw_question(ctx, question)
    ranked = rank_blocks(documents, query, profile=profile)[:MAX_CITED_BLOCKS]
    if not ranked:
        return [CitedTextBlock(text=texts.no_answer, citations=[])]
    labels = _labels(ctx, documents)
    running = {
        index: running_lines(documents[index].passages) for index in {c.document_index for c in ranked}
    }
    blocks = [CitedTextBlock(text=texts.intro, citations=[])]
    for candidate in ranked:
        document = documents[candidate.document_index]
        passage = document.passages[candidate.block_index]
        label = labels[candidate.document_index][candidate.block_index]
        page_no = parse_page_label(label) if profile == INDIA_PROFILE else None
        if page_no is not None:  # the stored label is in the document's language; the answer has its own
            label = page_label(language, page_no)
        where = f"{document.title}, {label}" if label else document.title
        quote = best_sentence(passage, query, running[candidate.document_index], profile=profile)
        blocks.append(
            CitedTextBlock(
                text=f"{where}: {texts.open_quote}{quote}{texts.close_quote}",
                citations=[
                    RawCitation(
                        document_index=candidate.document_index,
                        start_block_index=candidate.block_index,
                        end_block_index=candidate.block_index + 1,
                        cited_text=passage,
                    )
                ],
            )
        )
        blocks.append(CitedTextBlock(text=PARAGRAPH_BREAK, citations=[]))
    blocks.append(CitedTextBlock(text=texts.closing, citations=[]))
    return blocks


__all__ = [
    "ANSWER_TEXTS",
    "CLOSING_TEXT",
    "HU_QUESTION_GLOSSARY",
    "INTRO_TEXT",
    "NO_ANSWER_TEXT",
    "PARAGRAPH_BREAK",
    "AnswerTexts",
    "answer",
    "answer_language",
    "best_sentence",
    "question_terms",
    "rank_blocks",
    "raw_question",
    "running_lines",
    "term_count",
    "terms",
]
