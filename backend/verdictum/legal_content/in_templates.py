"""India legal profile starter templates (design §4.2), as plain data in the shape of ``POST /api/templates``.

Nine rows, six distinct documents: the s.138 notice (English, Hindi, Marathi), the s.138 complaint (English,
Marathi), and a plaint, a written statement, a bail application and a consumer complaint (English). Names are
unique and stable: the seed and the tests look templates up by name.

Rules (the same as :mod:`verdictum.services.template_library`, adapted to India):

* Every template is a starter (``is_starter``) and its description starts with the
  :data:`~verdictum.legal_content.STARTER_DISCLAIMERS` text of its language. No disclaimer is placed in a
  fixed section: fixed text is printed verbatim into the legal document.
* ``fixed`` sections are written in the template language and use only the allowlisted placeholders
  ``{{case.title}}``, ``{{case.reference_no}}``, ``{{case.client_name}}``, ``{{case.opposing_party}}``,
  ``{{today}}`` and ``{{firm.name}}``. Data the firm must fill in is a ``[[MISSING: …]]`` marker whose
  description is in the template language.
* ``ai`` sections carry English instructions for Claude, whatever the template language (the drafting prompt
  sets the output language). Each one ends with :data:`~verdictum.legal_content.GROUNDING_RULE_IN`. The
  instructions of a template's language variants are identical; only titles and fixed text differ.
* Every statutory provision and judgment named here is a hint for the model and is marked "verify" in the
  instructions or in a comment: an Indian advocate must confirm it before any non-demo use. The Hindi and
  Marathi text is machine-written and needs native review.
"""

from __future__ import annotations

from typing import Final, Literal

from verdictum.legal_content import GROUNDING_RULE_IN, STARTER_DISCLAIMERS
from verdictum.services.template_library import SectionSpec, TemplateSpec

TemplateLanguage = Literal["en", "hi", "mr"]


def _ai(key: str, title: str, instructions: str, *, required: bool = True) -> SectionSpec:
    return {
        "key": key,
        "title": title,
        "kind": "ai",
        "instructions": f"{instructions.strip()}\n\n{GROUNDING_RULE_IN}",
        "fixed_text": "",
        "required": required,
    }


def _fixed(key: str, title: str, text: str, *, required: bool = True) -> SectionSpec:
    return {
        "key": key,
        "title": title,
        "kind": "fixed",
        "instructions": "",
        "fixed_text": text.strip("\n"),
        "required": required,
    }


def _template(
    *,
    name: str,
    language: TemplateLanguage,
    description: str,
    case_type: str,
    procedural_stage: str,
    objective: str,
    sections: list[SectionSpec],
) -> TemplateSpec:
    return {
        "name": name,
        "description": f"{STARTER_DISCLAIMERS[language]}\n\n{description.strip()}",
        "case_type": case_type,
        "procedural_stage": procedural_stage,
        "objective": objective,
        "language": language,
        "sections": sections,
        "is_starter": True,
    }


# =========================================================================== T1-T3 s.138 legal notice
# verify (advocate): NI Act s.138 provisos (a) presentation within six months or the validity period (RBI:
# three months), (b) notice within 30 days of receiving the information of dishonour, (c) payment within 15
# days of receiving the notice; s.139 presumption; s.142. Suman Sethi v. Ajay K. Churiwal (2000), Rahul
# Builders v. Arihant Fertilizers & Chemicals (2008), Dashrathbhai Trikambhai Patel v. Hitesh Mahendrabhai
# Patel (2022).
_NOTICE_INSTRUCTIONS: Final[dict[str, str]] = {
    "instructions_of_client": (
        "Write the opening paragraph in the formal style of an Indian advocate's legal notice: 'Under "
        "instructions from and on behalf of my client …', followed by the client's full name exactly as in "
        "the documents (the client of the case metadata), its constitution (company, partnership firm, "
        "proprietorship or individual) and its registered office or address as given in the documents, "
        "defined as 'my client'; then a sentence that the advocate hereby serves the addressee, the drawer "
        "of the cheque, with the following legal notice. Do not name an individual advocate unless the "
        "lawyer's guidance names one. Cite the passages that give the client's name and address."
    ),
    "transaction": (
        "Set out, in numbered paragraphs, the legally enforceable debt or liability for which the cheque was "
        "issued: the business relationship, the goods supplied or services rendered with their dates, each "
        "invoice or bill (number, date and amount exactly as in the documents), any acknowledgment of "
        "delivery or of the debt, payments received and the balance due. Keep the currency sign (₹ / Rs.) "
        "and the lakh/crore grouping as written. Attribute statements that rest only on the client's word "
        "('as instructed by my client') and flag them with needs_review. Do not discuss the drawer's "
        "possible defences in the notice."
    ),
    "cheque_and_dishonour": (
        "State the particulars of the cheque the addressee issued in discharge of that liability: cheque "
        "number, date, amount (in figures, and in words if the documents give them), drawee bank and branch. "
        "Then state when and through which bank the client presented it, the date of the bank's return memo, "
        "the reason for return exactly as written in the memo, and the date on which the client received the "
        "information of dishonour from its bank. These dates matter: the cheque must have been presented "
        "within six months of its date or within its period of validity, whichever is earlier (s.138 proviso "
        "(a); RBI limits the validity to three months – verify), and this notice must be sent within 30 days "
        "of receiving the information of dishonour (s.138 proviso (b) – verify). Write a [[MISSING: …]] "
        "placeholder for any of these dates the documents do not give and set needs_review; if the documents "
        "show that a time limit was missed, say so in review_note. Cite the memo and the cheque particulars."
    ),
    "demand": (
        "Call upon the addressee to pay the amount of the said cheque to the client within 15 (fifteen) days "
        "of receipt of this notice (s.138 proviso (b) and (c) of the Negotiable Instruments Act, 1881 – "
        "verify), stating the cheque amount exactly as in the documents. If the lawyer's guidance asks for "
        "other sums (interest, notice charges, costs), state them in a separate sentence, clearly apart from "
        "the cheque amount, so that the demand for the cheque amount stands on its own (Suman Sethi v. Ajay "
        "K. Churiwal, 2000 – verify); never demand a different amount as the amount of the cheque (Rahul "
        "Builders v. Arihant Fertilizers & Chemicals, 2008 – verify). If the documents mention a part "
        "payment made after the cheque was issued, do NOT adjust the amount yourself: keep the cheque "
        "amount, set needs_review and explain in review_note that a part payment made before presentment "
        "must be endorsed on the cheque and changes the legally enforceable amount (Dashrathbhai Trikambhai "
        "Patel v. Hitesh Mahendrabhai Patel, 2022 – verify), so the advocate must decide on the amount. Name "
        "the mode of payment (for example the client's bank account) only if the documents or the guidance "
        "give it."
    ),
}

