"""Grounding verification: normalisation, exact/fuzzy matching, fabrication guards and ``annotate``.

The Hindi and Marathi cases use the scripts and spelling variants of real Indian legal documents (Devanagari
digits, lakh grouping, nukta and chandrabindu variants, one-prefix antonyms such as ``वैध``/``अवैध``).
"""

from __future__ import annotations

import copy
import unicodedata
import uuid
from typing import Any

import pytest
from rapidfuzz import fuzz

from verdictum.ai import verification
from verdictum.ai.context import RefEntry, RefMap
from verdictum.ai.schemas import FactsOutput
from verdictum.ai.verification import (
    FUZZY_THRESHOLD,
    MAX_SOURCES_PER_ITEM,
    NEGATIONS,
    annotate,
    match_score,
    normalize_for_match,
    verify_source,
)
from verdictum.text import scripts
from verdictum.text.lexicon import HI_NEGATIONS, MR_NEGATIONS

DOC_ID = uuid.uuid4()
CONTRACT = (
    "A Megrendelő a vállalkozási díjat, azaz bruttó 5 000 000 Ft-ot a teljesítésigazolás kiállításától "
    "számított 30 napon belül köteles megfizetni a Vállalkozó bankszámlájára."
)
NOTICE = (
    "Az alperes a felszólítás ellenére nem fizetett határidőben, ezért késedelmi kamat illeti meg "
    "a felperest."
)
OCR_PAGE = (
    "A kőműves munkát a Vállalkozó 2024. március 5-én befejezte, a mű-\nszaki átadás-átvétel megtörtént."
)
TEXTS = [CONTRACT, NOTICE, OCR_PAGE]
CHUNK_IDS = [uuid.uuid4() for _ in TEXTS]
REF_MAP = RefMap(
    RefEntry(
        ref=f"S{i + 1}",
        chunk_id=chunk_id,
        document_id=DOC_ID,
        document_ref="D1",
        filename="szerzodes.pdf",
        page_no=i + 1,
        label=f"{i + 1}. oldal",
    )
    for i, chunk_id in enumerate(CHUNK_IDS)
)
CHUNK_TEXTS = dict(zip(CHUNK_IDS, TEXTS, strict=True))


# --------------------------------------------------------------------------- normalisation
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Kovács &amp; Társai &lt;Kft.&gt;", "kovács & társai <kft.>"),  # bundle text is XML-escaped
        ("bruttó 5 000 Ft", "bruttó 5 000 ft"),  # NBSP / narrow NBSP via NFKC
        ("ﬁzetés", "fizetés"),  # ligature
        ("szerző­dés", "szerződés"),  # soft hyphen
        ("a mű-\nszaki átadás", "a műszaki átadás"),  # hyphenation across a line break
        ("a mű-  \n   szaki", "a műszaki"),
        ("„Teljesítésigazolás”", '"teljesítésigazolás"'),
        ("»idézet« ‚egy‘ 'két' “három”", '"idézet" "egy" "két" "három"'),
        ("2019–2020 — kb. ‑ ‐", "2019-2020 - kb. - -"),
        ("  sok \t\n  szóköz  ", "sok szóköz"),
        ("NAGYBETŰ", "nagybetű"),
        ("rejtett​szöveg‮", "rejtettszöveg"),
        ("vezérlő\x00karakter", "vezérlő karakter"),
    ],
)
def test_normalize_for_match(raw: str, expected: str) -> None:
    assert normalize_for_match(raw) == expected


def test_verification_removes_the_invisible_characters_of_ingestion_and_search() -> None:
    """The same list as ``normalize_text`` and queries (LRM, RLM and ALM included): a quote with a pasted
    direction mark matches exactly, also when it is too short for the fuzzy path."""
    assert set(verification.INVISIBLE_CODEPOINTS) == set(scripts.INVISIBLE_CODEPOINTS)
    for mark in ("\N{LEFT-TO-RIGHT MARK}", "\N{RIGHT-TO-LEFT MARK}", "\N{ARABIC LETTER MARK}"):
        assert normalize_for_match(f"क्रमांक{mark} 004512") == "क्रमांक 004512"
        assert match_score(f"चेक{mark} लौटा", "बैंक ने कहा कि चेक लौटा दिया गया।") == (True, 100.0)


