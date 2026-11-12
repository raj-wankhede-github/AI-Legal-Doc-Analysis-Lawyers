/**
 * Journey 28: tenant isolation in the browser. Firm B's admin (Horváth Legal Kft.) opens the links of
 * firm A's sample case (Kovács & Társai): the case, a case tab, a document in the viewer, a draft
 * and a firm template. Each page says "not found" with only a way back, and nothing on it names the
 * case, its client, the document or the draft. The API answers each read and write with `404
 * not_found`, exactly as for an id that does not exist (nothing tells a guessed id from a real
 * one), the admin endpoints included (a firm A job, a firm A user, firm A's audit trail of that
 * user); the case list and its search do not list the case. Firm A's admin then still finds
 * everything unchanged.
 *
 * Data: the pages and the reads use the sample case and firm A's seeded template, which are only
 * read. The writes, which a regression of either isolation layer would let through, go to objects of
 * the journey's own: firm A's admin makes a case with one document (and so the job that processed
 * it), a template with one fixed section and a draft of it; the role change asks for the role firm
 * A's lawyer already has and the unlock changes nothing that matters, so even then the seed and
 * journeys 03 to 06 are untouched. At the end the case is deleted (its draft with it) and then the
 * template, permanently: no draft uses it any more (FU-25). The file's `afterEach` does both, in that
 * order, after a failure or a timeout too. One AI request of firm A's admin (the draft;
 * the Q&A and analysis endpoints count against the AI limit even when they answer 404, so they are
 * left out) and one upload.
 */
import { randomUUID } from 'node:crypto';
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { CONTRACT_FILE, SAMPLE_CASE_REFERENCE } from '../support/demo';
import { tr } from '../support/i18n';
import {
  adminUsers,
  api,
  apiJson,
  closePage,
  expect,
  findCase,
  listDocuments,
  newSignedInPage,
  pageHeading,
  runDeferredCleanups,
  signInAs,
  test,
  trySignOut,
  uniqueName,
} from './support';
import { FIRM_A_ADMIN, FIRM_A_LAWYER, FIRM_B_ADMIN } from './support-g2';
import {
  caseWithDocuments,
  cleanUpNow,
  deferTemplateDeletion,
  draftDetail,
  startDraft,
  type TemplateRow,
  waitForDraft,
} from './support-g3';

// Deletes the journey's case, then its template, after a failure or a timeout too.
test.afterEach(({ browser }) => runDeferredCleanups(browser));

const CASE = '28 case';
const TEMPLATE = '28 template';

/** What firm A's admin reads before: ids and the words that must not show up in firm B. */
interface FirmAItems {
  caseId: string;
  caseTitle: string;
  clientName: string | null;
  documentId: string;
  filename: string;
  draftId: string;
  draftTitle: string;
  templateId: string;
  templateName: string;
  lawyerId: string;
  /** The lawyer's firm role (the role change probe asks for this very role, which would change nothing). */
  lawyerRole: string;
}

async function readFirmA(page: Page): Promise<FirmAItems> {
  const sample = await findCase(page, SAMPLE_CASE_REFERENCE);
  const detail = await apiJson<{ title: string; client_name: string | null }>(page, `/api/cases/${sample.id}`);
  const [document] = await listDocuments(page, sample.id);
  const [draft] = await apiJson<{ id: string; title: string }[]>(page, `/api/cases/${sample.id}/drafts`);
  const [template] = await apiJson<{ id: string; name: string }[]>(page, '/api/templates');
  const lawyer = (await adminUsers(page)).find((user) => user.email === FIRM_A_LAWYER);
  if (!document || !draft || !template || !lawyer) {
    throw new Error('Firm A lacks a document, draft, template or its lawyer (is the demo seed loaded?)');
  }
  return {
    caseId: sample.id,
    caseTitle: detail.title,
    clientName: detail.client_name,
    documentId: document.id,
    filename: document.filename,
    draftId: draft.id,
    draftTitle: draft.title,
    templateId: template.id,
    templateName: template.name,
    lawyerId: lawyer.id,
    lawyerRole: lawyer.role,
  };
}

