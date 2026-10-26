import { Button, Stack, Text, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconFileText, IconQuestionMark } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { usePageLabel } from '../i18n/pageLabel';
import { SourceDrawer } from './SourceDrawer';
import { shortenFilename, toSourceView, truncateText, type SourceLike } from './sourceView';

export interface SourceChipProps {
  source: SourceLike;
  /** Short document label such as "D1"; defaults to the (shortened) file name. */
  documentLabel?: string;
  /** Explicit chip text, overriding `documentLabel · page`. */
  label?: string;
  /** Enables the "open in document" link inside the drawer. */
  caseId?: string;
}

/**
 * Compact citation chip ("D1 · Page 3" / "D1 · 3. oldal"). Hover shows the quote; click opens the
 * {@link SourceDrawer} with the passage and the quote highlighted. Unverified quotes are
 * orange; references to unknown passages are red and disabled.
 */
export function SourceChip({ source, documentLabel, label, caseId }: SourceChipProps) {
  const { t } = useTranslation();
  const pageLabel = usePageLabel();
  const [opened, setOpened] = useState(false);
  const view = toSourceView(source);
  const page = pageLabel(view.pageLabel);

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

  return (
    <>
      <Tooltip
        label={
          <Stack gap={2}>
            <Text size="xs" fw={600}>
              {view.filename}
              {page ? ` · ${page}` : ''}
            </Text>
            {view.quote && <Text size="xs">„{truncateText(view.quote)}”</Text>}
            <Text size="xs" c={view.verified ? 'green.2' : 'orange.2'}>
              {view.verified ? t('source.verified') : t('source.not_verified')}
            </Text>
          </Stack>
        }
      >
        <Button
          size="compact-xs"
          variant="light"
          color={view.verified ? 'navy' : 'orange'}
          leftSection={
            view.verified ? (
              <IconFileText size={12} aria-hidden="true" />
            ) : (
              <IconAlertTriangle size={12} aria-hidden="true" />
            )
          }
          onClick={() => setOpened(true)}
          aria-label={`${t('source.open')}: ${chipText}`}
          data-verified={view.verified}
        >
          {chipText}
        </Button>
      </Tooltip>
      <SourceDrawer
        opened={opened}
        onClose={() => setOpened(false)}
        chunkId={view.chunkId}
        quote={view.quote}
        verified={view.verified}
        caseId={caseId}
        documentId={view.documentId}
        pageNo={view.pageNo}
        filename={view.filename}
        pageLabel={view.pageLabel}
      />
    </>
  );
}
