import { Alert, SimpleGrid, Stack } from '@mantine/core';
import { IconShieldLock } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { hasHearingDiary } from '../api/hearings';
import { useAuth } from '../auth/context';
import { PageHeader } from '../components/PageHeader';
import { AdvocateProfileCard } from '../features/account/AdvocateProfileCard';
import { ChangePasswordCard } from '../features/account/ChangePasswordCard';
import { HearingRemindersCard } from '../features/account/HearingRemindersCard';
import { MfaCard } from '../features/account/MfaCard';
import { ProfileCard } from '../features/account/ProfileCard';
import { SessionsCard } from '../features/account/SessionsCard';

/**
 * Account security (`/account/security`): profile, password change, the advocate's details for court
 * papers and the hearing reminders (India profile only), two-step verification and active sessions. While the firm requires MFA and the user is not enrolled, the server only
 * allows the enrolment endpoints, so only the MFA card is shown (plus an explanation).
 *
 * The children keep fixed positions (conditional slots) so the MFA card — which holds the
 * one-time recovery codes in its state — stays mounted when enrolment completes and the other
 * cards appear.
 */
export default function AccountSecurityPage() {
  const { t } = useTranslation('account');
  const { me } = useAuth();
  const enrollmentRequired = me?.mfa_enrollment_required === true;

  return (
    <>
      <PageHeader title={t('security.title')} description={t('security.subtitle')} />
      {me && (
        <Stack gap="lg">
          {enrollmentRequired && (
            <Alert
              color="orange"
              variant="light"
              icon={<IconShieldLock size={20} />}
              title={t('enrollment_title')}
              data-testid="mfa-enrollment-alert"
            >
              {t('enrollment_required')} {t('enrollment_hint')}
            </Alert>
          )}
          {!enrollmentRequired && (
            <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
              <ProfileCard key={`${me.full_name}\u0000${me.locale}`} me={me} />
              <ChangePasswordCard email={me.email} />
            </SimpleGrid>
          )}
          {!enrollmentRequired && me.firm.legal_profile === 'in' && <AdvocateProfileCard />}
          {!enrollmentRequired && hasHearingDiary(me.firm) && <HearingRemindersCard me={me} />}
          <MfaCard me={me} />
          {!enrollmentRequired && <SessionsCard />}
        </Stack>
      )}
    </>
  );
}
