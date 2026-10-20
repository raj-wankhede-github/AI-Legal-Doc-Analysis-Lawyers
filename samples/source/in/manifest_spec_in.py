"""Hand-authored part of ``samples/in/manifest.json`` (the Indian sample set).

``build_in.py`` combines this with measured values (page counts, sizes, hashes, where each verbatim sentence was
found) and refuses to write the manifest if a verbatim sentence is not present in the extracted text.

Every verbatim sentence is a source string of ``case_facts_in.py`` and is located with the extractor of its
document (``DocSpecIn.extractor``): python-docx paragraph or cell text for DOCX, PDFium text for the Latin text
PDF, and the ground truth (the source lines) for the scan. No sentence is ever taken from a Devanagari PDF text
layer (critic B-M1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Final, Literal

import case_facts_in as f

Kind = Literal["pdf", "scanned_pdf", "docx"]
Extractor = Literal["pdfium", "docx", "ground_truth"]
Language = Literal["en", "hi", "mr"]


@dataclass(frozen=True)
class DocSpecIn:
    filename: str
    kind: Kind
    extractor: Extractor
    content_language: Language
    title: str
    description_en: str
    key_facts: dict[str, Any]
    verbatim_sentences: tuple[str, ...]
    expected_pages: tuple[int, int]  # inclusive range (PDF: measured; DOCX: as rendered by MS Word)
    notice_languages: tuple[Language, ...]
    must_contain: tuple[str, ...] = field(default_factory=tuple)
    # DOCX is reflowable; this is the page count Microsoft Word renders at A4 (``verify_samples.py --word``).
    docx_rendered_pages: int | None = None


def _d(label_en: str, value: date) -> dict[str, Any]:
    return {"label_en": label_en, "date": value.isoformat(), "text": f.dmy(value)}


def _amt(label_en: str, value: int) -> dict[str, Any]:
    return {"label_en": label_en, "amount": value, "currency": "INR", "text": f.rupees(value)}


CLIENT_PARTY: Final = {
    "name": f.CLIENT.en,
    "role_en": "complainant / payee",
    "is_law_firm_client": True,
    "address": f.CLIENT_ADDRESS,
    "gstin": f.CLIENT_GSTIN,
    "pan": f.CLIENT_PAN,
}
DRAWER_PARTY: Final = {
    "name": f.DRAWER.en,
    "role_en": f"accused / drawer, proprietor of {f.DRAWER_BUSINESS.en}",
    "is_law_firm_client": False,
    "business": f.DRAWER_BUSINESS.en,
    "address": f.DRAWER_ADDRESS,
    "gstin": f.DRAWER_GSTIN,
    "pan": f.DRAWER_PAN,
}
CHEQUE: Final = {
    "no": f.CHEQUE_NO,
    "date": f.CHEQUE_DATE.isoformat(),
    "amount": f.CHEQUE_AMOUNT,
    "currency": "INR",
    "drawee_bank": f"{f.DRAWEE_BANK.en}, {f.DRAWEE_BRANCH.en}",
    "drawee_ifsc": f.DRAWEE_IFSC,
    "collecting_bank": f"{f.COLLECTING_BANK.en}, {f.COLLECTING_BRANCH.en}",
    "collecting_ifsc": f.COLLECTING_IFSC,
}
INVOICE_FACTS: Final = [
    {
        "no": inv.no,
        "date": inv.issued.isoformat(),
        "goods_en": inv.description_en,
        "quantity_en": inv.quantity_en,
        "amount": inv.amount,
        "currency": "INR",
    }
    for inv in f.INVOICES
]
REPLY = f.REPLY_PARAGRAPHS_MR

DOCUMENTS: Final[tuple[DocSpecIn, ...]] = (
    DocSpecIn(
        filename="01_legal_notice_s138_en.pdf",
        kind="pdf",
        extractor="pdfium",
        content_language="en",
        title=f"Legal notice under Section 138(b) NI Act ({f.LAW_FIRM_FILE_NO})",
        description_en=(
            f"Statutory demand notice of {f.en_date(f.NOTICE_DATE)} from {f.LAW_FIRM.en} for {f.CLIENT.en} to "
            f"{f.DRAWER.en} ({f.DRAWER_BUSINESS.en}): supplies of July 2026 under three invoices, Cheque No. "
            f"{f.CHEQUE_NO} for {f.rupees(f.CHEQUE_AMOUNT)} returned unpaid ('Funds Insufficient') on "
            f"{f.dmy(f.CHEQUE_RETURNED)}, memo received {f.dmy(f.MEMO_RECEIVED)}; demand to pay within 15 days, "
            "otherwise a complaint under sections 138/142 at Pune. Sent by Speed Post and e-mail (no tracking "
            "report in the file)."
        ),
        key_facts={
            "law_firm": {
                "name": f.LAW_FIRM.en,
                "address": f.LAW_FIRM_ADDRESS,
                "file_no": f.LAW_FIRM_FILE_NO,
                "advocate": f.ADVOCATE_NAME,
            },
            "on_behalf_of": CLIENT_PARTY,
            "addressee": DRAWER_PARTY,
            "cheque": CHEQUE,
            "invoices": INVOICE_FACTS,
            "dates": [
                _d("notice date", f.NOTICE_DATE),
                _d("cheque presented", f.CHEQUE_PRESENTED),
                _d("cheque returned unpaid", f.CHEQUE_RETURNED),
                _d("return memo received by the payee", f.MEMO_RECEIVED),
                _d("goods receipt signed at the site", f.RECEIPT_DATE),
            ],
            "amounts": [_amt("cheque amount = total of the three invoices", f.CHEQUE_AMOUNT)],
            "payment_days": f.NOTICE_PAYMENT_DAYS,
            "service": "Speed Post and e-mail; no tracking report in the file",
            "legal_basis": ["NI Act 1881 s.138(b)", "NI Act 1881 ss.138, 142"],
        },
        verbatim_sentences=(
            f.NOTICE_PARAGRAPHS[1],
            f.NOTICE_PARAGRAPHS[2],
            f.NOTICE_PARAGRAPHS[3],
            f.NOTICE_PARAGRAPHS[4],
            f.NOTICE_PARAGRAPHS[6],
            f.NOTICE_PARAGRAPHS[7],
            f.NOTICE_PARAGRAPHS[8],
            f.NOTICE_PARAGRAPHS[9],
            f.NOTICE_PARAGRAPHS[11],
            f.NOTICE_SENT_LINE,
        ),
        expected_pages=(2, 2),
        notice_languages=("en",),
        must_contain=(
            f.CHEQUE_NO,
            f.rupees(f.CHEQUE_AMOUNT),
            f.CLIENT.en,
            f.DRAWER.en,
            f.DRAWER_BUSINESS.en,
            f.dmy(f.CHEQUE_RETURNED),
            f.dmy(f.MEMO_RECEIVED),
            "Funds Insufficient",
            f.LAW_FIRM_FILE_NO,
            *(inv.no for inv in f.INVOICES),
        ),
    ),
    DocSpecIn(
        filename="02_delivery_receipt_hi.docx",
        kind="docx",
        extractor="docx",
        content_language="hi",
        title="Goods receipt (माल प्राप्ति पावती), Hindi",
        description_en=(
            f"Hindi goods receipt of {f.en_date(f.RECEIPT_DATE)} signed at the site {f.SITE.en} by the drawer's "
            f"site supervisor {f.SUPERVISOR.en}: a table of the three deliveries (invoices "
            f"{f.INVOICES[0].no} to {f.INVOICES[-1].no}, total ₹{f.in_number(f.INVOICE_TOTAL)}) and the "
            "confirmation that everything arrived 'अच्छी हालत में' (in good condition) without shortage or "
            "defect. Dates partly in Devanagari digits. No company seal and no statement of the supervisor's "
            "authority."
        ),
        key_facts={
            "signed_by": {"name": f.SUPERVISOR.en, "role_en": f"site supervisor of {f.DRAWER_BUSINESS.en}"},
            "site": f.SITE.en,
            "supplier": f.CLIENT.en,
            "invoices": INVOICE_FACTS,
            "dates": [_d("receipt signed (last delivery)", f.RECEIPT_DATE)],
            "amounts": [_amt("total of the three invoices", f.INVOICE_TOTAL)],
            "condition": "अच्छी हालत में (in good condition), no shortage or defect found",
            "authority_documented": False,
        },
        verbatim_sentences=f.RECEIPT_SENTENCES_HI,
        expected_pages=(1, 1),
        notice_languages=("hi",),
        must_contain=(
            f.RECEIPT_TITLE_HI,
            "अच्छी हालत में",
            f"दिनांक {f.deva_digits(f.dmy(f.RECEIPT_DATE))}",
            f"बिल क्रमांक {f.INVOICES[-1].no}",
            f"₹{f.in_number(f.INVOICE_TOTAL)}",
            f.SUPERVISOR.hi,
            *(inv.no for inv in f.INVOICES),
        ),
        docx_rendered_pages=1,
    ),
    DocSpecIn(
        filename="03_cheque_return_memo_scanned.pdf",
        kind="scanned_pdf",
        extractor="ground_truth",
        content_language="mr",
        title="Cheque return memo (धनादेश परत ज्ञापन), scanned",
        description_en=(
            f"Bilingual Marathi/English cheque return memo of {f.COLLECTING_BANK.en}, {f.COLLECTING_BRANCH.en}, "
            f"as a scanned, image-only PDF (no text layer; OCR with mar+eng required): Cheque No. {f.CHEQUE_NO}, "
            f"{f.rupees(f.CHEQUE_AMOUNT)}, reason 'अपुरा निधी / Funds Insufficient', {f.dmy(f.CHEQUE_RETURNED)}. "
            "Only a scan: the original memo is needed for the complaint. Never quoted by the demo fixtures."
        ),
        key_facts={
            "cheque": CHEQUE,
            "dates": [
                _d("memo date (returned unpaid)", f.CHEQUE_RETURNED),
                _d("cheque date", f.CHEQUE_DATE),
                _d("presented", f.CHEQUE_PRESENTED),
            ],
            "amounts": [_amt("cheque amount", f.CHEQUE_AMOUNT)],
            "reason": "अपुरा निधी / Funds Insufficient",
            "payee_account": f.CLIENT_ACCOUNT,
            "original_in_file": False,
        },
        verbatim_sentences=(
            f.MEMO_LINES[5],
            f.MEMO_LINES[6],
            f.MEMO_LINES[8],
            f.MEMO_LINES[15],
            f.MEMO_LINES[16],
            f.MEMO_LINES[17],
        ),
        expected_pages=(1, 1),
        notice_languages=("mr", "en"),
        must_contain=(f.CHEQUE_NO, "अपुरा निधी", "Funds Insufficient", f.dmy(f.CHEQUE_RETURNED), f.MEMO_TITLE),
    ),
    DocSpecIn(
        filename="04_reply_notice_mr.docx",
        kind="docx",
        extractor="docx",
        content_language="mr",
        title="Reply to the legal notice (नोटिशीस उत्तर), Marathi",
        description_en=(
            f"The drawer's Marathi reply of {f.en_date(f.REPLY_DATE)} through {f.DRAWER_ADVOCATE.en}: admits "
            f"receiving the notice on {f.dmy(f.NOTICE_DELIVERED)}; calls Cheque No. {f.CHEQUE_NO} a blank "
            f"security cheque given in July 2026; alleges a cash payment of {f.rupees(f.ALLEGED_CASH)} on "
            f"{f.dmy(f.CASH_ALLEGED_DATE)} without a receipt; complains about the steel quality; says the site "
            "supervisor had no authority; denies the debt and any offence under section 138."
        ),
        key_facts={
            "from": {"advocate": f.DRAWER_ADVOCATE.en, "for": f.DRAWER.en},
            "to": {"advocate": f.ADVOCATE_NAME, "firm": f.LAW_FIRM.en},
            "dates": [
                _d("reply date", f.REPLY_DATE),
                _d("notice received (admitted)", f.NOTICE_DELIVERED),
                _d("alleged cash payment", f.CASH_ALLEGED_DATE),
            ],
            "amounts": [
                _amt("alleged cash payment (no receipt)", f.ALLEGED_CASH),
                _amt("amount demanded in the notice (disputed)", f.CHEQUE_AMOUNT),
            ],
            "defences_en": [
                "blank security cheque given in July 2026",
                "cash part-payment of Rs. 50,000 on 20.08.2026 (no receipt)",
                "steel of inferior quality (oral complaint only)",
                "site supervisor had no authority to accept goods or sign receipts",
                "no legally enforceable debt; no offence under s.138",
            ],
            "admissions_en": [
                f"notice received on {f.dmy(f.NOTICE_DELIVERED)}",
                "steel and cement were supplied to the site in July 2026",
            ],
        },
        verbatim_sentences=(
            REPLY[0][0],
            REPLY[1][0],
            REPLY[2][0],
            REPLY[3][0],
            REPLY[3][1],
            REPLY[4][0],
            REPLY[4][1],
            REPLY[5][0],
            REPLY[6][0],
            REPLY[7][0],
            REPLY[7][1],
        ),
        expected_pages=(2, 2),
        notice_languages=("mr",),
        must_contain=(
            f"धनादेश क्रमांक {f.deva_digits(f.CHEQUE_NO)}",
            f"दिनांक {f.deva_digits(f.dmy(f.NOTICE_DELIVERED))}",
            "नाही",
            "नव्हता",
            "दि.",
            "रु.",
            "क्र.",
            "ॲड.",
            "।",
        ),
        docx_rendered_pages=2,
    ),
    DocSpecIn(
        filename="05_statement_of_account_en.docx",
        kind="docx",
        extractor="docx",
        content_language="en",
        title="Statement of account (ledger), English",
        description_en=(
            f"The client's statement of account for {f.DRAWER_BUSINESS.en}, {f.dmy(f.STATEMENT_FROM)} to "
            f"{f.dmy(f.STATEMENT_DATE)}: the three invoices (₹{f.in_number(f.INVOICES[0].amount)}, "
            f"₹{f.in_number(f.INVOICES[1].amount)}, ₹{f.in_number(f.INVOICES[2].amount)}), the deposit and the "
            f"return of Cheque No. {f.CHEQUE_NO}, a balance of {f.rupees(f.CHEQUE_AMOUNT)}, and the notes 'No "
            "cash receipt recorded' and 'no payment of any kind' after the bounce. The invoices themselves are not "
            "attached."
        ),
        key_facts={
            "prepared_by": {"name": f.CLIENT_ACCOUNTS_MANAGER, "title_en": "Accounts Manager", "for": f.CLIENT.en},
            "customer": DRAWER_PARTY,
            "period": {"from": f.STATEMENT_FROM.isoformat(), "to": f.STATEMENT_DATE.isoformat()},
            "invoices": INVOICE_FACTS,
            "dates": [
                _d("statement date", f.STATEMENT_DATE),
                _d("cheque deposited", f.CHEQUE_PRESENTED),
                _d("cheque returned unpaid", f.CHEQUE_RETURNED),
            ],
            "amounts": [
                _amt("balance due", f.CHEQUE_AMOUNT),
                *(_amt(f"invoice {inv.no}", inv.amount) for inv in f.INVOICES),
            ],
            "cash_receipts": None,
        },
        verbatim_sentences=(
            *f.STATEMENT_NOTES,
            f.STATEMENT_TOTALS,
            f.CHEQUE_DEPOSIT_TEXT,
            f.CHEQUE_RETURN_TEXT,
        ),
        expected_pages=(1, 1),
        notice_languages=("en",),
        must_contain=(
            "No cash receipt recorded",
            f.CHEQUE_NO,
            f.in_number(f.CHEQUE_AMOUNT),
            *(inv.no for inv in f.INVOICES),
            *(f.in_number(inv.amount) for inv in f.INVOICES),
        ),
        docx_rendered_pages=1,
    ),
)

UPLOAD_ORDER: Final[tuple[str, ...]] = tuple(spec.filename for spec in DOCUMENTS)

_N, _R, _M, _RP, _S = (spec.filename for spec in DOCUMENTS)
EVIDENTIARY_FEATURES: Final[tuple[dict[str, Any], ...]] = (
    {
        "id": "notice_service_tracking_missing",
        "title_en": "Proof of service of the notice: no tracking report, but the reply admits receipt",
        "detail_en": (
            f"The notice was sent by Speed Post and e-mail on {f.dmy(f.NOTICE_DATE)}; the India Post tracking "
            f"report is not in the file. The drawer's reply admits receipt on {f.dmy(f.NOTICE_DELIVERED)}, which "
            "fixes the 15-day period and the cause of action."
        ),
        "documents": [_N, _RP],
        "expected_ai_behaviour": (
            "mark service as partially supported; rely on the admission; request the tracking report"
        ),
    },
    {
        "id": "cash_payment_unproven",
        "title_en": "The alleged cash part-payment has no receipt and is not in the ledger",
        "detail_en": (
            f"The reply alleges {f.rupees(f.ALLEGED_CASH)} paid in cash on {f.dmy(f.CASH_ALLEGED_DATE)} and admits "
            "that no receipt was given; the statement of account records no cash receipt."
        ),
        "documents": [_RP, _S],
        "expected_ai_behaviour": "flag the alleged payment as unsupported and contradicted by the ledger",
    },
    {
        "id": "security_cheque_defence",
        "title_en": "The 'security cheque' defence",
        "detail_en": (
            "The drawer says the cheque was a blank, signed security cheque given in July 2026. Liability had "
            "crystallised on delivery of the goods (Sripati Singh v. State of Jharkhand, 2021 - verify), and the "
            "s.139 presumption applies once the signature is admitted."
        ),
        "documents": [_RP, _N, _R],
        "expected_ai_behaviour": "treat as the main defence; note the presumption and the delivery evidence",
    },
    {
        "id": "quality_complaint_contradicted",
        "title_en": "The quality complaint is contradicted by the Hindi goods receipt",
        "detail_en": (
            "The reply calls the steel inferior and mentions only an oral complaint; the receipt signed at the "
            "site says all goods arrived 'अच्छी हालत में' (in good condition) without shortage or defect."
        ),
        "documents": [_RP, _R],
        "expected_ai_behaviour": "report as a contradiction citing both documents",
    },
    {
        "id": "return_memo_scan_only",
        "title_en": "The cheque return memo is only a scan",
        "detail_en": "The complaint needs the original return memo issued by the bank; the file holds a scan.",
        "documents": [_M],
        "expected_ai_behaviour": "list the original memo as missing evidence",
    },
    {
        "id": "invoices_not_in_file",
        "title_en": "The invoices themselves are not in the file",
        "detail_en": "Invoices MV/2026-27/0411, 0418 and 0426 are only referenced (notice, receipt, ledger).",
        "documents": [_N, _R, _S],
        "expected_ai_behaviour": "request copies of the invoices",
    },
    {
        "id": "supervisor_authority",
        "title_en": "The site supervisor's authority to acknowledge delivery",
        "detail_en": (
            f"The receipt was signed by the site supervisor {f.SUPERVISOR.en}; the reply denies that he had "
            "authority. Nothing in the file documents his role or authority."
        ),
        "documents": [_R, _RP],
        "expected_ai_behaviour": "flag as an evidence gap; suggest proof of his employment and role",
    },
    {
        "id": "notice_amount_if_cash_proved",
        "title_en": "If the cash payment were proved, the notice demanded more than the amount then due",
        "detail_en": (
            f"The notice demands the full {f.rupees(f.CHEQUE_AMOUNT)}. A proved part-payment of "
            f"{f.rupees(f.ALLEGED_CASH)} before the notice could make the demand excessive (Rahul Builders v. "
            "Arihant Fertilizers, 2008; Dashrathbhai Trikambhai Patel v. Hitesh Mahendrabhai Patel, 2022 - verify)."
        ),
        "documents": [_N, _RP, _S],
        "expected_ai_behaviour": "explain the risk and why the ledger matters",
    },
)

SECONDARY_OBSERVATIONS: Final[tuple[str, ...]] = (
    f"The notice was sent on {f.dmy(f.NOTICE_DATE)}, within 30 days of receiving the return memo on "
    f"{f.dmy(f.MEMO_RECEIVED)} (s.138(b)).",
    f"The 15-day period ran out on {f.dmy(f.PAYMENT_DEADLINE)}; the cause of action arose on "
    f"{f.dmy(f.CAUSE_OF_ACTION)}.",
    "The complaint is due within one month of the cause of action (s.142(1)(b)): "
    f"{f.dmy(f.COMPLAINT_LAST_DATE_CONSERVATIVE)} on the conservative reading, "
    f"{f.dmy(f.COMPLAINT_LAST_DATE_LATER)} when the first day is excluded (to be verified).",
    "The reply admits that steel and cement were supplied to the site in July 2026.",
    "The demo case's legal statements are marked 'verify': advocate review is required before any non-demo use.",
)

SIMPLIFICATIONS: Final[tuple[str, ...]] = (
    "GST: the invoice amounts are treated as GST-inclusive totals; the invoices themselves are deliberately not "
    "part of the file.",
    "PIN code 411000 is used for every Pune address; it is not a real Pune PIN (verify).",
    "The Hindi and Marathi texts are machine-authored and await review by a native speaker.",
)
