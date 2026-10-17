import { Button, Card, Group, List, PasswordInput, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconCircleCheck, IconCircleDashed, IconKey } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { allChecksPass, checkPassword, PASSWORD_MAX_LENGTH } from '../../auth/passwordPolicy';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { usePasswordChange } from './accountMutations';

function PolicyItem({ ok, label }: { ok: boolean; label: string }) {
  return (
    <List.Item
      icon={
        <ThemeIcon size={18} radius="xl" variant="light" color={ok ? 'teal' : 'gray'} aria-hidden="true">
          {ok ? <IconCircleCheck size={13} /> : <IconCircleDashed size={13} />}
        </ThemeIcon>
      }
      data-ok={ok}
    >
      <Text size="sm" c={ok ? undefined : 'dimmed'}>
        {label}
      </Text>
    </List.Item>
  );
}

export interface ChangePasswordCardProps {
  /** Account e-mail (password must not contain its local part; also helps password managers). */
  email: string;
}

/**
 * Change password (`POST /api/auth/password`). Client-side hints mirror the server policy
 * (12–128 characters, not the e-mail); the server stays authoritative and its codes
 * (`invalid_current_password`, `weak_password` + reasons, `too_many_attempts`) are translated.
 */
export function ChangePasswordCard({ email }: ChangePasswordCardProps) {
  const { t, i18n } = useTranslation('account');
  const { t: ta } = useTranslation('auth');
  const changePassword = usePasswordChange();
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [submitted, setSubmitted] = useState(false);

  const checks = checkPassword(next, confirmation, email);
  const policyOk = checks.minLength && checks.maxLength && checks.notEmail;
  const showMismatch =
    !checks.match && confirmation.length > 0 && (submitted || confirmation.length >= next.length);

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    setSubmitted(true);
    if (current.length === 0 || !allChecksPass(checks) || changePassword.isPending) return;
    changePassword.mutate(
      { current_password: current, new_password: next },
      {
        onSuccess: () => {
          changePassword.reset();
          setCurrent('');
          setNext('');
          setConfirmation('');
          setSubmitted(false);
          notifySuccess(i18n.t('account:password.changed'));
        },
      },
    );
  };

  return (
    <Card data-testid="password-card">
      <form onSubmit={submit} noValidate aria-labelledby="password-title">
        <Stack gap="md">
          <Group gap="xs" wrap="nowrap">
            <IconKey size={20} aria-hidden="true" />
            <Title order={3} size="h4" id="password-title">
              {t('password.title')}
            </Title>
          </Group>
          <Text size="sm" c="dimmed">
            {t('password.intro')}
          </Text>
          {/* Hidden username field so password managers update the right account. */}
          <input type="email" name="username" autoComplete="username" value={email} readOnly hidden />
          <PasswordInput
            label={t('password.current')}
            name="current-password"
            autoComplete="current-password"
            required
            maxLength={1024}
            value={current}
            onChange={(event) => setCurrent(event.currentTarget.value)}
            error={submitted && current.length === 0 ? t('password.current_required') : undefined}
          />
          <PasswordInput
            label={t('password.new')}
            name="new-password"
            autoComplete="new-password"
            required
            maxLength={PASSWORD_MAX_LENGTH * 2}
            value={next}
            onChange={(event) => setNext(event.currentTarget.value)}
            error={submitted && !policyOk ? t('password.policy_not_met') : undefined}
          />
          <PasswordInput
            label={t('password.confirm')}
            name="confirm-new-password"
            autoComplete="new-password"
            required
            maxLength={PASSWORD_MAX_LENGTH * 2}
            value={confirmation}
            onChange={(event) => setConfirmation(event.currentTarget.value)}
            error={showMismatch || (submitted && confirmation.length === 0) ? t('password.mismatch') : undefined}
          />
          <Stack gap={6} aria-live="polite">
            <Text size="sm" fw={600}>
              {ta('invite.policy_title')}
            </Text>
            <List spacing={4} center data-testid="password-policy">
              <PolicyItem ok={checks.minLength} label={ta('invite.policy_min_length')} />
              <PolicyItem ok={checks.maxLength && next.length > 0} label={ta('invite.policy_max_length')} />
              <PolicyItem ok={checks.notEmail && next.length > 0} label={ta('invite.policy_not_email')} />
              <PolicyItem ok={checks.match} label={ta('invite.policy_match')} />
            </List>
            <Text size="xs" c="dimmed">
              {ta('invite.policy_hint')}
            </Text>
          </Stack>
          <ErrorAlert error={changePassword.error} />
          <Group justify="flex-end">
            <Button type="submit" loading={changePassword.isPending}>
              {t('password.submit')}
            </Button>
          </Group>
        </Stack>
      </form>
    </Card>
  );
}
