import { ActionIcon, Anchor, Badge, Button, Group, Paper, Stack, Text, TextInput } from '@mantine/core';
import { IconSearch, IconX } from '@tabler/icons-react';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { Fragment, useMemo, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useProfileContext } from '../../api/auth';
import { SEARCH_LIMIT, SEARCH_MAX_LENGTH, SEARCH_MIN_LENGTH, useCaseSearch, type SearchHit } from '../../api/documents';
import { ErrorAlert } from '../../components/ErrorAlert';
import { FileName } from '../../components/FileName';
import { buildHighlightSegments } from '../../components/highlight';
import { LoadingState } from '../../components/LoadingState';
import { usePageLabel } from '../../i18n/pageLabel';
import { displayQuery, documentViewerPath, toHighlightRanges } from './documentUtils';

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

/**
 * One search hit: the document (a link that opens the passage in the viewer as a search hit, with the query so the
 * viewer marks the matched words), its page and snippet.
 */
export function SearchResult({ caseId, hit, query }: { caseId: string; hit: SearchHit; query: string }) {
  const { t } = useTranslation('documents');
  const pageLabel = usePageLabel();
  const page = pageLabel(hit.label);
  const to = documentViewerPath(caseId, hit.document_id, {
    page: hit.page_no,
    chunk: hit.chunk_id,
    from: 'search',
    q: query,
  });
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
            <FileName name={hit.filename} />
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

/**
 * Query-cache key of the last search of a case. Kept in the query cache (never fetched; a sign-out clears
 * it with the other user data) so the query and its results are still there when the user opens a hit and
 * comes back: browser Back, "Back to documents" or another tab of the case.
 */
const lastSearchKey = (caseId: string) => ['document-search', caseId] as const;

function rememberedSearch(queryClient: QueryClient, caseId: string): string {
  return queryClient.getQueryData<string>(lastSearchKey(caseId)) ?? '';
}

function rememberSearch(queryClient: QueryClient, caseId: string, query: string): void {
  const key = lastSearchKey(caseId);
  if (!query) {
    queryClient.removeQueries({ queryKey: key, exact: true });
    return;
  }
  // Unobserved cache entries are garbage-collected after gcTime; this one lasts for the session.
  queryClient.setQueryDefaults(key, { gcTime: Infinity });
  queryClient.setQueryData(key, query);
}

/** Full-text search across the case documents, linking each hit to the viewer. */
export function DocumentSearch({ caseId }: { caseId: string }) {
  const { t } = useTranslation('documents');
  const profile = useProfileContext();
  const queryClient = useQueryClient();
  const [input, setInput] = useState(() => rememberedSearch(queryClient, caseId));
  const [submitted, setSubmittedQuery] = useState(() => rememberedSearch(queryClient, caseId));
  const [inputError, setInputError] = useState<string | null>(null);
  const search = useCaseSearch(caseId, submitted);

  const setSubmitted = (query: string): void => {
    setSubmittedQuery(query);
    rememberSearch(queryClient, caseId, query);
  };

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const query = input.trim();
    const error =
      query.length < SEARCH_MIN_LENGTH
        ? t('search.min_length', { min: SEARCH_MIN_LENGTH })
        : query.length > SEARCH_MAX_LENGTH
          ? t('search.max_length', { max: SEARCH_MAX_LENGTH })
          : null;
    setInputError(error);
    // A rejected query also clears the previous results: they would read as the results of the new text.
    setSubmitted(error === null ? query : '');
  };

  const clear = (): void => {
    setInput('');
    setSubmitted('');
    setInputError(null);
  };

  // One more hit than shown is requested: it only tells that the list is cut (the API sends no total).
  const fetched = search.data?.items ?? [];
  const items = fetched.slice(0, SEARCH_LIMIT);
  const more = fetched.length > SEARCH_LIMIT;
  const ignoredWords = search.data?.ignored_words ?? [];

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
            <Stack gap={2} aria-live="polite">
              <Text size="sm" c="dimmed" data-testid="search-summary">
                {items.length === 0
                  ? t('search.no_results', { query: displayQuery(submitted) })
                  : more
                    ? t('search.results_more', { limit: SEARCH_LIMIT })
                    : t('search.results', { count: items.length })}
              </Text>
              {items.length === 0 && ignoredWords.length > 0 && (
                <Text size="sm" c="dimmed" data-testid="search-common-words">
                  {t('search.common_words', { words: ignoredWords.join(', ') })}
                </Text>
              )}
            </Stack>
            <Button variant="subtle" size="compact-sm" onClick={clear}>
              {t('search.clear')}
            </Button>
          </Group>
          {items.length > 0 && (
            <Stack component="ul" gap="xs" m={0} p={0} aria-label={t('search.results_label')}>
              {items.map((hit) => (
                <SearchResult key={hit.chunk_id} caseId={caseId} hit={hit} query={submitted} />
              ))}
            </Stack>
          )}
        </Stack>
      )}
    </Stack>
  );
}
