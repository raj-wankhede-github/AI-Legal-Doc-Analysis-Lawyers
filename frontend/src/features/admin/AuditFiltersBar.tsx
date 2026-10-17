import { Button, Card, Group, Select, Stack, Text, TextInput } from '@mantine/core';
import { IconFilterOff } from '@tabler/icons-react';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { useAdminUsers, type AuditFilters } from '../../api/admin';
import { AUDIT_ACTION_PREFIXES, isIsoDate, type DateRangeError } from './adminUtils';

export interface AuditFiltersBarProps {
  filters: AuditFilters;
  rangeError: DateRangeError | null;
  onChange: (filters: AuditFilters) => void;
}

function prefixKey(prefix: string): string {
  return prefix.replace(/\.$/, '');
}

/**
 * Audit log filters: action prefix, actor (all firm users, including deactivated ones — their
 * history matters most in investigations) and an inclusive UTC date range.
 */
export function AuditFiltersBar({ filters, rangeError, onChange }: AuditFiltersBarProps) {
  const { t } = useTranslation('admin');
  const users = useAdminUsers();

  const actionOptions = useMemo(() => {
    const options: { value: string; label: string }[] = AUDIT_ACTION_PREFIXES.map((prefix) => ({
      value: prefix,
      label: `${t(`audit.prefixes.${prefixKey(prefix)}`)} (${prefix})`,
    }));
    // A deep link may carry a more specific prefix (e.g. `auth.login.`); keep it selectable.
    if (filters.action && !options.some((option) => option.value === filters.action)) {
      options.push({ value: filters.action, label: filters.action });
    }
    return options;
  }, [filters.action, t]);

  const actorOptions = useMemo(
    () =>
      (users.data ?? [])
        .slice()
        .sort((a, b) => a.full_name.localeCompare(b.full_name))
        .map((user) => ({
          value: user.id,
          label: `${user.full_name} (${user.email})${user.is_active ? '' : ` ${t('audit.filters.inactive_suffix')}`}`,
        })),
    [users.data, t],
  );

  const setDate = (field: 'from' | 'to', value: string): void => {
    const next = { ...filters };
    if (value === '') delete next[field];
    else if (isIsoDate(value)) next[field] = value;
    else return;
    onChange(next);
  };

  const hasFilters = Boolean(filters.action || filters.actor_id || filters.from || filters.to);

  return (
    <Card padding="md" data-testid="audit-filters">
      <Stack gap={6}>
        <Group align="flex-end" gap="sm" wrap="wrap" role="search" aria-label={t('audit.filters.label')}>
          <Select
            label={t('audit.filters.action')}
            placeholder={t('audit.filters.action_placeholder')}
            data={actionOptions}
            value={filters.action ?? null}
            onChange={(value) => onChange({ ...filters, action: value ?? undefined })}
            clearable
            allowDeselect
            w={280}
            comboboxProps={{ withinPortal: true }}
          />
          <Select
            label={t('audit.filters.actor')}
            placeholder={t('audit.filters.actor_placeholder')}
            data={actorOptions}
            value={filters.actor_id ?? null}
            onChange={(value) => onChange({ ...filters, actor_id: value ?? undefined })}
            searchable
            clearable
            allowDeselect
            disabled={users.isPending && !users.data}
            w={300}
            comboboxProps={{ withinPortal: true }}
          />
          <TextInput
            type="date"
            label={t('audit.filters.from')}
            value={filters.from ?? ''}
            onChange={(event) => setDate('from', event.currentTarget.value)}
            min="2000-01-01"
            max="2999-12-31"
            w={170}
            error={rangeError !== null}
          />
          <TextInput
            type="date"
            label={t('audit.filters.to')}
            value={filters.to ?? ''}
            onChange={(event) => setDate('to', event.currentTarget.value)}
            min="2000-01-01"
            max="2999-12-31"
            w={170}
            error={rangeError !== null}
          />
          <Button
            variant="subtle"
            color="gray"
            leftSection={<IconFilterOff size={16} />}
            onClick={() => onChange({})}
            disabled={!hasFilters}
          >
            {t('audit.filters.clear')}
          </Button>
        </Group>
        {rangeError ? (
          <Text size="sm" c="red" role="alert">
            {t(`audit.filters.range_errors.${rangeError}`)}
          </Text>
        ) : (
          <Text size="xs" c="dimmed">
            {t('audit.filters.utc_hint')}
          </Text>
        )}
      </Stack>
    </Card>
  );
}