# ---------------------------------------------------------------------- T1 English
S138_NOTICE_EN: Final[TemplateSpec] = _template(
    name="Legal notice – cheque dishonour (NI Act s.138) – English",
    language="en",
    description=(
        "Statutory demand notice to the drawer of a dishonoured cheque under Section 138 read with Section "
        "142 of the Negotiable Instruments Act, 1881: instructions of the client, the underlying debt, the "
        "cheque and its dishonour, the demand of the cheque amount within 15 days, and the consequences."
    ),
    case_type="cheque_dishonour",
    procedural_stage="pre_litigation",
    objective="legal_notice",
    sections=[
        _fixed(
            "heading",
            "Heading",
            "LEGAL NOTICE\n"
            "Under Section 138 read with Section 142 of the Negotiable Instruments Act, 1881\n\n"
            "Date: {{today}}\nOur ref.: {{case.reference_no}}\n\n"
            "By Registered Post A.D. / Speed Post / e-mail\n\n"
            "To,\n{{case.opposing_party}}\n[[MISSING: postal address of the drawer]]\n\nSir/Madam,",
        ),
        _ai(
            "instructions_of_client",
            "Instructions of the client",
            _NOTICE_INSTRUCTIONS["instructions_of_client"],
        ),
        _ai("transaction", "Underlying transaction and debt", _NOTICE_INSTRUCTIONS["transaction"]),
        _ai("cheque_and_dishonour", "Cheque and its dishonour", _NOTICE_INSTRUCTIONS["cheque_and_dishonour"]),
        _ai("demand", "Demand", _NOTICE_INSTRUCTIONS["demand"]),
        _fixed(
            "consequences",
            "Consequences",
            "Please take notice that if you fail to make payment of the said amount within 15 (fifteen) days "
            "of receipt of this notice, my client shall be constrained to file a complaint against you under "
            "Sections 138 and 142 of the Negotiable Instruments Act, 1881 before the competent court, and to "
            "initiate such other civil and criminal proceedings as may be advised, entirely at your risk as "
            "to costs and consequences.\n\nA copy of this notice has been retained in my office for record "
            "and further action.",
        ),
        _fixed(
            "signature",
            "Signature",
            "Yours faithfully,\n\n……………………………………\n{{firm.name}}\nAdvocates for {{case.client_name}}",
        ),
    ],
)

# ---------------------------------------------------------------------- T2 Hindi
S138_NOTICE_HI: Final[TemplateSpec] = _template(
    name="कानूनी नोटिस – चेक अनादरण (एनआई अधिनियम धारा 138) – हिन्दी",
    language="hi",
    description=(
        "अनादरित चेक के आहरणकर्ता को परक्राम्य लिखत अधिनियम, 1881 की धारा 138 सपठित धारा 142 के अंतर्गत "
        "वैधानिक मांग नोटिस: मुवक्किल के निर्देश, अंतर्निहित ऋण, चेक एवं उसका अनादरण, 15 दिनों के भीतर चेक "
        "राशि की मांग तथा परिणाम।"
    ),
    case_type="cheque_dishonour",
    procedural_stage="pre_litigation",
    objective="legal_notice",
    sections=[
        _fixed(
            "heading",
            "शीर्षक",
            "कानूनी नोटिस\nपरक्राम्य लिखत अधिनियम, 1881 की धारा 138 सपठित धारा 142 के अंतर्गत\n\n"
            "दिनांक: {{today}}\nहमारा संदर्भ: {{case.reference_no}}\n\n"
            "पंजीकृत डाक ए.डी. / स्पीड पोस्ट / ई-मेल द्वारा\n\n"
            "प्रति,\n{{case.opposing_party}}\n[[MISSING: आहरणकर्ता का डाक पता]]\n\nमहोदय/महोदया,",
        ),
        _ai("instructions_of_client", "मुवक्किल के निर्देश", _NOTICE_INSTRUCTIONS["instructions_of_client"]),
        _ai("transaction", "अंतर्निहित लेन-देन एवं ऋण", _NOTICE_INSTRUCTIONS["transaction"]),
        _ai("cheque_and_dishonour", "चेक एवं उसका अनादरण", _NOTICE_INSTRUCTIONS["cheque_and_dishonour"]),
        _ai("demand", "मांग", _NOTICE_INSTRUCTIONS["demand"]),
        _fixed(
            "consequences",
            "परिणाम",
            "कृपया ध्यान दें कि यदि आप इस नोटिस की प्राप्ति के 15 (पंद्रह) दिनों के भीतर उक्त राशि का भुगतान "
            "करने में विफल रहते हैं, तो मेरे मुवक्किल आपके विरुद्ध सक्षम न्यायालय में परक्राम्य लिखत "
            "अधिनियम, 1881 की धारा 138 एवं 142 के अंतर्गत परिवाद दायर करने तथा आवश्यकतानुसार अन्य दीवानी एवं "
            "आपराधिक कार्यवाही प्रारंभ करने के लिए बाध्य होंगे, जिसके समस्त व्यय एवं परिणामों के लिए आप "
            "स्वयं उत्तरदायी होंगे।\n\nइस नोटिस की एक प्रति अभिलेख एवं आगे की कार्यवाही हेतु मेरे कार्यालय "
            "में सुरक्षित रखी गई है।",
        ),
        _fixed(
            "signature",
            "हस्ताक्षर",
            "भवदीय,\n\n……………………………………\n{{firm.name}}\n{{case.client_name}} के अधिवक्ता",
        ),
    ],
)

