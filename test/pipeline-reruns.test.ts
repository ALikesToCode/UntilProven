import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { openLocal } from '../src/local/app';
import { EXIT, run } from '../src/local/cli';
import { evidenceLines } from '../src/local/format';
import { git } from './helpers/git';

let dir: string;
let cwd: string;
let clock: number;
let criterion: string;
let key: string;
let signer: string;
let trusted: string;

async function cli(...args: string[]) {
  const out: string[] = [];
  const err: string[] = [];
  const code = await run(['--json', ...args], {
    cwd, interactive: true, now: () => ++clock,
    env: { UNTILPROVEN_USER: 'reviewer' },
    out: line => out.push(line), err: line => err.push(line),
  });
  expect(code, err.join('\n')).toBe(EXIT.ok);
  if (args[0] === 'init') return;
  return JSON.parse(out.join('\n'));
}

beforeEach(async () => {
  dir = mkdtempSync(join(tmpdir(), 'untilproven-rerun-'));
  cwd = join(dir, 'checkout');
  signer = join(dir, 'pipeline.key');
  trusted = join(dir, 'reviewers.json');
  mkdirSync(cwd);
  clock = Date.UTC(2026, 11, 20);
  git(cwd, 'init', '-q');
  git(cwd, 'commit', '--allow-empty', '-m', 'First revision');
  await cli('init');
  await cli('new', 'CSV export', '-c', 'All unit tests pass', '--assignee', 'worker');
  criterion = (await cli('start', 'POD-1')).criteria[0].id;
  key = (await cli('pipeline-key', 'POD', 'create')).key;
  await cli('keygen', '--out', signer, '--pub', trusted);
});

afterEach(() => rmSync(dir, { recursive: true, force: true }));

const state = () => openLocal(join(cwd, '.untilproven')).store.read();

async function verify(passed: number) {
  const script = "console.log('# pass " + passed + "\\n# fail 0')";
  const result = await cli('verify', 'POD-1', criterion, '--key', key, '--sign-key', signer, '--', process.execPath, '-e', script);
  expect(result.dirtyTree).toBe(false);
  return result.view.criteria[0];
}

describe('pipeline reruns on a clean checkout', () => {
  it('requires a person to confirm a smaller suite before later revisions can use that count', async () => {
    await verify(43);
    expect((await verify(30)).state).toBe('submitted');
    const second = await verify(30);
    expect(second.state).toBe('submitted');
    await cli('accept', second.evidence[0].id, '--reason', 'Duplicate checks were consolidated.');
    git(cwd, 'commit', '--allow-empty', '-m', 'Second revision');
    expect((await verify(30)).state).toBe('proven');
    git(cwd, 'commit', '--allow-empty', '-m', 'Third revision');
    expect((await verify(29)).state).toBe('submitted');
  });

  it('removes a held drop from the review queue when the full suite recovers', async () => {
    const original = await verify(43);
    expect(original.state).toBe('proven');
    expect(evidenceLines(original.evidence[0]).join('\n')).not.toContain('confirms the smaller suite');
    expect((await verify(12)).state).toBe('submitted');
    const [held] = await cli('review', 'POD-1');
    expect(held.evidence.details.passed).toBe(12);
    expect(evidenceLines(held.evidence).join('\n')).toContain('confirms the smaller suite');
    const recovered = await verify(43);
    expect(recovered.state).toBe('proven');
    expect(recovered.evidence[1]).toMatchObject({
      id: held.evidence.id, standing: 'rejected', verdict: { channel: 'ci', reason: expect.stringContaining('Superseded') },
    });
    expect(await cli('review', 'POD-1')).toEqual([]);
    const after = state();
    expect(after.verdicts).toHaveLength(4);
    expect(after.verdicts.every(v => after.signatures?.[v.id])).toBe(true);
    expect((await cli('gate', 'POD-1', '--audit', '--verify-git', '--trusted-keys', trusted)).pass).toBe(true);
  });

  it('leaves a reviewed drop alone on recovery', async () => {
    await verify(43);
    const held = (await verify(12)).evidence[0];
    await cli('reject', held.id, '--reason', 'The integration suite was skipped.');
    const recovered = await verify(43);
    expect(recovered.evidence[1].verdict).toMatchObject({ channel: 'ui', decision: 'rejected' });
  });

  it('retires the old hold without approving a recovery when automatic approval is off', async () => {
    await verify(43);
    const held = (await verify(12)).evidence[0];
    await cli('settings', 'POD', '--pipeline-proves', 'off');
    const recovered = await verify(43);
    expect(recovered.state).toBe('submitted');
    expect(recovered.evidence[1]).toMatchObject({ id: held.id, standing: 'rejected' });
    expect(await cli('review', 'POD-1')).toMatchObject([{ evidence: { details: { passed: 43 } } }]);
  });
});
