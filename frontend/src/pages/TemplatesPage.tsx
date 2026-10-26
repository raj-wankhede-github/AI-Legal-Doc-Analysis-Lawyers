import { Alert, Button, Group, NativeSelect, Paper, SimpleGrid, Stack, Switch, Text } from '@mantine/core';
import { IconFilterOff, IconInfoCircle, IconPlus, IconTemplate } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router';
import { useTemplates } from '../api/templates';
import type { TaxonomyKind } from '../api/types';
import { useAuth } from '../auth/context';
import { EmptyState, ErrorAlert, LoadingState, PageHeader } from '../components';
import { TaxonomySelect } from '../features/templates/TaxonomySelect';
import { TemplatesTable } from '../features/templates/TemplatesTable';
import { filtersFromSearch, showsTemplateLanguages } from '../features/templates/templateModel';

const FILTER_KINDS: readonly TaxonomyKind[] = ['case_type', 'procedural_stage', 'objective'];

/** `/templates`: firm templates. Admins manage them; other users get a read-only list. */
export default function TemplatesPage() {
  const { t } = useTranslation('templates');
  const { isAdmin, me } = useAuth();
  const firm = me?.firm;
  const [searchParams, setSearchParams] = useSearchParams();
  const filters = filtersFromSearch(searchParams);
  const includeInactive = isAdmin && !!filters.include_inactive;
  const query = useTemplates({ ...filters, include_inactive: includeInactive });
  const hasFilters = FILTER_KINDS.some((kind) => !!filters[kind]) || !!filters.language || includeInactive;
  // The drafts' language: shown for firms with several output languages (India), or with a filter set.
  const showLanguage = showsTemplateLanguages(firm, query.data) || !!filters.language;
  const languageOptions = [...new Set([...(firm?.output_languages ?? []), ...(filters.language ? [filters.language] : [])])];

  const setParam = (name: string, value: string | null): void => {
    setSearchParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value) next.set(name, value);
        else next.delete(name);
        return next;
      },
      { replace: true },
    );
  };

  return (
    <>
      <PageHeader
        title={t('title')}
        description={t('subtitle')}
        actions={
          isAdmin ? (
            <Button component={Link} to="/templates/new" leftSection={<IconPlus size={16} />}>
              {t('new_template')}
            </Button>
          ) : undefined
        }
      />
      <Stack gap="md">
        {!isAdmin && (
          <Alert role="note" color="gray" variant="light" icon={<IconInfoCircle size={18} />} data-testid="templates-read-only">
            {t('list.read_only')}
          </Alert>
        )}
        <Paper withBorder p="md">
          <Stack gap="sm">
            <SimpleGrid cols={{ base: 1, sm: showLanguage ? 4 : 3 }} spacing="sm">
              {FILTER_KINDS.map((kind) => (
                <TaxonomySelect
                  key={kind}
                  kind={kind}
                  label={t(`fields.${kind}`)}
                  emptyLabel={t('list.any')}
                  value={filters[kind] ?? ''}
                  onChange={(value) => setParam(kind, value || null)}
                />
              ))}
              {showLanguage && (
                <NativeSelect
                  label={t('list.language')}
                  value={filters.language ?? ''}
                  onChange={(event) => setParam('language', event.currentTarget.value || null)}
                  data={[
                    { value: '', label: t('list.any_language') },
                    ...languageOptions.map((code) => ({
                      value: code,
                      label: t(`languages.${code}`, { defaultValue: code }),
                    })),
                  ]}
                  data-testid="template-language-filter"
                />
              )}
            </SimpleGrid>
            <Group justify="space-between" wrap="wrap" gap="sm">
              <Text size="xs" c="dimmed">
                {t('list.filter_hint')}
              </Text>
              <Group gap="md">
                {isAdmin && (
                  <Switch
                    label={t('list.include_inactive')}
                    checked={includeInactive}
                    onChange={(event) => setParam('inactive', event.currentTarget.checked ? '1' : null)}
                  />
                )}
                {hasFilters && (
                  <Button
                    variant="subtle"
                    size="xs"
                    leftSection={<IconFilterOff size={14} />}
                    onClick={() => setSearchParams(new URLSearchParams(), { replace: true })}
                  >
                    {t('list.clear_filters')}
                  </Button>
                )}
              </Group>
            </Group>
          </Stack>
        </Paper>

        {query.isPending ? (
          <LoadingState />
        ) : query.isError ? (
          <ErrorAlert error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data.length === 0 ? (
          <EmptyState
            icon={<IconTemplate size={28} stroke={1.5} />}
            title={hasFilters ? t('list.no_match') : t('empty')}
            action={
              isAdmin && !hasFilters ? (
                <Button component={Link} to="/templates/new" leftSection={<IconPlus size={16} />}>
                  {t('new_template')}
                </Button>
              ) : undefined
            }
          />
        ) : (
          <TemplatesTable templates={query.data} showLanguage={showLanguage} />
        )}
      </Stack>
    </>
  );
}
