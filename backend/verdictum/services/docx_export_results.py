"""Editable Word (DOCX) export of an analysis run and of a case's questions and answers (follow-up FU-34).

Both use the page setup of :mod:`verdictum.services.docx_export`: A4, Calibri body text, Cambria headings, the
firm name in the page header and the review notice with the page number in the footer.

* **Analysis run** (:func:`build_analysis_docx`): the step's name as the title; the case, its reference
  number, who ran it and when, the model and prompt version and the export date; the notice "AI-generated
  content must be reviewed by a lawyer"; the lawyer's guidance of the run, the source-verification counts, a
  note when the analysis saw only part of the passages, and the number of statements that cite a document
  deleted since the run. Then every section of the step in the order of the screen. Each statement with
  sources is followed by its support status (supported by source, quote to verify, no source) and one line
  per source: ``file · location – “quote” ✓ verified``, plus "Document deleted" when the source's document is
  no longer in the case.
* **Questions and answers** (:func:`build_qa_docx`): every exchange of the case, oldest first: the question
  with who asked it and when, the answer with superscript citation numbers (parts without a citation are
  underlined with dots when the answer has uncited content, as on the screen) and its numbered sources
  ``1. file · location``, numbered as the screen numbers them.

Everything inserted is untrusted text (model output, document quotes, file names, questions, the lawyer's
guidance, user names): it is written as plain runs after removing characters XML 1.0 cannot carry
(:func:`~verdictum.services.docx_export.xml_safe`); nothing is evaluated as a template. Core properties carry
the title, the case title and the firm name, never e-mail addresses.

Language: the language the AI wrote the result in, as the pipeline chooses it
(:func:`verdictum.services.analysis.language_context`: Hungarian for a Hungarian-profile firm, the case
language for an India-profile firm, English when the profile does not offer it). The texts of
:data:`RESULT_LABELS` are the interface's own texts of the analysis and Q&A tabs in that language, so the
file reads like the screen; the Hindi and Marathi ones are machine-written and need native review (verify).
The Word language, the complex-script font and the quotation marks are those of the draft export in the same
language (:data:`~verdictum.services.docx_export.EXPORT_LABELS`).
"""

from __future__ import annotations

import io
import re
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any, Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from docx import Document as new_document
from docx.document import Document
from docx.enum.text import WD_UNDERLINE
from docx.shared import Mm, Pt, RGBColor
from docx.text.paragraph import Paragraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.languages import MONTH_NAMES, is_content_language, profile_spec
from verdictum.models import AnalysisRun, Case, Firm, QAExchange
from verdictum.models import Document as CaseDocument
from verdictum.services.docx_export import (
    MARKER_RED,
    MUTED,
    NAVY,
    ExportLabels,
    _export_date,
    _header_footer,
    _labelled,
    _notice,
    _setup,
    _text_runs,
    attachment_disposition,
    display_label,
    export_labels,
    filename_stems,
    xml_safe,
)
from verdictum.services.templates import format_date
from verdictum.timeutils import ensure_utc

SUPPORTED_GREEN: Final = RGBColor(0x1E, 0x7B, 0x34)
UNVERIFIED_ORANGE: Final = RGBColor(0xB3, 0x5C, 0x00)
SUPPORT_COLORS: Final = {
    "supported": SUPPORTED_GREEN,
    "unverified": UNVERIFIED_ORANGE,
    "no_source": MARKER_RED,
}
SUPPORT_MARKS: Final = {"supported": "✓", "unverified": "⚠", "no_source": "✗"}
SUPPORTS: Final = ("supported", "unverified", "no_source")
PRIORITY_RANK: Final = {"high": 0, "medium": 1, "low": 2}
# ASCII file-name stems when a title has none (a Devanagari title): the stems of the English titles.
ANALYSIS_FILENAME_FALLBACKS: Final = {"facts": "facts", "issues": "legal_issues", "evidence": "evidence"}
QA_FILENAME_FALLBACK: Final = "questions_and_answers"


@dataclass(frozen=True)
class ResultLabels:
    """Every fixed text of the analysis and Q&A exports in one output language.

    Format fields: ``run_by`` {name} {time}; ``model`` {model}; ``prompt`` {version}; ``review`` {total}
    {supported} {unverified} {no_source}; ``truncated`` and ``qa_truncated`` {included} {total};
    ``deleted_sources`` {statements}; ``why_needed`` {reason}; ``question`` {n}; ``source_line`` {number}
    {filename} {page}.
    """

    notice: str
    unknown_user: str
    run_by: str
    model: str
    prompt: str
    guidance: str
    review: str
    review_empty: str
    truncated: str
    deleted_sources: str
    support: Mapping[str, str]
    deleted: str
    analysis_title: str
    steps: Mapping[str, str]
    none: str
    # step 1: facts
    summary: str
    parties: str
    party_details: str
    timeline: str
    unknown_date: str
    amounts: str
    currency_huf: str
    claims: str
    claims_hint: str
    unknown_claimant: str
    documents: str
    open_questions: str
    # step 2: legal issues
    overall: str
    issues: str
    strength: Mapping[str, str]
    legal_basis: str
    legal_basis_hint: str
    supporting: str
    counter: str
    evidence_needed: str
    issues_none: str
    issues_empty: str
    # step 3: evidence
    missing: str
    why_needed: str
    priority: Mapping[str, str]
    no_missing: str
    contradictions: str
    no_contradictions: str
    items: str
    assessment: str
    gap: str
    recommended: str
    statuses: Mapping[str, str]
    no_items: str
    # questions and answers
    qa_title: str
    question: str
    answer: str
    sources: str
    source_line: str
    no_answer: str
    uncited_notice: str
    uncited_legend: str
    qa_truncated: str
    no_questions: str


