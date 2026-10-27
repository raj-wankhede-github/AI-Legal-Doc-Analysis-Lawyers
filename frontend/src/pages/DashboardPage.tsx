import { Anchor, Button, Card, Group, SimpleGrid, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { IconArrowRight, IconBriefcase, IconFiles, IconPlus } from '@tabler/icons-react';
import { useMemo, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useMyOpenCases } from '../api/cases';
import { hasFirmRole, useAuth } from '../auth/context';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { PageHeader } from '../components/PageHeader';
import { AiCostTile } from '../features/cases/AiCostTile';
import { CaseCard } from '../features/cases/CaseCard';
import { greetingKey, sortByUpdatedDesc } from '../features/cases/caseUtils';
import { CreateCaseModal } from '../features/cases/CreateCaseModal';
import { useFormatters } from '../i18n/format';

const VISIBLE_CASES = 9;

function StatTile({ label, value, icon }: { label: string; value: string; icon: ReactNode }) {
  return (
    <Card>
      <Group justify="space-between" wrap="nowrap" align="flex-start">
        <Stack gap={6}>
          <Text size="sm" c="dimmed" fw={500}>
            {label}
          </Text>
          <Text fz={28} fw={700} lh={1.1}>
            {value}
          </Text>
        </Stack>
        <ThemeIcon variant="light" color="navy" radius="md">
          {icon}
        </ThemeIcon>
      </Group>
    </Card>
  );
}

/** `/` — greeting, the user's open cases, quick "Új ügy" and (admins) this month's AI cost. */
export default function DashboardPage() {
  const { t } = useTranslation('cases');
  const format = useFormatters();
  const { me } = useAuth();
  const canCreate = hasFirmRole(me, ['admin', 'lawyer']);
  const [createOpened, createModal] = useDisclosure(false);
  // All of the user's open cases (`?mine=true`: an admin's own, not every firm case), every page of them, so
  // the tiles count all of them, not only the first page.
  const casesQuery = useMyOpenCases();

  const myCases = useMemo(
    () => sortByUpdatedDesc((casesQuery.data?.items ?? []).filter((item) => item.my_role !== null)),
    [casesQuery.data],
  );
  // The server's count (exact past the page cap), unless the answer held cases of others (a server that
  // ignored `mine`): then only the user's own are counted.
  const listing = casesQuery.data;
  const openCaseTotal = listing && listing.items.length === myCases.length ? listing.total : myCases.length;
  const documentTotal = myCases.reduce((sum, item) => sum + (item.document_count || 0), 0);

  return (
    <>
      <PageHeader
        title={t('common:dashboard.title')}
        description={me ? t(`dashboard.${greetingKey()}`, { name: me.full_name }) : undefined}
        actions={
          canCreate ? (
            <Button leftSection={<IconPlus size={16} />} onClick={createModal.open}>
              {t('new_case')}
            </Button>
          ) : undefined
        }
      />

      <Stack gap="xl">
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
          <StatTile
            label={t('dashboard.stats.open_cases')}
            value={casesQuery.isSuccess ? format.number(openCaseTotal) : '–'}
            icon={<IconBriefcase size={18} aria-hidden="true" />}
          />
          <StatTile
            label={t('dashboard.stats.documents')}
            value={casesQuery.isSuccess ? format.number(documentTotal) : '–'}
            icon={<IconFiles size={18} aria-hidden="true" />}
          />
          <AiCostTile />
        </SimpleGrid>

        <Stack gap="md" component="section" aria-labelledby="dashboard-open-cases">
          <Group justify="space-between" align="center">
            <Title order={3} id="dashboard-open-cases">
              {t('dashboard.my_open_cases')}
            </Title>
            <Anchor component={Link} to="/cases" size="sm">
              <Group gap={4}>
                {t('dashboard.all_cases')}
                <IconArrowRight size={14} aria-hidden="true" />
              </Group>
            </Anchor>
          </Group>

          {casesQuery.isPending && <LoadingState />}
          {casesQuery.isError && <ErrorAlert error={casesQuery.error} onRetry={() => void casesQuery.refetch()} />}
          {casesQuery.isSuccess && myCases.length === 0 && (
            <EmptyState
              icon={<IconBriefcase size={28} stroke={1.5} />}
              title={t('dashboard.no_open_cases')}
              description={t(canCreate ? 'dashboard.no_open_cases_hint' : 'dashboard.no_open_cases_hint_no_create')}
              action={
                canCreate ? (
                  <Button leftSection={<IconPlus size={16} />} onClick={createModal.open}>
                    {t('new_case')}
                  </Button>
                ) : undefined
              }
            />
          )}
          {myCases.length > 0 && (
            <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }} spacing="md">
              {myCases.slice(0, VISIBLE_CASES).map((item) => (
                <CaseCard key={item.id} item={item} />
              ))}
            </SimpleGrid>
          )}
        </Stack>
      </Stack>

      {canCreate && <CreateCaseModal opened={createOpened} onClose={createModal.close} />}
    </>
  );
}