def test_hungarian_accents_are_preserved_not_folded() -> None:
    assert normalize_for_match("Őszi ŰRLAP") == "őszi űrlap"
    assert normalize_for_match("ő") != normalize_for_match("o")
    assert normalize_for_match("ű") != normalize_for_match("u")
    assert normalize_for_match("ő") == "ő"  # combining double acute composes to ő (NFKC)
    assert normalize_for_match("kőműves") == "kőműves"


def test_real_hyphen_compounds_are_not_joined_without_line_break() -> None:
    assert normalize_for_match("Építő-Mester Kft.") == "építő-mester kft."


# --------------------------------------------------------------------------- verify_source
def test_exact_quote_is_verified_with_location() -> None:
    result = verify_source("S1", "bruttó 5 000 000 Ft-ot", REF_MAP, CHUNK_TEXTS)
    assert result.verified is True
    assert result.score == 100.0
    assert result.chunk_id == str(CHUNK_IDS[0])
    assert result.document_id == str(DOC_ID)
    assert (result.filename, result.page_no, result.label) == ("szerzodes.pdf", 1, "1. oldal")
    assert result.to_dict()["verified"] is True


def test_quote_matches_despite_whitespace_hyphenation_and_quote_style() -> None:
    result = verify_source("S3", "a  műszaki átadás-átvétel   megtörtént", REF_MAP, CHUNK_TEXTS)
    assert (result.verified, result.score) == (True, 100.0)
    escaped = verify_source("S1", "a Vállalkozó bankszámlájára", REF_MAP, CHUNK_TEXTS)
    assert escaped.verified is True


def test_ref_is_normalised() -> None:
    assert verify_source(" s2 ", "nem fizetett határidőben", REF_MAP, CHUNK_TEXTS).ref == "S2"
    assert verify_source("[S2]", "nem fizetett határidőben", REF_MAP, CHUNK_TEXTS).verified is True


def test_fuzzy_match_tolerates_ocr_noise() -> None:
    # One OCR slip (ö instead of ő) in a long quote.
    quote = "A kőműves munkát a Vállalkozó 2024. március 5-én befejezte, a müszaki átadás"
    result = verify_source("S3", quote, REF_MAP, CHUNK_TEXTS)
    assert result.verified is True
    assert FUZZY_THRESHOLD <= result.score < 100


def test_fuzzy_below_threshold_is_rejected() -> None:
    result = verify_source(
        "S1", "A Megrendelő az ellenértéket haladéktalanul átutalja a fővállalkozónak.", REF_MAP, CHUNK_TEXTS
    )
    assert result.verified is False
    assert result.score < FUZZY_THRESHOLD


def test_accent_folded_quote_is_not_treated_as_exact() -> None:
    folded = verify_source("S3", "komuves", REF_MAP, CHUNK_TEXTS)  # short: exact match required
    assert folded.verified is False
    assert verify_source("S3", "kőműves", REF_MAP, CHUNK_TEXTS).verified is True


def test_short_quotes_must_match_exactly() -> None:
    near = verify_source("S1", "5 000 00 Ft", REF_MAP, CHUNK_TEXTS)  # 11 chars, high partial ratio
    assert near.verified is False
    assert near.score >= FUZZY_THRESHOLD  # would pass a pure fuzzy check
    assert verify_source("S1", "30 napon", REF_MAP, CHUNK_TEXTS).verified is True


def test_unknown_ref_is_unverified_with_score_zero() -> None:
    for ref in ("S99", "D1", "", "S1; DROP TABLE", None, 7):
        result = verify_source(ref, "bruttó 5 000 000 Ft-ot", REF_MAP, CHUNK_TEXTS)
        assert (result.verified, result.score, result.chunk_id) == (False, 0.0, None)


def test_fabricated_quote_is_rejected() -> None:
    result = verify_source(
        "S2", "Az alperes elismerte a teljes tartozást és lemondott a kifogásairól.", REF_MAP, CHUNK_TEXTS
    )
    assert result.verified is False


def test_changed_amount_is_rejected_even_with_high_similarity() -> None:
    quote = "a vállalkozási díjat, azaz bruttó 8 000 000 Ft-ot a teljesítésigazolás kiállításától"
    verified, score = match_score(quote, CONTRACT)
    assert score >= FUZZY_THRESHOLD  # a pure fuzzy check would accept it
    assert verified is False


