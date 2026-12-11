"""OCR for image-only PDF pages: Tesseract first, optional Claude vision fallback.

:class:`PageOcr` decides, page by page, how a page without a usable text layer is read:

1. **Tesseract** (``settings.ocr_engine == "tesseract"``). The page is rendered at 300 DPI in grayscale, and
   ``pytesseract.image_to_data`` gives the words with confidences. Text is rebuilt line by line (blank lines
   between Tesseract paragraphs). The page confidence is the mean word confidence.
2. If Tesseract is not installed (or its language data is missing), or OCR is switched off, the vision
   fallback is used when it is enabled (the demo provider simulates it with a fixed demo text, FU-30).
   Otherwise the page keeps its (near-empty) text layer and the document gets the ``ocr_unavailable`` warning.
3. A Tesseract confidence below the language's threshold (60; 83 for Hindi and Marathi, calibrated) gives
   ``ocr_low_confidence``. If the vision fallback is enabled, vision is tried for that page and its text
   replaces the low-confidence result.
4. **Cross-check** (``VERDICTUM_OCR_CROSS_CHECK``, Marathi only): a page Tesseract read with the main model is
   read again with a second model (``mar_best``), and only the letter confusions named in
   :data:`verdictum.languages.OCR_CROSS_CHECKS` are corrected where the second reading has the right letter at
   the same place (:func:`cross_check_text`; Marathi: व that the main model read as ब). The page text, its
   lines and its confidence stay those of the main model. Without the second model the check is skipped.

Languages: ``VERDICTUM_OCR_LANGUAGES`` is the deployment allow-list (for example ``hun+eng+hin+mar``). Each
document is read with the models of its content language only (:func:`resolve_ocr_languages`: ``hu`` →
``hun+eng``, ``en`` → ``eng``, ``hi`` → ``hin+eng``, ``mr`` → ``mar+eng``), never with the whole list. When
the primary model of the language is not allowed, Tesseract is not used for the document (``languages=None``)
and pages without a text layer get ``ocr_language_unavailable`` unless vision reads them.

Rendering is bounded (:data:`MAX_RENDER_PIXELS`), so a PDF with absurd page dimensions cannot exhaust memory.
Tesseract runs as a subprocess with a timeout and without a shell (pytesseract passes an argument list). Its
language string is built from constants and validated again before use.
"""

from __future__ import annotations

import difflib
import enum
import io
import logging
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import pytesseract
from PIL import Image

from verdictum.config import Settings
from verdictum.languages import (
    OCR_CROSS_CHECKS,
    is_content_language,
    tesseract_cross_check_for,
    tesseract_languages_for,
)
from verdictum.services.ingestion import (
    WARNING_OCR_FAILED,
    WARNING_OCR_LANGUAGE_UNAVAILABLE,
    WARNING_OCR_LOW_CONFIDENCE,
    WARNING_OCR_UNAVAILABLE,
)
from verdictum.services.ingestion.normalize import non_whitespace_length, normalize_text

logger = logging.getLogger("verdictum.ingestion.ocr")

OCR_DPI = 300
VISION_DPI_STEPS: tuple[int, ...] = (200, 150, 110, 80)
MAX_RENDER_PIXELS = 35_000_000
MAX_VISION_PNG_BYTES = 5 * 1024 * 1024 - 64 * 1024  # provider limit is 5 MiB; keep a margin
LOW_CONFIDENCE_THRESHOLD = 60.0  # the PageOcr default; per language: languages.LOW_CONFIDENCE_THRESHOLDS
TESSERACT_TIMEOUT_S = 180
DEFAULT_LANGUAGES = "hun+eng"  # fallback for an invalid VERDICTUM_OCR_LANGUAGES
# A differing stretch of the two readings longer than this (characters) is not cross-checked: there the
# readings went apart (another line order, a lost line), and a letter of one is not in the same place in the
# other.
CROSS_CHECK_MAX_BLOCK = 120
_TOKEN_RE = re.compile(r"\S+")
_LANGUAGES_RE = re.compile(r"^[A-Za-z0-9_]{2,32}(?:\+[A-Za-z0-9_]{2,32}){0,7}$")

