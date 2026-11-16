"""Passage selection, request-local refs and the escaped passage bundle (spec §8).

Flow for one AI call::

    selection = select_passages(
        db, case.id, budget_tokens=settings.ai_context_token_budget, firm_id=case.firm_id
    )
    bundle = render_bundle(selection)            # cached prompt block, byte-stable for identical selections
    ref_map = selection.ref_map()                # "S12" -> chunk/document/page (server side only)
    ...model output with {ref, quote} sources...
    verified = annotate(output.model_dump(), ref_map, selection.chunk_texts())

Security properties:

* the model only ever sees request-local refs (``D1``, ``S1``); database ids stay on the server and a ref the
  model invents simply does not resolve;
* every text and attribute value in the bundle is XML-escaped and stripped of control/bidi characters, so a
  document containing ``</passage><passage ref="S99">`` cannot forge bundle structure;
* nothing is silently dropped: when passages do not fit the token budget ``truncated`` is recorded and must be
  surfaced to the user (``context_info``), and so is the number of possible duplicates left out
  (``excluded_duplicates``: byte-identical copies whose original is in the case, :func:`duplicate_copies`).

Languages: words are :data:`verdictum.text.scripts.WORD_RE` tokens, so Hindi and Marathi words stay whole.
Hungarian and English focus terms keep their 6-letter prefix stems; Devanagari words are stemmed with
:func:`verdictum.text.lexicon.deva_stem` (digits folded to ASCII) and match passages by prefix. Case metadata
and citation contexts are labelled in Hungarian (``labels="hu"``) or English (``labels="en"``, the India
profile, whose prompt instructions are English).
"""

from __future__ import annotations

import html
import re
import uuid
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.ai.output_text import NOT_PROVIDED, MetadataLabels
from verdictum.ai.provider import CitationDocument, DemoContext, Passage, RawCitation
from verdictum.db import TENANT_KEY
from verdictum.models import Case, Chunk, Document, DocumentPage
from verdictum.services.ingestion import WARNING_DUPLICATE
from verdictum.text import scripts
from verdictum.text.lexicon import DEVA_STOPWORDS, deva_stem
from verdictum.text.scripts import WORD_RE, fold_search, grapheme_clusters

# Rough structural overhead of the bundle markup, in estimated tokens.
BUNDLE_OVERHEAD_TOKENS = 10
DOCUMENT_OVERHEAD_TOKENS = 25
PASSAGE_OVERHEAD_TOKENS = 12

_STEM_LENGTH = 6
_MAX_REF_LENGTH = 16
_PASSAGE_REF_RE = re.compile(r"^S[1-9][0-9]{0,6}$")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
# Zero-width characters, BOM and bidirectional overrides/isolates (written as code points on purpose).
INVISIBLE_CODEPOINTS: tuple[int, ...] = (
    0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF,  # zero-width space/non-joiner/joiner, word joiner, BOM
    0x202A, 0x202B, 0x202C, 0x202D, 0x202E,  # bidi embeddings/overrides
    0x2066, 0x2067, 0x2068, 0x2069,  # bidi isolates
)  # fmt: skip
_INVISIBLE = dict.fromkeys(INVISIBLE_CODEPOINTS, None)
_DEVANAGARI_RE = re.compile("[\u0900-\u097f]")
_STOPWORDS = frozenset(
    {
        # Hungarian function words (>= 3 letters; shorter tokens are ignored anyway)
        "hogy", "egy", "nem", "van", "volt", "lesz", "mint", "vagy", "csak", "már", "még", "meg", "ami",
        "aki", "amely", "amelyek", "ezt", "azt", "ezek", "azok", "itt", "ott", "ennek", "annak", "erre",
        "arra",
        "pedig", "illetve", "valamint", "továbbá", "szerint", "alapján", "között", "után", "előtt", "miatt",
        "kell", "lehet", "kérem", "kérdés", "milyen", "mikor", "hol", "miért", "hogyan", "mennyi", "mely",
        # English
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "what", "when", "which",
    }
)  # fmt: skip


