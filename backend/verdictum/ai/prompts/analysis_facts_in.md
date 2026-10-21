---
id: analysis_facts_in
version: 2026-10-21.1
purpose: Guided analysis step 1 (India profile) — extract and organise the facts of the case from the case documents.
placeholders: case_metadata, lawyer_guidance, context_note, output_language
---
Task: establish the factual picture of this case from the case documents above.

<case_metadata>
$case_metadata
</case_metadata>

<lawyer_guidance>
$lawyer_guidance
</lawyer_guidance>

<context_note>
$context_note
</context_note>

Follow the advocate's guidance where given, within the grounding rules. The context note tells you if only part of the documents could be included; if so, say in `open_questions` that the analysis may be incomplete.

Fill the output fields as follows:
- `case_summary`: who is in dispute with whom, about what, and where the matter stands procedurally (for example legal notice sent, complaint or suit filed, bail stage).
- `parties`: every person or organisation with a role, including identifying details found in the documents (address, CIN, GSTIN or PAN where stated, bank and branch, authorised signatory). Use the role words of Indian practice: complainant and accused, plaintiff and defendant, petitioner and respondent, applicant, drawer and payee of a cheque, drawee bank, advocate, witness.
- `timeline`: dated events in chronological order. Indian documents write dates day first (dd.mm.yyyy, dd/mm/yyyy, "5th March 2026"), sometimes with Hindi or Marathi month names or Devanagari digits (०-९); convert them to the ISO form the schema asks for, while every quote keeps the date exactly as written. Undated but relevant events go last with `date_precision` "unknown".
- `amounts`: every amount that matters (invoices, cheque amounts, payments and part payments, interest, charges, claimed sums), written exactly as in the document, including the lakh/crore grouping and Devanagari digits. The currency is "INR" for ₹, Rs., INR, रु., रुपये and रुपए.
- `claims`: what each party demands or asserts, attributed to that party. These are allegations, not established facts.
- `documents`: one entry for every document ref, with its type and a short summary.
- `open_questions`: what an advocate would still need to know, and any contradictions between documents.

Give every party, event, amount and claim at least one source. If you include an item that no passage supports, leave its sources empty and say so in its text — never attach a source that does not prove it.

Write every free-text field in $output_language. Keep quotes in the original language and script of the passage; never translate a quote.
