import { Button, Card, Group, NativeSelect, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core';
import { IconDeviceFloppy, IconUserCircle } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useUpdateMe } from '../../api/auth';
import { isLegalProfile, type Locale, type Me, type UpdateMeRequest } from '../../api/types';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { isLocale } from '../../i18n';
import { LANGUAGE_CHOICES } from '../../i18n/languages';
import { FULL_NAME_MAX_LENGTH } from './accountUtils';

/** Languages whose translation awaits native review (`review: 'machine'`, "MT"). */
const MACHINE_TRANSLATED = new Set<Locale>(
  LANGUAGE_CHOICES.flatMap(({ value, review }) => (review === 'machine' ? [value] : [])),
);

export interface ProfileCardProps {
  me: Me;
}

/**
 * Display name and interface language (`PATCH /api/auth/me`). The page remounts this card
 * (via `key`) when the server-side values change, so the form never shows stale data.
 */
export function ProfileCard({ me }: ProfileCardProps) {
  const { t, i18n } = useTranslation('account');
  const { t: tc } = useTranslation();
  const updateMe = useUpdateMe();
  const [fullName, setFullName] = useState(me.full_name);
  const [locale, setLocale] = useState<Locale>(me.locale);
  const [submitted, setSubmitted] = useState(false);

  const trimmed = fullName.trim();
  const nameError =
    trimmed.length > FULL_NAME_MAX_LENGTH
      ? t('profile.full_name_too_long')
      : submitted && trimmed.length === 0
        ? t('profile.full_name_required')
        : undefined;

  const changes: UpdateMeRequest = {};
  if (trimmed !== me.full_name) changes.full_name = trimmed;
  if (locale !== me.locale) changes.locale = locale;
  const dirty = Object.keys(changes).length > 0;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (trimmed.length === 0 || trimmed.length > FULL_NAME_MAX_LENGTH || !dirty || updateMe.isPending) return;
    try {
      // The saved `me` remounts this card (keyed by name + locale), so await instead of
      // relying on per-call mutate() callbacks.
      await updateMe.mutateAsync(changes);
      notifySuccess(i18n.t('account:profile.saved'));
    } catch {
      // Translated through `updateMe.error`.
    }
  };

  return (
    <Card data-testid="profile-card">
      <form onSubmit={(event) => void submit(event)} noValidate aria-labelledby="profile-title">
        <Stack gap="md">
          <Group gap="xs" wrap="nowrap">
            <IconUserCircle size={20} aria-hidden="true" />
            <Title order={3} size="h4" id="profile-title">
              {t('profile.title')}
            </Title>
          </Group>
          <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm" verticalSpacing={4}>
            <Stack gap={0}>
              <Text size="xs" c="dimmed">
                {t('profile.email')}
              </Text>
              <Text size="sm" fw={500} style={{ overflowWrap: 'anywhere' }}>
                {me.email}
              </Text>
            </Stack>
            <Stack gap={0}>
              <Text size="xs" c="dimmed">
                {t('profile.firm')}
              </Text>
              <Text size="sm" fw={500}>
                {me.firm.name} · {tc(`roles.${me.role}`)}
              </Text>
            </Stack>
            {isLegalProfile(me.firm.legal_profile) && (
              <Stack gap={0} data-testid="profile-legal-profile">
                <Text size="xs" c="dimmed">
                  {t('profile.legal_profile')}
                </Text>
                <Text size="sm" fw={500}>
                  {tc(`legal_profiles.${me.firm.legal_profile}`)}
                </Text>
              </Stack>
            )}
          </SimpleGrid>
          {/* Administrators change e-mail addresses on the Users page (FU-41); the hint says so (OB-26). */}
          <Text size="xs" c="dimmed" data-testid="profile-email-hint">
            {t(me.role === 'admin' ? 'profile.email_hint_admin' : 'profile.email_hint')}
          </Text>
          <TextInput
            label={t('profile.full_name')}
            name="name"
            autoComplete="name"
            required
            maxLength={FULL_NAME_MAX_LENGTH + 20}
            value={fullName}
            onChange={(event) => setFullName(event.currentTarget.value)}
            error={nameError}
          />
          <NativeSelect
            label={t('profile.language')}
            value={locale}
            onChange={(event) => {
              const value = event.currentTarget.value;
              if (isLocale(value)) setLocale(value);
            }}
            // Same choices as the header dropdown, machine translations marked "MT" there too. A
            // native <option> holds plain text only, so the badge becomes a suffix and its meaning
            // the field's description while such a language is selected.
            data={LANGUAGE_CHOICES.map(({ value, available, review }) => ({
              value,
              label:
                review === 'machine'
                  ? `${tc(`languages.${value}`)} · ${tc('languages_review_badge')}`
                  : tc(`languages.${value}`),
              disabled: !available,
            }))}
            description={MACHINE_TRANSLATED.has(locale) ? tc('languages_review_hint') : undefined}
            data-testid="profile-language"
          />
          <ErrorAlert error={updateMe.error} />
          <Group justify="flex-end">
            <Button
              type="submit"
              loading={updateMe.isPending}
              disabled={!dirty}
              leftSection={<IconDeviceFloppy size={16} />}
            >
              {t('profile.save')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Card>
  );
}