# --------------------------------------------------------------------------- text helpers
def estimate_tokens(text: str) -> int:
    """Conservative token estimate (:func:`verdictum.text.scripts.estimate_tokens`): ``ceil(len / 3)`` for
    Latin text (Hungarian is token-dense), one token per Devanagari code point."""
    return scripts.estimate_tokens(text)


def clean_text(text: str) -> str:
    """Normalise newlines and remove control and invisible/bidi-override characters."""
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = value.translate(_INVISIBLE)
    return _CONTROL_RE.sub(" ", value)


def escape_xml(text: str, *, attribute: bool = False) -> str:
    """:func:`clean_text` + escape ``& < >`` (and quotes when ``attribute``) for the passage bundle."""
    return html.escape(clean_text(text), quote=attribute)


def document_kind(mime_type: str) -> str:
    mime = mime_type.lower()
    if mime == "application/pdf":
        return "pdf"
    if mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        return "docx"
    return "other"


# --------------------------------------------------------------------------- refs
def normalize_ref(ref: object) -> str | None:
    """Canonical passage ref (``"s 12"``, ``"[S12]"`` -> ``"S12"``) or ``None`` if it is not a passage ref."""
    if not isinstance(ref, str) or len(ref) > _MAX_REF_LENGTH:
        return None
    value = ref.strip().strip("[](){}<>\"'.,;:").replace(" ", "").upper()
    return value if _PASSAGE_REF_RE.fullmatch(value) else None


@dataclass(frozen=True)
class RefEntry:
    """Where a passage ref points (server side only)."""

    ref: str
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_ref: str
    filename: str
    page_no: int
    label: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "chunk_id": str(self.chunk_id),
            "document_id": str(self.document_id),
            "document_ref": self.document_ref,
            "filename": self.filename,
            "page_no": self.page_no,
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RefEntry:
        return cls(
            ref=str(data["ref"]),
            chunk_id=uuid.UUID(str(data["chunk_id"])),
            document_id=uuid.UUID(str(data["document_id"])),
            document_ref=str(data["document_ref"]),
            filename=str(data["filename"]),
            page_no=int(data["page_no"]),
            label=str(data["label"]),
        )


class RefMap(Mapping[str, RefEntry]):
    """Read-only mapping ``"S#" -> RefEntry``. Lookups normalise the ref (see :func:`normalize_ref`)."""

    def __init__(self, entries: Iterable[RefEntry]) -> None:
        self._entries: dict[str, RefEntry] = {}
        for entry in entries:
            key = normalize_ref(entry.ref)
            if key is None or key != entry.ref:
                raise ValueError(f"invalid passage ref {entry.ref!r}")
            if key in self._entries:
                raise ValueError(f"duplicate passage ref {key!r}")
            self._entries[key] = entry

    def __getitem__(self, ref: str) -> RefEntry:
        key = normalize_ref(ref)
        if key is None or key not in self._entries:
            raise KeyError(ref)
        return self._entries[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, ref: object) -> bool:
        key = normalize_ref(ref)
        return key is not None and key in self._entries

    def to_dict(self) -> dict[str, dict[str, Any]]:
        """JSON-safe form (e.g. to re-verify sources later without re-running the selection)."""
        return {ref: entry.to_dict() for ref, entry in self._entries.items()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Mapping[str, Any]]) -> RefMap:
        return cls(RefEntry.from_dict(value) for value in data.values())


# --------------------------------------------------------------------------- selection
@dataclass(frozen=True)
class SelectedPassage:
    ref: str
    document_ref: str
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    kind: str
    document_pages: int
    page_no: int
    page_label: str
    chunk_index: int
    text: str
    token_estimate: int


