#!/usr/bin/env python3
"""End-to-end language smoke test of a running Verdictum stack over its HTTP API (standard library only).

It uploads the Indian sample documents (``samples/in``: English PDF, Hindi DOCX, scanned Marathi/English memo,
Marathi DOCX, English DOCX) into a new case of an India-profile firm and checks ingestion, real Tesseract OCR
of the Marathi scan, page labels, the ``language_mismatch`` warning and the change-language action, Devanagari
search and tenant isolation. With the credentials of a Hungarian-profile firm admin it also checks that a
Hungarian scan is still read as before and that the Hungarian firm cannot see the Indian documents.

Usage (the admins exist already, e.g. created with ``python -m verdictum.cli create-admin``)::

    python deploy/scripts/smoke_languages.py --base-url http://localhost:8080 \\
        --email admin@in-firm.example --hu-email admin@hu-firm.example

Passwords come from ``VERDICTUM_SMOKE_PASSWORD`` / ``VERDICTUM_SMOKE_HU_PASSWORD`` (or ``--password-stdin``:
the first line is the India admin's password, the second the Hungarian admin's); every option also has an
environment variable (see ``--help``). The script never prints passwords or cookies. It creates two cases
and seven documents and leaves them in place. Exit status: 0 when every check passed, 1 when one failed,
2 for a usage or connection error.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
CSRF_COOKIE = "vd_csrf"
CSRF_HEADER = "X-CSRF-Token"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEMO = "03_cheque_return_memo_scanned.pdf"
REPLY_MR = "04_reply_notice_mr.docx"
# The variant table of the app's fold_match: nukta removed, chandrabindu to anusvara, nukta letters to their
# base letters; ZWJ and ZWNJ removed as normalisation does.
MATCH_VARIANTS = str.maketrans(
    {
        "\u093c": None,
        "\u0901": "\u0902",
        "\u0929": "\u0928",
        "\u0931": "\u0930",
        "\u0934": "\u0933",
        "\u200c": None,
        "\u200d": None,
    }
)


class SmokeError(Exception):
    """A request failed in a way that makes the remaining checks meaningless."""


# --------------------------------------------------------------------------- text helpers
def fold(text: str) -> str:
    """The app's ``fold_match`` (digits of any script to ASCII, nukta and chandrabindu folded, ZWJ/ZWNJ
    removed) after NFC, with whitespace runs collapsed to one space."""
    text = unicodedata.normalize("NFC", text)
    text = "".join(str(unicodedata.decimal(ch)) if unicodedata.category(ch) == "Nd" else ch for ch in text)
    return re.sub(r"\s+", " ", text.translate(MATCH_VARIANTS)).strip()


def levenshtein(a: str, b: str) -> int:
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def cer(ocr: str, truth: str) -> float:
    """Character error rate of ``ocr`` against ``truth`` (both folded), as the OCR self-test computes it."""
    a, b = fold(ocr), fold(truth)
    return levenshtein(a, b) / max(1, len(b))


def closest(haystack: str, needle: str) -> int:
    """Smallest edit distance between ``needle`` and any window of ``haystack`` of the same length."""
    haystack, needle = fold(haystack), fold(needle)
    if needle in haystack:
        return 0
    width = len(needle)
    best = width
    for start in range(max(1, len(haystack) - width + 1)):
        best = min(best, levenshtein(haystack[start : start + width], needle))
        if best == 0:
            break
    return best


def has_close(haystack: str, needle: str, tolerance: float = 0.2) -> bool:
    return closest(haystack, needle) <= int(len(fold(needle)) * tolerance)


# --------------------------------------------------------------------------- HTTP client
@dataclass
class Response:
    status: int
    body: Any


class Client:
    """A browser-like API client: session cookies plus the double-submit CSRF header and Origin."""

    def __init__(self, base_url: str, timeout: float = 60.0) -> None:
        self.base_url = base_url.rstrip("/")
        parts = urllib.parse.urlsplit(self.base_url)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise SmokeError(f"the base URL must be an http(s) URL, got {base_url!r}")
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def _csrf(self) -> str | None:
        return next((c.value for c in self.jar if c.name == CSRF_COOKIE), None)

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        data: bytes | None = None,
        content_type: str = "",
    ) -> Response:
        headers = {"Accept": "application/json"}
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            content_type = "application/json"
        if content_type:
            headers["Content-Type"] = content_type
        if method in {"POST", "PUT", "PATCH", "DELETE"}:
            headers["Origin"] = self.origin
            token = self._csrf()
            if token:
                headers[CSRF_HEADER] = token
        url = self.base_url + path  # an http(s) URL: the scheme is checked in __init__
        req = urllib.request.Request(url, data=data, method=method, headers=headers)  # noqa: S310
        try:
            with self.opener.open(req, timeout=self.timeout) as resp:
                status, raw = resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        except urllib.error.URLError as exc:
            raise SmokeError(f"{method} {path}: {exc.reason}") from exc
        try:
            body: Any = json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            body = raw[:200]
        return Response(status, body)

    def get(self, path: str) -> Response:
        return self.request("GET", path)

    def ok(self, method: str, path: str, expected: int = 200, **kwargs: Any) -> Any:
        response = self.request(method, path, **kwargs)
        if response.status != expected:
            raise SmokeError(
                f"{method} {path}: HTTP {response.status} (expected {expected}): {response.body}"
            )
        return response.body

    def login(self, email: str, password: str) -> dict[str, Any]:
        body = self.ok("POST", "/api/auth/login", json_body={"email": email, "password": password})
        if body.get("mfa_required"):
            raise SmokeError(f"{email}: the account needs MFA; use an admin without MFA for the smoke test")
        user: dict[str, Any] = body["user"]
        return user

    def upload(self, case_id: str, path: Path, language: str | None) -> dict[str, Any]:
        boundary = uuid.uuid4().hex
        mime = DOCX_MIME if path.suffix == ".docx" else "application/pdf"
        parts = []
        if language is not None:
            value = f'--{boundary}\r\nContent-Disposition: form-data; name="language"\r\n\r\n{language}\r\n'
            parts.append(value.encode())
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n".encode()
            + path.read_bytes()
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode())
        body: dict[str, Any] = self.ok(
            "POST",
            f"/api/cases/{case_id}/documents",
            expected=201,
            data=b"".join(parts),
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        return body


# --------------------------------------------------------------------------- report
@dataclass
class Report:
    rows: list[tuple[str, str, str]] = field(default_factory=list)

    def check(self, name: str, passed: bool, detail: str = "") -> bool:
        self.rows.append(("PASS" if passed else "FAIL", name, detail))
        return passed

    def skip(self, name: str, detail: str) -> None:
        self.rows.append(("SKIP", name, detail))

    def info(self, name: str, detail: str) -> None:
        self.rows.append(("INFO", name, detail))

    @property
    def failed(self) -> int:
        return sum(1 for status, _, _ in self.rows if status == "FAIL")

    def print(self) -> None:
        width = max((len(name) for _, name, _ in self.rows), default=10)
        print(f"\n{'RESULT':<6}  {'CHECK':<{width}}  DETAIL")
        print(f"{'-' * 6}  {'-' * width}  {'-' * 40}")
        for status, name, detail in self.rows:
            print(f"{status:<6}  {name:<{width}}  {detail}")
        passed = sum(1 for status, _, _ in self.rows if status == "PASS")
        skipped = sum(1 for status, _, _ in self.rows if status == "SKIP")
        print(f"\n{passed} passed, {self.failed} failed, {skipped} skipped")


# --------------------------------------------------------------------------- scenario helpers
def pick_key(items: list[dict[str, Any]], preferred: str) -> str:
    keys = [item["key"] for item in items]
    if not keys:
        raise SmokeError("the firm has no taxonomy (create the admin with --install-defaults)")
    return preferred if preferred in keys else keys[0]


def create_case(client: Client, title: str, language: str, case_type: str, stage: str) -> dict[str, Any]:
    taxonomy = client.ok("GET", "/api/taxonomy")
    body = {
        "title": title,
        "case_type": pick_key(taxonomy["case_types"], case_type),
        "procedural_stage": pick_key(taxonomy["procedural_stages"], stage),
        "content_language": language,
    }
    case: dict[str, Any] = client.ok("POST", "/api/cases", expected=201, json_body=body)
    return case


def wait_ready(client: Client, document_ids: list[str], timeout_s: float) -> dict[str, dict[str, Any]]:
    """Poll until every document is ready or failed; returns the document details by id."""
    deadline = time.monotonic() + timeout_s
    pending = set(document_ids)
    details: dict[str, dict[str, Any]] = {}
    while True:
        for document_id in sorted(pending):
            detail = client.ok("GET", f"/api/documents/{document_id}")
            if detail["status"] in {"ready", "failed"}:
                details[document_id] = detail
                pending.discard(document_id)
        if not pending:
            return details
        if time.monotonic() > deadline:
            raise SmokeError(f"documents not processed within {timeout_s:.0f}s: {sorted(pending)}")
        time.sleep(2)


def page_text(client: Client, document_id: str, page_no: int) -> str:
    text: str = client.ok("GET", f"/api/documents/{document_id}/pages/{page_no}")["text"]
    return text


def search(client: Client, case_id: str, query: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.ok(
        "GET", f"/api/cases/{case_id}/search?{urllib.parse.urlencode({'q': query, 'limit': 50})}"
    )["items"]
    return items


def filenames(hits: list[dict[str, Any]]) -> list[str]:
    return sorted({hit["filename"] for hit in hits})


# --------------------------------------------------------------------------- scenarios
def india_scenario(client: Client, report: Report, args: argparse.Namespace, password: str) -> dict[str, Any]:
    samples = Path(args.samples_dir) / "in"
    manifest = json.loads((samples / "manifest.json").read_text(encoding="utf-8"))
    user = client.login(args.email, password)
    firm = user.get("firm", {})
    report.check(
        "IN admin logs in (legal profile in)", firm.get("legal_profile") == "in", f"firm {firm.get('name')}"
    )
    case = create_case(
        client,
        f"Language smoke {time.strftime('%Y-%m-%d %H:%M:%S')}",
        "en",
        manifest["case"]["suggested_case_type"],
        manifest["case"]["suggested_procedural_stage"],
    )
    report.check("case created with content language en", case.get("content_language") == "en", case["id"])

    uploads: dict[str, dict[str, Any]] = {}
    for spec in manifest["documents"]:
        body = client.upload(case["id"], samples / spec["filename"], spec["content_language"])
        uploads[spec["filename"]] = body
        report.check(
            f"upload {spec['filename']} as {spec['content_language']}",
            body.get("content_language") == spec["content_language"],
            f"HTTP 201, content_language {body.get('content_language')}",
        )
    details = wait_ready(client, [b["id"] for b in uploads.values()], args.timeout)
    by_name = {details[b["id"]]["filename"]: details[b["id"]] for b in uploads.values()}
    for spec in manifest["documents"]:
        doc = by_name[spec["filename"]]
        report.check(
            f"{spec['filename']} ready",
            doc["status"] == "ready",
            f"status {doc['status']}, pages {doc['page_count']}, warnings {doc['warnings']}, "
            f"detected {doc['detected_language']}",
        )
        report.check(
            f"{spec['filename']}: no language_mismatch",
            "language_mismatch" not in doc["warnings"],
            f"chosen {doc['content_language']}, detected {doc['detected_language']}",
        )

    # Page labels: "Page N" for the English PDF, "पृष्ठ N" for the Marathi scan, "¶ a–b" for DOCX blocks.
    for spec in manifest["documents"]:
        doc = by_name[spec["filename"]]
        labels = [page["label"] for page in doc["pages"]]
        if spec["kind"] == "docx":
            expected_ok = bool(labels) and all(label.startswith("¶ ") for label in labels)
            expected = "¶ a–b"
        else:
            word = "Page" if spec["content_language"] == "en" else "पृष्ठ"
            expected_ok = labels == [f"{word} {n}" for n in range(1, len(labels) + 1)] and bool(labels)
            expected = f"{word} N"
        report.check(f"{spec['filename']}: page labels {expected}", expected_ok, ", ".join(labels[:3]))

    # The Marathi scan: Tesseract (no text layer), Devanagari and English read, CER against the ground truth.
    memo = by_name[MEMO]
    methods = {page["method"] for page in memo["pages"]}
    confidence = [page["ocr_confidence"] for page in memo["pages"]]
    report.check(
        f"{MEMO}: OCR'd by Tesseract",
        memo["ocr_used"] and methods == {"ocr"},
        f"ocr_used {memo['ocr_used']}, methods {sorted(methods)}, confidence {confidence}",
    )
    memo_text = page_text(client, memo["id"], 1)
    deva = sum(1 for ch in memo_text if "\u0900" <= ch <= "\u097f")
    latin = sum(1 for ch in memo_text if ch.isascii() and ch.isalpha())
    report.check(
        f"{MEMO}: Devanagari and Latin recognised (mar+eng)",
        deva > 100 and latin > 100,
        f"{deva} Devanagari, {latin} Latin letters",
    )
    for needle in (
        "004512",
        "अपुरा निधी",
        "धनादेश परत ज्ञापन",
        "Funds Insufficient",
        "Cheque Return Memo",
        "4,50,000",
    ):
        distance = closest(memo_text, needle)
        report.check(
            f"{MEMO}: text contains {needle!r}",
            distance <= int(len(fold(needle)) * 0.2),
            "exact" if distance == 0 else f"closest match at edit distance {distance}",
        )
    truth_path = Path(args.samples_dir) / manifest["documents"][2]["ocr_ground_truth"]
    memo_cer = cer(memo_text, truth_path.read_text(encoding="utf-8"))
    report.check(
        f"{MEMO}: CER against the ground truth <= {args.max_cer:.2f}",
        memo_cer <= args.max_cer,
        f"CER {memo_cer:.4f} (folded, whitespace collapsed)",
    )

    # A Marathi DOCX uploaded as English is flagged; the change-language action re-ingests it as Marathi.
    wrong = client.upload(case["id"], samples / REPLY_MR, "en")
    wrong_doc = wait_ready(client, [wrong["id"]], args.timeout)[wrong["id"]]
    report.check(
        f"{REPLY_MR} uploaded as en: language_mismatch",
        "language_mismatch" in wrong_doc["warnings"],
        f"warnings {wrong_doc['warnings']}, detected {wrong_doc['detected_language']}",
    )
    patched = client.request("PATCH", f"/api/documents/{wrong['id']}", json_body={"content_language": "mr"})
    report.check("PATCH content_language mr accepted", patched.status == 200, f"HTTP {patched.status}")
    again = client.request("PATCH", f"/api/documents/{wrong['id']}", json_body={"content_language": "mr"})
    report.check("second PATCH while processing", again.status in {200, 409}, f"HTTP {again.status}")
    fixed = wait_ready(client, [wrong["id"]], args.timeout)[wrong["id"]]
    report.check(
        "re-ingested as mr without language_mismatch",
        fixed["status"] == "ready"
        and fixed["content_language"] == "mr"
        and "language_mismatch" not in fixed["warnings"],
        f"status {fixed['status']}, language {fixed['content_language']}, warnings {fixed['warnings']}",
    )

    # Search per language.
    marathi = {MEMO, REPLY_MR}
    hits = search(client, case["id"], "धनादेश")
    report.check(
        "search 'धनादेश' finds the Marathi documents",
        marathi <= set(filenames(hits))
        and all(h["language"] == "mr" for h in hits if h["filename"] in marathi),
        ", ".join(filenames(hits)),
    )
    hits = search(client, case["id"], "००४५१२")
    report.check(
        "search '००४५१२' finds the Latin-digit 004512 (memo, English notice)",
        {MEMO, "01_legal_notice_s138_en.pdf"} <= set(filenames(hits)),
        ", ".join(filenames(hits)),
    )
    hits = search(client, case["id"], "004512")
    report.check(
        "search '004512' finds the Devanagari-digit ००४५१२ (Marathi reply)",
        REPLY_MR in filenames(hits),
        ", ".join(filenames(hits)),
    )
    hits = search(client, case["id"], "dishonour")
    english = {"01_legal_notice_s138_en.pdf", "05_statement_of_account_en.docx"}
    report.check(
        "search 'dishonour' finds English documents",
        bool(english & set(filenames(hits))) and any(h["language"] == "en" for h in hits),
        ", ".join(filenames(hits)),
    )
    hits = search(client, case["id"], "प्राप्ति")
    report.check(
        "search 'प्राप्ति' finds the Hindi receipt",
        "02_delivery_receipt_hi.docx" in filenames(hits),
        ", ".join(filenames(hits)),
    )
    chunk_id = hits[0]["chunk_id"] if hits else None
    return {"case_id": case["id"], "document_id": memo["id"], "chunk_id": chunk_id}


def hungarian_scenario(
    client: Client, report: Report, args: argparse.Namespace, password: str, india: dict[str, Any] | None
) -> None:
    user = client.login(args.hu_email, password)
    firm = user.get("firm", {})
    report.check(
        "HU admin logs in (legal profile hu)", firm.get("legal_profile") == "hu", f"firm {firm.get('name')}"
    )
    if india is not None:
        for name, path in (
            ("case", f"/api/cases/{india['case_id']}"),
            ("document", f"/api/documents/{india['document_id']}"),
            (
                "search",
                f"/api/cases/{india['case_id']}/search?q=%E0%A4%A7%E0%A4%A8%E0%A4%BE%E0%A4%A6%E0%A5%87%E0%A4%B6",
            ),
            ("chunk", f"/api/chunks/{india['chunk_id']}" if india["chunk_id"] else ""),
        ):
            if not path:
                report.skip(f"tenant isolation: IN {name}", "no chunk id from the India search")
                continue
            status = client.get(path).status
            report.check(
                f"tenant isolation: IN {name} is 404 for the HU firm", status == 404, f"HTTP {status}"
            )
        listing = client.ok("GET", "/api/cases?limit=100")
        ids = {item["id"] for item in listing.get("items", [])}
        report.check(
            "tenant isolation: IN case not in the HU case list",
            india["case_id"] not in ids,
            f"{len(ids)} cases listed",
        )
    case = create_case(
        client, f"Nyelvi füstteszt {time.strftime('%Y-%m-%d %H:%M:%S')}", "hu", "polgari", "peren_kivuli"
    )
    report.check("HU case created with content language hu", case.get("content_language") == "hu", case["id"])
    hu_manifest = json.loads((Path(args.samples_dir) / "manifest.json").read_text(encoding="utf-8"))
    scan = next(d for d in hu_manifest["documents"] if d.get("kind") == "scanned_pdf")
    body = client.upload(case["id"], Path(args.samples_dir) / scan["filename"], None)
    report.check(
        f"HU upload {scan['filename']} defaults to hu",
        body.get("content_language") == "hu",
        f"content_language {body.get('content_language')}",
    )
    doc = wait_ready(client, [body["id"]], args.timeout)[body["id"]]
    labels = [page["label"] for page in doc["pages"]]
    report.check(
        f"HU {scan['filename']} ready, OCR'd, no new warning",
        doc["status"] == "ready" and doc["ocr_used"] and "language_mismatch" not in doc["warnings"],
        f"status {doc['status']}, ocr_used {doc['ocr_used']}, warnings {doc['warnings']}, "
        f"detected {doc['detected_language']}",
    )
    report.check(
        f"HU {scan['filename']}: labels 'N. oldal'",
        bool(labels) and labels == [f"{n}. oldal" for n in range(1, len(labels) + 1)],
        ", ".join(labels),
    )
    text = page_text(client, body["id"], 1)
    deva = sum(1 for ch in text if "\u0900" <= ch <= "\u097f")
    accents = sum(1 for ch in text if ch in "áéíóöőúüűÁÉÍÓÖŐÚÜŰ")
    report.check(
        "HU scan read with the Hungarian models (accents, no Devanagari)",
        accents > 20 and deva == 0,
        f"{accents} accented letters, {deva} Devanagari",
    )
    # The invoice is a table, so its ground truth is not in Tesseract's reading order: the CER is shown for
    # information only. Of the manifest's verbatim sentences, those inside a table row are read across the
    # cells, so at least 80% (not all) must be found. The confidence of this scan was 89.6 before the Indian
    # languages (docs/requirements-traceability.md, FR-07).
    truth = Path(args.samples_dir) / "source" / "ocr_ground_truth" / f"{Path(scan['filename']).stem}.txt"
    confidence = [page["ocr_confidence"] for page in doc["pages"]]
    detail = f"OCR confidence {confidence}"
    if truth.is_file():
        detail += f", CER {cer(text, truth.read_text(encoding='utf-8')):.4f} (reading order differs)"
    report.info("HU scan OCR quality", detail)
    sentences = scan.get("verbatim_sentences", [])
    missing = [needle for needle in sentences if not has_close(text, needle)]
    found = len(sentences) - len(missing)
    report.check(
        "HU scan contains >= 80% of the manifest's verbatim sentences",
        bool(sentences) and found >= 0.8 * len(sentences),
        f"{found}/{len(sentences)} found"
        + (f"; read across table cells: {[m[:40] for m in missing]}" if missing else ""),
    )


# --------------------------------------------------------------------------- main
def parse_args(argv: list[str] | None) -> argparse.Namespace:
    env = os.environ.get
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--base-url",
        default=env("VERDICTUM_SMOKE_BASE_URL", "http://localhost:8080"),
        help="stack URL (VERDICTUM_SMOKE_BASE_URL)",
    )
    parser.add_argument(
        "--email",
        default=env("VERDICTUM_SMOKE_EMAIL"),
        help="India-profile firm admin (VERDICTUM_SMOKE_EMAIL)",
    )
    parser.add_argument(
        "--hu-email",
        default=env("VERDICTUM_SMOKE_HU_EMAIL"),
        help="Hungarian-profile firm admin (VERDICTUM_SMOKE_HU_EMAIL); omitted: HU checks skipped",
    )
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the passwords from stdin (line 1: India admin, line 2: Hungarian admin)",
    )
    parser.add_argument(
        "--samples-dir",
        default=env("VERDICTUM_SMOKE_SAMPLES_DIR", str(REPO / "samples")),
        help="the repository's samples/ folder (VERDICTUM_SMOKE_SAMPLES_DIR)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=float(env("VERDICTUM_SMOKE_TIMEOUT", "300")),
        help="seconds to wait for ingestion (VERDICTUM_SMOKE_TIMEOUT)",
    )
    parser.add_argument(
        "--max-cer",
        type=float,
        default=float(env("VERDICTUM_SMOKE_MAX_CER", "0.10")),
        help="largest accepted OCR character error rate of the scans (VERDICTUM_SMOKE_MAX_CER)",
    )
    args = parser.parse_args(argv)
    if not args.email:
        parser.error("--email (or VERDICTUM_SMOKE_EMAIL) is required")
    return args


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    if args.password_stdin:
        lines = sys.stdin.read().splitlines()
        password, hu_password = [*lines, "", ""][:2]
    else:
        password = os.environ.get("VERDICTUM_SMOKE_PASSWORD", "")
        hu_password = os.environ.get("VERDICTUM_SMOKE_HU_PASSWORD", "")
    if not password or (args.hu_email and not hu_password):
        print(
            "missing password (VERDICTUM_SMOKE_PASSWORD / VERDICTUM_SMOKE_HU_PASSWORD or --password-stdin)",
            file=sys.stderr,
        )
        return 2
    report = Report()
    india: dict[str, Any] | None = None
    try:
        health = Client(args.base_url).get("/api/ready")
        if health.status != 200:
            raise SmokeError(f"/api/ready: HTTP {health.status}")
        india = india_scenario(Client(args.base_url), report, args, password)
        if args.hu_email:
            hungarian_scenario(Client(args.base_url), report, args, hu_password, india)
        else:
            report.skip("Hungarian firm checks", "no --hu-email given")
    except SmokeError as exc:
        report.check("scenario completed", False, str(exc))
        report.print()
        return 2 if not report.rows[:-1] else 1
    report.print()
    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
