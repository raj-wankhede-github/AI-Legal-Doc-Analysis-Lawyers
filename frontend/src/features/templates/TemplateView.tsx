import { Alert, Badge, Grid, Group, Paper, Stack, Text, Title } from '@mantine/core';
import { IconLock } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useFirm, useTaxonomyLabel } from '../../api/auth';
import type { Template } from '../../api/templates';
import { StatusBadge } from '../../components';
import { MarkedText } from '../drafts/MarkedText';
import { PlaceholderHelp } from './PlaceholderHelp';
import { StarterNotice } from './StarterTemplate';
import { showsTemplateLanguages } from './templateModel';

export interface TemplateViewProps {
  template: Template;
}

/** Read-only presentation of a template (users who are not firm administrators). */
export function TemplateView({ template }: TemplateViewProps) {
  const { t } = useTranslation('templates');
  const label = useTaxonomyLabel();
  const showLanguage = showsTemplateLanguages(useFirm(), [template]);
  const any = t('list.any');
  return (
    <Grid gap="lg">
      <Grid.Col span={{ base: 12, md: 8 }}>
        <Stack gap="md">
          <Alert role="note" color="gray" variant="light" icon={<IconLock size={18} />} data-testid="template-read-only">
            {t('editor.read_only')}
          </Alert>
          {template.is_starter && <StarterNotice />}
          <Paper withBorder p="md">
            <Stack gap="xs">
              <Group gap="xs">
                <StatusBadge status={template.is_active ? 'active' : 'inactive'} />
                <Badge variant="light" color="gray">
                  {t('fields.version')}: v{template.version}
                </Badge>
              </Group>
              {template.description && (
                <Text size="sm" style={{ whiteSpace: 'pre-wrap' }}>
                  {template.description}
                </Text>
              )}
              <Group gap="lg" wrap="wrap">
                <Text size="sm">
                  <Text span c="dimmed">
                    {t('fields.case_type')}:{' '}
                  </Text>
                  {template.case_type ? label('case_type', template.case_type) : any}
                </Text>
                <Text size="sm">
                  <Text span c="dimmed">
                    {t('fields.procedural_stage')}:{' '}
                  </Text>
                  {template.procedural_stage ? label('procedural_stage', template.procedural_stage) : any}
                </Text>
                <Text size="sm">
                  <Text span c="dimmed">
                    {t('fields.objective')}:{' '}
                  </Text>
                  {template.objective ? label('objective', template.objective) : any}
                </Text>
                {showLanguage && template.language && (
                  <Text size="sm" data-testid="template-language">
                    <Text span c="dimmed">
                      {t('fields.language')}:{' '}
                    </Text>
                    {t(`languages.${template.language}`, { defaultValue: template.language })}
                  </Text>
                )}
              </Group>
            </Stack>
          </Paper>
          <Title order={4}>{t('sections.title')}</Title>
          {template.sections.map((section, index) => (
            <Paper key={`${section.key}-${index}`} withBorder p="md" data-testid="template-section-view">
              <Stack gap="xs">
                <Group gap="xs" wrap="wrap">
                  <Text fw={600}>
                    {index + 1}. {section.title}
                  </Text>
                  <Badge variant="light" color={section.kind === 'ai' ? 'navy' : 'gold'}>
                    {section.kind === 'ai' ? t('sections.kind_ai') : t('sections.kind_fixed')}
                  </Badge>
                  {!section.required && (
                    <Badge variant="outline" color="gray">
                      {t('sections.optional')}
                    </Badge>
                  )}
                  <Text size="xs" c="dimmed" ff="monospace">
                    {section.key}
                  </Text>
                </Group>
                <Text size="xs" c="dimmed">
                  {section.kind === 'ai' ? t('sections.instructions') : t('sections.fixed_text')}
                </Text>
                <MarkedText size="sm" text={section.kind === 'ai' ? section.instructions : section.fixed_text} />
              </Stack>
            </Paper>
          ))}
        </Stack>
      </Grid.Col>
      <Grid.Col span={{ base: 12, md: 4 }}>
        <PlaceholderHelp />
      </Grid.Col>
    </Grid>
  );
}