@dataclass
class PassageSelection:
    """The passages chosen for one AI call, in document order, with refs assigned.

    ``total`` counts the passages of the documents taken into account; ``excluded_duplicates`` is the number
    of documents left out as possible duplicates (:func:`duplicate_copies`), whose passages ``total`` does
    not count.
    """

    passages: list[SelectedPassage]
    total: int
    truncated: bool
    estimated_tokens: int
    excluded_duplicates: int = 0

    def ref_map(self) -> RefMap:
        return RefMap(
            RefEntry(
                ref=p.ref,
                chunk_id=p.chunk_id,
                document_id=p.document_id,
                document_ref=p.document_ref,
                filename=p.filename,
                page_no=p.page_no,
                label=p.page_label,
            )
            for p in self.passages
        )

    def chunk_texts(self) -> dict[uuid.UUID, str]:
        """``chunk_id -> text`` for :func:`verdictum.ai.verification.verify_source`."""
        return {p.chunk_id: p.text for p in self.passages}

    def context_info(self) -> dict[str, Any]:
        """The ``AnalysisRun.context_info`` JSON (also the Q&A answer's)."""
        return {
            "included_passages": len(self.passages),
            "total_passages": self.total,
            "truncated": self.truncated,
            "estimated_tokens": self.estimated_tokens,
            "excluded_duplicates": self.excluded_duplicates,
        }

    def document_refs(self) -> dict[str, uuid.UUID]:
        """``"D#" -> document id`` for the documents present in the selection."""
        return {p.document_ref: p.document_id for p in self.passages}

    def demo_passages(self) -> list[Passage]:
        return [
            Passage(
                ref=p.ref,
                document_ref=p.document_ref,
                filename=p.filename,
                page_label=p.page_label,
                text=p.text,
            )
            for p in self.passages
        ]


@dataclass
class _Candidate:
    order: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    kind: str
    document_pages: int
    page_no: int
    page_label: str
    chunk_index: int
    text: str
    cost: int
    first_of_document: bool


def _devanagari_stem(word: str) -> str | None:
    """Stem of a token that contains Devanagari (digits folded to ASCII), ``None`` for stopwords and
    one-cluster tokens."""
    if word in DEVA_STOPWORDS:
        return None
    folded = fold_search(word)
    if folded.isdigit():
        return folded if len(folded) >= 2 else None
    if grapheme_clusters(folded) < 2:
        return None
    return deva_stem(folded)


def _stems(text: str) -> Counter[str]:
    stems: Counter[str] = Counter()
    for word in WORD_RE.findall(text.casefold()):
        if _DEVANAGARI_RE.search(word):
            stem = _devanagari_stem(word)
            if stem is not None:
                stems[stem] += 1
            continue
        if word in _STOPWORDS:
            continue
        if word.isdigit():
            if len(word) >= 2:
                stems[word] += 1
            continue
        if len(word) >= 3:
            stems[word[:_STEM_LENGTH]] += 1
    return stems


def _relevance(candidate_stems: Counter[str], focus: set[str]) -> tuple[int, int]:
    """(matched focus stems, their occurrences). Latin stems match exactly (6-letter prefixes on both sides);
    a Devanagari stem matches every passage stem it is a prefix of, because :func:`deva_stem` strips one
    suffix only (the stem of a Marathi court word also finds its locative and genitive forms)."""
    matched = occurrences = 0
    for stem in focus:
        if _DEVANAGARI_RE.search(stem):
            count = sum(n for candidate, n in candidate_stems.items() if candidate.startswith(stem))
        else:
            count = candidate_stems.get(stem, 0)
        if count:
            matched += 1
            occurrences += count
    return matched, occurrences


def _resolve_firm_id(db: Session, firm_id: uuid.UUID | str | None) -> uuid.UUID | None:
    value = firm_id if firm_id is not None else db.info.get(TENANT_KEY)
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def duplicate_copies(db: Session, case_id: uuid.UUID, firm_id: uuid.UUID | None) -> set[uuid.UUID]:
    """The ready documents of the case that are left out of AI work as possible duplicates.

    A document is left out when it has the upload warning ``duplicate_document`` (the same SHA-256 as a
    document already in the case) and its original is still there: an older ready document of the case with
    the same SHA-256, by ``created_at`` and then id. The oldest ready document of a hash always counts, so a
    copy is taken in again once its original is deleted (or while the original is not ready).
    """
    stmt = (
        select(Document.id, Document.sha256, Document.warnings)
        .where(Document.case_id == case_id, Document.status == "ready")
        .order_by(Document.created_at, Document.id)
    )
    if firm_id is not None:
        stmt = stmt.where(Document.firm_id == firm_id)
    originals: set[str] = set()
    copies: set[uuid.UUID] = set()
    for row in db.execute(stmt):
        if row.sha256 not in originals:
            originals.add(row.sha256)
        elif WARNING_DUPLICATE in (row.warnings or ()):
            copies.add(row.id)
    return copies


