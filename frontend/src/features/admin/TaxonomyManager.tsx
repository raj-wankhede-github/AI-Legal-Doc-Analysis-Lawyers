import {
  ActionIcon,
  Badge,
  Button,
  Card,
  Code,
  Group,
  Modal,
  NumberInput,
  Paper,
  Skeleton,
  Stack,
  Switch,
  Table,
  Tabs,
  Text,
  TextInput,
  Title,
  Tooltip,
} from '@mantine/core';
import { IconCategory, IconPencil, IconPlus } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import {
  useAdminTaxonomy,
  useCreateTaxonomyItem,
  useUpdateTaxonomyItem,
  type AdminTaxonomyItem,
  type UpdateTaxonomyItemRequest,
} from '../../api/admin';
import { taxonomyLabel } from '../../api/auth';
import { isApiError } from '../../api/client';
import type { TaxonomyKind } from '../../api/types';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess, useNotifyError } from '../../components/notify';
import {
  cleanLabel,
  fieldErrors,
  isValidTaxonomyLabel,
  suggestTaxonomyKey,
  TAXONOMY_KEY_PATTERN,
  TAXONOMY_KINDS,
  TAXONOMY_LABEL_MAX,
  TAXONOMY_SORT_MAX,
} from './adminUtils';

type FieldName = 'key' | 'label_hu' | 'label_en' | 'sort_order';

/** Maps server validation / conflict errors onto form fields; the rest is shown as an alert. */
function serverFieldErrors(error: unknown): Partial<Record<FieldName, 'key_invalid' | 'label_invalid' | 'sort_invalid' | 'key_exists'>> {
  if (!isApiError(error)) return {};
  if (error.code === 'taxonomy_key_exists') return { key: 'key_exists' };
  if (error.code !== 'validation_error') return {};
  const fields = fieldErrors(error.details);
  const result: Partial<Record<FieldName, 'key_invalid' | 'label_invalid' | 'sort_invalid' | 'key_exists'>> = {};
  if (fields['key']) result.key = 'key_invalid';
  if (fields['label_hu']) result.label_hu = 'label_invalid';
  if (fields['label_en']) result.label_en = 'label_invalid';
  if (fields['sort_order']) result.sort_order = 'sort_invalid';
  return result;
}

function useFieldErrorText(): (code: string | undefined) => string | undefined {
  const { t } = useTranslation('admin');
  return (code) => {
    if (!code) return undefined;
    if (code === 'key_exists') return t('errors:taxonomy_key_exists');
    return t(`taxonomy.errors.${code}`);
  };
}

function isValidSortOrder(value: number | string): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= TAXONOMY_SORT_MAX;
}

// ---------------------------------------------------------------------------------------------
// Add
// ---------------------------------------------------------------------------------------------

function AddItemForm({ kind, nextSortOrder }: { kind: TaxonomyKind; nextSortOrder: number }) {
  const { t, i18n } = useTranslation('admin');
  const errorText = useFieldErrorText();
  const create = useCreateTaxonomyItem();
  const [key, setKey] = useState('');
  const [keyTouched, setKeyTouched] = useState(false);
  const [labelHu, setLabelHu] = useState('');
  const [labelEn, setLabelEn] = useState('');
  const [submitted, setSubmitted] = useState(false);

  const keyOk = TAXONOMY_KEY_PATTERN.test(key);
  const huOk = isValidTaxonomyLabel(labelHu);
  const enOk = isValidTaxonomyLabel(labelEn);
  const server = serverFieldErrors(create.error);
  const hasFieldError = Object.keys(server).length > 0;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!keyOk || !huOk || !enOk || create.isPending) return;
    const labels = { label_hu: cleanLabel(labelHu), label_en: cleanLabel(labelEn) };
    try {
      await create.mutateAsync({
        kind,
        key,
        ...labels,
        sort_order: Math.min(nextSortOrder, TAXONOMY_SORT_MAX),
      });
      // The notification is interface text: the label in the UI language (English unless it is Hungarian).
      const label = taxonomyLabel(labels, i18n.resolvedLanguage ?? i18n.language);
      notifySuccess(i18n.t('admin:taxonomy.added', { label }));
      create.reset();
      setKey('');
      setKeyTouched(false);
      setLabelHu('');
      setLabelEn('');
      setSubmitted(false);
    } catch {
      // Field errors / alert below.
    }
  };

  return (
    <Paper withBorder p="md" radius="md">
      <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('taxonomy.add_title')}>
        <Stack gap="sm">
          <Text size="sm" fw={600}>
            {t('taxonomy.add_title')}
          </Text>
          <Group align="flex-start" gap="sm" wrap="wrap">
            <TextInput
              label={t('taxonomy.columns.label_hu')}
              value={labelHu}
              maxLength={TAXONOMY_LABEL_MAX + 20}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setLabelHu(value);
                if (!keyTouched) setKey(suggestTaxonomyKey(value));
              }}
              error={errorText(server.label_hu ?? (submitted && !huOk ? 'label_invalid' : undefined))}
              style={{ flex: '1 1 200px' }}
            />
            <TextInput
              label={t('taxonomy.columns.label_en')}
              value={labelEn}
              maxLength={TAXONOMY_LABEL_MAX + 20}
              onChange={(event) => setLabelEn(event.currentTarget.value)}
              error={errorText(server.label_en ?? (submitted && !enOk ? 'label_invalid' : undefined))}
              style={{ flex: '1 1 200px' }}
            />
            <TextInput
              label={t('taxonomy.columns.key')}
              description={t('taxonomy.key_help')}
              value={key}
              maxLength={40}
              onChange={(event) => {
                setKeyTouched(true);
                setKey(event.currentTarget.value.toLowerCase());
              }}
              error={errorText(server.key ?? (submitted && !keyOk ? 'key_invalid' : undefined))}
              styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)' } }}
              style={{ flex: '1 1 220px' }}
            />
          </Group>
          {!hasFieldError && <ErrorAlert error={create.error} />}
          <Group justify="flex-end">
            <Button type="submit" loading={create.isPending} leftSection={<IconPlus size={16} />}>
              {t('taxonomy.add')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Paper>
  );
}

