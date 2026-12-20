import { mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { openLocal } from '../src/local/app';
import { EXIT, run } from '../src/local/cli';
import { parseTask } from '../src/local/tasks';

let workspace: string;
let root: string;
let now: number;
let env: Record<string, string>;

beforeEach(async () => {
  workspace = mkdtempSync(join(tmpdir(), 'untilproven-gate-'));
  root = join(workspace, '.untilproven');
  now = Date.UTC(2026, 11, 19);
  env = { UNTILPROVEN_USER: 'reviewer' };
  expect((await cli('init')).code).toBe(EXIT.ok);
});

afterEach(() => rmSync(workspace, { recursive: true, force: true }));

const cli = (...args: string[]) => invoke(true, ...args);

async function invoke(interactive: boolean, ...args: string[]) {
  const out: string[] = [];
  const err: string[] = [];
  const code = await run(args, {
    cwd: workspace,
    now: () => ++now,
    interactive,
    env,
    out: line => out.push(line),
    err: line => err.push(line),
  });
  return { code, out: out.join('\n'), err: err.join('\n') };
}

const taskPath = (key: string) => join(root, 'tasks', key + '.md');

async function closedTask() {
  expect((await cli('new', 'CSV export', '-c', 'The export has a header', '--assignee', 'worker')).code).toBe(EXIT.ok);
  const view = await cli('start', 'POD-1', '--json');
  const id = JSON.parse(view.out).criteria[0].id as string;
  expect((await cli('attest', 'POD-1', id, 'I checked the header in a downloaded CSV.')).code).toBe(EXIT.ok);
  expect((await cli('move', 'POD-1', 'done')).code).toBe(EXIT.ok);
  expect((await cli('gate', '--closed', '--audit')).code).toBe(EXIT.ok);
  return id;
}

function editTask(edit: (body: string) => string) {
  const path = taskPath('POD-1');
  writeFileSync(path, edit(readFileSync(path, 'utf8')));
}

describe('task criteria at the time of an audit', () => {
  it.each([
    ['a short requirement', ['OK'], '3 characters'],
    ['a truncated requirement', ['x'.repeat(501)], '500 characters'],
    ['too many requirements', Array.from({ length: 40 }, (_, i) => 'Check column ' + i), '40 criteria'],
    ['a case-only collision', ['The EXPORT has a header'], 'case'],
  ] as const)('reports %s before creating a partial contract', async (_, extra, message) => {
    await cli('new', 'Export', '-c', 'The export has a header');
    editTask(body => body + '\n' + extra.map(text => '- ' + text).join('\n') + '\n');
    const result = await cli('start', 'POD-1');
    expect(result.code, result.out).toBe(EXIT.error);
    expect(result.err).toContain(message);
    expect(openLocal(root).store.read().contracts).toEqual([]);
  });

  it('does not let the suggestion limits hide an edit to a proven task', async () => {
    await closedTask();
    editTask(body => body + '\n- OK\n');
    const check = await cli('gate', 'POD-1', '--audit');
    expect(check.code, check.out).toBe(EXIT.notProven);
    expect(check.out).toContain('task.criteria_incomplete');
  });

  it('blocks a skipped import when the file lists requirements but no contract exists', async () => {
    await cli('new', 'Export', '-c', 'The export has a header');
    expect((await cli('gate', 'POD-1')).code).toBe(EXIT.ok);
    const gate = await cli('gate', 'POD-1', '--audit');
    expect(gate.code, gate.out).toBe(EXIT.notProven);
    expect(gate.out).toContain('task.criteria_drift');
    await cli('new', 'No listed requirements');
    expect((await cli('gate', 'POD-2', '--audit')).code).toBe(EXIT.ok);
  });

  it('still accepts the exact length and count limits and duplicate lines', async () => {
    const first = 'x'.repeat(500);
    await cli('new', 'Export', '-c', first);
    editTask(body => body + '\n' + Array.from({ length: 39 }, (_, i) => '- Check column ' + i).join('\n') + '\n- ' + first);
    const start = await cli('start', 'POD-1', '--json');
    expect(start.code, start.err).toBe(EXIT.ok);
    expect(JSON.parse(start.out).criteria).toHaveLength(40);
    expect((await cli('audit', 'POD-1')).code).toBe(EXIT.ok);
  });

  it('reports a missing task instead of returning an empty successful audit', async () => {
    const audit = await cli('audit', 'POD-99');
    expect(audit.code, audit.out).toBe(EXIT.notProven);
    expect(audit.out).toContain('task.missing_file');
    expect(audit.out).toContain('POD-99');
  });

  it('finds an orphaned contract even when another task still passes', async () => {
    await closedTask();
    await cli('new', 'Export time', '-c', 'The date uses UTC');
    expect((await cli('start', 'POD-2')).code).toBe(EXIT.ok);
    renameSync(taskPath('POD-2'), join(workspace, 'moved.md'));
    expect((await cli('gate', 'POD-1', '--audit')).code).toBe(EXIT.ok);
    for (const args of [['gate', '--all', '--audit'], ['audit']]) {
      const check = await cli(...args);
      expect(check.code, check.out).toBe(EXIT.notProven);
      expect(check.out).toContain('task.missing_file');
      expect(check.out).toContain('POD-2');
    }
  });

  it.each([
    ['added', (body: string) => body + '\n- Include the VAT rate\n'],
    ['edited', (body: string) => body.replace('a header', 'two headers')],
    ['recased', (body: string) => body.replace('a header', 'a HEADER')],
    ['removed', (body: string) => body.replace('- The export has a header', '')],
  ] as const)('blocks audited proof when a requirement is %s', async (_, edit) => {
    await closedTask();
    editTask(edit);
    const before = readFileSync(join(root, 'state.json'), 'utf8');
    const gate = await cli('gate', '--closed', '--audit', '--json');
    expect(gate.code, gate.out).toBe(EXIT.notProven);
    expect(JSON.parse(gate.out)).toMatchObject({
      pass: false, results: [{ key: 'POD-1', pass: false }],
      integrityErrors: expect.arrayContaining([expect.objectContaining({ code: 'task.criteria_drift', severity: 'error' })]),
    });
    expect((await cli('audit', 'POD-1')).code).toBe(EXIT.notProven);
    expect((await cli('gate', 'POD-1', '--audit')).out).toContain('task.criteria_drift');
    const hook = await cli('gate', 'POD-1', '--audit', '--hook');
    expect(hook.code).toBe(2);
    expect(hook.err).toContain('task.criteria_drift');
    expect((await cli('gate', 'POD-1')).code).toBe(EXIT.ok);
    expect(readFileSync(join(root, 'state.json'), 'utf8')).toBe(before);
  });

  it('blocks a trusted approval for the old wording even without --audit', async () => {
    const key = join(workspace, 'reviewer.key');
    const trusted = join(workspace, 'reviewers.json');
    expect((await cli('keygen', '--out', key, '--pub', trusted)).code).toBe(EXIT.ok);
    await cli('new', 'CSV export', '-c', 'Download /Export', '--assignee', 'worker');
    const id = JSON.parse((await cli('start', 'POD-1', '--json')).out).criteria[0].id;
    const proof = await cli('attest', 'POD-1', id, 'I downloaded the CSV.', '--sign-key', key);
    expect(proof.code, proof.err).toBe(EXIT.ok);
    const gate = () => cli('gate', 'POD-1', '--trusted-keys', trusted);
    const before = await gate();
    expect(before.code, before.err || before.out).toBe(EXIT.ok);
    editTask(body => body.replace('/Export', '/export'));
    const after = await gate();
    expect(after.code, after.out).toBe(EXIT.notProven);
    expect(after.out).toContain('task.criteria_drift');
  });

  it('requires fresh proof when a retired requirement returns to the file', async () => {
    await closedTask();
    const text = 'Include the VAT rate';
    const added = await cli('criterion', 'POD-1', text, '--json');
    const id = JSON.parse(added.out).criteria[1].id;
    const app = openLocal(root, () => ++now);
    await app.contracts.removeCriterion('POD-1', { accountId: 'reviewer', via: 'ui' }, id);
    expect((await cli('gate', '--closed', '--audit')).code).toBe(EXIT.ok);
    editTask(body => body + '\n- ' + text + '\n');
    const gate = await cli('gate', 'POD-1', '--audit');
    expect(gate.code, gate.out).toBe(EXIT.notProven);
    expect(gate.out).toContain(text);
    const restored = await cli('criterion', 'POD-1', text, '--json');
    const newId = JSON.parse(restored.out).criteria[1].id;
    expect(newId).not.toBe(id);
    expect((await cli('gate', '--closed', '--audit')).code).toBe(EXIT.notProven);
    expect((await cli('attest', 'POD-1', newId, 'The rate matches the invoice.')).code).toBe(EXIT.ok);
    expect((await cli('gate', '--closed', '--audit')).code).toBe(EXIT.ok);
  });

  it('allows formatting edits and additional contract-only requirements', async () => {
    await closedTask();
    editTask(body => body.replace('- The export', '- [x] The   export'));
    const added = await cli('criterion', 'POD-1', 'Check the totals', '--json');
    const id = JSON.parse(added.out).criteria[1].id;
    expect((await cli('attest', 'POD-1', id, 'The totals match.')).code).toBe(EXIT.ok);
    expect((await cli('gate', '--closed', '--audit')).code).toBe(EXIT.ok);
  });
});

describe('verification options', () => {
  it('accepts explicit values that look like flags and a deliberately enabled audit', async () => {
    await closedTask();
    const result = await cli('gate', 'POD-1', '--as=--reviewer', '--audit=true', '--json');
    expect(result.code, result.err).toBe(EXIT.ok);
    expect(JSON.parse(result.out).pass).toBe(true);
  });

  it('never treats --hook=false as permission to stop while proof is missing', async () => {
    await cli('new', 'Export');
    await cli('criterion', 'POD-1', 'The reviewer signs off', '--needs', 'attestation');
    expect((await cli('gate', 'POD-1')).code).toBe(EXIT.notProven);
    expect((await cli('gate', 'POD-1', '--hook')).code).toBe(EXIT.ok);
    const result = await cli('gate', 'POD-1', '--hook=false');
    expect(result.code).toBe(EXIT.error);
    expect(result.err).toContain('--hook');
  });

  it.each([
    ['gate', '--closed', '--as', '--audit'],
    ['gate', '--closed', '--', '--audit'],
    ['gate', '--all', '--base', 'unknown'],
    ['gate', '--closed=false'],
    ['gate', 'POD-1', '--as', 'first', '--as', 'second'],
    ['audit', '--in-progress'],
    ['move', 'POD-1', 'todo', '--audit'],
    ['move', 'POD-1', 'done', '--', '--verify-git'],
    ['move', 'POD-1', 'done', 'POD-2'],
    ['move', 'POD-1', 'done', '--hook'],
  ].map(args => [args.join(' '), args] as const))('rejects unused options and arguments in %s', async (_, args) => {
    await closedTask();
    const result = await cli(...args);
    expect(result.code, result.out).toBe(EXIT.error);
    expect(result.err).not.toBe('');
    expect(result.out).toBe('');
  });
});

describe('checks requested when closing a task', () => {
  it('refuses an edited requirement before changing status or recording a transition', async () => {
    await closedTask();
    expect((await cli('move', 'POD-1', 'in-progress')).code).toBe(EXIT.ok);
    editTask(body => body.replace('a header', 'two headers'));
    const before = openLocal(root).store.read();
    const result = await cli('move', 'POD-1', 'done', '--audit', '--json');
    expect(result.code).toBe(EXIT.notProven);
    expect(JSON.parse(result.out)).toMatchObject({
      key: 'POD-1', status: 'in-progress', pass: false,
      integrityErrors: expect.arrayContaining([expect.objectContaining({ code: 'task.criteria_drift' })]),
    });
    expect(openLocal(root).tasks.get('POD-1')?.status).toBe('in-progress');
    expect(openLocal(root).store.read()).toEqual(before);
    editTask(body => body.replace('two headers', 'a header'));
    expect((await cli('move', 'POD-1', 'done', '--audit')).code).toBe(EXIT.ok);
  });

  it('checks even a task already marked done when asked', async () => {
    await closedTask();
    editTask(body => body + '\n- Check the date column\n');
    const result = await cli('move', 'POD-1', 'done', '--audit');
    expect(result.code).toBe(EXIT.notProven);
    expect(result.err).toContain('task.criteria_drift');
  });

  it('cannot close when a requested Git check cannot run or an approval is unsigned', async () => {
    await closedTask();
    await cli('move', 'POD-1', 'in-progress');
    const gitCheck = await cli('move', 'POD-1', 'done', '--verify-git');
    expect(gitCheck.code).toBe(EXIT.error);
    expect(gitCheck.err).toContain('Git checkout');
    const ring = join(workspace, 'reviewers.json');
    expect((await cli('keygen', '--out', join(workspace, 'signer'), '--pub', ring)).code).toBe(EXIT.ok);
    const approval = await cli('move', 'POD-1', 'done', '--trusted-keys', ring);
    expect(approval.code).toBe(EXIT.notProven);
    expect(approval.err).toContain('signature.missing');
    expect(openLocal(root).tasks.get('POD-1')?.status).toBe('in-progress');
  });

  it('uses the configured keyring for closing and still allows reopening unsigned work', async () => {
    await closedTask();
    const signer = join(workspace, 'signer');
    const ring = join(workspace, 'reviewers.json');
    expect((await cli('keygen', '--out', signer, '--pub', ring)).code).toBe(EXIT.ok);
    env.UNTILPROVEN_TRUSTED_KEYS = ring;
    expect((await cli('move', 'POD-1', 'in-progress')).code).toBe(EXIT.ok);
    expect((await cli('move', 'POD-1', 'done')).code).toBe(EXIT.notProven);
    const id = JSON.parse((await cli('show', 'POD-1', '--json')).out).criteria[0].id;
    expect((await cli('attest', 'POD-1', id, 'I verified the header again.', '--sign-key', signer)).code).toBe(EXIT.ok);
    const close = await cli('move', 'POD-1', 'done', '--audit');
    expect(close.code, close.err).toBe(EXIT.ok);
  });
});

describe('repairing task criteria', () => {
  it('keeps historical proof on the old wording and requires fresh proof after an edit', async () => {
    const id = await closedTask();
    const text = 'The export uses a UTF-8 header';
    editTask(body => body.replace('The export has a header', text));
    const replace = await cli('criterion', 'POD-1', text, '--replace', id, '--json');
    expect(replace.code, replace.err).toBe(EXIT.ok);
    const next = JSON.parse(replace.out).criteria[0];
    expect(next.id).not.toBe(id);
    expect(next).toMatchObject({ text, state: 'unproven', source: 'description', evidence: [] });
    const history = openLocal(root).store.read();
    expect(history.criteria.find(c => c.id === id)?.active).toBe(false);
    expect(history.evidence.some(e => e.criterionId === id)).toBe(true);
    expect(history.events.some(e => e.type === 'criterion.replaced' && e.data['replaced'] === id)).toBe(true);
    expect((await cli('gate', 'POD-1', '--audit')).code).toBe(EXIT.notProven);
    await cli('attest', 'POD-1', next.id, 'I checked the encoding of the exported header.');
    expect((await cli('gate', 'POD-1', '--audit')).code).toBe(EXIT.ok);
    editTask(body => body.replace('- ' + text, ''));
    expect((await cli('gate', 'POD-1', '--audit')).out).toContain('task.criteria_drift');
  });

  it('keeps the required evidence kind and refuses to reuse a retired id', async () => {
    await cli('new', 'Export CSV');
    const add = await cli('criterion', 'POD-1', 'Test the export', '--needs', 'test_run', '--json');
    const id = JSON.parse(add.out).criteria[0].id;
    const update = await cli('criterion', 'POD-1', 'Test the CSV export', '--replace', id, '--json');
    expect(update.code, update.err).toBe(EXIT.ok);
    expect(JSON.parse(update.out).criteria[0].requiredKind).toBe('test_run');
    expect((await cli('criterion', 'POD-1', 'Retry', '--replace', id)).code).toBe(EXIT.error);
  });

  it('lets a reviewer retire a removed requirement and keeps its history', async () => {
    await closedTask();
    const text = 'Report tax in the export';
    editTask(body => body + '\n- ' + text + '\n');
    const add = await cli('criterion', 'POD-1', text, '--json');
    const added = JSON.parse(add.out).criteria[1];
    expect(added.source).toBe('description');
    const retire = ['criterion', 'POD-1', '--retire', added.id];
    expect((await cli(...retire)).code).toBe(EXIT.error);
    editTask(body => body.replace('- ' + text, ''));
    expect((await invoke(false, ...retire)).code).toBe(EXIT.error);
    expect((await cli(...retire)).code).toBe(EXIT.ok);
    expect((await cli('gate', 'POD-1', '--audit')).code).toBe(EXIT.ok);
    const state = openLocal(root).store.read();
    expect(state.criteria.find(c => c.id === added.id)?.active).toBe(false);
    expect(state.events.some(e => e.type === 'criterion.removed' && e.data['criterionId'] === added.id)).toBe(true);
  });

  it('rejects ambiguous changes and leaves the original proof alone', async () => {
    const id = await closedTask();
    const before = readFileSync(join(root, 'state.json'), 'utf8');
    for (const args of [
      ['--retire', id, '--needs', 'any'], ['--retire', id, '--replace', id],
      ['--retire', id, 'New text'], ['New text', '--replace', id],
      ['New text', '--replace', id, '--replace', id], ['New text', '--replace='],
    ]) {
      expect((await cli('criterion', 'POD-1', ...args)).code).toBe(EXIT.error);
    }
    expect((await cli('move', 'POD-1', 'todo', '--retire', id)).code).toBe(EXIT.error);
    expect((await invoke(false, 'criterion', 'POD-1', 'New text', '--replace', id)).code).toBe(EXIT.error);
    expect(readFileSync(join(root, 'state.json'), 'utf8')).toBe(before);
  });
});

describe('status filters on hand-edited tasks', () => {
  it.each(['complete', 'Done.', '', 'done\nstatus: todo'])('does not silently omit status %j from a mixed selection', async status => {
    await closedTask();
    const body = `---\nstatus: ${status}\n---\n# A second task\n\n## Acceptance criteria\n- Review the export\n`;
    writeFileSync(taskPath('POD-2'), body);
    for (const args of [['gate', '--closed', '--audit'], ['gate', '--in-progress', '--hook'], ['audit']]) {
      const result = await cli(...args);
      expect(result.code, result.out).toBe(EXIT.error);
      expect(result.err).toMatch(/POD-2\.md.*status/i);
    }
    expect(readFileSync(taskPath('POD-2'), 'utf8')).toBe(body);
  });

  it('keeps missing status and the supported aliases readable', () => {
    expect(parseTask('POD-1', '# Task', 0).status).toBe('todo');
    expect(parseTask('POD-1', '\uFEFF---\r\n  status : done\r\n---\r\n# Task', 0).status).toBe('done');
    for (const [token, status] of Object.entries({
      'to do': 'todo', 'in_progress': 'in-progress', started: 'in-progress', doing: 'in-progress', CLOSED: 'done',
    })) {
      expect(parseTask('POD-1', `---\nstatus: ${token}\n---\n# Task`, 0).status).toBe(status);
    }
  });

  it('stops on an unfinished task header that contains a status', () => {
    expect(() => parseTask('POD-2', '---\nstatus: done\n# Task\n', 0)).toThrow(/POD-2\.md.*header/);
    expect(parseTask('POD-2', '---  \nstatus: done\n---  \n# Task', 0).status).toBe('done');
  });
});
