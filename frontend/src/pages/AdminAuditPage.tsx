import { Box, Card, Group, Loader, Pagination, Skeleton, Stack, Text } from '@mantine/core';
import { IconClipboardList } from '@tabler/icons-react';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { useAuditLog, type AuditFilters } from '../api/admin';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { PageHeader } from '../components/PageHeader';
import {
  AUDIT_PAGE_SIZE,
  auditSearchParams,
  buildAuditQuery,
  parseAuditSearchParams,
  validateDateRange,
} from '../features/admin/adminUtils';
import { AuditExportLink } from '../features/admin/AuditExportLink';
import { AuditFiltersBar } from '../features/admin/AuditFiltersBar';
import { AuditTable } from '../features/admin/AuditTable';

/**
 * `/admin/audit`: filterable, paginated audit log. Filters live in the URL
 * (`?action=&actor=&from=&to=&page=`) and are validated before they reach the API.
 */
export default function AdminAuditPage() {
  const { t } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const state = useMemo(() => parseAuditSearchParams(searchParams), [searchParams]);
  const rangeError = validateDateRange(state.filters.from ?? '', state.filters.to ?? '');
  const audit = useAuditLog(rangeError ? null : buildAuditQuery(state));

  const update = (filters: AuditFilters, page = 1): void => {
    setSearchParams(auditSearchParams({ filters, page }), { replace: true });
  };

  const total = audit.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / AUDIT_PAGE_SIZE));

  return (
    <>
      <PageHeader
        title={t('audit.title')}
        description={t('audit.subtitle')}
        actions={<AuditExportLink filters={state.filters} enabled={rangeError === null} />}
      />
      <Stack gap="md">
        <AuditFiltersBar filters={state.filters} rangeError={rangeError} onChange={(filters) => update(filters)} />
        {audit.isError && (
          <ErrorAlert error={audit.error} title={t('audit.load_error')} onRetry={() => void audit.refetch()} />
        )}
        {rangeError === null && audit.isPending && (
          <Stack gap="xs" data-testid="audit-loading">
            <Skeleton height={36} />
            <Skeleton height={36} />
            <Skeleton height={36} />
          </Stack>
        )}
        {audit.data &&
          (audit.data.items.length === 0 ? (
            <EmptyState icon={<IconClipboardList size={28} stroke={1.5} />} title={t('audit.empty')} />
          ) : (
            <Card padding="sm">
              <Stack gap="sm">
                <AuditTable items={audit.data.items} />
                <Group justify="space-between" wrap="wrap" px="xs">
                  <Group gap="xs">
                    <Text size="sm" c="dimmed" data-testid="audit-total">
                      {tc('pagination.total', { count: total })}
                    </Text>
                    {audit.isFetching && <Loader size="xs" aria-hidden="true" />}
                  </Group>
                  {pageCount > 1 && (
                    <Box component="nav" aria-label={t('audit.pagination')}>
                      <Pagination
                        total={pageCount}
                        value={Math.min(state.page, pageCount)}
                        onChange={(page) => update(state.filters, page)}
                        size="sm"
                      />
                    </Box>
                  )}
                </Group>
              </Stack>
            </Card>
          ))}
      </Stack>
    </>
  );
}
