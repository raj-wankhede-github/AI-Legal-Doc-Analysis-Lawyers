"""India legal profile: starter templates for Debts Recovery Tribunal (DRT) practice, as plain data in the
shape of ``POST /api/templates`` (2026-12-11).

Sixteen English templates for the borrower's side of a SARFAESI matter and the papers that go with it: the
Securitisation Application under s.17 of the SARFAESI Act and its companions (synopsis and list of dates,
affidavits in support, memorandum of address, docket), the stay and general interim applications, the
amendment application with its schedule, the two praecipe forms, the Vakalatnama (applicant and defendant
side), the service affidavits (party and advocate deponent) and the advocate's undertaking. Names are unique
and stable: the seed and the tests look templates up by name.

They were written from an analysis of filed DRT papers and of what an advocate changed in AI drafts (no client
data: placeholders, ``[[MISSING: …]]`` markers and registry blanks only). The rules of
:mod:`verdictum.legal_content.in_templates` apply, plus:

* **Filing copy.** Section keys and titles follow the filing-copy layout of the Word export: ``cause_title``
  first (court line, statutory caption, case-number lines, the short cause title "{{case.client_name}}" /
  "…Applicants", "V/s." and the document title in capitals), ``signature…``, ``verification``/``jurat``,
  ``docket`` (the back sheet) and ``list_of_dates``. A section title is printed in the filing copy only when
  it has no lowercase letters ("5. FACTS OF THE CASE", "PRAYER"), so mixed-case titles are labels for the
  editor. Fixed paragraphs that must not become headings (signature lines, "Deponent", "Before me") carry
  lowercase letters.
* **Registry blanks.** Numbers the registry fills in later are literal underscores (``SECURITISATION
  APPLICATION NO. ______ OF 20__``), not ``[[MISSING: …]]`` markers. Papers filed into a numbered case print
  ``{{case.court_case_number}}`` as the advocate stored it.
* **Data from the case.** The court line is ``IN THE HON'BLE {{case.court_name}}`` (the forum comes from the
  case, never from fixed text) and the advocate's details are the ``{{advocate.*}}`` placeholders.
* **AI instructions** carry the drafting lessons (no drafting notes in the pleading, no identity numbers,
  plead only what the documents support, lead with the foundational defect, defined references, annexure
  lines, numbered paragraphs typed "1." / grounds "A." / prayers "a.") in English, and end with
  :data:`~verdictum.legal_content.GROUNDING_RULE_IN`.

verify (advocate): every statutory provision named here is a hint for the model and must be confirmed before
any non-demo use – SARFAESI Act, 2002 ss.13(2), 13(3), 13(3A), 13(4), 13(8), 13(13), 14, 17, 17(1A), 17(3),
17(4A), 31, 36; Security Interest (Enforcement) Rules, 2002 rr.2(a), 3, 3(5), 4, 8, 9; Recovery of Debts and
Bankruptcy Act, 1993 s.22; the heads of the prescribed application form and the fee rules of the DRT
(Procedure) Rules, 1993; RBI norms on NPA classification and penal charges; Harshad Govardhan Sondagar v.
International Assets Reconstruction Co. Ltd. (tenants).
"""

from __future__ import annotations

from typing import Final

from verdictum.legal_content.in_builders import ai_section as _ai
from verdictum.legal_content.in_builders import fixed_section as _fixed
from verdictum.legal_content.in_builders import starter_template as _template
from verdictum.services.template_library import TemplateSpec

# =========================================================================== shared wording
# --------------------------------------------------------------------------- AI instruction fragments
_NO_NOTES: Final = (
    "Write only the words of the document: never drafting notes, questions, alternatives or comments in the "
    "text (no '(confirm …)', '(verify …)', 'insert …', 'if applicable'). A fact the documents do not give is "
    "a [[MISSING: …]] placeholder; every doubt, risk or weakness goes into review_note with needs_review. "
    "The 'verify' tags in these instructions are for the reviewing advocate: never copy them into the text, "
    "and leave out of the text a provision you are unsure of (name it in review_note instead)."
)
_NO_IDS: Final = (
    "Never write identity numbers (Aadhaar, PAN, voter ID, passport), even where the documents show them."
)
_FORMAT: Final = (
    "Dates as dd.mm.yyyy; amounts in the style 'Rs. 9,99,999/-' with the figures exactly as in the documents."
)
_ITEMS: Final = (
    "Write no headings (the template prints the section title). One paragraph per numbered or lettered item, "
    "its marker typed at the start ('1.', 'A.', 'a.'); never several items in one paragraph."
)
_STYLE: Final = f"{_NO_NOTES} {_NO_IDS} {_FORMAT} {_ITEMS}"
"""The drafting rules every DRT AI section ends with (before the grounding rule)."""
_STYLE_BLOCK: Final = f"{_NO_NOTES} {_NO_IDS} {_FORMAT}"
"""The same rules for a section laid out as lines (cause title, schedule, list of dates): no item rule."""

_DEFINED_TERMS: Final = (
    "Introduce each document once with a capitalised defined term and its date (for example 'the Demand "
    'Notice dated 05.03.2026 issued under Section 13(2) of the SARFAESI Act (hereinafter "the said Demand '
    "Notice\")') and use exactly that term afterwards ('the said Demand Notice dated 05.03.2026')."
)
_ANNEXURES: Final = (
    "End every paragraph that rests on a document with the sentence 'A copy of the said {document} dated "
    '{date} is annexed hereto and marked as Annexure "{letter}".\' Letter the annexures A, B, C … in the '
    "order in which the documents are first mentioned, one document per letter (a bundle of one kind, such "
    "as postal receipts, is one letter marked 'Colly'); refer to an annexure again by the same letter."
)
_DEFENDANT_CASE: Final = (
    "Put the secured creditor's version as its case, not as a fact: 'It is the case of the Defendant that …'."
)
_CONSTITUTION: Final = (
    "Describe the Defendant by its correct constitution as its own documents show (verify): a nationalised "
    "bank is a body corporate constituted under the Banking Companies (Acquisition and Transfer of "
    "Undertakings) Act, 1970 or 1980; the State Bank of India a body corporate constituted under the State "
    "Bank of India Act, 1955; a co-operative bank a co-operative bank registered under the co-operative "
    "societies law the documents name; a private bank, housing finance company or NBFC a company "
    "incorporated under the Companies Act; an asset reconstruction company acting as trustee of the trust "
    "the documents name. Never describe a nationalised bank or the State Bank of India as a Companies Act "
    "company."
)
_NO_ANALYSIS: Final = (
    "Never prepare computations, tables, appropriation statements or your own analysis of the account: where "
    "the Defendant has not explained its figures, say so and leave the rest to the prayer for production of "
    "its documents."
)
_CONTINUE_NUMBERS: Final = (
    "Continue the paragraph numbers of the earlier sections of this draft (previous_sections); start at '1.' "
    "only if none is numbered."
)

# --------------------------------------------------------------------------- fixed text
_COURT: Final = "IN THE HON'BLE {{case.court_name}}"
_SA_NO: Final = "SECURITISATION APPLICATION NO. ______ OF 20__"
_IA_IN_SA: Final = "INTERIM APPLICATION NO. ______ OF 20__\nIN\nSECURITISATION APPLICATION NO. ______ OF 20__"
_IA_IN_CASE: Final = "INTERIM APPLICATION NO. ______ OF 20__\nIN\n{{case.court_case_number}}"
_PARTIES: Final = "{{case.client_name}}\n…Applicants\n\nV/s.\n\n{{case.opposing_party}}\n…Defendant"
_PARTIES_DOCKET: Final = "{{case.client_name}}\n…Applicants\nV/s.\n{{case.opposing_party}}\n…Defendant"
_PLACE_DATE: Final = "Place: [[MISSING: place of signing]]\nDate: {{today}}"
_ADVOCATE_SIGNS: Final = "……………………………………\n{{advocate.name}}\nAdvocate for the Applicants"
_ADVOCATE_BLOCK: Final = (
    "{{advocate.name}}\n{{advocate.designation}}\nAdvocate for the Applicants\n{{advocate.office_address}}\n"
    "Mobile: {{advocate.phone}}\nE-mail: {{advocate.email}}"
)
_RULE: Final = "=============================="
_OPENING: Final = "It is most respectfully submitted on behalf of the Applicants as under:"


def _cause_title(case_lines: str, title: str, parties: str = _PARTIES) -> str:
    """Court line, case-number lines, the short cause title and the document title (blank-line paragraphs)."""
    return f"{_COURT}\n\n{case_lines}\n\n{parties}\n\n{title}"


def _docket(case_lines: str, banner: str, parties: str = _PARTIES_DOCKET) -> str:
    """The back sheet: forum, case numbers, short cause title, the banner between rules, date, advocate."""
    return (
        f"{_COURT}\n\n{case_lines}\n\n{parties}\n\n{_RULE}\n{banner}\n{_RULE}\n\n"
        f"Dated: {{{{today}}}}\n\n{_ADVOCATE_BLOCK}"
    )


def _verification(statement: str) -> str:
    """The verification paragraph of an application (heading, statement, place and date)."""
    return (
        "VERIFICATION\n\n"
        "I/We, [[MISSING: name, age, occupation and address of each deponent]], the Applicant(s) above "
        f"named, {statement}\n\n"
        "Solemnly verified at [[MISSING: place of verification]] on {{today}}."
    )


_DEPONENT_SIGNS: Final = (
    "……………………………………\nApplicant(s) / Deponent(s)\n\nIdentified by me\n\n" + _ADVOCATE_SIGNS
)