# ---------------------------------------------------------------------- T3 Marathi
# verify (native speaker and advocate): the Marathi statute name "परक्राम्य संलेख अधिनियम, 1881".
S138_NOTICE_MR: Final[TemplateSpec] = _template(
    name="कायदेशीर नोटीस – धनादेश अनादर (एनआय कायदा कलम 138) – मराठी",
    language="mr",
    description=(
        "न वटलेल्या धनादेशाच्या आहरणकर्त्यास परक्राम्य संलेख अधिनियम, 1881 चे कलम 138 सहवाचन कलम 142 अन्वये "
        "वैधानिक मागणी नोटीस: अशिलाच्या सूचना, मूळ कर्ज, धनादेश व त्याचा अनादर, 15 दिवसांत धनादेशाच्या "
        "रकमेची मागणी आणि परिणाम."
    ),
    case_type="cheque_dishonour",
    procedural_stage="pre_litigation",
    objective="legal_notice",
    sections=[
        _fixed(
            "heading",
            "शीर्षक",
            "कायदेशीर नोटीस\nपरक्राम्य संलेख अधिनियम, 1881 चे कलम 138 सहवाचन कलम 142 अन्वये\n\n"
            "दिनांक: {{today}}\nआमचा संदर्भ: {{case.reference_no}}\n\n"
            "नोंदणीकृत पोस्ट पोचपावतीसह / स्पीड पोस्ट / ई-मेलद्वारे\n\n"
            "प्रति,\n{{case.opposing_party}}\n[[MISSING: धनादेश देणाऱ्याचा पोस्टाचा पत्ता]]\n\nमहोदय/महोदया,",
        ),
        _ai("instructions_of_client", "अशिलाच्या सूचना", _NOTICE_INSTRUCTIONS["instructions_of_client"]),
        _ai("transaction", "मूळ व्यवहार व कर्ज", _NOTICE_INSTRUCTIONS["transaction"]),
        _ai("cheque_and_dishonour", "धनादेश व त्याचा अनादर", _NOTICE_INSTRUCTIONS["cheque_and_dishonour"]),
        _ai("demand", "मागणी", _NOTICE_INSTRUCTIONS["demand"]),
        _fixed(
            "consequences",
            "परिणाम",
            "कृपया नोंद घ्यावी की, ही नोटीस मिळाल्यापासून 15 (पंधरा) दिवसांच्या आत आपण वरील रक्कम अदा न "
            "केल्यास, माझ्या अशिलास आपल्याविरुद्ध सक्षम न्यायालयात परक्राम्य संलेख अधिनियम, 1881 चे कलम 138 "
            "व 142 अन्वये फिर्याद दाखल करणे तसेच आवश्यकतेनुसार इतर दिवाणी व फौजदारी कार्यवाही सुरू करणे भाग "
            "पडेल, ज्याच्या सर्व खर्चास व परिणामांस आपण स्वतः जबाबदार राहाल.\n\nया नोटिशीची एक प्रत "
            "अभिलेखासाठी व पुढील कार्यवाहीसाठी माझ्या कार्यालयात ठेवण्यात आली आहे.",
        ),
        _fixed(
            "signature",
            "स्वाक्षरी",
            "आपला विश्वासू,\n\n……………………………………\n{{firm.name}}\n{{case.client_name}} यांचे वकील",
        ),
    ],
)


# =========================================================================== T4-T5 s.138 complaint
# verify (advocate): NI Act ss.138, 139, 141, 142(1)(b), 142(2) (2015 amendment), 143A, 145, 147; BNSS s.223
# (formerly CrPC s.200) and the s.223(1) proviso; s.357 CrPC / s.395 BNSS; BNSS s.531 savings; BSA s.63
# (formerly Evidence Act s.65B). Sanjabij Tari v. Kishore S. Borcar (2025, synopsis); Saketh India v. India
# Securities (1999) and Econ Antri v. Rom Industries (2014) on computing the one-month period; Sripati Singh
# v. State of Jharkhand (2021) on security cheques.
_COMPLAINT_INSTRUCTIONS: Final[dict[str, str]] = {
    "synopsis": (
        "Write a short synopsis for the top of the complaint as a list in ONE paragraph, one item per line: "
        "the parties; the cheque (number, date, amount, drawee bank and branch); the date of presentation; "
        "the date of the return memo and the reason for return; the date the complainant received the "
        "information of dishonour; the date of the statutory notice, its mode and date of service; any "
        "reply; and the date on which the 15-day period expired and the cause of action arose. The Supreme "
        "Court directed in Sanjabij Tari v. Kishore S. Borcar (2025) that s.138 complaints carry such a "
        "synopsis of dates and amounts (verify the prescribed format and the local court's practice, and set "
        "needs_review). Every date and amount exactly as in the documents, each with its source; an item the "
        "documents do not give becomes a [[MISSING: …]] placeholder."
    ),
    "parties": (
        "Describe the complainant (the client of the case metadata) and the accused (the opposing party) in "
        "numbered paragraphs: full name, constitution (company, partnership firm, proprietorship or "
        "individual) and registered office or address. A complainant that is not an individual acts through "
        "an authorised representative whose authority (board resolution or power of attorney) is filed with "
        "the complaint; if the documents do not show the authorisation, write a [[MISSING: …]] placeholder. "
        "Where the drawer is a company or firm, name the persons in charge of its business only if the "
        "documents identify them (s.141 of the Negotiable Instruments Act – verify); never add a person as "
        "an accused on assumption. Cite every name, address and identifier."
    ),
    "debt_and_cheque": (
        "State, in numbered paragraphs, the legally enforceable debt or liability and how the cheque came to "
        "be issued: the transaction (goods supplied or services rendered, invoices with numbers, dates and "
        "amounts, acknowledgments of delivery), the amount due, and the issue of the cheque (number, date, "
        "amount, drawee bank and branch) in discharge of that liability. As legal reasoning, refer to the "
        "presumption under s.139 of the Negotiable Instruments Act that the holder received the cheque for "
        "the discharge of a debt or liability (verify). If the documents show a defence of the accused (for "
        "example a 'security cheque', an alleged part payment or a quality complaint), do not argue it here: "
        "set needs_review and name the document in review_note so the advocate decides how to meet it (on "
        "security cheques see Sripati Singh v. State of Jharkhand, 2021 – verify). Every amount, date and "
        "number exactly as in the documents."
    ),
    "dishonour_and_notice": (
        "State the presentation of the cheque (date and collecting bank), its return unpaid with the return "
        "memo (date, and the reason exactly as in the memo), and the date on which the complainant received "
        "the information of dishonour. Then the statutory demand notice: its date, that it was sent within "
        "30 days of that information (s.138 proviso (b) – verify), the mode of dispatch (Registered Post "
        "A.D. / Speed Post / e-mail), the date of delivery or the evidence of service (postal tracking "
        "report, acknowledgment card, or an admission of receipt in a reply), the expiry of 15 days without "
        "payment (proviso (c)) and any reply of the accused with its date. If the documents do not prove "
        "service, do not assume it: write a [[MISSING: …]] placeholder and set needs_review. Cite every date."
    ),
    "cause_of_action_limitation": (
        "State when the cause of action arose: on the expiry of 15 days from the date of receipt of the "
        "notice without payment (s.138 proviso (c)); and that the complaint must be filed within one month "
        "of the date on which the cause of action arises (s.142(1)(b) – verify). Do not state a single "
        "computed last date as a fact. Courts exclude the day on which the cause of action arises when "
        "computing the month (Saketh India Ltd. v. India Securities Ltd., 1999; Econ Antri Ltd. v. Rom "
        "Industries Ltd., 2014 – verify), so state the rule, the documented dates it depends on (with "
        "sources) and the candidate last dates, each marked '(to be verified)', and recommend filing by the "
        "earliest of them. If a date the computation needs is not in the documents, write a [[MISSING: …]] "
        "placeholder. If the complaint appears to be late, add a prayer to condone the delay under the "
        "proviso to s.142(1)(b) with a [[MISSING: …]] placeholder for the reasons for the delay, and set "
        "needs_review."
    ),
    "jurisdiction": (
        "State the territorial jurisdiction under s.142(2) of the Negotiable Instruments Act as amended in "
        "2015 (verify): for a cheque delivered for collection through an account, the court within whose "
        "local limits the branch of the bank where the payee maintains that account is situated. Name that "
        "branch and its place only as documented, with its source, and set needs_review so the advocate "
        "confirms the court; if the branch is not documented, write a [[MISSING: …]] placeholder. Do not "
        "derive jurisdiction from the drawee bank or from the address of the accused."
    ),
    "reliefs": (
        "Formulate the prayer to the court in one paragraph with lettered items: (a) take cognizance of the "
        "offence under s.138 of the Negotiable Instruments Act and issue process against the accused; (b) "
        "try and punish the accused under s.138; (c) direct the accused to pay interim compensation under "
        "s.143A (up to 20% of the cheque amount – do not compute a figure); (d) award compensation to the "
        "complainant under s.357 CrPC / s.395 BNSS (verify which code applies); (e) pass any other order the "
        "court deems fit. Do not put the following into the prayer, but set needs_review on the prayer "
        "paragraph and state it in review_note: under the proviso to s.223(1) BNSS no cognizance of a "
        "complaint is to be taken without giving the accused an opportunity of being heard, and High Courts "
        "differ on whether this applies to s.138 complaints (verify the current position and local practice)."
    ),
    "list_of_documents": (
        "List the documents relied upon as a numbered list in ONE paragraph, one item per line, with 'LIST "
        "OF DOCUMENTS' on the first line: the authorisation of the complainant's representative (when the "
        "complainant is not an individual); the original cheque; the return memo; the statutory notice with "
        "the postal receipts and the proof of delivery; any reply; the documents proving the debt (invoices, "
        "receipts, statement of account); the complainant's affidavit of evidence (s.145 of the Negotiable "
        "Instruments Act – verify); and, for electronic records such as e-mails or ledger print-outs, the "
        "certificate under s.63 of the Bharatiya Sakshya Adhiniyam, 2023 (formerly s.65B of the Indian "
        "Evidence Act – verify which applies). Identify each case document by its title, number and date "
        "exactly as in the documents and cite it; write a [[MISSING: …]] placeholder for an item the file "
        "lacks."
    ),
}

