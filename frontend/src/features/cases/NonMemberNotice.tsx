import { Alert, Button, Stack, Text } from '@mantine/core';
import { IconLock, IconUserShield } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { EmptyState } from '../../components/EmptyState';
import { casePath } from './caseUtils';

/** Banner for firm admins viewing a case they are not a member of. */
export function NonMemberNotice({ caseId, showMembersLink = true }: { caseId: string; showMembersLink?: boolean }) {
  const { t } = useTranslation('cases');
  return (
    <Alert
      color="orange"
      variant="light"
      icon={<IconUserShield size={20} />}
      title={t('non_member.title')}
      data-testid="non-member-notice"
    >
      <Stack gap="xs" align="flex-start">
        <Text size="sm">{t('non_member.text')}</Text>
        {showMembersLink && (
          <Button component={Link} to={casePath(caseId, 'members')} size="xs" variant="light" color="orange">
            {t('non_member.go_to_members')}
          </Button>
        )}
      </Stack>
    </Alert>
  );
}

/** Placeholder for member-only tabs (documents, analysis, Q&A, drafts) shown to non-members. */
export function MemberOnlyPanel({ caseId }: { caseId: string }) {
  const { t } = useTranslation('cases');
  return (
    <EmptyState
      icon={<IconLock size={28} stroke={1.5} />}
      title={t('non_member.content_locked')}
      description={t('non_member.content_locked_hint')}
      action={
        <Button component={Link} to={casePath(caseId, 'members')} variant="light">
          {t('non_member.go_to_members')}
        </Button>
      }
    />
  );
}
