/**
 * Launcher behind the screenshot npm scripts:
 *
 * - `npm run screenshots` (English set) and `npm run screenshots:hu` (Hungarian set) of the
 *   Hungarian demo firm run `e2e/screenshots.spec.ts`;
 * - `npm run screenshots:in` (full English set), `screenshots:in:hi` and `screenshots:in:mr` (the
 *   Hindi and Marathi subsets) of the Indian demo firm run `e2e/screenshots-in.spec.ts` and write
 *   `docs/images/screenshots-in/<lang>/`.
 *
 * Usage: `node e2e/run-screenshots.js <lang> [--firm hu|in] [--only 01,09,13] [Playwright options]`.
 * `E2E_LANG` comes from `<lang>` and `E2E_FIRM` from `--firm`, overriding values left over in the
 * shell, so the npm script alone decides which folder is written. Without `--firm`, `E2E_FIRM` from
 * the environment is used (default `hu`). `--only` runs the listed screenshots (their two-digit
 * numbers). It also works in `cmd.exe`, where npm runs scripts on Windows and the
 * `VAR=value command` form does not.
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

/** Screenshot languages and spec per demo firm (`e2e/support/firm.ts`). */
const FIRMS = {
  hu: { languages: ['en', 'hu'], spec: 'e2e/screenshots.spec.ts' },
  in: { languages: ['en', 'hi', 'mr'], spec: 'e2e/screenshots-in.spec.ts' },
};
const ONLY_PATTERN = /^\d{2}(,\d{2})*$/;

function usage(message) {
  console.error(message);
  console.error('Usage: node e2e/run-screenshots.js <en|hu|hi|mr> [--firm hu|in] [--only 01,09,13] [Playwright options]');
  process.exit(2);
}

/** Removes `--name value` / `--name=value` from `args` and returns the value (`undefined` if absent). */
function takeOption(args, name) {
  for (let index = 0; index < args.length; index += 1) {
    const arg = args[index];
    if (arg === name) {
      const value = args[index + 1];
      if (value === undefined || value.startsWith('--')) usage(`${name} needs a value`);
      args.splice(index, 2);
      return value;
    }
    if (arg.startsWith(`${name}=`)) {
      args.splice(index, 1);
      return arg.slice(name.length + 1);
    }
  }
  return undefined;
}

const [language, ...playwrightArgs] = process.argv.slice(2);
const firm = (takeOption(playwrightArgs, '--firm') ?? process.env.E2E_FIRM ?? 'hu').trim().toLowerCase() || 'hu';
const only = takeOption(playwrightArgs, '--only');

if (!Object.hasOwn(FIRMS, firm)) usage(`Unknown firm "${firm}": use "hu" or "in".`);
if (!FIRMS[firm].languages.includes(language)) {
  usage(`The ${firm} demo firm has screenshots in ${FIRMS[firm].languages.join(', ')}, not "${language ?? ''}".`);
}
if (only !== undefined && !ONLY_PATTERN.test(only)) usage(`--only takes two-digit screenshot numbers, e.g. 01,09,13.`);

if (firm === 'hu' && language === 'hu' && process.env.E2E_OVERWRITE_HU_SET !== '1' && !playwrightArgs.includes('--list')) {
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

// Test titles start with the screenshot number ("04 document viewer …"); Playwright matches `--grep`
// against "<project> <file> <describe> <title>".
const grep = only === undefined ? [] : ['--grep', ` (?:${only.split(',').join('|')}) `];

// The `screenshots` project of playwright.config.ts (`default: false`: a plain `playwright test` runs
// only the functional journeys, so it never writes docs/images/).
const project = ['--project', 'screenshots'];

const cli = createRequire(import.meta.url).resolve('@playwright/test/cli');
const result = spawnSync(process.execPath, [cli, 'test', FIRMS[firm].spec, ...project, ...grep, ...playwrightArgs], {
  stdio: 'inherit',
  env: { ...process.env, E2E_LANG: language, E2E_FIRM: firm },
});

if (result.error) {
  console.error(`Could not start Playwright: ${result.error.message}`);
  process.exit(1);
}
process.exit(result.status ?? 1);
