import { ActionIcon, Anchor, Badge, Button, Group, Paper, Stack, Text, TextInput } from '@mantine/core';
import { IconSearch, IconX } from '@tabler/icons-react';
import { Fragment, useMemo, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useProfileContext } from '../../api/auth';
import { SEARCH_MAX_LENGTH, SEARCH_MIN_LENGTH, useCaseSearch, type SearchHit } from '../../api/documents';
import { ErrorAlert } from '../../components/ErrorAlert';
import { buildHighlightSegments } from '../../components/highlight';
import { LoadingState } from '../../components/LoadingState';
import { usePageLabel } from '../../i18n/pageLabel';
import { documentViewerPath, toHighlightRanges } from './documentUtils';

/**
 * Search snippet with highlighted hits. The snippet is untrusted document text: it is split
 * into string slices by the server's offsets and rendered as text nodes, hits wrapped in
 * `<mark>` — no HTML is ever parsed. `language` (the passage's content language) becomes the
 * `lang` attribute, so Devanagari passages get their taller line height.
 */
export function SnippetText({
  snippet,
  highlights,
  language,
}: {
  snippet: string;
  highlights: unknown;
  language?: string | null;
}) {
  const segments = useMemo(
    () => buildHighlightSegments(snippet, toHighlightRanges(highlights)),
    [snippet, highlights],
  );
  return (
    <Text
      size="sm"
      className="vd-passage-text"
      data-testid="search-snippet"
      component="p"
      m={0}
      lang={language ?? undefined}
    >
      {segments.map((segment, index) =>
        segment.highlight ? (
          <mark key={index} className="vd-quote-highlight">
            {segment.text}
          </mark>
        ) : (
          <Fragment key={index}>{segment.text}</Fragment>
        ),
      )}
    </Text>
  );
}

function SearchResult({ caseId, hit }: { caseId: string; hit: SearchHit }) {
  const { t } = useTranslation('documents');
  const pageLabel = usePageLabel();
  const page = pageLabel(hit.label);
  const to = documentViewerPath(caseId, hit.document_id, { page: hit.page_no, chunk: hit.chunk_id });
  return (
    <Paper component="li" withBorder p="sm" radius="md" style={{ listStyle: 'none' }} data-testid="search-result">
      <Stack gap={6}>
        <Group gap="xs" wrap="wrap">
          <Anchor
            component={Link}
            to={to}
            fw={600}
            size="sm"
            style={{ overflowWrap: 'anywhere' }}
            aria-label={t('search.open', { filename: hit.filename, page })}
          >
            {hit.filename}
          </Anchor>
          <Badge variant="light" color="navy" size="sm">
            {page}
          </Badge>
        </Group>
        <SnippetText snippet={hit.snippet} highlights={hit.highlights} language={hit.language} />
      </Stack>
    </Paper>
  );
}

/** Full-text search across the case documents, linking each hit to the viewer. */
export function DocumentSearch({ caseId }: { caseId: string }) {
  const { t } = useTranslation('documents');
  const profile = useProfileContext();
  const [input, setInput] = useState('');
  const [submitted, setSubmitted] = useState('');
  const [inputError, setInputError] = useState<string | null>(null);
  const search = useCaseSearch(caseId, submitted);

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const query = input.trim();
    if (query.length < SEARCH_MIN_LENGTH) {
      setInputError(t('search.min_length', { min: SEARCH_MIN_LENGTH }));
      return;
    }
    if (query.length > SEARCH_MAX_LENGTH) {
      setInputError(t('search.max_length', { max: SEARCH_MAX_LENGTH }));
      return;
    }
    setInputError(null);
    setSubmitted(query);
  };

  const clear = (): void => {
    setInput('');
    setSubmitted('');
    setInputError(null);
  };

  const items = search.data?.items ?? [];

  return (
    <Stack gap="sm">
      <form onSubmit={submit} role="search" aria-label={t('search.title')} noValidate>
        <Group gap="xs" align="flex-start" wrap="nowrap">
          <TextInput
            style={{ flex: 1 }}
            aria-label={t('search.label')}
            placeholder={t('search.placeholder', { context: profile })}
            value={input}
            maxLength={SEARCH_MAX_LENGTH}
            onChange={(event) => setInput(event.currentTarget.value)}
            error={inputError}
            leftSection={<IconSearch size={16} aria-hidden="true" />}
            rightSection={
              input ? (
                <ActionIcon variant="subtle" color="gray" onClick={clear} aria-label={t('search.clear')}>
                  <IconX size={14} />
                </ActionIcon>
              ) : null
            }
          />
          <Button type="submit" variant="light">
            {t('search.submit')}
          </Button>
        </Group>
      </form>

      {submitted && search.isFetching && !search.data && <LoadingState minHeight={80} />}
      {submitted && search.isError && <ErrorAlert error={search.error} onRetry={() => void search.refetch()} />}
      {submitted && search.data && (
        <Stack gap="xs">
          <Group justify="space-between">
            <Text size="sm" c="dimmed" aria-live="polite">
              {items.length > 0 ? t('search.results', { count: items.length }) : t('search.no_results', { query: submitted })}
            </Text>
            <Button variant="subtle" size="compact-sm" onClick={clear}>
              {t('search.clear')}
            </Button>
          </Group>
          {items.length > 0 && (
            <Stack component="ul" gap="xs" m={0} p={0} aria-label={t('search.results_label')}>
              {items.map((hit) => (
                <SearchResult key={hit.chunk_id} caseId={caseId} hit={hit} />
              ))}
            </Stack>
          )}
        </Stack>
      )}
    </Stack>
  );
}