/** The journey's own objects in firm A, made for the write probes (see the file's comment). */
interface WriteTargets {
  caseId: string;
  caseTitle: string;
  documentId: string;
  draftId: string;
  templateId: string;
  /** The job that processed the document. */
  jobId: string;
}

/**
 * Makes the write probes' targets as firm A's admin (`page`): a case with one processed document, a
 * template with one fixed section and a draft of it. Their clean-ups are kept with `deferCleanup`, the
 * case's first: the template can be deleted only once the case has taken its draft along.
 */
async function makeWriteTargets(page: Page): Promise<WriteTargets> {
  const title = uniqueName('E2E isolation');
  const { case: created, documents } = await caseWithDocuments(page, CASE, { title }, [CONTRACT_FILE]);
  const [document] = documents;
  if (!document) throw new Error(`${CONTRACT_FILE} was not uploaded`);
  const name = uniqueName('E2E template');
  const template = await apiJson<TemplateRow>(page, '/api/templates', {
    method: 'POST',
    json: {
      name,
      description: 'Journey 28: a target of the cross-tenant write probes.',
      sections: [{ key: 'e2e_fejlec', title: 'Fejléc', kind: 'fixed', fixed_text: 'Ügyszám: {{case.reference_no}}' }],
    },
  });
  deferTemplateDeletion(TEMPLATE, FIRM_A_ADMIN, template.id, name);
  const draftId = await startDraft(page, created.id, template.id, uniqueName('e2e-isolation-draft'));
  await waitForDraft(page, draftId, 1);
  const jobs = await apiJson<{ items: { id: string; case_id: string | null }[] }>(page, '/api/admin/jobs?limit=50');
  const job = jobs.items.find((item) => item.case_id === created.id);
  if (!job) throw new Error(`No job of the case ${created.id} among the firm's latest 50`);
  return {
    caseId: created.id,
    caseTitle: created.title,
    documentId: document.id,
    draftId,
    templateId: template.id,
    jobId: job.id,
  };
}

/** The `error` part of an API error body (code, message, details; without the request id). */
function errorPart(body: unknown): unknown {
  return typeof body === 'object' && body !== null ? (body as Record<string, unknown>)['error'] : body;
}

