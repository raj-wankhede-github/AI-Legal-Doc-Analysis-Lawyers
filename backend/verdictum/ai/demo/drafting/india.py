"""The India-profile section composers (:data:`IN_COMPOSERS`) and the language-aware generic composer.

Dedicated composers write the sections of the s.138 complaint in English and Marathi (the seeded
templates T4 and T5); every other section gets :func:`generic_in`, with its lead-in and page labels in the
draft language. Missing data becomes ``[[MISSING: …]]`` in the draft language; quotes stay verbatim in
their original script.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from verdictum.ai.demo.drafting.corpus import Corpus, Hit, Value, collapse
from verdictum.ai.demo.drafting.india_facts import (
    _IN_DOC_LABELS,
    InFacts,
    dmy,
    in_date_near,
    in_document_label,
    in_terms,
    relevant_in,
)
from verdictum.ai.demo.drafting.writer import Writer, _h
from verdictum.ai.provider import DemoContext, Passage
from verdictum.languages import UNCERTAIN_MARKERS, missing_marker, page_label, parse_page_label

# =========================================================================== sections and composers
_REPRESENTATIVE_TITLES_MR: dict[str, str] = {"Director": "संचालक", "Partner": "भागीदार", "Manager": "व्यवस्थापक"}


def _missing(description: str) -> str:
    return f"[[MISSING: {description}]]"


@dataclass
class InSection:
    key: str
    title: str
    instructions: str
    objective: str | None
    language: str
    ctx: DemoContext
    corpus: Corpus
    facts: InFacts

    def pick(self, en: str, mr: str) -> str:
        """The text of the draft language (the dedicated composers write English or Marathi)."""
        return mr if self.language == "mr" else en

    def missing(self, en: str, mr: str) -> str:
        return f"[[MISSING: {self.pick(en, mr)}]]"

    def value(self, value: Value | None, en: str, mr: str) -> str:
        return value.text if value is not None else self.missing(en, mr)

    @property
    def client(self) -> str:
        return self.facts.client or self.missing("name of the complainant", "फिर्यादीचे नाव")

    @property
    def opponent(self) -> str:
        return self.facts.opponent or self.missing("name of the accused", "आरोपीचे नाव")

    def verify(self) -> str:
        """The uncertainty marker of the draft language: ``(to be verified)`` / ``(पडताळणी आवश्यक)``."""
        return UNCERTAIN_MARKERS["mr" if self.language == "mr" else "en"]

    def verify_bare(self) -> str:
        """The marker without its parentheses, for use inside a parenthesis."""
        return self.verify().strip("()")


InComposer = Callable[[InSection, Writer], None]


def _mode_text(s: InSection) -> str:
    modes = s.facts.notice_modes
    if not modes:
        return s.missing("mode of dispatch of the notice", "नोटीस पाठविण्याची पद्धत")
    names = [mr if s.language == "mr" else en for en, _, mr in modes]
    joiner = s.pick(" and ", " व ")
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + joiner + names[-1]


def _served(s: InSection) -> date | None:
    value = s.facts.notice_received
    if value is None:
        return None
    day, month, year = (int(part) for part in value.text.split("."))
    return date(year, month, day)


def _plus_one_month(value: date) -> date:
    year, month = (value.year + 1, 1) if value.month == 12 else (value.year, value.month + 1)
    for day in range(value.day, 27, -1):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, min(value.day, 28))


def in_synopsis(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    no = s.value(f.cheque_no, "cheque number", "धनादेश क्रमांक")
    cheque_date = s.value(f.cheque_date, "date of the cheque", "धनादेशाचा दिनांक")
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    bank = s.value(f.drawee_bank, "drawee bank and branch", "धनादेश ज्या बँकेवर काढला ती बँक व शाखा")
    presented = s.value(f.presented_on, "date of presentation", "धनादेश सादर केल्याचा दिनांक")
    collecting = s.value(f.collecting_bank, "collecting bank", "फिर्यादीची बँक")
    returned = s.value(f.returned_on, "date of the return memo", "धनादेश परत आल्याचा दिनांक")
    reason = s.value(f.return_reason, "reason for return", "परत येण्याचे कारण")
    informed = s.value(f.memo_received, "date of receipt of the return memo", "परत ज्ञापन मिळाल्याचा दिनांक")
    notice = s.value(f.notice_date, "date of the statutory notice", "वैधानिक नोटिशीचा दिनांक")
    served = s.value(f.notice_received, "date of service of the notice", "नोटीस मिळाल्याचा दिनांक")
    reply = s.value(f.reply_date, "date of the reply", "उत्तराचा दिनांक")
    service = _served(s)
    if service is not None:
        deadline, cause = service + timedelta(days=15), service + timedelta(days=16)
        expiry = s.pick(
            f"8. Expiry of the 15 days for payment: {dmy(deadline)}; cause of action: {dmy(cause)} (computed "
            "from "
            f"the date of service – {vb}).",
            f"8. रक्कम अदा करण्याची 15 दिवसांची मुदत संपली: {dmy(deadline)}; फिर्यादीचे कारण उद्भवले: {dmy(cause)} "
            f"(नोटीस मिळाल्याच्या दिनांकावरून गणना – {vb}).",
        )
    else:
        expiry = s.pick(
            "8. Expiry of the 15 days for payment and cause of action: "
            + _missing("date of service of the notice, from which both are computed")
            + ".",
            "8. 15 दिवसांची मुदत संपण्याचा व फिर्यादीचे कारण उद्भवण्याचा दिनांक: "
            + _missing("नोटीस मिळाल्याचा दिनांक, ज्यावरून दोन्हींची गणना होते")
            + ".",
        )
    lines = [
        s.pick("SYNOPSIS OF DATES AND EVENTS", "तारखा व घटनांचा सारांश"),
        s.pick(
            f"1. Parties: {s.client} (complainant) v. {s.opponent} (accused).",
            f"1. पक्षकार: {s.client} (फिर्यादी) विरुद्ध {s.opponent} (आरोपी).",
        ),
        s.pick(
            f"2. Cheque: No. {no} dated {cheque_date} for {amount}, drawn on {bank}.",
            f"2. धनादेश: क्रमांक {no}, दिनांक {cheque_date}, रक्कम {amount}, {bank} वर काढलेला.",
        ),
        s.pick(
            f"3. Presented for collection: {presented}, through {collecting}.",
            f"3. वटविण्यासाठी सादर: दिनांक {presented}, {collecting} मार्फत.",
        ),
        s.pick(
            f"4. Returned unpaid: {returned}, reason “{reason}”.",
            f"4. न वटता परत: दिनांक {returned}, कारण “{reason}”.",
        ),
        s.pick(
            f"5. Information of dishonour (return memo) received: {informed}.",
            f"5. अनादराची माहिती (परत ज्ञापन) मिळाल्याचा दिनांक: {informed}.",
        ),
        s.pick(
            f"6. Statutory notice: dated {notice}, sent by {_mode_text(s)}; received by the accused on "
            f"{served}.",
            f"6. वैधानिक नोटीस: दिनांक {notice}, {_mode_text(s)} द्वारे पाठविली; आरोपीस दिनांक {served} रोजी "
            "मिळाली.",
        ),
        s.pick(f"7. Reply of the accused: {reply}.", f"7. आरोपीचे उत्तर: दिनांक {reply}."),
        expiry,
    ]
    w.add(
        "\n".join(lines),
        f.cheque,
        _h(f.drawee_bank),
        f.presentation,
        f.dishonour,
        _h(f.notice_date),
        _h(f.notice_received),
        _h(f.reply_date),
        needs_review=True,
        note=s.pick(
            "Sanjabij Tari v. Kishore S. Borcar (2025): check the prescribed synopsis format and the "
            "court's "
            f"practice {v}; the dates after item 7 are computed.",
            f"Sanjabij Tari v. Kishore S. Borcar (2025): सारांशाचा विहित नमुना व न्यायालयाची पद्धत तपासा {v}; "
            "मुद्दा 7 नंतरचे दिनांक गणनेने काढलेले आहेत.",
        ),
    )


def _constitution(name: str, language: str) -> str | None:
    if re.search(r"Pvt\.? Ltd\.?|Private Limited", name):
        return "खाजगी मर्यादित कंपनी" if language == "mr" else "a private limited company"
    if re.search(r"\bLtd\.?$|\bLimited$", name):
        return "कंपनी" if language == "mr" else "a company"
    if re.search(r"\bLLP$", name):
        return "मर्यादित दायित्व भागीदारी संस्था" if language == "mr" else "a limited liability partnership"
    return None


def in_parties(s: InSection, w: Writer) -> None:
    f = s.facts
    constitution = _constitution(f.client, s.language)
    office = s.value(f.client_office, "registered office of the complainant", "फिर्यादीचे नोंदणीकृत कार्यालय")
    authorisation = s.missing(
        "board resolution or power of attorney authorising the representative",
        "प्रतिनिधीस अधिकार देणारा संचालक मंडळाचा ठराव किंवा मुखत्यारपत्र",
    )
    representative = f.client_representative
    if representative is not None:
        title, name = representative
        acts = s.pick(
            f"acts through its {title}, {name.text}, whose authority is filed with the complaint: "
            f"{authorisation}",
            f"आपल्या {_REPRESENTATIVE_TITLES_MR.get(title, title)}, {name.text}, यांच्यामार्फत ही फिर्याद दाखल "
            "करीत "
            f"आहे; त्यांच्या अधिकाराचा पुरावा: {authorisation}",
        )
    else:
        acts = s.pick(
            "acts through its authorised representative "
            + _missing("name and designation of the representative")
            + f", whose authority is filed with the complaint: {authorisation}",
            "आपल्या अधिकृत प्रतिनिधीमार्फत ("
            + _missing("प्रतिनिधीचे नाव व पद")
            + f") ही फिर्याद दाखल करीत आहे; त्यांच्या अधिकाराचा पुरावा: {authorisation}",
        )
    kind = constitution or s.missing("constitution of the complainant", "फिर्यादीचे स्वरूप")
    w.add(
        s.pick(
            f"1. The complainant, {s.client}, is {kind} having its registered office at {office}, and "
            f"{acts}.",
            f"1. फिर्यादी {s.client} ही {kind} असून तिचे नोंदणीकृत कार्यालय {office} येथे आहे. फिर्यादी {acts}.",
        ),
        _h(f.client_office),
        _h(representative[1] if representative is not None else None),
    )
    business, address = f.opponent_business
    if business is not None:
        where = s.value(address, "address of the accused", "आरोपीचा पत्ता")
        w.add(
            s.pick(
                f"2. The accused, {s.opponent}, is the proprietor of {business.text}, {where}, and the "
                "drawer of "
                "the cheque in question.",
                f"2. आरोपी {s.opponent} हे {business.text} या व्यवसायाचे मालक (प्रोप्रायटर) असून त्यांचा पत्ता "
                f"{where} असा आहे. आरोपी हे प्रस्तुत धनादेशाचे आहरणकर्ता आहेत.",
            ),
            business.hit,
            _h(address),
        )
    else:
        w.add(
            s.pick(
                f"2. The accused, {s.opponent}, is the drawer of the cheque in question: "
                + _missing("constitution and address of the accused")
                + ".",
                f"2. आरोपी {s.opponent} हे प्रस्तुत धनादेशाचे आहरणकर्ता आहेत: "
                + _missing("आरोपीचे स्वरूप व पत्ता")
                + ".",
            ),
            f.cheque,
        )


def _invoice_list(s: InSection) -> tuple[str, list[Hit | None]]:
    invoices = s.facts.invoices
    if not invoices:
        return s.missing("invoice numbers and dates", "बीजक क्रमांक व दिनांक"), []
    parts = []
    for invoice in invoices:
        details = ", ".join(x for x in (invoice.issued, invoice.amount) if x)
        parts.append(f"{invoice.no} ({details})" if details else invoice.no)
    joiner = s.pick(" and ", " व ")
    text = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + joiner + parts[-1]
    return text, [invoice.hit for invoice in invoices]


def in_debt_and_cheque(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    invoices, invoice_hits = _invoice_list(s)
    w.add(
        s.pick(
            f"1. The complainant supplied goods to the accused under Invoice Nos. {invoices}.",
            f"1. फिर्यादीने बीजक क्रमांक {invoices} अन्वये आरोपीस माल पुरविला.",
        ),
        f.supply,
        *invoice_hits,
    )
    if f.total is not None:
        w.add(
            s.pick(
                f"2. The total value of the goods supplied is {f.total.text}.",
                f"2. पुरविलेल्या मालाचे एकूण मूल्य {f.total.text} आहे.",
            ),
            f.total.hit,
        )
    if f.acknowledgment is not None or f.acknowledgment_local is not None:
        when = in_date_near(f.acknowledgment, r"acknowledged|writing")
        on = dmy(when) if when else s.missing("date of the acknowledgment", "पोचपावतीचा दिनांक")
        w.add(
            s.pick(
                f"3. The accused's site supervisor acknowledged in writing on {on} that the goods were "
                "received "
                "in good condition.",
                f"3. आरोपीच्या साइट पर्यवेक्षकाने दिनांक {on} रोजी सर्व माल सुस्थितीत मिळाल्याचे लेखी मान्य केले.",
            ),
            f.acknowledgment,
            f.acknowledgment_local,
        )
    if f.balance is not None:
        w.add(
            s.pick(
                f"4. According to the complainant's statement of account, {f.balance.text} is due from the "
                "accused.",
                f"4. फिर्यादीच्या खाते उताऱ्यानुसार आरोपीकडून {f.balance.text} इतकी रक्कम येणे बाकी आहे.",
            ),
            f.balance.hit,
        )
    defences = f.defences
    no = s.value(f.cheque_no, "cheque number", "धनादेश क्रमांक")
    on = s.value(f.cheque_date, "date of the cheque", "धनादेशाचा दिनांक")
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    bank = s.value(f.drawee_bank, "drawee bank and branch", "बँक व शाखा")
    reply = next((d for d in f.documents if d.kind == "reply"), None)
    label = in_document_label(reply, s.language) if reply is not None else None
    raised_by = s.pick(f"The {label}" if label else "The documents", f"{label} यात" if label else "कागदपत्रांत")
    w.add(
        s.pick(
            f"5. Towards discharge of the said liability, the accused issued Cheque No. {no} dated {on} for "
            f"{amount}, drawn on {bank}, in favour of the complainant.",
            f"5. सदर देण्याच्या फेडीसाठी आरोपीने फिर्यादीच्या नावे {bank} वर काढलेला धनादेश क्रमांक {no}, दिनांक "
            f"{on}, रक्कम {amount} दिला.",
        ),
        f.cheque,
        _h(f.drawee_bank),
        needs_review=bool(defences),
        note=(
            s.pick(
                f"{raised_by} raises defences (security cheque, cash payment, quality, the supervisor's "
                "authority, as far as stated there): decide how to meet them; on security cheques see "
                "Sripati "
                f"Singh v. State of Jharkhand, 2021 {v}.",
                f"{raised_by} आरोपीचे बचाव आहेत (सुरक्षा धनादेश, रोख रक्कम, मालाचा दर्जा, पर्यवेक्षकाचा अधिकार – "
                "जेथे नमूद आहेत): त्यांना कसे उत्तर द्यायचे ते ठरवा; सुरक्षा धनादेशाबाबत Sripati Singh v. State "
                f"of Jharkhand, 2021 पाहा {v}.",
            )
            if defences
            else None
        ),
    )
    w.add(
        s.pick(
            "6. The cheque was issued for the discharge of a legally enforceable debt or liability; under "
            "Section "
            "139 of the Negotiable Instruments Act, 1881 the holder is presumed to have received it for the "
            f"discharge of a debt or liability {v}.",
            "6. सदर धनादेश कायदेशीररीत्या वसूलपात्र कर्ज किंवा दायित्वाच्या फेडीसाठी देण्यात आला होता; परक्राम्य "
            "संलेख अधिनियम, 1881 च्या कलम 139 अन्वये धारकाने तो कर्ज किंवा दायित्वाच्या फेडीसाठी स्वीकारला असे "
            f"गृहीत धरले जाते {v}.",
        ),
        f.enforceable_debt,
    )


def in_dishonour_and_notice(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    presented = s.value(f.presented_on, "date of presentation", "धनादेश सादर केल्याचा दिनांक")
    collecting = s.value(f.collecting_bank, "collecting bank", "फिर्यादीची बँक")
    w.add(
        s.pick(
            f"1. The complainant presented the cheque for collection on {presented} through its banker, "
            f"{collecting}.",
            f"1. फिर्यादीने सदर धनादेश दिनांक {presented} रोजी आपल्या बँकेमार्फत, {collecting}, वटविण्यासाठी सादर "
            "केला.",
        ),
        f.presentation,
    )
    returned = s.value(f.returned_on, "date of the return memo", "धनादेश परत आल्याचा दिनांक")
    reason = s.value(f.return_reason, "reason for return", "परत येण्याचे कारण")
    informed = s.value(f.memo_received, "date of receipt of the return memo", "परत ज्ञापन मिळाल्याचा दिनांक")
    w.add(
        s.pick(
            f"2. The cheque was returned unpaid on {returned} with the remark “{reason}”, and the "
            "complainant "
            f"received the cheque return memo on {informed}.",
            f"2. सदर धनादेश दिनांक {returned} रोजी “{reason}” या शेऱ्यासह न वटता परत आला आणि फिर्यादीस धनादेश "
            f"परत ज्ञापन दिनांक {informed} रोजी मिळाले.",
        ),
        f.dishonour,
    )
    notice = s.value(f.notice_date, "date of the statutory notice", "वैधानिक नोटिशीचा दिनांक")
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    w.add(
        s.pick(
            f"3. By its advocate's notice dated {notice} under Section 138(b) of the Negotiable Instruments "
            "Act, "
            f"1881, sent within 30 days of receiving the information of dishonour {v}, the complainant "
            "called "
            f"upon the accused to pay {amount} within 15 days of the receipt of the notice.",
            f"3. अनादराची माहिती मिळाल्यापासून 30 दिवसांच्या आत {v} फिर्यादीने वकिलांमार्फत दिनांक {notice} रोजी "
            f"परक्राम्य संलेख अधिनियम, 1881 च्या कलम 138(b) अन्वये नोटीस पाठवून नोटीस मिळाल्यापासून 15 दिवसांच्या "
            f"आत {amount} इतकी रक्कम अदा करण्याची मागणी केली.",
        ),
        _h(f.notice_date),
        f.demand,
        needs_review=True,
        note=s.pick(
            "Check that the notice was sent within 30 days of the information of dishonour (proviso (b) to "
            "Section 138).",
            "अनादराची माहिती मिळाल्यापासून 30 दिवसांच्या आत नोटीस पाठविली हे तपासा (कलम 138 चे परंतुक (b)).",
        ),
    )
    when = in_date_near(f.notice_sent, r" on |दिनांक")
    sent_on = dmy(when) if when else notice
    w.add(
        s.pick(
            f"4. The notice was sent by {_mode_text(s)} on {sent_on}.",
            f"4. सदर नोटीस दिनांक {sent_on} रोजी {_mode_text(s)} द्वारे पाठविण्यात आली.",
        ),
        f.notice_sent,
    )
    if f.tracking is not None:
        w.add(
            s.pick(
                "5. The delivery of the notice is shown by the postal record in the file.",
                "5. नोटीस पोहोचल्याचे पोस्टाच्या अभिलेखावरून दिसते.",
            ),
            f.tracking,
        )
    else:
        w.add(
            s.pick(
                "5. Proof of delivery of the notice: "
                + _missing("India Post tracking report showing the delivery of the notice")
                + ".",
                "5. नोटीस पोहोचल्याचा पुरावा: " + _missing("नोटीस पोहोचल्याचा इंडिया पोस्ट ट्रॅकिंग अहवाल") + ".",
            ),
            needs_review=True,
            note=s.pick(
                "No postal tracking report or acknowledgment card is in the file; the date of service "
                "decides "
                "the cause of action.",
                "फाइलमध्ये पोस्टाचा ट्रॅकिंग अहवाल किंवा पोचपावती नाही; नोटीस मिळाल्याच्या दिनांकावर फिर्यादीचे "
                "कारण अवलंबून आहे.",
            ),
        )
    if f.reply_date is not None:
        w.add(
            s.pick(
                f"6. The accused sent a reply dated {f.reply_date.text} through his advocate.",
                f"6. आरोपीने आपल्या वकिलांमार्फत दिनांक {f.reply_date.text} रोजी उत्तर पाठविले.",
            ),
            f.reply_date.hit,
        )
    if f.no_payment is not None:
        w.add(
            s.pick(
                "7. No payment has been received from the accused after the return of the cheque.",
                "7. धनादेश परत आल्यानंतर आरोपीकडून कोणतीही रक्कम मिळालेली नाही.",
            ),
            f.no_payment,
        )


def in_cause_of_action(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    service = _served(s)
    if service is None or f.notice_received is None:
        w.add(
            s.pick(
                "1. The date on which the accused received the notice: "
                + _missing("date of service of the notice; the cause of action is computed from it")
                + ".",
                "1. आरोपीस नोटीस मिळाल्याचा दिनांक: "
                + _missing("नोटीस मिळाल्याचा दिनांक; त्यावरून फिर्यादीच्या कारणाची गणना होते")
                + ".",
            ),
            needs_review=True,
        )
        return
    deadline, cause = service + timedelta(days=15), service + timedelta(days=16)
    later = _plus_one_month(cause)
    conservative = later - timedelta(days=1)
    w.add(
        s.pick(
            f"1. The accused received the notice on {f.notice_received.text}.",
            f"1. आरोपीस नोटीस दिनांक {f.notice_received.text} रोजी मिळाली.",
        ),
        f.notice_received.hit,
    )
    w.add(
        s.pick(
            "2. The period of 15 days for payment under proviso (c) to Section 138 expired on "
            f"{dmy(deadline)} "
            f"without payment, and the cause of action arose on {dmy(cause)} (computed from the date of "
            "receipt "
            f"of the notice – {vb}).",
            f"2. कलम 138 च्या परंतुक (c) प्रमाणे रक्कम अदा करण्याची 15 दिवसांची मुदत दिनांक {dmy(deadline)} रोजी "
            f"संपली व रक्कम अदा न झाल्याने फिर्यादीचे कारण दिनांक {dmy(cause)} रोजी उद्भवले (नोटीस मिळाल्याच्या "
            f"दिनांकावरून गणना – {vb}).",
        ),
        f.notice_received.hit,
        f.no_payment,
        needs_review=True,
        note=s.pick(
            "Computed by the demo from the documented date of service; verify.",
            "नोंदलेल्या दिनांकावरून डेमोने केलेली गणना; पडताळा.",
        ),
    )
    w.add(
        s.pick(
            "3. Under Section 142(1)(b) of the Negotiable Instruments Act, 1881 the complaint must be filed "
            "within "
            f"one month of the date on which the cause of action arises {v}. Courts exclude the day on which "
            "the "
            "cause of action arises when computing the month (Saketh India Ltd. v. India Securities Ltd., "
            "1999; "
            f"Econ Antri Ltd. v. Rom Industries Ltd., 2014 – {vb}): the last date is {dmy(conservative)} on "
            "the "
            f"conservative reading and {dmy(later)} when that day is excluded (both {vb}). The complaint "
            "should "
            f"therefore be filed by {dmy(conservative)}.",
            "3. परक्राम्य संलेख अधिनियम, 1881 च्या कलम 142(1)(b) प्रमाणे फिर्यादीचे कारण उद्भवल्यापासून एका "
            f"महिन्याच्या आत फिर्याद दाखल करणे आवश्यक आहे {v}. महिन्याची गणना करताना फिर्यादीचे कारण उद्भवल्याचा "
            "दिवस वगळला जातो (Saketh India Ltd. v. India Securities Ltd., 1999; Econ Antri Ltd. v. Rom "
            "Industries "
            f"Ltd., 2014 – {vb}): काटेकोर गणनेनुसार शेवटचा दिनांक {dmy(conservative)} व तो दिवस वगळल्यास "
            f"{dmy(later)} आहे (दोन्ही {vb}). त्यामुळे फिर्याद {dmy(conservative)} पर्यंत दाखल करावी.",
        ),
        needs_review=True,
        note=s.pick(
            "Both candidate last dates are computed; confirm the limitation with the advocate.",
            "दोन्ही संभाव्य शेवटचे दिनांक गणनेने काढलेले आहेत; मुदतीची वकिलांकडून खात्री करा.",
        ),
    )
    w.add(
        s.pick(
            "4. The present complaint is filed within one month of the date on which the cause of action "
            "arose "
            f"and is within limitation {v}.",
            f"4. प्रस्तुत फिर्याद फिर्यादीचे कारण उद्भवल्यापासून एका महिन्याच्या आत, मुदतीत दाखल केली जात आहे {v}.",
        ),
        needs_review=True,
        note=s.pick(
            "Confirm the filing date against the last date above.",
            "दाखल करण्याचा दिनांक वरील शेवटच्या दिनांकाशी पडताळा.",
        ),
    )


def in_jurisdiction(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    if f.collecting_bank is None:
        w.add(
            s.pick(
                "1. Territorial jurisdiction under Section 142(2)(a) of the Negotiable Instruments Act, 1881 "
                f"{v}: " + _missing("branch of the bank where the complainant maintains its account") + ".",
                f"1. परक्राम्य संलेख अधिनियम, 1881 च्या कलम 142(2)(a) प्रमाणे अधिकारक्षेत्र {v}: "
                + _missing("फिर्यादीचे खाते असलेली बँकेची शाखा")
                + ".",
            ),
            needs_review=True,
        )
        return
    bank = f.collecting_bank.text
    w.add(
        s.pick(
            f"1. The complainant delivered the cheque for collection through its account with {bank}. Under "
            f"Section 142(2)(a) of the Negotiable Instruments Act, 1881, as amended in 2015 {v}, the "
            "complaint lies "
            "before the Court within whose local limits that branch is situated.",
            f"1. फिर्यादीने सदर धनादेश {bank} येथील आपल्या खात्यामार्फत वटविण्यासाठी सादर केला. परक्राम्य संलेख "
            f"अधिनियम, 1881 च्या कलम 142(2)(a) प्रमाणे (2015 ची सुधारणा – {vb}) ज्या न्यायालयाच्या स्थानिक हद्दीत ती "
            "शाखा आहे, त्या न्यायालयास प्रस्तुत फिर्याद चालविण्याचे अधिकारक्षेत्र आहे.",
        ),
        f.collecting_bank.hit,
        f.account,
        needs_review=True,
        note=s.pick(
            "Confirm that the branch lies within the local limits of this Court.",
            "ती शाखा या न्यायालयाच्या स्थानिक हद्दीत असल्याची खात्री करा.",
        ),
    )
    if f.court_place is not None:
        w.add(
            s.pick(
                "2. The statutory notice states that the complaint would be filed before the competent "
                "court at "
                f"{f.court_place.text}.",
                f"2. वैधानिक नोटिशीत फिर्याद {f.court_place.text} येथील सक्षम न्यायालयात दाखल करण्यात येईल असे "
                "नमूद आहे.",
            ),
            f.court_place.hit,
        )


def in_reliefs(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    amount = s.value(f.cheque_amount, "amount of the cheque", "धनादेशाची रक्कम")
    w.add(
        s.pick(
            "It is therefore most respectfully prayed that this Hon'ble Court may be pleased to:\n"
            "(a) take cognizance of the offence punishable under Section 138 of the Negotiable Instruments "
            "Act, "
            "1881 and issue process against the accused;\n"
            "(b) try and punish the accused under Section 138 of the said Act;\n"
            "(c) direct the accused to pay interim compensation under Section 143A of the said Act (up to "
            "20% of "
            f"the cheque amount of {amount});\n"
            "(d) award compensation to the complainant under Section 357 CrPC / Section 395 BNSS (which of "
            "them "
            f"applies: {vb});\n"
            "(e) pass any other order this Hon'ble Court deems fit in the interest of justice.",
            "सबब, माननीय न्यायालयास नम्र प्रार्थना की:\n"
            "(a) परक्राम्य संलेख अधिनियम, 1881 च्या कलम 138 अन्वये शिक्षापात्र गुन्ह्याची दखल घेऊन आरोपीविरुद्ध "
            "आदेशिका काढावी;\n"
            "(b) आरोपीविरुद्ध कलम 138 अन्वये खटला चालवून त्यास शिक्षा द्यावी;\n"
            f"(c) कलम 143A अन्वये आरोपीस अंतरिम भरपाई देण्याचा आदेश द्यावा (धनादेशाच्या {amount} या रकमेच्या "
            "कमाल 20%);\n"
            "(d) फौजदारी प्रक्रिया संहितेचे कलम 357 / भारतीय नागरिक सुरक्षा संहितेचे कलम 395 अन्वये फिर्यादीस "
            f"भरपाई मंजूर करावी (कोणती संहिता लागू – {vb});\n"
            "(e) न्यायहितास्तव योग्य वाटेल असा अन्य आदेश द्यावा.",
        ),
        f.cheque,
        needs_review=True,
        note=s.pick(
            "Under the proviso to Section 223(1) BNSS no cognizance is to be taken without giving the "
            "accused an "
            "opportunity of being heard; High Courts differ on whether this applies to s.138 complaints "
            f"{v}.",
            "भारतीय नागरिक सुरक्षा संहितेच्या कलम 223(1) च्या परंतुकानुसार आरोपीस सुनावणीची संधी दिल्याशिवाय दखल "
            "घेऊ नये; हे कलम 138 च्या फिर्यादींना लागू होते की नाही याबाबत उच्च न्यायालयांचे मत भिन्न आहे "
            f"{v}.",
        ),
    )


def in_list_of_documents(s: InSection, w: Writer) -> None:
    f = s.facts
    v = s.verify()
    vb = s.verify_bare()
    documents = {d.kind: d for d in f.documents}
    hits: list[Hit | None] = []

    def present(kind: str, missing_en: str, missing_mr: str, suffix_en: str = "", suffix_mr: str = "") -> str:
        document = documents.get(kind)
        if document is None:
            fallback = _IN_DOC_LABELS[kind]["mr" if s.language == "mr" else "en"][1]
            return f"{_capital(fallback)}: {s.missing(missing_en, missing_mr)}"
        hits.append(document.hit)
        return _capital(in_document_label(document, s.language)) + s.pick(suffix_en, suffix_mr)

    no = s.value(f.cheque_no, "cheque number", "धनादेश क्रमांक")
    on = s.value(f.cheque_date, "date of the cheque", "धनादेशाचा दिनांक")
    invoices = ", ".join(invoice.no for invoice in f.invoices) or s.missing("invoice numbers", "बीजक क्रमांक")
    lines = [
        s.pick("LIST OF DOCUMENTS", "कागदपत्रांची यादी"),
        s.pick(
            "1. Authorisation of the complainant's representative: "
            + _missing("board resolution or power of attorney"),
            "1. फिर्यादीच्या अधिकृत प्रतिनिधीचा अधिकार: " + _missing("संचालक मंडळाचा ठराव किंवा मुखत्यारपत्र"),
        ),
        s.pick(
            f"2. Original Cheque No. {no} dated {on}: " + _missing("the original cheque"),
            f"2. मूळ धनादेश क्रमांक {no}, दिनांक {on}: " + _missing("मूळ धनादेश"),
        ),
        "3. "
        + present(
            "memo",
            "the bank's cheque return memo",
            "बँकेचे धनादेश परत ज्ञापन",
            " (scanned copy; the original is needed)",
            " (स्कॅन प्रत; मूळ आवश्यक)",
        ),
        "4. " + present("notice", "copy of the statutory notice", "वैधानिक नोटिशीची प्रत", " (copy)", " (प्रत)"),
        s.pick(
            "5. Postal receipts and proof of delivery of the notice: "
            + _missing("postal receipts and the proof of delivery"),
            "5. नोटीस पाठविल्याच्या पावत्या व पोहोचल्याचा पुरावा: " + _missing("पोस्टाच्या पावत्या व पोहोच पुरावा"),
        ),
        "6. " + present("reply", "reply of the accused, if any", "आरोपीचे उत्तर (असल्यास)"),
        "7. " + present("receipt", "acknowledgment of delivery of the goods", "माल मिळाल्याची पोचपावती"),
        "8. " + present("statement", "statement of account", "खाते उतारा"),
        s.pick(
            f"9. Invoices {invoices}: " + _missing("copies of the invoices"),
            f"9. बीजके {invoices}: " + _missing("बीजकांच्या प्रती"),
        ),
        s.pick(
            "10. Affidavit of evidence of the complainant (Section 145 of the Negotiable Instruments Act "
            f"– {vb}): "
            "to be filed",
            f"10. फिर्यादीचे पुराव्याचे शपथपत्र (परक्राम्य संलेख अधिनियमाचे कलम 145 – {vb}): दाखल करावयाचे",
        ),
        s.pick(
            "11. Certificate under Section 63 of the Bharatiya Sakshya Adhiniyam, 2023 for the electronic "
            "records "
            f"(e-mail, ledger print-out) {v}: to be filed",
            "11. इलेक्ट्रॉनिक अभिलेखांसाठी (ई-मेल, खाते उताऱ्याची प्रत) भारतीय साक्ष्य अधिनियम, 2023 च्या कलम 63 "
            f"अन्वये प्रमाणपत्र {v}: दाखल करावयाचे",
        ),
    ]
    w.add("\n".join(lines), *hits)


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


IN_COMPOSERS: dict[tuple[str, str], InComposer] = {
    ("cheque_complaint", "synopsis"): in_synopsis,
    ("cheque_complaint", "parties"): in_parties,
    ("cheque_complaint", "debt_and_cheque"): in_debt_and_cheque,
    ("cheque_complaint", "dishonour_and_notice"): in_dishonour_and_notice,
    ("cheque_complaint", "cause_of_action_limitation"): in_cause_of_action,
    ("cheque_complaint", "jurisdiction"): in_jurisdiction,
    ("cheque_complaint", "reliefs"): in_reliefs,
    ("cheque_complaint", "list_of_documents"): in_list_of_documents,
}
"""Composers of the s.138 complaint (T4 English, T5 Marathi), keyed by (objective, section key)."""
IN_COMPOSER_LANGUAGES = frozenset({"en", "mr"})
"""Languages the dedicated composers write; any other language gets the generic composer."""

# Texts of the generic composer, per draft language (Hindi and Marathi machine-written).
_IN_QUOTE_LEAD: dict[str, str] = {
    "en": "According to {source}: “{quote}”",
    "hi": "{source} के अनुसार: “{quote}”",
    "mr": "{source} नुसार: “{quote}”",
}
_IN_NOTHING_FOUND: dict[str, str] = {
    "en": "data for the section “{title}” not found in the documents",
    "hi": "“{title}” खंड के लिए आवश्यक जानकारी दस्तावेज़ों में नहीं मिली",
    "mr": "“{title}” विभागासाठी आवश्यक माहिती कागदपत्रांत सापडली नाही",
}


def _in_text_language(language: str) -> str:
    return language if language in ("en", "hi", "mr") else "en"


def in_page_label(label: str, language: str) -> str:
    """A stored page label as a draft in ``language`` writes it: the page label is stored in the document's
    language, so an English document's ``Page 1`` is ``पृष्ठ 1`` in a Hindi draft, as in the sources list of the
    Word export. DOCX block labels (``¶ 1–30``) stay as stored."""
    page_no = parse_page_label(label)
    return page_label(language, page_no) if page_no is not None else label


def in_source_name(s: InSection, passage: Passage) -> str:
    """How a paragraph names its source: the document's kind and date and the page label in the draft
    language, never a file name when the kind is known (``the reply of the accused dated 22.09.2026
    (¶ 1–12)``)."""
    language = _in_text_language(s.language)
    document = next(
        (d for d in s.facts.documents if d.hit.unit.passage.document_ref == passage.document_ref), None
    )
    label = in_document_label(document, language) if document is not None else passage.filename
    if language == "en" and document is not None and document.kind != "other":
        label = f"the {label}"
    return f"{label} ({in_page_label(passage.page_label, language)})"


def _earlier_text(ctx: DemoContext) -> str:
    """The paragraphs of the sections written before this one (``extras["previous_sections"]``), collapsed and
    case-folded, for spotting a quote an earlier section already gave."""
    texts: list[str] = []
    for section in ctx.extras.get("previous_sections") or []:
        if isinstance(section, Mapping):
            texts.extend(collapse(str(text)).casefold() for text in section.get("paragraphs") or [])
    return "\n".join(texts)


def generic_in(s: InSection, w: Writer) -> None:
    """Any India-profile section without a dedicated composer: the most relevant passages, quoted verbatim
    with a lead-in in the draft language, or a marker when the documents have nothing for the section.

    A passage an earlier section of the draft already quotes is left out, so the sections do not repeat the
    same quotes; only when every relevant passage was quoted before does the section quote the best one again.
    """
    language = _in_text_language(s.language)
    terms = in_terms(s.title) | in_terms(s.instructions)
    hits = relevant_in(s.corpus, terms, set(), limit=12)
    earlier = _earlier_text(s.ctx)
    fresh = [hit for hit in hits if collapse(hit.quote()).casefold() not in earlier] if earlier else hits
    for hit in fresh[:3] if fresh else hits[:1]:
        w.add(
            _IN_QUOTE_LEAD[language].format(source=in_source_name(s, hit.unit.passage), quote=hit.quote()),
            hit,
        )
    if not w.paragraphs:
        w.add(missing_marker(language, _IN_NOTHING_FOUND[language].format(title=s.title)))