def test_differently_formatted_same_amount_is_still_accepted() -> None:
    quote = "a vállalkozási díjat, azaz bruttó 5.000.000 Ft-ot a teljesítésigazolás kiállításától"
    assert match_score(quote, CONTRACT)[0] is True


def test_dropped_or_inserted_negation_is_rejected() -> None:
    dropped = "Az alperes a felszólítás ellenére fizetett határidőben, ezért késedelmi kamat illeti meg"
    verified, score = match_score(dropped, NOTICE)
    assert score >= FUZZY_THRESHOLD and verified is False
    inserted = "köteles nem megfizetni a Vállalkozó bankszámlájára"
    verified, score = match_score(inserted, CONTRACT)
    assert score >= FUZZY_THRESHOLD and verified is False


def test_real_text_with_appended_fabrication_is_rejected() -> None:
    quote = NOTICE + " Az alperes a tartozást írásban elismerte."
    verified, _ = match_score(quote, NOTICE)
    assert verified is False


def test_missing_chunk_text_is_unverified_but_located() -> None:
    result = verify_source("S1", "bruttó", REF_MAP, {})
    assert result.verified is False and result.chunk_id == str(CHUNK_IDS[0])


def test_chunk_texts_keyed_by_string_ids_also_work() -> None:
    texts = {str(k): v for k, v in CHUNK_TEXTS.items()}
    assert verify_source("S1", "bruttó 5 000 000 Ft-ot", REF_MAP, texts).verified is True


def test_empty_or_non_string_quote_is_unverified() -> None:
    assert verify_source("S1", "", REF_MAP, CHUNK_TEXTS).verified is False
    assert verify_source("S1", None, REF_MAP, CHUNK_TEXTS).verified is False


def test_overlong_quotes_need_an_exact_match() -> None:
    assert match_score("x" * 1500, "y" * 3000) == (False, 0.0)


# --------------------------------------------------------------------------- Hindi and Marathi
# Sentences in the style of the Indian sample case (a dishonoured cheque, s.138 NI Act).
MR_MEMO = "धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६ रोजी रु. ४,५०,०००/- रकमेचा होता."
MR_BANK = "बँकेने कळवले की धनादेश अपुऱ्या निधीमुळे वटला नाही आणि परत आला."
MR_CONTRACT = "उभय पक्षांमधील दिनांक 10.01.2026 रोजीचा करार अवैध असल्याचे न्यायालयाने स्पष्ट केले."
MR_DEBT = "आरोपीने दिलेला धनादेश हा कायदेशीर देणे फेडण्यासाठी दिला होता असे तक्रारदाराचे म्हणणे आहे."
HI_BANK = "बैंक ने बताया कि चेक अपर्याप्त निधि के कारण भुनाया नहीं गया और वापस कर दिया गया।"
HI_REPLY = "प्रतिवादी ने नोटिस में लिखा कि यह चेक केवल सुरक्षा के रूप में दिया गया था और भुगतान का दावा अस्वीकार है।"
HI_CONTRACT = "शिकायतकर्ता के अनुसार यह अनुबंध पूरी तरह वैध है और दोनों पक्षों पर बाध्यकारी है।"
EN_NOTICE = "The cheque for Rs. 4,50,000 dated 14.09.2026 was returned unpaid by the bank."


def test_hungarian_text_is_untouched_by_devanagari_folding() -> None:
    for text in (CONTRACT, NOTICE, OCR_PAGE):
        folded = normalize_for_match(text)
        assert folded == normalize_for_match(unicodedata.normalize("NFC", text))
        assert all(not "ऀ" <= ch <= "ॿ" for ch in folded)
    assert normalize_for_match("a díj 1,5 millió, azaz 1 500 000 Ft") == "a díj 1,5 millió, azaz 1 500 000 ft"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("०१२३४५६७८९", "0123456789"),  # Devanagari digits
        ("धनादेश क्रमांक ००४५१२", "धनादेश क्रमांक 004512"),
        ("\u0958\u093e\u0928\u0942\u0928", "कानून"),  # precomposed QA (NFKC: KA + nukta)
        ("\u0915\u093c\u093e\u0928\u0942\u0928", "कानून"),  # KA + nukta
        ("\u0905\u092a\u0941\u0931\u094d\u092f\u093e", "अपुर्या"),  # RRA (eyelash ra) -> RA
        ("\u0933\u093c", "ळ"),  # LLA + nukta -> NFC LLLA (U+0934) -> LLA
        ("\u0932\u0921\u093c\u0915\u093f\u092f\u093e\u0901", "लडकियां"),  # nukta out, chandrabindu -> anusvara
        ("आया।  वापस॥", "आया। वापस॥"),  # danda kept (matching folds only spelling variants)
        ("न्याया\u200dलय", "न्यायालय"),  # ZWJ removed
    ],
)
def test_devanagari_normalisation(raw: str, expected: str) -> None:
    assert normalize_for_match(raw) == expected