test("28 another firm's case, document, draft and template stay hidden", async ({ page, browser }) => {
  const firmA = await newSignedInPage(browser, FIRM_A_ADMIN);
  try {
    const items = await readFirmA(firmA);
    const hidden = [items.caseTitle, SAMPLE_CASE_REFERENCE, items.filename, items.draftTitle, items.templateName];
    if (items.clientName) hidden.push(items.clientName);
    const unknown = randomUUID();
    const targets = await makeWriteTargets(firmA);

    await signInAs(page, FIRM_B_ADMIN);

    /** The page names nothing of firm A. */
    const expectNothingShown = async (url: string): Promise<void> => {
      const text = await page.locator('main').innerText();
      for (const secret of hidden) expect(text, `${url} shows "${secret}"`).not.toContain(secret);
    };

    await test.step('the pages say "not found" with only a way back', async () => {
      for (const url of [`/cases/${items.caseId}`, `/cases/${items.caseId}/documents`]) {
        await page.goto(url);
        await expect(page.getByText(tr('cases:detail.not_found_title'), { exact: true })).toBeVisible({
          timeout: CONTENT_TIMEOUT,
        });
        await expect(page.getByText(tr('cases:detail.not_found_text'), { exact: true })).toBeVisible();
        await expect(page.getByRole('link', { name: tr('cases:detail.back_to_list'), exact: true })).toHaveAttribute(
          'href',
          '/cases',
        );
        await expect(page.getByRole('tab')).toHaveCount(0);
        await expectNothingShown(url);
      }

      const documentUrl = `/cases/${items.caseId}/documents/${items.documentId}`;
      await page.goto(documentUrl);
      await expect(page.getByText(tr('errors:not_found'), { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      // The case is out of reach as well: the header's and the empty state's way back lead to the case
      // list, not to the case's documents (another not-found page); the breadcrumbs leave the case out.
      const backToCases = page.getByRole('link', { name: tr('cases:detail.back_to_list'), exact: true });
      await expect(backToCases).toHaveCount(2);
      for (const link of await backToCases.all()) await expect(link).toHaveAttribute('href', '/cases');
      await expect(page.getByRole('link', { name: tr('documents:viewer.back'), exact: true })).toHaveCount(0);
      await expect(page.locator(`main a[href^="/cases/${items.caseId}"]`)).toHaveCount(0);
      await expectNothingShown(documentUrl);

      const draftUrl = `/cases/${items.caseId}/drafts/${items.draftId}`;
      await page.goto(draftUrl);
      await expect(pageHeading(page, tr('drafts:not_found_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByText(tr('drafts:not_found_text'), { exact: true })).toBeVisible();
      // The case is out of reach as well: the way back leads to the case list, not to its drafts.
      await expect(page.getByRole('link', { name: tr('cases:detail.back_to_list'), exact: true })).toHaveAttribute(
        'href',
        '/cases',
      );
      await expectNothingShown(draftUrl);

      const templateUrl = `/templates/${items.templateId}`;
      await page.goto(templateUrl);
      await expect(pageHeading(page, tr('templates:editor.not_found_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByText(tr('templates:editor.not_found_text'), { exact: true })).toBeVisible();
      await expectNothingShown(templateUrl);

      // Firm B's case list does not know the case, searched by its number or title.
      for (const query of [SAMPLE_CASE_REFERENCE, items.caseTitle.slice(0, 20)]) {
        const path = `/api/cases?q=${encodeURIComponent(query)}&limit=50`;
        const listed = await apiJson<{ items: { id: string }[] }>(page, path);
        expect(listed.items.map((item) => item.id), `GET /api/cases?q=${query}`).not.toContain(items.caseId);
      }
    });

    await test.step('the API answers 404, exactly as for an id that does not exist', async () => {
      const reads: [string, string][] = [
        [`/api/cases/${items.caseId}`, `/api/cases/${unknown}`],
        [`/api/cases/${items.caseId}/documents`, `/api/cases/${unknown}/documents`],
        [`/api/cases/${items.caseId}/drafts`, `/api/cases/${unknown}/drafts`],
        [`/api/cases/${items.caseId}/qa`, `/api/cases/${unknown}/qa`],
        [`/api/cases/${items.caseId}/analyses`, `/api/cases/${unknown}/analyses`],
        [`/api/cases/${items.caseId}/search?q=k%C3%B6tb%C3%A9r`, `/api/cases/${unknown}/search?q=k%C3%B6tb%C3%A9r`],
        [`/api/documents/${items.documentId}`, `/api/documents/${unknown}`],
        [`/api/documents/${items.documentId}/file`, `/api/documents/${unknown}/file`],
        [`/api/documents/${items.documentId}/pages/1`, `/api/documents/${unknown}/pages/1`],
        [`/api/drafts/${items.draftId}`, `/api/drafts/${unknown}`],
        [`/api/drafts/${items.draftId}/versions/1/export.docx`, `/api/drafts/${unknown}/versions/1/export.docx`],
        [`/api/templates/${items.templateId}`, `/api/templates/${unknown}`],
      ];
      for (const [real, guessed] of reads) {
        const answer = await api(page, real);
        const reference = await api(page, guessed);
        expect(answer.status, `GET ${real}`).toBe(404);
        expect(answer.code, `GET ${real}`).toBe('not_found');
        expect(errorPart(answer.body), `GET ${real} answers like an unknown id`).toEqual(errorPart(reference.body));
      }

      // On the journey's own objects (or, for firm A's lawyer, a change to what is already there): a regression
      // that let one through would change nothing the seed or other journeys need.
      const writes: { method: 'PATCH' | 'DELETE' | 'POST'; path: string; guessed: string; json?: unknown }[] = [
        {
          method: 'PATCH',
          path: `/api/cases/${targets.caseId}`,
          guessed: `/api/cases/${unknown}`,
          json: { title: 'Taken over' },
        },
        { method: 'DELETE', path: `/api/cases/${targets.caseId}`, guessed: `/api/cases/${unknown}` },
        { method: 'DELETE', path: `/api/documents/${targets.documentId}`, guessed: `/api/documents/${unknown}` },
        { method: 'DELETE', path: `/api/drafts/${targets.draftId}`, guessed: `/api/drafts/${unknown}` },
        { method: 'DELETE', path: `/api/templates/${targets.templateId}`, guessed: `/api/templates/${unknown}` },
        {
          method: 'DELETE',
          path: `/api/templates/${targets.templateId}?permanent=true`,
          guessed: `/api/templates/${unknown}?permanent=true`,
        },
        {
          method: 'PATCH',
          path: `/api/admin/users/${items.lawyerId}`,
          guessed: `/api/admin/users/${unknown}`,
          json: { role: items.lawyerRole },
        },
        {
          method: 'POST',
          path: `/api/admin/users/${items.lawyerId}/unlock`,
          guessed: `/api/admin/users/${unknown}/unlock`,
        },
        { method: 'POST', path: `/api/admin/jobs/${targets.jobId}/retry`, guessed: `/api/admin/jobs/${unknown}/retry` },
      ];
      for (const write of writes) {
        const answer = await api(page, write.path, { method: write.method, json: write.json });
        const reference = await api(page, write.guessed, { method: write.method, json: write.json });
        expect(answer.status, `${write.method} ${write.path}`).toBe(404);
        expect(answer.code, `${write.method} ${write.path}`).toBe('not_found');
        expect(errorPart(answer.body)).toEqual(errorPart(reference.body));
      }

      // Firm A's audit trail of its lawyer is not firm B's: nothing to list.
      const trail = await apiJson<{ items: unknown[]; total: number }>(page, `/api/admin/audit?actor_id=${items.lawyerId}`);
      expect(trail.total, "firm A's audit entries listed to firm B").toBe(0);
      expect((await adminUsers(page)).map((user) => user.email)).not.toContain(FIRM_A_LAWYER);
    });

    await test.step('firm A still has everything, unchanged', async () => {
      const after = await readFirmA(firmA);
      expect(after.caseTitle).toBe(items.caseTitle);
      expect(after.documentId).toBe(items.documentId);
      expect(after.draftId).toBe(items.draftId);
      const template = await apiJson<{ is_active: boolean }>(firmA, `/api/templates/${items.templateId}`);
      expect(template.is_active).toBe(true);
      const lawyer = (await adminUsers(firmA)).find((user) => user.email === FIRM_A_LAWYER);
      expect(lawyer?.role).toBe(items.lawyerRole);
      // The objects the writes were tried on, too.
      const own = await apiJson<{ title: string }>(firmA, `/api/cases/${targets.caseId}`);
      expect(own.title, 'the case the writes were tried on').toBe(targets.caseTitle);
      expect((await listDocuments(firmA, targets.caseId)).map((document) => document.id)).toEqual([targets.documentId]);
      expect((await draftDetail(firmA, targets.draftId)).current_version_no).toBe(1);
      const ownTemplate = await apiJson<{ is_active: boolean }>(firmA, `/api/templates/${targets.templateId}`);
      expect(ownTemplate.is_active, 'the template the writes were tried on').toBe(true);
    });
  } finally {
    await cleanUpNow(firmA, CASE);
    await cleanUpNow(firmA, TEMPLATE);
    await closePage(firmA);
    await trySignOut(page);
  }
});