def _load_candidates(
    db: Session, case_id: uuid.UUID, firm_id: uuid.UUID | None
) -> tuple[list[_Candidate], int]:
    """The citable passages of the case's ready documents in document order, and the number of documents with
    citable passages left out as possible duplicates (:func:`duplicate_copies`)."""
    copies = duplicate_copies(db, case_id, firm_id)
    stmt = (
        select(
            Chunk.id,
            Chunk.document_id,
            Chunk.page_no,
            Chunk.chunk_index,
            Chunk.text,
            Document.filename,
            Document.mime_type,
            Document.page_count,
            DocumentPage.label,
        )
        .join(Document, Document.id == Chunk.document_id)
        .join(DocumentPage, DocumentPage.id == Chunk.page_id)
        .where(Chunk.case_id == case_id, Document.case_id == case_id, Document.status == "ready")
        .order_by(Document.created_at, Document.id, Chunk.page_no, Chunk.chunk_index)
    )
    if firm_id is not None:
        stmt = stmt.where(Chunk.firm_id == firm_id, Document.firm_id == firm_id)
    candidates: list[_Candidate] = []
    seen_documents: set[uuid.UUID] = set()
    left_out: set[uuid.UUID] = set()
    for row in db.execute(stmt):
        text = row.text or ""
        if not clean_text(text).strip():
            continue  # nothing citable (empty / control characters only)
        if row.document_id in copies:
            left_out.add(row.document_id)
            continue
        first = row.document_id not in seen_documents
        seen_documents.add(row.document_id)
        candidates.append(
            _Candidate(
                order=len(candidates),
                chunk_id=row.id,
                document_id=row.document_id,
                filename=row.filename,
                kind=document_kind(row.mime_type),
                document_pages=row.page_count,
                page_no=row.page_no,
                page_label=row.label,
                chunk_index=row.chunk_index,
                text=text,
                cost=estimate_tokens(escape_xml(text)) + PASSAGE_OVERHEAD_TOKENS,
                first_of_document=first,
            )
        )
    return candidates, len(left_out)


def _document_cost(candidate: _Candidate) -> int:
    return DOCUMENT_OVERHEAD_TOKENS + estimate_tokens(candidate.filename)