# ---------------------------------------------------------------------- T4 English
S138_COMPLAINT_EN: Final[TemplateSpec] = _template(
    name="Complaint – cheque dishonour (NI Act ss.138/142) – English",
    language="en",
    description=(
        "Criminal complaint for dishonour of a cheque under Sections 138 and 142 of the Negotiable "
        "Instruments Act, 1881 before the Judicial Magistrate First Class / Metropolitan Magistrate: "
        "synopsis, parties, debt and cheque, dishonour and statutory notice, cause of action and limitation, "
        "jurisdiction, prayer (including interim compensation under s.143A), verification and list of "
        "documents."
    ),
    case_type="cheque_dishonour",
    procedural_stage="filing",
    objective="cheque_complaint",
    sections=[
        _fixed(
            "court",
            "Court and parties",
            "IN THE COURT OF THE "
            "[[MISSING: Judicial Magistrate First Class / Metropolitan Magistrate and place]]\n\n"
            "Criminal Complaint (S.S.) No. ____ of 20__\n\n"
            "{{case.client_name}}\n… Complainant\n\nVersus\n\n{{case.opposing_party}}\n… Accused",
        ),
        _fixed(
            "title",
            "Title",
            "COMPLAINT UNDER SECTIONS 138 AND 142 OF THE NEGOTIABLE INSTRUMENTS ACT, 1881 READ WITH SECTION "
            "223 OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023\n\nMOST RESPECTFULLY SHOWETH:",
        ),
        _ai("synopsis", "Synopsis", _COMPLAINT_INSTRUCTIONS["synopsis"]),
        _ai("parties", "Parties", _COMPLAINT_INSTRUCTIONS["parties"]),
        _ai("debt_and_cheque", "Debt and issue of the cheque", _COMPLAINT_INSTRUCTIONS["debt_and_cheque"]),
        _ai(
            "dishonour_and_notice",
            "Dishonour and statutory notice",
            _COMPLAINT_INSTRUCTIONS["dishonour_and_notice"],
        ),
        _ai(
            "cause_of_action_limitation",
            "Cause of action and limitation",
            _COMPLAINT_INSTRUCTIONS["cause_of_action_limitation"],
        ),
        _ai("jurisdiction", "Jurisdiction", _COMPLAINT_INSTRUCTIONS["jurisdiction"]),
        _ai("reliefs", "Prayer", _COMPLAINT_INSTRUCTIONS["reliefs"]),
        _fixed(
            "verification",
            "Verification",
            "VERIFICATION\n\n"
            "I, [[MISSING: name of the complainant or of its authorised representative]], the complainant / "
            "the authorised representative of the complainant above named, do hereby verify that the "
            "contents of the above complaint are true and correct to my knowledge and belief, and that "
            "nothing material has been concealed therefrom.\n\n"
            "Verified at [[MISSING: place]] on {{today}}.\n\n"
            "……………………………………\nComplainant\n({{case.client_name}})\n\n"
            "Through\n{{firm.name}}\nAdvocates for the Complainant",
        ),
        _ai("list_of_documents", "List of documents", _COMPLAINT_INSTRUCTIONS["list_of_documents"]),
    ],
)

