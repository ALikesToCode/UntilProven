import { isUtf8 } from 'node:buffer';
import { createHash } from 'node:crypto';
import { closeSync, fstatSync, openSync, readFileSync, readSync } from 'node:fs';
import { resolve } from 'node:path';
import { PodError } from '../core/errors';
import { LimitError, runOffline } from './isolate';
import { MAX_BYTES, readSelection, SelectedFile } from './isolated-files';

/** What one run of the command gave, or null when it broke the time or output limit. */
export type Outcome = {
  exitCode: number;
  /** Null when the program printed anything but UTF-8 text, because different bytes can decode to the same text. */
  stdout: string | null;
  stderr: string;
} | null;

export interface Challenge {
  commit: string;
  confirmed: boolean;
  /** One paragraph for a person. When the objection is confirmed, it can be the reason of a rejection. */
  reason: string;
  expected: string;
  work: Outcome;
  /** Left out when the work already gives the expected output, because nothing is disputed then. */
  solution?: Outcome;
}

export interface Objection {
  allow: string[];
  /** A file with the output that the task requires for this command, as UTF-8 text. */
  expect: string;
  /** PATH=FILE: the committed path, and the file of the separate solution that takes its place. */
  solutions: string[];
  command: string[];
  commit?: string;
}

const QUOTED = 300;

/** Blanks at the end of a line or of the whole output are not worth a rejection. */
const tidy = (text: string): string => {
  const lines = text.split('\n').map((line) => {
    // A pattern such as /[ \t\r]+$/ takes minutes on a long run of blanks inside a line.
    let end = line.length;
    while (end > 0 && ' \t\r'.includes(line[end - 1]!)) end--;
    return line.slice(0, end);
  });
  while (lines.at(-1) === '') lines.pop();
  return lines.join('\n');
};
const gives = (run: Outcome, expected: string): boolean =>
  run?.exitCode === 0 && run.stdout !== null && tidy(run.stdout) === tidy(expected);
const asText = (bytes: Buffer): string | null => (isUtf8(bytes) ? bytes.toString('utf8') : null);

/** Quoted and cut, because what a program prints is untrusted text. */
function quote(text: string): string {
  const all = JSON.stringify(tidy(text));
  return all.length > QUOTED ? all.slice(0, QUOTED) + ' …"' : all;
}

function said(run: Outcome): string {
  if (!run) return 'gives no result within 60 seconds and 1 MiB of output';
  if (run.exitCode !== 0) return `ends with exit code ${run.exitCode}`;
  return run.stdout === null ? 'prints something that is not UTF-8 text' : `prints ${quote(run.stdout)}`;
}

/** An objection holds only when the work gives another result and the separate solution gives the claimed one. */
export function judge(expected: string, command: string[], work: Outcome, solution: Outcome | undefined): { confirmed: boolean; reason: string } {
  if (gives(work, expected)) return { confirmed: false, reason: 'The work gives the expected output. This case shows no mistake.' };
  const shown = `The command ${quote(command.join(' '))} should print ${quote(expected)}. The work ${said(work)}.`;
  if (solution !== undefined && gives(solution, expected)) {
    return { confirmed: true, reason: `${shown} The separate solution prints it.` };
  }
  return { confirmed: false, reason: `${shown} The separate solution doesn't confirm that: it ${said(solution ?? null)}. Check the expected output before you object.` };
}

const SOURCE_LIMIT_ERROR = 'Select at most 4096 files and 32 MiB of source, including any separate solution.';

function read(cwd: string, file: string): Buffer {
  try {
    return readFileSync(resolve(cwd, file));
  } catch {
    throw new PodError('invalid', `Cannot read ${file}.`);
  }
}