def select_passages(
    db: Session,
    case_id: uuid.UUID,
    *,
    budget_tokens: int,
    focus_terms: Sequence[str] | None = None,
    firm_id: uuid.UUID | str | None = None,
) -> PassageSelection:
    """Choose the passages of ``case_id`` (ready documents only) that fit ``budget_tokens``.

    Everything fits -> all passages. Otherwise: each document's first passage is kept (in document order, as
    long as the budget allows), the remaining passages are ranked by lexical relevance to ``focus_terms``
    (ties and no focus terms -> document order) and added while they fit; the result is restored to document
    order and ``truncated`` is set. ``firm_id`` (default: the session's tenant, ``db.info["firm_id"]``) adds a
    tenant filter as defence in depth — callers must still authorise access to the case themselves.

    Possible duplicates whose original is still in the case are left out first (:func:`duplicate_copies`), so
    a copy is neither paid for again nor cited instead of its original; ``excluded_duplicates`` counts them.
    """
    if budget_tokens <= 0:
        raise ValueError("budget_tokens must be positive")
    candidates, excluded = _load_candidates(db, case_id, _resolve_firm_id(db, firm_id))
    total = len(candidates)

    full_cost = BUNDLE_OVERHEAD_TOKENS
    seen: set[uuid.UUID] = set()
    for candidate in candidates:
        if candidate.document_id not in seen:
            seen.add(candidate.document_id)
            full_cost += _document_cost(candidate)
        full_cost += candidate.cost

    if full_cost <= budget_tokens:
        return _finalize(candidates, total=total, truncated=False, estimated=full_cost, excluded=excluded)

    chosen: list[_Candidate] = []
    included_documents: set[uuid.UUID] = set()
    used = BUNDLE_OVERHEAD_TOKENS

    def try_add(candidate: _Candidate) -> None:
        nonlocal used
        extra = candidate.cost
        if candidate.document_id not in included_documents:
            extra += _document_cost(candidate)
        if used + extra <= budget_tokens:
            used += extra
            chosen.append(candidate)
            included_documents.add(candidate.document_id)

    for candidate in candidates:
        if candidate.first_of_document:
            try_add(candidate)

    focus: set[str] = set()
    for term in focus_terms or ():
        focus.update(_stems(term))
    rest = [c for c in candidates if not c.first_of_document]
    if focus:
        scores = {c.order: _relevance(_stems(c.text), focus) for c in rest}
        rest.sort(key=lambda c: (-scores[c.order][0], -scores[c.order][1], c.order))
    for candidate in rest:
        try_add(candidate)

    chosen.sort(key=lambda c: c.order)
    return _finalize(chosen, total=total, truncated=True, estimated=used, excluded=excluded)


def _finalize(
    chosen: list[_Candidate], *, total: int, truncated: bool, estimated: int, excluded: int
) -> PassageSelection:
    document_refs: dict[uuid.UUID, str] = {}
    passages: list[SelectedPassage] = []
    for index, candidate in enumerate(chosen, start=1):
        doc_ref = document_refs.setdefault(candidate.document_id, f"D{len(document_refs) + 1}")
        passages.append(
            SelectedPassage(
                ref=f"S{index}",
                document_ref=doc_ref,
                chunk_id=candidate.chunk_id,
                document_id=candidate.document_id,
                filename=candidate.filename,
                kind=candidate.kind,
                document_pages=candidate.document_pages,
                page_no=candidate.page_no,
                page_label=candidate.page_label,
                chunk_index=candidate.chunk_index,
                text=candidate.text,
                token_estimate=candidate.cost,
            )
        )
    return PassageSelection(
        passages=passages,
        total=total,
        truncated=truncated,
        estimated_tokens=estimated,
        excluded_duplicates=excluded,
    )


def selection_record(selection: PassageSelection) -> dict[str, Any]:
    """A small JSON record of ``selection`` (chunk id and document ref per passage, in ref order) from which
    :func:`restore_selection` rebuilds the same refs later, e.g. when a batch result arrives hours after its
    request was built and the case's documents may have changed in between."""
    return {
        "passages": [[str(p.chunk_id), p.document_ref] for p in selection.passages],
        "total": selection.total,
        "truncated": selection.truncated,
        "estimated_tokens": selection.estimated_tokens,
        "excluded_duplicates": selection.excluded_duplicates,
    }