# ---------------------------------------------------------------------- T5 Marathi
# verify (advocate): JMFC courts in Maharashtra commonly accept pleadings in Marathi; Marathi court usage.
S138_COMPLAINT_MR: Final[TemplateSpec] = _template(
    name="फिर्याद – धनादेश अनादर (एनआय कायदा कलम 138/142) – मराठी",
    language="mr",
    description=(
        "परक्राम्य संलेख अधिनियम, 1881 चे कलम 138 व 142 अन्वये धनादेश अनादराबाबत प्रथम वर्ग न्यायदंडाधिकारी "
        "/ महानगर दंडाधिकारी यांच्यासमोर फौजदारी फिर्याद: सारांश, पक्षकार, कर्ज व धनादेश, अनादर व वैधानिक "
        "नोटीस, फिर्यादीचे कारण व मुदत, अधिकारक्षेत्र, प्रार्थना (कलम 143A अंतर्गत अंतरिम भरपाईसह), सत्यापन "
        "आणि कागदपत्रांची यादी."
    ),
    case_type="cheque_dishonour",
    procedural_stage="filing",
    objective="cheque_complaint",
    sections=[
        _fixed(
            "court",
            "न्यायालय व पक्षकार",
            "मा. [[MISSING: प्रथम वर्ग न्यायदंडाधिकारी / महानगर दंडाधिकारी व ठिकाण]] यांचे न्यायालयात\n\n"
            "फौजदारी फिर्याद (एस.एस.) क्रमांक ____ / 20__\n\n"
            "{{case.client_name}}\n… फिर्यादी\n\nविरुद्ध\n\n{{case.opposing_party}}\n… आरोपी",
        ),
        _fixed(
            "title",
            "शीर्षक",
            "परक्राम्य संलेख अधिनियम, 1881 चे कलम 138 व 142 सहवाचन भारतीय नागरिक सुरक्षा संहिता, 2023 चे कलम "
            "223 अन्वये फिर्याद\n\nफिर्यादी अत्यंत आदरपूर्वक खालीलप्रमाणे निवेदन करतात:",
        ),
        _ai("synopsis", "सारांश", _COMPLAINT_INSTRUCTIONS["synopsis"]),
        _ai("parties", "पक्षकार", _COMPLAINT_INSTRUCTIONS["parties"]),
        _ai("debt_and_cheque", "कर्ज व धनादेश देणे", _COMPLAINT_INSTRUCTIONS["debt_and_cheque"]),
        _ai("dishonour_and_notice", "अनादर व वैधानिक नोटीस", _COMPLAINT_INSTRUCTIONS["dishonour_and_notice"]),
        _ai(
            "cause_of_action_limitation",
            "फिर्यादीचे कारण व मुदत",
            _COMPLAINT_INSTRUCTIONS["cause_of_action_limitation"],
        ),
        _ai("jurisdiction", "अधिकारक्षेत्र", _COMPLAINT_INSTRUCTIONS["jurisdiction"]),
        _ai("reliefs", "प्रार्थना", _COMPLAINT_INSTRUCTIONS["reliefs"]),
        _fixed(
            "verification",
            "सत्यापन",
            "सत्यापन\n\n"
            "मी, [[MISSING: फिर्यादीचे किंवा त्यांच्या अधिकृत प्रतिनिधीचे नाव]], वर नमूद फिर्यादी / फिर्यादीचा "
            "अधिकृत प्रतिनिधी, याद्वारे सत्यापित करतो/करते की वरील फिर्यादीतील मजकूर माझ्या माहितीप्रमाणे व "
            "समजुतीप्रमाणे खरा व बरोबर आहे आणि त्यातील कोणतीही महत्त्वाची बाब लपविलेली नाही.\n\n"
            "[[MISSING: ठिकाण]] येथे दिनांक {{today}} रोजी सत्यापित.\n\n"
            "……………………………………\nफिर्यादी\n({{case.client_name}})\n\n"
            "तर्फे\n{{firm.name}}\nफिर्यादीचे वकील",
        ),
        _ai("list_of_documents", "कागदपत्रांची यादी", _COMPLAINT_INSTRUCTIONS["list_of_documents"]),
    ],
)


# =========================================================================== T6 plaint (recovery of money)
# verify (advocate): CPC 1908 ss.15-20, 34, Orders IV, VI (r.15, r.15A), VII (r.1, r.7, r.11, r.14), XXXVII
# (r.1(2), r.2, r.3); Commercial Courts Act 2015 ss.2(1)(c), 2(1)(i), 12A (specified value ₹3 lakh; Patil
# Automation v. Rakheja Engineers, 2022); Limitation Act 1963 Arts. 14, 15, 113, ss.18, 19; Suits Valuation
# Act 1887; Maharashtra Court-fees Act 1959.
PLAINT_RECOVERY_EN: Final[TemplateSpec] = _template(
    name="Plaint – recovery of money (CPC Order VII / Order XXXVII)",
    language="en",
    description=(
        "Plaint in a suit for recovery of money under Order VII of the Code of Civil Procedure, 1908, or a "
        "summary suit under Order XXXVII where the claim rests on a negotiable instrument or a written "
        "contract: nature of the suit, parties, facts, cause of action, jurisdiction (including the "
        "Commercial Courts Act and s.12A pre-institution mediation), limitation, valuation and court fee, "
        "interest, reliefs, verification and documents."
    ),
    case_type="civil_recovery",
    procedural_stage="filing",
    objective="plaint",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            "IN THE COURT OF [[MISSING: name and place of the court]]\n\n"
            "Regular / Summary Suit No. ____ of 20__\n\n"
            "{{case.client_name}}\n… Plaintiff\n\nVersus\n\n{{case.opposing_party}}\n… Defendant\n\n"
            "PLAINT FOR RECOVERY OF MONEY\n\nThe Plaintiff above named most respectfully submits as follows:",
        ),
        _ai(
            "nature_of_suit",
            "Nature of the suit",
            "State in one or two paragraphs that the plaintiff sues for the recovery of money and what the "
            "claim is for. Decide from the documents whether it should be a regular suit under Order VII CPC "
            "or a summary suit under Order XXXVII CPC: a summary suit lies only for a debt or liquidated "
            "demand arising on a bill of exchange, hundi or promissory note, or on a written contract, an "
            "enactment or a guarantee (Order XXXVII r.1(2) – verify). If a summary suit is possible, say so, "
            "name the document it rests on and include the statement required by Order XXXVII r.2 that no "
            "relief outside the scope of Order XXXVII is claimed (verify the wording); otherwise frame a "
            "regular suit. If the documents do not decide the question, set needs_review and explain in "
            "review_note what the choice depends on. If the claim is a commercial dispute of a specified "
            "value (see the jurisdiction section), also set needs_review and say in review_note that the "
            "verification must be replaced by a statement of truth under Order VI r.15A CPC (verify).",
        ),
        _ai(
            "parties",
            "Parties",
            "Describe the plaintiff (the client of the case metadata) and the defendant (the opposing party) "
            "in numbered paragraphs, as Order VII r.1(b) and (c) CPC require (verify): name, description "
            "(company, partnership firm, proprietorship or individual; for a company its registered office "
            "and CIN where stated) and place of residence or business. Add that a plaintiff that is not an "
            "individual sues through an authorised representative whose authorisation is filed. Take every "
            "identifier from the documents and cite it; write a [[MISSING: …]] placeholder for an address or "
            "identifier the documents do not give.",
        ),
        _ai(
            "facts",
            "Facts",
            "Set out the facts constituting the claim in chronological, numbered paragraphs: the "
            "relationship and the contract or order (date and terms such as price, credit period and any "
            "interest clause), the plaintiff's performance (deliveries or services with dates), the invoices "
            "or bills (numbers, dates, amounts), acknowledgments, payments received and the balance due, the "
            "demands made (legal notice with its date and mode of service) and the defendant's response, "
            "including any defence it raised in correspondence. Write every amount, date and number exactly "
            "as in the documents. Keep documented facts apart from the plaintiff's own assertions, and flag "
            "assertions without documentary proof with needs_review.",
        ),
        _ai(
            "cause_of_action",
            "Cause of action",
            "State when the cause of action arose (Order VII r.1(e) CPC – verify), for example the dates of "
            "delivery and of the invoices, the due date of payment, the date of a dishonoured cheque or of a "
            "written acknowledgment, and the date of the legal notice and the expiry of the time it gave, "
            "each with its source. Do not invent a date: a date the documents do not give is a [[MISSING: "
            "…]] placeholder.",
        ),
        _ai(
            "jurisdiction",
            "Jurisdiction",
            "Explain the jurisdiction of the court. Territorial: CPC ss.15-20 (the defendant resides or "
            "carries on business, or the cause of action wholly or partly arose, within the local limits of "
            "the court), with the documented addresses, places of delivery or payment and any exclusive "
            "jurisdiction clause of the contract. Pecuniary: the value of the suit decides which court; name "
            "a court only where the documents give the facts it depends on, and set needs_review so the "
            "advocate confirms it. Commercial Courts Act, 2015: if the dispute is a commercial dispute "
            "(s.2(1)(c)) of a specified value (s.2(1)(i)) of ₹3 lakh or more, the suit lies before the "
            "commercial court, and s.12A requires pre-institution mediation unless the plaintiff seeks "
            "urgent interim relief (mandatory: Patil Automation v. Rakheja Engineers, 2022 – verify). State "
            "whether mediation took place as documented, or write a [[MISSING: …]] placeholder for the "
            "non-starter report.",
        ),
        _ai(
            "limitation",
            "Limitation",
            "Show that the suit is within limitation under the Limitation Act, 1963 without stating a "
            "computed last date as a fact: name the applicable article (for example Article 14 for the price "
            "of goods sold and delivered where no fixed period of credit is agreed – three years from the "
            "date of delivery; Article 15 where a fixed period of credit is agreed; Article 113 as the "
            "residuary article – verify which applies), the dates the period runs from (with sources), and "
            "any written acknowledgment (s.18) or part payment (s.19) that starts a fresh period, with its "
            "source. Mark the conclusion '(to be verified)' and set needs_review.",
        ),
        _ai(
            "valuation_court_fee",
            "Valuation and court fee",
            "State the valuation of the suit for the purposes of jurisdiction and court fees under the Suits "
            "Valuation Act, 1887 and the applicable state Court-fees Act (for example the Maharashtra "
            "Court-fees Act, 1959 – verify), normally the principal claimed plus any interest claimed up to "
            "the date of the suit as documented. Do NOT calculate the court fee: unless the lawyer's "
            "guidance gives the amount, write a [[MISSING: …]] placeholder for the court fee paid and set "
            "needs_review.",
        ),
        _ai(
            "interest",
            "Interest",
            "Claim interest: interest before the suit only at a rate the documents establish (a contractual "
            "or invoice interest clause, with its source), otherwise state the claim and leave the rate to "
            "the court; interest pending the suit and until realisation under s.34 CPC at such rate as the "
            "court deems fit (verify the rate rules for commercial transactions). Never calculate an "
            "interest amount the documents do not state.",
        ),
        _ai(
            "reliefs",
            "Reliefs",
            "Formulate the reliefs claimed (Order VII r.7 CPC – verify) as a lettered list in one paragraph: "
            "(a) a decree for the principal sum exactly as documented; (b) interest as set out in the "
            "interest section; (c) costs of the suit; (d) any other relief the court deems fit. In a summary "
            "suit, add the statement that no relief outside the scope of Order XXXVII is claimed. Amounts "
            "exactly as in the documents.",
        ),
        _fixed(
            "verification",
            "Verification",
            "VERIFICATION\n\n"
            "I, [[MISSING: name of the plaintiff or of its authorised representative]], the plaintiff / the "
            "authorised representative of the plaintiff above named, do hereby verify that the contents of "
            "paragraphs ____ to ____ above are true to my own knowledge and those of paragraphs ____ to ____ "
            "are based on information received and believed to be true.\n\n"
            "Verified at [[MISSING: place]] on {{today}}.\n\n"
            "……………………………………\nPlaintiff\n({{case.client_name}})\n\n"
            "Through\n{{firm.name}}\nAdvocates for the Plaintiff",
        ),
        _ai(
            "documents",
            "List of documents",
            "List the documents on which the plaintiff sues and relies (Order VII r.14 CPC) as a numbered "
            "list in ONE paragraph, one item per line, with 'LIST OF DOCUMENTS' on the first line: the "
            "contract or purchase order, invoices, delivery challans or receipts, statements of account, "
            "correspondence, the legal notice with proof of service, any written acknowledgment and, for "
            "electronic records, the certificate under s.63 of the Bharatiya Sakshya Adhiniyam, 2023 "
            "(formerly s.65B of the Indian Evidence Act – verify which applies). Identify each case document "
            "by its title, number and date exactly as in the documents and cite it.",
        ),
    ],
)