PageMethod = Literal["text", "ocr", "vision"]
RenderFn = Callable[[int], Image.Image | None]
VisionFn = Callable[[bytes], str | None]


class _Unset(enum.Enum):
    """Type of the "argument not given" marker (``languages=None`` has a meaning of its own)."""

    TOKEN = enum.auto()


class TesseractUnavailableError(Exception):
    """Tesseract (or its language data) is not installed."""


class OcrFailedError(Exception):
    """Tesseract ran but failed on this page (timeout, crash)."""


@dataclass(frozen=True)
class OcrResult:
    text: str  # normalised
    confidence: float | None  # mean word confidence 0..100, None when no words were recognised


@dataclass(frozen=True)
class CrossCheck:
    """The cross-check of a document's pages: the Tesseract ``-l`` value of the second reading and the
    (main model's letter, right letter) pairs it may correct (:func:`resolve_ocr_cross_check`)."""

    languages: str
    letters: tuple[tuple[str, str], ...]


@dataclass
class OcrOutcome:
    """How a page without a usable text layer ended up."""

    text: str
    method: PageMethod
    confidence: float | None
    warnings: list[str] = field(default_factory=list)


def ocr_languages(settings: Settings) -> str:
    """The deployment allow-list of Tesseract models (``VERDICTUM_OCR_LANGUAGES``, e.g. ``hun+eng+hin+mar``),
    validated before any part of it reaches the subprocess. An invalid value gives ``hun+eng``."""
    value = (settings.ocr_languages or "").strip()
    if _LANGUAGES_RE.fullmatch(value):
        return value
    logger.warning("invalid VERDICTUM_OCR_LANGUAGES; using the default", extra={"default": DEFAULT_LANGUAGES})
    return DEFAULT_LANGUAGES


def resolve_ocr_languages(settings: Settings, content_language: str) -> str | None:
    """The Tesseract ``-l`` value for a document of ``content_language`` within the allow-list.

    ``None`` when the language's primary model is not allowed (no Tesseract for such documents). Raises
    ``ValueError`` for an unknown content language.
    """
    return tesseract_languages_for(ocr_languages(settings), content_language)


def resolve_ocr_cross_check(settings: Settings, content_language: str) -> CrossCheck | None:
    """The cross-check for documents of ``content_language`` (``None``: none, or switched off).

    Only with Tesseract, ``VERDICTUM_OCR_CROSS_CHECK`` on and the language's primary model allowed; today
    only Marathi has one (``mar_best+eng``).
    """
    if settings.ocr_engine != "tesseract" or not settings.ocr_cross_check:
        return None
    languages = tesseract_cross_check_for(ocr_languages(settings), content_language)
    if languages is None or not is_content_language(content_language):
        return None
    return CrossCheck(languages=languages, letters=OCR_CROSS_CHECKS[content_language].letters)


def missing_language_packs(settings: Settings) -> list[str]:
    """Allowed Tesseract models that are not installed (``[]`` when OCR is off or Tesseract is absent).

    Logged at worker start. Tesseract does not fail without such a pack: it warns, reads the page with the
    remaining model (``eng``) and returns unusable low-confidence Latin text, which ingestion stores with
    ``ocr_low_confidence`` (or vision re-reads where enabled). The log line and the OCR self-test catch it.
    """
    if settings.ocr_engine != "tesseract":
        return []
    try:
        installed = set(pytesseract.get_languages(config=""))
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError, RuntimeError):
        return []
    wanted = ocr_languages(settings).split("+")
    if settings.ocr_cross_check:
        allowed = ocr_languages(settings)
        wanted += [
            check.model
            for language, check in OCR_CROSS_CHECKS.items()
            if tesseract_cross_check_for(allowed, language) is not None
        ]
    return [code for code in dict.fromkeys(wanted) if code not in installed]