# =========================================================================== 1 Securitisation Application
# verify (advocate): SARFAESI Act ss.13, 14, 17(1), 17(1A), 17(3); Security Interest (Enforcement) Rules,
# 2002; the heads of the prescribed form (1-12) and the fee rule of the DRT (Procedure) Rules, 1993.
_SA_PARTIES: Final = (
    "Write the full array of parties of the cause title as exactly three paragraphs. Paragraph 1, all "
    "Applicants in ONE paragraph, one line each: '1. NAME IN CAPITALS, Age: …, Occupation: …, residing at …' "
    "for the client of the case metadata and every co-applicant the documents show, each detail only as "
    "documented. Show capacities only as the documents support them: '(Borrower)', '(Co-borrower)', "
    "'(Guarantor)'; a deceased borrower as 'Late NAME (Borrower, died on dd.mm.yyyy), through legal heirs' "
    "with the heirs numbered 1A, 1B …; a minor 'through natural guardian NAME'; a proprietorship 'through "
    "its Proprietor NAME'. Its last line is '…APPLICANTS' ('…APPLICANT' for one). Paragraph 2 is only "
    "'VERSUS'. Paragraph 3, all Defendants in ONE paragraph: the secured creditor's name in capitals, "
    "'formerly known as …' if documented, its constitution, 'through its Authorised Officer', its registered "
    "or head office and the branch that keeps the account, as documented; its last line is '…DEFENDANT' "
    "('…DEFENDANTS' for several). Add further defendants (the authority that passed the Section 14 order, an "
    "auction purchaser) only if the lawyer's guidance asks for it. Never call the Applicant a bank. "
    f"{_CONSTITUTION} {_STYLE_BLOCK}"
)
_SA_JURISDICTION: Final = (
    "Write two to four numbered paragraphs. First: 'The present Application is preferred by the Applicants "
    "challenging' the measures of the Defendant under the SARFAESI Act, listed inline as (i), (ii) … with "
    "their defined terms and dates (the possession notice under Section 13(4), the order under Section 14, "
    "the notice of the executing officer, the sale notice under Rules 8(6) and 9(1) of the Security Interest "
    "(Enforcement) Rules, 2002 – verify), 'and all consequential measures taken or to be taken by the "
    'Defendant in respect of the immovable property described in the Schedule hereto (hereinafter "the '
    "schedule property\")'. Then territorial jurisdiction under Section 17(1A) of the SARFAESI Act (verify): "
    "where the schedule property is situated, the branch that keeps the account and where the cause of "
    "action arose, each as documented; never the Applicants' residence. Where the documents show the "
    "Applicants are still in possession, add that a person aggrieved need not wait to be dispossessed before "
    f"applying under Section 17 (verify). {_DEFINED_TERMS} {_STYLE}"
)
_SA_LIMITATION: Final = (
    "Write one or two numbered paragraphs that compute nothing. Take limitation from the latest measure "
    "only: name it (the latest sale notice or its publication, the order under Section 14, the notice of the "
    "executing officer fixing possession, or the taking of symbolic possession), its date and the date the "
    "Applicants received it or it was published, as documented, and state that the Application is filed "
    "within 45 days as prescribed in Section 17(1) of the SARFAESI Act (verify). Where documented, add the "
    "date on which certified copies of the Section 14 record were obtained and that the cause of action "
    "continues (possession fixed on the documented date). Do not state a last date. Never concede that an "
    "earlier measure is out of time, never mention delay and never add a condonation paragraph unless the "
    "lawyer's guidance asks for it: if the documents suggest that an earlier measure falls outside 45 days, "
    f"keep that out of the text and explain it in review_note with needs_review. {_STYLE}"
)
_SA_FACTS: Final = (
    "Write the facts in 12 to 25 numbered paragraphs, in this order and only as the documents support them: "
    "the Applicants and their capacities (death and legal heirs, authority letter or power of attorney); the "
    "Defendant and its constitution; the schedule property; the facility (sanction date and amount, account, "
    "rate, tenure, EMI, enhancements, loan agreement, security document); repayments, including those after "
    "the NPA date; the reason for any default, briefly; the NPA classification and any inconsistent NPA "
    "dates; the demand notice under Section 13(2) (date, amount, as-on date, addressees, mode and date of "
    "service, defects on its face); any objection under Section 13(3A) and the reply or silence; the "
    "possession notice and its publication; the Section 14 application, its affidavit, the order and the "
    "notice of the executing officer with the date and time fixed; the sale notice (date, newspapers, "
    "auction date, reserve price, amount claimed); OTS, restructuring or document requests; earlier "
    "proceedings, all disclosed; the urgency (verify each provision). State here every fact the grounds will "
    f"use. {_DEFINED_TERMS} {_ANNEXURES} {_DEFENDANT_CASE} {_NO_ANALYSIS} Keep consequences to what is "
    "documented ('the Applicants will lose the schedule property'). End with: 'Being aggrieved by the "
    "illegal measures of the Defendant, the Applicants are constrained to approach this Hon'ble Tribunal on "
    f"the following, amongst other, grounds, which are taken without prejudice to one another.' {_STYLE}"
)
_SA_GROUNDS: Final = (
    "Write 6 to 20 grounds lettered 'A.', 'B.' …, each opening with a one-sentence proposition, then the "
    "rule, the documented fact (by its defined term and annexure letter) and the consequence ('no notice in "
    "the eye of law', 'void ab initio', 'falls with it'). Add no new facts: rely only on the facts section. "
    "Lead with the foundational defect (normally the demand notice under Section 13(2), or the NPA "
    "classification) and chain every later measure to it. Use only grounds the documents support, from this "
    "library (verify each): A wrong or premature NPA classification under the RBI norms; B demand notice "
    "under Section 13(2)/(3) not served under Rule 3 of the Security Interest (Enforcement) Rules, 2002, "
    "without break-up, rate or period, unsigned, by an officer below Rule 2(a), not addressed to every "
    "borrower, heir or guarantor or to a deceased borrower, silent on redemption under Section 13(8); C "
    "objection under Section 13(3A) not decided with reasons within 15 days; D possession within 60 days of "
    "receipt, or a different demand-notice date recited; E Rule 8: possession notice not served, affixed or "
    "published in two newspapers (one vernacular) within 7 days, no panchnama; F Section 14: affidavit "
    "lacking clauses (i) to (ix) of the first proviso, no satisfaction recorded, mechanical or ex parte "
    "order, order against a dead person, sub-delegation by the executing officer, too short a notice; G sale "
    "under Rules 8 and 9: short notice, no valuation, reserve price far below value, more property than "
    "needed; H amount unreconciled across notices, penal charges without basis, payments not credited, "
    "documents withheld; I security or title defects, asset outside Section 31; J status (did not sign, heir "
    "liable only to the estate, ARC assignment not proved, tenant under Harshad Govardhan Sondagar v. "
    "International Assets Reconstruction Co. Ltd. – verify, bona fide purchaser); K equity (OTS ignored, "
    "substantial payments, only residence); L a drastic measure demands strict compliance. Never volunteer a "
    "weakness; drop a ground the documents contradict and say why in review_note. Cite no judgment the "
    "lawyer's guidance does not name; suggest authorities only in review_note. Last ground: without "
    "prejudice and without admitting liability, the Applicants crave leave to add, alter or amend these "
    f"grounds. {_STYLE}"
)
_SA_RELIEFS: Final = (
    "Start with the paragraph 'In view of the facts and grounds stated above, the Applicants pray that this "
    "Hon'ble Tribunal may be pleased to:' and then the prayers lettered 'a.', 'b.' …, choosing from this "
    "menu only what the facts and grounds support, the foundational defect first: allow the Application with "
    "costs; hold and declare the demand notice under Section 13(2) illegal, void and non est; quash and set "
    "aside the possession notice(s), the order under Section 14 and the notice of the executing officer, the "
    "sale notice and the e-auction, or set aside a sale; declare the NPA classification contrary to the RBI "
    "guidelines and direct reclassification; declare the amount claimed excessive and direct a true account "
    "crediting all payments and reversing unauthorised charges; direct the Defendant to produce on oath the "
    "loan and security documents, the statement of account, valuation reports, postal proofs and "
    "publications (and for an asset reconstruction company the assignment deed and its schedule), with "
    "liberty to amend; restore possession under Section 17(3) (verify) where possession was taken; restrain "
    "further measures; direct the Defendant to consider a one-time settlement (only if the lawyer's guidance "
    "asks); any other relief. Close with the paragraph 'For this act of kindness, the Applicants shall ever "
    f"pray.' {_STYLE}"
)
_SA_INTERIM: Final = (
    "Write one paragraph that the Applicants have a prima facie case, that the balance of convenience lies "
    "in their favour and that they will suffer irreparable loss, with the documented facts (the action "
    "threatened and its date and time). Then the paragraph 'Pending the hearing and final disposal of the "
    "present Application, the Applicants pray that this Hon'ble Tribunal may be pleased to:' and the interim "
    "prayers lettered afresh 'a.', 'b.' …, as the stage of the measures requires: stay the operation, effect "
    "and execution of the order under Section 14, the notice of the executing officer and the possession or "
    "e-auction fixed on the documented date; restrain the Defendant, its officers and agents and the "
    "executing officer from taking physical possession; status quo as to possession and title; restrain the "
    "creation of third-party rights; if the auction may be held before the hearing, restrain confirmation of "
    "the sale, acceptance of the balance price, issue of a sale certificate and delivery of possession; "
    "production of the records; ad-interim ex parte relief in these terms in view of the extreme urgency "
    f"(verify each provision). {_STYLE}"
)
_SA_SCHEDULE: Final = (
    "Describe the schedule property exactly as the title deed, the mortgage or the notices describe it: one "
    "paragraph beginning 'All that piece and parcel of' (unit or flat, floor, building, plot, survey or CTS "
    "number, area, village, taluka, district, local authority), then one paragraph with the boundaries on "
    "four lines: 'On or towards the East: …', 'West: …', 'South: …', 'North: …'. Where the documents "
    "describe the property differently, follow the title document and note the difference in review_note "
    f"with needs_review. {_STYLE_BLOCK}"
)

