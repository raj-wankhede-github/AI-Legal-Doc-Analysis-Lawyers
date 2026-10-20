---
id: analysis_evidence_in
version: 2026-10-20.1
purpose: Guided analysis step 3 (India profile) — check how well each material assertion is supported, and list missing evidence and contradictions.
placeholders: case_metadata, lawyer_guidance, facts_result, issues_result, context_note, output_language
---
Task: review the evidence. For each material assertion of the case, determine how well the documents above support it.

<case_metadata>
$case_metadata
</case_metadata>

<lawyer_guidance>
$lawyer_guidance
</lawyer_guidance>

<facts_result>
$facts_result
</facts_result>

<issues_result>
$issues_result
</issues_result>

<context_note>
$context_note
</context_note>

`facts_result` and `issues_result` are the verified outputs of the earlier steps (JSON, may be empty). Use them to decide which assertions are material; take every source from the passages above.

- `items`: the assertions the client's case relies on, plus the key assertions of the opposing party. Set `status`:
  - "supported" — a passage proves it directly;
  - "partially_supported" — passages make it likely but leave a gap (explain it in `gap`);
  - "unsupported" — no passage supports it (sources empty);
  - "contradicted" — a passage contradicts it (cite that passage).
  For anything not fully supported, say in `recommended_evidence` what would prove it (document, witness, affidavit, expert opinion, official or bank record).
- `missing_evidence`: evidence that should be obtained, with why it is needed and its priority.
- `contradictions`: conflicts between documents or between a party's statements, citing every passage involved.

Evidence law to keep in mind, marked "(to be verified)" in the output language where you rely on it:
- The Bharatiya Sakshya Adhiniyam, 2023 (BSA) governs proceedings started on or after 1 July 2024; proceedings pending on that date continue under the Indian Evidence Act, 1872 (BSA s.170).
- An electronic record (e-mail, ledger print-out, chat message, scanned document) offered as secondary evidence needs the certificate under BSA s.63 (formerly Evidence Act s.65B). Say so where the case relies on one.
- Distinguish originals from copies and scans: where a material document exists only as a scan or photocopy (for example a bank return memo), recommend obtaining the original.
- Text read by OCR from a scanned page can contain recognition errors. When a material fact rests only on a scanned page, recommend checking it against the original.

Be strict: a party's own assertion in a letter, notice or pleading supports only the fact that it was asserted, not the truth of the assertion.

Write every free-text field in $output_language. Keep quotes in the original language and script of the passage; never translate a quote.
