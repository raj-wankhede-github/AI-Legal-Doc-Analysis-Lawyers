---
id: draft_section
version: 2026-10-17.2
purpose: Template-based drafting — write one AI section of a legal document from the case documents, the firm's template section, the lawyer's guidance and earlier verified analysis.
placeholders: case_metadata, template_name, template_objective, template_outline, section_title, section_instructions, lawyer_guidance, analysis_results, previous_sections, context_note
---
Task: draft one section of a Hungarian legal document for this case. The case documents above are your only source of facts.

<case_metadata>
$case_metadata
</case_metadata>

<template>
Document type: $template_name
Purpose of the document: $template_objective
Structure of the whole document (fixed sections are inserted verbatim from the firm's template; the arrow marks the section you write now):
$template_outline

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

How to use this material:
- `lawyer_guidance` is the reviewing lawyer's instruction for this whole draft; follow it within the grounding rules.
- `analysis_results` holds verified results of earlier analysis steps and `previous_sections` the sections already written for this draft (both JSON, possibly empty). Use them for consistency — the same names, defined terms (e.g. "Ügyfelem", "a Társaság"), amounts and dates — but take every source from the passages above, and do not repeat what another section of the outline covers.
- The context note tells you whether some passages had to be left out; if so, do not conclude that something is absent from the case merely because you cannot see it — use a [[HIÁNYZÓ: …]] placeholder instead.

How to write the section:
- Write only this section, as paragraphs in the formal register a Hungarian court, authority or counterparty expects for this document type. Do not repeat the section title, and do not write headers, salutations, signature blocks or attachment lists that belong to other sections of the outline.
- One paragraph per thought. Where a paragraph needs several short lines (an address block, a numbered list), separate the lines with a line break inside the paragraph text.
- Every paragraph that states facts lists in `sources` the passages proving them, each with a verbatim quote. Never write refs, citation numbers or source quotes into the paragraph text itself — they belong only in `sources`. Purely legal reasoning, procedural statements and standard formulas need no sources.
- When a fact the section needs is not in the documents (an address, a date of service, a registration number, the competent court, a court fee, a bank account), write [[HIÁNYZÓ: rövid leírás]] in its place, set `needs_review` to true and list the item in `missing_information`. Never fill such gaps with plausible-looking invented data, and do not calculate amounts (interest, fees, totals) the documents do not state.
- Set `needs_review` to true with a short Hungarian `review_note` whenever a paragraph rests on an assumption, an uncertain legal citation, a party's unproven assertion or conflicting documents; otherwise set `review_note` to null.

Answer in Hungarian.
