import { Badge, Checkbox, Group, Paper, Stack, Text, Textarea } from '@mantine/core';
import { IconMessageExclamation, IconPencil } from '@tabler/icons-react';
import { memo, useContext } from 'react';
import { useTranslation } from 'react-i18next';
import { MAX_PARAGRAPH_TEXT, type DraftParagraph } from '../../api/drafts';
import type { SectionKind } from '../../api/templates';
import type { ContentLanguage } from '../../api/types';
import { SourceChip, SupportBadge } from '../../components';
import { CaseDocumentIdsContext, isDeletedSource } from '../analysis/deletedSources';
import { cleanMultiline, hasMissingMarker, paragraphFlag, type ParagraphDraftState, type ParagraphFlag } from './draftUtils';
import { MarkedText } from './MarkedText';

const FLAG_BORDER: Record<ParagraphFlag, string> = {
  none: 'var(--mantine-color-default-border)',
  review: 'var(--mantine-color-yellow-6)',
  no_source: 'var(--mantine-color-red-6)',
};

/** Visually hidden but available to assistive technology. */
const SR_ONLY = {
  position: 'absolute',
  width: 1,
  height: 1,
  padding: 0,
  margin: -1,
  overflow: 'hidden',
  clip: 'rect(0, 0, 0, 0)',
  whiteSpace: 'nowrap',
  border: 0,
} as const;

export interface ParagraphCardProps {
  domId: string;
  sectionKind: SectionKind;
  sectionTitle: string;
  /** 1-based position within the section. */
  position: number;
  paragraph: DraftParagraph;
  caseId: string;
  /** Target of the "next flagged paragraph" navigation. */
  active: boolean;
  /** Language of the paragraph text (`lang` attribute, D17 line height for Devanagari). */
  lang?: ContentLanguage;
  /** Edit state (edit mode only). */
  editState?: ParagraphDraftState;
  /** Paragraph key passed back to `onEditChange`. */
  editKey?: string;
  onEditChange?: (key: string, state: ParagraphDraftState) => void;
}

/**
 * One draft paragraph: text with `[[HIÁNYZÓ: …]]` highlighting, grounding badge, source chips
 * (grey for a document deleted from the case, `CaseDocumentIdsContext`) and review note. Flagged
 * paragraphs get an amber (needs checking) or red (AI text without a source) left border. In edit
 * mode the text becomes a textarea.
 */
export const ParagraphCard = memo(function ParagraphCard({
  domId,
  sectionKind,
  sectionTitle,
  position,
  paragraph,
  caseId,
  active,
  lang,
  editState,
  editKey,
  onEditChange,
}: ParagraphCardProps) {
  const { t } = useTranslation('drafts');
  const documentIds = useContext(CaseDocumentIdsContext);
  const flag = paragraphFlag(sectionKind, paragraph);
  const editing = editState !== undefined && editKey !== undefined && onEditChange !== undefined;
  const cleanedLength = editing ? cleanMultiline(editState.text).length : 0;

  return (
    <Paper
      id={domId}
      tabIndex={-1}
      withBorder
      p="sm"
      data-testid="draft-paragraph"
      data-flag={flag}
      data-active={active || undefined}
      style={{
        borderLeft: `4px solid ${FLAG_BORDER[flag]}`,
        outline: active ? '2px solid var(--mantine-color-navy-4)' : undefined,
        outlineOffset: 2,
        scrollMarginTop: 96,
      }}
    >
      <Stack gap="xs">
        {(sectionKind === 'ai' || paragraph.needs_review || paragraph.edited) && (
          <Group gap={6} wrap="wrap">
            {sectionKind === 'ai' && <SupportBadge support={paragraph.support} size="xs" />}
            {paragraph.needs_review && (
              <Badge size="xs" color="yellow" variant="light" data-testid="paragraph-needs-review">
                {t('review.needs_review')}
              </Badge>
            )}
            {paragraph.edited && (
              <Badge size="xs" color="gray" variant="light" leftSection={<IconPencil size={10} aria-hidden="true" />}>
                {t('paragraph.edited')}
              </Badge>
            )}
          </Group>
        )}

        {editing ? (
          <Stack gap={4}>
            <Textarea
              label={t('paragraph.text_label', { section: sectionTitle, index: position })}
              labelProps={{ style: SR_ONLY }}
              value={editState.text}
              onChange={(event) =>
                onEditChange(editKey, { ...editState, text: event.currentTarget.value })
              }
              lang={lang}
              minRows={2}
              maxRows={20}
              error={cleanedLength > MAX_PARAGRAPH_TEXT ? t('paragraph.too_long', { max: MAX_PARAGRAPH_TEXT }) : undefined}
              data-testid="paragraph-editor"
            />
            {cleanMultiline(editState.text) === '' && (
              <Text size="xs" c="red.7">
                {t('paragraph.remove_hint')}
              </Text>
            )}
            {paragraph.needs_review ? (
              <Checkbox
                size="xs"
                label={t('paragraph.reviewed')}
                description={hasMissingMarker(editState.text) ? t('paragraph.reviewed_marker_hint') : undefined}
                checked={editState.reviewed}
                onChange={(event) =>
                  onEditChange(editKey, { ...editState, reviewed: event.currentTarget.checked })
                }
              />
            ) : (
              // Any other paragraph can be flagged by hand: a doubtful one, or one marked reviewed by mistake.
              <Checkbox
                size="xs"
                label={t('paragraph.flag')}
                checked={editState.flagged}
                onChange={(event) =>
                  onEditChange(editKey, { ...editState, flagged: event.currentTarget.checked })
                }
              />
            )}
          </Stack>
        ) : (
          // An inline `lh` would override the taller Devanagari line height of global.css (D17).
          <MarkedText text={paragraph.text} lang={lang} size="sm" lh={lang === 'hi' || lang === 'mr' ? undefined : 1.6} />
        )}

        {paragraph.review_note && (
          <Group gap={6} wrap="nowrap" align="flex-start" data-testid="paragraph-review-note">
            <IconMessageExclamation
              size={16}
              color="var(--mantine-color-yellow-7)"
              aria-hidden="true"
              style={{ flexShrink: 0, marginTop: 2 }}
            />
            <Text size="xs" c="dimmed">
              <Text span fw={600} size="xs">
                {t('paragraph.review_note')}:{' '}
              </Text>
              {paragraph.review_note}
            </Text>
          </Group>
        )}

        {paragraph.sources.length > 0 && (
          <Group gap={6} wrap="wrap" aria-label={t('paragraph.sources')}>
            {paragraph.sources.map((source, index) => (
              <SourceChip
                key={`${source.chunk_id ?? source.ref}-${index}`}
                source={source}
                caseId={caseId}
                deleted={isDeletedSource(source, documentIds)}
              />
            ))}
          </Group>
        )}
      </Stack>
    </Paper>
  );
});