# Per output language: the interface texts of the analysis, Q&A and common bundles
# (frontend/src/i18n/locales/<language>/), checked by test_docx_export_results.py. ``question`` is the only
# text of the export alone. The Hindi and Marathi texts are machine-written and need native review (verify).
RESULT_LABELS: Final[dict[str, ResultLabels]] = {
    "hu": ResultLabels(
        notice="Az MI által generált tartalom ügyvédi felülvizsgálatot igényel.",
        unknown_user="Ismeretlen felhasználó",
        run_by="Futtatta: {name}, {time}",
        model="Modell: {model}",
        prompt="Prompt: {version}",
        guidance="Ehhez a futtatáshoz megadott ügyvédi iránymutatás",
        review=(
            "Forrásellenőrzés: {total} állításból {supported} forrással alátámasztva, {unverified} "
            "ellenőrizendő, {no_source} forrás nélkül"
        ),
        review_empty="Forrásellenőrzés: Az eredmény nem tartalmaz forrással alátámasztandó állítást.",
        truncated=(
            "Részleges elemzés: Az elemzés {included}/{total} szakaszt vett figyelembe. Az iratok terjedelme "
            "meghaladta az egy elemzésben feldolgozható mennyiséget, ezért a kimaradt szakaszokban szereplő "
            "tények hiányozhatnak az eredményből."
        ),
        deleted_sources=(
            "A futtatás óta az ügyből törölt dokumentumra hivatkozó állítások: {statements}. Ezek "
            "forrásainál csak a tárolt idézet látható, a hivatkozott szakaszok már nem léteznek."
        ),
        support={
            "supported": "Forrással alátámasztva",
            "unverified": "Ellenőrizendő idézet",
            "no_source": "Nincs forrás",
        },
        deleted="Dokumentum törölve",
        analysis_title="MI-elemzés",
        steps={"facts": "Tények és felek", "issues": "Jogi kérdések", "evidence": "Bizonyítékok és hiányok"},
        none="Az elemzés ebben a részben nem talált adatot.",
        summary="Az ügy összefoglalása",
        parties="Felek és érintettek",
        party_details="Azonosító adatok",
        timeline="Események időrendje",
        unknown_date="Ismeretlen időpont",
        amounts="Releváns összegek",
        currency_huf="Ft",
        claims="A felek állításai és követelései",
        claims_hint="A felek előadása – nem megállapított tény.",
        unknown_claimant="Meg nem nevezett fél",
        documents="Iratok áttekintése",
        open_questions="Nyitott kérdések",
        overall="Előzetes jogi értékelés",
        issues="Jogi kérdések",
        strength={
            "strong": "Erős pozíció",
            "moderate": "Közepes pozíció",
            "weak": "Gyenge pozíció",
            "unclear": "Bizonytalan",
        },
        legal_basis="Jogszabályi háttér",
        legal_basis_hint="A megjelölt jogszabályhelyeket minden esetben ellenőrizze.",
        supporting="Az ügyfél pozícióját erősítő érvek",
        counter="Lehetséges ellenérvek",
        evidence_needed="Szükséges bizonyítékok",
        issues_none="Nincs ilyen tétel.",
        issues_empty="Az elemzés nem azonosított jogi kérdést.",
        missing="Hiányzó bizonyítékok",
        why_needed="Miért szükséges: {reason}",
        priority={"high": "Magas prioritás", "medium": "Közepes prioritás", "low": "Alacsony prioritás"},
        no_missing="Az elemzés nem jelzett hiányzó bizonyítékot.",
        contradictions="Ellentmondások",
        no_contradictions="Az elemzés nem talált ellentmondást az iratok között.",
        items="Állítások és bizonyítottságuk",
        assessment="Értékelés",
        gap="Hiányosság",
        recommended="Javasolt bizonyíték",
        statuses={
            "supported": "Alátámasztott",
            "partially_supported": "Részben alátámasztott",
            "unsupported": "Nem alátámasztott",
            "contradicted": "Ellentmondásos",
        },
        no_items="Az elemzés nem értékelt állítást.",
        qa_title="Kérdések és válaszok",
        question="{n}. kérdés",
        answer="Válasz",
        sources="Források",
        source_line="{number}. {filename} · {page}",
        no_answer="A válasz nem tartalmaz szöveget.",
        uncited_notice="A válasz egyes részei nem hivatkoznak forrásra — ellenőrizze.",
        uncited_legend="A forrásmegjelölés nélküli részeket pontozott aláhúzás jelöli.",
        qa_truncated=(
            "A válasz az ügy {total} iratszakaszából {included} szakasz alapján készült; a többi szakasz nem "
            "került a modell elé."
        ),
        no_questions="Még nem tettek fel kérdést ebben az ügyben",
    ),
    "en": ResultLabels(
        notice="AI-generated content must be reviewed by a lawyer.",
        unknown_user="Unknown user",
        run_by="Run by {name}, {time}",
        model="Model: {model}",
        prompt="Prompt: {version}",
        guidance="Lawyer's guidance given for this run",
        review=(
            "Source verification: Of {total} statements: {supported} backed by sources, {unverified} to be "
            "checked, {no_source} without a source"
        ),
        review_empty="Source verification: The result contains no statement that requires a source.",
        truncated=(
            "Partial analysis: The analysis took {included}/{total} passages into account. The documents "
            "exceeded the amount that can be processed in one analysis, so facts contained only in the "
            "omitted passages may be missing from the result."
        ),
        deleted_sources=(
            "Statements that cite a document deleted from the case since this run: {statements}. Their "
            "sources show only the stored quote; the cited passages no longer exist."
        ),
        support={
            "supported": "Supported by source",
            "unverified": "Quote to verify",
            "no_source": "No source",
        },
        deleted="Document deleted",
        analysis_title="AI analysis",
        steps={"facts": "Facts and parties", "issues": "Legal issues", "evidence": "Evidence and gaps"},
        none="The analysis found no data for this section.",
        summary="Case summary",
        parties="Parties and persons involved",
        party_details="Identifying details",
        timeline="Chronology of events",
        unknown_date="Unknown date",
        amounts="Relevant amounts",
        currency_huf="HUF",
        claims="Assertions and claims of the parties",
        claims_hint="What the parties assert – not established facts.",
        unknown_claimant="Unnamed party",
        documents="Document overview",
        open_questions="Open questions",
        overall="Preliminary legal assessment",
        issues="Legal issues",
        strength={
            "strong": "Strong position",
            "moderate": "Moderate position",
            "weak": "Weak position",
            "unclear": "Unclear",
        },
        legal_basis="Legal basis",
        legal_basis_hint="Always verify the cited provisions.",
        supporting="Arguments supporting the client",
        counter="Possible counter-arguments",
        evidence_needed="Evidence needed",
        issues_none="None.",
        issues_empty="The analysis did not identify any legal issue.",
        missing="Missing evidence",
        why_needed="Why it is needed: {reason}",
        priority={"high": "High priority", "medium": "Medium priority", "low": "Low priority"},
        no_missing="The analysis did not report any missing evidence.",
        contradictions="Contradictions",
        no_contradictions="The analysis found no contradictions between the documents.",
        items="Assertions and their support",
        assessment="Assessment",
        gap="Gap",
        recommended="Recommended evidence",
        statuses={
            "supported": "Supported",
            "partially_supported": "Partially supported",
            "unsupported": "Unsupported",
            "contradicted": "Contradicted",
        },
        no_items="The analysis did not assess any assertion.",
        qa_title="Questions and answers",
        question="Question {n}",
        answer="Answer",
        sources="Sources",
        source_line="{number}. {filename} · {page}",
        no_answer="The answer contains no text.",
        uncited_notice="Parts of the answer do not cite a source — please verify.",
        uncited_legend="Parts without a source citation are marked with a dotted underline.",
        qa_truncated=(
            "The answer is based on {included} of the case's {total} document passages; the other passages "
            "were not shown to the model."
        ),
        no_questions="No questions have been asked in this case yet",
    ),
    "hi": ResultLabels(
        notice="AI द्वारा तैयार की गई सामग्री की समीक्षा एक अधिवक्ता द्वारा की जानी आवश्यक है।",
        unknown_user="अज्ञात उपयोगकर्ता",
        run_by="{name} द्वारा चलाया गया, {time}",
        model="मॉडल: {model}",
        prompt="प्रॉम्प्ट: {version}",
        guidance="इस रन के लिए दिया गया अधिवक्ता का मार्गदर्शन",
        review=(
            "स्रोत सत्यापन: {total} कथनों में से: {supported} स्रोतों द्वारा समर्थित, {unverified} जाँचने योग्य, "
            "{no_source} बिना स्रोत"
        ),
        review_empty="स्रोत सत्यापन: परिणाम में ऐसा कोई कथन नहीं है जिसके लिए स्रोत आवश्यक हो।",
        truncated=(
            "आंशिक विश्लेषण: विश्लेषण में {included}/{total} अंशों को ध्यान में रखा गया। दस्तावेज़ एक विश्लेषण में "
            "प्रोसेस की जा सकने वाली मात्रा से अधिक थे, इसलिए जो तथ्य केवल छोड़े गए अंशों में हैं वे परिणाम में अनुपलब्ध हो "
            "सकते हैं।"
        ),
        deleted_sources=(
            "इस विश्लेषण के बाद मामले से हटाए गए दस्तावेज़ का हवाला देने वाले कथन: {statements}। इनके स्रोतों में केवल "
            "सहेजा गया उद्धरण दिखता है; उल्लिखित अंश अब मौजूद नहीं हैं।"
        ),
        support={
            "supported": "स्रोत द्वारा समर्थित",
            "unverified": "उद्धरण सत्यापित करें",
            "no_source": "कोई स्रोत नहीं",
        },
        deleted="दस्तावेज़ हटाया गया",
        analysis_title="AI विश्लेषण",
        steps={"facts": "तथ्य और पक्षकार", "issues": "विधिक मुद्दे", "evidence": "साक्ष्य और कमियाँ"},
        none="विश्लेषण को इस खंड के लिए कोई डेटा नहीं मिला।",
        summary="मामले का सारांश",
        parties="पक्षकार और संबंधित व्यक्ति",
        party_details="पहचान संबंधी विवरण",
        timeline="घटनाओं का कालक्रम",
        unknown_date="अज्ञात तिथि",
        amounts="प्रासंगिक राशियाँ",
        currency_huf="HUF",
        claims="पक्षकारों के कथन और दावे",
        claims_hint="पक्षकार जो कहते हैं – स्थापित तथ्य नहीं।",
        unknown_claimant="अनाम पक्षकार",
        documents="दस्तावेज़ों का अवलोकन",
        open_questions="खुले प्रश्न",
        overall="प्रारंभिक विधिक आकलन",
        issues="विधिक मुद्दे",
        strength={
            "strong": "मज़बूत स्थिति",
            "moderate": "मध्यम स्थिति",
            "weak": "कमज़ोर स्थिति",
            "unclear": "अस्पष्ट",
        },
        legal_basis="विधिक आधार",
        legal_basis_hint="उल्लिखित प्रावधानों को हमेशा सत्यापित करें।",
        supporting="मुवक्किल के पक्ष में तर्क",
        counter="संभावित प्रतितर्क",
        evidence_needed="आवश्यक साक्ष्य",
        issues_none="कोई नहीं।",
        issues_empty="विश्लेषण ने किसी विधिक मुद्दे की पहचान नहीं की।",
        missing="अनुपलब्ध साक्ष्य",
        why_needed="यह क्यों आवश्यक है: {reason}",
        priority={"high": "उच्च प्राथमिकता", "medium": "मध्यम प्राथमिकता", "low": "निम्न प्राथमिकता"},
        no_missing="विश्लेषण ने किसी अनुपलब्ध साक्ष्य की सूचना नहीं दी।",
        contradictions="विरोधाभास",
        no_contradictions="विश्लेषण को दस्तावेज़ों के बीच कोई विरोधाभास नहीं मिला।",
        items="कथन और उनका समर्थन",
        assessment="आकलन",
        gap="कमी",
        recommended="अनुशंसित साक्ष्य",
        statuses={
            "supported": "समर्थित",
            "partially_supported": "आंशिक रूप से समर्थित",
            "unsupported": "असमर्थित",
            "contradicted": "खंडित",
        },
        no_items="विश्लेषण ने किसी कथन का आकलन नहीं किया।",
        qa_title="प्रश्न और उत्तर",
        question="प्रश्न {n}",
        answer="उत्तर",
        sources="स्रोत",
        source_line="{number}. {filename} · {page}",
        no_answer="उत्तर में कोई पाठ नहीं है।",
        uncited_notice="उत्तर के कुछ भागों में स्रोत का उल्लेख नहीं है — कृपया सत्यापित करें।",
        uncited_legend="बिना स्रोत उल्लेख वाले भाग बिंदुदार रेखांकन से चिह्नित हैं।",
        qa_truncated=(
            "उत्तर मामले के {total} दस्तावेज़ अंशों में से {included} पर आधारित है; अन्य अंश मॉडल को नहीं दिखाए गए।"
        ),
        no_questions="इस मामले में अभी तक कोई प्रश्न नहीं पूछा गया है",
    ),
    "mr": ResultLabels(
        notice="AI-निर्मित मजकुराची वकिलांकडून तपासणी आवश्यक आहे.",
        unknown_user="अज्ञात वापरकर्ता",
        run_by="{name} यांनी चालवले, {time}",
        model="मॉडेल: {model}",
        prompt="प्रॉम्प्ट: {version}",
        guidance="या वेळी दिलेले वकिलांचे मार्गदर्शन",
        review=(
            "स्रोत पडताळणी: {total} विधानांपैकी: {supported} स्रोतांनी समर्थित, {unverified} तपासायची, "
            "{no_source} स्रोताविना"
        ),
        review_empty="स्रोत पडताळणी: निकालात स्रोत आवश्यक असलेले कोणतेही विधान नाही.",
        truncated=(
            "अंशतः विश्लेषण: विश्लेषणात {included}/{total} उतारे विचारात घेतले. दस्तऐवज एका विश्लेषणात प्रक्रिया करता "
            "येणाऱ्या मर्यादेपेक्षा जास्त होते, त्यामुळे केवळ वगळलेल्या उताऱ्यांत असलेली तथ्ये निकालातून सुटू शकतात."
        ),
        deleted_sources=(
            "या विश्लेषणानंतर प्रकरणातून हटवलेल्या दस्तऐवजाचा संदर्भ देणारी विधाने: {statements}. यांच्या स्रोतांत "
            "फक्त जतन केलेले उद्धरण दिसते; संदर्भित उतारे आता अस्तित्वात नाहीत."
        ),
        support={"supported": "स्रोताने समर्थित", "unverified": "उद्धरण तपासायचे", "no_source": "स्रोत नाही"},
        deleted="दस्तऐवज हटवला",
        analysis_title="AI विश्लेषण",
        steps={"facts": "तथ्ये आणि पक्षकार", "issues": "कायदेशीर मुद्दे", "evidence": "पुरावे आणि उणिवा"},
        none="विश्लेषणाला या विभागासाठी कोणताही डेटा आढळला नाही.",
        summary="प्रकरणाचा सारांश",
        parties="पक्षकार आणि संबंधित व्यक्ती",
        party_details="ओळखीचा तपशील",
        timeline="घटनांचा कालक्रम",
        unknown_date="अज्ञात तारीख",
        amounts="संबंधित रक्कम",
        currency_huf="HUF",
        claims="पक्षकारांची प्रतिपादने आणि दावे",
        claims_hint="पक्षकार काय प्रतिपादन करतात – सिद्ध तथ्ये नव्हेत.",
        unknown_claimant="अनामिक पक्षकार",
        documents="दस्तऐवजांचा आढावा",
        open_questions="अनुत्तरित प्रश्न",
        overall="प्राथमिक कायदेशीर मूल्यमापन",
        issues="कायदेशीर मुद्दे",
        strength={
            "strong": "भक्कम बाजू",
            "moderate": "मध्यम बाजू",
            "weak": "कमकुवत बाजू",
            "unclear": "अस्पष्ट",
        },
        legal_basis="कायदेशीर आधार",
        legal_basis_hint="उद्धृत तरतुदी नेहमी पडताळून पाहा.",
        supporting="अशिलाच्या बाजूचे युक्तिवाद",
        counter="संभाव्य प्रतियुक्तिवाद",
        evidence_needed="आवश्यक पुरावे",
        issues_none="काहीही नाही.",
        issues_empty="विश्लेषणात कोणताही कायदेशीर मुद्दा ओळखला गेला नाही.",
        missing="अनुपलब्ध पुरावे",
        why_needed="का आवश्यक आहे: {reason}",
        priority={"high": "उच्च प्राधान्य", "medium": "मध्यम प्राधान्य", "low": "कमी प्राधान्य"},
        no_missing="विश्लेषणात कोणताही अनुपलब्ध पुरावा नोंदवलेला नाही.",
        contradictions="विसंगती",
        no_contradictions="विश्लेषणाला दस्तऐवजांमध्ये कोणतीही विसंगती आढळली नाही.",
        items="प्रतिपादने आणि त्यांचा आधार",
        assessment="मूल्यमापन",
        gap="उणीव",
        recommended="शिफारस केलेले पुरावे",
        statuses={
            "supported": "समर्थित",
            "partially_supported": "अंशतः समर्थित",
            "unsupported": "असमर्थित",
            "contradicted": "विरोधाभासी",
        },
        no_items="विश्लेषणात कोणत्याही प्रतिपादनाचे मूल्यमापन झाले नाही.",
        qa_title="प्रश्नोत्तरे",
        question="प्रश्न {n}",
        answer="उत्तर",
        sources="स्रोत",
        source_line="{number}. {filename} · {page}",
        no_answer="उत्तरात कोणताही मजकूर नाही.",
        uncited_notice="उत्तराच्या काही भागांना स्रोत-संदर्भ नाही — कृपया ते पडताळून पाहा.",
        uncited_legend="स्रोत-संदर्भ नसलेले भाग ठिपक्यांच्या अधोरेखनाने दाखवले आहेत.",
        qa_truncated=(
            "हे उत्तर प्रकरणाच्या {total} पैकी {included} दस्तऐवज-उताऱ्यांवर आधारित आहे; इतर उतारे मॉडेलला दाखवले गेले "
            "नाहीत."
        ),
        no_questions="या प्रकरणात अद्याप कोणताही प्रश्न विचारलेला नाही",
    ),
}


