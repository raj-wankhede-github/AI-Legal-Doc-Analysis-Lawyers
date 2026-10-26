import { Text, type TextProps } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { splitMissingMarkers } from './draftUtils';

export interface MarkedTextProps extends Omit<TextProps, 'children'> {
  text: string;
  /** Content language of the text (`lang` attribute; Devanagari gets taller lines, D17). */
  lang?: string;
}

const MARK_STYLE = {
  backgroundColor: 'var(--mantine-color-orange-light)',
  color: 'var(--mantine-color-orange-light-color)',
  fontWeight: 600,
  borderRadius: 4,
  padding: '0 2px',
} as const;

/**
 * Draft text with `[[HIÁNYZÓ: …]]` markers highlighted. The text is split into strings and
 * rendered as React text nodes — markup inside AI output is shown literally, never interpreted.
 */
export function MarkedText({ text, lang, ...props }: MarkedTextProps) {
  const { t } = useTranslation('drafts');
  const segments = splitMissingMarkers(text);
  return (
    <Text component="div" lang={lang} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }} {...props}>
      {segments.map((segment, index) =>
        segment.missing ? (
          <mark key={index} data-missing="true" title={t('paragraph.missing_marker')} style={MARK_STYLE}>
            {segment.text}
          </mark>
        ) : (
          <span key={index}>{segment.text}</span>
        ),
      )}
    </Text>
  );
}