def render_scale(
    width_pt: float, height_pt: float, dpi: int, *, max_pixels: int = MAX_RENDER_PIXELS
) -> float:
    """Scale factor for rendering at ``dpi``, reduced so the bitmap stays within ``max_pixels``."""
    scale = dpi / 72.0
    area = max(width_pt, 1.0) * max(height_pt, 1.0)
    if area * scale * scale > max_pixels:
        scale = math.sqrt(max_pixels / area)
    return scale


# --------------------------------------------------------------------------- Tesseract
def _rebuild_text(data: dict[str, list[Any]]) -> tuple[str, float | None]:
    """Turn ``image_to_data`` output into text (lines / blank line between paragraphs) + mean confidence."""
    texts = data.get("text", [])
    keys = ("block_num", "par_num", "line_num")
    paragraphs: list[list[list[str]]] = []
    current_paragraph: tuple[Any, Any] | None = None
    current_line: tuple[Any, Any, Any] | None = None
    confidences: list[float] = []
    for index, raw_word in enumerate(texts):
        word = str(raw_word or "").strip()
        if not word:
            continue
        try:
            block, paragraph, line = (data[key][index] for key in keys)
        except (KeyError, IndexError):
            block, paragraph, line = 0, 0, index
        try:
            confidence = float(data.get("conf", [])[index])
        except (IndexError, TypeError, ValueError):
            confidence = -1.0
        if confidence >= 0:
            confidences.append(min(confidence, 100.0))
        if (block, paragraph) != current_paragraph:
            paragraphs.append([])
            current_paragraph = (block, paragraph)
            current_line = None
        if (block, paragraph, line) != current_line:
            paragraphs[-1].append([])
            current_line = (block, paragraph, line)
        paragraphs[-1][-1].append(word)
    text = "\n\n".join("\n".join(" ".join(words) for words in lines) for lines in paragraphs)
    mean = round(sum(confidences) / len(confidences), 1) if confidences else None
    return text, mean