SECURITISATION_APPLICATION: Final[TemplateSpec] = _template(
    name="Securitisation Application (SARFAESI Act s.17) – DRT",
    language="en",
    description=(
        "Securitisation Application under Section 17(1) of the SARFAESI Act, 2002 before a Debts Recovery "
        "Tribunal, in the heads of the prescribed form: cause title with the full array of parties, "
        "particulars of the parties, jurisdiction, limitation, facts, grounds, reliefs, interim reliefs, "
        "matter not pending, fee, index, enclosures, signatures, schedule of property and verification. For "
        "borrowers, guarantors, legal heirs and other persons aggrieved by measures under Section 13(4) or "
        "Section 14."
    ),
    case_type="sarfaesi",
    procedural_stage="filing",
    objective="securitisation_application",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            f"{_COURT}\n\n(Application under Section 17(1) of the Securitisation and Reconstruction of "
            "Financial Assets and Enforcement of Security Interest Act, 2002)\n\n"
            f"{_SA_NO}",
        ),
        _ai("cause_title_parties", "Parties (cause title)", _SA_PARTIES),
        _fixed("application_title", "Title", "DETAILS OF APPLICATION"),
        _fixed(
            "particulars_of_applicants",
            "1. PARTICULARS OF THE APPLICANTS",
            "(i) Name of the Applicants: As stated in the cause title above.\n\n"
            "(ii) Address of the Applicants: As stated in the cause title above.\n\n"
            "(iii) Address for service of all notices: Through their Advocate, {{advocate.name}}, "
            "{{advocate.designation}}, {{advocate.office_address}}, Mobile: {{advocate.phone}}, E-mail: "
            "{{advocate.email}}.",
        ),
        _fixed(
            "particulars_of_defendant",
            "2. PARTICULARS OF THE DEFENDANT",
            "(i) Name of the Defendant: As stated in the cause title above.\n\n"
            "(ii) Office address of the Defendant: As stated in the cause title above.\n\n"
            "(iii) Address for service of all notices: As stated in the cause title above.",
        ),
        _ai("jurisdiction", "3. JURISDICTION OF THE TRIBUNAL", _SA_JURISDICTION),
        _ai("limitation", "4. LIMITATION", _SA_LIMITATION),
        _ai("facts", "5. FACTS OF THE CASE", _SA_FACTS),
        _ai("grounds", "6. GROUNDS FOR RELIEF WITH LEGAL PROVISIONS", _SA_GROUNDS),
        _ai("reliefs", "7. RELIEFS SOUGHT", _SA_RELIEFS),
        _ai("interim_reliefs", "8. INTERIM ORDER, IF PRAYED FOR", _SA_INTERIM),
        _fixed(
            "matter_not_pending",
            "9. MATTER NOT PENDING WITH ANY OTHER COURT, ETC.",
            "The Applicants further declare that the matter regarding which this Application has been made "
            "is not pending before any court of law or any other authority or any other Tribunal, save as "
            "disclosed hereinabove.",
        ),
        _fixed(
            "fee_particulars",
            "10. PARTICULARS OF FEE PAID",
            "The Applicants have paid the Tribunal fee of Rs. [[MISSING: Tribunal fee]]/- and the "
            "Vakalatnama fee of Rs. [[MISSING: Vakalatnama fee]]/- online, Transaction No. [[MISSING: "
            "transaction number or PFMS order code]], dated [[MISSING: date of payment]].",
        ),
        _fixed(
            "details_of_index",
            "11. DETAILS OF INDEX",
            "An index in duplicate containing the details of the documents relied upon by the Applicants is "
            "enclosed.",
        ),
        _fixed(
            "list_of_enclosures", "12. LIST OF ENCLOSURES", "As per the List of Documents annexed hereto."
        ),
        _fixed(
            "signature",
            "Signature",
            f"{_PLACE_DATE}\n\n……………………………………\nApplicant(s)\n\n{_ADVOCATE_SIGNS}",
        ),
        _ai("schedule_of_property", "SCHEDULE OF PROPERTY", _SA_SCHEDULE),
        _fixed(
            "verification",
            "Verification",
            _verification(
                "do hereby state on solemn affirmation that the contents of paragraphs 1 to 5 and 9 to 12 "
                "above are true to my/our own knowledge and belief and are based on the record, and that the "
                "contents of paragraphs 6 to 8 are based on legal advice, which I/we believe to be true. "
                "I/We have not suppressed any material fact."
            ),
        ),
        _fixed("deponent_signature", "Signature of the deponents", _DEPONENT_SIGNS),
    ],
)


# =========================================================================== 2 Synopsis and list of dates
SYNOPSIS_SA: Final[TemplateSpec] = _template(
    name="Synopsis and list of dates – Securitisation Application (DRT)",
    language="en",
    description=(
        "Synopsis and list of dates and events for the front of a Securitisation Application under Section "
        "17 of the SARFAESI Act, 2002: a short narrative of the case and a dated chronology from the "
        "sanction of the loan to the threatened action, each event naming its document and its key defect."
    ),
    case_type="sarfaesi",
    procedural_stage="filing",
    objective="synopsis",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title(_SA_NO, "SYNOPSIS")),
        _ai(
            "synopsis",
            "Synopsis",
            "Write a synopsis of three to five short paragraphs, unnumbered: who the Applicants are and "
            "their capacity; the facility and the schedule property; the measures challenged with their "
            "defined terms and dates, the foundational defect first (normally the demand notice under "
            "Section 13(2) – verify) and the later measures chained to it; the action now threatened, with "
            "its date and time, and why the matter is urgent. Plead only what the documents support and "
            f"never volunteer a weakness (put it in review_note). {_DEFINED_TERMS} {_STYLE}",
        ),
        _ai(
            "list_of_dates",
            "LIST OF DATES AND EVENTS",
            "Write the chronology, one paragraph per event, in date order from the sanction of the loan to "
            "the action now threatened, each written as 'dd.mm.yyyy – event' (the date, a space, an en dash, "
            "a space, then the event). Do not number the rows: the table numbers them. Each event names its "
            "document by its defined term and, where the documents show it, its key defect (for example "
            "'Demand Notice under Section 13(2) (verify) issued without the break-up of the amount'). Use "
            "only dates the documents give; an event whose date is missing starts with a [[MISSING: …]] "
            f"placeholder before the dash. {_STYLE_BLOCK}",
        ),
        _fixed(
            "closing",
            "Closing",
            "Hence this Securitisation Application under Section 17(1) of the SARFAESI Act, 2002.",
        ),
        _fixed("signature", "Signature", f"{_PLACE_DATE}\n\n{_ADVOCATE_SIGNS}"),
    ],
)


# =========================================================================== 3-4 Affidavits in support
_AFFIDAVIT_DEPONENT: Final = (
    "Write only the opening paragraph of the affidavit, unnumbered: 'I/We, NAME, Age: …, Occupation: …, "
    "residing at …, the Applicant(s) above named,' for each deponent as documented (use 'I' or 'We' as the "
    "number of deponents requires); if one applicant signs for the others, add 'duly authorised to sign and "
    "verify on behalf of Applicant Nos. …' as the authority letter or power of attorney in the documents "
    "shows; end with 'do hereby state and submit on solemn affirmation as under:'. Use the lawyer's guidance "
    f"to identify the deponents. {_STYLE_BLOCK}"
)


def _affidavit_application(paper: str, extra: str) -> str:
    return (
        "Write numbered paragraphs starting at '1.'. '1. I/We say that I am / we are the Applicant(s) in "
        f"the accompanying {paper} and am/are conversant with the facts of the case and competent to depose "
        f"to them.' {extra} {_DEFINED_TERMS} {_STYLE}"
    )


AFFIDAVIT_SA: Final[TemplateSpec] = _template(
    name="Affidavit in support – Securitisation Application (DRT)",
    language="en",
    description=(
        "Affidavit of the Applicants in support of a Securitisation Application under Section 17 of the "
        "SARFAESI Act, 2002: deponents and their authority, the measures challenged, the vernacular "
        "explanation, true copies, no other proceeding, no suppression, jurat and identification."
    ),
    case_type="sarfaesi",
    procedural_stage="filing",
    objective="affidavit",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            _cause_title(_SA_NO, "AFFIDAVIT IN SUPPORT OF THE SECURITISATION APPLICATION"),
        ),
        _ai("deponent", "Deponents", _AFFIDAVIT_DEPONENT),
        _ai(
            "statements",
            "Statements",
            _affidavit_application(
                "Securitisation Application",
                "Then exactly one more paragraph, '2.': that the Applicants have filed the accompanying "
                "Securitisation Application under Section 17 of the SARFAESI Act (verify) challenging the "
                "measures of the Defendant, named with their defined terms and dates, in respect of the "
                "schedule property.",
            ),
        ),
        _fixed(
            "formal_statements",
            "Formal statements",
            "3. I/We say that I/we have read the accompanying Securitisation Application and its contents "
            "have been explained to me/us in [[MISSING: language in which the contents were explained]] by "
            "my/our Advocate. The facts stated therein are true to my/our own knowledge and the records, and "
            "the grounds and the prayers are based on legal advice, which I/we believe to be true.\n\n"
            "4. I/We say that the documents annexed to the Securitisation Application are true copies of "
            "their originals.\n\n"
            "5. I/We say that no other proceeding regarding the same subject matter is pending before any "
            "court, tribunal or authority, save as disclosed in the Securitisation Application.\n\n"
            "6. I/We say that I/we have not suppressed any material fact.\n\n"
            "Hence this affidavit.",
        ),
        _fixed(
            "jurat",
            "Jurat",
            "Whatever is stated hereinabove is true and correct to my/our knowledge and belief.\n\n"
            "Solemnly affirmed at [[MISSING: place of affirmation]] on {{today}}.",
        ),
        _fixed("deponent_signature", "Signature of the deponents", f"{_DEPONENT_SIGNS}\n\nBefore me"),
    ],
)