# =========================================================================== T7 written statement
# verify (advocate): CPC Order VIII rr.1 (30 days, extendable to 90; commercial suits 120 days with forfeiture
# under the amended proviso), 1A, 3, 4, 5, 6, 6A; Order VII r.11; Commercial Courts Act 2015 s.12A.
WRITTEN_STATEMENT_EN: Final[TemplateSpec] = _template(
    name="Written statement (CPC Order VIII)",
    language="en",
    description=(
        "Written statement of the defendant in a civil suit under Order VIII of the Code of Civil Procedure, "
        "1908: preliminary objections, para-wise reply with specific denials, additional pleas (set-off, "
        "counter-claim, documents relied on), prayer and verification. Mind the time limit for filing (Order "
        "VIII r.1)."
    ),
    case_type="civil_recovery",
    procedural_stage="pleadings",
    objective="written_statement",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            "IN THE COURT OF [[MISSING: name and place of the court]]\n\nSuit No. [[MISSING: suit "
            "number]]\n\n{{case.opposing_party}}\n… Plaintiff\n\nVersus\n\n{{case.client_name}}\n… "
            "Defendant\n\nWRITTEN STATEMENT ON BEHALF OF THE DEFENDANT UNDER ORDER VIII OF THE CODE OF CIVIL "
            "PROCEDURE, 1908\n\nThe Defendant above named most respectfully submits as follows:",
        ),
        _ai(
            "preliminary_objections",
            "Preliminary objections",
            "Raise, strictly on the basis of the documents, the preliminary objections available to the "
            "defendant, each as a numbered paragraph with its source: that the suit is barred by limitation; "
            "lack of territorial or pecuniary jurisdiction; in a commercial suit, failure to undertake the "
            "mandatory pre-institution mediation under s.12A of the Commercial Courts Act, 2015 (verify); "
            "grounds for rejection of the plaint under Order VII r.11 CPC (no cause of action, "
            "undervaluation, insufficient court fee, bar by law); misjoinder or non-joinder of parties. "
            "Raise only objections the documents support. If none is apparent, state that the defendant "
            "reserves the right to raise objections and set needs_review so the advocate confirms. Never "
            "invent procedural facts.",
            required=False,
        ),
        _ai(
            "parawise_reply",
            "Para-wise reply",
            "Reply to the plaint paragraph by paragraph ('With reference to paragraph 1 of the plaint …'). "
            "Deal with every allegation of fact specifically: admit what the documents show to be true and "
            "deny the rest specifically, stating the defendant's version with its source (Order VIII r.3 and "
            "r.5 CPC: an allegation not denied specifically may be taken as admitted – verify). Avoid "
            "evasive denials (Order VIII r.4). If the plaint itself is not in the documents, write a "
            "[[MISSING: …]] placeholder for the paragraph numbers and set needs_review. Keep documented "
            "facts apart from the defendant's own assertions and flag the latter with needs_review.",
        ),
        _ai(
            "additional_pleas",
            "Additional pleas",
            "Set out the defendant's additional pleas, each with its documentary basis: a set-off of an "
            "ascertained sum (Order VIII r.6 CPC – verify); whether a counter-claim should be considered "
            "(Order VIII r.6A), stated for the advocate's decision with needs_review; and the documents the "
            "defendant relies on, which must be filed with the written statement (Order VIII r.1A). Mark "
            "each provision you are unsure of '(to be verified)'. If nothing is documented, state that the "
            "defendant raises no set-off or counter-claim.",
            required=False,
        ),
        _ai(
            "prayer",
            "Prayer",
            "Formulate the prayer in one paragraph: that the suit be dismissed with costs (in full, or – "
            "where the documents or the lawyer's guidance support a partial admission – beyond the admitted "
            "amount, stated with its source), and any other relief the court deems fit. Do not put the "
            "following into the prayer, but set needs_review and state it in review_note: the time limit for "
            "filing the written statement is 30 days from service of the summons, extendable up to 90 days, "
            "and in a commercial suit at most 120 days, after which the right to file is forfeited (Order "
            "VIII r.1 and its proviso as amended – verify), together with the date of service if it is "
            "documented.",
        ),
        _fixed(
            "verification",
            "Verification",
            "VERIFICATION\n\n"
            "I, [[MISSING: name of the defendant or of its authorised representative]], the defendant / the "
            "authorised representative of the defendant above named, do hereby verify that the contents of "
            "paragraphs ____ to ____ above are true to my own knowledge and those of paragraphs ____ to ____ "
            "are based on information received and believed to be true.\n\n"
            "Verified at [[MISSING: place]] on {{today}}.\n\n"
            "……………………………………\nDefendant\n({{case.client_name}})\n\n"
            "Through\n{{firm.name}}\nAdvocates for the Defendant",
        ),
    ],
)