def run_tesseract(image: Image.Image, *, languages: str, timeout: int = TESSERACT_TIMEOUT_S) -> OcrResult:
    """OCR ``image`` with Tesseract. Raises :class:`TesseractUnavailableError` / :class:`OcrFailedError`."""
    try:
        data = pytesseract.image_to_data(
            image,
            lang=languages,
            config="--psm 3",
            output_type=pytesseract.Output.DICT,
            timeout=timeout,
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise TesseractUnavailableError("tesseract is not installed") from exc
    except pytesseract.TesseractError as exc:
        message = str(getattr(exc, "message", "") or exc).casefold()
        if "language" in message or "data file" in message or "traineddata" in message:
            raise TesseractUnavailableError("tesseract language data missing") from exc
        raise OcrFailedError("tesseract failed") from exc
    except RuntimeError as exc:  # pytesseract signals timeouts with RuntimeError
        raise OcrFailedError("tesseract timed out") from exc
    except OSError as exc:
        raise OcrFailedError("tesseract could not run") from exc
    text, confidence = _rebuild_text(data if isinstance(data, dict) else {})
    return OcrResult(text=normalize_text(text), confidence=confidence)


def cross_check_text(primary: str, second: str, letters: Sequence[tuple[str, str]]) -> tuple[str, int]:
    """Correct the letter confusions ``letters`` of ``primary`` where ``second`` has the right letter there.

    ``letters`` holds (main model's letter, right letter) pairs, e.g. ``("ब", "व")``. The two readings are
    aligned word by word, then character by character inside each stretch where they differ; a letter of
    ``primary`` is replaced only where both readings have a single differing letter in the same place and the
    pair is one of ``letters``. Everything else (other differences, line breaks, words only one reading has)
    stays as ``primary`` has it. Returns the text and the number of letters changed.
    """
    pairs = set(letters)
    wrong = {first for first, _ in pairs}
    if not pairs or not second or not any(letter in primary for letter in wrong):
        return primary, 0
    tokens = list(_TOKEN_RE.finditer(primary))
    other = second.split()
    chars = list(primary)
    changed = 0
    words = difflib.SequenceMatcher(None, [token.group(0) for token in tokens], other, autojunk=False)
    for tag, i1, i2, j1, j2 in words.get_opcodes():
        if tag != "replace":
            continue
        ours: list[str] = []
        where: list[int | None] = []
        for k in range(i1, i2):
            if k > i1:
                ours.append(" ")
                where.append(None)
            start = tokens[k].start()
            for offset, letter in enumerate(tokens[k].group(0)):
                ours.append(letter)
                where.append(start + offset)
        theirs = " ".join(other[j1:j2])
        if not any(letter in wrong for letter in ours) or max(len(ours), len(theirs)) > CROSS_CHECK_MAX_BLOCK:
            continue
        inner = difflib.SequenceMatcher(None, "".join(ours), theirs, autojunk=False)
        for tag2, a1, a2, b1, b2 in inner.get_opcodes():
            if tag2 != "replace" or a2 - a1 != 1 or b2 - b1 != 1:
                continue
            position = where[a1]
            if position is not None and (ours[a1], theirs[b1]) in pairs:
                chars[position] = theirs[b1]
                changed += 1
    return ("".join(chars), changed) if changed else (primary, 0)


# --------------------------------------------------------------------------- vision helpers
def encode_png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def vision_png(render: RenderFn) -> bytes | None:
    """A PNG of the page small enough for the vision API (tries decreasing resolutions)."""
    for dpi in VISION_DPI_STEPS:
        image = render(dpi)
        if image is None:
            return None
        try:
            png = encode_png(image)
        finally:
            image.close()
        if len(png) <= MAX_VISION_PNG_BYTES:
            return png
    return None


# --------------------------------------------------------------------------- decision logic
class PageOcr:
    """Per-document OCR state (remembers that Tesseract is missing so it is not spawned for every page).

    ``languages`` is the Tesseract string of the document's content language (:func:`resolve_ocr_languages`;
    ``None``: no model for it). Left out, it is the Hungarian value ``resolve_ocr_languages(settings, "hu")``
    (``hun+eng``), never the whole allow-list. ``threshold`` is the language's low-confidence threshold.
    ``cross_check`` is the language's cross-check (:func:`resolve_ocr_cross_check`; ``None``: none).
    """

    def __init__(
        self,
        settings: Settings,
        *,
        vision: VisionFn | None = None,
        languages: str | _Unset | None = _Unset.TOKEN,
        threshold: float = LOW_CONFIDENCE_THRESHOLD,
        cross_check: CrossCheck | None = None,
    ) -> None:
        if isinstance(languages, _Unset):
            languages = resolve_ocr_languages(settings, "hu")
        if languages is not None and not _LANGUAGES_RE.fullmatch(languages):
            raise ValueError("invalid Tesseract language string")
        if cross_check is not None and not _LANGUAGES_RE.fullmatch(cross_check.languages):
            raise ValueError("invalid Tesseract language string")
        self.tesseract_enabled = settings.ocr_engine == "tesseract"
        self.languages: str | None = languages
        self.threshold = threshold
        self.vision = vision
        self.cross_check = cross_check
        self._tesseract_missing = False
        self._cross_check_missing = False

    @property
    def tesseract_missing(self) -> bool:
        return self._tesseract_missing

    @property
    def tesseract_available(self) -> bool:
        """Tesseract may be run for this document (enabled, a model for its language, not found missing)."""
        return self.tesseract_enabled and self.languages is not None and not self._tesseract_missing

    def _try_vision(self, render: RenderFn) -> str | None:
        if self.vision is None:
            return None
        png = vision_png(render)
        if png is None:
            return None
        text = self.vision(png)
        return normalize_text(text) if text is not None else None

    def recognize(self, render: RenderFn, text_layer: str, *, allow_vision: bool = True) -> OcrOutcome:
        """Read a page whose text layer is too thin. ``text_layer`` is its normalised text-layer text.

        ``allow_vision=False`` runs Tesseract only: vision is never called, whatever the confidence or a
        Tesseract failure (pages that have a text layer never cause a paid call or send an image).
        """
        tesseract_failed = False
        if self.tesseract_available and self.languages is not None:
            image = render(OCR_DPI)
            if image is not None:
                result: OcrResult | None = None
                try:
                    result = run_tesseract(image, languages=self.languages)
                    result = self._cross_checked(result, image)
                except TesseractUnavailableError:
                    self._tesseract_missing = True
                    logger.warning("tesseract unavailable; OCR falls back")
                except OcrFailedError:
                    tesseract_failed = True
                    logger.warning("tesseract failed on a page")
                finally:
                    image.close()
                if result is not None:
                    return self._from_tesseract(result, render, text_layer, allow_vision=allow_vision)
        vision_text = self._try_vision(render) if allow_vision else None
        if vision_text is not None:
            return OcrOutcome(vision_text, "vision", None)
        if tesseract_failed:
            warning = WARNING_OCR_FAILED
        elif self.tesseract_enabled and self.languages is None:
            warning = WARNING_OCR_LANGUAGE_UNAVAILABLE
        else:
            warning = WARNING_OCR_UNAVAILABLE
        return OcrOutcome(text_layer, "text", None, [warning])

    def _cross_checked(self, result: OcrResult, image: Image.Image) -> OcrResult:
        """``result`` with the cross-check's letter corrections (unchanged when there is none or it fails)."""
        check = self.cross_check
        if check is None or self._cross_check_missing:
            return result
        if not any(first in result.text for first, _ in check.letters):
            return result
        try:
            second = run_tesseract(image, languages=check.languages)
        except TesseractUnavailableError:
            self._cross_check_missing = True
            logger.warning("ocr cross-check model unavailable; the cross-check is skipped")
            return result
        except OcrFailedError:
            logger.warning("ocr cross-check failed on a page; the main reading is kept")
            return result
        text, changed = cross_check_text(result.text, second.text, check.letters)
        if not changed:
            return result
        logger.info("ocr cross-check corrected letters", extra={"letters": changed})
        return OcrResult(text=text, confidence=result.confidence)

    def _from_tesseract(
        self, result: OcrResult, render: RenderFn, text_layer: str, *, allow_vision: bool
    ) -> OcrOutcome:
        warnings: list[str] = []
        if result.confidence is not None and result.confidence < self.threshold:
            vision_text = self._try_vision(render) if allow_vision else None
            if vision_text:
                return OcrOutcome(vision_text, "vision", None)
            warnings.append(WARNING_OCR_LOW_CONFIDENCE)
        if non_whitespace_length(result.text) >= non_whitespace_length(text_layer):
            return OcrOutcome(result.text, "ocr", result.confidence, warnings)
        return OcrOutcome(text_layer, "text", None, warnings)


__all__ = [
    "CROSS_CHECK_MAX_BLOCK",
    "DEFAULT_LANGUAGES",
    "LOW_CONFIDENCE_THRESHOLD",
    "MAX_RENDER_PIXELS",
    "OCR_DPI",
    "CrossCheck",
    "OcrFailedError",
    "OcrOutcome",
    "OcrResult",
    "PageOcr",
    "TesseractUnavailableError",
    "cross_check_text",
    "encode_png",
    "missing_language_packs",
    "ocr_languages",
    "render_scale",
    "resolve_ocr_cross_check",
    "resolve_ocr_languages",
    "run_tesseract",
    "vision_png",
]
