<!-- Title: one short sentence saying what the change does, with the OB or FU ids at the end.
     e.g. Fit the case list into its card: the role moves under the title (OB-28)
          Follow-ups FU-34 to FU-48, one commit each
     Without an OB or FU entry, leave the brackets out: Add a pull request template
     Branch: fix/…, feature/…, docs/… or ci/…, from an up-to-date main. -->

## What changed

<!-- What a reviewer will see in the diff, in a few points: the screens, endpoints, tables, settings or documents it
     touches. -->

## Why

<!-- The problem this solves. Link the entry in docs/open-bugs.md (OB-n) or docs/follow-ups.md (FU-n). Without an
     entry, say where the change came from, e.g. "requested by the product owner on 2026-11-17". When the change
     sets or changes a default, quote the owner's decision from docs/design/indic/USER_DECISIONS.md. -->

Entry:

## How it was tested

<!-- The evidence, not a claim: the commands you ran and their results (with counts), what you clicked and saw, and
     on which stack. Name the tests that changed and why (a test changes only when the intended behaviour changes).
     If something could not be tested, say so here. -->

## Checklist

- [ ] OB or FU id in the title, or noted under "Why" why there is none
- [ ] Local checks pass (commands below), including the tests of the code that changed
- [ ] Docs kept true ("Keeping the documentation current" in docs/README.md); a finished OB or FU entry is moved to
      "Closed" or "Done" with its date and this pull request
- [ ] Anything left for later is recorded in docs/open-bugs.md or docs/follow-ups.md
- [ ] A new feature has its unit tests and a Playwright journey or journey step; the functional journeys passed on a
      freshly seeded stack, and this pull request's Browser journeys run is green. Or: a docs-only change
- [ ] Schema change: a new Alembic migration with a working downgrade(), HEAD and the revision's tests in
      test_migrations.py, `make test-pg ARGS="-m postgres"` passed; a new tenant table has firm_id, an RLS policy,
      grants and an RLS_TABLES entry. Or: no schema change
- [ ] Hungarian behaviour unchanged (prompt files, samples, demo fixtures, golden snapshots, the locked Hungarian
      screenshot set), or changed on purpose and said so above
- [ ] Every new interface string is in all four locale bundles (en, hu, hi, mr); new Hindi or Marathi text is
      recorded in docs/translations.md
- [ ] No paid Claude API call, no secrets or real client documents, money stored in US$, AI efforts unchanged

<!-- Local checks, from the repository root (docs/development.md §14):

       make lint                        # ruff check + format check, ESLint
       make typecheck                   # mypy --strict, tsc
       make test                        # backend pytest (SQLite) + frontend Vitest
       make test-pg ARGS="-m postgres"  # models, migrations, queries or tenant scoping; needs Docker

     Without make on Windows (Git Bash), the same recipes:

       cd backend && .venv/Scripts/python -m ruff check verdictum tests alembic
       cd backend && .venv/Scripts/python -m ruff format --check verdictum tests alembic
       cd backend && .venv/Scripts/python -m mypy
       cd backend && .venv/Scripts/python -m pytest -q
       cd frontend && npm run lint && npm run typecheck && npm test
       bash deploy/scripts/test-pg.sh -m postgres

     A change to docs/ or top-level *.md files only: cd backend && .venv/Scripts/python -m pytest -q -m docs
     (CI then runs only Changes and Docs check).

     Every code change, before its push (the owner's rule of 2026-11-17; the pull request's CI runs them too, in the
     workflow Browser journeys):
       - the functional journeys: cd frontend && npm run e2e against a freshly seeded stack of its own
         (docs/development.md §8.3); a new feature adds a journey or a journey step
       - the look of a key screen: cd frontend && npm run e2e:visual (§8.4)

     Rules no check catches:
       - never run npx prettier (there is no Prettier here); Python is 110 columns, docs Markdown 120
       - no document text, passwords, tokens or keys in logs
       - do not change .github/ in a feature pull request
       - dated test counts are updated together, in a commit of their own

     Base branch is main; there is no branch protection, so merge (gh pr merge <n> --merge) only when every job
     that ran is green. A stacked pull request: retarget it to main before merging (gh pr edit <n> --base main).
     A commit that only records a pull request number carries [skip ci]. -->
