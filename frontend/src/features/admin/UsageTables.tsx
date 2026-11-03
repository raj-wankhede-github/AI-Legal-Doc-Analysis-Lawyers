import { Anchor, Badge, Button, Card, Code, Group, Stack, Table, Text, Title, Tooltip } from '@mantine/core';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { UsageByCase, UsageByFeature, UsageByUser, UsageCall } from '../../api/admin';
import { StatusBadge } from '../../components/StatusBadge';
import { useFormatters } from '../../i18n/format';
import { useMoney } from '../../i18n/useMoney';
import { formatCost, formatCount, formatLatency, illustrativeModel, toAmount } from './adminUtils';
import { PurposeLabel } from './UsageCharts';

const TOP_ROWS = 10;
const ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;
/**
 * Width below which the recent calls table scrolls sideways instead of wrapping further. Above it the
 * table takes the card's width, so all ten columns fit a 1366 px desktop in every interface language
 * (narrow cell padding). It must stay below the card's content width there (about 1016 px).
 */
const RECENT_CALLS_MIN_WIDTH = 880;

interface BreakdownRow {
  key: string;
  label: ReactNode;
  secondary?: string;
  runs: number;
  cost: number;
}

function BreakdownTable({
  title,
  firstColumn,
  rows,
  emptyText,
  testId,
}: {
  title: string;
  firstColumn: string;
  rows: BreakdownRow[];
  emptyText: string;
  testId: string;
}) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const money = useMoney();
  const [showAll, setShowAll] = useState(false);
  const total = rows.reduce((sum, row) => sum + row.cost, 0);
  const visible = showAll ? rows : rows.slice(0, TOP_ROWS);

  return (
    <Card h="100%" data-testid={testId}>
      <Stack gap="sm">
        <Title order={3} size="h5">
          {title}
        </Title>
        {rows.length === 0 ? (
          <Text size="sm" c="dimmed">
            {emptyText}
          </Text>
        ) : (
          <>
            <Table.ScrollContainer minWidth={420}>
              <Table verticalSpacing={6} fz="sm" aria-label={title}>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>{firstColumn}</Table.Th>
                    <Table.Th ta="right">{t('usage.columns.runs')}</Table.Th>
                    <Table.Th ta="right">{t('usage.columns.cost')}</Table.Th>
                    <Table.Th ta="right">{t('usage.columns.share')}</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {visible.map((row) => (
                    <Table.Tr key={row.key}>
                      <Table.Td>
                        <Stack gap={0}>
                          {row.label}
                          {row.secondary && (
                            <Text size="xs" c="dimmed" style={{ overflowWrap: 'anywhere' }}>
                              {row.secondary}
                            </Text>
                          )}
                        </Stack>
                      </Table.Td>
                      <Table.Td ta="right">{formatCount(row.runs, language)}</Table.Td>
                      <Table.Td ta="right">{formatCost(row.cost, money)}</Table.Td>
                      <Table.Td ta="right">{total > 0 ? `${Math.round((row.cost / total) * 100)}%` : '–'}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
            {rows.length > TOP_ROWS && (
              <Group>
                <Button size="xs" variant="subtle" onClick={() => setShowAll((value) => !value)}>
                  {showAll ? t('usage.show_top') : t('usage.show_all', { count: rows.length })}
                </Button>
              </Group>
            )}
          </>
        )}
      </Stack>
    </Card>
  );
}

export function UsageByUserTable({ items }: { items: UsageByUser[] }) {
  const { t } = useTranslation('admin');
  const rows: BreakdownRow[] = items.map((item, index) => ({
    key: item.user?.id ?? `unknown-${index}`,
    label: (
      <Text size="sm" fw={500} c={item.user ? undefined : 'dimmed'}>
        {item.user?.full_name ?? t('usage.by_user.unknown')}
      </Text>
    ),
    secondary: item.user?.email,
    runs: item.runs,
    cost: toAmount(item.cost_usd) ?? 0,
  }));
  return (
    <BreakdownTable
      title={t('usage.by_user.title')}
      firstColumn={t('usage.by_user.user')}
      rows={rows}
      emptyText={t('usage.by_user.empty')}
      testId="usage-by-user"
    />
  );
}

export function UsageByCaseTable({ items }: { items: UsageByCase[] }) {
  const { t } = useTranslation('admin');
  const rows: BreakdownRow[] = items.map((item, index) => ({
    key: item.case?.id ?? `none-${index}`,
    label: item.case ? (
      <Anchor component={Link} to={`/cases/${encodeURIComponent(item.case.id)}`} size="sm" fw={500}>
        {item.case.title}
      </Anchor>
    ) : (
      <Text size="sm" c="dimmed">
        {t('usage.by_case.unknown')}
      </Text>
    ),
    runs: item.runs,
    cost: toAmount(item.cost_usd) ?? 0,
  }));
  return (
    <BreakdownTable
      title={t('usage.by_case.title')}
      firstColumn={t('usage.by_case.case')}
      rows={rows}
      emptyText={t('usage.by_case.empty')}
      testId="usage-by-case"
    />
  );
}

/** Share of calls, as a whole percent (`–` without calls); a share above 0 never shows as 0%. */
function truncatedShare(truncated: number, runs: number): string {
  if (runs <= 0) return '–';
  const percent = (truncated / runs) * 100;
  return `${truncated > 0 && percent < 1 ? '<1' : Math.round(percent)}%`;
}

/**
 * Calls per AI feature that were cut off at the feature's output cap (status `truncated`): they are charged
 * but give no result, so a rising share means the cap or the effort of that feature should change.
 */
export function UsageByFeatureTable({ items }: { items: UsageByFeature[] }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const title = t('usage.by_feature.title');
  return (
    <Card data-testid="usage-by-feature">
      <Stack gap="sm">
        <Stack gap={2}>
          <Title order={3} size="h5">
            {title}
          </Title>
          <Text size="xs" c="dimmed">
            {t('usage.by_feature.hint')}
          </Text>
        </Stack>
        {items.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('usage.by_feature.empty')}
          </Text>
        ) : (
          <Table.ScrollContainer minWidth={420}>
            <Table verticalSpacing={6} fz="sm" aria-label={title}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('usage.by_feature.feature')}</Table.Th>
                  <Table.Th ta="right">{t('usage.columns.runs')}</Table.Th>
                  <Table.Th ta="right">{t('usage.by_feature.truncated')}</Table.Th>
                  <Table.Th ta="right">{t('usage.by_feature.share')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {items.map((item) => (
                  <Table.Tr key={item.feature} data-testid="usage-feature-row" data-feature={item.feature}>
                    <Table.Td>{t(`ai_models.features.${item.feature}.title`, { defaultValue: item.feature })}</Table.Td>
                    <Table.Td ta="right">{formatCount(item.runs, language)}</Table.Td>
                    <Table.Td ta="right">{formatCount(item.truncated, language)}</Table.Td>
                    <Table.Td ta="right">{truncatedShare(item.truncated, item.runs)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>
    </Card>
  );
}

function ErrorCodeCell({ code }: { code: string | null }) {
  const { t } = useTranslation();
  if (!code) return <Text size="sm" c="dimmed">–</Text>;
  const valid = ERROR_CODE_PATTERN.test(code);
  return (
    <Tooltip label={valid ? t(`errors:${code}`, { defaultValue: code }) : code}>
      <Code fz="xs" c="red.7" data-testid="usage-error-code">
        {code}
      </Code>
    </Tooltip>
  );
}

/** The model of a call; the demo seed's illustrative rows say so in the UI language. */
function ModelName({ model }: { model: string }) {
  const { t } = useTranslation('admin');
  const illustrative = illustrativeModel(model);
  return <>{illustrative === null ? model : t('usage.recent.illustrative_model', { model: illustrative })}</>;
}

/** The last AI calls of the period with status badges and error codes. */
export function RecentCallsTable({ calls }: { calls: UsageCall[] }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const money = useMoney();
  const format = useFormatters();

  return (
    <Card data-testid="usage-recent">
      <Stack gap="sm">
        <Stack gap={2}>
          <Title order={3} size="h5">
            {t('usage.recent.title')}
          </Title>
          <Text size="xs" c="dimmed">
            {t('usage.recent.subtitle')}
          </Text>
        </Stack>
        {calls.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('usage.recent.empty')}
          </Text>
        ) : (
          // On narrower screens the sideways scrollbar stays visible (not only on hover), so the cut-off
          // columns are discoverable.
          <Table.ScrollContainer
            minWidth={RECENT_CALLS_MIN_WIDTH}
            scrollAreaProps={{ type: 'auto' }}
            data-testid="usage-recent-scroll"
          >
            <Table verticalSpacing={6} horizontalSpacing={8} fz="sm" aria-label={t('usage.recent.table_label')}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('usage.recent.columns.time')}</Table.Th>
                  <Table.Th>{t('usage.recent.columns.purpose')}</Table.Th>
                  <Table.Th>{t('usage.recent.columns.user')}</Table.Th>
                  <Table.Th>{t('usage.recent.columns.case')}</Table.Th>
                  <Table.Th>{t('usage.recent.columns.model')}</Table.Th>
                  <Table.Th>{t('usage.recent.columns.status')}</Table.Th>
                  <Table.Th ta="right">{t('usage.recent.columns.tokens')}</Table.Th>
                  <Table.Th ta="right">{t('usage.recent.columns.cache')}</Table.Th>
                  <Table.Th ta="right">{t('usage.recent.columns.cost')}</Table.Th>
                  <Table.Th ta="right">{t('usage.recent.columns.latency')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {calls.map((call) => (
                  <Table.Tr key={call.id} data-testid="usage-call-row" data-status={call.status}>
                    <Table.Td style={{ whiteSpace: 'nowrap' }}>{format.dateTime(call.created_at)}</Table.Td>
                    <Table.Td>
                      <Group gap={6} wrap="nowrap">
                        <PurposeLabel purpose={call.purpose} />
                        {call.batch && (
                          <Tooltip label={t('usage.recent.batch_hint')} multiline w={260}>
                            <Badge size="xs" variant="light" color="grape" data-testid="usage-call-batch">
                              {t('usage.recent.batch')}
                            </Badge>
                          </Tooltip>
                        )}
                      </Group>
                    </Table.Td>
                    <Table.Td>{call.user?.full_name ?? t('usage.recent.system_user')}</Table.Td>
                    <Table.Td>
                      {call.case ? (
                        <Anchor component={Link} to={`/cases/${encodeURIComponent(call.case.id)}`} size="sm">
                          {call.case.title}
                        </Anchor>
                      ) : (
                        '–'
                      )}
                    </Table.Td>
                    <Table.Td>
                      <Text size="xs" ff="monospace">
                        <ModelName model={call.model} />
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Group gap={6} wrap="nowrap">
                        <StatusBadge status={call.status} size="sm" />
                        {call.status !== 'ok' && <ErrorCodeCell code={call.error_code} />}
                      </Group>
                    </Table.Td>
                    <Table.Td ta="right" style={{ whiteSpace: 'nowrap' }}>
                      {formatCount(call.input_tokens, language)} / {formatCount(call.output_tokens, language)}
                    </Table.Td>
                    <Table.Td ta="right">{formatCount(call.cache_read_input_tokens ?? 0, language)}</Table.Td>
                    <Table.Td ta="right">{formatCost(call.cost_usd, money)}</Table.Td>
                    <Table.Td ta="right">{formatLatency(call.latency_ms, language)}</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Stack>
    </Card>
  );
}
