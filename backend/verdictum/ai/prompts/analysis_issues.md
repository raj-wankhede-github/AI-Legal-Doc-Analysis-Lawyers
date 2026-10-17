---
id: analysis_issues
version: 2026-10-17.1
purpose: Guided analysis step 2 — identify the legal issues, their legal basis and the strength of the client's position.
placeholders: case_metadata, lawyer_guidance, facts_result, context_note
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
- `legal_basis`: the applicable provisions (for example "Ptk. 6:238. §"), only where you are confident they exist and apply; mark uncertain ones "(ellenőrizendő)". Prefer an empty list to a guessed citation.
- `position_strength`: your preliminary assessment from the documents; use "unclear" when the documents do not allow a view.
- `supporting_points` and `counter_arguments`: concrete arguments, each grounded in passages where it relies on facts. Take the opposing party's best arguments seriously.
- `evidence_needed`: what would strengthen the position or is still missing.

Order issues by importance. Cover procedural issues (deadlines, jurisdiction, limitation — elévülés, pre-litigation requirements) when the documents raise them.

`overall_assessment` is a short, clearly preliminary summary of the client's legal position.

Answer in Hungarian.
