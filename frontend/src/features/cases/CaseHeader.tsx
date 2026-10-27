import { Avatar, Badge, Group, Tooltip } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { CaseDetail, CaseMember } from '../../api/cases';
import { PageHeader } from '../../components/PageHeader';
import { StatusBadge } from '../../components/StatusBadge';
import { CaseTaxonomyBadges } from './CaseBadges';

const MAX_AVATARS = 4;

function MemberAvatars({ members }: { members: CaseMember[] }) {
  const { t } = useTranslation('cases');
  if (members.length === 0) return null;
  const visible = members.slice(0, MAX_AVATARS);
  const hidden = members.slice(MAX_AVATARS);
  return (
    <Tooltip.Group openDelay={200} closeDelay={100}>
      <Avatar.Group spacing={6} aria-label={t('detail.members_label')} role="group">
        {visible.map((member) => (
          <Tooltip
            key={member.user.id}
            label={`${member.user.full_name} – ${t(`common:case_roles.${member.role}`)}`}
            withArrow
          >
            <Avatar
              name={member.user.full_name}
              color="initials"
              radius="xl"
              size="md"
              aria-label={member.user.full_name}
            />
          </Tooltip>
        ))}
        {hidden.length > 0 && (
          <Tooltip label={hidden.map((member) => member.user.full_name).join(', ')} withArrow>
            <Avatar radius="xl" size="md" aria-label={hidden.map((member) => member.user.full_name).join(', ')}>
              {t('detail.more_members', { count: hidden.length })}
            </Avatar>
          </Tooltip>
        )}
      </Avatar.Group>
    </Tooltip.Group>
  );
}

/** Case title block: title, status, reference/parties, type/stage badges, members, my role. */
export function CaseHeader({ caseData }: { caseData: CaseDetail }) {
  const { t } = useTranslation('cases');
  const facts = [
    caseData.reference_no ? t('detail.reference', { value: caseData.reference_no }) : null,
    caseData.client_name ? t('detail.client', { value: caseData.client_name }) : null,
    caseData.opposing_party ? t('detail.opposing', { value: caseData.opposing_party }) : null,
  ].filter((value): value is string => value !== null);

  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: t('title'), to: '/cases' }, { label: caseData.title }]}
        title={caseData.title}
        documentTitle={t('detail_title')}
        badge={<StatusBadge status={caseData.status} />}
        description={facts.length > 0 ? facts.join(' · ') : undefined}
        actions={
          <Group gap="md" wrap="wrap">
            <MemberAvatars members={caseData.members} />
            {caseData.my_role ? (
              <Badge variant="light" color="navy" size="lg" data-testid="my-role">
                {t('detail.my_role', { role: t(`common:case_roles.${caseData.my_role}`) })}
              </Badge>
            ) : (
              <Badge variant="light" color="orange" size="lg" data-testid="my-role">
                {t('detail.not_member_badge')}
              </Badge>
            )}
          </Group>
        }
      />
      <Group mt={-8} mb="md">
        <CaseTaxonomyBadges caseType={caseData.case_type} stage={caseData.procedural_stage} />
      </Group>
    </>
  );
}
