import { Alert, Anchor, Badge, Blockquote, Drawer, Group, Paper, Stack, Text } from '@mantine/core';
import {
  IconAlertTriangle,
  IconCircleCheck,
  IconExternalLink,
  IconFileOff,
  IconFileText,
  IconRefresh,
} from '@tabler/icons-react';
import { Fragment, useEffect, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { isApiError } from '../api/client';
import { useDocument } from '../api/documents';
import { useChunk } from '../api/sources';
import { usePageLabel } from '../i18n/pageLabel';
import { ErrorAlert } from './ErrorAlert';
import { FileName } from './FileName';
import { highlightQuote, normalizeForMatch } from './highlight';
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
  /**
   * Document and page stored with the source. When the passage no longer exists but the document
   * does (it was processed again, which replaces its passages), the drawer shows the stored quote
   * and links to this page instead.
   */
  documentId?: string | null;
  pageNo?: number | null;
  /** Stored file name and page label of the source, shown with that fallback. */
  filename?: string | null;
  pageLabel?: string | null;
  /**
   * The source's document is known to be deleted (it is not in the case's document list): the drawer
   * shows the stored quote with that note and loads nothing.
   */
  documentDeleted?: boolean;
}

function isNotFound(error: unknown): boolean {
  return isApiError(error) && error.status === 404;
}

/**
 * Source header: file name, page and verification badge. For a deleted document the verification
 * badge gives way to a neutral "Document deleted" badge: the quote can no longer be checked against
 * the document, so a green "Verified quote" would contradict the note below it.
 */
function SourceHeading({
  filename,
  label,
  verified,
  deleted = false,
}: {
  filename: string;
  label: string;
  verified?: boolean;
  deleted?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <Stack gap={4}>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
        {t('source.document')}
      </Text>
      <Text fw={600} style={{ overflowWrap: 'anywhere' }}>
        <FileName name={filename} />
      </Text>
      <Group gap="xs">
        {label && (
          <Badge variant="light" color="navy">
            {label}
          </Badge>
        )}
        {deleted ? (
          <Badge color="gray" variant="light" leftSection={<IconFileOff size={12} />} data-testid="deleted-badge">
            {t('source.deleted_badge')}
          </Badge>
        ) : (
          verified !== undefined &&
          (verified ? (
            <Badge color="green" variant="light" leftSection={<IconCircleCheck size={12} />}>
              {t('source.verified')}
            </Badge>
          ) : (
            <Badge color="orange" variant="light" leftSection={<IconAlertTriangle size={12} />}>
              {t('source.not_verified')}
            </Badge>
          ))
        )}
      </Group>
    </Stack>
  );
}

/** The stored quote of a source whose passage no longer exists. */
function StoredQuote({ quote }: { quote: string }) {
  const { t } = useTranslation();
  return (
    <Stack gap={4}>
      <Text size="xs" c="dimmed" tt="uppercase" fw={600}>
        {t('source.quote')}
      </Text>
      <Blockquote color="gold" p="sm" style={{ fontStyle: 'italic', overflowWrap: 'anywhere' }} data-testid="stored-quote">
        {quote}
      </Blockquote>
    </Stack>
  );
}

function OpenInDocumentLink({ to, onClose }: { to: string; onClose: () => void }) {
  const { t } = useTranslation();
  return (
    <Anchor component={Link} to={to} size="sm" onClick={onClose}>
      <Group gap={4}>
        <IconExternalLink size={14} aria-hidden="true" />
        {t('source.open_in_document')}
      </Group>
    </Anchor>
  );
}

/**
 * Side drawer showing the full source passage with the cited quote highlighted.
 * Passage text is untrusted document content: it is rendered strictly as text nodes, with
 * `<mark>` elements created from string slices (see `highlight.ts`).
 *
 * Sources keep their chunk id, but a document that is processed again (for example in another
 * content language) gets new passages. When the passage is gone (404) and the source names its
 * document, the drawer looks the document up: if it still exists, the drawer shows the stored quote
 * and a link to the stored page instead of an error. A deleted document takes its passages with it:
 * the drawer then says so and shows the stored file name and quote (no link, nothing to retry), also
 * without any request when the caller already knows (`documentDeleted`).
 *
 * A quote that is the whole passage (block-level citations without a narrower quote) is not repeated
 * above the passage nor highlighted all over: a note says that the whole passage is cited.
 */
export function SourceDrawer({
  opened,
  onClose,
  chunkId,
  quote,
  verified,
  caseId,
  documentId,
  pageNo,
  filename,
  pageLabel: storedLabel,
  documentDeleted = false,
}: SourceDrawerProps) {
  const { t } = useTranslation();
  const pageLabel = usePageLabel();
  const chunkQuery = useChunk(opened && !documentDeleted ? chunkId : null);
  const chunk = chunkQuery.data;
  const firstMarkRef = useRef<HTMLElement | null>(null);
  const passageGone = !!documentId && isNotFound(chunkQuery.error);
  const documentQuery = useDocument(passageGone && documentId ? documentId : undefined);
  const replaced = passageGone && documentQuery.isSuccess;
  // Deleted with its document: say so and show what the source stored, instead of a not-found error.
  const deleted = documentDeleted || (passageGone && isNotFound(documentQuery.error));
  let error: unknown = null;
  if (chunkQuery.isError && !passageGone) {
    error = chunkQuery.error;
  } else if (passageGone && documentQuery.isError && !deleted) {
    error = documentQuery.error;
  }

  const wholePassage = !!chunk && !!quote && normalizeForMatch(quote) === normalizeForMatch(chunk.text);
  const highlighted = useMemo(
    () => (chunk ? highlightQuote(chunk.text, wholePassage ? null : quote) : { segments: [], found: false }),
    [chunk, quote, wholePassage],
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
      {chunkId && !documentDeleted && (chunkQuery.isPending || (passageGone && documentQuery.isPending)) && (
        <LoadingState />
      )}
      {chunkId && error !== null && (
        <ErrorAlert
          error={error}
          onRetry={() => {
            void chunkQuery.refetch();
            if (passageGone) void documentQuery.refetch();
          }}
        />
      )}
      {replaced && (
        <Stack gap="md" data-testid="passage-replaced">
          {filename && <SourceHeading filename={filename} label={pageLabel(storedLabel)} verified={verified} />}
          <Alert color="blue" variant="light" icon={<IconRefresh size={18} />}>
            {t('source.passage_replaced')}
          </Alert>
          {quote && <StoredQuote quote={quote} />}
          {caseId && documentId && (
            <OpenInDocumentLink to={documentPagePath(caseId, documentId, pageNo)} onClose={onClose} />
          )}
        </Stack>
      )}
      {chunkId && deleted && (
        <Stack gap="md" data-testid="document-deleted">
          {filename && <SourceHeading filename={filename} label={pageLabel(storedLabel)} deleted />}
          <Alert color="gray" variant="light" icon={<IconFileOff size={18} />}>
            {t('source.document_deleted')}
          </Alert>
          {quote && <StoredQuote quote={quote} />}
        </Stack>
      )}
      {chunk && (
        <Stack gap="md">
          <SourceHeading filename={chunk.filename} label={pageLabel(chunk.label)} verified={verified} />

          {wholePassage && (
            <Text size="sm" c="dimmed" data-testid="whole-passage">
              {t('source.whole_passage')}
            </Text>
          )}
          {quote && !wholePassage && (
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
            <OpenInDocumentLink
              to={documentPagePath(caseId, chunk.document_id, chunk.page_no, chunk.id)}
              onClose={onClose}
            />
          )}
        </Stack>
      )}
    </Drawer>
  );
}
