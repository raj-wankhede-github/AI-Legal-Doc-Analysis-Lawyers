# Hindi, Marathi and the India legal profile: design and status

This folder holds the working design of the multilingual feature, as approved on 2026-10-20:

| File | What it is |
|---|---|
| [DESIGN.md](DESIGN.md) | The design (revision 2 plus the approval rules in §0.6): decisions D1 to D20, schema and migration, API and frontend changes, Indian legal content, the demo case, the test plan and the work packages. |
| [WORK_PACKAGES.json](WORK_PACKAGES.json) | The machine-readable list of the 14 work packages in 5 waves (matches DESIGN.md §7). |
| [USER_DECISIONS.md](USER_DECISIONS.md) | The product owner's binding decisions (OCR per document, vision fallback defaults, no auto-detect). |

DESIGN.md is a planning document. Where it disagrees with the code or with the documentation in `docs/`, the
code and `docs/` are right. Line numbers in it refer to commit `b87e2e7`.

## Status (2026-10-20)

Each wave is one phase: it is merged into `main` through a pull request when CI is green.

| Phase | Work packages | Status |
|---|---|---|
| 1 | WP1a core contracts (language registry, text utilities, migration `0002`), WP2a/WP2b Hindi and Marathi UI, WP3 Indian legal content, WP4 Indian samples | Merged (PR #5) |
| 2 | WP1b per-document OCR, labels, detection and documents API; WP6 Devanagari search and quote verification; WP7 India prompts and AI services; WP8 legal profile, admin settings and default installation | Merged (this pull request); the phase 2 code review is carried over to the start of phase 3 |
| 3 | WP5 Docker and CI (hin/mar packs in CI, OCR self-test); WP9 Indian demo firm and demo provider; WP10 frontend (upload language, change document language, firm profile settings) | Planned |
| 4 | WP11 OCR calibration (per-language thresholds, `tessdata_best` comparison), functional Playwright run, Indian screenshot set | Planned |
| 5 | WP12 documentation pass, ADR for the multilingual model, final `CLAUDE.md` | Planned |

## Decisions made after revision 3

- **Font of the Devanagari samples:** Noto Serif Devanagari v2.006 (SIL OFL 1.1), pinned by SHA-256 in
  `samples/source/in/build_in.py`, replaces Nirmala UI, which may not be redistributed. The DOCX export still
  *names* Nirmala UI as the complex-script font (named, not embedded).
- **Fictional business name:** "Kulkarni Constructions" became "Kalpit Constructions"; the person "Vikram
  Kulkarni" is unchanged.
- **OCR allow-list default:** `hun+eng+hin+mar` in the configuration, the Docker image, Compose and
  `.env.example`. Each document is still read only with its own language's models (`hun+eng`, `eng`, `hin+eng`,
  `mar+eng`).
- **Real-Tesseract re-read test:** checks a character error rate of at most 5% (measured 2.1%) and at least two
  exact sentences, because the Debian "fast" Marathi model reads some dandas (`।`) as `|`.
