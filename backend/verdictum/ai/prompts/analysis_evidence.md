---
id: analysis_evidence
version: 2026-10-17.1
purpose: Guided analysis step 3 — check how well each material assertion is supported, and list missing evidence and contradictions.
placeholders: case_metadata, lawyer_guidance, facts_result, issues_result, context_note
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
  For anything not fully supported, say in `recommended_evidence` what would prove it (document, witness, expert opinion, official record).
- `missing_evidence`: evidence that should be obtained, with why it is needed and its priority.
- `contradictions`: conflicts between documents or between a party's statements, citing every passage involved.

Be strict: a party's own assertion in a letter or pleading supports only the fact that it was asserted, not the truth of the assertion.

Answer in Hungarian.