AFFIDAVIT_IA: Final[TemplateSpec] = _template(
    name="Affidavit in support – Interim Application (DRT)",
    language="en",
    description=(
        "Affidavit of the Applicants in support of an Interim Application (stay, amendment or other) in a "
        "Securitisation Application before a Debts Recovery Tribunal: deponents, the application and the "
        "action threatened, the vernacular explanation, reliance on the Securitisation Application, true "
        "copies, the three tests for interim relief, no suppression, jurat and identification."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="affidavit",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            _cause_title(_IA_IN_SA, "AFFIDAVIT IN SUPPORT OF THE INTERIM APPLICATION"),
        ),
        _ai("deponent", "Deponents", _AFFIDAVIT_DEPONENT),
        _ai(
            "statements",
            "Statements",
            _affidavit_application(
                "Interim Application",
                "Then exactly two more paragraphs: '2.' that the Applicants have filed the Securitisation "
                "Application and the accompanying Interim Application seeking the relief the lawyer's "
                "guidance or the documents show (for example a stay of the physical possession or e-auction "
                "fixed on the documented date and time) in respect of the schedule property; '3.' the action "
                "threatened and why the loss it causes cannot be compensated in money, only as documented.",
            ),
        ),
        _fixed(
            "formal_statements",
            "Formal statements",
            "4. I/We say that I/we have read the accompanying Interim Application and its contents have been "
            "explained to me/us in [[MISSING: language in which the contents were explained]] by my/our "
            "Advocate. The facts stated therein are true to my/our own knowledge and the records, and the "
            "grounds and the prayers are based on legal advice, which I/we believe to be true. I/We rely "
            "upon the affidavit filed in support of the Securitisation Application.\n\n"
            "5. I/We say that the documents annexed to the Interim Application are true copies of their "
            "originals; the documents already annexed to the Securitisation Application are not annexed "
            "again and are relied upon.\n\n"
            "6. I/We say that the Applicants have a prima facie case, that the balance of convenience lies "
            "in their favour and that they will suffer irreparable loss unless the relief sought is "
            "granted.\n\n7. I/We say that I/we have not suppressed any material fact.\n\n"
            "Hence this affidavit.",
        ),
        _fixed(
            "jurat",
            "Jurat",
            "Whatever is stated hereinabove is true and correct to my/our knowledge and belief.\n\n"
            "Solemnly affirmed at [[MISSING: place of affirmation]] on {{today}}.",
        ),
        _fixed("deponent_signature", "Signature of the deponents", f"{_DEPONENT_SIGNS}\n\nBefore me"),
    ],
)


# =========================================================================== 5 Stay application
# verify (advocate): SARFAESI Act ss.13(4), 13(13), 14, 17; Security Interest (Enforcement) Rules, 2002 r.8;
# Section 17 has no statutory pre-deposit; the sub-delegation rulings of the Bombay High Court.
_STAY_MAIN: Final = (
    "Write numbered paragraphs starting at '1.'. If the documents show that one applicant signs for the "
    "others (authority letter or power of attorney) or that a borrower has died and which applicants are the "
    "legal heirs, say so first. Then: 'The Applicants have filed the accompanying Securitisation Application "
    'under Section 17(1) of the SARFAESI Act, 2002 (hereinafter "the SARFAESI Act") challenging\' the '
    "measures, with defined terms and dates (the order under Section 14, the authority and case number that "
    "passed it, the notice of the executing officer – verify), 'and all consequential measures', and that "
    "the present Application seeks a stay of the action fixed on the documented date and time pending the "
    "final disposal of the Securitisation Application. Then: 'The Applicants prefer the present Application "
    "inter alia seeking an interim order restraining the Defendant, its agents, representatives and "
    "servants,' the executing officer 'or any other officer from taking any coercive steps, including' the "
    "threatened action, 'in respect of the following property:', followed by one paragraph describing the "
    "property exactly as documented with its boundaries and '(hereinafter \"the schedule property\")'. Last, "
    "verbatim: 'The Applicants repeat, reiterate, confirm and adopt all that is stated in the said "
    "Securitisation Application and submit that the same may be treated as part and parcel of the present "
    "Interim Application, and that all the facts, averments, grounds, submissions and annexures referred to "
    f"and relied upon therein may be read and considered along with it.' {_DEFINED_TERMS} {_STYLE}"
)
_STAY_FACTS: Final = (
    f"{_CONTINUE_NUMBERS} Write 6 to 20 short paragraphs in date order, each from a document: the loan "
    "(type, sanction date, amount, account, security); the payment history and the cause of any default, "
    "briefly; the NPA classification, the demand notice under Section 13(2) (date, amount, mode of service), "
    "any objection under Section 13(3A) and the reply, and the possession under Section 13(4) with its "
    "publication; the Section 14 application (authority, case number, date, deponent), the order and the "
    "appointment of the executing officer; the possession or sale notice (date, receipt, affixing or "
    "publication, the date and time of the action) and any police-assistance letter; the date of knowledge "
    "and that the Applicants approached this Hon'ble Tribunal immediately; earlier proceedings and "
    "settlement correspondence (verify each provision). If the documents show an earlier interim application "
    "or order in this Securitisation Application, add its number, the order and its terms, any undertaking, "
    "deposits and OTS offers, and close that part with 'The Applicants request this Hon'ble Tribunal to "
    f"consider the earlier grounds as integral to this Application as if reproduced herein.' {_ANNEXURES} "
    f"{_DEFENDANT_CASE} Last paragraph: 'Unless' the measures by their defined terms 'are stayed,' the "
    "documented harm 'will occur before the Securitisation Application can be heard. The Applicants are "
    "therefore constrained to move the present Application on the following, amongst other, grounds, which "
    "are taken without prejudice to one another and in addition to the grounds urged in the Securitisation "
    "Application.' Mention an amendment application only if the lawyer's guidance says one is filed. "
    f"{_STYLE}"
)
_STAY_GROUNDS: Final = (
    "Write 8 to 16 grounds lettered 'A.', 'B.' …, each opening with one proposition sentence followed by "
    "three to eight sentences that cite the notice, order or affidavit concerned by its defined term. Put "
    "first the strongest point, ideally one shown by the Defendant's own documents or a pure question of "
    "law, and add no new facts. Use only grounds the documents support (verify each provision): the demand "
    "notice under Section 13(2) lacks the particulars of Section 13(3), is unsigned, was not served under "
    "Rule 3 or not on every borrower, guarantor or heir, so the objection under Section 13(3A) was lost or "
    "not decided; a wrongful NPA classification; Section 13(4) and Rule 8 not complied with (service, "
    "affixing, publication in two newspapers, premature possession); the Section 14 affidavit lacks the "
    "declarations of clauses (i) to (ix) of the first proviso, the order is mechanical or ex parte, the "
    "amount or property differs, the officer was not competent, the application suppressed the pending "
    "Securitisation Application, an order or a death; sub-delegation by the executing officer; a defective "
    "notice of possession or sale, too short a period, a reserve price far below value, no fresh valuation; "
    "an inflated or unreconciled amount; equity (years of payment, OTS offered, the only home or "
    "livelihood). For a tenant, the tenancy grounds under Harshad Govardhan Sondagar v. International Assets "
    "Reconstruction Co. Ltd. (verify). Cite no judgment the lawyer's guidance does not name; suggest "
    "authorities only in review_note. Never volunteer a weakness; drop a ground the documents contradict "
    f"and say why in review_note. {_STYLE}"
)
_STAY_TESTS: Final = (
    "Continue the lettering of the grounds (previous_sections) with four to six grounds. Prima facie case: "
    "the strongest documented defects in one paragraph. Balance of convenience: the security is immovable "
    "and will remain intact, a stay at most postpones the Defendant's action while a refusal causes the very "
    "injury the Securitisation Application seeks to prevent, and the Applicants seek no liberty to deal with "
    "the property (Section 13(13) – verify). Irreparable loss: the documented facts (residence or business, "
    "aged, minor or ill members, third-party rights, the Securitisation Application becoming infructuous). "
    "Bona fides: 'Without prejudice to their contentions and without admitting the liability or the amount "
    "claimed, the Applicants are ready and willing to' abide by such directions as this Hon'ble Tribunal may "
    "issue; name a deposit, regularisation or one-time settlement only if the lawyer's guidance gives it. "
    "Urgency: the action is fixed on the documented date and time, and if notice must be served and a reply "
    "awaited, it will be carried out in the meantime and the object of the Application defeated, so this is "
    f"a fit case for ad-interim ex parte relief. {_STYLE}"
)
_STAY_PRAYER: Final = (
    "Start with the paragraph 'In the premises aforesaid, the Applicants most respectfully pray that this "
    "Hon'ble Tribunal may be pleased to:' and then the prayers lettered 'a.', 'b.' …, choosing from this "
    "menu what the facts support: allow the Application; pending the Securitisation Application, stay the "
    "operation, effect and execution of the order under Section 14 and of the possession or sale notice, "
    "including the action fixed on the documented date and time; restrain the Defendant, its Authorised "
    "Officer, officers, agents, servants and assigns and the executing officer (Tahsildar, Circle Officer, "
    "Court Commissioner or police) from taking physical possession or disturbing the Applicants' possession; "
    "status quo as to possession and title; restrain sale, transfer or the creation of third-party rights; "
    "if the auction is held before the hearing, restrain confirmation of the sale, acceptance of the balance "
    "price, issue of a sale certificate and delivery of possession; direct production of the loan and "
    "security documents and the statement of account; ad-interim ex parte relief in these terms, with "
    "liberty to serve an authenticated copy on the Defendant, the executing officer and the police station; "
    "any other relief (verify each provision). Do not ask for final reliefs such as quashing the notice. "
    f"Close with the paragraph 'For this act of kindness, the Applicants shall ever pray.' {_STYLE}"
)

