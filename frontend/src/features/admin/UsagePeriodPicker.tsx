import { Button, Group, NativeSelect, Stack, Text, TextInput } from '@mantine/core';
import { IconCalendar } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import type { UsagePeriodParams } from '../../api/admin';
import {
  isPeriodPreset,
  MAX_PERIOD_DAYS,
  PERIOD_PRESETS,
  presetPeriod,
  validateDateRange,
  type DateRangeError,
  type PeriodPreset,
} from './adminUtils';

export interface PeriodSelection {
  preset: PeriodPreset;
  period: UsagePeriodParams;
}

export interface UsagePeriodPickerProps {
  value: PeriodSelection;
  onChange: (value: PeriodSelection) => void;
}

/** Preset periods (this month by default) plus a validated custom UTC date range. */
export function UsagePeriodPicker({ value, onChange }: UsagePeriodPickerProps) {
  const { t } = useTranslation('admin');
  const [mode, setMode] = useState<PeriodPreset>(value.preset);
  const [from, setFrom] = useState(value.period.from);
  const [to, setTo] = useState(value.period.to);
  const [error, setError] = useState<DateRangeError | null>(null);

  const selectPreset = (raw: string): void => {
    if (!isPeriodPreset(raw)) return;
    setMode(raw);
    setError(null);
    if (raw === 'custom') {
      setFrom(value.period.from);
      setTo(value.period.to);
      return;
    }
    onChange({ preset: raw, period: presetPeriod(raw) });
  };

  const apply = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    const problem = validateDateRange(from, to, { required: true, maxDays: MAX_PERIOD_DAYS });
    setError(problem);
    if (!problem) onChange({ preset: 'custom', period: { from, to } });
  };

  return (
    <Stack gap={6} data-testid="usage-period-picker">
      <Group gap="sm" align="flex-end" wrap="wrap">
        <NativeSelect
          label={t('usage.period.label')}
          value={mode}
          onChange={(event) => selectPreset(event.currentTarget.value)}
          data={PERIOD_PRESETS.map((preset) => ({ value: preset, label: t(`usage.period.${preset}`) }))}
          leftSection={<IconCalendar size={16} />}
          w={220}
        />
        {mode === 'custom' && (
          <form onSubmit={apply} noValidate aria-label={t('usage.period.custom')}>
            <Group gap="sm" align="flex-end" wrap="wrap">
              <TextInput
                type="date"
                label={t('usage.period.from')}
                value={from}
                onChange={(event) => setFrom(event.currentTarget.value)}
                min="2000-01-01"
                max="2999-12-31"
                w={170}
                error={error !== null}
              />
              <TextInput
                type="date"
                label={t('usage.period.to')}
                value={to}
                onChange={(event) => setTo(event.currentTarget.value)}
                min="2000-01-01"
                max="2999-12-31"
                w={170}
                error={error !== null}
              />
              <Button type="submit" variant="light">
                {t('usage.period.apply')}
              </Button>
            </Group>
          </form>
        )}
      </Group>
      {error && (
        <Text size="sm" c="red" role="alert">
          {t(`usage.period.errors.${error}`)}
        </Text>
      )}
    </Stack>
  );
}
