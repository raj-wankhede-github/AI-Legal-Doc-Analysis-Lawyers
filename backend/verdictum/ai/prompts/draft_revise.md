---
id: draft_revise
version: 2026-10-17.1
purpose: Iterative drafting — revise one section of an existing draft according to the reviewing lawyer's feedback.
placeholders: case_metadata, template_name, section_title, section_instructions, current_section, feedback, context_note
---
Task: revise one section of a draft according to the reviewing lawyer's feedback, using the case documents above.

<case_metadata>
$case_metadata
</case_metadata>

<template>
Document: $template_name
Section: $section_title
Section instructions from the firm's template:
$section_instructions
</template>

<current_section>
$current_section
</current_section>

<feedback>
$feedback
</feedback>

<context_note>
$context_note
</context_note>

`current_section` is the section as it stands now (JSON: paragraphs with their text and sources).

- Apply the feedback precisely and return the complete revised section, every paragraph included. Leave paragraphs the feedback does not concern unchanged — same wording, same sources.
- The feedback takes precedence over the template's stylistic instructions, but not over the grounding rules. If the feedback asks for a statement the documents do not support, keep it out or mark it with [[HIÁNYZÓ: …]] and set `needs_review` with a `review_note` explaining what is missing; do not attach a source that does not prove it.
- If the lawyer supplies a fact in the feedback (for example a date or an address), you may use it: leave that paragraph's sources for this fact empty and note "az ügyvéd által megadott adat" in `review_note`.
- Re-check every source you keep or add against the passages above; quotes must be verbatim.
- List in `missing_information` everything the revised section still lacks.

Answer in Hungarian.
