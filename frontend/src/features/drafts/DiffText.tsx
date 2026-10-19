import { Text, VisuallyHidden } from '@mantine/core';
import { Fragment } from 'react';
import { useTranslation } from 'react-i18next';
import type { DiffPart } from './draftUtils';

const ADDED_STYLE = {
  backgroundColor: 'var(--mantine-color-green-light)',
  color: 'var(--mantine-color-green-light-color)',
  textDecoration: 'none',
  borderRadius: 3,
} as const;

const REMOVED_STYLE = {
  backgroundColor: 'var(--mantine-color-red-light)',
  color: 'var(--mantine-color-red-light-color)',
  textDecoration: 'line-through',
  borderRadius: 3,
} as const;

export interface DiffTextProps {
  parts: DiffPart[];
}

/** A deletion directly followed by an insertion is shown with a space between the two. */
function needsSeparator(part: DiffPart, next: DiffPart | undefined): boolean {
  return part.kind === 'removed' && next?.kind === 'added' && !/\s$/.test(part.value) && !/^\s/.test(next.value);
}

/**
 * Renders diff parts as React text nodes: insertions in green `<ins>`, deletions in red
 * struck-through `<del>`. Screen readers get a visually hidden "[beszúrva:]" / "[törölve:]" cue.
 */
export function DiffText({ parts }: DiffTextProps) {
  const { t } = useTranslation('drafts');
  return (
    <Text component="div" size="sm" lh={1.7} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }} data-testid="diff-text">
      {parts.map((part, index) => {
        if (part.kind === 'added') {
          return (
            <Fragment key={index}>
              <VisuallyHidden>{t('diff.added_marker')}</VisuallyHidden>
              <ins data-diff="added" style={ADDED_STYLE}>
                {part.value}
              </ins>
            </Fragment>
          );
        }
        if (part.kind === 'removed') {
          return (
            <Fragment key={index}>
              <VisuallyHidden>{t('diff.removed_marker')}</VisuallyHidden>
              <del data-diff="removed" style={REMOVED_STYLE}>
                {part.value}
              </del>
              {needsSeparator(part, parts[index + 1]) && (
                <span aria-hidden="true" data-diff="separator">
                  {' '}
                </span>
              )}
            </Fragment>
          );
        }
        return (
          <span key={index} data-diff="equal">
            {part.value}
          </span>
        );
      })}
    </Text>
  );
}
