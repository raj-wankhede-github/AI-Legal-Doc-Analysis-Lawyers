"""Demo question answering with citations (keyword overlap over the cited documents).

Deterministic and offline: the question is reduced to content-word stems (6-character prefixes, Hungarian
stopwords removed), every passage block of the request is scored by how many distinct question stems it
contains, and the best three blocks (above a minimum overlap) are cited — one :class:`CitedTextBlock` per
cited passage, each with a short Hungarian lead-in and the most relevant sentence of that passage. Citations
index straight into the ``documents`` of the request (block granularity, like the Claude API's
``content_block_location`` citations, whose ``cited_text`` is the full block text).

When nothing in the documents matches, the answer says so explicitly and carries no citations.
"""

from __future__ import annotations

import html
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from verdictum.ai.demo import register_qa
from verdictum.ai.demo.analysis import sentence_spans, shorten
from verdictum.ai.provider import CitationDocument, CitedTextBlock, DemoContext, RawCitation

NO_ANSWER_TEXT = "A feltöltött dokumentumok alapján erre nem található válasz."
INTRO_TEXT = "A kérdéshez a következő szöveghelyek kapcsolódnak:\n\n"
CLOSING_TEXT = "A válasz demó módban, kulcsszavas egyezéssel készült."
MAX_CITED_BLOCKS = 3
STEM_LENGTH = 6
MAX_SENTENCE_CHARS = 280

_WORD_RE = re.compile(r"\w+")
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


def terms(text: str) -> Counter[str]:
    """Content-word stems of ``text`` (numbers of 2+ digits are kept whole)."""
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


def _required_overlap(question_terms: Counter[str]) -> int:
    return 1 if len(question_terms) <= 2 else 2


def rank_blocks(documents: Sequence[CitationDocument], question: str) -> list[_Candidate]:
    """Blocks with enough overlap with ``question``: most distinct question terms first, then the densest
    match (matched occurrences per word, so a focused paragraph beats a long page), then document order."""
    wanted = terms(question)
    if not wanted:
        return []
    required = _required_overlap(wanted)
    candidates: list[_Candidate] = []
    for document_index, document in enumerate(documents):
        for block_index, text in enumerate(document.passages):
            found = terms(text)
            matched = [stem for stem in wanted if stem in found]
            if len(matched) >= required:
                words = max(1, len(_WORD_RE.findall(text)))
                density = sum(found[stem] for stem in matched) / words
                candidates.append(_Candidate(document_index, block_index, len(matched), density))
    candidates.sort(key=lambda c: (-c.distinct, -c.density, c.document_index, c.block_index))
    return candidates


def best_sentence(text: str, question: str) -> str:
    """The sentence of ``text`` sharing the most question stems (first one on ties), shortened."""
    wanted = terms(question)
    best = ""
    best_score = -1
    for start, end in sentence_spans(text):
        sentence = text[start:end]
        found = terms(sentence)
        score = sum(1 for stem in wanted if stem in found)
        if score > best_score:
            best, best_score = sentence, score
    return shorten(best or text, MAX_SENTENCE_CHARS)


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
    query = raw_question(ctx, question)
    ranked = rank_blocks(documents, query)[:MAX_CITED_BLOCKS]
    if not ranked:
        return [CitedTextBlock(text=NO_ANSWER_TEXT, citations=[])]
    labels = _labels(ctx, documents)
    blocks = [CitedTextBlock(text=INTRO_TEXT, citations=[])]
    for candidate in ranked:
        document = documents[candidate.document_index]
        passage = document.passages[candidate.block_index]
        label = labels[candidate.document_index][candidate.block_index]
        where = f"{document.title}, {label}" if label else document.title
        blocks.append(
            CitedTextBlock(
                text=f"{where}: „{best_sentence(passage, query)}”\n\n",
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
    blocks.append(CitedTextBlock(text=CLOSING_TEXT, citations=[]))
    return blocks


__all__ = [
    "CLOSING_TEXT",
    "INTRO_TEXT",
    "NO_ANSWER_TEXT",
    "answer",
    "best_sentence",
    "rank_blocks",
    "raw_question",
    "terms",
]