def test_devanagari_and_ascii_digits_are_equivalent() -> None:
    quote = "धनादेश क्रमांक 004512 दिनांक 14.09.2026 रोजी रु. 4,50,000/- रकमेचा होता"
    assert match_score(quote, MR_MEMO) == (True, 100.0)
    assert match_score("क्रमांक ००४५१२ दिनांक", "धनादेश क्रमांक 004512 दिनांक") == (True, 100.0)
    changed = "धनादेश क्रमांक 004512 दिनांक 14.09.2026 रोजी रु. 4,80,000/- रकमेचा होता"
    verified, score = match_score(changed, MR_MEMO)
    assert score >= FUZZY_THRESHOLD and verified is False  # a changed digit still fails the number guard


def test_lakh_and_western_grouping_commas_read_as_the_same_number() -> None:
    western = "The cheque for Rs. 450,000 dated 14.09.2026 was returned unpaid by the bank"
    verified, score = match_score(western, EN_NOTICE)
    assert FUZZY_THRESHOLD <= score < 100 and verified is True
    wrong = "The cheque for Rs. 4,80,000 dated 14.09.2026 was returned unpaid by the bank"
    verified, score = match_score(wrong, EN_NOTICE)
    assert score >= FUZZY_THRESHOLD and verified is False


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("4,50,000", ["450000"]),
        ("1,250,000", ["1250000"]),
        ("5 000 000 és 5.000.000", ["5000000", "5000000"]),
        ("5,50", ["5", "50"]),  # a decimal comma stays
        ("1.250.000,50", ["1250000", "50"]),
        ("1,500", ["1500"]),  # the one Hungarian side effect (documented): on both sides of the comparison
    ],
)
def test_number_guard_reads_grouped_numbers(text: str, numbers: list[str]) -> None:
    assert sorted(verification._numbers(text).elements()) == sorted(numbers)


def test_hungarian_three_decimals_read_as_a_grouped_number_on_both_sides() -> None:
    passage = "A felek a kötbér mértékét napi 1,500 százalékban állapították meg a szerződésben."
    same = "A felek a kötbér mértékét napi 1,500 százalékban állapították meg a szerzödésben"
    assert match_score(same, passage)[0] is True  # 1,500 == 1500 on both sides, OCR slip tolerated
    changed = "A felek a kötbér mértékét napi 1,600 százalékban állapították meg a szerzödésben"
    assert match_score(changed, passage)[0] is False


def test_devanagari_negations_are_in_the_guard() -> None:
    assert {"नहीं", "नाही", "न", "ना", "नको", "नसून"} <= NEGATIONS
    assert all(word in NEGATIONS for word in HI_NEGATIONS | MR_NEGATIONS)


@pytest.mark.parametrize(
    ("passage", "dropped"),
    [
        (MR_BANK, "बँकेने कळवले की धनादेश अपुऱ्या निधीमुळे वटला आणि परत आला"),
        (HI_BANK, "बैंक ने बताया कि चेक अपर्याप्त निधि के कारण भुनाया गया और वापस कर दिया गया"),
    ],
)
def test_dropped_devanagari_negation_is_rejected(passage: str, dropped: str) -> None:
    verified, score = match_score(dropped, passage)
    assert score >= FUZZY_THRESHOLD and verified is False
    assert match_score(passage.rstrip("।."), passage) == (True, 100.0)


def test_inserted_devanagari_negation_is_rejected() -> None:
    inserted = "आरोपीने दिलेला धनादेश हा कायदेशीर देणे फेडण्यासाठी दिला नाही होता असे तक्रारदाराचे म्हणणे"
    verified, score = match_score(inserted, MR_DEBT)
    assert score >= FUZZY_THRESHOLD and verified is False


