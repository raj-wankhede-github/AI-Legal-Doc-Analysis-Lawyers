"""Source strings and render parameters of the Devanagari OCR proof fixtures (``samples/ocr-smoke``).

User decision 7: clean fictional Hindi and Marathi scans plus one degraded Marathi page, with ground truth.

* The ground truth ``<name>.gt.txt`` is written from these NFC source strings, one line per rendered line in
  reading order. It never comes from PDFium or pypdf (critic A-S12, B-M1).
* Layout (critic B-S4): one column of left-aligned lines, each rendered on exactly one line (``nowrap``;
  ``build_in.py`` checks the line count of the text layer before rasterising). No tables, no right-aligned or
  centred text sharing a line, no headers or footers; the fictional notice is the last line.
* Content: matras, conjuncts (क्ष, त्र, द्ध, र्य), nukta letters, sentence ends (the danda on the Hindi page,
  the full stop on the Marathi pages), Devanagari and Latin digits, rupee amounts with lakh grouping, and one
  English line.
* ``manifest.json`` phase 1 (WP4): ``target_cer`` 0.05 for the clean pages and ``null`` for the degraded page,
  ``max_cer`` ``null`` everywhere and ``enforce_must_contain`` false. WP11 sets the phase-2 values after one
  measurement in the built image.

The Hindi and Marathi sentences are machine-authored (verify with a native speaker).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import case_facts_in as f


@dataclass(frozen=True)
class ScanParams:
    """``build_samples.simulate_scan`` keyword arguments."""

    dpi: int
    rotation_deg: float
    blur: float
    noise_seed: int
    noise_level: float
    jpeg_quality: int


@dataclass(frozen=True)
class SmokeFixture:
    stem: str
    content_language: str
    lines: tuple[str, ...]
    scan: ScanParams
    dpi_range: tuple[int, int]
    target_cer: float | None
    must_contain: tuple[str, ...]  # tokens after fold_search (Latin digits, no danda)

    @property
    def pdf(self) -> str:
        return f"{self.stem}.pdf"

    @property
    def ground_truth(self) -> str:
        return f"{self.stem}.gt.txt"

    def ground_truth_text(self) -> str:
        return "\n".join(self.lines) + "\n"


# 300 DPI, rotation 0.2 deg, blur 0.25, light noise (5.3).
CLEAN: Final[ScanParams] = ScanParams(
    dpi=300, rotation_deg=0.2, blur=0.25, noise_seed=20261001, noise_level=0.5, jpeg_quality=85
)
# 200 DPI, rotation 1.2 deg, blur 0.8, 2x noise, JPEG quality 55 (5.3).
DEGRADED: Final[ScanParams] = ScanParams(
    dpi=200, rotation_deg=1.2, blur=0.8, noise_seed=20261002, noise_level=2.0, jpeg_quality=55
)
BODY_FONT_PT: Final[float] = 15.0  # at least 13 pt (5.3)

HI_LINES: Final[tuple[str, ...]] = (
    "चेक अनादरण की शिकायत का सारांश",
    f"शिकायतकर्ता ने दिनांक {f.deva_digits(f.dmy(f.CHEQUE_PRESENTED))} को चेक बैंक में जमा किया।",
    f"चेक संख्या {f.CHEQUE_NO} की राशि ₹ {f.in_number(f.CHEQUE_AMOUNT)} थी।",
    "बैंक ने अपर्याप्त निधि के कारण चेक लौटा दिया।",
    "अभियुक्त ने पंद्रह दिनों के भीतर भुगतान नहीं किया।",
    "क्षतिपूर्ति और ब्याज के लिए अलग दावा किया जाएगा।",
    "नोटिस की प्रति स्पीड पोस्ट द्वारा भेजी गई थी।",
    "पत्र मिलने की बात अभियुक्त ने स्वयं मानी है।",
    "विवाद का निर्णय शुद्ध तथ्यों के आधार पर होगा।",
    f"कार्यवाही की अगली तारीख {f.deva_digits(f.dmy(f.COMPLAINT_LAST_DATE_CONSERVATIVE))} तय की गई।",
    "ज़मानत के लिए फ़ाइल किया गया आवेदन लंबित है।",
    f"कुल बकाया राशि ₹ {f.deva_digits(f.in_number(f.CHEQUE_AMOUNT))} है और ब्याज अलग है।",
    "The complainant relies on the bank return memo.",
    "धारा 138 के अंतर्गत यह मामला न्यायालय में दर्ज होगा।",
    f.FICTION_NOTICE["hi"],
)

MR_LINES: Final[tuple[str, ...]] = (
    "धनादेश परत आल्याबाबत तक्रारीचा सारांश",
    f"फिर्यादीने दि. {f.deva_digits(f.dmy(f.CHEQUE_PRESENTED))} रोजी धनादेश बँकेत जमा केला.",
    f"धनादेश क्रमांक {f.CHEQUE_NO} ची रक्कम ₹ {f.in_number(f.CHEQUE_AMOUNT)} होती.",
    "अपुरा निधी या कारणाने बँकेने धनादेश परत केला.",
    "आरोपीने पंधरा दिवसांत रक्कम दिली नाही.",
    "साक्षीदाराची साक्ष पुढील तारखेला घेतली जाईल.",
    "नोटिशीची प्रत स्पीड पोस्टने पाठवली होती.",
    "पत्र मिळाल्याचे आरोपीने स्वतः मान्य केले आहे.",
    "वाद शुद्ध तथ्यांच्या आधारे निकाली काढावा.",
    f"पुढील कार्यवाही {f.deva_digits(f.dmy(f.COMPLAINT_LAST_DATE_CONSERVATIVE))} रोजी होणार आहे.",
    "आरोपीची फ़ाइल न्यायालयात सादर केली आहे.",
    f"एकूण थकबाकी ₹ {f.deva_digits(f.in_number(f.CHEQUE_AMOUNT))} असून व्याज वेगळे आहे.",
    "The payee relies on the cheque return memo.",
    "कलम 138 अन्वये हा खटला दाखल करण्यात येत आहे.",
    f.FICTION_NOTICE["mr"],
)

FIXTURES: Final[tuple[SmokeFixture, ...]] = (
    SmokeFixture(
        stem="hi_clean",
        content_language="hi",
        lines=HI_LINES,
        scan=CLEAN,
        dpi_range=(280, 320),
        target_cer=0.05,
        must_contain=(f.CHEQUE_NO, "चेक", "बैंक", "न्यायालय", "शिकायत"),
    ),
    SmokeFixture(
        stem="mr_clean",
        content_language="mr",
        lines=MR_LINES,
        scan=CLEAN,
        dpi_range=(280, 320),
        target_cer=0.05,
        must_contain=(f.CHEQUE_NO, "धनादेश", "आरोपीने", "न्यायालयात", "रक्कम"),
    ),
    SmokeFixture(
        stem="mr_degraded",
        content_language="mr",
        lines=MR_LINES,
        scan=DEGRADED,
        dpi_range=(190, 210),
        target_cer=None,
        must_contain=(f.CHEQUE_NO, "धनादेश", "आरोपीने", "न्यायालयात", "रक्कम"),
    ),
)