def restore_selection(
    db: Session, case_id: uuid.UUID, record: Mapping[str, Any], *, firm_id: uuid.UUID | str | None = None
) -> PassageSelection:
    """The selection of :func:`selection_record` with the refs it had (``S<n>``: the n-th recorded passage).

    The texts are read again from the case's ``ready`` documents (tenant-filtered like
    :func:`select_passages`). A passage whose chunk no longer exists (document deleted or processed again) is
    left out, so its ref no longer resolves and a source citing it is not verified; the other refs keep their
    numbers.
    """
    raw = record.get("passages") if isinstance(record, Mapping) else None
    entries: list[tuple[int, uuid.UUID, str]] = []
    for index, item in enumerate(raw if isinstance(raw, list) else [], start=1):
        try:
            chunk_id, document_ref = uuid.UUID(str(item[0])), str(item[1])
        except (TypeError, ValueError, IndexError):
            continue
        entries.append((index, chunk_id, document_ref))
    rows: dict[uuid.UUID, Any] = {}
    if entries:
        stmt = (
            select(
                Chunk.id,
                Chunk.document_id,
                Chunk.page_no,
                Chunk.chunk_index,
                Chunk.text,
                Document.filename,
                Document.mime_type,
                Document.page_count,
                DocumentPage.label,
            )
            .join(Document, Document.id == Chunk.document_id)
            .join(DocumentPage, DocumentPage.id == Chunk.page_id)
            .where(
                Chunk.id.in_([chunk_id for _, chunk_id, _ in entries]),
                Chunk.case_id == case_id,
                Document.case_id == case_id,
                Document.status == "ready",
            )
        )
        tenant = _resolve_firm_id(db, firm_id)
        if tenant is not None:
            stmt = stmt.where(Chunk.firm_id == tenant, Document.firm_id == tenant)
        rows = {row.id: row for row in db.execute(stmt)}
    passages: list[SelectedPassage] = []
    for index, chunk_id, document_ref in entries:
        row = rows.get(chunk_id)
        if row is None:
            continue
        text = row.text or ""
        passages.append(
            SelectedPassage(
                ref=f"S{index}",
                document_ref=document_ref,
                chunk_id=row.id,
                document_id=row.document_id,
                filename=row.filename,
                kind=document_kind(row.mime_type),
                document_pages=row.page_count,
                page_no=row.page_no,
                page_label=row.label,
                chunk_index=row.chunk_index,
                text=text,
                token_estimate=estimate_tokens(escape_xml(text)) + PASSAGE_OVERHEAD_TOKENS,
            )
        )

    def as_int(value: object) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0

    return PassageSelection(
        passages=passages,
        total=as_int(record.get("total")),
        truncated=record.get("truncated") is True,
        estimated_tokens=as_int(record.get("estimated_tokens")),
        excluded_duplicates=as_int(record.get("excluded_duplicates")),  # 0 for a record from before FU-36
    )


# --------------------------------------------------------------------------- rendering
def render_bundle(selection: PassageSelection) -> str:
    """The ``<case_documents>`` block (deterministic for a given selection, so it caches across calls)."""
    lines = ["<case_documents>"]
    current: str | None = None
    for passage in selection.passages:
        if passage.document_ref != current:
            if current is not None:
                lines.append("</document>")
            current = passage.document_ref
            lines.append(
                f'<document ref="{passage.document_ref}"'
                f' filename="{escape_xml(passage.filename, attribute=True)}"'
                f' kind="{passage.kind}" pages="{int(passage.document_pages)}">'
            )
        lines.append(
            f'<passage ref="{passage.ref}" page="{escape_xml(passage.page_label, attribute=True)}">'
            f"{escape_xml(passage.text)}</passage>"
        )
    if current is not None:
        lines.append("</document>")
    lines.append("</case_documents>")
    return "\n".join(lines)


def context_note(selection: PassageSelection) -> str:
    """A one-line note for the step prompts' ``$context_note`` placeholder."""
    if selection.total == 0:
        return "The case has no processed documents; there are no passages to cite."
    if selection.truncated:
        return (
            f"Only {len(selection.passages)} of {selection.total} passages fit into this request (each "
            "document's opening passage plus the most relevant ones). The documents shown may be incomplete."
        )
    return f"All {selection.total} passages of the case documents are included."


# --------------------------------------------------------------------------- case metadata
def case_metadata(
    case: Case, *, case_type_label: str | None = None, procedural_stage_label: str | None = None
) -> dict[str, str]:
    """Case fields used in prompts and :class:`DemoContext` (empty strings for missing values)."""
    return {
        "title": case.title,
        "reference_no": case.reference_no or "",
        "case_type": case_type_label or case.case_type,
        "procedural_stage": procedural_stage_label or case.procedural_stage,
        "client_name": case.client_name or "",
        "opposing_party": case.opposing_party or "",
        "description": (case.description or "")[:4000],
    }


