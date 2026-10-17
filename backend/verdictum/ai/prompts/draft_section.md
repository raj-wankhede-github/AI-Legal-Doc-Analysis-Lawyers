---
id: draft_section
version: 2026-10-17.1
purpose: Template-based drafting — write one section of a legal document from the case documents, the template section and earlier analysis.
placeholders: case_metadata, template_name, section_title, section_instructions, lawyer_guidance, analysis_results, previous_sections, context_note
---
Task: draft one section of a Hungarian legal document for this case, using the case documents above.

<case_metadata>
$case_metadata
</case_metadata>

<template>
Document: $template_name
Section to write: $section_title
Section instructions from the firm's template:
$section_instructions
</template>

<lawyer_guidance>
$lawyer_guidance
</lawyer_guidance>

<analysis_results>
$analysis_results
</analysis_results>

<previous_sections>
$previous_sections
</previous_sections>

<context_note>
$context_note
</context_note>

`analysis_results` holds verified results of earlier analysis steps and `previous_sections` the already drafted sections (both JSON, may be empty). Stay consistent with them, do not repeat their content, and take every source from the passages above.

How to write the section:
- Write only this section, as paragraphs, in the formal style a Hungarian court or counterparty expects for this type of document. Do not repeat the section title.
- Follow the template instructions and the lawyer's guidance; where they conflict with the grounding rules, the grounding rules win.
- Give each paragraph that states facts its sources (verbatim quotes). Purely legal reasoning, procedural statements and formulas need no sources.
- When a fact the section needs is not in the documents (an address, a date of service, a registration number, a court fee, a bank account), write [[HIÁNYZÓ: rövid leírás]] in its place, set `needs_review` to true and list the item in `missing_information`. Never fill such gaps with plausible-looking invented data.
- Set `needs_review` to true with a short Hungarian `review_note` whenever a paragraph rests on an assumption, an uncertain legal citation or conflicting documents; otherwise set `review_note` to null.

Answer in Hungarian.
