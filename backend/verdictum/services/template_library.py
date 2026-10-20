"""Default Hungarian drafting templates (spec §10), as plain data.

``DEFAULT_TEMPLATES`` is imported by the seed script (and by :func:`verdictum.services.templates.
install_default_templates`). Every entry is exactly the body of ``POST /api/templates`` — the test-suite
validates each one through the same request schema and service validation an administrator's template goes
through, so the library can never contain something the API would reject.

Design rules for the sections:

* ``fixed`` sections hold the firm-controlled boilerplate (headings, salutations, consequences, signature
  blocks). They may only use the allowlisted placeholders ``{{case.title}}``, ``{{case.reference_no}}``,
  ``{{case.client_name}}``, ``{{case.opposing_party}}``, ``{{today}}`` and ``{{firm.name}}`` — rendering is a
  plain string replacement, never a template engine. Blank lines separate paragraphs; single newlines are line
  breaks inside a paragraph.
* ``ai`` sections carry precise instructions for Claude (written in English; the drafting prompt requires
  Hungarian output). Every instruction ends with the grounding rule: a verbatim source for each factual
  statement, ``[[HIÁNYZÓ: …]]`` for each missing datum, no invented facts.
* Statutory references in the instructions are hints for the model, which must mark any provision it is not
  certain of with "(ellenőrizendő)". The legal wording must still be reviewed by the firm's lawyers.
"""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

SectionKind = Literal["ai", "fixed"]


class SectionSpec(TypedDict):
    key: str
    title: str
    kind: SectionKind
    instructions: str
    fixed_text: str
    required: bool


class TemplateSpec(TypedDict):
    name: str
    description: str
    case_type: str | None
    procedural_stage: str | None
    objective: str | None
    language: Literal["hu", "en", "hi", "mr"]
    sections: list[SectionSpec]
    is_active: NotRequired[bool]
    is_starter: NotRequired[bool]


GROUNDING_RULE = (
    "Grounding: give a verbatim source for every factual statement (names, identifiers, dates, amounts, "
    "events). Where data this section needs is not in the documents, write [[HIÁNYZÓ: short Hungarian "
    "description]] in its place{examples}, set needs_review and list it in missing_information. Never invent "
    "facts, identifiers, amounts or dates, and never present a party's assertion as an established fact."
)