def result_labels(language: str) -> ResultLabels:
    """The export texts of ``language`` (English for a language without its own texts)."""
    return RESULT_LABELS.get(language, RESULT_LABELS["en"])


def _language(language: str) -> str:
    """``language`` if the exports have texts for it, else English."""
    return language if language in RESULT_LABELS else "en"


# --------------------------------------------------------------------------- queries
def case_document_ids(db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID) -> set[str]:
    """Ids (as strings) of the documents the case has now: a cited document missing from them was deleted."""
    rows = db.scalars(
        select(CaseDocument.id).where(CaseDocument.firm_id == firm_id, CaseDocument.case_id == case_id)
    )
    return {str(document_id) for document_id in rows}


# --------------------------------------------------------------------------- filenames
def analysis_disposition(case_title: str, step: str, language: str) -> str:
    """``Content-Disposition`` of an analysis export: ``<case title>_<step title>.docx``."""
    labels = result_labels(language)
    name = labels.steps.get(step, step)
    return _disposition(case_title, name, ANALYSIS_FILENAME_FALLBACKS.get(step, "analysis"))


def qa_disposition(case_title: str, language: str) -> str:
    """``Content-Disposition`` of a Q&A export: ``<case title>_<Q&A title>.docx``."""
    return _disposition(case_title, result_labels(language).qa_title, QA_FILENAME_FALLBACK)


