---
id: analysis_issues_in
version: 2026-10-21.1
purpose: Guided analysis step 2 (India profile) — identify the legal issues, their legal basis under Indian law and the strength of the client's position.
placeholders: case_metadata, lawyer_guidance, facts_result, context_note, output_language
---
Task: identify the material legal issues of this case and assess the client's position on each.

<case_metadata>
$case_metadata
</case_metadata>

<lawyer_guidance>
$lawyer_guidance
</lawyer_guidance>

<facts_result>
$facts_result
</facts_result>

<context_note>
$context_note
</context_note>

`facts_result` is the verified output of the facts step (JSON, may be empty). Use it as orientation, but take every source from the passages above: quote the passages directly rather than copying quotes from `facts_result`.

For each issue:
- State the legal question precisely and why it matters for the client named in the case metadata.
- `legal_basis`: the applicable provisions (for example "NI Act s.138", "CPC Order XXXVII r.2", "BNSS s.480 (formerly CrPC s.437)"), only where you are confident they exist and apply; mark uncertain ones "(to be verified)" in the output language. Prefer an empty list to a guessed citation. Name a judgment only when you are confident it exists and holds what you attribute to it, and mark it "(to be verified)" as well.
- `position_strength`: your preliminary assessment from the documents; use "unclear" when the documents do not allow a view.
- `supporting_points` and `counter_arguments`: concrete arguments, each grounded in passages where it relies on facts. Take the opposing party's best arguments seriously.
- `evidence_needed`: what would strengthen the position or is still missing.

Order issues by importance. Cover procedural issues when the documents raise them: limitation (Limitation Act, 1963; for a cheque complaint the one-month period of NI Act s.142(1)(b)), territorial and pecuniary jurisdiction, pre-institution mediation under s.12A of the Commercial Courts Act, 2015, statutory notice requirements (for example the 30-day and 15-day periods in the provisos to NI Act s.138), and, in criminal matters, which code applies (IPC or BNS, CrPC or BNSS) under the transition rules. Where a deadline matters, state the rule and the dates it depends on rather than a computed date the documents do not fully determine.

`overall_assessment` is a short, clearly preliminary summary of the client's legal position.

Write every free-text field in $output_language. Keep quotes in the original language and script of the passage; never translate a quote.
