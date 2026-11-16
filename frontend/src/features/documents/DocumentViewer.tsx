import { ActionIcon, Alert, Badge, Group, NavLink, Stack, Text, Tooltip, VisuallyHidden } from '@mantine/core';
import { IconAlertTriangle, IconChevronLeft, IconChevronRight } from '@tabler/icons-react';
import { Fragment, useEffect, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import type { DocumentPageInfo, DocumentPageText, PageMethod } from '../../api/documents';
import { EmptyState } from '../../components/EmptyState';
import { buildHighlightSegments } from '../../components/highlight';
import { usePageLabel } from '../../i18n/pageLabel';
import {
  buildPageSegments,
  canFlowText,
  confidencePercent,
  flowLineBreaks,
  isLowConfidence,
  segmentMatchRanges,
  type HighlightKind,
} from './documentUtils';
import classes from './DocumentViewer.module.css';

const KNOWN_METHODS: ReadonlySet<string> = new Set<PageMethod>(['text', 'ocr', 'vision', 'docx']);

export interface PageMetaProps {
  method: string;
  confidence: number | null;
  /**
   * The document's content language: it sets the low-confidence threshold (60, and 83 for Hindi
   * and Marathi, as the backend's `ocr_low_confidence` warning uses).
   */
  language: string | null | undefined;
  /**
   * The method takes the colour around it instead of the dimmed grey: in the page list's entries, whose
   * description is dimmed already and takes the active colour on the current page (the dimmed grey on the
   * current page's navy-light background reached only 3.7:1; axe color-contrast).
   */
  inheritColor?: boolean;
}

/** Extraction method + OCR confidence of a page. */
export function PageMeta({ method, confidence, language, inheritColor = false }: PageMetaProps) {
  const { t } = useTranslation('documents');
  const percent = confidencePercent(confidence);
  const recognised = method === 'ocr' || method === 'vision';
  const low = isLowConfidence(confidence, language);
  return (
    <Group gap={4} wrap="wrap">
      <Text span size="xs" c={inheritColor ? undefined : 'dimmed'}>
        {KNOWN_METHODS.has(method) ? t(`viewer.method.${method}`) : method}
      </Text>
      {recognised && percent !== null && (
        <Tooltip label={low ? t('viewer.low_confidence') : t('viewer.confidence_hint')}>
          <Badge
            size="xs"
            variant="light"
            color={low ? 'orange' : 'teal'}
            data-testid="ocr-confidence"
            data-low-confidence={low ? 'true' : undefined}
          >
            {t('viewer.confidence', { percent })}
          </Badge>
        </Tooltip>
      )}
    </Group>
  );
}

export interface PageListProps {
  pages: DocumentPageInfo[];
  selected: number | null;
  onSelect: (pageNo: number) => void;
  /** The document's content language (low-confidence threshold of the OCR badges). */
  language: string | null | undefined;
}

/** Vertical page navigation (labels, extraction method, OCR confidence). */
export function PageList({ pages, selected, onSelect, language }: PageListProps) {
  const { t } = useTranslation('documents');
  const pageLabel = usePageLabel();
  return (
    <nav aria-label={t('viewer.pages_label')}>
      <Stack gap={2} component="ul" m={0} p={0} style={{ listStyle: 'none' }}>
        {pages.map((page) => {
          const active = page.page_no === selected;
          return (
            <li key={page.page_no}>
              <NavLink
                component="button"
                type="button"
                active={active}
                aria-current={active ? 'page' : undefined}
                label={pageLabel(page.label)}
                description={
                  <PageMeta method={page.method} confidence={page.ocr_confidence} language={language} inheritColor />
                }
                rightSection={
                  page.char_count === 0 ? (
                    <Tooltip label={t('viewer.empty_page')}>
                      <IconAlertTriangle size={14} color="var(--mantine-color-orange-6)" aria-label={t('viewer.empty_page')} />
                    </Tooltip>
                  ) : undefined
                }
                onClick={() => onSelect(page.page_no)}
                variant="light"
                style={{ borderRadius: 'var(--mantine-radius-md)' }}
              />
            </li>
          );
        })}
      </Stack>
    </nav>
  );
}

export interface PageNavigatorProps {
  pageNumbers: readonly number[];
  selected: number;
  onSelect: (pageNo: number) => void;
}

/** Previous / next page buttons with "n / total" position. */
export function PageNavigator({ pageNumbers, selected, onSelect }: PageNavigatorProps) {
  const { t } = useTranslation('documents');
  const index = pageNumbers.indexOf(selected);
  const previous = index > 0 ? pageNumbers[index - 1] : undefined;
  const next = index >= 0 && index < pageNumbers.length - 1 ? pageNumbers[index + 1] : undefined;
  return (
    <Group gap={4} wrap="nowrap">
      <ActionIcon
        variant="default"
        onClick={() => previous !== undefined && onSelect(previous)}
        disabled={previous === undefined}
        aria-label={t('viewer.previous')}
      >
        <IconChevronLeft size={16} />
      </ActionIcon>
      <Text size="sm" c="dimmed" miw={56} ta="center">
        {t('viewer.position', { current: index + 1, total: pageNumbers.length })}
      </Text>
      <ActionIcon
        variant="default"
        onClick={() => next !== undefined && onSelect(next)}
        disabled={next === undefined}
        aria-label={t('viewer.next')}
      >
        <IconChevronRight size={16} />
      </ActionIcon>
    </Group>
  );
}

export interface PageTextViewProps {
  page: DocumentPageText;
  /** Chunk to highlight and scroll to (`?chunk=`). */
  highlightChunkId: string | null;
  /** Why the chunk is highlighted (`?from=search`: a search hit; default: a cited passage), for screen readers. */
  highlightKind?: HighlightKind;
  /**
   * The document has the `ocr_unavailable` or `ocr_language_unavailable` warning: an empty page of it is a scan OCR
   * could not read, and is explained as such. Ingestion then keeps the page's empty text layer, so its method stays
   * `text` (`ocr` or `vision` only when OCR read it), and the method alone cannot tell.
   */
  ocrUnavailable: boolean;
  /**
   * The document has the `ocr_failed` warning: Tesseract failed on a page (a timeout or a crash) and no vision
   * fallback replaced it. Ingestion then keeps that page's empty text layer with the method `text`, so an empty page
   * of method `text` is explained as an unreadable scan too. A blank page that Tesseract read has the method `ocr`, and
   * one the vision fallback read has `vision`; neither is explained.
   */
  ocrFailed: boolean;
  /** The document's content language (`lang` of the page text, so Devanagari gets its line height). */
  language?: string | null;
  /**
   * "Flow text": join the layout line breaks of a PDF page for reading ({@link flowLineBreaks}; a Word page keeps
   * its paragraphs). Display only; the offsets of passages stay those of the stored text.
   */
  flowText?: boolean;
}

/**
 * The text of a passage, with the words a search matched (`chunk.matches`, page offsets) in `<mark>`: plain string
 * slices as text nodes, never parsed as HTML.
 */
function MarkedText({ text, matches, start }: { text: string; matches: unknown; start: number }) {
  const parts = useMemo(() => buildHighlightSegments(text, segmentMatchRanges(matches, start)), [text, matches, start]);
  return (
    <>
      {parts.map((part, index) =>
        part.highlight ? (
          <mark key={index} className={classes.searchMark} data-search-match="true">
            {part.text}
          </mark>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </>
  );
}

/**
 * Page text in a serif reading layout with chunk boundaries marked. Untrusted document text is
 * rendered as plain text nodes only. Passages that carry search `matches` (the page was loaded with a search
 * hit's query) show the matched words marked.
 */
export function PageTextView({
  page,
  highlightChunkId,
  highlightKind = 'cited',
  ocrUnavailable,
  ocrFailed,
  language,
  flowText = false,
}: PageTextViewProps) {
  const { t } = useTranslation('documents');
  const pageLabel = usePageLabel();
  const flowed = flowText && canFlowText(page.method);
  const segments = useMemo(
    () => buildPageSegments(flowed ? flowLineBreaks(page.text) : page.text, page.chunks),
    [flowed, page.text, page.chunks],
  );
  const highlightRef = useRef<HTMLDivElement | null>(null);
  const highlightFound =
    highlightChunkId !== null &&
    segments.some((segment) => segment.kind === 'chunk' && segment.chunk.id === highlightChunkId);

  useEffect(() => {
    if (highlightFound) highlightRef.current?.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
  }, [highlightFound, highlightChunkId, page.page_no]);

  if (!page.text.trim()) {
    const unreadScan = ocrUnavailable || (ocrFailed && page.method === 'text');
    return (
      <EmptyState
        framed={false}
        title={t('viewer.empty_page')}
        description={unreadScan ? t('viewer.empty_page_ocr') : undefined}
      />
    );
  }

  return (
    <Stack gap="sm">
      {highlightChunkId !== null && !highlightFound && (
        <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} data-testid="chunk-not-found">
          {t('viewer.chunk_not_found')}
        </Alert>
      )}
      <article
        className={classes.page}
        aria-label={t('viewer.text_label', { label: pageLabel(page.label) })}
        lang={language ?? undefined}
        data-testid="page-text"
        data-flow-text={flowed ? 'true' : undefined}
      >
        {segments.map((segment, index) => {
          if (segment.kind === 'gap') {
            return (
              <div key={`gap-${index}`} className={classes.gap}>
                {segment.text}
              </div>
            );
          }
          const highlighted = segment.chunk.id === highlightChunkId;
          return (
            <div
              key={segment.chunk.id}
              ref={highlighted ? highlightRef : undefined}
              className={highlighted ? `${classes.block} ${classes.highlighted}` : classes.block}
              data-chunk-id={segment.chunk.id}
              data-chunk-index={segment.chunk.chunk_index}
              data-highlighted={highlighted ? 'true' : undefined}
              tabIndex={highlighted ? -1 : undefined}
            >
              {highlighted && (
                <VisuallyHidden>
                  {highlightKind === 'search' ? t('viewer.highlighted_search') : t('viewer.highlighted')}:{' '}
                </VisuallyHidden>
              )}
              <span className={classes.chunkLabel} aria-hidden="true">
                {t('viewer.chunk_label', { index: segment.chunk.chunk_index + 1 })}
              </span>
              {segment.chunk.matches?.length ? (
                <MarkedText text={segment.text} matches={segment.chunk.matches} start={segment.start} />
              ) : (
                segment.text
              )}
            </div>
          );
        })}
      </article>
    </Stack>
  );
}