STAY_APPLICATION: Final[TemplateSpec] = _template(
    name="Stay application – Interim Application in a Securitisation Application (DRT)",
    language="en",
    description=(
        "Interim Application for ad-interim and interim stay in a Securitisation Application under Section "
        "17 of the SARFAESI Act, 2002, against physical possession, an e-auction or the confirmation of a "
        "sale: the main proceeding and the property, facts, grounds, the three tests and urgency, prayers, "
        "verification and the back docket."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="interim_application",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title(_IA_IN_SA, "APPLICATION FOR AD-INTERIM STAY")),
        _fixed("opening", "Opening", _OPENING),
        _ai("main_proceeding", "Main proceeding and property", _STAY_MAIN),
        _ai("facts", "FACTS OF THE CASE", _STAY_FACTS),
        _ai("grounds", "GROUNDS", _STAY_GROUNDS),
        _ai("interim_tests", "Prima facie case, balance of convenience, urgency", _STAY_TESTS),
        _fixed(
            "closing_statements",
            "Closing statements",
            "The Applicants have not suppressed any material fact and crave leave to add to, alter or amend "
            "the foregoing grounds and to place further documents on record as and when necessary.\n\n"
            "The fee of Rs. [[MISSING: fee for the Interim Application]]/- for this Application has been "
            "paid online vide [[MISSING: receipt or transaction number]] dated [[MISSING: date of payment]].",
        ),
        _ai("prayer", "PRAYER", _STAY_PRAYER),
        _fixed(
            "signature", "Signature", f"{_PLACE_DATE}\n\n……………………………………\nApplicant(s)\n\n{_ADVOCATE_SIGNS}"
        ),
        _fixed(
            "verification",
            "Verification",
            _verification(
                "do hereby verify that the contents of paragraphs 1 to [[MISSING: number of the last "
                "paragraph of facts]] above are true to my/our own knowledge and to information derived from "
                "the records, which I/we believe to be true, that the grounds and the prayers are based on "
                "legal advice, which I/we believe to be true, and that I/we have not suppressed any material "
                "fact."
            ),
        ),
        _fixed("deponent_signature", "Signature of the deponents", _DEPONENT_SIGNS),
        _fixed("docket", "Docket", _docket(_IA_IN_SA, "INTERIM STAY APPLICATION")),
    ],
)


# =========================================================================== 6 General interim application
# verify (advocate): the relief and its provision depend on the application (for example the scope of
# Section 13(8) after the 2016 amendment for an extension of time to redeem; the second proviso to Section
# 18(1) SARFAESI Act, not Section 21 RDB Act, for a pre-deposit waiver in a SARFAESI appeal).
GENERAL_IA: Final[TemplateSpec] = _template(
    name="Interim application – general (DRT)",
    language="en",
    description=(
        "Interim or miscellaneous application in a pending matter before a Debts Recovery Tribunal (for "
        "example extension of time, withdrawal of a Securitisation Application, deferment of possession, "
        "production of documents): title naming the relief, background, facts, grounds, prayer, verification "
        "and the back docket. The relief is taken from the advocate's guidance."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="interim_application",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            f"{_COURT}\n\n{_IA_IN_CASE}\n\n{_PARTIES}",
        ),
        _ai(
            "title",
            "Title",
            "Write only the title of the application, in capitals, as one short paragraph: 'APPLICATION FOR' "
            "followed by the relief the lawyer's guidance asks for (for example 'APPLICATION FOR EXTENSION "
            "OF TIME' or 'APPLICATION FOR WITHDRAWAL OF THE SECURITISATION APPLICATION'), without any "
            "statutory section and without parties or case numbers. If the guidance names no relief, write "
            f"'APPLICATION FOR [[MISSING: relief sought]]'. {_NO_NOTES}",
        ),
        _fixed("opening", "Opening", "The Applicants most respectfully submit as under:"),
        _ai(
            "background",
            "Background",
            "Write one to three numbered paragraphs starting at '1.': the main proceeding (its nature, the "
            "measures or claim in issue by their defined terms and dates), its present stage, and the "
            "earlier orders, undertakings or deposits in it, as documented, each order by its date and terms "
            f"(verify each provision). {_DEFINED_TERMS} {_STYLE}",
        ),
        _ai(
            "facts",
            "Facts",
            f"{_CONTINUE_NUMBERS} Write three to ten paragraphs on the facts that give rise to the relief "
            "the lawyer's guidance asks for, in date order and only as the documents support them "
            "(settlement or payments made, letters of the Defendant, notices received, finance arranged). "
            f"{_ANNEXURES} {_DEFENDANT_CASE} {_NO_ANALYSIS} {_STYLE}",
        ),
        _ai(
            "grounds",
            "GROUNDS",
            "Write three to eight grounds lettered 'A.', 'B.' …, each opening with one proposition sentence: "
            "why the relief is necessary, the Applicants' bona fides, that no prejudice is caused to the "
            "Defendant, the balance of convenience and any undertaking the lawyer's guidance gives. Add no "
            "new facts; cite no judgment the lawyer's guidance does not name and no provision you are unsure "
            "of (verify each provision). Name a deposit or settlement offer only if the guidance gives it, "
            f"'without prejudice and without admitting liability'. {_STYLE}",
        ),
        _ai(
            "prayer",
            "PRAYER",
            "Start with the paragraph 'In the premises aforesaid, the Applicants most respectfully pray that "
            "this Hon'ble Tribunal may be pleased to:' and then the prayers lettered 'a.', 'b.' …: the main "
            "relief the lawyer's guidance asks for, an alternative relief if the guidance gives one, interim "
            "relief pending the hearing of the application where the facts call for it, and any other relief "
            "this Hon'ble Tribunal deems fit (verify each provision). Close with the paragraph 'For this act "
            f"of kindness, the Applicants shall ever pray.' {_STYLE}",
        ),
        _fixed(
            "signature", "Signature", f"{_PLACE_DATE}\n\n……………………………………\nApplicant(s)\n\n{_ADVOCATE_SIGNS}"
        ),
        _fixed(
            "verification",
            "Verification",
            _verification(
                "do hereby verify that the contents of paragraphs 1 to [[MISSING: number of the last "
                "paragraph of facts]] above are true to my/our own knowledge and to information derived from "
                "the records, which I/we believe to be true, that the grounds and the prayers are based on "
                "legal advice, which I/we believe to be true, and that I/we have not suppressed any material "
                "fact."
            ),
        ),
        _fixed("deponent_signature", "Signature of the deponents", _DEPONENT_SIGNS),
        _fixed("docket", "Docket", _docket(_IA_IN_CASE, "INTERIM APPLICATION")),
    ],
)


# =========================================================================== 7 Praecipe, letter form
PRAECIPE_LETTER: Final[TemplateSpec] = _template(
    name="Praecipe – urgent hearing, letter form (DRT)",
    language="en",
    description=(
        "Praecipe in letter form asking the Presiding Officer to hear an Interim Application urgently, "
        "before a scheduled physical possession, e-auction or other coercive step: the date sought, the "
        "application, the urgency, the prayer and the back docket."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="praecipe",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            _cause_title(_IA_IN_SA, "APPLICATION FOR URGENT HEARING OF THE INTERIM APPLICATION"),
        ),
        _fixed(
            "addressee",
            "Addressee",
            "To,\nThe Registrar / The Presiding Officer,\n{{case.court_name}}.\n\nRespected Sir/Madam,",
        ),
        _ai(
            "request_and_urgency",
            "Request and urgency",
            "Write two or three unnumbered paragraphs in the first person of the advocate. First: 'I am "
            "pleased to place the aforesaid matter before the Hon'ble Presiding Officer on' the date and "
            "time the lawyer's guidance gives (default time 11.00 a.m.; a [[MISSING: …]] placeholder for a "
            "date the guidance does not give; no weekday unless the guidance gives it), and that the "
            "Applicants have filed the Interim Application, described by its relief. Second: 'The urgency is "
            "that' the event threatened, who will carry it out (the Defendant, the Court Commissioner, the "
            "Tahsildar or another authority), the notice that fixed it with its date, and the date and time "
            "fixed, as documented, ending 'Hence, it is necessary to hear the Interim Application before' "
            "that date. Mention an amendment or another application only if the lawyer's guidance says it is "
            f"filed. {_DEFINED_TERMS} {_NO_NOTES} {_NO_IDS} {_FORMAT}",
        ),
        _fixed(
            "closing",
            "Closing",
            "Therefore, it is prayed that, considering the above-mentioned circumstances, this praecipe may "
            "please be allowed and the Interim Application may please be heard. Any other order in favour of "
            "the Applicants may please be passed in the interest of justice.",
        ),
        _fixed("signature", "Signature", f"{_PLACE_DATE}\n\n{_ADVOCATE_SIGNS}"),
        _fixed("docket", "Docket", _docket(_IA_IN_SA, "PRAECIPE")),
    ],
)


