import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../../test/utils';
import { DiffText } from '../DiffText';
import { diffTexts } from '../draftUtils';

describe('DiffText', () => {
  it('shows a replacement as a deletion, a space and the insertion', () => {
    const parts = diffTexts('[[HIÁNYZÓ: az eljáró bíróság megnevezése]] részére', 'Fővárosi Törvényszék részére');
    renderWithProviders(<DiffText parts={parts} />);
    const text = screen.getByTestId('diff-text');
    const removed = text.querySelector('del[data-diff="removed"]');
    const added = text.querySelector('ins[data-diff="added"]');
    expect(removed).toHaveTextContent('[[HIÁNYZÓ: az eljáró bíróság megnevezése]]');
    expect(added).toHaveTextContent('Fővárosi Törvényszék');
    const separator = text.querySelector('[data-diff="separator"]');
    expect(separator).toHaveAttribute('aria-hidden', 'true');
    expect(separator?.textContent).toBe(' ');
    // visible text: no glued words like "…]]Fővárosi"
    expect(text.textContent).not.toMatch(/\]\]Fővárosi/);
  });

  it('adds no separator when the deletion already ends with a space', () => {
    renderWithProviders(
      <DiffText
        parts={[
          { kind: 'removed', value: 'régi ' },
          { kind: 'added', value: 'új' },
        ]}
      />,
    );
    expect(screen.getByTestId('diff-text').querySelector('[data-diff="separator"]')).toBeNull();
  });
});
