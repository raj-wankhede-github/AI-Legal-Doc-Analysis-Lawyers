import { Badge, Group, Stack, Text, Title } from '@mantine/core';
import { IconSparkles, IconTemplate } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { DraftSection } from '../../api/drafts';
import type { ContentLanguage } from '../../api/types';
import { paragraphDomId, paragraphKey, type ParagraphDraftState } from './draftUtils';
import { ParagraphCard } from './ParagraphCard';

export interface DraftSectionViewProps {
  section: DraftSection;
  sectionIndex: number;
  caseId: string;
  activeDomId: string | null;
  /** Language of the draft text (`lang` attribute of the paragraphs, `hu` for Hungarian drafts; `draftLanguage`). */
  lang?: ContentLanguage;
  /** Edit state of the paragraphs (edit mode only). */
  edits?: ReadonlyMap<string, ParagraphDraftState>;
  onEditChange?: (key: string, state: ParagraphDraftState) => void;
}

/** A draft section: numbered title, kind badge and its paragraphs. */
export function DraftSectionView({
  section,
  sectionIndex,
  caseId,
  activeDomId,
  lang,
  edits,
  onEditChange,
}: DraftSectionViewProps) {
  const { t } = useTranslation('drafts');
  const headingId = `draft-section-${sectionIndex}`;
  return (
    <Stack component="section" gap="xs" aria-labelledby={headingId} data-testid="draft-section" data-section-key={section.key}>
      <Group gap="xs" wrap="wrap">
        <Title order={4} id={headingId} style={{ overflowWrap: 'anywhere' }}>
          {section.title || section.key}
        </Title>
        <Badge
          size="sm"
          variant="light"
          color={section.kind === 'ai' ? 'navy' : 'gold'}
          leftSection={
            section.kind === 'ai' ? (
              <IconSparkles size={12} aria-hidden="true" />
            ) : (
              <IconTemplate size={12} aria-hidden="true" />
            )
          }
        >
          {section.kind === 'ai' ? t('section.kind_ai') : t('section.kind_fixed')}
        </Badge>
      </Group>
      {section.paragraphs.length === 0 ? (
        <Text size="sm" c="dimmed">
          {t('section.empty')}
        </Text>
      ) : (
        section.paragraphs.map((paragraph, index) => {
          const domId = paragraphDomId(sectionIndex, index);
          const key = paragraphKey(section.key, paragraph.id);
          return (
            <ParagraphCard
              key={`${paragraph.id}-${index}`}
              domId={domId}
              sectionKind={section.kind}
              sectionTitle={section.title || section.key}
              position={index + 1}
              paragraph={paragraph}
              caseId={caseId}
              active={activeDomId === domId}
              lang={lang}
              editState={edits?.get(key)}
              editKey={edits ? key : undefined}
              onEditChange={edits ? onEditChange : undefined}
            />
          );
        })
      )}
    </Stack>
  );
}