function readBounded(cwd: string, file: string, limit: number): { bytes: Buffer; mode: number } {
  let fd: number;
  try {
    fd = openSync(resolve(cwd, file), 'r');
  } catch {
    throw new PodError('invalid', `Cannot read ${file}.`);
  }
  try {
    const info = fstatSync(fd);
    if (info.isDirectory()) throw new PodError('invalid', `Cannot read ${file}.`);
    if (info.isFile() && info.size > limit) throw new PodError('invalid', SOURCE_LIMIT_ERROR);
    const chunks: Buffer[] = [];
    let total = 0;
    while (true) {
      const buf = Buffer.allocUnsafe(Math.min(65_536, limit - total + 1));
      const n = readSync(fd, buf, 0, buf.length, null);
      if (n === 0) break;
      total += n;
      if (total > limit) throw new PodError('invalid', SOURCE_LIMIT_ERROR);
      chunks.push(buf.subarray(0, n));
    }
    return { bytes: Buffer.concat(chunks, total), mode: (info.mode & 0o100) !== 0 ? 0o500 : 0o400 };
  } catch (error) {
    if (error instanceof PodError) throw error;
    throw new PodError('invalid', `Cannot read ${file}.`);
  } finally {
    closeSync(fd);
  }
}

function splitSolution(files: SelectedFile[], pair: string): { index: number; file: string } {
  let index = -1;
  for (let i = 0; i < files.length; i++) {
    const path = files[i]!.path;
    if (pair.startsWith(path + '=') && (index < 0 || path.length > files[index]!.path.length)) index = i;
  }
  if (index >= 0) {
    const file = pair.slice(files[index]!.path.length + 1);
    if (!file) throw new PodError('invalid', 'Use --solution PATH=FILE.');
    return { index, file };
  }
  const at = pair.indexOf('=');
  if (at < 1 || at === pair.length - 1) throw new PodError('invalid', 'Use --solution PATH=FILE.');
  throw new PodError('invalid', `--solution can only replace a file that --allow selects, and ${pair.slice(0, at)} is not one.`);
}

/** The selected files with each PATH=FILE put in place. */
function swap(cwd: string, files: SelectedFile[], solutions: string[]): { files: SelectedFile[]; digest: string } {
  const replacements: Array<{ index: number; file: string }> = [];
  const replaced = new Set<number>();
  for (const pair of solutions) {
    const next = splitSolution(files, pair);
    if (replaced.has(next.index)) throw new PodError('invalid', `Give only one --solution for ${files[next.index]!.path}.`);
    replaced.add(next.index);
    replacements.push(next);
  }
  let remaining = MAX_BYTES;
  for (let i = 0; i < files.length; i++) {
    if (!replaced.has(i)) remaining -= files[i]!.bytes.length;
  }
  const out = [...files];
  const hash = createHash('sha256');
  for (const { index, file } of replacements) {
    const { bytes, mode } = readBounded(cwd, file, remaining);
    remaining -= bytes.length;
    hash.update(bytes);
    out[index] = { ...out[index]!, mode, bytes };
  }
  return { files: out, digest: hash.digest('hex') };
}

async function attempt(files: SelectedFile[], command: string[]): Promise<Outcome> {
  try {
    const { exitCode, stdout, stderr } = await runOffline(files, command);
    return { exitCode, stdout: asText(stdout), stderr: stderr.toString('utf8') };
  } catch (error) {
    if (error instanceof LimitError) return null;
    throw error;
  }
}

/** Test one objection by machine. It reads and writes no store, and a person still gives the verdict. */
export async function challenge(cwd: string, objection: Objection): Promise<Challenge> {
  const expected = asText(read(cwd, objection.expect));
  if (expected === null) {
    throw new PodError('invalid', `${objection.expect} is not UTF-8 text. For other output, let the command print a checksum and expect that.`);
  }
  const { commit, files } = readSelection(cwd, objection.allow, objection.commit);
  const own = swap(cwd, files, objection.solutions);
  const work = await attempt(files, objection.command);
  const solution = gives(work, expected) ? undefined : await attempt(own.files, objection.command);
  const { confirmed, reason } = judge(expected, objection.command, work, solution);
  const source = confirmed ? ` Commit ${commit.slice(0, 12)}, solution sha256 ${own.digest.slice(0, 16)}.` : '';
  return { commit, confirmed, reason: reason + source, expected, work, ...(solution === undefined ? {} : { solution }) };
}
