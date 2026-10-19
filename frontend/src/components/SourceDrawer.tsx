import { Alert, Anchor, Badge, Blockquote, Drawer, Group, Paper, Stack, Text } from '@mantine/core';
import { IconAlertTriangle, IconCircleCheck, IconExternalLink, IconFileText } from '@tabler/icons-react';
import { Fragment, useEffect, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useChunk } from '../api/sources';
import { usePageLabel } from '../i18n/pageLabel';
import { ErrorAlert } from './ErrorAlert';
import { highlightQuote } from './highlight';
import { LoadingState } from './LoadingState';
import { documentPagePath } from './sourceView';

export interface SourceDrawerProps {
  opened: boolean;
  onClose: () => void;
  /** Chunk (passage) to load via `GET /api/chunks/{id}`. */
  chunkId: string | null;
  /** Quote to highlight inside the passage. */
  quote?: string | null;
  /** Server-side verification result of the quote, when known. */
  verified?: boolean;
  /** Enables the "open in document" link. */
  caseId?: string;
}

/**
 * Side drawer showing the full source passage with the cited quote highlighted.
 * Passage text is untrusted document content: it is rendered strictly as text nodes, with
 * `<mark>` elements created from string slices (see `highlight.ts`).
 */
export function SourceDrawer({ opened, onClose, chunkId, quote, verified, caseId }: SourceDrawerProps) {
  const { t } = useTranslation();
  const pageLabel = usePageLabel();
  const chunkQuery = useChunk(opened ? chunkId : null);
  const chunk = chunkQuery.data;
  const firstMarkRef = useRef<HTMLElement | null>(null);

  const highlighted = useMemo(
    () => (chunk ? highlightQuote(chunk.text, quote) : { segments: [], found: false }),
    [chunk, quote],
  );

  useEffect(() => {
    if (opened && highlighted.found) {
      firstMarkRef.current?.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
    }
  }, [opened, highlighted]);

  const firstMarkIndex = highlighted.segments.findIndex((segment) => segment.highlight);

  return (
    <Drawer
      opened={opened}
      onClose={onClose}
      position="right"
      size="lg"
      title={
        <Group gap="xs">
          <IconFileText size={18} aria-hidden="true" />
          <Text fw={600}>{t('source.drawer_title')}</Text>
        </Group>
      }
    >
      {!chunkId && (
        <Alert color="red" variant="light" icon={<IconAlertTriangle size={18} />} title={t('source.unknown_source')}>
          {t('source.unknown_source_hint')}
        </Alert>
      )}
      {chunkId && chunkQuery.isPending && <LoadingState />}
      {chunkId && chunkQuery.isError && (
        <ErrorAlert error={chunkQuery.error} onRetry={() => void chunkQuery.refetch()} />
      )}
      {chunk && (
        <Stack gap="md">
          <Stack gap={4}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
              {t('source.document')}
            </Text>
            <Text fw={600} style={{ overflowWrap: 'anywhere' }}>
              {chunk.filename}
            </Text>
            <Group gap="xs">
              <Badge variant="light" color="navy">
                {pageLabel(chunk.label)}
              </Badge>
              {verified !== undefined &&
                (verified ? (
                  <Badge color="green" variant="light" leftSection={<IconCircleCheck size={12} />}>
                    {t('source.verified')}
                  </Badge>
                ) : (
                  <Badge color="orange" variant="light" leftSection={<IconAlertTriangle size={12} />}>
                    {t('source.not_verified')}
                  </Badge>
                ))}
            </Group>
          </Stack>

          {quote && (
            <Stack gap={4}>
              <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
                {t('source.quote')}
              </Text>
              <Blockquote color="gold" p="sm" style={{ fontStyle: 'italic', overflowWrap: 'anywhere' }}>
                {quote}
              </Blockquote>
              {!highlighted.found && (
                <Alert color="orange" variant="light" icon={<IconAlertTriangle size={18} />} data-testid="quote-not-found">
                  {t('source.quote_not_found')}
                </Alert>
              )}
            </Stack>
          )}

          <Stack gap={4}>
            <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
              {t('source.passage_text')}
            </Text>
            <Paper withBorder p="md" radius="md" className="vd-passage-text" data-testid="passage-text">
              {highlighted.segments.map((segment, index) => {
                if (!segment.highlight) return <Fragment key={index}>{segment.text}</Fragment>;
                return (
                  <mark
                    key={index}
                    className="vd-quote-highlight"
                    ref={index === firstMarkIndex ? firstMarkRef : undefined}
                  >
                    {segment.text}
                  </mark>
                );
              })}
            </Paper>
          </Stack>

          {caseId && (
            <Anchor component={Link} to={documentPagePath(caseId, chunk.document_id, chunk.page_no, chunk.id)} size="sm" onClick={onClose}>
              <Group gap={4}>
                <IconExternalLink size={14} aria-hidden="true" />
                {t('source.open_in_document')}
              </Group>
            </Anchor>
          )}
        </Stack>
      )}
    </Drawer>
  );
}
