import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { FileName } from '../FileName';

/** The rendered name and, for each `<wbr>`, the text in front of it. */
function rendered(name: string) {
  const { container } = render(
    <a href="/doc" aria-label={`Open ${name}`}>
      <FileName name={name} />
    </a>,
  );
  const link = container.querySelector('a')!;
  const before = [...link.childNodes].flatMap((node, index, nodes) =>
    node.nodeName === 'WBR' ? [nodes[index - 1]?.textContent ?? ''] : [],
  );
  return { link, before, wbrs: link.querySelectorAll('wbr').length };
}

describe('FileName', () => {
  it('renders exactly the file name as text', () => {
    for (const name of ['02_atadas_atveteli_jegyzokonyv.docx', '03_cheque_return_memo_scanned.pdf', 'a-b_c.d.pdf']) {
      expect(rendered(name).link.textContent).toBe(name);
    }
  });

  it('offers a break only after "_", "-" and ".", and none before the extension', () => {
    const { before, wbrs } = rendered('02_atadas_atveteli_jegyzokonyv.docx');
    expect(wbrs).toBe(3);
    expect(before).toEqual(['02_', 'atadas_', 'atveteli_']);
    expect(rendered('notice-under-section-138.v2.pdf').before).toEqual(['notice-', 'under-', 'section-', '138.']);
    // Repeated separators each allow a break; a separator at the end has nothing after it to break before.
    expect(rendered('a__b.').before).toEqual(['a_', '_']);
    expect(rendered('.gitignore').wbrs).toBe(0);
  });

  it('adds no break to a name without separators, nor inside Devanagari text', () => {
    expect(rendered('Vertragsunterlagen').wbrs).toBe(0);
    const devanagari = rendered('चेक_वापसी.pdf');
    expect(devanagari.link.textContent).toBe('चेक_वापसी.pdf');
    expect(devanagari.before).toEqual(['चेक_']);
    expect(rendered('').link.textContent).toBe('');
  });

  it('leaves the accessible name of the surrounding link unchanged', () => {
    const { link } = rendered('02_atadas_atveteli_jegyzokonyv.docx');
    expect(link).toHaveAccessibleName('Open 02_atadas_atveteli_jegyzokonyv.docx');
    const { container } = render(
      <h2>
        <FileName name="01_vallalkozasi_szerzodes.pdf" />
      </h2>,
    );
    expect(container.querySelector('h2')).toHaveAccessibleName('01_vallalkozasi_szerzodes.pdf');
  });
});