def _disposition(case_title: str, name: str, fallback: str) -> str:
    case_ascii, case_utf8 = filename_stems(case_title, "")
    name_ascii, name_utf8 = filename_stems(name, fallback)
    ascii_name = "_".join(part for part in (case_ascii, name_ascii) if part)
    utf8_name = "_".join(part for part in (case_utf8, name_utf8) if part)
    return attachment_disposition(f"{ascii_name}.docx", f"{utf8_name}.docx")


# --------------------------------------------------------------------------- formatting
_ISO_PARTIAL_DATE_RE = re.compile(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?")


def event_date(value: Any, precision: Any, language: str) -> str | None:
    """A timeline date in ``language`` honouring its precision (``2026-07-14`` → "14 July 2026",
    ``2026-07`` → "July 2026", ``2026`` → "2026"; in Hungarian "2026. július 14.", "2026. július"), as the
    screen shows it (``formatEventDate``). Text that is not an ISO (partial) date stays as written; ``None``
    when there is no date at all."""
    raw = xml_safe(value).strip()
    if not raw or precision == "unknown":
        return raw or None
    match = _ISO_PARTIAL_DATE_RE.fullmatch(raw)
    if match is None:
        return raw
    year = int(match.group(1))
    month = int(match.group(2)) if match.group(2) else None
    day = int(match.group(3)) if match.group(3) else None
    if year < 1000 or (month is not None and not 1 <= month <= 12):
        return raw
    if precision == "day" and month is not None and day is not None:
        try:
            return format_date(date(year, month, day), language)
        except ValueError:  # e.g. 2026-02-31
            return raw
    if precision != "year" and month is not None:
        months = MONTH_NAMES[language] if is_content_language(language) else MONTH_NAMES["hu"]
        name = months[month - 1]
        return f"{year}. {name}" if language == "hu" else f"{name} {year}"
    return str(year)


def local_datetime(firm: Firm, value: datetime, language: str) -> str:
    """``value`` as a date and time in the firm's legal timezone: "2026. március 2. 10:15" (Hungarian),
    "2 March 2026, 10:15" (other languages)."""
    moment = ensure_utc(value)
    with suppress(ZoneInfoNotFoundError):  # tzdata missing on the host: UTC
        moment = moment.astimezone(ZoneInfo(profile_spec(firm.legal_profile).timezone))
    day = format_date(moment.date(), language)
    separator = " " if language == "hu" else ", "
    return f"{day}{separator}{moment:%H:%M}"


# --------------------------------------------------------------------------- building blocks
def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _mappings(value: Any) -> list[Mapping[str, Any]]:
    return [item for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [text for text in (xml_safe(item).strip() for item in value if isinstance(item, str)) if text]


def _text(value: Any) -> str:
    return xml_safe(value).strip() if isinstance(value, str) else ""


def _int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _support(item: Mapping[str, Any]) -> str:
    support = item.get("support")
    return support if support in SUPPORTS else "no_source"


def is_deleted_source(source: Mapping[str, Any], document_ids: Collection[str]) -> bool:
    """The source points to a passage of a document that is no longer in the case (as on the screen)."""
    document_id = source.get("document_id")
    return bool(source.get("chunk_id")) and bool(document_id) and str(document_id) not in document_ids


def sourced_items(step: str, result: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Every statement of a result that carries sources (the ones the review counts)."""
    if step == "facts":
        return [
            item
            for key in ("parties", "timeline", "amounts", "claims")
            for item in _mappings(result.get(key))
        ]
    if step == "issues":
        return [
            point
            for issue in _mappings(result.get("issues"))
            for key in ("supporting_points", "counter_arguments")
            for point in _mappings(issue.get(key))
        ]
    if step == "evidence":
        return [item for key in ("items", "contradictions") for item in _mappings(result.get(key))]
    return []


def _paragraph(document: Document, *, space_after: float = 4, indent: float | None = None) -> Paragraph:
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(space_after)
    if indent is not None:
        paragraph.paragraph_format.left_indent = Mm(indent)
    return paragraph


def _muted(document: Document, text: str, *, italic: bool = False, space_after: float = 4) -> Paragraph:
    paragraph = _paragraph(document, space_after=space_after)
    run = paragraph.add_run(xml_safe(text))
    run.font.size = Pt(9)
    run.font.color.rgb = MUTED
    run.italic = italic
    return paragraph


def _none(document: Document, text: str) -> None:
    _muted(document, text, italic=True)


def _lead(document: Document, lead: str, text: str, *, separator: str = " – ") -> Paragraph:
    """A statement: a bold lead (a name, date or amount) followed by its text, both untrusted."""
    paragraph = _paragraph(document, space_after=2)
    if lead:
        paragraph.add_run(xml_safe(lead)).bold = True
        if text:
            paragraph.add_run(separator)
    if text:
        _text_runs(paragraph, text, highlight=False)
    return paragraph


def _statement(document: Document, text: str) -> None:
    paragraph = _paragraph(document, space_after=2)
    _text_runs(paragraph, text, highlight=False)


def _bold_label(document: Document, text: str) -> None:
    paragraph = _paragraph(document, space_after=2)
    paragraph.paragraph_format.space_before = Pt(4)
    paragraph.add_run(text).bold = True


def _bullets(document: Document, items: Iterable[str]) -> None:
    for item in items:
        paragraph = document.add_paragraph(style="List Bullet")
        _text_runs(paragraph, item, highlight=False)


@dataclass(frozen=True)
class _Context:
    language: str
    labels: ResultLabels
    export: ExportLabels
    document_ids: Collection[str]


def _sources(document: Document, item: Mapping[str, Any], ctx: _Context) -> None:
    """The support status of a statement and one line per source ("file · location – “quote” ✓ verified")."""
    support = _support(item)
    line = _paragraph(document, space_after=2, indent=5)
    run = line.add_run(f"{SUPPORT_MARKS[support]} {ctx.labels.support[support]}")
    run.bold = True
    run.font.size = Pt(9)
    run.font.color.rgb = SUPPORT_COLORS[support]
    for source in _mappings(item.get("sources")):
        line = _paragraph(document, space_after=2, indent=8)
        if source.get("chunk_id"):
            filename = xml_safe(source.get("filename")).strip()
            location = display_label(xml_safe(source.get("label")).strip() or None, ctx.language)
            where = " · ".join(part for part in (filename, location) if part) or "–"
        else:  # a ref that was not among the passages of the request
            where = ctx.export.unknown_source.format(ref=xml_safe(source.get("ref")))
        quote = _text(source.get("quote"))
        text = line.add_run(f"{where} – {ctx.export.quote_open}{quote}{ctx.export.quote_close} ")
        text.font.size = Pt(9)
        text.font.color.rgb = MUTED
        verified = source.get("verified") is True
        mark = line.add_run(ctx.export.verified if verified else ctx.export.unverified)
        mark.font.size = Pt(9)
        mark.bold = True
        mark.font.color.rgb = SUPPORTED_GREEN if verified else UNVERIFIED_ORANGE
        if is_deleted_source(source, ctx.document_ids):
            deleted = line.add_run(f" · {ctx.labels.deleted}")
            deleted.font.size = Pt(9)
            deleted.bold = True
            deleted.font.color.rgb = MARKER_RED
    line.paragraph_format.space_after = Pt(8)


def _text_or_none(document: Document, text: str, none: str) -> None:
    if text:
        _statement(document, text)
    else:
        _none(document, none)


# --------------------------------------------------------------------------- analysis steps
def _facts(document: Document, result: Mapping[str, Any], ctx: _Context) -> None:
    labels = ctx.labels
    document.add_heading(labels.summary, level=1)
    _text_or_none(document, _text(result.get("case_summary")), labels.none)

    document.add_heading(labels.parties, level=1)
    parties = _mappings(result.get("parties"))
    for party in parties:
        paragraph = _lead(document, _text(party.get("name")), _text(party.get("role")))
        details = _text(party.get("details"))
        if details:
            paragraph.add_run().add_break()
            paragraph.add_run(f"{labels.party_details}: ").italic = True
            _text_runs(paragraph, details, highlight=False)
        _sources(document, party, ctx)
    if not parties:
        _none(document, labels.none)

    document.add_heading(labels.timeline, level=1)
    events = _mappings(result.get("timeline"))
    for event in events:
        when = event_date(event.get("date"), event.get("date_precision"), ctx.language) or labels.unknown_date
        _lead(document, when, _text(event.get("description")))
        _sources(document, event, ctx)
    if not events:
        _none(document, labels.none)

    document.add_heading(labels.amounts, level=1)
    amounts = _mappings(result.get("amounts"))
    for amount in amounts:
        currency = _text(amount.get("currency"))
        currency = labels.currency_huf if currency.upper() == "HUF" else currency
        figure = " ".join(part for part in (_text(amount.get("amount")), currency) if part)
        _lead(document, figure, _text(amount.get("description")))
        _sources(document, amount, ctx)
    if not amounts:
        _none(document, labels.none)

    document.add_heading(labels.claims, level=1)
    _muted(document, labels.claims_hint, italic=True)
    claims = _mappings(result.get("claims"))
    for claim in claims:
        claimant = _text(claim.get("claimant")) or labels.unknown_claimant
        _lead(document, claimant, _text(claim.get("description")), separator=": ")
        _sources(document, claim, ctx)
    if not claims:
        _none(document, labels.none)

    document.add_heading(labels.documents, level=1)
    overview = _mappings(result.get("documents"))
    for entry in overview:
        doc_type = _text(entry.get("doc_type"))
        summary = _text(entry.get("summary"))
        text = f"{doc_type}: {summary}" if doc_type and summary else doc_type or summary
        _lead(document, _text(entry.get("document_ref")) or "—", text)
    if not overview:
        _none(document, labels.none)

    document.add_heading(labels.open_questions, level=1)
    questions = _strings(result.get("open_questions"))
    _bullets(document, questions)
    if not questions:
        _none(document, labels.none)


def _points(document: Document, title: str, points: list[Mapping[str, Any]], ctx: _Context) -> None:
    _bold_label(document, title)
    for point in points:
        _statement(document, _text(point.get("text")))
        _sources(document, point, ctx)
    if not points:
        _none(document, ctx.labels.issues_none)


def _issues(document: Document, result: Mapping[str, Any], ctx: _Context) -> None:
    labels = ctx.labels
    document.add_heading(labels.overall, level=1)
    _text_or_none(document, _text(result.get("overall_assessment")), labels.none)

    document.add_heading(labels.issues, level=1)
    issues = _mappings(result.get("issues"))
    if not issues:
        _none(document, labels.issues_empty)
    for number, issue in enumerate(issues, start=1):
        document.add_heading(f"{number}. {_text(issue.get('title'))}".rstrip(), level=2)
        strength = issue.get("position_strength")
        strength_label = labels.strength.get(strength) if isinstance(strength, str) else None
        if strength_label:
            _paragraph(document, space_after=2).add_run(strength_label).bold = True
        description = _text(issue.get("description"))
        if description:
            _statement(document, description)
        _bold_label(document, labels.legal_basis)
        bases = _strings(issue.get("legal_basis"))
        _bullets(document, bases)
        if not bases:
            _none(document, labels.issues_none)
        _muted(document, labels.legal_basis_hint, italic=True)
        _points(document, labels.supporting, _mappings(issue.get("supporting_points")), ctx)
        _points(document, labels.counter, _mappings(issue.get("counter_arguments")), ctx)
        _bold_label(document, labels.evidence_needed)
        needed = _strings(issue.get("evidence_needed"))
        _bullets(document, needed)
        if not needed:
            _none(document, labels.issues_none)


def _evidence(document: Document, result: Mapping[str, Any], ctx: _Context) -> None:
    labels = ctx.labels
    document.add_heading(labels.missing, level=1)
    missing = sorted(
        _mappings(result.get("missing_evidence")),
        key=lambda item: PRIORITY_RANK.get(str(item.get("priority")), len(PRIORITY_RANK)),
    )  # stable: the model's order within a priority
    for item in missing:
        priority = item.get("priority")
        priority_label = labels.priority.get(priority) if isinstance(priority, str) else None
        paragraph = _lead(document, priority_label or "", _text(item.get("description")), separator=": ")
        reason = _text(item.get("why_needed"))
        if reason:
            paragraph.add_run().add_break()
            paragraph.add_run(labels.why_needed.format(reason=reason)).italic = True
    if not missing:
        _none(document, labels.no_missing)

    document.add_heading(labels.contradictions, level=1)
    contradictions = _mappings(result.get("contradictions"))
    for contradiction in contradictions:
        _statement(document, _text(contradiction.get("description")))
        _sources(document, contradiction, ctx)
    if not contradictions:
        _none(document, labels.no_contradictions)

    document.add_heading(labels.items, level=1)
    items = _mappings(result.get("items"))
    for item in items:
        paragraph = _paragraph(document, space_after=2)
        _text_runs(paragraph, _text(item.get("claim")), highlight=False)
        status = item.get("status")
        status_label = labels.statuses.get(status) if isinstance(status, str) else None
        details = [(labels.assessment, status_label or "")]
        details += [
            (labels.gap, _text(item.get("gap"))),
            (labels.recommended, _text(item.get("recommended_evidence"))),
        ]
        for label, value in details:
            if value:
                paragraph.add_run().add_break()
                paragraph.add_run(f"{label}: ").italic = True
                _text_runs(paragraph, value, highlight=False)
        _sources(document, item, ctx)
    if not items:
        _none(document, labels.no_items)


STEP_WRITERS: Final = {"facts": _facts, "issues": _issues, "evidence": _evidence}


# --------------------------------------------------------------------------- document parts
def _title_block(document: Document, *, title: str, case: Case, ctx: _Context) -> None:
    document.add_paragraph(xml_safe(title), style="Title")
    _labelled(document, ctx.export.case, case.title)
    _labelled(document, ctx.export.reference, case.reference_no or "–")


def _exported_line(document: Document, firm: Firm, exported_at: datetime, ctx: _Context) -> None:
    _labelled(document, ctx.export.exported, _export_date(firm, exported_at, ctx.language))


def _core_properties(
    document: Document,
    *,
    title: str,
    category: str,
    case: Case,
    firm: Firm,
    exported_at: datetime,
    ctx: _Context,
) -> None:
    props = document.core_properties
    props.title = xml_safe(title)[:255]
    props.subject = xml_safe(case.title)[:255]
    props.author = xml_safe(firm.name)[:255]
    props.last_modified_by = xml_safe(firm.name)[:255]
    props.comments = ctx.labels.notice
    props.keywords = ""
    props.category = f"Verdictum – {category}"
    props.content_status = ""
    props.language = ctx.export.complex_script_tag or ctx.export.language_tag
    props.identifier = ""
    props.version = ""
    props.revision = 1
    stamp = exported_at.replace(tzinfo=None, microsecond=0)
    props.created = stamp
    props.modified = stamp


def _new_document(firm: Firm, ctx: _Context) -> Document:
    document = new_document()
    _setup(document, ctx.export)
    # The footer carries the notice of the analysis and Q&A tabs, not the one of drafts.
    _header_footer(document, firm.name, replace(ctx.export, notice=ctx.labels.notice))
    return document


def _save(document: Document) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _context(language: str, document_ids: Collection[str]) -> _Context:
    code = _language(language)
    return _Context(
        language=code, labels=RESULT_LABELS[code], export=export_labels(code), document_ids=document_ids
    )


# --------------------------------------------------------------------------- analysis run
def build_analysis_docx(
    *,
    run: AnalysisRun,
    case: Case,
    firm: Firm,
    run_by: str | None,
    language: str,
    document_ids: Collection[str],
    exported_at: datetime,
) -> bytes:
    """Render the result of ``run`` (a succeeded run) as an editable DOCX in ``language``.

    ``run_by`` is the full name of the user who ran it; ``document_ids`` the ids of the case's documents now
    (:func:`case_document_ids`).
    """
    ctx = _context(language, document_ids)
    labels = ctx.labels
    result = _mapping(run.result)
    title = labels.steps.get(run.step, run.step)
    document = _new_document(firm, ctx)
    _title_block(document, title=title, case=case, ctx=ctx)
    when = local_datetime(firm, run.completed_at or run.created_at, ctx.language)
    _paragraph(document, space_after=2).add_run(
        labels.run_by.format(name=xml_safe(run_by).strip() or labels.unknown_user, time=when)
    )
    provenance = [labels.model.format(model=xml_safe(run.model))] if run.model else []
    if run.prompt_version:
        provenance.append(labels.prompt.format(version=xml_safe(run.prompt_version)))
    if provenance:
        _paragraph(document, space_after=2).add_run(" · ".join(provenance))
    _exported_line(document, firm, exported_at, ctx)
    _notice(document, labels.notice, space_after=12)

    instructions = _text(run.instructions)
    if instructions:
        paragraph = _paragraph(document, space_after=8)
        paragraph.add_run(f"{labels.guidance}: ").bold = True
        _text_runs(paragraph, instructions, highlight=False)
    review = _mapping(result.get("review"))
    total = _int(review.get("items_total"))
    if total:
        counts = {key: _int(review.get(key)) for key in SUPPORTS}
        _muted(document, labels.review.format(total=total, **counts))
    else:
        _muted(document, labels.review_empty)
    context_info = _mapping(run.context_info)
    if context_info.get("truncated") is True:
        included, passages = (
            _int(context_info.get("included_passages")),
            _int(context_info.get("total_passages")),
        )
        _muted(document, labels.truncated.format(included=included, total=passages))
    deleted = sum(
        1
        for item in sourced_items(run.step, result)
        if any(is_deleted_source(source, document_ids) for source in _mappings(item.get("sources")))
    )
    if deleted:
        _muted(document, labels.deleted_sources.format(statements=deleted))

    writer = STEP_WRITERS.get(run.step)
    if writer is not None:
        writer(document, result, ctx)
    _core_properties(
        document,
        title=f"{title} – {case.title}",
        category=labels.analysis_title,
        case=case,
        firm=firm,
        exported_at=exported_at,
        ctx=ctx,
    )
    return _save(document)


# --------------------------------------------------------------------------- questions and answers
@dataclass(frozen=True)
class NumberedCitation:
    number: int
    citation: Mapping[str, Any]


def number_citations(
    blocks: Sequence[Mapping[str, Any]],
) -> tuple[list[list[NumberedCitation]], list[NumberedCitation]]:
    """Footnote numbers of an answer's citations, as the screen numbers them (``numberCitations``): in order
    of first appearance; the same passage and cited text keeps its number; a block never shows a number twice.
    Returns the numbered citations of each block and the distinct sources in number order."""
    numbers: dict[tuple[str, str], int] = {}
    sources: list[NumberedCitation] = []
    per_block: list[list[NumberedCitation]] = []
    for block in blocks:
        seen: set[int] = set()
        numbered: list[NumberedCitation] = []
        for citation in _mappings(block.get("citations")):
            key = (str(citation.get("chunk_id")), str(citation.get("cited_text")))
            number = numbers.get(key)
            if number is None:
                number = len(sources) + 1
                numbers[key] = number
                sources.append(NumberedCitation(number, citation))
            if number not in seen:
                seen.add(number)
                numbered.append(NumberedCitation(number, citation))
        per_block.append(numbered)
    return per_block, sources


_PARAGRAPH_BREAK_RE = re.compile(r"\n[^\S\n]*\n\s*")


def _whitespace(document: Document, paragraph: Paragraph, whitespace: str) -> Paragraph:
    """Apply the whitespace between two answer blocks: a blank line starts a new paragraph, a line break
    breaks the line, anything else is one space. Returns the paragraph to write on."""
    if whitespace.count("\n") >= 2:
        return _paragraph(document)
    if "\n" in whitespace:
        paragraph.add_run().add_break()
    elif whitespace:
        paragraph.add_run(" ")
    return paragraph


def _answer(
    document: Document, blocks: Sequence[Mapping[str, Any]], *, flag_uncited: bool
) -> list[NumberedCitation]:
    """The answer text: paragraphs at blank lines, each block followed by its citation numbers (superscript);
    a block without citations is underlined with dots when ``flag_uncited``. Returns the numbered sources."""
    per_block, sources = number_citations(blocks)
    paragraph = _paragraph(document)
    pending = ""  # trailing whitespace of the blocks before, applied when more text follows
    for block, citations in zip(blocks, per_block, strict=True):
        text = xml_safe(block.get("text"))
        body = text.rstrip()
        if not body and not citations:
            pending += text
            continue
        paragraph = _whitespace(document, paragraph, pending)
        pending = text[len(body) :]
        uncited = flag_uncited and not citations
        for index, part in enumerate(_PARAGRAPH_BREAK_RE.split(body)):
            if index:
                paragraph = _paragraph(document)
            for run in _text_runs(paragraph, part, highlight=False) if part else []:
                if uncited:
                    run.font.underline = WD_UNDERLINE.DOTTED
        for citation in citations:
            marker = paragraph.add_run(f"[{citation.number}]")
            marker.font.superscript = True
            marker.font.color.rgb = NAVY
    return sources


def _exchange(
    document: Document,
    *,
    number: int,
    exchange: QAExchange,
    asked_by: str | None,
    firm: Firm,
    ctx: _Context,
) -> None:
    labels = ctx.labels
    document.add_heading(labels.question.format(n=number), level=1)
    when = local_datetime(firm, exchange.created_at, ctx.language)
    _muted(document, f"{xml_safe(asked_by).strip() or labels.unknown_user}, {when}", space_after=2)
    question = _paragraph(document)
    for run in _text_runs(question, xml_safe(exchange.question).strip(), highlight=False):
        run.bold = True

    _bold_label(document, labels.answer)
    answer = _mapping(exchange.answer)
    blocks = _mappings(answer.get("blocks"))
    if any(_text(block.get("text")) for block in blocks):
        sources = _answer(document, blocks, flag_uncited=exchange.has_uncited_content)
    else:
        sources = []
        _none(document, labels.no_answer)
    context_info = _mapping(answer.get("context_info"))
    if context_info.get("truncated") is True:
        included, passages = (
            _int(context_info.get("included_passages")),
            _int(context_info.get("total_passages")),
        )
        _muted(document, labels.qa_truncated.format(included=included, total=passages))
    if exchange.has_uncited_content:
        notice = _paragraph(document, space_after=2)
        run = notice.add_run(f"⚠ {labels.uncited_notice}")
        run.bold = True
        run.font.size = Pt(9)
        run.font.color.rgb = UNVERIFIED_ORANGE
        _muted(document, labels.uncited_legend)
    if sources:
        _bold_label(document, labels.sources)
        for numbered in sources:
            citation = numbered.citation
            line = _paragraph(document, space_after=2, indent=5)
            page = display_label(xml_safe(citation.get("label")).strip() or None, ctx.language)
            text = labels.source_line.format(
                number=numbered.number,
                filename=xml_safe(citation.get("filename")).strip() or "—",
                page=page or "—",
            )
            run = line.add_run(text)
            run.font.size = Pt(9)
            if is_deleted_source(citation, ctx.document_ids):
                deleted = line.add_run(f" · {labels.deleted}")
                deleted.font.size = Pt(9)
                deleted.bold = True
                deleted.font.color.rgb = MARKER_RED
    if exchange.model:
        _muted(document, labels.model.format(model=xml_safe(exchange.model)))


def build_qa_docx(
    *,
    exchanges: Sequence[QAExchange],
    case: Case,
    firm: Firm,
    askers: Mapping[uuid.UUID, str],
    language: str,
    document_ids: Collection[str],
    exported_at: datetime,
) -> bytes:
    """Render the questions and answers of ``case`` (``exchanges`` oldest first) as an editable DOCX in
    ``language``. ``askers`` maps user ids to full names; ``document_ids`` are the case's documents now."""
    ctx = _context(language, document_ids)
    labels = ctx.labels
    document = _new_document(firm, ctx)
    _title_block(document, title=labels.qa_title, case=case, ctx=ctx)
    _exported_line(document, firm, exported_at, ctx)
    _notice(document, labels.notice, space_after=12)
    if not exchanges:
        _none(document, labels.no_questions)
    for number, exchange in enumerate(exchanges, start=1):
        _exchange(
            document,
            number=number,
            exchange=exchange,
            asked_by=askers.get(exchange.created_by_id),
            firm=firm,
            ctx=ctx,
        )
    _core_properties(
        document,
        title=f"{labels.qa_title} – {case.title}",
        category=labels.qa_title,
        case=case,
        firm=firm,
        exported_at=exported_at,
        ctx=ctx,
    )
    return _save(document)


__all__ = [
    "RESULT_LABELS",
    "ResultLabels",
    "analysis_disposition",
    "build_analysis_docx",
    "build_qa_docx",
    "case_document_ids",
    "event_date",
    "is_deleted_source",
    "local_datetime",
    "number_citations",
    "qa_disposition",
    "result_labels",
    "sourced_items",
]
