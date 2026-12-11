import type { DraftContent } from '../../api/drafts';
import { paragraphFlag } from './draftUtils';

/** Characters of a flagged paragraph shown in the filing check (cut at a word boundary). */
const EXCERPT_CHARS = 100;

export interface FilingCheckParagraph {
  key: string;
  section: string;
  excerpt: string;
}

/** What the filing check lists: the version's missing information and its flagged paragraphs. */
export interface FilingCheck {
  missing: string[];
  paragraphs: FilingCheckParagraph[];
}

function excerpt(text: string): string {
  const flat = text.replace(/\s+/g, ' ').trim();
  if (flat.length <= EXCERPT_CHARS) return flat;
  const cut = flat.slice(0, EXCERPT_CHARS);
  const space = cut.lastIndexOf(' ');
  return `${(space > EXCERPT_CHARS / 2 ? cut.slice(0, space) : cut).trimEnd()}…`;
}

/** Missing information and paragraphs to review (the editor's flags) of a version's content. */
export function filingCheck(content: DraftContent | null | undefined): FilingCheck {
  if (!content) return { missing: [], paragraphs: [] };
  const paragraphs: FilingCheckParagraph[] = [];
  content.sections.forEach((section, sectionIndex) => {
    section.paragraphs.forEach((paragraph, paragraphIndex) => {
      if (paragraphFlag(section.kind, paragraph) === 'none') return;
      paragraphs.push({
        key: `${sectionIndex}-${paragraphIndex}`,
        section: section.title.trim() || section.key,
        excerpt: excerpt(paragraph.text),
      });
    });
  });
  return { missing: content.missing_information.filter((item) => item.trim() !== ''), paragraphs };
}
