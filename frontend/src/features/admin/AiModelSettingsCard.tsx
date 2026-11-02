import {
  Alert,
  Button,
  Card,
  Checkbox,
  Divider,
  Group,
  List,
  Modal,
  NativeSelect,
  Skeleton,
  Stack,
  Text,
  Title,
} from '@mantine/core';
import { IconAlertTriangle, IconCpu, IconDeviceFloppy, IconInfoCircle } from '@tabler/icons-react';
import { Fragment, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import {
  AI_FEATURES,
  useAiModelSettings,
  useUpdateAiModelSettings,
  type AiChoice,
  type AiFeature,
  type AiModelSettings,
  type UpdateAiModelSettingsRequest,
} from '../../api/admin';
import { hasFirmRole, useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { aiModelLabel, formatCount, HAIKU_MODEL, sameAiChoice } from './adminUtils';

/** Efforts at which Claude thinks so long that an answer can reach the feature's output cap. */
const LONG_EFFORTS = new Set(['xhigh', 'max']);

/** One feature's form state: the deployment default, or the chosen model and effort. */
interface FeatureDraft {
  useDefault: boolean;
  model: string;
  effort: string;
}

type Drafts = Record<AiFeature, FeatureDraft>;

function initialDrafts(data: AiModelSettings): Drafts {
  const firstModel = data.models[0];
  const drafts = {} as Drafts;
  for (const feature of AI_FEATURES) {
    const item = data.features.find((entry) => entry.feature === feature);
    const start: AiChoice | null = item?.override ?? null;
    // Without an override the selects start at the default when the firm may choose it, else at the first model.
    const fallback =
      item && data.models.some((option) => option.model === item.default.model)
        ? item.default
        : { model: firstModel?.model ?? '', effort: item?.default.effort ?? 'medium' };
    const base = start ?? fallback;
    drafts[feature] = { useDefault: start === null, model: base.model, effort: base.effort };
  }
  return drafts;
}

function desiredChoice(draft: FeatureDraft): AiChoice | null {
  return draft.useDefault ? null : { model: draft.model, effort: draft.effort };
}

function AiModelSettingsForm({ data }: { data: AiModelSettings }) {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const language = i18n.resolvedLanguage ?? i18n.language;
  const update = useUpdateAiModelSettings();
  const [drafts, setDrafts] = useState<Drafts>(() => initialDrafts(data));
  const [confirming, setConfirming] = useState(false);

  const effortLabel = (effort: string): string =>
    i18n.exists(`admin:ai_models.efforts.${effort}`) ? t(`ai_models.efforts.${effort}`) : effort;
  const choiceLabel = (choice: AiChoice): string =>
    t('ai_models.choice', { model: aiModelLabel(choice.model), effort: effortLabel(choice.effort) });
  const featureTitle = (feature: AiFeature): string => t(`ai_models.features.${feature}.title`);
  const effortsOf = (model: string): string[] => data.models.find((option) => option.model === model)?.efforts ?? [];

  const changes: UpdateAiModelSettingsRequest['features'] = {};
  for (const item of data.features) {
    const desired = desiredChoice(drafts[item.feature]);
    if (!sameAiChoice(desired, item.override)) changes[item.feature] = desired;
  }
  const changed = data.features.filter((item) => item.feature in changes);
  const dirty = changed.length > 0;

  const setDraft = (feature: AiFeature, patch: Partial<FeatureDraft>): void =>
    setDrafts((current) => ({ ...current, [feature]: { ...current[feature], ...patch } }));

  const changeModel = (feature: AiFeature, model: string): void => {
    const efforts = effortsOf(model);
    const effort = drafts[feature].effort;
    setDraft(feature, { model, effort: efforts.includes(effort) ? effort : (efforts[0] ?? effort) });
  };

  const save = async (): Promise<void> => {
    try {
      await update.mutateAsync({ features: changes });
      notifySuccess(i18n.t('admin:ai_models.saved'));
    } catch {
      // Translated through `update.error`.
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (dirty && !update.isPending) setConfirming(true);
  };

  const describe = (choice: AiChoice | null, fallback: AiChoice): string =>
    choice === null ? t('ai_models.default_suffix', { choice: choiceLabel(fallback) }) : choiceLabel(choice);

  return (
    <form onSubmit={submit} noValidate aria-label={t('ai_models.title')}>
      <Stack gap="lg">
        <Stack gap="xs">
          <Group gap="xs" wrap="nowrap">
            <IconCpu size={18} aria-hidden="true" />
            <Title order={3} size="h5">
              {t('ai_models.title')}
            </Title>
          </Group>
          <Text size="sm" c="dimmed" maw={760}>
            {t('ai_models.intro')}
          </Text>
          {data.llm_provider === 'demo' && (
            <Alert
              color="blue"
              variant="light"
              role="note"
              icon={<IconInfoCircle size={18} />}
              maw={760}
              data-testid="ai-models-demo"
            >
              {t('ai_models.demo_note')}
            </Alert>
          )}
        </Stack>
        {data.features.map((item, index) => {
          const draft = drafts[item.feature];
          const effective = desiredChoice(draft) ?? item.default;
          const efforts = effortsOf(draft.model);
          return (
            <Fragment key={item.feature}>
              {index > 0 && <Divider />}
              <Stack gap="xs" data-testid={`ai-feature-${item.feature}`}>
                <Title order={4} size="h6">
                  {featureTitle(item.feature)}
                </Title>
                <Text size="xs" c="dimmed" maw={760}>
                  {t(`ai_models.features.${item.feature}.hint`)}
                </Text>
                <Checkbox
                  checked={draft.useDefault}
                  onChange={(event) => setDraft(item.feature, { useDefault: event.currentTarget.checked })}
                  label={t('ai_models.use_default', { choice: choiceLabel(item.default) })}
                />
                <Group gap="md" align="flex-end" wrap="wrap">
                  <NativeSelect
                    label={t('ai_models.model')}
                    aria-label={t('ai_models.model_label', { feature: featureTitle(item.feature) })}
                    value={draft.model}
                    onChange={(event) => changeModel(item.feature, event.currentTarget.value)}
                    data={data.models.map((option) => ({ value: option.model, label: aiModelLabel(option.model) }))}
                    disabled={draft.useDefault}
                    w={240}
                  />
                  <NativeSelect
                    label={t('ai_models.effort')}
                    aria-label={t('ai_models.effort_label', { feature: featureTitle(item.feature) })}
                    value={draft.effort}
                    onChange={(event) => setDraft(item.feature, { effort: event.currentTarget.value })}
                    data={efforts.map((effort) => ({ value: effort, label: effortLabel(effort) }))}
                    disabled={draft.useDefault}
                    w={200}
                  />
                </Group>
                {LONG_EFFORTS.has(effective.effort) && (
                  <Alert
                    color="orange"
                    variant="light"
                    role="note"
                    icon={<IconAlertTriangle size={18} />}
                    maw={760}
                    data-testid={`ai-cap-hint-${item.feature}`}
                  >
                    {t('ai_models.cap_hint', {
                      effort: effortLabel(effective.effort),
                      tokens: formatCount(item.max_output_tokens, language),
                    })}
                  </Alert>
                )}
                {effective.model === HAIKU_MODEL && (
                  <Alert
                    color="orange"
                    variant="light"
                    role="note"
                    icon={<IconAlertTriangle size={18} />}
                    maw={760}
                    data-testid={`ai-haiku-warning-${item.feature}`}
                  >
                    {t('ai_models.haiku_warning')}
                  </Alert>
                )}
              </Stack>
            </Fragment>
          );
        })}
        <Text size="xs" c="dimmed" maw={760}>
          {t('ai_models.effort_hint')}
        </Text>
        <ErrorAlert error={update.error} />
        <Group justify="space-between" wrap="wrap">
          <Text size="sm" c="dimmed">
            {dirty ? t('settings.unsaved') : ''}
          </Text>
          <Button type="submit" loading={update.isPending} disabled={!dirty} leftSection={<IconDeviceFloppy size={16} />}>
            {t('ai_models.save')}
          </Button>
        </Group>
      </Stack>
      <Modal
        opened={confirming}
        onClose={() => setConfirming(false)}
        title={t('ai_models.confirm_title')}
        closeOnClickOutside={!update.isPending}
      >
        <Stack gap="md" data-testid="ai-models-confirm">
          <Text size="sm">{t('ai_models.confirm_text')}</Text>
          <List size="sm" spacing={4}>
            {changed.map((item) => (
              <List.Item key={item.feature}>
                {t('ai_models.change', {
                  feature: featureTitle(item.feature),
                  from: describe(item.override, item.default),
                  to: describe(changes[item.feature] ?? null, item.default),
                })}
              </List.Item>
            ))}
          </List>
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setConfirming(false)} disabled={update.isPending}>
              {tc('actions.cancel')}
            </Button>
            <Button
              loading={update.isPending}
              onClick={() => {
                setConfirming(false);
                void save();
              }}
            >
              {t('ai_models.save')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </form>
  );
}

/**
 * Claude model and effort per AI feature (`/api/admin/ai-settings`). Firm administrators only: for any
 * other role nothing renders and nothing is fetched (the page is admin-only as well; the API enforces it).
 */
export function AiModelSettingsCard() {
  const { t } = useTranslation('admin');
  const { me } = useAuth();
  const isAdmin = hasFirmRole(me, ['admin']);
  const settings = useAiModelSettings(isAdmin);
  if (!isAdmin) return null;
  return (
    <Card data-testid="ai-model-settings">
      {settings.isPending ? (
        <Stack gap="sm">
          <Skeleton height={36} />
          <Skeleton height={36} />
        </Stack>
      ) : settings.isError ? (
        <ErrorAlert error={settings.error} title={t('ai_models.load_error')} onRetry={() => void settings.refetch()} />
      ) : (
        <AiModelSettingsForm key={JSON.stringify(settings.data.features)} data={settings.data} />
      )}
    </Card>
  );
}
