"""JSON-schema description overrides for India-profile firms (design D14).

The output models in :mod:`verdictum.ai.schemas` stay single classes with one validation; only the field
descriptions the model reads differ per legal profile. ``IN_DESCRIPTION_OVERRIDES`` maps a schema title (the
class name, which is the root ``title`` or the ``$defs`` key in ``anthropic.transform_schema(Model)``) and a
property name to the description that replaces the Hungarian wording for ``legal_profile == "in"``. The key
:data:`OBJECT_DESCRIPTION` (not a valid field name) replaces the description of the object itself (from the
class docstring). The HU schema is never touched.

It replaces every description that mentions Hungarian, HUF, Ptk., the ``[[HIÁNYZÓ: …]]`` marker or Hungarian
examples, and a few neutral ones whose examples do not fit Indian documents (dates written day first, Indian
identifiers, quotes in Devanagari). Free text is written "in the output language"; the step prompt names
it. The Hindi and Marathi role words and markers are machine-written and need native review; statutory
examples are "verify" items like everything else in the India pack.
"""

from __future__ import annotations

from typing import Final

# The override key for an object's own ``description`` (the root model's or a ``$defs`` entry's docstring).
OBJECT_DESCRIPTION: Final = "$description"

IN_DESCRIPTION_OVERRIDES: Final[dict[str, dict[str, str]]] = {
    # ------------------------------------------------------------------ common
    "SourceRef": {
        "quote": (
            "Verbatim excerpt copied character-for-character from that passage, in its original language and "
            "script (keep spelling, Devanagari vowel signs and conjuncts, the digits as written, amounts and "
            "punctuation; do not translate, transliterate, paraphrase or join separate passages). Choose the "
            "shortest contiguous excerpt that proves the statement, at most 300 characters."
        ),
    },
    # ------------------------------------------------------------------ step 1: facts
    "Party": {
        "role": (
            "Role in the matter, in the output language, e.g. complainant, accused, plaintiff, defendant, "
            "petitioner, respondent, applicant, drawer, payee, drawee bank, advocate, witness (Hindi e.g. "
            "परिवादी, अभियुक्त, वादी, प्रतिवादी; Marathi e.g. फिर्यादी, आरोपी, वादी, प्रतिवादी)."
        ),
        "details": (
            "Identifying details found in the documents (address, CIN, GSTIN or PAN, bank and branch, "
            "authorised signatory or representative). Empty string if none."
        ),
    },
    "TimelineEvent": {
        "date": (
            'Date of the event as ISO "YYYY-MM-DD", or "YYYY-MM" / "YYYY" when only that is known; empty '
            "string "
            "when the documents give no date. Indian documents write dates day first (dd.mm.yyyy or "
            "dd/mm/yyyy), sometimes with Devanagari digits or Hindi/Marathi month names."
        ),
        "description": "What happened, in one or two sentences in the output language.",
    },
    "Amount": {
        "amount": (
            "The amount exactly as written in the document, including the lakh/crore grouping and the digits "
            'used, e.g. "₹ 2,35,000/-", "Rs. 12,50,000.00" or "२,३५,०००".'
        ),
        "currency": 'ISO currency code (INR, USD, EUR, …); "INR" for ₹, Rs., रु., रुपये or रुपए.',
        "description": (
            "What the amount is (invoice amount, cheque amount, payment or part payment, interest, charges, "
            "compensation, claimed sum, …) and whether GST or other tax is included if stated, in the output "
            "language."
        ),
    },
    "DocumentOverview": {
        "doc_type": (
            "Document type in the output language, e.g. legal notice, reply notice, cheque return memo, "
            "goods receipt, invoice, statement of account, complaint, plaint, written statement, affidavit, "
            "FIR, court order, correspondence."
        ),
        "summary": "One or two sentences in the output language on what the document contains.",
    },
    "FactsOutput": {
        OBJECT_DESCRIPTION: "Step 1 — the factual picture of the case, as the documents show it.",
        "case_summary": (
            "5-10 sentences in the output language: who is in dispute with whom, about what, and the "
            "procedural status. Only what the documents support; mark uncertainty."
        ),
        "open_questions": (
            "Facts an advocate needs that the documents do not answer, and contradictions to clarify (in the "
            "output language)."
        ),
    },
    # ------------------------------------------------------------------ step 2: legal issues
    "Point": {
        "text": "One argument or consideration, in the output language.",
    },
    "Issue": {
        "title": "Short title of the legal issue, in the output language.",
        "legal_basis": (
            'Applicable provisions, e.g. "NI Act s.138", "CPC Order XXXVII r.2", "BNSS s.480 (formerly CrPC '
            's.437)". Only provisions you are confident exist and apply; add " (to be verified)" when unsure '
            '(Hindi output " (सत्यापन आवश्यक)", Marathi output " (पडताळणी आवश्यक)"). Empty list if none can '
            "be "
            "named reliably."
        ),
        "evidence_needed": (
            "Evidence that would strengthen the position or is still missing (in the output language)."
        ),
    },
    "IssuesOutput": {
        "overall_assessment": (
            "Summary of the legal position in the output language, clearly labelled as a preliminary "
            "assessment."
        ),
    },
    # ------------------------------------------------------------------ step 3: evidence review
    "MissingEvidence": {
        "description": "The missing evidence, in the output language.",
    },
    "Contradiction": {
        "description": "The contradiction between documents or statements, in the output language.",
    },
    # ------------------------------------------------------------------ drafting
    "DraftParagraph": {
        "text": (
            "The paragraph in the formal legal style of Indian practice, in the output language. Where a "
            "needed fact is not in the documents, write a placeholder [[MISSING: short description]] instead "
            "of inventing it."
        ),
        "needs_review": (
            "True if the paragraph contains a [[MISSING: …]] placeholder, relies on an assumption, uncertain "
            "legal citation or conflicting documents, or states a fact without a source."
        ),
        "review_note": (
            "Short note in the output language for the reviewing advocate explaining what to check; null if "
            "none."
        ),
    },
    "DraftSectionOutput": {
        "missing_information": (
            "Every fact the section needs that the documents do not contain (one line each in the output "
            "language, matching the [[MISSING: …]] placeholders)."
        ),
    },
}
"""``{schema title: {property name or OBJECT_DESCRIPTION: description}}`` applied by the provider for
India-profile firms only."""

__all__ = ["IN_DESCRIPTION_OVERRIDES", "OBJECT_DESCRIPTION"]
