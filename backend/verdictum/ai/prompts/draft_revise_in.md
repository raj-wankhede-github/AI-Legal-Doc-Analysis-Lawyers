---
id: draft_revise_in
version: 2026-10-20.1
purpose: Iterative drafting (India profile) — revise one section of an existing draft according to the reviewing advocate's feedback, keeping untouched paragraphs and re-grounding every source.
placeholders: case_metadata, template_name, template_outline, section_title, section_instructions, current_section, feedback, context_note, output_language
---
Task: revise one section of an existing draft according to the reviewing advocate's feedback. The case documents above are your only source of facts.

<case_metadata>
$case_metadata
</case_metadata>

<template>
Document type: $template_name
Structure of the whole document (the arrow marks the section you revise now):
$template_outline

Section to revise: $section_title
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

`current_section` is the section as it stands (JSON): its paragraphs in order, each with its text, its review flag and the sources that were verified for it. A source's `ref` points to a passage above; a source whose `ref` is null quotes a passage that is not included in this request — keep that fact only if you find it in a passage above and cite that passage instead.
`feedback` is the advocate's instruction for the document. It may be written in English, Hindi or Marathi and may concern several sections: apply only what concerns this section, and if nothing does, return the section unchanged.

- Apply the feedback precisely and return the complete revised section, every paragraph included, in order. Leave paragraphs the feedback does not concern exactly as they are: the same text character for character and the same sources.
- The feedback takes precedence over the template's stylistic instructions, but never over the grounding rules. If the feedback asks for a statement the documents do not support, keep it out or mark it with [[MISSING: …]] (the keyword MISSING in English capital letters, the description in $output_language), set `needs_review` and explain in `review_note` what is missing; never attach a source that does not prove the statement.
- If the advocate supplies a fact in the feedback (for example a date, an address or an amount), you may use it: leave the sources for that fact empty, set `needs_review` and say in `review_note` that the fact was supplied by the advocate.
- Re-check every source you keep or add against the passages above; quotes must be verbatim. Never write refs, citation numbers or source quotes into the paragraph text itself.
- List in `missing_information` everything the revised section still lacks.

Write every free-text field in $output_language. Keep quotes in the original language and script of the passage; never translate a quote.