# Line labels of the case metadata block per label language (languages.ProfileSpec.metadata_labels); an empty
# field is written as output_text.NOT_PROVIDED.
_METADATA_LABELS: Final[Mapping[MetadataLabels, tuple[tuple[str, str], ...]]] = {
    "hu": (
        ("title", "Ügy"),
        ("reference_no", "Ügyszám"),
        ("case_type", "Ügytípus"),
        ("procedural_stage", "Eljárási szakasz"),
        ("client_name", "Ügyfél (akit képviselünk)"),
        ("opposing_party", "Ellenérdekű fél"),
        ("description", "Az ügy leírása"),
    ),
    "en": (
        ("title", "Case"),
        ("reference_no", "Reference no."),
        ("case_type", "Case type"),
        ("procedural_stage", "Procedural stage"),
        ("client_name", "Client (whom we represent)"),
        ("opposing_party", "Opposing party"),
        ("description", "Case description"),
    ),
}


def format_case_metadata(meta: Mapping[str, Any], *, labels: MetadataLabels = "hu") -> str:
    """Render :func:`case_metadata` as labelled lines (raw — :meth:`Prompt.render` escapes it).

    ``labels``: ``"hu"`` (Hungarian profile, as before) or ``"en"`` (India profile: English labels, because
    its prompt instructions are English; the values stay as stored).
    """
    empty = NOT_PROVIDED[labels]
    lines = []
    for key, label in _METADATA_LABELS[labels]:
        value = str(meta.get(key) or "").strip()
        lines.append(f"{label}: {value if value else empty}")
    return "\n".join(lines)


def demo_context(
    selection: PassageSelection,
    *,
    case: Mapping[str, Any] | None = None,
    extras: Mapping[str, Any] | None = None,
) -> DemoContext:
    return DemoContext(passages=selection.demo_passages(), case=dict(case or {}), extras=dict(extras or {}))


# --------------------------------------------------------------------------- citations (Q&A)
@dataclass(frozen=True)
class CitationIndex:
    """Maps API citation locations back to passages: ``documents[document_index][block_index]``."""

    documents: tuple[tuple[RefEntry, ...], ...]

    def entries_for(self, citation: RawCitation) -> list[RefEntry]:
        """Passages covered by ``citation`` (empty if its indexes are outside the request)."""
        if not 0 <= citation.document_index < len(self.documents):
            return []
        blocks = self.documents[citation.document_index]
        start, end = citation.start_block_index, citation.end_block_index
        if not 0 <= start < end <= len(blocks):
            return []
        return list(blocks[start:end])


def citation_document_context(passage: SelectedPassage, *, labels: MetadataLabels = "hu") -> str:
    """The ``context`` of a citation document: which case document it is, its kind and page count."""
    pages = passage.document_pages
    if labels == "en":
        unit = "page" if pages == 1 else "pages"
        return f"Case document {passage.document_ref} ({passage.kind}, {pages} {unit})."
    return f"Az ügy {passage.document_ref} jelű dokumentuma ({passage.kind}, {pages} oldal)."


def build_citation_documents(
    selection: PassageSelection, *, labels: MetadataLabels = "hu"
) -> tuple[list[CitationDocument], CitationIndex]:
    """One :class:`CitationDocument` per selected document (one content block per passage) + its index.

    ``labels`` is the language of each document's context line (see :func:`format_case_metadata`).
    """
    documents: list[CitationDocument] = []
    index: list[tuple[RefEntry, ...]] = []
    ref_map = selection.ref_map()
    current: str | None = None
    texts: list[str] = []
    entries: list[RefEntry] = []
    head: SelectedPassage | None = None

    def flush() -> None:
        if head is None:
            return
        documents.append(
            CitationDocument(
                title=clean_text(head.filename)[:200],
                context=citation_document_context(head, labels=labels),
                passages=list(texts),
            )
        )
        index.append(tuple(entries))

    for passage in selection.passages:
        if passage.document_ref != current:
            flush()
            current, head, texts, entries = passage.document_ref, passage, [], []
        texts.append(clean_text(passage.text))
        entries.append(ref_map[passage.ref])
    flush()
    return documents, CitationIndex(documents=tuple(index))
