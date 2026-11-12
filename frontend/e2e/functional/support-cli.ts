/**
 * The command-line interface of the stack under test (`python -m verdictum.cli`), for the steps of a
 * journey that need a testing aid the API does not offer: `expire-invitation` (journey 11) and
 * `expire-lock` (journey 15).
 *
 * `E2E_CLI` holds the command that runs the CLI against the stack under test; the journeys append the
 * subcommand and its arguments. For example:
 *
 * - a development stack: `bash <path>/stack-cli.sh s1` (a script that sets the stack's database and
 *   storage and runs the backend's Python with `-m verdictum.cli`);
 * - the Docker stack: `docker compose -p <project> --env-file <file> exec -T api python -m verdictum.cli`.
 *
 * The variable is split into words at white space; single or double quotes keep a word with spaces
 * together (a path under `C:\Program Files`, say), and nothing else is special: no variables, pipes,
 * redirections or escapes (a backslash stays a backslash, as in a Windows path). The first word is the
 * program, which runs without a shell, with every argument as a word of its own: nothing in a journey's
 * arguments is interpreted, the same in Git Bash on Windows and on Linux. On Windows the program must be an
 * executable that `PATH` finds (`bash`, `docker`, `python`), not a `.cmd` or `.bat` file.
 *
 * When `E2E_CLI` is unset (or blank), {@link cliAvailable} records the annotation `E2E_CLI` naming the
 * step it skips, and the journey passes without it. Nothing here prints the command's output: a journey
 * asserts on it, and only for subcommands that print no secret (`expire-invitation` prints the
 * invitation's id and e-mail address, never its link; `expire-lock` the account's address, firm and count
 * of failed sign-ins).
 */
import { spawn } from 'node:child_process';
import { test } from './support';

/** The environment variable with the command that runs the stack's CLI. */
export const CLI_VARIABLE = 'E2E_CLI';

/** Upper bound for one CLI call (a `docker compose exec` on a cold stack takes a few seconds). */
export const CLI_TIMEOUT = 120_000;

/** What a CLI call printed and its exit code. */
export interface CliResult {
  /** The exit code (`null` when the command was stopped by a signal, e.g. after {@link CLI_TIMEOUT}). */
  exitCode: number | null;
  stdout: string;
  stderr: string;
}

/**
 * Splits a command line into words at white space; a single- or double-quoted part (which may hold white
 * space) belongs to the word around it. Throws for an unclosed quote.
 */
export function splitCommandLine(line: string): string[] {
  const words: string[] = [];
  let word = '';
  let inWord = false;
  let quote: '"' | "'" | null = null;
  for (const char of line) {
    if (quote !== null) {
      if (char === quote) quote = null;
      else word += char;
    } else if (char === '"' || char === "'") {
      quote = char;
      inWord = true;
    } else if (/\s/.test(char)) {
      if (inWord) words.push(word);
      word = '';
      inWord = false;
    } else {
      word += char;
      inWord = true;
    }
  }
  if (quote !== null) throw new Error(`${CLI_VARIABLE} has an unclosed ${quote} quote`);
  if (inWord) words.push(word);
  return words;
}

/** The words of `E2E_CLI` (the program first), or `null` when it is unset or blank. */
export function cliCommand(): string[] | null {
  const words = splitCommandLine(process.env[CLI_VARIABLE] ?? '');
  return words.length > 0 ? words : null;
}

/**
 * Whether the stack's CLI can be run (`E2E_CLI` is set). When it is not, records the annotation `E2E_CLI`
 * saying that `what` is skipped, so the journey's report shows the step that did not run.
 */
export function cliAvailable(what: string): boolean {
  if (cliCommand() !== null) return true;
  test.info().annotations.push({
    type: CLI_VARIABLE,
    description: `${what}: skipped, ${CLI_VARIABLE} is unset (the command that runs python -m verdictum.cli against the stack)`,
  });
  return false;
}

/**
 * Runs the stack's CLI with `args` appended to `E2E_CLI` (each argument passed as one word, never through a
 * shell) and returns its exit code and output, whatever the exit code. Throws when `E2E_CLI` is unset (check
 * {@link cliAvailable} first), when the program cannot be started, and after `timeoutMs` (default
 * {@link CLI_TIMEOUT}; the command is stopped). Prints nothing.
 */
export async function runCli(args: readonly string[], timeoutMs: number = CLI_TIMEOUT): Promise<CliResult> {
  const command = cliCommand();
  if (command === null) throw new Error(`${CLI_VARIABLE} is unset: check cliAvailable() before runCli()`);
  const [program, ...prefix] = command as [string, ...string[]];
  return new Promise<CliResult>((resolve, reject) => {
    const child = spawn(program, [...prefix, ...args], {
      shell: false,
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    });
    const stdout: Buffer[] = [];
    const stderr: Buffer[] = [];
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      child.kill();
    }, timeoutMs);
    child.stdout.on('data', (chunk: Buffer) => stdout.push(chunk));
    child.stderr.on('data', (chunk: Buffer) => stderr.push(chunk));
    child.on('error', (error) => {
      clearTimeout(timer);
      reject(new Error(`${CLI_VARIABLE}: ${program} could not be started (${error.message})`));
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (timedOut) {
        reject(new Error(`${CLI_VARIABLE}: ${args[0] ?? 'the command'} did not finish within ${timeoutMs / 1000} s`));
        return;
      }
      resolve({
        exitCode: code,
        stdout: Buffer.concat(stdout).toString('utf8'),
        stderr: Buffer.concat(stderr).toString('utf8'),
      });
    });
  });
}
