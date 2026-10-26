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
  type CreateTaxonomyItemRequest,
  type UpdateTaxonomyItemRequest,
} from '../../api/admin';
import { taxonomyLabel, useFirm } from '../../api/auth';
import { isApiError } from '../../api/client';
import type { LegalProfile, TaxonomyKind } from '../../api/types';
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

type LabelField = 'label_hu' | 'label_en' | 'label_hi' | 'label_mr';
type FieldName = 'key' | LabelField | 'sort_order';
type FieldErrorCode = 'key_invalid' | 'label_invalid' | 'sort_invalid' | 'key_exists';

/**
 * The label columns an admin edits, per legal profile. Hungarian firms keep the Hungarian and the
 * English label, both required. India-profile firms edit the English label (required; the server
 * mirrors it into the Hungarian one) and optional Hindi and Marathi labels. The first field
 * suggests the key.
 */
const LABEL_FIELDS: Readonly<Record<LegalProfile, readonly { field: LabelField; required: boolean }[]>> = {
  hu: [
    { field: 'label_hu', required: true },
    { field: 'label_en', required: true },
  ],
  in: [
    { field: 'label_en', required: true },
    { field: 'label_hi', required: false },
    { field: 'label_mr', required: false },
  ],
};

type Labels = Partial<Record<LabelField, string>>;

/** A required label must be 1–100 characters; an optional one may also be empty. */
function labelOk(value: string, required: boolean): boolean {
  return required ? isValidTaxonomyLabel(value) : cleanLabel(value).length === 0 || isValidTaxonomyLabel(value);
}

function useLabelFields(): readonly { field: LabelField; required: boolean }[] {
  return LABEL_FIELDS[useFirm()?.legal_profile ?? 'hu'];
}

/** Maps server validation / conflict errors onto form fields; the rest is shown as an alert. */
function serverFieldErrors(error: unknown): Partial<Record<FieldName, FieldErrorCode>> {
  if (!isApiError(error)) return {};
  if (error.code === 'taxonomy_key_exists') return { key: 'key_exists' };
  if (error.code !== 'validation_error') return {};
  const fields = fieldErrors(error.details);
  const result: Partial<Record<FieldName, FieldErrorCode>> = {};
  if (fields['key']) result.key = 'key_invalid';
  for (const field of ['label_hu', 'label_en', 'label_hi', 'label_mr'] as const) {
    if (fields[field]) result[field] = 'label_invalid';
  }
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
  const fields = useLabelFields();
  const [key, setKey] = useState('');
  const [keyTouched, setKeyTouched] = useState(false);
  const [labels, setLabels] = useState<Labels>({});
  const [submitted, setSubmitted] = useState(false);

  const keyOk = TAXONOMY_KEY_PATTERN.test(key);
  const labelsOk = fields.every(({ field, required }) => labelOk(labels[field] ?? '', required));
  const server = serverFieldErrors(create.error);
  const hasFieldError = Object.keys(server).length > 0;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!keyOk || !labelsOk || create.isPending) return;
    // Optional labels are sent only when filled in.
    const cleaned: Labels = {};
    for (const { field } of fields) {
      const value = cleanLabel(labels[field] ?? '');
      if (value) cleaned[field] = value;
    }
    const body: CreateTaxonomyItemRequest = {
      kind,
      key,
      ...cleaned,
      label_en: cleaned.label_en ?? '',
      sort_order: Math.min(nextSortOrder, TAXONOMY_SORT_MAX),
    };
    try {
      await create.mutateAsync(body);
      // The notification is interface text: the label in the UI language (English unless it is
      // Hungarian, or a Hindi or Marathi label in that interface).
      const label = taxonomyLabel(
        { label_hu: cleaned.label_hu ?? '', label_en: body.label_en, label_hi: cleaned.label_hi, label_mr: cleaned.label_mr },
        i18n.resolvedLanguage ?? i18n.language,
      );
      notifySuccess(i18n.t('admin:taxonomy.added', { label }));
      create.reset();
      setKey('');
      setKeyTouched(false);
      setLabels({});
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
            {fields.map(({ field, required }, index) => (
              <TextInput
                key={field}
                label={t(`taxonomy.columns.${field}`)}
                value={labels[field] ?? ''}
                maxLength={TAXONOMY_LABEL_MAX + 20}
                onChange={(event) => {
                  const value = event.currentTarget.value;
                  setLabels((current) => ({ ...current, [field]: value }));
                  if (index === 0 && !keyTouched) setKey(suggestTaxonomyKey(value));
                }}
                error={errorText(
                  server[field] ?? (submitted && !labelOk(labels[field] ?? '', required) ? 'label_invalid' : undefined),
                )}
                style={{ flex: '1 1 200px' }}
              />
            ))}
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
  const fields = useLabelFields();
  const stored = (field: LabelField): string => item[field] ?? '';
  const [labels, setLabels] = useState<Labels>(() =>
    Object.fromEntries(fields.map(({ field }) => [field, stored(field)])),
  );
  const [sortOrder, setSortOrder] = useState<number | string>(item.sort_order);
  const [submitted, setSubmitted] = useState(false);

  const labelsOk = fields.every(({ field, required }) => labelOk(labels[field] ?? '', required));
  const sortOk = isValidSortOrder(sortOrder);
  const server = serverFieldErrors(update.error);
  const hasFieldError = Object.keys(server).length > 0;

  const body: UpdateTaxonomyItemRequest = {};
  for (const { field, required } of fields) {
    const value = cleanLabel(labels[field] ?? '');
    if (value === stored(field)) continue;
    // An emptied optional label (Hindi, Marathi) is removed.
    if (required || value) body[field] = value;
    else if (field === 'label_hi' || field === 'label_mr') body[field] = null;
  }
  if (sortOk && sortOrder !== item.sort_order) body.sort_order = sortOrder;
  const dirty = Object.keys(body).length > 0;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!labelsOk || !sortOk || update.isPending) return;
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
        {fields.map(({ field, required }, index) => (
          <TextInput
            key={field}
            label={t(`taxonomy.columns.${field}`)}
            value={labels[field] ?? ''}
            maxLength={TAXONOMY_LABEL_MAX + 20}
            onChange={(event) => {
              const value = event.currentTarget.value;
              setLabels((current) => ({ ...current, [field]: value }));
            }}
            error={errorText(
              server[field] ?? (submitted && !labelOk(labels[field] ?? '', required) ? 'label_invalid' : undefined),
            )}
            data-autofocus={index === 0 ? true : undefined}
          />
        ))}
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
  const fields = useLabelFields();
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
        <Table.ScrollContainer minWidth={fields.length > 2 ? 860 : 720}>
          <Table verticalSpacing="xs" aria-label={t('taxonomy.table_label', { kind: t(`taxonomy.kinds.${kind}`) })}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('taxonomy.columns.key')}</Table.Th>
                {fields.map(({ field }) => (
                  <Table.Th key={field}>{t(`taxonomy.columns.${field}`)}</Table.Th>
                ))}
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
                    {fields.map(({ field }) => (
                      <Table.Td key={field}>
                        <Text
                          size="sm"
                          c={item.is_active && item[field] ? undefined : 'dimmed'}
                          lang={field === 'label_hi' ? 'hi' : field === 'label_mr' ? 'mr' : undefined}
                        >
                          {item[field] || '–'}
                        </Text>
                      </Table.Td>
                    ))}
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

/**
 * Case types / procedural stages / objectives: add, edit labels and order, (de)activate. The label
 * columns follow the firm's legal profile (Hungarian: Hungarian and English; India: English, Hindi
 * and Marathi).
 */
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
