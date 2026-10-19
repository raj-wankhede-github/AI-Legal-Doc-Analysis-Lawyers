import { Badge, Group, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { useTaxonomyLabel } from '../../api/auth';
import type { CaseRole } from '../../api/types';

/** Firm-defined labels (up to 100 characters) may still shrink to an ellipsis on a narrow screen. */
const SHRINKABLE = { root: { minWidth: 0, maxWidth: '100%' } };

/** Case type + procedural stage badges with localised taxonomy labels. */
export function CaseTaxonomyBadges({ caseType, stage, size = 'sm' }: { caseType: string; stage: string; size?: 'xs' | 'sm' | 'md' }) {
  const label = useTaxonomyLabel();
  return (
    <Group gap={6} wrap="wrap">
      <Badge variant="light" color="navy" size={size} styles={SHRINKABLE} data-testid="case-type-badge">
        {label('case_type', caseType)}
      </Badge>
      <Badge variant="outline" color="gold" size={size} styles={SHRINKABLE} data-testid="case-stage-badge">
        {label('procedural_stage', stage)}
      </Badge>
    </Group>
  );
}

const ROLE_COLORS: Record<CaseRole, string> = { owner: 'navy', editor: 'teal', viewer: 'gray' };

/** The current user's role in a case; "not a member" for firm admins without membership. */
export function CaseRoleBadge({ role, size = 'sm' }: { role: CaseRole | null; size?: 'xs' | 'sm' | 'md' }) {
  const { t } = useTranslation('cases');
  if (!role) {
    return (
      <Text span size="sm" c="dimmed">
        {t('list.not_member')}
      </Text>
    );
  }
  return (
    <Badge variant="dot" color={ROLE_COLORS[role]} size={size}>
      {t(`common:case_roles.${role}`)}
    </Badge>
  );
}
