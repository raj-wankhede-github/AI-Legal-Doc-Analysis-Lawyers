/**
 * Display text of document page labels. PDF ingestion stores every page label in the document's
 * content language, with Latin digits (backend `languages.PAGE_LABEL_TEMPLATES`): "3. oldal"
 * (Hungarian), "Page 3" (English), "पृष्ठ 3" (Hindi and Marathi). Prompts and citations use that
 * stored value, so it is never changed. The UI shows it in the current language instead
 * (`documents:page_label`: "Page 3" / "3. oldal" / "पृष्ठ 3"). Any other label, such as a DOCX
 * paragraph range ("¶ 1–12"), is shown as stored.
 */
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';

/**
 * The page label forms PDF ingestion stores (backend `languages.parse_page_label`). Devanagari
 * digits are accepted defensively: the server writes Latin digits.
 */
const STORED_PDF_PAGE_LABELS: readonly RegExp[] = [/^(\d{1,6})\. oldal$/, /^Page (\d{1,6})$/, /^पृष्ठ ([0-9०-९]{1,6})$/];

/** Devanagari digits ० (U+0966) to ९ (U+096F) as Latin digits. */
function latinDigits(value: string): string {
  return value.replace(/[०-९]/g, (digit) => String(digit.charCodeAt(0) - 0x0966));
}

/** Page number of a stored PDF page label in any content language, else `null`. */
export function parsePageLabel(label: string): number | null {
  for (const pattern of STORED_PDF_PAGE_LABELS) {
    const match = pattern.exec(label);
    if (match?.[1]) return Number(latinDigits(match[1]));
  }
  return null;
}

/** `label` for display: stored PDF page labels go through `formatPage`, anything else is unchanged. */
export function displayPageLabel(label: string, formatPage: (page: number) => string): string {
  const page = parsePageLabel(label);
  return page === null ? label : formatPage(page);
}

/** Returns `(label) => display text` in the current UI language (empty for a missing label). */
export function usePageLabel(): (label: string | null | undefined) => string {
  const { t } = useTranslation('documents');
  return useCallback(
    (label: string | null | undefined) =>
      label ? displayPageLabel(label, (page) => t('page_label', { page })) : '',
    [t],
  );
}