# =========================================================================== T8 regular bail application
# verify (advocate): BNSS 2023 ss.193 (ex-CrPC 173), 478 (ex-436), 479 (ex-436A), 480 (ex-437), 482 (ex-438),
# 483 (ex-439), 485, 531(2)(a); BNS 2023 s.358 savings; Article 20(1) of the Constitution.
BAIL_APPLICATION_EN: Final[TemplateSpec] = _template(
    name="Regular bail application (BNSS s.480 / s.483)",
    language="en",
    description=(
        "Application for regular bail before the Magistrate (BNSS s.480) or the Sessions Court / High Court "
        "(BNSS s.483): particulars of the FIR, the applicant, grounds for bail, conditions offered, prayer, "
        "undertaking and verification."
    ),
    case_type="criminal",
    procedural_stage="bail",
    objective="bail_application",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            "IN THE COURT OF [[MISSING: name and place of the court]]\n\nCriminal Bail Application No. ____ "
            "of 20__\n\n{{case.client_name}}\n… Applicant / Accused\n\nVersus\n\n{{case.opposing_party}}\n… "
            "Respondent\n\nAPPLICATION FOR REGULAR BAIL UNDER SECTION 480 / 483 OF THE BHARATIYA NAGARIK "
            "SURAKSHA SANHITA, 2023\n\nThe Applicant above named most respectfully submits as follows:",
        ),
        _ai(
            "fir_particulars",
            "Particulars of the case",
            "State the particulars of the case: FIR or crime number, date of registration, police station, "
            "the sections invoked, and the date of arrest and the custody since then, each exactly as in the "
            "documents. Identify the applicable law and mark the transition rule '(to be verified)': an "
            "offence committed before 1 July 2024 is charged under the Indian Penal Code, 1860 (BNS s.358 "
            "savings; Article 20(1) of the Constitution) and a later offence under the Bharatiya Nyaya "
            "Sanhita, 2023; this application follows the BNSS unless it was pending under the CrPC on 1 July "
            "2024 (BNSS s.531(2)(a) – verify). Name both provisions where helpful (for example 'BNSS s.480 "
            "(formerly CrPC s.437)'). An item the documents do not give is a [[MISSING: …]] placeholder.",
        ),
        _ai(
            "applicant",
            "The applicant",
            "Describe the applicant: name, age, address, occupation, family circumstances and roots in the "
            "community (permanent residence, employment, dependants) and criminal antecedents, each only as "
            "documented and cited. A personal circumstance the documents do not show is a [[MISSING: …]] "
            "placeholder; never assume a clean record.",
        ),
        _ai(
            "grounds",
            "Grounds for bail",
            "Set out the grounds for bail in numbered paragraphs, each grounded in the documents where it "
            "relies on facts: the nature and gravity of the accusation and the maximum punishment; the "
            "applicant's case (for example false implication), attributed to the applicant; the period of "
            "custody already undergone; the status of the investigation and whether the charge-sheet has "
            "been filed (BNSS s.193, formerly CrPC s.173); that custodial interrogation is no longer "
            "required; parity with co-accused already released, if documented; absence of antecedents, no "
            "risk of flight or of tampering with evidence or witnesses; health or other humanitarian "
            "grounds; and, where applicable, the relief for first-time undertrials under BNSS s.479 "
            "(formerly CrPC s.436A – verify). Distinguish bailable offences (BNSS s.478) from non-bailable "
            "ones (s.480 before the Magistrate, s.483 before the Sessions Court or the High Court). Mark "
            "every provision you are unsure of '(to be verified)'.",
        ),
        _ai(
            "conditions_offered",
            "Conditions offered",
            "State that the applicant is ready to furnish a personal bond with sureties as the court directs "
            "and to abide by any conditions imposed under BNSS s.480(3) and s.485 (verify), for example "
            "attending the police station or the court as directed, not leaving the jurisdiction without "
            "permission, surrendering the passport, and not contacting witnesses or tampering with evidence. "
            "Offer only conditions consistent with the lawyer's guidance; particulars of a surety that the "
            "documents do not give are a [[MISSING: …]] placeholder.",
        ),
        _ai(
            "prayer",
            "Prayer",
            "Formulate the prayer in one paragraph: that the applicant be released on bail in the FIR or "
            "crime number stated above, on such terms and conditions as the court deems fit, and any other "
            "order in the interest of justice. Identify the FIR exactly as in the documents.",
        ),
        _fixed(
            "undertaking_verification",
            "Undertaking and verification",
            "UNDERTAKING\n\n"
            "The Applicant undertakes to abide by all the terms and conditions that this Hon'ble Court may "
            "impose, to attend the court on every date of hearing and to cooperate with the "
            "investigation.\n\n"
            "VERIFICATION\n\n"
            "Verified at [[MISSING: place]] on {{today}} that the contents of the above application are true "
            "and correct to the best of the Applicant's knowledge and belief, based on the record and the "
            "instructions received.\n\n"
            "……………………………………\nApplicant\n({{case.client_name}})\n\n"
            "Through\n{{firm.name}}\nAdvocates for the Applicant",
        ),
    ],
)