# =========================================================================== 8 Praecipe, urgent circulation
# The DRT tabular form (Sr. | Particular | Detail) written as numbered "Particular: detail" paragraphs; row 4
# comes from the case (filing date) and row 12 is the fee paid, so the rows are split across four sections
# (each typed number starts its own list in the filing copy).
_CIRCULATION_ROWS: Final = (
    "Write each row as one paragraph 'N. Particular: detail', the particular exactly as given, the detail "
    "from the documents or the lawyer's guidance, or a [[MISSING: …]] placeholder."
)

PRAECIPE_CIRCULATION: Final[TemplateSpec] = _template(
    name="Praecipe for urgent circulation – tabular form (DRT)",
    language="en",
    description=(
        "Praecipe for urgent circulation of Interim Applications in a Securitisation Application, in the "
        "tabular form of the Debts Recovery Tribunal written as numbered particulars: date sought, status of "
        "the party, urgency, filing date, the dates of the SARFAESI measures, outstanding amount, property, "
        "fee, prayer and the back docket."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="praecipe",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title(_IA_IN_SA, "PRAECIPE FOR URGENT CIRCULATION")),
        _fixed(
            "addressee",
            "Addressee",
            "To,\nThe Hon'ble Presiding Officer / Registrar,\n{{case.court_name}}.\n\nRespected Sir/Madam,",
        ),
        _ai(
            "opening",
            "Opening",
            "Write one unnumbered paragraph: 'The Applicants respectfully submit this Praecipe seeking "
            "urgent circulation and listing of the above Interim Application(s), being the' applications the "
            "lawyer's guidance names (only the stay application if it names none; never an amendment "
            "application it does not name), 'filed in the above Securitisation Application, before this "
            "Hon'ble Tribunal at the earliest, and in any event before' the date of the threatened action as "
            f"documented, 'for the reasons and on the details set out below:'. {_NO_NOTES} {_FORMAT}",
        ),
        _ai(
            "particulars_urgency",
            "Particulars 1 to 3",
            "Write exactly three rows. '1. Date of Circulation Sought:' the date the lawyer's guidance "
            "gives. '2. Status of Party:' Borrower, Co-borrower, Guarantor, Mortgagor, Legal heir, Third "
            "party, Tenant or Auction purchaser, as the documents show. '3. Urgency/Reason:' the scheduled "
            "possession or sale, the notice that fixed it with its date, the authority that will act and the "
            f"date and time fixed. {_CIRCULATION_ROWS} {_NO_NOTES} {_FORMAT}",
        ),
        _fixed(
            "particulars_filing",
            "Particular 4",
            "4. Date of Filing of Securitisation Application: {{case.filing_date}}",
        ),
        _ai(
            "particulars_measures",
            "Particulars 5 to 11",
            "Write exactly seven rows, numbered 5. to 11.: '5. Date of Section 13(2) Notice:'; '6. Date of "
            "Section 13(4) Notice:' ('Not issued' only if the documents say so); '7. Date of Possession "
            "Notice(s):' with the possession date fixed; '8. Date of Order under Section 14:' with the "
            "authority that passed it; '9. Outstanding Amount:' the amount as per the demand notice and its "
            "date; '10. Property Details:' a short description of the schedule property; '11. Nature of "
            "Property:' Residential, Commercial, Agricultural or Industrial, as documented (verify each "
            f"provision). {_CIRCULATION_ROWS} {_NO_NOTES} {_NO_IDS} {_FORMAT}",
        ),
        _fixed(
            "particulars_fee",
            "Particular 12",
            "12. Details of Payment of Praecipe Fee: Rs. [[MISSING: praecipe fee]]/-, Transaction No. "
            "[[MISSING: transaction number]], PFMS Order No. [[MISSING: PFMS order number]].",
        ),
        _fixed(
            "closing",
            "Closing",
            "In view of the above, it is most respectfully prayed that this Hon'ble Tribunal may be pleased "
            "to allow urgent circulation of the above Interim Application(s) and hear the same before the "
            "date fixed for the action stated above, in the interest of justice.",
        ),
        _fixed("signature", "Signature", f"{_PLACE_DATE}\n\n{_ADVOCATE_SIGNS}"),
        _fixed("docket", "Docket", _docket(_IA_IN_SA, "PRAECIPE FOR URGENT CIRCULATION")),
    ],
)


# =========================================================================== 9-10 Vakalatnama / Vakil Patra
# verify (advocate): the Advocates' Welfare Fund stamp (value set by state law; members only) and the e-DRT
# document-filing fee.
def _vakalatnama_appointment(side: str) -> str:
    return (
        f"I/We, the {side}(s) above named, do hereby appoint:\n\n"
        "{{advocate.name}}\n{{advocate.designation}}\nEnrolment No.: {{advocate.enrolment_no}}\n"
        "Mobile: {{advocate.phone}}\nE-mail: {{advocate.email}}\nOffice: {{advocate.office_address}}\n\n"
        "to appear, act and plead for me/us in the aforesaid matter and in all interim and other "
        "applications arising therefrom, to sign and file all pleadings, affidavits and documents, to "
        "deposit and withdraw fees and amounts, and to do all acts necessary for the conduct of the said "
        "proceedings, which I/we agree to ratify.\n\n"
        "In witness whereof, I/we hereby set and subscribe my/our hand(s) to this writing on {{today}}."
    )


def _vakalatnama_signatures(side: str) -> str:
    return (
        f"Write the signature blocks of the {side}s who sign this Vakalatnama, one paragraph per signing "
        f"party, each with three lines: a dotted line '……………………………………', the role ('{side} No. 1') and "
        "the name in capitals; add a capacity line only as the documents show it ('(for himself and as "
        f"Authority Holder for {side} Nos. 2 to 4)', 'through its Proprietor NAME'). Take the parties from "
        f"the cause title of the case documents and the case metadata. {_NO_NOTES} {_NO_IDS}"
    )


VAKALATNAMA_APPLICANT: Final[TemplateSpec] = _template(
    name="Vakalatnama / Vakil Patra – applicant side (DRT)",
    language="en",
    description=(
        "Vakalatnama (Vakil Patra) of the Applicants in a Securitisation Application before a Debts Recovery "
        "Tribunal: appointment of the advocate with full particulars, the powers granted, the witness "
        "clause, the signatures of the Applicants and the advocate's acceptance."
    ),
    case_type="sarfaesi",
    procedural_stage="filing",
    objective="vakalatnama",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title(_SA_NO, "VAKALATNAMA")),
        _fixed("addressee", "Addressee", "To,\nThe Registrar,\n{{case.court_name}}.\n\nSir/Madam,"),
        _fixed("appointment", "Appointment", _vakalatnama_appointment("Applicant")),
        _fixed("signature", "Place and date", _PLACE_DATE),
        _ai("party_signatures", "Signatures of the Applicants", _vakalatnama_signatures("Applicant")),
        _fixed(
            "acceptance",
            "Acceptance",
            "Accepted\n\n……………………………………\n{{advocate.name}}\nAdvocate for the Applicants",
        ),
    ],
)

VAKALATNAMA_DEFENDANT: Final[TemplateSpec] = _template(
    name="Vakalatnama / Vakil Patra – defendant side (DRT)",
    language="en",
    description=(
        "Vakalatnama (Vakil Patra) of the Defendants in an Original Application of a bank before a Debts "
        "Recovery Tribunal under the Recovery of Debts and Bankruptcy Act, 1993: appointment of the advocate "
        "with full particulars, the powers granted, the witness clause, the signatures of the Defendants and "
        "the advocate's acceptance."
    ),
    case_type="drt_recovery",
    procedural_stage="pleadings",
    objective="vakalatnama",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            _cause_title(
                "{{case.court_case_number}}",
                "VAKALATNAMA",
                parties="{{case.opposing_party}}\n…Applicant\n\nV/s.\n\n{{case.client_name}}\n…Defendants",
            ),
        ),
        _fixed("addressee", "Addressee", "To,\nThe Registrar,\n{{case.court_name}}.\n\nSir/Madam,"),
        _fixed("appointment", "Appointment", _vakalatnama_appointment("Defendant")),
        _fixed("signature", "Place and date", _PLACE_DATE),
        _ai(
            "party_signatures",
            "Signatures of the Defendants",
            _vakalatnama_signatures("Defendant"),
        ),
        _fixed(
            "acceptance",
            "Acceptance",
            "Accepted\n\n……………………………………\n{{advocate.name}}\nAdvocate for the Defendants",
        ),
    ],
)


