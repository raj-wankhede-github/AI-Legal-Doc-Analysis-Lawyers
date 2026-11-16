import { ActionIcon, Anchor, Button, Card, Group, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconSearch, IconX } from '@tabler/icons-react';
import { useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useMemo, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useProfileContext } from '../../api/auth';
import {
  SEARCH_ALL_LIMIT,
  SEARCH_MAX_LENGTH,
  SEARCH_MIN_LENGTH,
  useSearchAll,
  type SearchAllHit,
  type SearchHitCase,
} from '../../api/documents';
import { hasFirmRole, useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { LoadingState } from '../../components/LoadingState';
import { StatusBadge } from '../../components/StatusBadge';
import { casePath } from '../cases/caseUtils';
import { SearchResult } from './DocumentSearch';
import { displayQuery } from './documentUtils';

interface CaseGroup {
  case: SearchHitCase;
  hits: SearchAllHit[];
}

/** Hits grouped by case, the cases in the order of their best hit (the API returns the best hits first). */
function groupByCase(hits: readonly SearchAllHit[]): CaseGroup[] {
  const groups = new Map<string, CaseGroup>();
  for (const hit of hits) {
    const group = groups.get(hit.case.id);
    if (group) group.hits.push(hit);
    else groups.set(hit.case.id, { case: hit.case, hits: [hit] });
  }
  return [...groups.values()];
}

/**
 * Query-cache key of the last search across the cases (never fetched; a sign-out clears it with the other user
 * data), so the query and its results are still there when the user opens a hit and comes back.
 */
const LAST_SEARCH_KEY = ['search-all-last'] as const;

function rememberedSearch(queryClient: QueryClient): string {
  return queryClient.getQueryData<string>(LAST_SEARCH_KEY) ?? '';
}

function rememberSearch(queryClient: QueryClient, query: string): void {
  if (!query) {
    queryClient.removeQueries({ queryKey: LAST_SEARCH_KEY, exact: true });
    return;
  }
  queryClient.setQueryDefaults(LAST_SEARCH_KEY, { gcTime: Infinity });
  queryClient.setQueryData(LAST_SEARCH_KEY, query);
}

function CaseHits({ group, query }: { group: CaseGroup; query: string }) {
  const { t } = useTranslation('cases');
  return (
    <Stack component="li" gap="xs" style={{ listStyle: 'none' }} data-testid="search-all-case">
      <Group gap="xs" wrap="wrap">
        <Anchor component={Link} to={casePath(group.case.id)} fw={700} size="sm" style={{ overflowWrap: 'anywhere' }}>
          {group.case.title}
        </Anchor>
        {group.case.reference_no && (
          <Text span size="sm" c="dimmed">
            {group.case.reference_no}
          </Text>
        )}
        {group.case.status !== 'open' && <StatusBadge status={group.case.status} size="xs" />}
      </Group>
      <Stack
        component="ul"
        gap="xs"
        m={0}
        p={0}
        aria-label={t('document_search.case_hits', { title: group.case.title })}
      >
        {group.hits.map((hit) => (
          <SearchResult key={hit.chunk_id} caseId={group.case.id} hit={hit} query={query} />
        ))}
      </Stack>
    </Stack>
  );
}

/**
 * Full-text search across the documents of every case the user is a member of (`GET /api/search`), on the
 * Cases page next to the case list (whose own search box matches case details only). Hits are grouped by case
 * and open the viewer as a case search hit does.
 */
export function SearchAllCases() {
  const { t } = useTranslation('cases');
  const { me } = useAuth();
  const profile = useProfileContext();
  const queryClient = useQueryClient();
  const [input, setInput] = useState(() => rememberedSearch(queryClient));
  const [submitted, setSubmittedQuery] = useState(() => rememberedSearch(queryClient));
  const [inputError, setInputError] = useState<string | null>(null);
  const search = useSearchAll(submitted);

  const setSubmitted = (query: string): void => {
    setSubmittedQuery(query);
    rememberSearch(queryClient, query);
  };

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const query = input.trim();
    const error =
      query.length < SEARCH_MIN_LENGTH
        ? t('documents:search.min_length', { min: SEARCH_MIN_LENGTH })
        : query.length > SEARCH_MAX_LENGTH
          ? t('documents:search.max_length', { max: SEARCH_MAX_LENGTH })
          : null;
    setInputError(error);
    setSubmitted(error === null ? query : '');
  };

  const clear = (): void => {
    setInput('');
    setSubmitted('');
    setInputError(null);
  };

  // One more hit than shown is requested: it only tells that the list is cut (the API sends no total).
  const fetched = search.data?.items;
  const items = useMemo(() => (fetched ?? []).slice(0, SEARCH_ALL_LIMIT), [fetched]);
  const more = (fetched?.length ?? 0) > SEARCH_ALL_LIMIT;
  const groups = useMemo(() => groupByCase(items), [items]);
  const ignoredWords = search.data?.ignored_words ?? [];
  const title = t('document_search.title');

  return (
    <Card mb="md">
      <Stack gap="sm">
        <Stack gap={2}>
          <Title order={2} size="h4">
            {title}
          </Title>
          <Text size="sm" c="dimmed">
            {t('document_search.description')}
            {hasFirmRole(me, ['admin']) && ` ${t('document_search.admin_hint')}`}
          </Text>
        </Stack>
        <form onSubmit={submit} role="search" aria-label={title} noValidate>
          <Group gap="xs" align="flex-start" wrap="nowrap">
            <TextInput
              style={{ flex: 1 }}
              aria-label={t('documents:search.label')}
              placeholder={t('documents:search.placeholder', { context: profile })}
              value={input}
              maxLength={SEARCH_MAX_LENGTH}
              onChange={(event) => setInput(event.currentTarget.value)}
              error={inputError}
              leftSection={<IconSearch size={16} aria-hidden="true" />}
              rightSection={
                input ? (
                  <ActionIcon variant="subtle" color="gray" onClick={clear} aria-label={t('documents:search.clear')}>
                    <IconX size={14} />
                  </ActionIcon>
                ) : null
              }
            />
            <Button type="submit" variant="light">
              {t('documents:search.submit')}
            </Button>
          </Group>
        </form>

        {submitted && search.isFetching && !search.data && <LoadingState minHeight={80} />}
        {submitted && search.isError && <ErrorAlert error={search.error} onRetry={() => void search.refetch()} />}
        {submitted && search.data && (
          <Stack gap="sm">
            <Group justify="space-between">
              <Stack gap={2} aria-live="polite">
                <Text size="sm" c="dimmed" data-testid="search-all-summary">
                  {items.length === 0
                    ? t('documents:search.no_results', { query: displayQuery(submitted) })
                    : more
                      ? t('documents:search.results_more', { limit: SEARCH_ALL_LIMIT })
                      : t('document_search.results', { count: items.length, cases: groups.length })}
                </Text>
                {items.length === 0 && ignoredWords.length > 0 && (
                  <Text size="sm" c="dimmed" data-testid="search-all-common-words">
                    {t('documents:search.common_words', { words: ignoredWords.join(', ') })}
                  </Text>
                )}
              </Stack>
              <Button variant="subtle" size="compact-sm" onClick={clear}>
                {t('documents:search.clear')}
              </Button>
            </Group>
            {groups.length > 0 && (
              <Stack component="ul" gap="md" m={0} p={0} aria-label={t('document_search.results_label')}>
                {groups.map((group) => (
                  <CaseHits key={group.case.id} group={group} query={submitted} />
                ))}
              </Stack>
            )}
          </Stack>
        )}
      </Stack>
    </Card>
  );
}
