"""OCR for image-only PDF pages: Tesseract first, optional Claude vision fallback.

:class:`PageOcr` decides, page by page, how a page without a usable text layer is read:

1. **Tesseract** (``settings.ocr_engine == "tesseract"``). The page is rendered at 300 DPI in grayscale, and
   ``pytesseract.image_to_data`` gives the words with confidences. Text is rebuilt line by line (blank lines
   between Tesseract paragraphs). The page confidence is the mean word confidence.
2. If Tesseract is not installed (or its language data is missing), or OCR is switched off, the vision
   fallback is used when it is enabled and the provider is not the demo provider. Otherwise the page keeps its
   (near-empty) text layer and the document gets the ``ocr_unavailable`` warning.
3. A Tesseract confidence below 60 gives ``ocr_low_confidence``. If the vision fallback is enabled, vision is
   tried for that page and its text replaces the low-confidence result.

Rendering is bounded (:data:`MAX_RENDER_PIXELS`), so a PDF with absurd page dimensions cannot exhaust memory.
Tesseract runs as a subprocess with a timeout and without a shell (pytesseract passes an argument list). Its
language string is validated.
"""

from __future__ import annotations

import io
import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import pytesseract
from PIL import Image

from verdictum.config import Settings
from verdictum.services.ingestion import (
    WARNING_OCR_FAILED,
    WARNING_OCR_LOW_CONFIDENCE,
    WARNING_OCR_UNAVAILABLE,
)
from verdictum.services.ingestion.normalize import non_whitespace_length, normalize_text

logger = logging.getLogger("verdictum.ingestion.ocr")

OCR_DPI = 300
VISION_DPI_STEPS: tuple[int, ...] = (200, 150, 110, 80)
MAX_RENDER_PIXELS = 35_000_000
MAX_VISION_PNG_BYTES = 5 * 1024 * 1024 - 64 * 1024  # provider limit is 5 MiB; keep a margin
LOW_CONFIDENCE_THRESHOLD = 60.0
TESSERACT_TIMEOUT_S = 180
DEFAULT_LANGUAGES = "hun+eng"
_LANGUAGES_RE = re.compile(r"^[A-Za-z0-9_]{2,32}(?:\+[A-Za-z0-9_]{2,32}){0,7}$")

PageMethod = Literal["text", "ocr", "vision"]
RenderFn = Callable[[int], Image.Image | None]
VisionFn = Callable[[bytes], str | None]


class TesseractUnavailableError(Exception):
    """Tesseract (or its language data) is not installed."""


class OcrFailedError(Exception):
    """Tesseract ran but failed on this page (timeout, crash)."""


@dataclass(frozen=True)
class OcrResult:
    text: str  # normalised
    confidence: float | None  # mean word confidence 0..100, None when no words were recognised


@dataclass
class OcrOutcome:
    """How a page without a usable text layer ended up."""

    text: str
    method: PageMethod
    confidence: float | None
    warnings: list[str] = field(default_factory=list)


def ocr_languages(settings: Settings) -> str:
    """The configured Tesseract language string (``hun+eng``), validated before it reaches the subprocess."""
    value = (settings.ocr_languages or "").strip()
    if _LANGUAGES_RE.fullmatch(value):
        return value
    logger.warning("invalid VERDICTUM_OCR_LANGUAGES; using the default", extra={"default": DEFAULT_LANGUAGES})
    return DEFAULT_LANGUAGES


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
    """Per-document OCR state (remembers that Tesseract is missing so it is not spawned for every page)."""

    def __init__(self, settings: Settings, *, vision: VisionFn | None = None) -> None:
        self.tesseract_enabled = settings.ocr_engine == "tesseract"
        self.languages = ocr_languages(settings)
        self.vision = vision
        self._tesseract_missing = False

    @property
    def tesseract_missing(self) -> bool:
        return self._tesseract_missing

    def _try_vision(self, render: RenderFn) -> str | None:
        if self.vision is None:
            return None
        png = vision_png(render)
        if png is None:
            return None
        text = self.vision(png)
        return normalize_text(text) if text is not None else None

    def recognize(self, render: RenderFn, text_layer: str) -> OcrOutcome:
        """Read a page whose text layer is too thin. ``text_layer`` is its normalised text-layer text."""
        tesseract_failed = False
        if self.tesseract_enabled and not self._tesseract_missing:
            image = render(OCR_DPI)
            if image is not None:
                result: OcrResult | None = None
                try:
                    result = run_tesseract(image, languages=self.languages)
                except TesseractUnavailableError:
                    self._tesseract_missing = True
                    logger.warning("tesseract unavailable; OCR falls back")
                except OcrFailedError:
                    tesseract_failed = True
                    logger.warning("tesseract failed on a page")
                finally:
                    image.close()
                if result is not None:
                    return self._from_tesseract(result, render, text_layer)
        vision_text = self._try_vision(render)
        if vision_text is not None:
            return OcrOutcome(vision_text, "vision", None)
        warning = WARNING_OCR_FAILED if tesseract_failed else WARNING_OCR_UNAVAILABLE
        return OcrOutcome(text_layer, "text", None, [warning])

    def _from_tesseract(self, result: OcrResult, render: RenderFn, text_layer: str) -> OcrOutcome:
        warnings: list[str] = []
        if result.confidence is not None and result.confidence < LOW_CONFIDENCE_THRESHOLD:
            vision_text = self._try_vision(render)
            if vision_text:
                return OcrOutcome(vision_text, "vision", None)
            warnings.append(WARNING_OCR_LOW_CONFIDENCE)
        if non_whitespace_length(result.text) >= non_whitespace_length(text_layer):
            return OcrOutcome(result.text, "ocr", result.confidence, warnings)
        return OcrOutcome(text_layer, "text", None, warnings)


__all__ = [
    "LOW_CONFIDENCE_THRESHOLD",
    "MAX_RENDER_PIXELS",
    "OCR_DPI",
    "OcrFailedError",
    "OcrOutcome",
    "OcrResult",
    "PageOcr",
    "TesseractUnavailableError",
    "encode_png",
    "ocr_languages",
    "render_scale",
    "run_tesseract",
    "vision_png",
]
