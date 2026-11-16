import { Button, Card, Group, Pagination, SegmentedControl, Stack, Text, TextInput } from '@mantine/core';
import { useDebouncedCallback, useDisclosure } from '@mantine/hooks';
import { IconBriefcase, IconPlus, IconSearch } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { isCaseStatus, useCases, type CaseStatus } from '../api/cases';
import { hasFirmRole, useAuth } from '../auth/context';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { PageHeader } from '../components/PageHeader';
import { CasesTable } from '../features/cases/CasesTable';
import { CreateCaseModal } from '../features/cases/CreateCaseModal';
import { SearchAllCases } from '../features/documents/SearchAllCases';

const PAGE_SIZE = 25;
const MAX_QUERY_LENGTH = 200;
type StatusFilter = CaseStatus | 'all';

function parseStatus(raw: string | null): StatusFilter {
  if (raw === 'all') return 'all';
  return isCaseStatus(raw) ? raw : 'open';
}

function parsePage(raw: string | null): number {
  if (!raw || !/^\d{1,5}$/.test(raw)) return 1;
  return Math.max(1, Number(raw));
}

/**
 * `/cases` — the search across the documents of the user's cases, and the searchable, filterable case list with
 * the "Új ügy" dialog.
 */
export default function CasesPage() {
  const { t } = useTranslation('cases');
  const { me } = useAuth();
  const canCreate = hasFirmRole(me, ['admin', 'lawyer']);
  const [createOpened, createModal] = useDisclosure(false);
  const [searchParams, setSearchParams] = useSearchParams();

  const status = parseStatus(searchParams.get('status'));
  const q = (searchParams.get('q') ?? '').slice(0, MAX_QUERY_LENGTH);
  const page = parsePage(searchParams.get('page'));
  const [searchInput, setSearchInput] = useState(q);

  const updateParams = (changes: Record<string, string | null>): void => {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current);
        for (const [key, value] of Object.entries(changes)) {
          if (value === null || value === '') next.delete(key);
          else next.set(key, value);
        }
        return next;
      },
      { replace: true },
    );
  };

  const applySearch = useDebouncedCallback((value: string) => {
    updateParams({ q: value.trim() || null, page: null });
  }, 300);

  const casesQuery = useCases({
    status: status === 'all' ? undefined : status,
    q: q || undefined,
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  });

  const items = casesQuery.data?.items ?? [];
  const total = casesQuery.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = q !== '' || status !== 'open';

  // An empty page although cases match (a page past the last one: an old link, an edited URL, or cases closed
  // and then Back): move to the last page that exists. Never the "No cases yet" state, which would leave the
  // user without a pager. While the moved-to page loads, its placeholder (the empty page) shows as loading.
  const emptyPage = casesQuery.isSuccess && items.length === 0 && total > 0 && page > 1;
  const strandedPage = emptyPage && !casesQuery.isPlaceholderData ? page : null;
  useEffect(() => {
    if (strandedPage === null) return;
    const target = strandedPage > pageCount ? pageCount : 1;
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (target > 1) next.set('page', String(target));
        else next.delete('page');
        return next;
      },
      { replace: true },
    );
  }, [strandedPage, pageCount, setSearchParams]);

  const clearFilters = (): void => {
    setSearchInput('');
    applySearch.cancel();
    updateParams({ q: null, status: null, page: null });
  };

  return (
    <>
      <PageHeader
        title={t('title')}
        description={t('subtitle')}
        actions={
          canCreate ? (
            <Button leftSection={<IconPlus size={16} />} onClick={createModal.open}>
              {t('new_case')}
            </Button>
          ) : undefined
        }
      />

      <SearchAllCases />

      <Card>
        <Stack gap="md">
          <Group gap="sm" wrap="wrap" align="flex-end">
            <TextInput
              style={{ flex: '1 1 280px' }}
              aria-label={t('list.search_label')}
              placeholder={t('list.search_placeholder')}
              leftSection={<IconSearch size={16} aria-hidden="true" />}
              value={searchInput}
              maxLength={MAX_QUERY_LENGTH}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setSearchInput(value);
                applySearch(value);
              }}
              type="search"
            />
            <SegmentedControl
              aria-label={t('list.status_filter')}
              value={status}
              onChange={(value) => updateParams({ status: value === 'open' ? null : value, page: null })}
              data={[
                { value: 'open', label: t('common:status.open') },
                { value: 'closed', label: t('common:status.closed') },
                { value: 'archived', label: t('common:status.archived') },
                { value: 'all', label: t('list.status_all') },
              ]}
            />
          </Group>

          {(casesQuery.isPending || emptyPage) && <LoadingState />}
          {casesQuery.isError && <ErrorAlert error={casesQuery.error} onRetry={() => void casesQuery.refetch()} />}
          {casesQuery.isSuccess && items.length === 0 && !emptyPage && (
            <EmptyState
              framed={false}
              icon={<IconBriefcase size={28} stroke={1.5} />}
              title={filtered ? t('list.no_results') : t(canCreate ? 'empty' : 'empty_no_create')}
              description={filtered ? t('list.no_results_hint') : undefined}
              action={
                filtered ? (
                  <Button variant="light" onClick={clearFilters}>
                    {t('list.clear_filters')}
                  </Button>
                ) : canCreate ? (
                  <Button leftSection={<IconPlus size={16} />} onClick={createModal.open}>
                    {t('new_case')}
                  </Button>
                ) : undefined
              }
            />
          )}
          {items.length > 0 && (
            <>
              <CasesTable cases={items} />
              <Group justify="space-between" wrap="wrap">
                <Text size="sm" c="dimmed">
                  {t('list.total', { count: total })}
                </Text>
                {pageCount > 1 && (
                  <Pagination
                    total={pageCount}
                    value={Math.min(page, pageCount)}
                    onChange={(value) => updateParams({ page: value > 1 ? String(value) : null })}
                    aria-label={t('list.pagination')}
                    size="sm"
                  />
                )}
              </Group>
            </>
          )}
        </Stack>
      </Card>

      {canCreate && <CreateCaseModal opened={createOpened} onClose={createModal.close} />}
    </>
  );
}
