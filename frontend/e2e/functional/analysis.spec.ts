/**
 * Journey 35: the guided analysis after the facts step, as firm A's lawyer on a case of the run with
 * the four sample text documents (the demo provider recognises them and writes the sample case's
 * analysis).
 *
 * Before any run the later steps recommend the earlier ones (the soft gate names what is missing and
 * leads there). The facts step, then step 2 (legal issues, with the lawyer's guidance) and step 3
 * (evidence and gaps) run one after the other from the *Next* buttons; each result matches the stored
 * run (issues and their strength, missing evidence, contradictions, assessed assertions, the source
 * verification summary, the provenance footer). Step 2 is then run again with other guidance: a new
 * run, the old one kept and still shown from the run history with its own guidance, and step 3 now
 * warns that an earlier step was updated since its result. The case overview's workflow shows the three
 * steps done and the draft next.
 *
 * Data: a case with four documents and four analysis runs, deleted at the end (also after a failure
 * or a timeout: `deferCleanup`, the file's `afterEach`). AI: 4 requests of the lawyer per run (of 30 per
 * hour; journeys 05, 06 and 37 add 4 more); uploads: 4.
 */
import type { Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { escapeRegExp, tr } from '../support/i18n';
import {
  apiJson,
  expect,
  failOnRateLimit,
  pageHeading,
  runDeferredCleanups,
  selectCaseTab,
  signInAs,
  test,
  trySignOut,
  uniqueName,
} from './support';
import {
  AI_TIMEOUT,
  caseWithDocuments,
  cleanUpNow,
  FIRM_A_LAWYER,
  SAMPLE_TEXT_FILES,
} from './support-g3';

type Step = 'facts' | 'issues' | 'evidence';

/** A row of `GET /api/cases/{id}/analyses`. */
interface RunSummaryRow {
  id: string;
  step: Step;
  status: string;
  created_at: string;
}

/** `GET /api/analyses/{id}` (the fields the journey reads). */
interface RunRow extends RunSummaryRow {
  instructions: string | null;
  model: string | null;
  prompt_version: string | null;
  result: {
    review: { items_total: number; supported: number; unverified: number; no_source: number };
    issues?: { title: string; position_strength: string }[];
    overall_assessment?: string;
    items?: { claim: string; status: string }[];
    missing_evidence?: { description: string; priority: string }[];
    contradictions?: unknown[];
  } | null;
}

/** The stepper's button of `step` (its accessible name is the text it shows, "<label> <state>"). */
function stepButton(page: Page, step: Step, state?: 'none' | 'succeeded'): Locator {
  const label = escapeRegExp(tr(`analysis:steps.${step}.label`));
  const suffix = state ? escapeRegExp(tr(`analysis:step_state.${state}`)) : '.+';
  return page
    .getByRole('group', { name: tr('analysis:stepper_label'), exact: true })
    .getByRole('button', { name: new RegExp(`^${label} ${suffix}$`) });
}

/** The panel of the step shown. */
function panel(page: Page, step: Step): Locator {
  return page.getByTestId(`step-panel-${step}`);
}

/** Starts the step shown with its run button and returns the new run's id (`202`). */
async function runStep(page: Page, caseId: string, step: Step): Promise<string> {
  const path = `/api/cases/${caseId}/analyses`;
  const [response] = await Promise.all([
    page.waitForResponse(
      (candidate: Response) => candidate.request().method() === 'POST' && new URL(candidate.url()).pathname === path,
      { timeout: CONTENT_TIMEOUT },
    ),
    panel(page, step).getByTestId('run-analysis').click(),
  ]);
  failOnRateLimit(`Starting the ${step} step`, 'ai', response.status(), response.headers()['retry-after']);
  expect(response.status(), `POST /analyses (${step})`).toBe(202);
  expect(response.request().postDataJSON()).toMatchObject({ step });
  const run = (await response.json()) as { id: string };
  // The run's result replaces the live status once it has finished.
  await expect(panel(page, step).locator(`[data-testid="run-result"][data-run-id="${run.id}"]`)).toBeVisible({
    timeout: AI_TIMEOUT,
  });
  await expect(panel(page, step).getByTestId('run-status')).toHaveCount(0);
  return run.id;
}

/** The stored run, which must have succeeded with a result. */
async function storedRun(page: Page, runId: string): Promise<RunRow & { result: NonNullable<RunRow['result']> }> {
  const run = await apiJson<RunRow>(page, `/api/analyses/${runId}`);
  expect(run.status, `the run ${run.step}`).toBe('succeeded');
  if (!run.result) throw new Error(`The ${run.step} run has no result`);
  return { ...run, result: run.result };
}

/** The result's source verification summary and footer match the stored run. */
async function expectReviewAndFooter(result: Locator, run: RunRow & { result: NonNullable<RunRow['result']> }) {
  const { review } = run.result;
  await expect(result.getByTestId('review-summary')).toHaveText(
    tr('analysis:review.summary', {
      total: review.items_total,
      supported: review.supported,
      unverified: review.unverified,
      no_source: review.no_source,
    }),
  );
  const footer = result.getByTestId('run-footer');
  if (run.model) await expect(footer).toContainText(tr('analysis:footer.model', { model: run.model }));
  if (run.prompt_version) {
    await expect(footer).toContainText(tr('analysis:footer.prompt', { version: run.prompt_version }));
  }
}

test.afterEach(({ browser }) => runDeferredCleanups(browser));

test('35 analysis steps 2 and 3, the run history and a re-run', async ({ page }) => {
  // Four analysis runs one after the other: more than the default 180 s on a busy machine.
  test.setTimeout(300_000);
  const CLEANUP = '35 case';
  await signInAs(page, FIRM_A_LAWYER);
  try {
    const title = uniqueName('E2E analysis');
    const { case: created } = await caseWithDocuments(page, CLEANUP, { title }, SAMPLE_TEXT_FILES);
    const caseId = created.id;
    const guidanceA = `Focus on the delay penalty (${uniqueName('e2e-a')}).`;
    const guidanceB = `Focus on the set-off instead (${uniqueName('e2e-b')}).`;
    let issuesA = '';
    let issuesB = '';
    let evidenceId = '';

    await test.step('before any run, the later steps recommend the earlier ones', async () => {
      await page.goto(`/cases/${caseId}/analysis?step=evidence`);
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      for (const step of ['facts', 'issues', 'evidence'] as const) {
        await expect(stepButton(page, step, 'none')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      }
      const facts = tr('analysis:steps.facts.label');
      const issues = tr('analysis:steps.issues.label');
      const gate = panel(page, 'evidence').getByTestId('soft-gate');
      await expect(gate).toContainText(tr('analysis:soft_gate.title'));
      await expect(gate).toContainText(tr('analysis:soft_gate.missing', { steps: `${facts}, ${issues}` }));
      const goTo = (step: string): { name: string; exact: true } => ({
        name: tr('analysis:actions.go_to_step', { step }),
        exact: true,
      });
      await gate.getByRole('button', goTo(issues)).click();
      await expect(page).toHaveURL(/[?&]step=issues(&|$)/);
      const issuesGate = panel(page, 'issues').getByTestId('soft-gate');
      await expect(issuesGate).toContainText(tr('analysis:soft_gate.missing', { steps: facts }));
      await issuesGate.getByRole('button', goTo(facts)).click();
      await expect(page).toHaveURL(/[?&]step=facts(&|$)/);
      await expect(panel(page, 'facts').getByTestId('soft-gate')).toHaveCount(0);
      await expect(panel(page, 'facts').getByText(tr('analysis:empty.title'), { exact: true })).toBeVisible();
    });

    await test.step('step 1, then step 2 with guidance from the "Next" button', async () => {
      await expect(panel(page, 'facts').getByTestId('run-analysis')).toHaveText(tr('analysis:actions.run'));
      await runStep(page, caseId, 'facts');
      await expect(stepButton(page, 'facts', 'succeeded')).toBeVisible();
      const next = tr('analysis:actions.next_step', { step: tr('analysis:steps.issues.label') });
      await panel(page, 'facts').getByRole('button', { name: next, exact: true }).click();
      await expect(page).toHaveURL(/[?&]step=issues(&|$)/);
      await expect(panel(page, 'issues').getByTestId('soft-gate')).toHaveCount(0);

      await panel(page, 'issues')
        .getByRole('textbox', { name: tr('analysis:guidance.label'), exact: true })
        .fill(guidanceA);
      issuesA = await runStep(page, caseId, 'issues');
      await expect(stepButton(page, 'issues', 'succeeded')).toBeVisible();
      const run = await storedRun(page, issuesA);
      expect(run.instructions).toBe(guidanceA);
      const issues = run.result.issues ?? [];
      expect(issues.length, 'legal issues found in the sample documents').toBeGreaterThan(0);
      const result = panel(page, 'issues').getByTestId('run-result');
      await expect(result.getByTestId('instructions-used')).toContainText(guidanceA);
      const overall = (run.result.overall_assessment ?? '').trim();
      await expect(result.getByTestId('issues-overall')).toContainText(overall.slice(0, 60));
      const items = result.getByTestId('issue-item');
      await expect(items).toHaveCount(issues.length);
      for (const [index, issue] of issues.entries()) {
        await expect(items.nth(index)).toContainText(`${index + 1}. ${issue.title}`);
        await expect(items.nth(index).locator(`[data-strength="${issue.position_strength}"]`)).toHaveText(
          tr(`analysis:issues.strength.${issue.position_strength}`),
        );
      }
      await expectReviewAndFooter(result, run);
      // Everything starts expanded; "Collapse all" and "Expand all" toggle the issues.
      const controls = items.locator('button[aria-expanded]');
      await expect(controls.first()).toHaveAttribute('aria-expanded', 'true');
      if (issues.length > 1) {
        await result.getByRole('button', { name: tr('analysis:actions.collapse_all'), exact: true }).click();
        await expect(controls.first()).toHaveAttribute('aria-expanded', 'false');
        await result.getByRole('button', { name: tr('analysis:actions.expand_all'), exact: true }).click();
        await expect(controls.first()).toHaveAttribute('aria-expanded', 'true');
      }
    });

    await test.step('step 3: missing evidence, contradictions and the assessed assertions', async () => {
      const next = tr('analysis:actions.next_step', { step: tr('analysis:steps.evidence.label') });
      await panel(page, 'issues').getByRole('button', { name: next, exact: true }).click();
      await expect(page).toHaveURL(/[?&]step=evidence(&|$)/);
      await expect(panel(page, 'evidence').getByTestId('soft-gate')).toHaveCount(0);
      evidenceId = await runStep(page, caseId, 'evidence');
      await expect(stepButton(page, 'evidence', 'succeeded')).toBeVisible();
      const run = await storedRun(page, evidenceId);
      const result = panel(page, 'evidence').getByTestId('run-result');
      const missing = run.result.missing_evidence ?? [];
      const assertions = run.result.items ?? [];
      expect(assertions.length, 'assessed assertions').toBeGreaterThan(0);
      await expect(result.getByTestId('missing-item')).toHaveCount(missing.length);
      for (const [index, item] of missing.entries()) {
        await expect(result.getByTestId('missing-item').nth(index)).toHaveAttribute('data-priority', item.priority);
      }
      const rows = result.getByTestId('evidence-row');
      await expect(rows).toHaveCount(assertions.length);
      for (const [index, item] of assertions.entries()) {
        await expect(rows.nth(index)).toHaveAttribute('data-status', item.status);
        await expect(rows.nth(index).getByTestId('evidence-status')).toHaveText(
          tr(`analysis:evidence.statuses.${item.status}`),
        );
      }
      await expect(result.getByTestId('contradictions')).toBeVisible();
      await expect(result.getByTestId('outdated-warning')).toHaveCount(0);
      await expectReviewAndFooter(result, run);
    });

    await test.step('step 2 again with other guidance: a new run, the old one kept in the history', async () => {
      await stepButton(page, 'issues').click();
      await expect(page).toHaveURL(/[?&]step=issues(&|$)/);
      const guidance = panel(page, 'issues').getByRole('textbox', { name: tr('analysis:guidance.label'), exact: true });
      await expect(guidance, 'the guidance is kept while switching steps').toHaveValue(guidanceA);
      await expect(panel(page, 'issues').getByTestId('run-analysis')).toHaveText(tr('analysis:actions.rerun'));
      await guidance.fill(guidanceB);
      issuesB = await runStep(page, caseId, 'issues');
      expect(issuesB).not.toBe(issuesA);
      const result = panel(page, 'issues').getByTestId('run-result');
      await expect(result.getByTestId('instructions-used')).toContainText(guidanceB);

      const runs = await apiJson<RunSummaryRow[]>(page, `/api/cases/${caseId}/analyses?step=issues`);
      expect(runs.map((run) => [run.id, run.status])).toEqual([
        [issuesB, 'succeeded'],
        [issuesA, 'succeeded'],
      ]);
      expect((await storedRun(page, issuesA)).instructions, 'the earlier run is kept unchanged').toBe(guidanceA);

      // The run history: two runs, the newest shown; picking the older one shows its own guidance.
      const history = panel(page, 'issues').getByTestId('run-history');
      await expect(history).toBeEnabled();
      await history.click();
      const options = page.getByRole('listbox').filter({ visible: true }).getByRole('option');
      await expect(options).toHaveCount(2);
      for (const option of await options.all()) {
        await expect(option).toContainText(`${tr('status.succeeded')} · `);
      }
      await options.nth(1).click();
      await expect(panel(page, 'issues').locator(`[data-testid="run-result"][data-run-id="${issuesA}"]`)).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      await expect(panel(page, 'issues').getByTestId('instructions-used')).toContainText(guidanceA);
    });

    await test.step('step 3 now warns that step 2 was updated since its result', async () => {
      await stepButton(page, 'evidence').click();
      const result = panel(page, 'evidence').locator(`[data-testid="run-result"][data-run-id="${evidenceId}"]`);
      await expect(result).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const warning = result.getByTestId('outdated-warning');
      await expect(warning).toContainText(tr('analysis:soft_gate.outdated_title'));
      await expect(warning).toContainText(
        tr('analysis:soft_gate.outdated', { steps: tr('analysis:steps.issues.label') }),
      );
      const issues = tr('analysis:steps.issues.label');
      await warning
        .getByRole('button', { name: tr('analysis:actions.go_to_step', { step: issues }), exact: true })
        .click();
      await expect(page).toHaveURL(/[?&]step=issues(&|$)/);
    });

    await test.step('the overview: the three steps done, the draft next', async () => {
      await selectCaseTab(page, 'overview');
      const workflow = page.getByTestId('workflow-progress');
      for (const step of ['documents', 'facts', 'issues', 'evidence']) {
        await expect(workflow.locator(`[data-step="${step}"]`)).toHaveAttribute('data-state', 'done', {
          timeout: CONTENT_TIMEOUT,
        });
      }
      await expect(workflow.locator('[data-step="draft"]')).toHaveAttribute('data-state', 'next');
      await expect(page.getByTestId('count-analyses')).toContainText('4');
      await workflow
        .getByRole('link', { name: tr('cases:workflow.continue', { step: tr('cases:workflow.steps.draft') }) })
        .click();
      await expect(page).toHaveURL(new RegExp(`/cases/${caseId}/drafts$`));
    });
  } finally {
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});