@pytest.mark.parametrize(
    ("passage", "antonym"),
    [
        (MR_CONTRACT, ("अवैध", "वैध")),  # passage says invalid, the quote says valid
        (HI_CONTRACT, ("वैध", "अवैध")),  # passage says valid, the quote says invalid
        (HI_REPLY, ("अस्वीकार", "स्वीकार")),  # rejected / accepted
        (MR_DEBT, ("कायदेशीर", "बेकायदेशीर")),  # legal / illegal
    ],
)
def test_negating_prefix_antonym_is_rejected(passage: str, antonym: tuple[str, str]) -> None:
    original, swapped = antonym
    quote = passage.rstrip("।.").replace(f" {original} ", f" {swapped} ")
    assert quote != passage.rstrip("।.")
    assert fuzz.partial_ratio(normalize_for_match(quote), normalize_for_match(passage)) >= FUZZY_THRESHOLD
    verified, score = match_score(quote, passage)
    assert score >= FUZZY_THRESHOLD and verified is False


# Common legal antonyms the plain prefix rule missed (measured partial_ratio 91.8 to 98.2): the prefix merged
# with a first vowel (sandhi), a different suffix (दोषी/निर्दोष), the prefix written apart, and negative forms
# of the Marathi असणे.
MR_HEARING = "सुनावणीच्या दिवशी आरोपी न्यायालयात अनुपस्थित होता असे रोजनाम्यात नमूद आहे."
MR_NOTICE = "तक्रारदाराने पाठवलेली नोटीस अनुचित असल्याचे आरोपीने उत्तरात म्हटले आहे."
MR_SIGNATURE = "धनादेशावरील सही अनधिकृत व्यक्तीची असल्याचे बँकेच्या अधिकाऱ्यांनी सांगितले."
MR_DOCUMENTS = "पुढील सुनावणीसाठी ही कागदपत्रे अनावश्यक असल्याचे न्यायालयाने स्पष्ट केले."
MR_RECORD = "मूळ धनादेश बँकेच्या नोंदीत अनुपलब्ध असल्याचे साक्षीदाराने सांगितले."
HI_VERDICT = "विचारण के बाद न्यायालय ने अभियुक्त को इस आरोप में निर्दोष पाया और उसे रिहा कर दिया।"
HI_ACT = "शिकायतकर्ता के अनुसार प्रतिवादी का यह कृत्य गैर-कानूनी था और इससे उसे भारी नुकसान हुआ।"
MR_RECEIPT = "रकमेची पावती माझ्या अशिलांना मिळाली नसल्याचे त्यांनी नोटिशीच्या उत्तरात कळवले."
MR_CAUSE = "रक्कम देय नसल्यामुळे माझ्या अशिलांनी धनादेशाचे पैसे देण्यास नकार दिला."
MR_TIME = "नोटीस मिळालेली नसताना आरोपीने रक्कम भरण्याची जबाबदारी नाकारली होती."


@pytest.mark.parametrize(
    ("passage", "antonym"),
    [
        (MR_HEARING, ("अनुपस्थित", "उपस्थित")),  # absent / present
        (MR_NOTICE, ("अनुचित", "उचित")),  # improper / proper
        (MR_SIGNATURE, ("अनधिकृत", "अधिकृत")),  # unauthorised / authorised
        (MR_DOCUMENTS, ("अनावश्यक", "आवश्यक")),  # unnecessary / necessary
        (MR_RECORD, ("अनुपलब्ध", "उपलब्ध")),  # unavailable / available
        (HI_VERDICT, ("निर्दोष", "दोषी")),  # innocent / guilty
        (HI_ACT, ("गैर-कानूनी", "कानूनी")),  # unlawful / lawful (prefix written apart)
        (HI_ACT, ("गैर-कानूनी", "गैर कानूनी")),  # the same word, written with a space: verifies
        (MR_RECEIPT, ("नसल्याचे", "असल्याचे")),  # not received / received
        (MR_CAUSE, ("नसल्यामुळे", "असल्यामुळे")),
        (MR_TIME, ("नसताना", "असताना")),
    ],
)
def test_sandhi_suffix_and_separate_prefix_antonyms_are_rejected(
    passage: str, antonym: tuple[str, str]
) -> None:
    original, swapped = antonym
    quote = passage.rstrip("।.").replace(f" {original} ", f" {swapped} ")
    assert quote != passage.rstrip("।.")
    verified, score = match_score(quote, passage)
    assert score >= FUZZY_THRESHOLD
    assert verified is (swapped == "गैर कानूनी")
    # the other direction (the passage has the unprefixed word) fails as well
    if swapped != "गैर कानूनी":
        verified, score = match_score(passage.rstrip("।."), quote + ".")
        assert score >= FUZZY_THRESHOLD and verified is False


