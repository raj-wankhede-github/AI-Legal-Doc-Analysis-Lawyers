import { describe, expect, it } from 'vitest';
import i18n from '../index';
import { displayPageLabel } from '../pageLabel';

const english = (page: number): string => i18n.getFixedT('en', 'documents')('page_label', { page });
const hungarian = (page: number): string => i18n.getFixedT('hu', 'documents')('page_label', { page });

describe('displayPageLabel', () => {
  it('shows stored PDF page labels in the UI language', () => {
    expect(displayPageLabel('1. oldal', english)).toBe('Page 1');
    expect(displayPageLabel('12. oldal', english)).toBe('Page 12');
    expect(displayPageLabel('3. oldal', hungarian)).toBe('3. oldal');
  });

  it('leaves every other label as stored', () => {
    for (const label of ['¶ 1–12', '¶ 4', 'oldal', '1. oldal / 4', 'x 1. oldal', '1.oldal', '']) {
      expect(displayPageLabel(label, english)).toBe(label);
    }
  });
});
