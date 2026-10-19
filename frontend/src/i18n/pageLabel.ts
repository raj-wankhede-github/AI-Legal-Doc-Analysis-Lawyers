/**
 * Display text of document page labels. PDF ingestion stores every page label in Hungarian
 * ("3. oldal", backend `extract_pdf.pdf_page_label`); prompts and citations use that stored value,
 * so it is never changed. The UI shows it in the current language instead (`documents:page_label`:
 * "Page 3" / "3. oldal"). Any other label, such as a DOCX paragraph range ("¶ 1–12"), is shown
 * as stored.
 */
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';

/** A page label as PDF ingestion stores it: "<n>. oldal". */
const STORED_PDF_PAGE_LABEL = /^(\d{1,6})\. oldal$/;

/** `label` for display: stored PDF page labels go through `formatPage`, anything else is unchanged. */
export function displayPageLabel(label: string, formatPage: (page: number) => string): string {
  const match = STORED_PDF_PAGE_LABEL.exec(label);
  return match ? formatPage(Number(match[1])) : label;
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