def _ai(key: str, title: str, instructions: str, *, missing: str = "", required: bool = True) -> SectionSpec:
    examples = f" (for example: {missing})" if missing else ""
    return {
        "key": key,
        "title": title,
        "kind": "ai",
        "instructions": f"{instructions.strip()}\n\n{GROUNDING_RULE.format(examples=examples)}",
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


# --------------------------------------------------------------------------- 1. Fizetési felszólítás
PAYMENT_DEMAND: TemplateSpec = {
    "name": "Fizetési felszólítás (ügyvédi)",
    "description": (
        "Ügyvédi fizetési felszólítás lejárt pénzkövetelés (vállalkozói díj, vételár, szolgáltatási díj) "
        "peren "
        "kívüli érvényesítésére: tényállás, a kötelezett kifogásai, a követelés összetétele (tőke, késedelmi "
        "kamat, behajtási költségátalány), teljesítési határidő és a perindítás jogkövetkezménye."
    ),
    "case_type": None,
    "procedural_stage": "peren_kivuli",
    "objective": "fizetesi_felszolitas",
    "language": "hu",
    "sections": [
        _fixed(
            "fejlec",
            "Fejléc",
            "{{firm.name}}\nÜgyszámunk: {{case.reference_no}}\nKelt: {{today}}",
        ),
        _ai(
            "cimzett",
            "Címzett",
            "Write the addressee block as ONE paragraph whose lines are separated by line breaks: the "
            "debtor's "
            "full name exactly as in the documents (the opposing party of the case), the name and position "
            "of "
            "its representative if a document names one (e.g. 'Dr. X vezérigazgató részére'), its seat or "
            "postal address, and a last line 'Tértivevényes ajánlott küldeményként'. Cite the passages that "
            "give the name, the representative and the address.",
            missing="[[HIÁNYZÓ: a címzett székhelye]]",
        ),
        _ai(
            "targy",
            "Tárgy",
            "Write a single line: 'Tárgy: Fizetési felszólítás – ' followed by what the claim is for in a "
            "few "
            "words, identified by the invoice number and/or the contract number exactly as in the documents "
            "(e.g. 'az EM-2026/0147 számú végszámla kiegyenlítése'). Cite the passage containing the number.",
            missing="[[HIÁNYZÓ: a számla sorszáma]]",
        ),
        _ai(
            "bevezetes",
            "Megszólítás és bevezetés",
            "First paragraph: the salutation, addressed to the debtor's representative by position if a "
            "document names one (e.g. 'Tisztelt Vezérigazgató Asszony!'), otherwise 'Tisztelt Címzett!'. "
            "Second paragraph: state that the law firm acts as the authorised legal representative of the "
            "client (the 'Ügyfél' of the case metadata) on the basis of the enclosed power of attorney "
            "(meghatalmazás), identify the client with its seat and company registration number "
            "(cégjegyzékszám) as given in the documents, and define the short names used later "
            "('a továbbiakban: Ügyfelem', and for the debtor e.g. 'a továbbiakban: Társaság'). Do not name "
            "an "
            "individual lawyer unless the lawyer's guidance names one.",
            missing="[[HIÁNYZÓ: az ügyfél cégjegyzékszáma]], [[HIÁNYZÓ: az ügyfél székhelye]]",
        ),
        _ai(
            "tenyallas",
            "Tényállás",
            "Set out the facts giving rise to the claim in chronological order, in 2-5 paragraphs: the "
            "contract (date, number, subject, agreed price), the client's performance and the handover/"
            "acceptance (date and any conditions recorded), the invoice (number, issue date, gross amount, "
            "due "
            "date) and the debtor's failure to pay by the due date. Every amount, date and number must be "
            "written exactly as in the documents. Attribute statements that rest only on the client's word "
            "('Ügyfelem tájékoztatása szerint') and flag them with needs_review. Do not discuss the debtor's "
            "objections here - a later section does.",
            missing="[[HIÁNYZÓ: a fizetési határidő]], [[HIÁNYZÓ: a szerződés kelte]]",
        ),
        _ai(
            "kifogasok",
            "A kötelezett kifogásai",
            "If the documents show that the debtor disputed the claim, withheld payment or declared a "
            "set-off "
            "(beszámítás) - for example a delay penalty (késedelmi kötbér) or alleged defects - summarise "
            "each "
            "objection with its source, then state the client's position against it, supported by the "
            "documents (e.g. a deadline-extension clause, the date of handover, the remedying of defects). "
            "Where the client's position depends on facts the documents do not prove (e.g. the date the "
            "plans "
            "were received, remedied defects without a joint inspection record), say so and set needs_review "
            "with a note on the missing proof. If no objection appears in the documents, write one sentence "
            "saying that the debtor has not raised any objection known from the documents.",
            missing="[[HIÁNYZÓ: a hiánypótlás elvégzését igazoló jegyzőkönyv]]",
            required=False,
        ),
        _ai(
            "felszolitas",
            "Felszólítás és a követelés összetétele",
            "Formally demand payment within 8 (eight) days of receipt of this letter, unless the lawyer's "
            "guidance sets another deadline. Itemise the claim as a lettered list inside one paragraph (line "
            "breaks between items): a) the principal (tőkeösszeg) with the invoice number and the amount "
            "exactly as in the documents; b) late-payment interest under Ptk. 6:155. § from the day after "
            "the "
            "documented due date until payment - state the start date only if the due date is documented and "
            "do not calculate the interest amount; c) where both parties are businesses, the debt-collection "
            "lump sum (behajtási költségátalány) equal to 40 euros under the 2016. évi IX. törvény. In a "
            "further paragraph give the client's bank account number from the documents for the transfer and "
            "ask for the invoice number as payment reference.",
            missing="[[HIÁNYZÓ: a tőkeösszeg]], [[HIÁNYZÓ: az ügyfél bankszámlaszáma]]",
        ),
        _fixed(
            "kovetkezmenyek",
            "Jogkövetkezmények",
            "Felhívom figyelmét, hogy amennyiben a fenti határidő eredménytelenül telik el, Ügyfelem "
            "követelését további felszólítás nélkül bírósági úton érvényesíti, amelynek valamennyi költsége "
            "– "
            "ideértve az eljárási illetéket és az ügyvédi munkadíjat is – Önöket terheli.\n\n"
            "Amennyiben a követelést időközben kiegyenlítették, kérem, levelemet tekintsék tárgytalannak. "
            "Egyeztetés céljából irodánk rendelkezésükre áll.",
        ),
        _fixed(
            "alairas",
            "Aláírás",
            "Tisztelettel:\n\n……………………………………\n{{firm.name}}\njogi képviselő\n(Ügyfél: {{case.client_name}})",
        ),
        _ai(
            "mellekletek",
            "Mellékletek",
            "List the enclosures as a numbered list in ONE paragraph, one item per line (line breaks), "
            "starting "
            "with 'Mellékletek:' on the first line: 1. ügyvédi meghatalmazás (másolat); then a copy of each "
            "document that proves the claim (invoice, contract, handover protocol), identified by its title, "
            "number and date exactly as in the documents. Cite each listed document.",
            required=False,
        ),
    ],
}


# --------------------------------------------------------------------------- 2. Keresetlevél (Pp. 170. §)
STATEMENT_OF_CLAIM: TemplateSpec = {
    "name": "Keresetlevél vállalkozói díj megfizetése iránt",
    "description": (
        "Elsőfokú keresetlevél vállalkozói díj és járulékai megfizetése iránt a Pp. 170. §-ában előírt "
        "szerkezetben: bevezető rész (eljáró bíróság, felek, érvényesíteni kívánt jog, pertárgyérték), "
        "érdemi "
        "rész (határozott kereseti kérelem, tények és bizonyítékok, jogi indokolás), záró rész (hatáskör és "
        "illetékesség, illeték, egyéb nyilatkozatok, mellékletek, keltezés és aláírás)."
    ),
    "case_type": None,
    "procedural_stage": "elsofoku",
    "objective": "keresetlevel",
    "language": "hu",
    "sections": [
        _ai(
            "birosag",
            "Az eljáró bíróság",
            "Write the court the statement of claim is addressed to as the first line (e.g. 'Fővárosi "
            "Törvényszék részére'), and a second line 'Ügyszám: …' left for the court. Subject-matter "
            "jurisdiction follows from the value of the claim (in property disputes above HUF 30 million the "
            "regional court, törvényszék - Pp. 20. §, ellenőrizendő) and territorial jurisdiction from the "
            "defendant's seat or a valid jurisdiction clause. Name a specific court only if the facts that "
            "determine it (amount claimed, defendant's seat or forum clause) are documented - cite them - "
            "and "
            "set needs_review so the lawyer confirms the court; otherwise write [[HIÁNYZÓ: az eljáró bíróság "
            "megnevezése]]. A registry court mentioned next to a company registration number is NOT the "
            "competent court.",
            missing="[[HIÁNYZÓ: az eljáró bíróság megnevezése]]",
        ),
        _ai(
            "felek",
            "A felek",
            "Identify the parties with their procedural status in two paragraphs (lines separated by line "
            "breaks): first the plaintiff (felperes - the client of the case metadata), then the defendant "
            "(alperes - the opposing party). For a company give: full name, seat (székhely), company "
            "registration number (cégjegyzékszám), tax number (adószám) and the representative; for a "
            "natural "
            "person: name, address and the identifying data the documents contain. In the plaintiff's "
            "paragraph add that it is represented by the law firm (named in the letterhead) under the "
            "attached "
            "power of attorney. Take every identifier from the documents and cite it.",
            missing="[[HIÁNYZÓ: az alperes cégjegyzékszáma]], [[HIÁNYZÓ: a felperes adószáma]]",
        ),
        _fixed(
            "cim",
            "Keresetlevél",
            "KERESETLEVÉL\nvállalkozói díj megfizetése iránt\n\nTisztelt Bíróság!",
        ),
        _ai(
            "erveny_jog",
            "Az érvényesíteni kívánt jog és a pertárgy értéke",
            "State that the plaintiff brings an action against the defendant for payment of the contractor's "
            "fee (vállalkozói díj) and its accessories, naming the right asserted: the fee claim arising "
            "from "
            "the contract identified by its date and number in the documents. State the value of the claim "
            "(pertárgyérték) as the principal amount claimed - interest and costs are not included - and how "
            "it is calculated (e.g. the unpaid gross amount of the final invoice, or the agreed fee less the "
            "amounts paid). Cite every amount, number and date.",
            missing="[[HIÁNYZÓ: a pertárgy értéke]]",
        ),
        _ai(
            "kereseti_kerelem",
            "Határozott kereseti kérelem",
            "Formulate the precise relief sought (határozott kereseti kérelem) in one paragraph addressing "
            "the "
            "court: 'Kérem, hogy a Tisztelt Bíróság kötelezze az alperest, hogy 15 napon belül fizessen meg "
            "a "
            "felperesnek …', itemising: the principal with its exact amount from the documents; late-payment "
            "interest under Ptk. 6:155. § from the day after the documented due date until payment (do not "
            "calculate it; state the start date only if the due date is documented); the 40 euro debt-"
            "collection lump sum (2016. évi IX. törvény) if both parties are businesses; and the costs of "
            "the "
            "proceedings (perköltség). Amounts must be written exactly as in the documents.",
            missing="[[HIÁNYZÓ: a késedelmi kamat kezdő napja]]",
        ),
        _ai(
            "tenyek",
            "Tényállás és bizonyítékok",
            "Present the facts the claim rests on in chronological, numbered paragraphs: the contract, the "
            "plaintiff's performance, handover and acceptance, invoicing, the due date, non-payment, the "
            "pre-litigation payment demand and the defendant's objections (e.g. set-off of a delay penalty, "
            "alleged defects) together with the plaintiff's answer to them. End each paragraph with the "
            "evidence that proves it in brackets, named as an attachment (e.g. '(Bizonyíték: vállalkozási "
            "szerződés – A/2. melléklet)'). Keep facts proven by documents apart from the plaintiff's own "
            "assertions: for an assertion without documentary proof (e.g. an oral agreement, a telephone "
            "notice, the date documents were received) set needs_review and state in review_note what "
            "evidence is missing (witness, e-construction-log entry, signed record).",
            missing="[[HIÁNYZÓ: a tervek átvételét igazoló bizonyíték]]",
        ),
        _ai(
            "jogi_indokolas",
            "Jogi indokolás",
            "Explain the legal grounds linking the facts to the relief sought: the contract for work "
            "(vállalkozási szerződés) and the contractor's entitlement to the fee upon performance and "
            "handover (Ptk. 6:238. § and the rules on the due date of the fee - verify the exact sections); "
            "the defendant's default and late-payment interest (Ptk. 6:155. §); the debt-collection lump sum "
            "(2016. évi IX. törvény); and, where the documents show a delay penalty or set-off objection, "
            "why "
            "the counterclaim does not exist (e.g. a contractual deadline-extension clause; kötbér: Ptk. "
            "6:186. §; beszámítás: Ptk. 6:49. §). Mark every statutory reference you are not certain of with "
            "'(ellenőrizendő)' and set needs_review. Factual premises need sources; pure legal reasoning "
            "does "
            "not.",
        ),
        _ai(
            "hataskor_illetekesseg",
            "Hatáskör és illetékesség",
            "Justify subject-matter jurisdiction (hatáskör) from the value of the claim (Pp. 20. § - "
            "ellenőrizendő) and territorial jurisdiction (illetékesség) from the defendant's seat (general "
            "jurisdiction) or a jurisdiction clause of the contract, citing the documented seat or clause. "
            "If "
            "the contract only refers to 'the court having jurisdiction', say that general jurisdiction "
            "applies. Never guess the court.",
            missing="[[HIÁNYZÓ: az alperes székhelye]]",
        ),
        _ai(
            "illetek",
            "Illeték",
            "State the procedural fee (eljárási illeték) and that it is paid electronically when the "
            "statement "
            "of claim is filed. Do NOT calculate the fee: unless the lawyer's guidance gives the amount, "
            "write "
            "[[HIÁNYZÓ: az eljárási illeték összege]] and set needs_review. You may state the value of the "
            "claim on which the fee is based, with its source.",
            missing="[[HIÁNYZÓ: az eljárási illeték összege]]",
        ),
        _ai(
            "egyeb_nyilatkozatok",
            "Egyéb nyilatkozatok",
            "Add the declarations a Hungarian statement of claim usually contains, each only where the "
            "documents or the lawyer's guidance support it: the pre-litigation attempt to settle (e.g. the "
            "payment demand letter with its date and the deadline set in it - cite it); that the plaintiff "
            "is "
            "represented by a lawyer (kötelező jogi képviselet); and that the plaintiff communicates with "
            "the "
            "court electronically through its legal representative.",
            missing="[[HIÁNYZÓ: a fizetési felszólítás kézbesítésének napja]]",
            required=False,
        ),
        _ai(
            "mellekletek",
            "Mellékletek",
            "List the attachments as a numbered list in ONE paragraph, one item per line ('A/1.', 'A/2.', "
            "…): "
            "A/1. ügyvédi meghatalmazás; then each case document used as evidence (contract, handover "
            "protocol, invoice, correspondence, payment demand) with its title, number and date exactly as "
            "in "
            "the documents; finally the proof of payment of the fee. Cite each listed document.",
            missing="[[HIÁNYZÓ: az illeték megfizetésének igazolása]]",
        ),
        _fixed(
            "alairas",
            "Keltezés és aláírás",
            "Kelt: {{today}}\n\n{{case.client_name}} felperes\njogi képviselője:\n\n"
            "……………………………………\n{{firm.name}}",
        ),
    ],
}


# --------------------------------------------------------------------------- 3. Ellenkérelem
DEFENCE: TemplateSpec = {
    "name": "Írásbeli ellenkérelem",
    "description": (
        "Alperesi írásbeli ellenkérelem elsőfokú polgári perben: bíróság és ügyszám, felek, perakadályok és "
        "pergátló kifogás, érdemi ellenkérelem, tényelőadás és bizonyítékok, jogi érvelés, beszámítás, "
        "mellékletek."
    ),
    "case_type": None,
    "procedural_stage": "elsofoku",
    "objective": "ellenkerelem",
    "language": "hu",
    "sections": [
        _ai(
            "birosag",
            "A bíróság és az ügyszám",
            "Write the court seized and the court case number (bírósági ügyszám) exactly as they appear in "
            "the "
            "documents (e.g. the served statement of claim or a court order), one per line, citing them.",
            missing="[[HIÁNYZÓ: az eljáró bíróság megnevezése]], [[HIÁNYZÓ: a bírósági ügyszám]]",
        ),
        _ai(
            "felek",
            "A felek",
            "Identify the plaintiff (felperes) and the defendant (alperes - our client, the 'Ügyfél' of the "
            "case metadata) in two paragraphs (lines separated by line breaks) with name, seat or address "
            "and "
            "identifiers (cégjegyzékszám, adószám) as given in the documents. Add that the defendant is "
            "represented by the law firm (named in the letterhead) under the attached power of attorney.",
            missing="[[HIÁNYZÓ: a felperes cégjegyzékszáma]]",
        ),
        _fixed("cim", "Ellenkérelem", "ÍRÁSBELI ELLENKÉRELEM\n\nTisztelt Bíróság!"),
        _ai(
            "bevezetes",
            "Bevezetés",
            "In one paragraph state that the defendant, through its legal representative, submits its "
            "written "
            "defence (írásbeli ellenkérelem) against the plaintiff's statement of claim within the time "
            "limit "
            "set by the court, referring to the date the statement of claim was served if it is documented.",
            missing="[[HIÁNYZÓ: a keresetlevél kézbesítésének napja]]",
        ),
        _ai(
            "perakadaly",
            "Perakadályok és pergátló kifogás",
            "Assess, strictly on the basis of the documents, whether there is a ground for a procedural "
            "objection (pergátló kifogás) - e.g. lack of jurisdiction or competence, res judicata, pending "
            "proceedings between the same parties, an arbitration clause. If a ground is documented, raise "
            "it "
            "with its source. If none is apparent, state that the defendant raises no procedural objection "
            "and "
            "set needs_review so the lawyer confirms. Never invent procedural facts.",
            required=False,
        ),
        _ai(
            "erdemi_ellenkerelem",
            "Érdemi ellenkérelem",
            "State the precise defence request: that the court dismiss the action (in full, or - if the "
            "documents or the lawyer's guidance support a partial acknowledgment - beyond the acknowledged "
            "amount, stated with its source) and order the plaintiff to pay the defendant's costs "
            "(perköltség).",
        ),
        _ai(
            "tenyek",
            "Tényelőadás és bizonyítékok",
            "Answer the plaintiff's factual allegations: state which facts the defendant admits and which it "
            "disputes, and why. Then present the defendant's own account chronologically in numbered "
            "paragraphs, each ending with the evidence that proves it in brackets (document as attachment, "
            "or "
            "witness). For an assertion of the defendant without documentary proof set needs_review and "
            "state "
            "the missing evidence in review_note.",
            missing="[[HIÁNYZÓ: a teljesítési határidő módosítását igazoló okirat]]",
        ),
        _ai(
            "jogi_ervek",
            "Jogi érvelés",
            "Explain why the claim is unfounded or not due in law - e.g. non-performance or defective "
            "performance, the fee not yet due, a contractual penalty or set-off, limitation - applying the "
            "relevant Ptk. and Pp. rules to the documented facts. Cite provisions only when you are "
            "confident "
            "they exist and apply; mark others '(ellenőrizendő)' and set needs_review.",
        ),
        _ai(
            "beszamitas",
            "Beszámítás és viszontkereset",
            "If the documents show a claim of the defendant against the plaintiff (e.g. delay penalty, "
            "damages, cost of remedying defects), present it as a set-off defence (beszámítási kifogás) with "
            "its legal basis, amount and calculation as documented, and indicate whether a counterclaim "
            "(viszontkereset) should be considered. If no such claim is documented, state that the defendant "
            "raises no set-off.",
            missing="[[HIÁNYZÓ: a beszámított követelés összege]]",
            required=False,
        ),
        _ai(
            "mellekletek",
            "Mellékletek",
            "List the attachments as a numbered list in ONE paragraph, one item per line ('B/1.', 'B/2.', "
            "…): "
            "B/1. ügyvédi meghatalmazás; then each document relied on as evidence with its title, number and "
            "date exactly as in the documents. Cite each listed document.",
            required=False,
        ),
        _fixed(
            "alairas",
            "Keltezés és aláírás",
            "Kelt: {{today}}\n\n{{case.client_name}} alperes\njogi képviselője:\n\n"
            "……………………………………\n{{firm.name}}",
        ),
    ],
}


# --------------------------------------------------------------------------- 4. Munkajogi jogi vélemény
EMPLOYMENT_OPINION: TemplateSpec = {
    "name": "Munkajogi jogi vélemény",
    "description": (
        "Ügyfélnek szóló munkajogi jogi vélemény (pl. munkaviszony megszüntetése, munkabér- és "
        "végkielégítés-követelés, munkaidő, kártérítés) a megbízás, a vizsgált dokumentumok, a tényállás, a "
        "jogi elemzés (Mt.), a kockázatok és a javaslatok rendjében."
    ),
    "case_type": "munkajog",
    "procedural_stage": "peren_kivuli",
    "objective": "jogi_velemeny",
    "language": "hu",
    "sections": [
        _fixed(
            "fejlec",
            "Fejléc",
            "JOGI VÉLEMÉNY\n\nKészítette: {{firm.name}}\nÜgyfél: {{case.client_name}}\nÜgy: {{case.title}}\n"
            "Ügyszám: {{case.reference_no}}\nKelt: {{today}}\n\n"
            "Bizalmas – ügyvédi titok. Kizárólag az ügyfél részére.",
        ),
        _ai(
            "kerdesek",
            "A megbízás és a vizsgált kérdések",
            "State that the opinion was requested by the client (case metadata) and list the legal questions "
            "it answers as numbered questions, taken from the lawyer's guidance and the case description. If "
            "the lawyer gave none, formulate the employment-law questions the documents obviously raise "
            "(e.g. "
            "lawfulness of a termination, amounts due to the employee) and set needs_review so the lawyer "
            "confirms the scope.",
        ),
        _ai(
            "dokumentumok",
            "Vizsgált dokumentumok",
            "List every case document reviewed as a numbered list in ONE paragraph, one per line, with its "
            "title, date and number as given in the document, citing each; then state in a separate "
            "paragraph "
            "that the opinion relies only on these documents and on the information provided by the client.",
        ),
        _ai(
            "tenyallas",
            "Tényállás",
            "Summarise the relevant facts chronologically: the employment relationship (employer, employee, "
            "start date, position, working time, salary, fixed or indefinite term), the relevant events "
            "(e.g. "
            "warnings, notice or dismissal, its stated reasons and date of delivery, sick leave, overtime) "
            "and "
            "each party's position. Attribute assertions ('a munkavállaló állítása szerint'), and flag "
            "contradictions between documents with needs_review.",
            missing="[[HIÁNYZÓ: a munkaviszony kezdő napja]], [[HIÁNYZÓ: a felmondás közlésének napja]]",
        ),
        _ai(
            "elemzes",
            "Jogi elemzés",
            "Answer each question in turn under the Munka Törvénykönyve (Mt., 2012. évi I. törvény) and "
            "other "
            "applicable law: identify the governing rules (for example Mt. 64-67. § on termination and the "
            "reasoning requirement, Mt. 69. § notice period, Mt. 77. § severance pay, Mt. 78. § "
            "extraordinary "
            "dismissal, Mt. 82-84. § consequences of unlawful termination), apply them to the documented "
            "facts and give a preliminary conclusion per question. Cite a section only if you are confident "
            "it "
            "exists and applies; mark others '(ellenőrizendő)' and set needs_review. Label conclusions as "
            "preliminary professional opinion.",
        ),
        _ai(
            "kockazatok",
            "Kockázatok és bizonyítási kérdések",
            "Assess the main risks for the client: litigation risk and burden of proof, deadlines (e.g. the "
            "30-day time limit for challenging a termination, Mt. 287. § - ellenőrizendő), possible amounts "
            "at "
            "stake as documented, missing evidence and contradictions between documents. Give each risk with "
            "a "
            "short reason; ground its factual premises with sources.",
            missing="[[HIÁNYZÓ: a munkáltatói intézkedés közlésének napja]]",
        ),
        _ai(
            "javaslatok",
            "Javaslatok",
            "Give concrete, prioritised recommendations: next steps, documents or witnesses to secure, "
            "deadlines to observe, negotiation or settlement options. Do not invent dates or deadlines; "
            "where a "
            "deadline depends on an undocumented date (e.g. the date of delivery of a notice), use a "
            "[[HIÁNYZÓ: …]] placeholder.",
        ),
        _fixed(
            "fenntartasok",
            "Fenntartások",
            "Jelen jogi vélemény kizárólag a fent megjelölt dokumentumok és az ügyfél által közölt "
            "információk "
            "alapján, a kelte szerinti jogszabályi környezet figyelembevételével készült. A tényállás vagy a "
            "jogszabályok változása esetén a vélemény következtetései is módosulhatnak.\n\n"
            "A jogi vélemény kizárólag az ügyfél részére készült; harmadik személy arra nem hivatkozhat, és "
            "az "
            "irodánk előzetes írásbeli hozzájárulása nélkül nem adható tovább.",
        ),
        _fixed("alairas", "Aláírás", "……………………………………\n{{firm.name}}"),
    ],
}


DEFAULT_TEMPLATES: tuple[TemplateSpec, ...] = (
    PAYMENT_DEMAND,
    STATEMENT_OF_CLAIM,
    DEFENCE,
    EMPLOYMENT_OPINION,
)
"""The four default templates of spec §10 (order = display order in the seed)."""

REQUIRED_TAXONOMY: tuple[tuple[str, str], ...] = tuple(
    sorted(
        {
            (kind, key)
            for spec in DEFAULT_TEMPLATES
            for kind, key in (
                ("case_type", spec["case_type"]),
                ("procedural_stage", spec["procedural_stage"]),
                ("objective", spec["objective"]),
            )
            if key is not None
        }
    )
)
"""``(kind, key)`` taxonomy items the default templates reference (they must exist in the firm)."""

__all__ = [
    "DEFAULT_TEMPLATES",
    "DEFENCE",
    "EMPLOYMENT_OPINION",
    "GROUNDING_RULE",
    "PAYMENT_DEMAND",
    "REQUIRED_TAXONOMY",
    "STATEMENT_OF_CLAIM",
    "SectionSpec",
    "TemplateSpec",
]