// ---------------------------------------------------------------------------------------------
// Edit
// ---------------------------------------------------------------------------------------------

function EditItemForm({ item, onDone }: { item: AdminTaxonomyItem; onDone: () => void }) {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const errorText = useFieldErrorText();
  const update = useUpdateTaxonomyItem();
  const [labelHu, setLabelHu] = useState(item.label_hu);
  const [labelEn, setLabelEn] = useState(item.label_en);
  const [sortOrder, setSortOrder] = useState<number | string>(item.sort_order);
  const [submitted, setSubmitted] = useState(false);

  const huOk = isValidTaxonomyLabel(labelHu);
  const enOk = isValidTaxonomyLabel(labelEn);
  const sortOk = isValidSortOrder(sortOrder);
  const server = serverFieldErrors(update.error);
  const hasFieldError = Object.keys(server).length > 0;

  const body: UpdateTaxonomyItemRequest = {};
  if (cleanLabel(labelHu) !== item.label_hu) body.label_hu = cleanLabel(labelHu);
  if (cleanLabel(labelEn) !== item.label_en) body.label_en = cleanLabel(labelEn);
  if (sortOk && sortOrder !== item.sort_order) body.sort_order = sortOrder;
  const dirty = Object.keys(body).length > 0;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!huOk || !enOk || !sortOk || update.isPending) return;
    if (!dirty) {
      onDone();
      return;
    }
    try {
      await update.mutateAsync({ itemId: item.id, body });
      notifySuccess(i18n.t('admin:taxonomy.updated'));
      onDone();
    } catch {
      // Field errors / alert below.
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate>
      <Stack gap="sm">
        <TextInput
          label={t('taxonomy.columns.label_hu')}
          value={labelHu}
          maxLength={TAXONOMY_LABEL_MAX + 20}
          onChange={(event) => setLabelHu(event.currentTarget.value)}
          error={errorText(server.label_hu ?? (submitted && !huOk ? 'label_invalid' : undefined))}
          data-autofocus
        />
        <TextInput
          label={t('taxonomy.columns.label_en')}
          value={labelEn}
          maxLength={TAXONOMY_LABEL_MAX + 20}
          onChange={(event) => setLabelEn(event.currentTarget.value)}
          error={errorText(server.label_en ?? (submitted && !enOk ? 'label_invalid' : undefined))}
        />
        <NumberInput
          label={t('taxonomy.columns.sort_order')}
          value={sortOrder}
          onChange={setSortOrder}
          min={0}
          max={TAXONOMY_SORT_MAX}
          allowDecimal={false}
          allowNegative={false}
          clampBehavior="none"
          error={errorText(server.sort_order ?? (submitted && !sortOk ? 'sort_invalid' : undefined))}
          maw={200}
        />
        {!hasFieldError && <ErrorAlert error={update.error} />}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onDone} disabled={update.isPending}>
            {tc('actions.cancel')}
          </Button>
          <Button type="submit" loading={update.isPending}>
            {tc('actions.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

// ---------------------------------------------------------------------------------------------
// List per kind
// ---------------------------------------------------------------------------------------------

function KindPanel({ kind, items }: { kind: TaxonomyKind; items: AdminTaxonomyItem[] }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const notifyError = useNotifyError();
  const update = useUpdateTaxonomyItem();
  const [editing, setEditing] = useState<AdminTaxonomyItem | null>(null);
  const [togglingId, setTogglingId] = useState<string | null>(null);
  const sorted = [...items].sort((a, b) => a.sort_order - b.sort_order || a.key.localeCompare(b.key));
  const nextSortOrder = sorted.reduce((max, item) => Math.max(max, item.sort_order), 0) + 10;
  const labelOf = (item: AdminTaxonomyItem): string => taxonomyLabel(item, language) || item.key;

  const toggle = async (item: AdminTaxonomyItem): Promise<void> => {
    setTogglingId(item.id);
    try {
      const updated = await update.mutateAsync({ itemId: item.id, body: { is_active: !item.is_active } });
      notifySuccess(
        i18n.t(updated.is_active ? 'admin:taxonomy.activated' : 'admin:taxonomy.deactivated', { label: labelOf(item) }),
      );
    } catch (error) {
      notifyError(error);
    } finally {
      setTogglingId(null);
    }
  };

  return (
    <Stack gap="md" data-testid={`taxonomy-panel-${kind}`}>
      {sorted.length === 0 ? (
        <Text size="sm" c="dimmed">
          {t('taxonomy.empty')}
        </Text>
      ) : (
        <Table.ScrollContainer minWidth={720}>
          <Table verticalSpacing="xs" aria-label={t('taxonomy.table_label', { kind: t(`taxonomy.kinds.${kind}`) })}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('taxonomy.columns.key')}</Table.Th>
                <Table.Th>{t('taxonomy.columns.label_hu')}</Table.Th>
                <Table.Th>{t('taxonomy.columns.label_en')}</Table.Th>
                <Table.Th ta="center">{t('taxonomy.columns.sort_order')}</Table.Th>
                <Table.Th ta="center">{t('taxonomy.columns.active')}</Table.Th>
                <Table.Th ta="right">{t('taxonomy.columns.actions')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {sorted.map((item) => {
                const label = labelOf(item);
                return (
                  <Table.Tr key={item.id} data-testid="taxonomy-row" data-key={item.key} data-active={item.is_active}>
                    <Table.Td>
                      <Code fz="xs">{item.key}</Code>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm" c={item.is_active ? undefined : 'dimmed'}>
                        {item.label_hu}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Text size="sm" c={item.is_active ? undefined : 'dimmed'}>
                        {item.label_en}
                      </Text>
                    </Table.Td>
                    <Table.Td ta="center">
                      <Text size="sm">{item.sort_order}</Text>
                    </Table.Td>
                    <Table.Td>
                      <Group justify="center">
                        <Switch
                          checked={item.is_active}
                          onChange={() => void toggle(item)}
                          disabled={togglingId === item.id}
                          aria-label={t('taxonomy.active_toggle', { label })}
                        />
                      </Group>
                    </Table.Td>
                    <Table.Td ta="right">
                      <Tooltip label={t('taxonomy.edit')}>
                        <ActionIcon
                          variant="subtle"
                          color="gray"
                          aria-label={t('taxonomy.edit_label', { label })}
                          onClick={() => setEditing(item)}
                        >
                          <IconPencil size={16} />
                        </ActionIcon>
                      </Tooltip>
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      <AddItemForm key={kind} kind={kind} nextSortOrder={nextSortOrder} />
      <Modal
        opened={editing !== null}
        onClose={() => setEditing(null)}
        title={editing ? t('taxonomy.edit_title', { key: editing.key }) : undefined}
      >
        {editing && <EditItemForm key={editing.id} item={editing} onDone={() => setEditing(null)} />}
      </Modal>
    </Stack>
  );
}

/** Case types / procedural stages / objectives: add, edit labels and order, (de)activate. */
export function TaxonomyManager() {
  const { t } = useTranslation('admin');
  const taxonomy = useAdminTaxonomy();
  const [kind, setKind] = useState<TaxonomyKind>('case_type');

  return (
    <Card data-testid="taxonomy-manager">
      <Stack gap="md">
        <Stack gap={4}>
          <Group gap="xs" wrap="nowrap">
            <IconCategory size={20} aria-hidden="true" />
            <Title order={3} size="h4">
              {t('taxonomy.title')}
            </Title>
          </Group>
          <Text size="sm" c="dimmed">
            {t('taxonomy.subtitle')}
          </Text>
        </Stack>
        {taxonomy.isPending ? (
          <Stack gap="xs">
            <Skeleton height={32} />
            <Skeleton height={32} />
          </Stack>
        ) : taxonomy.isError ? (
          <ErrorAlert error={taxonomy.error} title={t('taxonomy.load_error')} onRetry={() => void taxonomy.refetch()} />
        ) : (
          <Tabs
            value={kind}
            onChange={(value) => {
              const next = TAXONOMY_KINDS.find((candidate) => candidate === value);
              if (next) setKind(next);
            }}
          >
            <Tabs.List>
              {TAXONOMY_KINDS.map((value) => (
                <Tabs.Tab
                  key={value}
                  value={value}
                  rightSection={
                    <Badge size="xs" variant="light" color="gray" circle>
                      {taxonomy.data.filter((item) => item.kind === value).length}
                    </Badge>
                  }
                >
                  {t(`taxonomy.kinds.${value}`)}
                </Tabs.Tab>
              ))}
            </Tabs.List>
            {TAXONOMY_KINDS.map((value) => (
              <Tabs.Panel key={value} value={value} pt="md">
                {value === kind && <KindPanel kind={value} items={taxonomy.data.filter((item) => item.kind === value)} />}
              </Tabs.Panel>
            ))}
          </Tabs>
        )}
      </Stack>
    </Card>
  );
}
