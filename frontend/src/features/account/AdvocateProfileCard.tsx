import { Button, Card, Group, Loader, SimpleGrid, Stack, Text, Textarea, TextInput, Title } from '@mantine/core';
import { IconDeviceFloppy, IconGavel } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import {
  ADVOCATE_PROFILE_FIELDS,
  ADVOCATE_PROFILE_MAX_LENGTH,
  useAdvocateProfile,
  useSaveAdvocateProfile,
  type AdvocateProfile,
  type AdvocateProfileField,
} from '../../api/advocateProfile';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';

type Values = Record<AdvocateProfileField, string>;

const AUTOCOMPLETE: Partial<Record<AdvocateProfileField, string>> = {
  name: 'name',
  phone: 'tel',
  email: 'email',
  office_address: 'street-address',
};

function toValues(profile: AdvocateProfile): Values {
  const values = {} as Values;
  for (const field of ADVOCATE_PROFILE_FIELDS) values[field] = profile[field] ?? '';
  return values;
}

/**
 * The signed-in user's own advocate details for court papers (India profile, migration 0012): name,
 * designation, Bar Council enrolment number, phone, e-mail and office address, printed by the
 * `{{advocate.…}}` placeholders of the court-paper templates (Vakil Patra, praecipe, docket …).
 * `GET`/`PUT /api/auth/me/advocate-profile`; an empty field becomes a missing-data marker in drafts.
 */
export function AdvocateProfileCard() {
  const { t } = useTranslation('account');
  const profile = useAdvocateProfile();

  return (
    <Card data-testid="advocate-profile-card">
      <Stack gap="md">
        <Group gap="xs" wrap="nowrap">
          <IconGavel size={20} aria-hidden="true" />
          <Title order={3} size="h4" id="advocate-profile-title">
            {t('advocate_profile.title')}
          </Title>
        </Group>
        <Text size="sm" c="dimmed">
          {t('advocate_profile.intro')}
        </Text>
        {profile.isPending && <Loader size="sm" aria-label={t('advocate_profile.loading')} />}
        <ErrorAlert error={profile.error} />
        {profile.data && <AdvocateProfileForm key={JSON.stringify(profile.data)} saved={profile.data} />}
      </Stack>
    </Card>
  );
}

function AdvocateProfileForm({ saved }: { saved: AdvocateProfile }) {
  const { t, i18n } = useTranslation('account');
  const save = useSaveAdvocateProfile();
  const initial = toValues(saved);
  const [values, setValues] = useState<Values>(initial);

  const tooLong = ADVOCATE_PROFILE_FIELDS.filter(
    (field) => values[field].trim().length > ADVOCATE_PROFILE_MAX_LENGTH[field],
  );
  const dirty = ADVOCATE_PROFILE_FIELDS.some((field) => values[field].trim() !== initial[field].trim());

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (!dirty || tooLong.length > 0 || save.isPending) return;
    const body = {} as AdvocateProfile;
    for (const field of ADVOCATE_PROFILE_FIELDS) body[field] = values[field].trim() || null;
    try {
      // The saved profile remounts this form (keyed by its values), so await instead of callbacks.
      await save.mutateAsync(body);
      notifySuccess(i18n.t('account:advocate_profile.saved'));
    } catch {
      // Translated through `save.error`.
    }
  };

  const field = (name: AdvocateProfileField) => ({
    label: t(`advocate_profile.${name}`),
    name: `advocate-${name}`,
    autoComplete: AUTOCOMPLETE[name] ?? 'off',
    value: values[name],
    maxLength: ADVOCATE_PROFILE_MAX_LENGTH[name] + 20,
    error: tooLong.includes(name) ? t('advocate_profile.too_long') : undefined,
    onChange: (event: { currentTarget: { value: string } }) => {
      const next = event.currentTarget.value;
      setValues((current) => ({ ...current, [name]: next }));
    },
  });

  return (
    <form onSubmit={(event) => void submit(event)} noValidate aria-labelledby="advocate-profile-title">
      <Stack gap="sm">
        <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="sm">
          <TextInput {...field('name')} placeholder={t('advocate_profile.name_placeholder')} />
          <TextInput {...field('designation')} placeholder={t('advocate_profile.designation_placeholder')} />
          <TextInput {...field('enrolment_no')} placeholder={t('advocate_profile.enrolment_no_placeholder')} />
          <TextInput {...field('phone')} />
          <TextInput {...field('email')} type="email" />
        </SimpleGrid>
        <Textarea {...field('office_address')} autosize minRows={2} maxRows={5} />
        <Text size="xs" c="dimmed">
          {t('advocate_profile.hint')}
        </Text>
        <ErrorAlert error={save.error} />
        <Group justify="flex-end">
          <Button
            type="submit"
            loading={save.isPending}
            disabled={!dirty || tooLong.length > 0}
            leftSection={<IconDeviceFloppy size={16} />}
          >
            {t('advocate_profile.save')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}
