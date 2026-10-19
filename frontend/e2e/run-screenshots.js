/**
 * Launcher behind `npm run screenshots` (English set) and `npm run screenshots:hu` (Hungarian
 * set): runs `e2e/screenshots.spec.ts` with `E2E_LANG` taken from the npm script. It overrides an
 * `E2E_LANG` left over in the shell, so the script name alone decides which folder is written
 * (`docs/images/screenshots-en/` or `docs/images/screenshots/`). It also works in `cmd.exe`, where
 * npm runs scripts on Windows and the `VAR=value command` form does not.
 *
 * Further arguments go to Playwright: `npm run screenshots -- --grep "19 admin"`.
 * No shell is involved: Playwright's CLI runs in a child Node process with an argument list.
 *
 * The Hungarian set is kept as published: `screenshots:hu` stops here unless
 * `E2E_OVERWRITE_HU_SET=1` is set (listing the tests with `--list` writes nothing and is allowed).
 * `snap()` enforces the same rule for runs that bypass this launcher.
 */
import { spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';

const LANGUAGES = new Set(['en', 'hu']);
const [language, ...playwrightArgs] = process.argv.slice(2);

if (!LANGUAGES.has(language)) {
  console.error('Usage: node e2e/run-screenshots.js <en|hu> [Playwright options]');
  process.exit(2);
}

if (language === 'hu' && process.env.E2E_OVERWRITE_HU_SET !== '1' && !playwrightArgs.includes('--list')) {
  console.error(
    [
      'The Hungarian screenshot set in docs/images/screenshots/ is kept as published, and this run would',
      'overwrite it. To replace it on purpose, set E2E_OVERWRITE_HU_SET=1 for this run:',
      '  E2E_OVERWRITE_HU_SET=1 npm run screenshots:hu',
      "  PowerShell: $env:E2E_OVERWRITE_HU_SET='1'; npm run screenshots:hu",
    ].join('\n'),
  );
  process.exit(2);
}

const cli = createRequire(import.meta.url).resolve('@playwright/test/cli');
const result = spawnSync(process.execPath, [cli, 'test', 'e2e/screenshots.spec.ts', ...playwrightArgs], {
  stdio: 'inherit',
  env: { ...process.env, E2E_LANG: language },
});

if (result.error) {
  console.error(`Could not start Playwright: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);
