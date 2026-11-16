import { Button, Stack, Text, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconFileOff, IconFileText, IconQuestionMark } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { usePageLabel } from '../i18n/pageLabel';
import { FileName } from './FileName';
import { SourceDrawer } from './SourceDrawer';
import { shortenFilename, toSourceView, truncateText, type SourceLike } from './sourceView';

export interface SourceChipProps {
  source: SourceLike;
  /** Short document label such as "D1"; defaults to the (shortened) file name. */
  documentLabel?: string;
  /**
   * Explicit chip text, overriding `documentLabel · page`: a citation number. The accessible name still
   * names the document and page ("Open source 1: contract.pdf, Page 3").
   */
  label?: string;
  /** Enables the "open in document" link inside the drawer. */
  caseId?: string;
  /**
   * The words of the passage the text quotes, when narrower than the source's own quote (a Q&A
   * citation's `cited_text` is the whole passage): shown and highlighted in the drawer instead.
   */
  quote?: string | null;
  /** The source's document was deleted from the case: a grey chip, and the drawer says so. */
  deleted?: boolean;
}

/** Longest quote read out in a chip's accessible description (the tooltip shows up to 280 characters). */
const DESCRIPTION_QUOTE_MAX = 160;

/**
 * Compact citation chip ("D1 · Page 3" / "D1 · 3. oldal"). Hover or keyboard focus shows the quote; click
 * opens the {@link SourceDrawer} with the passage and the quote highlighted. Unverified quotes are
 * orange; sources of a deleted document grey; references to unknown passages are red and disabled.
 *
 * The accessible name keeps the visible chip text (WCAG 2.5.3), so an unnumbered chip is named with the
 * shortened file name; the accessible description (`aria-description`, not text in the page, so a chip inside
 * an answer is neither read twice nor copied with it) adds the full file name, the location, the check status
 * and the quote, which tells apart chips that cite several quotes of one passage (OB-22).
 */
export function SourceChip({ source, documentLabel, label, caseId, quote, deleted = false }: SourceChipProps) {
  const { t } = useTranslation();
  const pageLabel = usePageLabel();
  const [opened, setOpened] = useState(false);
  const view = toSourceView(source);
  const page = pageLabel(view.pageLabel);
  const shownQuote = quote ?? view.quote;

  if (!view.chunkId) {
    return (
      <Tooltip label={t('source.unknown_source_hint')}>
        <Button
          size="compact-xs"
          variant="light"
          color="red"
          leftSection={<IconQuestionMark size={12} aria-hidden="true" />}
          data-disabled
          onClick={(event) => event.preventDefault()}
          aria-disabled="true"
        >
          {label ?? t('source.unknown_source')}
        </Button>
      </Tooltip>
    );
  }

  const chipText =
    label ??
    t('source.chip_label', {
      document: documentLabel ?? shortenFilename(view.filename ?? t('source.document')),
      page,
    });
  const filename = view.filename ?? t('source.document');
  let ariaLabel = deleted
    ? t('source.open_deleted_unnumbered', { source: chipText })
    : `${t('source.open')}: ${chipText}`;
  if (label !== undefined) {
    ariaLabel = deleted
      ? t('source.open_deleted', { number: label, source: filename })
      : t('source.open_numbered', { number: label, source: page ? `${filename}, ${page}` : filename });
  }
  const status = deleted
    ? t('source.deleted_badge')
    : view.verified
      ? t('source.verified')
      : t('source.not_verified');
  const fullSource = page ? `${filename}, ${page}` : filename;
  const description = shownQuote
    ? t('source.chip_description', {
        source: fullSource,
        status,
        quote: t('source.quoted', { text: truncateText(shownQuote, DESCRIPTION_QUOTE_MAX) }),
      })
    : t('source.chip_description_no_quote', { source: fullSource, status });
  const icon = deleted ? (
    <IconFileOff size={12} aria-hidden="true" />
  ) : view.verified ? (
    <IconFileText size={12} aria-hidden="true" />
  ) : (
    <IconAlertTriangle size={12} aria-hidden="true" />
  );

  return (
    <>
      <Tooltip
        events={{ hover: true, focus: true, touch: false }}
        label={
          <Stack gap={2}>
            <Text size="xs" fw={600}>
              {view.filename && <FileName name={view.filename} />}
              {page ? ` · ${page}` : ''}
            </Text>
            {shownQuote && (
              <Text size="xs" data-testid="source-chip-quote">
                {t('source.quoted', { text: truncateText(shownQuote) })}
              </Text>
            )}
            {deleted ? (
              <Text size="xs" c="gray.3">
                {t('source.deleted_badge')}
              </Text>
            ) : (
              <Text size="xs" c={view.verified ? 'green.2' : 'orange.2'}>
                {view.verified ? t('source.verified') : t('source.not_verified')}
              </Text>
            )}
          </Stack>
        }
      >
        <Button
          size="compact-xs"
          variant="light"
          color={deleted ? 'gray' : view.verified ? 'navy' : 'orange'}
          leftSection={icon}
          onClick={() => setOpened(true)}
          aria-label={ariaLabel}
          aria-description={description}
          data-verified={view.verified}
          data-deleted={deleted || undefined}
        >
          {chipText}
        </Button>
      </Tooltip>
      <SourceDrawer
        opened={opened}
        onClose={() => setOpened(false)}
        chunkId={view.chunkId}
        quote={shownQuote}
        verified={view.verified}
        caseId={caseId}
        documentId={view.documentId}
        pageNo={view.pageNo}
        filename={view.filename}
        pageLabel={view.pageLabel}
        documentDeleted={deleted}
      />
    </>
  );
}
