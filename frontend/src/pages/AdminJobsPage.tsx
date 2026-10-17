import { Box, Card, Group, Loader, Pagination, Skeleton, Stack, Tabs, Text } from '@mantine/core';
import { IconListCheck } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { JOB_STATUSES, useAdminJobs, type JobStatus } from '../api/admin';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { PageHeader } from '../components/PageHeader';
import { isJobStatus, JOBS_PAGE_SIZE } from '../features/admin/adminUtils';
import { JobsTable } from '../features/admin/JobsTable';

const ALL = 'all';

/** `/admin/jobs`: background jobs filtered by status (`?status=&page=`), retry for failed ones. */
export default function AdminJobsPage() {
  const { t } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawStatus = searchParams.get('status');
  const status: JobStatus | undefined = isJobStatus(rawStatus) ? rawStatus : undefined;
  const rawPage = Number(searchParams.get('page'));
  const page = Number.isInteger(rawPage) && rawPage > 1 && rawPage < 100_000 ? rawPage : 1;
  const jobs = useAdminJobs({ status, limit: JOBS_PAGE_SIZE, offset: (page - 1) * JOBS_PAGE_SIZE });

  const update = (nextStatus: JobStatus | undefined, nextPage = 1): void => {
    const params = new URLSearchParams();
    if (nextStatus) params.set('status', nextStatus);
    if (nextPage > 1) params.set('page', String(nextPage));
    setSearchParams(params, { replace: true });
  };

  const total = jobs.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / JOBS_PAGE_SIZE));
  const polling = jobs.data?.items.some((job) => job.status === 'queued' || job.status === 'running') ?? false;

  return (
    <>
      <PageHeader title={t('jobs.title')} description={t('jobs.subtitle')} />
      <Stack gap="md">
        <Tabs
          value={status ?? ALL}
          onChange={(value) => update(isJobStatus(value) ? value : undefined)}
          variant="pills"
          radius="md"
        >
          <Tabs.List aria-label={t('jobs.tabs.label')}>
            <Tabs.Tab value={ALL}>{t('jobs.tabs.all')}</Tabs.Tab>
            {JOB_STATUSES.map((value) => (
              <Tabs.Tab key={value} value={value}>
                {t(`jobs.tabs.${value}`)}
              </Tabs.Tab>
            ))}
          </Tabs.List>
        </Tabs>
        {jobs.isError && (
          <ErrorAlert error={jobs.error} title={t('jobs.load_error')} onRetry={() => void jobs.refetch()} />
        )}
        {jobs.isPending && (
          <Stack gap="xs" data-testid="jobs-loading">
            <Skeleton height={40} />
            <Skeleton height={40} />
          </Stack>
        )}
        {jobs.data &&
          (jobs.data.items.length === 0 ? (
            <EmptyState icon={<IconListCheck size={28} stroke={1.5} />} title={t('jobs.empty')} />
          ) : (
            <Card padding="sm">
              <Stack gap="sm">
                <JobsTable jobs={jobs.data.items} />
                <Group justify="space-between" wrap="wrap" px="xs">
                  <Group gap="xs">
                    <Text size="sm" c="dimmed">
                      {tc('pagination.total', { count: total })}
                    </Text>
                    {jobs.isFetching && <Loader size="xs" aria-hidden="true" />}
                  </Group>
                  {pageCount > 1 && (
                    <Box component="nav" aria-label={t('jobs.pagination')}>
                      <Pagination
                        total={pageCount}
                        value={Math.min(page, pageCount)}
                        onChange={(value) => update(status, value)}
                        size="sm"
                      />
                    </Box>
                  )}
                </Group>
                {polling && (
                  <Text size="xs" c="dimmed" px="xs">
                    {t('jobs.polling')}
                  </Text>
                )}
              </Stack>
            </Card>
          ))}
      </Stack>
    </>
  );
}
