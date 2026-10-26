import { Badge, Group, Radio, ScrollArea, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { useFirm, useTaxonomyLabel } from '../../api/auth';
import type { Template } from '../../api/templates';
import { StarterBadge } from '../templates/StarterTemplate';
import { showsTemplateLanguages } from '../templates/templateModel';

export interface TemplatePickerProps {
  templates: Template[];
  value: string | null;
  onChange: (templateId: string) => void;
  error?: string;
}

/**
 * Radio cards of the available templates (name, description, taxonomy, section counts), with the
 * drafts' language for firms that write in several languages and a badge on starter templates.
 */
export function TemplatePicker({ templates, value, onChange, error }: TemplatePickerProps) {
  const { t } = useTranslation('drafts');
  const label = useTaxonomyLabel();
  const showLanguage = showsTemplateLanguages(useFirm(), templates);
  return (
    <Radio.Group
      value={value}
      onChange={onChange}
      label={t('new.templates_label')}
      error={error}
      withAsterisk
    >
      <ScrollArea.Autosize mah={340} type="auto" mt="xs" offsetScrollbars>
        <Stack gap="xs" data-testid="template-picker">
          {templates.map((template) => {
            const aiCount = template.sections.filter((section) => section.kind === 'ai').length;
            const tags = [
              template.case_type ? label('case_type', template.case_type) : null,
              template.procedural_stage ? label('procedural_stage', template.procedural_stage) : null,
              template.objective ? label('objective', template.objective) : null,
            ].filter((tag): tag is string => !!tag);
            return (
              <Radio.Card
                key={template.id}
                value={template.id}
                p="sm"
                radius="md"
                aria-label={template.name}
                data-testid="template-option"
              >
                <Group wrap="nowrap" align="flex-start" gap="sm">
                  <Radio.Indicator mt={2} />
                  <Stack gap={4} style={{ minWidth: 0 }}>
                    <Group gap={6} wrap="wrap">
                      <Text fw={600} size="sm">
                        {template.name}
                      </Text>
                      {template.is_starter && <StarterBadge />}
                      {showLanguage && template.language && (
                        <Badge size="xs" variant="outline" color="gray" data-testid="template-option-language">
                          {t(`templates:languages.${template.language}`, { defaultValue: template.language })}
                        </Badge>
                      )}
                    </Group>
                    {template.description && (
                      <Text size="xs" c="dimmed" lineClamp={2}>
                        {template.description}
                      </Text>
                    )}
                    <Group gap={4} wrap="wrap">
                      {tags.length === 0 ? (
                        <Badge size="xs" variant="outline" color="gray">
                          {t('new.unrestricted')}
                        </Badge>
                      ) : (
                        tags.map((tag) => (
                          <Badge key={tag} size="xs" variant="light" color="gold" styles={{ root: { minWidth: 0, maxWidth: '100%' } }}>
                            {tag}
                          </Badge>
                        ))
                      )}
                      <Text size="xs" c="dimmed">
                        {t('new.sections_count', { count: template.sections.length, ai: aiCount })}
                      </Text>
                    </Group>
                  </Stack>
                </Group>
              </Radio.Card>
            );
          })}
        </Stack>
      </ScrollArea.Autosize>
    </Radio.Group>
  );
}