# =========================================================================== 11-12 Service affidavits
_SERVICE_ATTEMPTS: Final = (
    "Then one numbered paragraph per service attempt shown by the documents (postal receipts, India Post "
    "tracking reports, acknowledged covering letters, e-mails, WhatsApp messages, photographs): 'I say that, "
    "on' the date (and time, if documented), who served, the mode (hand delivery, RPAD, Speed Post, courier, "
    "e-mail, WhatsApp, affixing), the papers served, the recipient and the address, e-mail address or number "
    "used, and the result exactly as recorded (accepted, refused with the reason, delivered, returned with "
    "the postal remark, in transit), each ending 'Hereto marked and annexed is the' proof 'as Annexure "
    "\"X\"', lettered A, B … in order ('Colly' for a bundle). Then: 'Hence, I say that the service upon' the "
    "recipients 'is complete.' only for the recipients the proofs show served; for any other recipient state "
    "plainly that service is not yet complete and why, and flag it in review_note with needs_review. Never "
    "assume a delivery the documents do not show."
)

SERVICE_AFFIDAVIT_PARTY: Final[TemplateSpec] = _template(
    name="Service affidavit – party deponent (DRT)",
    language="en",
    description=(
        "Affidavit of service sworn by an Applicant after a praecipe is allowed: the deponent, the praecipe "
        "and the hearing date, one paragraph per service attempt with its proof as an annexure, the "
        "completion of service, jurat, identification and the back docket."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="service_affidavit",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title("{{case.court_case_number}}", "SERVICE AFFIDAVIT")),
        _ai(
            "deponent",
            "Deponent",
            "Write only the opening paragraph, unnumbered: 'I, NAME, Age: …, Occupation: …, residing at …, "
            "the Applicant No. … above named, duly authorised to sign and verify on behalf of the "
            "Applicants, do hereby state and submit on solemn affirmation as under:', the deponent's details "
            "as documented (the lawyer's guidance names the deponent; drop 'duly authorised …' for a sole "
            f"applicant). {_STYLE_BLOCK}",
        ),
        _ai(
            "service",
            "Service",
            "Write numbered paragraphs starting at '1.': '1. I say that I am the Applicant No. … in the "
            "abovesaid matter.' '2. I say that a praecipe was moved on' its date 'for hearing of' the "
            "Interim Application by its number and relief, and that it was allowed and the matter is kept on "
            f"the hearing date for hearing, as documented. {_SERVICE_ATTEMPTS} {_STYLE}",
        ),
        _fixed(
            "jurat",
            "Jurat",
            "I further say that the contents of this Affidavit are true and correct to the best of my "
            "knowledge, information, belief and records.\n\nHence this affidavit.\n\n"
            "Solemnly affirmed at [[MISSING: place of affirmation]] on {{today}}.",
        ),
        _fixed(
            "deponent_signature",
            "Signature of the deponent",
            f"……………………………………\nDeponent\n\nIdentified by me\n\n{_ADVOCATE_SIGNS}\n\nBefore me",
        ),
        _fixed(
            "docket",
            "Docket",
            _docket("{{case.court_case_number}}", "SERVICE AFFIDAVIT"),
        ),
    ],
)

SERVICE_AFFIDAVIT_ADVOCATE: Final[TemplateSpec] = _template(
    name="Service affidavit – advocate deponent (DRT)",
    language="en",
    description=(
        "Affidavit of service sworn by the Applicants' advocate: the papers served, one paragraph per mode "
        "of service with its proof as an annexure, the completion of service, jurat and the back docket."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="service_affidavit",
    sections=[
        _fixed(
            "cause_title", "Cause title", _cause_title("{{case.court_case_number}}", "AFFIDAVIT OF SERVICE")
        ),
        _fixed(
            "deponent",
            "Deponent",
            "I, {{advocate.name}}, Age: Major, Occupation: Advocate, having office at "
            "{{advocate.office_address}}, Advocate for the Applicants above named, do hereby state on "
            "solemn affirmation as under:",
        ),
        _ai(
            "service",
            "Service",
            "Write numbered paragraphs starting at '1.': '1. I say that I am the Advocate for the Applicants "
            "in the above matter and am conversant with the facts of the service stated below.' '2. I say "
            "that' the papers to be served (the Securitisation Application, the Interim Application, the "
            "notice of the praecipe or of the hearing date) and the direction or hearing date, as "
            f"documented. {_SERVICE_ATTEMPTS} {_STYLE}",
        ),
        _fixed(
            "jurat",
            "Jurat",
            "I say that whatever is stated above is true to my own knowledge and belief and I believe the "
            "same to be true.\n\nHence this affidavit.\n\n"
            "Solemnly affirmed at [[MISSING: place of affirmation]] on {{today}}.",
        ),
        _fixed(
            "deponent_signature",
            "Signature of the deponent",
            "……………………………………\n{{advocate.name}}\nDeponent\nAdvocate for the Applicants\n\nBefore me",
        ),
        _fixed("docket", "Docket", _docket("{{case.court_case_number}}", "AFFIDAVIT OF SERVICE")),
    ],
)


# =========================================================================== 13 Undertaking (advocate)
UNDERTAKING_ADVOCATE: Final[TemplateSpec] = _template(
    name="Undertaking on behalf of the Applicants – advocate, affidavit form (DRT)",
    language="en",
    description=(
        "Undertaking given by the Applicants' advocate on their instructions, in affidavit form, to obtain "
        "interim protection or the deferment of possession: the proceeding, the payment schedule (amounts "
        "and dates only from the advocate's guidance), the relief sought, the default clause and the jurat."
    ),
    case_type="sarfaesi",
    procedural_stage="interim_relief",
    objective="undertaking",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            _cause_title("{{case.court_case_number}}", "UNDERTAKING ON BEHALF OF THE APPLICANTS"),
        ),
        _fixed(
            "deponent",
            "Deponent",
            "I, {{advocate.name}}, Age: Major, Occupation: Advocate, having office at "
            "{{advocate.office_address}}, Advocate for the Applicants herein, do hereby state and submit on "
            "solemn affirmation as under:",
        ),
        _ai(
            "context",
            "Proceeding",
            "Write exactly two numbered paragraphs. '1. I say that the present Securitisation Application "
            "has been preferred challenging' the coercive measures by their defined terms and dates, and the "
            "action now threatened (for example the physical possession fixed on the documented dates under "
            "the notice of the documented authority). '2.' verbatim: 'I state that in order to demonstrate "
            "the bona fides of the Applicants and without prejudice to the rights, contentions and grounds "
            "raised in the present Securitisation Application, and without admitting liability, I hereby "
            "undertake on behalf of the Applicants before this Hon'ble Tribunal as follows:' "
            f"{_DEFINED_TERMS} {_STYLE}",
        ),
        _ai(
            "payment_schedule",
            "Payment schedule",
            "Write the undertakings lettered 'a.', 'b.' …, one per instalment, each 'That the Applicants "
            "undertake and are ready and willing to deposit an amount of Rs. …/- (Rupees … only) with the "
            "Defendant on or before dd.mm.yyyy.', and a last item for the balance only if the lawyer's "
            "guidance gives one. Take every amount, date and time only from the lawyer's guidance (the "
            "client's instructions); never invent, compute or split amounts. If the guidance gives no "
            "schedule, write one item with [[MISSING: …]] placeholders for the amount and the date. Write "
            "each amount in words as well and set needs_review on every item so the advocate checks the "
            "words against the figures. Add a reciprocal obligation of the Defendant only if the guidance "
            f"states one. {_STYLE}",
        ),
        _ai(
            "relief_sought",
            "Relief sought",
            "Write exactly one paragraph numbered '3.': 'I say that in view of the undertaking and "
            "commitment given hereinabove, this Hon'ble Tribunal may be pleased to' grant interim protection "
            "or defer the physical possession fixed on the documented date, as the lawyer's guidance asks, "
            f"'in accordance with law'. {_STYLE}",
        ),
        _fixed(
            "default_clause",
            "Default clause",
            "4. I solemnly state that the Applicants shall abide by the statements and undertakings made "
            "hereinabove without default, and I am aware that any breach thereof shall be viewed seriously "
            "and that, in case of default, the Applicants will hand over peaceful and vacant possession of "
            "the mortgaged property.\n\n"
            "5. I say that the contents of paragraphs 1 to 4 above are true and correct to the best of my "
            "personal knowledge and belief, and nothing material has been concealed therefrom.",
        ),
        _fixed("jurat", "Jurat", "Solemnly affirmed at [[MISSING: place of affirmation]] on {{today}}."),
        _fixed("deponent_signature", "Signature", _ADVOCATE_SIGNS),
    ],
)


# =========================================================================== 14 Memorandum of address
MEMO_OF_ADDRESS: Final[TemplateSpec] = _template(
    name="Memorandum of address – Securitisation Application (DRT)",
    language="en",
    description=(
        "Memorandum of address filed with a Securitisation Application: the addresses of the Applicants and "
        "the Defendant for service of notices and processes, and the address for service upon the Applicants "
        "through their advocate."
    ),
    case_type="sarfaesi",
    procedural_stage="filing",
    objective="memo_of_address",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title(_SA_NO, "MEMORANDUM OF ADDRESS")),
        _fixed(
            "opening",
            "Opening",
            "The addresses of the parties for the purpose of service of notices and processes are as under:",
        ),
        _ai(
            "addresses",
            "Addresses of the parties",
            "Write the addresses as in the cause title. First the paragraph 'Applicants:', then one "
            "paragraph per applicant numbered '1.', '2.' …: the name in capitals and the address as "
            "documented, on separate lines. Then the paragraph 'Defendant:' and one paragraph per defendant "
            "numbered afresh '1.': its name in capitals, 'through its Authorised Officer', and its "
            "registered or head office and the branch office, as documented. An address the documents do not "
            f"give is a [[MISSING: …]] placeholder. {_NO_NOTES} {_NO_IDS}",
        ),
        _fixed(
            "service_address",
            "Address for service",
            "Address for service upon the Applicants: Through their Advocate, {{advocate.name}}, "
            "{{advocate.designation}}, {{advocate.office_address}}, Mobile: {{advocate.phone}}, E-mail: "
            "{{advocate.email}}.\n\n"
            "Hence this Memorandum of Address is filed on behalf of the Applicants.",
        ),
        _fixed("signature", "Signature", f"{_PLACE_DATE}\n\n{_ADVOCATE_SIGNS}"),
    ],
)


