/**
 * Drafting texts that follow the firm's legal profile: India-profile firms see Indian examples in
 * the guidance and feedback placeholders, the starter-template badge and the drafts' language in
 * the template picker; Hungarian firms keep their texts and see no language.
 */
import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { DraftSection } from '../../../api/drafts';
import type { Me } from '../../../api/types';
import { installFetchMock } from '../../../test/fetchMock';
import { makeIndiaFirm, makeMe, makeTaxonomy } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { NewDraftModal } from '../NewDraftModal';
import { RevisionBox } from '../RevisionBox';
import { TemplatePicker } from '../TemplatePicker';
import { CASE_ID, DRAFT_ID, makeTemplate } from './draftFixtures';

const INDIA_ME = makeMe({ locale: 'en', firm: makeIndiaFirm() });
const HUNGARY_ME_EN = makeMe({ locale: 'en' });

const NOTICE_MR = makeTemplate({
  id: '70000000-0000-4000-8000-0000000000b1',
  name: 'कायदेशीर नोटीस – कलम १३८',
  language: 'mr',
  is_starter: true,
});
const COMPLAINT_EN = makeTemplate({
  id: '70000000-0000-4000-8000-0000000000b2',
  name: 'Complaint u/s 138 NI Act',
  language: 'en',
  is_starter: false,
});

const SECTION: DraftSection = { key: 'facts', title: 'Facts', kind: 'ai', paragraphs: [], missing_information: [] };

function renderNewDraft(me: Me) {
  installFetchMock()
    .on('GET', '/api/taxonomy', makeTaxonomy())
    .on('GET', '/api/templates', [NOTICE_MR, COMPLAINT_EN]);
  return renderWithProviders(
    <NewDraftModal caseId={CASE_ID} opened onClose={() => {}} caseType={null} proceduralStage={null} />,
    { me },
  );
}

describe('new draft dialog', () => {
  it('shows the Indian guidance example, the starter badge and the drafts language to an India-profile firm', async () => {
    renderNewDraft(INDIA_ME);
    expect(await screen.findByRole('textbox', { name: /Lawyer guidance/ })).toHaveAttribute(
      'placeholder',
      'E.g. State that the complaint is filed within one month of the cause of action.',
    );
    const options = await screen.findAllByTestId('template-option');
    expect(options).toHaveLength(2);
    expect(within(options[0]!).getByTestId('starter-badge')).toHaveTextContent('Starter template');
    expect(within(options[0]!).getByTestId('template-option-language')).toHaveTextContent('Marathi');
    expect(within(options[1]!).queryByTestId('starter-badge')).not.toBeInTheDocument();
    expect(within(options[1]!).getByTestId('template-option-language')).toHaveTextContent('English');
  });

  it('keeps the general guidance example and shows no language to a Hungarian firm', async () => {
    installFetchMock().on('GET', '/api/taxonomy', makeTaxonomy()).on('GET', '/api/templates', [makeTemplate()]);
    renderWithProviders(
      <NewDraftModal caseId={CASE_ID} opened onClose={() => {}} caseType={null} proceduralStage={null} />,
      { me: HUNGARY_ME_EN },
    );
    expect(await screen.findByRole('textbox', { name: /Lawyer guidance/ })).toHaveAttribute(
      'placeholder',
      'E.g. also claim late-payment interest and the recovery cost lump sum.',
    );
    await screen.findAllByTestId('template-option');
    expect(screen.queryByTestId('template-option-language')).not.toBeInTheDocument();
    expect(screen.queryByTestId('starter-badge')).not.toBeInTheDocument();
  });
});

describe('template picker', () => {
  it('names the drafts language in the UI language (Hindi interface)', async () => {
    renderWithProviders(<TemplatePicker templates={[NOTICE_MR]} value={null} onChange={() => {}} />, {
      me: makeMe({ locale: 'hi', firm: makeIndiaFirm() }),
    });
    // The account language (Hindi) is applied once its bundle has loaded.
    await waitFor(() => expect(screen.getByTestId('template-option-language')).toHaveTextContent('मराठी'));
    expect(screen.getByTestId('starter-badge')).toHaveTextContent('प्रारंभिक टेम्पलेट');
  });
});

describe('revision feedback', () => {
  it('shows the Indian feedback example to an India-profile firm', async () => {
    installFetchMock();
    renderWithProviders(<RevisionBox draftId={DRAFT_ID} sections={[SECTION]} disabledReason={null} />, { me: INDIA_ME });
    expect(await screen.findByRole('textbox', { name: /Feedback for the AI/ })).toHaveAttribute(
      'placeholder',
      "E.g. Add that the drawer's reply admits receipt of the notice.",
    );
  });

  it('keeps the general feedback example for a Hungarian firm', async () => {
    installFetchMock();
    renderWithProviders(<RevisionBox draftId={DRAFT_ID} sections={[SECTION]} disabledReason={null} />, {
      me: HUNGARY_ME_EN,
    });
    expect(await screen.findByRole('textbox', { name: /Feedback for the AI/ })).toHaveAttribute(
      'placeholder',
      'E.g. give more weight to the handover of 14 July 2026 in the facts and use a firmer tone.',
    );
  });
});
