import { Button, Card, Group, Pagination, SegmentedControl, Select, Stack, Text, TextInput } from '@mantine/core';
import { useDebouncedCallback, useDisclosure } from '@mantine/hooks';
import { IconBriefcase, IconPlus, IconSearch } from '@tabler/icons-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { useFirm } from '../api/auth';
import {
  defaultSortOrder,
  isCaseSort,
  isCaseStatus,
  useCases,
  type CaseSort,
  type CaseStatus,
  type SortOrder,
} from '../api/cases';
import { hasHearingDiary } from '../api/hearings';
import { hasFirmRole, useAuth } from '../auth/context';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { PageHeader } from '../components/PageHeader';
import { useTaxonomyFilterOptions, type SelectOption } from '../features/cases/caseQueries';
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

/** `?sort=`: a known sort key (`next_hearing` only where the column is shown), else the default `updated`. */
function parseSort(raw: string | null, withHearings: boolean): CaseSort {
  if (!isCaseSort(raw) || (raw === 'next_hearing' && !withHearings)) return 'updated';
  return raw;
}

function parseOrder(raw: string | null, sort: CaseSort): SortOrder {
  return raw === 'asc' || raw === 'desc' ? raw : defaultSortOrder(sort);
}

/** The filter's options, plus the key in the address when it is not one of them (it still filters the list). */
function withValue(options: SelectOption[], value: string | null): SelectOption[] {
  return value === null || options.some((option) => option.value === value) ? options : [...options, { value, label: value }];
}

/** `?case_type=` and `?stage=`: a taxonomy key (the server's pattern), else no filter. */
function parseKey(raw: string | null): string | null {
  return raw && /^[a-z0-9][a-z0-9_]{0,63}$/.test(raw) ? raw : null;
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

  const withHearings = hasHearingDiary(useFirm());
  const status = parseStatus(searchParams.get('status'));
  const q = (searchParams.get('q') ?? '').slice(0, MAX_QUERY_LENGTH);
  const page = parsePage(searchParams.get('page'));
  const caseType = parseKey(searchParams.get('case_type'));
  const stage = parseKey(searchParams.get('stage'));
  const sort = parseSort(searchParams.get('sort'), withHearings);
  const order = parseOrder(searchParams.get('order'), sort);
  const inactiveLabel = useCallback((label: string) => t('form.inactive_option', { key: label }), [t]);
  const filterOptions = useTaxonomyFilterOptions(inactiveLabel);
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
    case_type: caseType ?? undefined,
    stage: stage ?? undefined,
    // The defaults (last change, newest first) are not sent, as before the sort existed.
    sort: sort === 'updated' ? undefined : sort,
    order: order === defaultSortOrder(sort) ? undefined : order,
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  });

  const items = casesQuery.data?.items ?? [];
  const total = casesQuery.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const filtered = q !== '' || status !== 'open' || caseType !== null || stage !== null;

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
    updateParams({ q: null, status: null, case_type: null, stage: null, page: null });
  };

  // A header sorts by its column; the current column's header turns the order around.
  const sortBy = (key: CaseSort): void => {
    const nextOrder = key === sort ? (order === 'asc' ? 'desc' : 'asc') : defaultSortOrder(key);
    updateParams({
      sort: key === 'updated' ? null : key,
      order: nextOrder === defaultSortOrder(key) ? null : nextOrder,
      page: null,
    });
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
            <Select
              w={220}
              aria-label={t('list.case_type_filter')}
              placeholder={t('list.case_type_all')}
              data={withValue(filterOptions.caseTypes, caseType)}
              value={caseType}
              onChange={(value) => updateParams({ case_type: value, page: null })}
              clearable
              searchable
            />
            <Select
              w={220}
              aria-label={t('list.stage_filter')}
              placeholder={t('list.stage_all')}
              data={withValue(filterOptions.stages, stage)}
              value={stage}
              onChange={(value) => updateParams({ stage: value, page: null })}
              clearable
              searchable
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
              <CasesTable cases={items} sort={{ key: sort, order }} onSort={sortBy} />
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