# =========================================================================== 15 Docket (back sheet)
DOCKET_SA: Final[TemplateSpec] = _template(
    name="Docket (back sheet) – Securitisation Application (DRT)",
    language="en",
    description=(
        "Back sheet (docket) of a Securitisation Application or of one part of its paper book: forum, case "
        "number, short cause title, the title of the paper between rules, date and the advocate's block. "
        "Change the title for another paper (for example 'SECURITISATION APPLICATION – PART 2' or 'LIST OF "
        "DOCUMENTS')."
    ),
    case_type="sarfaesi",
    procedural_stage="filing",
    objective="docket",
    sections=[_fixed("docket", "Docket", _docket(_SA_NO, "SECURITISATION APPLICATION"))],
)


# =========================================================================== 16 Amendment application
# verify (advocate): Section 22 of the RDB Act (procedure guided by natural justice) and Order VI Rule 17
# CPC by analogy; neither is cited in the firm's own drafts.
AMENDMENT_APPLICATION: Final[TemplateSpec] = _template(
    name="Amendment application with schedule – Securitisation Application (DRT)",
    language="en",
    description=(
        "Interim Application to amend a Securitisation Application after a new possession notice, Section 14 "
        "order, sale notice or other subsequent event, or to add a party: the Securitisation Application and "
        "the case, the subsequent events, grounds, the justification, prayer, verification, the schedule of "
        "amendments keyed to the paragraphs of the Securitisation Application and the back docket."
    ),
    case_type="sarfaesi",
    procedural_stage="pleadings",
    objective="interim_application",
    sections=[
        _fixed("cause_title", "Cause title", _cause_title(_IA_IN_CASE, "APPLICATION FOR AMENDMENT")),
        _fixed("opening", "Opening", _OPENING),
        _ai(
            "case_recap",
            "The Securitisation Application and the case",
            "Write numbered paragraphs starting at '1.'. '1.' verbatim: 'The Applicants have filed the above "
            "Securitisation Application challenging the measures initiated by the Defendant under Sections "
            "13(4) and 14 of the SARFAESI Act on the facts and grounds more particularly set out therein, "
            "and crave leave to refer to and rely upon it as part of this Application.' (verify). Then one "
            "paragraph on the property ('the mortgaged property', described as documented) and four to ten "
            "paragraphs recapitulating the loan, the security, the NPA classification, the demand notice, "
            f"the possession, the Section 14 order and earlier proceedings, as documented. {_DEFENDANT_CASE} "
            f"{_DEFINED_TERMS} {_STYLE}",
        ),
        _ai(
            "subsequent_events",
            "SUBSEQUENT EVENTS",
            f"{_CONTINUE_NUMBERS} Write three to ten paragraphs on the events after the filing of the "
            "Securitisation Application (a new possession notice, Section 14 order or warrant, sale notice, "
            "orders in other proceedings, a legal notice and its reply, or a party left out such as a legal "
            f"heir), in date order (verify each provision). {_ANNEXURES} End with: 'The Applicants are "
            "challenging the above action on the following, amongst other, grounds, which are without "
            "prejudice to one another, and request this Hon'ble Tribunal to treat the earlier grounds as "
            f"integral hereto.' {_STYLE}",
        ),
        _ai(
            "grounds",
            "GROUNDS",
            "Write five to ten grounds lettered 'A.', 'B.' … against the new action, each opening with one "
            "proposition sentence, only as the documents support them (verify each provision): Rule 8 of the "
            "Security Interest (Enforcement) Rules, 2002 not complied with, notice not served on all or not "
            "published in two newspapers, too short a period; the action rests on a defective Section 14 "
            "order; it was scheduled mechanically while the Securitisation Application is pending; "
            "suppression; readiness to pay or a settlement offer (only if the lawyer's guidance gives it); "
            "livelihood or shelter; balance of convenience. For an added party, a ground that the person was "
            "inadvertently not impleaded or is a legal heir and the estate must be fully represented. Add no "
            f"new facts; cite no judgment the lawyer's guidance does not name. {_STYLE}",
        ),
        _fixed(
            "justification",
            "Justification",
            "Certain facts have arisen after the filing of the above Securitisation Application and it is "
            "necessary to incorporate them, and the grounds arising from them, in it. The Applicants "
            "therefore seek leave to amend in terms of the Schedule annexed hereto. The Defendant will have "
            "an opportunity to deal with the amended Securitisation Application, so no prejudice will be "
            "caused to it. The amendment does not change the nature or character of the Securitisation "
            "Application and introduces no inconsistent cause of action. It is therefore just and necessary "
            "that the amendment be allowed in terms of the Schedule.",
        ),
        _ai(
            "prayer",
            "PRAYER",
            "Start with the paragraph 'In the premises aforesaid, the Applicants most respectfully pray that "
            "this Hon'ble Tribunal may be pleased to:' and then the prayers lettered 'a.', 'b.' …: allow the "
            "amendment in terms of the Schedule and bring the subsequent actions on record; allow ancillary "
            "and incidental amendments; permit the addition of the person as Applicant No. … with "
            "consequential changes to the cause title (only if a party is added); pending the application, "
            "restrain the Defendant and the executing officer from taking possession, or continue the "
            "interim order dated … where the documents show one; status quo; costs; any other relief. Close "
            f"with the paragraph 'For this act of kindness, the Applicants shall ever pray.' {_STYLE}",
        ),
        _fixed(
            "signature", "Signature", f"{_PLACE_DATE}\n\n……………………………………\nApplicant(s)\n\n{_ADVOCATE_SIGNS}"
        ),
        _fixed(
            "verification",
            "Verification",
            _verification(
                "do hereby verify that the contents of paragraphs 1 to [[MISSING: number of the last "
                "paragraph of facts]] above are true to my/our own knowledge and to information derived from "
                "the records, which I/we believe to be true, that the grounds and the prayers are based on "
                "legal advice, which I/we believe to be true, and that I/we have not suppressed any material "
                "fact."
            ),
        ),
        _fixed("deponent_signature", "Signature of the deponents", _DEPONENT_SIGNS),
        _ai(
            "schedule",
            "SCHEDULE TO AMENDMENT APPLICATION",
            "Write the schedule of amendments as numbered instructions starting at '1.', each followed by "
            "the text to insert, using only those that apply: 'Amend the cause title and the array of "
            "parties as follows:' (only if a party is added); 'Add the following paragraph(s) after "
            "paragraph ____ appearing in the above Securitisation Application:' with the new paragraphs "
            "numbered with the paragraph number and (A), (B) …; 'Add the following grounds after ground ____ "
            "appearing in the above Securitisation Application:' labelled with that ground's letter and -1, "
            "-2 …; 'Add the following relief after relief ____:' numbered with that relief's letter and (i); "
            "'Add the following interim relief after interim relief ____:'; 'Add the following document(s) "
            "in the Index and the List of Documents as Annexure ____:'. Take the paragraph, ground, relief "
            "and annexure numbers from the Securitisation Application if it is among the documents; "
            "otherwise leave the four underscores as a visible blank and add no explanation. The inserted "
            f"text restates the subsequent events and grounds of this application. {_NO_NOTES} {_NO_IDS} "
            f"{_FORMAT}",
        ),
        _fixed("docket", "Docket", _docket(_IA_IN_CASE, "AMENDMENT APPLICATION")),
    ],
)


IN_DRT_TEMPLATES: Final[tuple[TemplateSpec, ...]] = (
    SECURITISATION_APPLICATION,
    SYNOPSIS_SA,
    AFFIDAVIT_SA,
    VAKALATNAMA_APPLICANT,
    MEMO_OF_ADDRESS,
    DOCKET_SA,
    STAY_APPLICATION,
    AFFIDAVIT_IA,
    PRAECIPE_LETTER,
    PRAECIPE_CIRCULATION,
    SERVICE_AFFIDAVIT_PARTY,
    SERVICE_AFFIDAVIT_ADVOCATE,
    UNDERTAKING_ADVOCATE,
    GENERAL_IA,
    AMENDMENT_APPLICATION,
    VAKALATNAMA_DEFENDANT,
)
"""The sixteen DRT starter templates of the India profile (order = display and install order, after the nine
general ones of :data:`~verdictum.legal_content.in_templates.IN_TEMPLATES`)."""

__all__ = [
    "AFFIDAVIT_IA",
    "AFFIDAVIT_SA",
    "AMENDMENT_APPLICATION",
    "DOCKET_SA",
    "GENERAL_IA",
    "IN_DRT_TEMPLATES",
    "MEMO_OF_ADDRESS",
    "PRAECIPE_CIRCULATION",
    "PRAECIPE_LETTER",
    "SECURITISATION_APPLICATION",
    "SERVICE_AFFIDAVIT_ADVOCATE",
    "SERVICE_AFFIDAVIT_PARTY",
    "STAY_APPLICATION",
    "SYNOPSIS_SA",
    "UNDERTAKING_ADVOCATE",
    "VAKALATNAMA_APPLICANT",
    "VAKALATNAMA_DEFENDANT",
]