# =========================================================================== T9 consumer complaint
# verify (advocate): Consumer Protection Act 2019 ss.2(7), 2(10), 2(11), 2(47), 34, 35, 38, 39, 69; Consumer
# Protection (Jurisdiction of the District Commission, the State Commission and the National Commission)
# Rules, 2021 (₹50 lakh / ₹2 crore); e-Daakhil filing practice.
CONSUMER_COMPLAINT_EN: Final[TemplateSpec] = _template(
    name="Consumer complaint (CPA 2019 s.35)",
    language="en",
    description=(
        "Consumer complaint under Section 35 of the Consumer Protection Act, 2019 before the District "
        "Consumer Disputes Redressal Commission: parties, consumer status, facts, defect or deficiency, "
        "jurisdiction, limitation, reliefs, affidavit and documents."
    ),
    case_type="consumer",
    procedural_stage="filing",
    objective="consumer_complaint",
    sections=[
        _fixed(
            "cause_title",
            "Cause title",
            "BEFORE THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, [[MISSING: district]]\n\n"
            "Consumer Complaint No. ____ of 20__\n\n"
            "{{case.client_name}}\n… Complainant\n\nVersus\n\n{{case.opposing_party}}\n… Opposite Party\n\n"
            "COMPLAINT UNDER SECTION 35 OF THE CONSUMER PROTECTION ACT, 2019\n\n"
            "The Complainant above named most respectfully submits as follows:",
        ),
        _ai(
            "parties",
            "Parties",
            "Describe the complainant (the client of the case metadata) and the opposite party or parties "
            "(for example the manufacturer, the dealer and the service centre, only where the documents show "
            "their role) in numbered paragraphs: name, description and address as documented, each cited. A "
            "missing address is a [[MISSING: …]] placeholder.",
        ),
        _ai(
            "complainant_is_consumer",
            "The complainant is a consumer",
            "Show that the complainant is a 'consumer' under s.2(7) of the Consumer Protection Act, 2019: "
            "goods bought or services hired or availed of for a consideration paid or promised (with the "
            "invoice or receipt, its date and amount), and not for resale or for a commercial purpose (goods "
            "bought exclusively for earning a livelihood by self-employment are not bought for a commercial "
            "purpose – verify). If the documents suggest a commercial purpose, say so in review_note and set "
            "needs_review.",
        ),
        _ai(
            "facts",
            "Facts",
            "Set out the facts in chronological, numbered paragraphs: the purchase or service (date, price, "
            "invoice, warranty or service terms), the defect or deficiency as it appeared (dates, job cards, "
            "complaints made and the opposite party's responses), the attempts to resolve it and the loss "
            "suffered. Write every date, amount and number exactly as in the documents; attribute the "
            "complainant's own assertions without documentary proof and flag them with needs_review.",
        ),
        _ai(
            "deficiency_or_defect",
            "Defect, deficiency or unfair trade practice",
            "Explain in law why the facts amount to a 'defect' in goods (s.2(10)), a 'deficiency' in service "
            "(s.2(11)) and/or an unfair trade practice (s.2(47)) under the Consumer Protection Act, 2019 "
            "(verify), applying each definition to the documented facts. Cite a provision only when you are "
            "confident it applies; mark others '(to be verified)'. Label the assessment as preliminary.",
        ),
        _ai(
            "jurisdiction",
            "Jurisdiction",
            "State the jurisdiction of the Commission. Pecuniary: the value of the goods or services paid as "
            "consideration decides the forum – up to ₹50 lakh the District Commission, above ₹50 lakh and up "
            "to ₹2 crore the State Commission (Consumer Protection (Jurisdiction of the District Commission, "
            "the State Commission and the National Commission) Rules, 2021 – verify); state the documented "
            "consideration with its source. Territorial (s.34(2)): where the opposite party resides, carries "
            "on business or has a branch office, where the cause of action arose, or where the complainant "
            "resides or personally works for gain; cite the documented addresses. If a fact is missing, "
            "write a [[MISSING: …]] placeholder and set needs_review.",
        ),
        _ai(
            "limitation",
            "Limitation",
            "State that the complaint is filed within two years from the date on which the cause of action "
            "arose (s.69(1) – verify), naming that date as documented with its source and marking the "
            "conclusion '(to be verified)'; do not state a computed last date as a fact. If the complaint "
            "appears to be late, add a request to condone the delay under s.69(2) with a [[MISSING: …]] "
            "placeholder for the sufficient cause, and set needs_review.",
        ),
        _ai(
            "reliefs",
            "Reliefs",
            "Formulate the reliefs under s.39 of the Consumer Protection Act, 2019 (verify) as a lettered "
            "list in one paragraph, choosing those the facts support: removal of the defect, replacement of "
            "the goods, refund of the price paid, compensation for the loss or injury suffered including "
            "mental agony, discontinuance of the unfair trade practice, and costs. State a price or refund "
            "only as documented; never compute a compensation amount the documents or the lawyer's guidance "
            "do not give – write a [[MISSING: …]] placeholder instead.",
        ),
        _ai(
            "affidavit_documents",
            "Affidavit and documents",
            "Close the complaint with (1) a paragraph stating that the complaint is supported by the "
            "affidavit of the complainant filed with it, and (2) the list of documents as a numbered list in "
            "one paragraph, one item per line, with 'LIST OF DOCUMENTS' on the first line: the invoice or "
            "receipt, the warranty card, job cards, correspondence and complaints, any legal notice and "
            "reply, and photographs, each identified by its title, number and date exactly as in the "
            "documents and cited. Set needs_review and note in review_note that the complaint can be filed "
            "online through the e-Daakhil portal (verify the Commission's current practice).",
        ),
    ],
)


IN_TEMPLATES: Final[tuple[TemplateSpec, ...]] = (
    S138_NOTICE_EN,
    S138_NOTICE_HI,
    S138_NOTICE_MR,
    S138_COMPLAINT_EN,
    S138_COMPLAINT_MR,
    PLAINT_RECOVERY_EN,
    WRITTEN_STATEMENT_EN,
    BAIL_APPLICATION_EN,
    CONSUMER_COMPLAINT_EN,
)
"""The nine India starter templates (T1-T9 of design §4.2; order = display and install order)."""

__all__ = [
    "BAIL_APPLICATION_EN",
    "CONSUMER_COMPLAINT_EN",
    "IN_TEMPLATES",
    "PLAINT_RECOVERY_EN",
    "S138_COMPLAINT_EN",
    "S138_COMPLAINT_MR",
    "S138_NOTICE_EN",
    "S138_NOTICE_HI",
    "S138_NOTICE_MR",
    "WRITTEN_STATEMENT_EN",
]