def test_correct_devanagari_word_with_an_ocr_slip_still_verifies() -> None:
    # The same sentence with the correct word and one OCR slip elsewhere (केले -> कले) goes through the guards.
    quote = "उभय पक्षांमधील दिनांक 10.01.2026 रोजीचा करार अवैध असल्याचे न्यायालयाने स्पष्ट कले"
    verified, score = match_score(quote, MR_CONTRACT)
    assert FUZZY_THRESHOLD <= score < 100 and verified is True


def test_region_with_both_the_word_and_its_antonym_verifies() -> None:
    passage = "करारातील पहिली अट वैध असून दुसरी अट अवैध असल्याचे न्यायालयाने ठरवले आहे."
    quote = "करारातील पहिली अट वैध असून दुसरी अट अवैध असल्याचे न्यायालयाने ठरवल आहे"  # OCR slip only
    verified, score = match_score(quote, passage)
    assert FUZZY_THRESHOLD <= score < 100 and verified is True


def test_fragmented_region_and_its_verbatim_quote_verify() -> None:
    # PDFium text of a Chrome-printed Devanagari PDF splits words apart; quote and region come from the same
    # stored passage, so the split negation (ना ही) is on both sides.
    passage = (
        "बँके ने कळ वले की धना देश क्रमां क ००४५१२ दि नां क १४.०९.२०२६ रो जीचा अपुऱ्या निधी मुळे वट ला ना ही "
        "आणि तो त्याच दि वशी परत आला असे बँके च्या मेमो मध्ये नमूद आहे."
    )
    verbatim = (
        "धना देश क्रमां क ००४५१२ दि नां क १४.०९.२०२६ रो जीचा अपुऱ्या निधी मुळे वट ला ना ही आणि तो त्याच दि वशी परत आला"
    )
    assert match_score(verbatim, passage) == (True, 100.0)
    # ASCII digits, ऱ as र and one OCR slip (निधी -> निधि): fuzzy, and ना ही is on both sides.
    slipped = (
        "धना देश क्रमां क 004512 दि नां क 14.09.2026 रो जीचा अपुर्या निधि मुळे वट ला ना ही आणि तो त्याच दि वशी परत आला"
    )
    verified, score = match_score(slipped, passage)
    assert FUZZY_THRESHOLD <= score < 100 and verified is True
    dropped = slipped.replace(" ना ही ", " ")
    verified, score = match_score(dropped, passage)
    assert score >= FUZZY_THRESHOLD and verified is False


def test_nukta_tolerant_ocr_quotes_verify() -> None:
    passage = "प्रतिवादी ने क़ानूनी नोटिस की प्राप्ति स्वीकार की और लड़कियाँ गवाह थीं।"
    assert match_score("ने कानूनी नोटिस की प्राप्ति", passage) == (True, 100.0)  # no nukta in the quote
    assert match_score("\u0958\u093e\u0928\u0942\u0928\u0940 नोटिस", passage) == (True, 100.0)  # precomposed
    assert match_score("स्वीकार की और लडकियां गवाह", passage) == (True, 100.0)  # chandrabindu as anusvara
    assert match_score("निधीमुळे वटला नाही आणि", "धनादेश अपुऱ्या निधीमुळे वटला नाही आणि परत आला") == (
        True,
        100.0,
    )
    eyelash = "धनादेश \u0905\u092a\u0941\u0931\u094d\u092f\u093e निधीमुळे वटला"
    assert match_score("धनादेश अपुर्या निधीमुळे वटला", eyelash) == (True, 100.0)  # ऱ vs र


# --------------------------------------------------------------------------- annotate
def facts_output() -> dict[str, Any]:
    return {
        "case_summary": "Összefoglaló.",
        "parties": [
            {
                "name": "Építő-Mester Kft.",
                "role": "felperes",
                "details": "",
                "support": "supported",  # model-supplied value must be recomputed
                "sources": [
                    {"ref": "S99", "quote": "kitalált"},
                    {"ref": "S1", "quote": "a Vállalkozó bankszámlájára"},
                    {"ref": "S1", "quote": "a Vállalkozó bankszámlájára"},  # duplicate
                ],
            }
        ],
        "timeline": [{"date": "", "date_precision": "unknown", "description": "x", "sources": []}],
        "amounts": [],
        "claims": [
            {
                "description": "c",
                "claimant": "x",
                "sources": [{"ref": "S2", "quote": "teljesen kitalált idézet szöveg"}],
            }
        ],
        "documents": [{"document_ref": "D1", "doc_type": "szerződés", "summary": "s"}],
        "open_questions": ["Mi történt?"],
        "review": {"items_total": 999},
    }


