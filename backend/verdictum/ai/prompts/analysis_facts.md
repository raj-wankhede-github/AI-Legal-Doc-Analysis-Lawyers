---
id: analysis_facts
version: 2026-10-17.1
purpose: Guided analysis step 1 — extract and organise the facts of the case (tényállás) from the case documents.
placeholders: case_metadata, lawyer_guidance, context_note
---
Task: establish the factual picture (tényállás) of this case from the case documents above.

<case_metadata>
$case_metadata
</case_metadata>

<lawyer_guidance>
$lawyer_guidance
</lawyer_guidance>

<context_note>
$context_note
</context_note>

Follow the lawyer's guidance where given, within the grounding rules. The context note tells you if only part of the documents could be included; if so, say in `open_questions` that the analysis may be incomplete.

Fill the output fields as follows:
- `case_summary`: who is in dispute with whom, about what, and where the matter stands procedurally.
- `parties`: every person or organisation with a role, including identifying details found in the documents.
- `timeline`: dated events in chronological order. Undated but relevant events go last with `date_precision` "unknown".
- `amounts`: every amount that matters (price, invoices, payments, penalties, interest, claimed sums), written exactly as in the document.
- `claims`: what each party demands or asserts, attributed to that party. These are allegations, not established facts.
- `documents`: one entry for every document ref, with its type and a short summary.
- `open_questions`: what a lawyer would still need to know, and any contradictions between documents.

Give every party, event, amount and claim at least one source. If you include an item that no passage supports, leave its sources empty and say so in its text — never attach a source that does not prove it.

Answer in Hungarian.
