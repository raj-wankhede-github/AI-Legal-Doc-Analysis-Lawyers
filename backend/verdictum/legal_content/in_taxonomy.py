"""India legal profile taxonomy: case types, procedural stages and drafting objectives (design §4.1).

Order is display order. Keys are immutable slugs (``^[a-z0-9_]{2,40}$``) that the starter templates in
:mod:`verdictum.legal_content.in_templates` refer to. Labels are given in English, Hindi and Marathi; the
Hindi and Marathi labels are machine-written and need native review, and the statutory references in them are
marked "verify" like everything else in the India pack. ``label_hu`` of an installed item mirrors the English
label (set by the installer, not here).
"""

from __future__ import annotations

from typing import Final

from verdictum.legal_content import TaxonomySeed


def _item(kind: str, key: str, en: str, hi: str, mr: str) -> TaxonomySeed:
    return TaxonomySeed(kind=kind, key=key, labels={"en": en, "hi": hi, "mr": mr})


IN_TAXONOMY: Final[tuple[TaxonomySeed, ...]] = (
    # ------------------------------------------------------------------ case types
    _item(
        "case_type", "civil_recovery", "Civil – recovery of money", "दीवानी – धन वसूली", "दिवाणी – रक्कम वसुली"
    ),
    # verify: NI Act s.138 (Negotiable Instruments Act, 1881).
    _item(
        "case_type",
        "cheque_dishonour",
        "Cheque dishonour (NI Act s.138)",
        "चेक अनादरण (एनआई अधिनियम धारा 138)",
        "धनादेश अनादर (एनआय कायदा कलम 138)",
    ),
    _item("case_type", "commercial", "Commercial dispute", "वाणिज्यिक विवाद", "वाणिज्यिक वाद"),
    _item("case_type", "consumer", "Consumer dispute", "उपभोक्ता विवाद", "ग्राहक वाद"),
    _item("case_type", "criminal", "Criminal", "आपराधिक", "फौजदारी"),
    _item("case_type", "property", "Property and tenancy", "संपत्ति एवं किरायेदारी", "मालमत्ता व भाडेकरू"),
    _item("case_type", "family", "Family and matrimonial", "पारिवारिक एवं वैवाहिक", "कौटुंबिक व वैवाहिक"),
    _item("case_type", "labour", "Labour and employment", "श्रम एवं रोजगार", "कामगार व रोजगार"),
    # ------------------------------------------------------------------ procedural stages
    _item(
        "procedural_stage",
        "pre_litigation",
        "Pre-litigation / legal notice",
        "मुकदमा-पूर्व / कानूनी नोटिस",
        "दावापूर्व / कायदेशीर नोटीस",
    ),
    # verify: Commercial Courts Act, 2015 s.12A (pre-institution mediation).
    _item(
        "procedural_stage",
        "pre_institution_mediation",
        "Pre-institution mediation (CCA s.12A)",
        "संस्थापन-पूर्व मध्यस्थता (धारा 12A)",
        "दावापूर्व मध्यस्थी (कलम 12A)",
    ),
    _item("procedural_stage", "filing", "Filing / institution", "दाखिल करना", "दाखल करणे"),
    _item("procedural_stage", "pleadings", "Pleadings", "अभिवचन", "अभिवचने"),
    _item("procedural_stage", "evidence_trial", "Evidence and trial", "साक्ष्य एवं विचारण", "पुरावा व सुनावणी"),
    _item(
        "procedural_stage", "arguments_judgment", "Arguments and judgment", "बहस एवं निर्णय", "युक्तिवाद व निकाल"
    ),
    _item("procedural_stage", "appeal_revision", "Appeal / revision", "अपील / पुनरीक्षण", "अपील / फेरतपासणी"),
    _item("procedural_stage", "execution", "Execution", "निष्पादन", "अंमलबजावणी (दरखास्त)"),
    _item("procedural_stage", "bail", "Bail", "जमानत", "जामीन"),
    # ------------------------------------------------------------------ objectives (drafting)
    _item("objective", "legal_notice", "Legal notice", "कानूनी नोटिस", "कायदेशीर नोटीस"),
    # verify: NI Act s.138 complaint.
    _item(
        "objective",
        "cheque_complaint",
        "Complaint under s.138 NI Act",
        "धारा 138 एनआई अधिनियम के अंतर्गत परिवाद",
        "एनआय कायदा कलम 138 अंतर्गत फिर्याद",
    ),
    _item("objective", "plaint", "Plaint", "वादपत्र", "दावा (वादपत्र)"),
    _item("objective", "written_statement", "Written statement", "लिखित कथन", "लेखी कैफियत"),
    _item("objective", "bail_application", "Bail application", "जमानत आवेदन", "जामीन अर्ज"),
    _item("objective", "consumer_complaint", "Consumer complaint", "उपभोक्ता शिकायत", "ग्राहक तक्रार"),
    _item("objective", "legal_opinion", "Legal opinion", "विधिक राय", "कायदेशीर अभिप्राय"),
)
"""The India taxonomy (24 items). ``summary_suit`` is deliberately not a separate objective: the plaint
template covers CPC Order XXXVII as a variant."""

__all__ = ["IN_TAXONOMY"]