def test_annotate_verifies_nested_sources_and_counts_support() -> None:
    original = facts_output()
    snapshot = copy.deepcopy(original)

    result = annotate(original, REF_MAP, CHUNK_TEXTS)

    assert original == snapshot  # input not mutated
    party = result["parties"][0]
    assert party["support"] == "supported"
    assert [s["verified"] for s in party["sources"]] == [False, True]  # duplicate dropped
    assert party["sources"][1]["chunk_id"] == str(CHUNK_IDS[0])
    assert result["timeline"][0]["support"] == "no_source"
    assert result["claims"][0]["support"] == "unverified"
    assert "support" not in result["documents"][0]  # no sources list -> not an evidence item
    assert result["open_questions"] == ["Mi történt?"]
    assert result["review"] == {"items_total": 3, "supported": 1, "unverified": 1, "no_source": 1}


def test_annotate_accepts_pydantic_models_and_deep_nesting() -> None:
    issues_like = {
        "overall_assessment": "o",
        "issues": [
            {
                "title": "t",
                "supporting_points": [
                    {"text": "a", "sources": [{"ref": "S2", "quote": "nem fizetett határidőben"}]},
                    {"text": "b", "sources": []},
                ],
                "counter_arguments": [
                    {"text": "c", "sources": [{"ref": "S1", "quote": "kitalált szöveg ami nincs ott"}]}
                ],
            }
        ],
    }
    result = annotate(issues_like, REF_MAP, CHUNK_TEXTS)
    assert result["review"] == {"items_total": 3, "supported": 1, "unverified": 1, "no_source": 1}

    model = FactsOutput.model_validate({k: v for k, v in facts_output().items() if k != "review"})
    assert annotate(model, REF_MAP, CHUNK_TEXTS)["review"]["items_total"] == 3


def test_annotate_caps_sources_per_item_and_skips_malformed_items() -> None:
    many = [{"ref": "S1", "quote": f"idézet {i}"} for i in range(MAX_SOURCES_PER_ITEM + 10)]
    result = annotate({"items": [{"sources": [*many, "garbage", 5]}]}, REF_MAP, CHUNK_TEXTS)
    assert len(result["items"][0]["sources"]) == MAX_SOURCES_PER_ITEM


def test_annotate_empty_output() -> None:
    assert annotate({}, REF_MAP, CHUNK_TEXTS) == {
        "review": {"items_total": 0, "supported": 0, "unverified": 0, "no_source": 0}
    }


def test_verify_sources_accepts_models_and_ignores_non_lists() -> None:
    from verdictum.ai.schemas import SourceRef
    from verdictum.ai.verification import verify_sources

    results = verify_sources([SourceRef(ref="S2", quote="nem fizetett határidőben")], REF_MAP, CHUNK_TEXTS)
    assert [r.verified for r in results] == [True]
    assert verify_sources("S1", REF_MAP, CHUNK_TEXTS) == []
    assert verify_sources(None, REF_MAP, CHUNK_TEXTS) == []


def test_prompt_view_strips_ids_refs_and_unverified_quotes() -> None:
    from verdictum.ai.verification import prompt_view

    annotated = annotate(facts_output(), REF_MAP, CHUNK_TEXTS)
    view = prompt_view(annotated)
    text = repr(view)
    for chunk_id in CHUNK_IDS:
        assert str(chunk_id) not in text
    assert str(DOC_ID) not in text and "szerzodes.pdf" not in text
    assert "review" not in view and "support" not in view["parties"][0]
    assert view["parties"][0]["sources"] == [{"quote": "a Vállalkozó bankszámlájára"}]
    assert view["claims"][0]["sources"] == []  # unverified quote not passed on
    assert view["documents"] == annotated["documents"]  # D-refs of the overview are not DB ids
    assert view["case_summary"] == "Összefoglaló."
