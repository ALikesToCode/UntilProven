import { execFileSync, spawn } from 'node:child_process';
import { existsSync, linkSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, symlinkSync, utimesSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { PassThrough } from 'node:stream';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { MCP_TOOLS, VERIFIER_TOOLS } from '../src/actions/tools';
import { extractCriteria } from '../src/core/extract';
import { inspectWorkspaceDir, openLocal } from '../src/local/app';
import { EXIT, HOOK_BLOCK, Io, run } from '../src/local/cli';
import { FileStore, STATE_VERSION, StoreError } from '../src/local/file-store';
import { markdownToAdf } from '../src/local/markdown';
import { PROTOCOL_VERSIONS, handleMessage, serve } from '../src/local/mcp-server';
import { UnsafePathError, ensureSafeStoreDir, writeStoreTempFile } from '../src/local/path-guard';
import { TaskFolder, formatTask, parseTask, projectIdOf } from '../src/local/tasks';
import { AGENT_TOOL_DEFS } from '../src/local/tool-defs';
import { localWording } from '../src/local/wording';
import { entries } from './helpers/manifest';

const SYMLINKS = (() => {
  const probe = mkdtempSync(join(tmpdir(), 'pod-sym-probe-'));
  try {
    mkdirSync(join(probe, 'target'));
    symlinkSync(join(probe, 'target'), join(probe, 'link'));
    return true;
  } catch {
    return false;
  } finally {
    rmSync(probe, { recursive: true, force: true });
  }
})();
const itSymlink = SYMLINKS ? it : it.skip;

let dir: string;
let root: string;
let clock: number;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'pod-local-'));
  root = join(dir, '.untilproven');
  clock = Date.UTC(2026, 10, 25, 9, 0, 0);
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

interface Result {
  code: number;
  out: string;
  err: string;
}

/** Runs one command. A person is at the keyboard unless the test says otherwise. */
async function pod(argv: string[], options: { as?: string; cwd?: string; interactive?: boolean; env?: Record<string, string | undefined> } = {}): Promise<Result> {
  const out: string[] = [];
  const err: string[] = [];
  const io: Io = {
    out: (line) => out.push(line),
    err: (line) => err.push(line),
    cwd: options.cwd ?? dir,
    env: { POD_USER: options.as ?? 'sam', ...options.env },
    interactive: options.interactive ?? true,
    now: () => (clock += 1000),
  };
  const code = await run(argv, io);
  return { code, out: out.join('\n'), err: err.join('\n') };
}

const json = async <T>(argv: string[]): Promise<T> => JSON.parse((await pod([...argv, '--json'])).out) as T;

interface Shown {
  criteria: Array<{ id: string; text: string; state: string; evidence: Array<{ id: string; standing: string }> }>;
  gate: { pass: boolean; reason: string };
}

/** A task with a contract of two criteria. Returns the ids of the criteria. */
async function contract(): Promise<string[]> {
  await pod(['init']);
  await pod(['new', 'Export the audit log as CSV', '-c', 'All unit tests pass', '-c', 'Release notes are updated', '--assignee', 'dana']);
  await pod(['start', 'POD-1']);
  return (await json<Shown>(['show', 'POD-1'])).criteria.map((c) => c.id);
}

const server = () => ({ app: openLocal(root, () => (clock += 1000)), options: { owner: 'dana', version: 'test' } });

async function call(name: string, args: Record<string, unknown>): Promise<{ isError: boolean; body: Record<string, unknown> }> {
  const { app, options } = server();
  const answer = await handleMessage(app, options, { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } });
  const result = (answer as { result: { isError: boolean; content: Array<{ text: string }> } }).result;
  return { isError: result.isError, body: JSON.parse(result.content[0]!.text) as Record<string, unknown> };
}

describe('task files', () => {
  it('reads the criteria of a Markdown description the way the Jira app reads its own', () => {
    const doc = markdownToAdf(
      ['Some context.', '', '**Acceptance criteria:**', '', '- [ ] All unit tests pass', '- Export has a header row', '  1. also for an empty log', '', 'A note after the list.', '', '## Notes', '- not a criterion'].join(
        '\n',
      ),
    );
    expect(extractCriteria(doc).map((c) => c.text)).toEqual(['All unit tests pass', 'Export has a header row', 'also for an empty log']);
  });

  it('keeps a fenced block out of the lists around it', () => {
    const doc = markdownToAdf(['## Definition of done', '- Builds on main', '', '```', '- not a list', '```'].join('\n'));
    expect(doc.content?.map((node) => node.type)).toEqual(['heading', 'bulletList', 'codeBlock']);
  });

  it('writes a task and reads the same task back', () => {
    const task = parseTask(
      'POD-7',
      '---\nstatus: In Progress\nassignee: dana\nparent: POD-1\nlabels: a, b\ncreated: 2026-11-20T10:00:00.000Z\n---\n# Lock accounts\n\n## Acceptance criteria\n- Five failures lock the account\n',
      0,
    );
    expect(task).toMatchObject({ key: 'POD-7', projectKey: 'POD', summary: 'Lock accounts', status: 'in-progress', assignee: 'dana', parent: 'POD-1', labels: ['a', 'b'] });
    expect(parseTask('POD-7', formatTask(task), 0)).toEqual(task);
  });

  it('reads a file with no front matter as an open task', () => {
    expect(parseTask('POD-2', '# Just a title\n\nText.', 5)).toMatchObject({ status: 'todo', summary: 'Just a title', body: 'Text.', created: 5 });
  });

  it('reads a criterion that wraps onto the next line as one criterion, and keeps the ones after it', () => {
    const doc = markdownToAdf(['## Acceptance criteria', '- The exported report contains all', 'records matching the query.', '- No private records are exposed'].join('\n'));
    expect(extractCriteria(doc).map((c) => c.text)).toEqual(['The exported report contains all records matching the query.', 'No private records are exposed']);
  });

  it('dates a file written by hand from the file itself', () => {
    const at = Date.UTC(2026, 10, 24);
    expect(parseTask('POD-3', '# Written in an editor', at)).toMatchObject({ created: at, statusChanged: null });
    expect(parseTask('POD-3', '---\nstatus: done\n---\n# Closed in an editor', at)).toMatchObject({ created: at, statusChanged: at });
  });

  it('never gives two new tasks the same key', () => {
    const folder = new TaskFolder(join(root, 'tasks'));
    const blank = { summary: 'One', body: '', status: 'todo' as const, type: 'Task', assignee: null, parent: null, labels: [], created: 1, statusChanged: null };
    expect(folder.create('POD', blank).key).toBe('POD-1');
    // Another command took POD-2 between the look and the write.
    const next = folder.nextKey.bind(folder);
    let first = true;
    folder.nextKey = (project: string) => {
      const key = next(project);
      if (first) {
        first = false;
        writeFileSync(join(root, 'tasks', `${key}.md`), '# Taken by someone else\n');
      }
      return key;
    };
    expect(folder.create('POD', { ...blank, summary: 'Two' }).key).toBe('POD-3');
    expect(folder.get('POD-2')!.summary).toBe('Taken by someone else');
  });

  it('refuses path-traversal keys in TaskFolder.create and TaskFolder.save', () => {
    const folder = new TaskFolder(join(root, 'tasks'), root);
    const blank = { summary: 'Escape', body: '', status: 'todo' as const, type: 'Task', assignee: null, parent: null, labels: [], created: 1, statusChanged: null };
    expect(() => folder.create('../ESCAPED', blank)).toThrow(UnsafePathError);
    expect(existsSync(join(root, 'ESCAPED-1.md'))).toBe(false);
    expect(() => folder.create('sub/POD', blank)).toThrow(UnsafePathError);
    expect(() => folder.save({ ...blank, key: '../ESCAPED-1', projectKey: 'POD' })).toThrow(UnsafePathError);
    expect(existsSync(join(root, 'ESCAPED-1.md'))).toBe(false);
  });

  it('gives a project the same numeric id on every machine', () => {
    expect(projectIdOf('POD')).toBe(projectIdOf('pod'));
    expect(projectIdOf('POD')).toMatch(/^\d{1,18}$/);
    expect(projectIdOf('POD')).not.toBe(projectIdOf('PODS'));
  });
});

describe('the file store', () => {
  const file = () => join(root, 'state.json');
  const event = (id: string) => ({ id, projectId: '1', issueId: 'POD-1', type: 'test', at: 1, actorAccountId: null, channel: null, data: {} });

  it('keeps the rows of two writers that take turns', async () => {
    const a = new FileStore(file());
    const b = new FileStore(file());
    await Promise.all([a.insertEvent(event('a1')), b.insertEvent(event('b1')), a.insertEvent(event('a2')), b.insertEvent(event('b2'))]);
    expect((await a.listEvents('POD-1', 10)).map((e) => e.id).sort()).toEqual(['a1', 'a2', 'b1', 'b2']);
  });

  it('keeps every row when several processes write at once', async () => {
    mkdirSync(root, { recursive: true });
    const writer = join(dir, 'writer.ts');
    writeFileSync(
      writer,
      `import { FileStore } from ${JSON.stringify(join(__dirname, '../src/local/file-store'))};
       const store = new FileStore(process.argv[2]!);
       void (async () => {
         for (let i = 0; i < 25; i++) {
           await store.insertEvent({ id: process.argv[3] + '-' + i, projectId: '1', issueId: 'POD-1', type: 't', at: i, actorAccountId: null, channel: null, data: {} });
         }
       })();`,
    );
    const tsx = join(__dirname, '../node_modules/tsx/dist/cli.mjs');
    await Promise.all(
      ['a', 'b', 'c', 'd'].map(
        (name) =>
          new Promise<void>((resolve, reject) => {
            const child = spawn(process.execPath, [tsx, writer, file(), name], { stdio: 'inherit' });
            child.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(`writer ${name} exited with ${code}`))));
          }),
      ),
    );
    expect(new FileStore(file()).read().events).toHaveLength(100);
    expect(existsSync(`${file()}.lock`)).toBe(false);
  }, 30_000);

  it('changes settings from what is stored, so a change saved by another writer stays', async () => {
    const a = new FileStore(file());
    const b = new FileStore(file());
    await b.saveSettings('1', { ...(await b.getSettings('1')), gateMode: 'bounce' });
    const saved = await a.updateSettings('1', (current) => ({ ...current, agentNotes: [...current.agentNotes, 'Run the integration tests too.'] }));
    expect(saved).toMatchObject({ gateMode: 'bounce', agentNotes: ['Run the integration tests too.'] });
    expect(await b.getSettings('1')).toEqual(saved);
    expect(await a.updateSettings('1', () => null)).toBeNull();
    expect(await b.getSettings('1')).toEqual(saved);
  });

  it('takes over a lock that a dead process left behind', async () => {
    mkdirSync(`${file()}.lock`, { recursive: true });
    const old = new Date(Date.now() - 60_000);
    utimesSync(`${file()}.lock`, old, old);
    await new FileStore(file()).insertEvent(event('after'));
    expect(new FileStore(file()).read().events).toHaveLength(1);
  });

  it('refuses a file it cannot read, and leaves it as it is', async () => {
    mkdirSync(root, { recursive: true });
    writeFileSync(file(), '{ broken');
    await expect(new FileStore(file()).insertEvent(event('x'))).rejects.toBeInstanceOf(StoreError);
    expect(readFileSync(file(), 'utf8')).toBe('{ broken');
    expect(existsSync(`${file()}.lock`)).toBe(false);
  });

  it('refuses a store written by a newer version', () => {
    mkdirSync(root, { recursive: true });
    writeFileSync(file(), JSON.stringify({ version: STATE_VERSION + 1 }));
    expect(() => new FileStore(file()).read()).toThrow(/newer version/);
  });
});

describe('the tool server', () => {
  it('offers the agent the five tools of the Jira app, with the same inputs', () => {
    expect(AGENT_TOOL_DEFS.map((tool) => tool.name)).toEqual([...MCP_TOOLS]);
    const actions = new Map(entries('action').map((entry) => [entry.key, entry.block]));
    for (const tool of AGENT_TOOL_DEFS) {
      const block = actions.get(tool.name)!;
      const inputs = [...block.matchAll(/^        ([A-Za-z]+):\n((?:          .+\n)+)/gm)].map((m) => ({
        name: m[1]!,
        type: /type: (\w+)/.exec(m[2]!)![1],
        required: /required: true/.test(m[2]!),
      }));
      expect(Object.keys(tool.inputSchema.properties)).toEqual(inputs.map((input) => input.name));
      expect(tool.inputSchema.required).toEqual(inputs.filter((input) => input.required).map((input) => input.name));
      for (const input of inputs) expect(tool.inputSchema.properties[input.name]!.type).toBe(input.type);
    }
  });

  it('agrees on a protocol version, and falls back to its newest for one it does not know', async () => {
    const { app, options } = server();
    const init = (protocolVersion: string) => handleMessage(app, options, { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion } });
    expect(await init('2024-11-05')).toMatchObject({ result: { protocolVersion: '2024-11-05', capabilities: { tools: {} }, serverInfo: { name: 'untilproven' } } });
    expect(await init('1999-01-01')).toMatchObject({ result: { protocolVersion: PROTOCOL_VERSIONS[0] } });
  });

  it('answers a notification with nothing, and an unknown method with an error', async () => {
    const { app, options } = server();
    expect(await handleMessage(app, options, { jsonrpc: '2.0', method: 'notifications/initialized' })).toBeNull();
    expect(await handleMessage(app, options, { jsonrpc: '2.0', id: 'a', method: 'resources/list' })).toMatchObject({ id: 'a', error: { code: -32601 } });
    expect(await handleMessage(app, options, 'nonsense')).toMatchObject({ error: { code: -32600 } });
  });

  it.each(VERIFIER_TOOLS)('has no %s tool, so an agent cannot reach a verdict', async (name) => {
    await contract();
    const { app, options } = server();
    const answer = await handleMessage(app, options, { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: { issueKey: 'POD-1' } } });
    expect(answer).toMatchObject({ error: { code: -32602 } });
    expect(JSON.stringify(await handleMessage(app, options, { jsonrpc: '2.0', id: 2, method: 'tools/list' }))).not.toContain(name);
  });

  it('turns away a failing test run and stores a clean one for review', async () => {
    const [tests] = await contract();
    const failing = await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 41, failed: 2 });
    expect(failing.body).toMatchObject({ ok: true, passedChecks: false, problems: ['2 tests failed, so this run proves nothing yet.'] });
    const clean = await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 43, failed: 0, agentName: 'demo-agent' });
    expect(clean.body).toMatchObject({ ok: true, passedChecks: true, gate: { passes: false } });
    expect((await call('get-done-contract', { issueKey: 'POD-1' })).body).toMatchObject({ proof: { proven: 0, total: 2 }, gate: { passes: false } });
  });

  it('shows the reviewer a test run whose suite shrank since an earlier pass', async () => {
    const [tests] = await contract();
    await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 120, failed: 0 });
    await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 80, failed: 0 });
    const warning = 'warning: Fewer tests passed than in an earlier run (80 instead of 120).';
    expect((await pod(['review', 'POD-1'])).out).toContain(warning);
    expect((await pod(['show', 'POD-1'])).out).toContain(warning);
  });

  it('lets an agent start a contract only from the criteria a person wrote', async () => {
    await pod(['init']);
    await pod(['new', 'Lock accounts', '-c', 'Five failures lock the account']);
    const started = await call('start-done-contract', { issueKey: 'POD-1' });
    expect((started.body['criteria'] as Array<{ text: string }>).map((c) => c.text)).toEqual(['Five failures lock the account']);
    expect(AGENT_TOOL_DEFS.some((tool) => /criterion|attest/.test(tool.name))).toBe(false);
  });

  it('speaks of the command line, not of Jira', async () => {
    const [tests] = await contract();
    await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 43, failed: 0 });
    const texts = [
      JSON.stringify((await call('get-context-pack', { issueKey: 'POD-1' })).body),
      JSON.stringify((await call('get-done-contract', { issueKey: 'POD-1' })).body),
      JSON.stringify((await call('list-unproven-work', { projectKey: 'POD' })).body),
      JSON.stringify(AGENT_TOOL_DEFS),
    ].join('\n');
    expect(texts).not.toMatch(/Jira|panel|Rovo|Proof Verifier|Teamwork/);
    expect(localWording({ rules: ['Keep this.', "What Jira's Teamwork Graph holds."], next: 'Ask a person to add them in the UntilProven panel.' })).toEqual({
      rules: ['Keep this.'],
      next: 'Ask a person to add them with the untilproven command.',
    });
  });

  it('reports a refusal as a tool error the agent can act on', async () => {
    await contract();
    const answer = await call('submit-evidence', { criterionId: 'nope', kind: 'test_run', summary: 'Unit suite on the branch' });
    expect(answer).toMatchObject({ isError: true, body: { ok: false, code: 'not_found' } });
  });

  it('serves line by line over a stream and writes nothing but protocol messages', async () => {
    await contract();
    const { app, options } = server();
    const input = new PassThrough();
    const output = new PassThrough();
    const chunks: string[] = [];
    output.on('data', (chunk: Buffer) => chunks.push(chunk.toString()));
    const log = console.log;
    const error = console.error;
    console.error = () => {};
    try {
      const done = serve(app, options, input, output);
      input.write('{"jsonrpc":"2.0","id":1,"method":"ping"}\n\nnot json\n');
      input.end('{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"get-done-contract","arguments":{"issueKey":"POD-1"}}}\n');
      await done;
    } finally {
      console.log = log;
      console.error = error;
    }
    const messages = chunks.join('').trim().split('\n').map((line) => JSON.parse(line) as { id: unknown; error?: { code: number } });
    expect(messages.map((m) => m.id)).toEqual([1, null, 2]);
    expect(messages[1]!.error!.code).toBe(-32700);
  });
});

describe('the command line', () => {
  it('walks a task from contract to a proven close', async () => {
    const [tests, notes] = await contract();

    expect((await pod(['gate', 'POD-1'])).code).toBe(EXIT.notProven);
    const refused = await pod(['move', 'POD-1', 'done']);
    expect(refused.code).toBe(EXIT.notProven);
    expect(refused.err).toContain('2 of 2 criteria are not proven');
    expect(refused.err).not.toContain('panel');

    await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 43, failed: 0 });
    await call('submit-evidence', { criterionId: notes, kind: 'other', summary: 'Release notes list the export', excerpt: 'Added: CSV export of the audit log.' });
    const queue = await json<Array<{ evidence: { id: string } }>>(['review']);
    expect(queue).toHaveLength(2);

    for (const item of queue) expect((await pod(['accept', item.evidence.id])).code).toBe(EXIT.ok);
    expect((await pod(['gate', 'POD-1'])).out).toContain('Gate: PASS');
    expect((await pod(['move', 'POD-1', 'done'])).code).toBe(EXIT.ok);
    expect(readFileSync(join(root, 'tasks', 'POD-1.md'), 'utf8')).toContain('status: done');
    expect((await pod(['meter', 'POD'])).out).toContain('closed with proof 1, closed without proof 0');
  });

  it('refuses a verdict that does not come from a person at a terminal', async () => {
    const [tests] = await contract();
    const submitted = await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 43, failed: 0 });
    const id = submitted.body['evidenceId'] as string;
    const refused = await pod(['accept', id], { interactive: false });
    expect(refused).toMatchObject({ code: EXIT.error });
    expect(refused.err).toContain('Only a person may accept evidence');
    expect((await json<Shown>(['show', 'POD-1'])).criteria[0]!.state).toBe('submitted');
    expect((await pod(['accept', id], { interactive: false, env: { POD_ALLOW_NONINTERACTIVE: '1' } })).code).toBe(EXIT.ok);
  });

  it('needs a reason for a rejection, and counts the rejected criterion as open', async () => {
    const [tests] = await contract();
    const id = (await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 1, failed: 0 })).body['evidenceId'] as string;
    expect((await pod(['reject', id])).err).toContain('Say why');
    expect((await pod(['reject', id, '--reason', 'One test is not the suite.'])).code).toBe(EXIT.ok);
    expect((await pod(['gate', 'POD-1'])).out).toContain('1 rejected');
  });

  it('counts an attestation from the assignee as waiting, and from someone else as proof', async () => {
    const [, notes] = await contract();
    await pod(['attest', 'POD-1', notes!, 'I read the release notes and they list the export.'], { as: 'dana' });
    expect((await json<Shown>(['show', 'POD-1'])).criteria[1]!.state).toBe('submitted');
    await pod(['attest', 'POD-1', notes!, 'I checked the release notes myself, and the export is listed.'], { as: 'sam' });
    expect((await json<Shown>(['show', 'POD-1'])).criteria[1]!.state).toBe('proven');
  });

  it('finds work that was closed by editing the file', async () => {
    await contract();
    const file = join(root, 'tasks', 'POD-1.md');
    writeFileSync(file, readFileSync(file, 'utf8').replace('status: todo', 'status: done'));
    const gate = await pod(['gate', '--closed']);
    expect(gate.code).toBe(EXIT.notProven);
    expect(gate.out).toContain('NO    POD-1');
    expect((await pod(['gate', '--closed', '--json'])).out).toContain('"pass": false');
  });

  it('lets the team turn the gate off, and a task with no contract pass unless the project requires one', async () => {
    await pod(['init']);
    await pod(['new', 'No criteria here']);
    expect((await pod(['gate', 'POD-1'])).code).toBe(EXIT.ok);
    await pod(['settings', 'POD', '--require-contract', 'on']);
    expect((await pod(['gate', 'POD-1'])).code).toBe(EXIT.notProven);
    expect((await pod(['settings', 'POD', '--gate', 'off'])).out).toContain('gate: off');
    expect((await pod(['gate', 'POD-1'])).code).toBe(EXIT.ok);
    expect((await pod(['settings', 'POD', '--gate', 'warn'], { interactive: false })).code).toBe(EXIT.error);
  });

  it('holds an agent at a stop hook only while the agent can still add evidence', async () => {
    const [tests, notes] = await contract();
    expect((await pod(['gate', '--in-progress', '--hook'])).code).toBe(EXIT.ok);
    await pod(['move', 'POD-1', 'in-progress']);

    const held = await pod(['gate', '--in-progress', '--hook']);
    expect(held.code).toBe(HOOK_BLOCK);
    expect(held.err).toContain('POD-1 needs evidence: All unit tests pass');
    expect(held.err).toContain('POD-1 needs evidence: Release notes are updated');

    await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 43, failed: 0 });
    await call('submit-evidence', { criterionId: notes, kind: 'other', summary: 'Release notes list the export', excerpt: 'Added: CSV export.' });
    const waiting = await pod(['gate', '--in-progress', '--hook']);
    expect(waiting).toMatchObject({ code: EXIT.ok, err: '' });
    expect(waiting.out).toContain("POD-1 waits for a person's review. Not done yet.");
    expect((await pod(['gate', '--in-progress'])).code).toBe(EXIT.notProven);
  });

  it('does not hold an agent for a criterion that only a person can prove', async () => {
    await pod(['init']);
    await pod(['new', 'Ship the export']);
    await pod(['criterion', 'POD-1', 'The product owner signed off', '--needs', 'attestation']);
    await pod(['move', 'POD-1', 'in-progress']);
    const answer = await pod(['gate', '--in-progress', '--hook']);
    expect(answer).toMatchObject({ code: EXIT.ok, err: '' });
    expect(answer.out).toContain("POD-1 needs a person's attestation. Not done yet.");
  });

  it('counts a task written in an editor in the meter', async () => {
    await pod(['init']);
    mkdirSync(join(root, 'tasks'), { recursive: true });
    writeFileSync(join(root, 'tasks', 'POD-1.md'), '# Written by hand\n\n## Acceptance criteria\n- It works\n');
    clock = Date.now();
    expect((await pod(['meter', 'POD'])).out).toContain('opened 1,');
  });

  it('reports the version of the package', async () => {
    const pkg = JSON.parse(readFileSync(join(__dirname, '../package.json'), 'utf8')) as { version: string };
    expect((await pod(['--version'])).out).toBe(pkg.version);
  });

  it('answers a mistake with one line and exit code 2', async () => {
    expect(await pod(['list'])).toMatchObject({ code: EXIT.error, err: expect.stringContaining('untilproven init') });
    await pod(['init']);
    expect(await pod(['frobnicate'])).toMatchObject({ code: EXIT.error, err: expect.stringContaining('Unknown command') });
    expect(await pod(['gate'])).toMatchObject({ code: EXIT.error });
    expect(await pod(['gate', 'POD-99'])).toMatchObject({ code: EXIT.error, err: expect.stringContaining('no task POD-99') });
    expect(await pod(['show', 'POD-1', '--bogus'])).toMatchObject({ code: EXIT.error, err: 'Unknown option --bogus.' });
    expect((await pod(['help'])).out).toContain('Usage: untilproven');
  });

  it('keeps reading and writing an existing .proof-of-done folder without creating .untilproven', async () => {
    const legacy = join(dir, '.proof-of-done');
    mkdirSync(join(legacy, 'tasks'), { recursive: true });
    writeFileSync(join(legacy, 'tasks', 'POD-1.md'), '# Legacy task\n\n## Acceptance criteria\n- Still readable\n');

    const nested = join(dir, 'packages', 'app');
    mkdirSync(nested, { recursive: true });
    const listed = await pod(['list', '--json'], { cwd: nested });
    expect(listed.code).toBe(EXIT.ok);
    expect(JSON.parse(listed.out)).toMatchObject([{ key: 'POD-1', summary: 'Legacy task' }]);
    expect(listed.err.split('\n')).toHaveLength(1);
    expect(listed.err).toContain('.proof-of-done');
    expect(listed.err).toContain('.untilproven');

    const created = await pod(['new', 'Second task', '-c', 'Passes']);
    expect(created.code).toBe(EXIT.ok);
    expect(existsSync(join(legacy, 'tasks', 'POD-2.md'))).toBe(true);
    expect(existsSync(root)).toBe(false);

    const reinit = await pod(['init']);
    expect(reinit.code).toBe(EXIT.ok);
    expect(reinit.out).toContain(`Ready: ${legacy}`);
    expect(reinit.err).toContain('.untilproven');
    expect(existsSync(root)).toBe(false);
  });

  it('refuses when both .untilproven and .proof-of-done exist in the same directory', async () => {
    mkdirSync(join(dir, '.untilproven', 'tasks'), { recursive: true });
    mkdirSync(join(dir, '.proof-of-done', 'tasks'), { recursive: true });

    const listed = await pod(['list']);
    expect(listed.code).toBe(EXIT.error);
    expect(listed.err).toContain('.untilproven');
    expect(listed.err).toContain('.proof-of-done');

    const reinit = await pod(['init']);
    expect(reinit.code).toBe(EXIT.error);
    expect(reinit.err).toContain('.untilproven');
    expect(reinit.err).toContain('.proof-of-done');
  });

  itSymlink.each(['.untilproven', '.proof-of-done'])('refuses an outside %s symlink without writing to its target', async (name) => {
    const ws = join(dir, 'workspace');
    const outside = join(dir, 'outside');
    mkdirSync(ws, { recursive: true });
    mkdirSync(outside, { recursive: true });
    const link = join(ws, name);
    symlinkSync(outside, link);

    for (const argv of [['init'], ['list'], ['new', 'Outside write', '-c', 'Must not happen']]) {
      const result = await pod(argv, { cwd: ws });
      expect(result.code, argv.join(' ')).toBe(EXIT.error);
      expect(result.err).toContain(link);
      expect(result.err).toContain('real directory inside the workspace');
      expect(readdirSync(outside)).toEqual([]);
    }
  });

  itSymlink.each(['.untilproven', '.proof-of-done'])('refuses a dangling %s symlink without creating a workspace', async (name) => {
    const ws = join(dir, 'workspace');
    const missingTarget = join(dir, 'does-not-exist');
    mkdirSync(ws, { recursive: true });
    const link = join(ws, name);
    symlinkSync(missingTarget, link);

    for (const argv of [['init'], ['list']]) {
      const result = await pod(argv, { cwd: ws });
      expect(result.code, argv.join(' ')).toBe(EXIT.error);
      expect(result.err).toContain(link);
      expect(result.err).toContain('real directory inside the workspace');
    }
    expect(existsSync(missingTarget)).toBe(false);
    expect(existsSync(join(ws, name === '.untilproven' ? '.proof-of-done' : '.untilproven'))).toBe(false);
  });

  itSymlink('accepts a symbolic link whose real path stays inside the workspace directory', async () => {
    const wsCurrent = join(dir, 'ws-current');
    const innerCurrent = join(wsCurrent, 'store-data');
    mkdirSync(innerCurrent, { recursive: true });
    symlinkSync('store-data', join(wsCurrent, '.untilproven'));

    expect((await pod(['init'], { cwd: wsCurrent })).code).toBe(EXIT.ok);
    expect((await pod(['new', 'Inside symlink task', '-c', 'Passes'], { cwd: wsCurrent })).code).toBe(EXIT.ok);
    expect(existsSync(join(innerCurrent, 'tasks', 'POD-1.md'))).toBe(true);
    expect((await pod(['list'], { cwd: wsCurrent })).out).toContain('POD-1');

    const wsLegacy = join(dir, 'ws-legacy');
    const innerLegacy = join(wsLegacy, 'legacy-data');
    mkdirSync(innerLegacy, { recursive: true });
    symlinkSync('legacy-data', join(wsLegacy, '.proof-of-done'));

    const initLegacy = await pod(['init'], { cwd: wsLegacy });
    expect(initLegacy.code).toBe(EXIT.ok);
    expect(initLegacy.err).toContain('.untilproven');
    expect((await pod(['new', 'Inside legacy task', '-c', 'Passes'], { cwd: wsLegacy })).code).toBe(EXIT.ok);
    expect(existsSync(join(innerLegacy, 'tasks', 'POD-1.md'))).toBe(true);
    expect(existsSync(join(wsLegacy, '.untilproven'))).toBe(false);
  });

  itSymlink.each(['.untilproven', '.proof-of-done'])('refuses %s/tasks linked outside the store on init, new and move', async (name) => {
    const ws = join(dir, `ws-tasks-out-${name.slice(1)}`);
    const store = join(ws, name);
    const outside = join(dir, `outside-tasks-${name.slice(1)}`);
    mkdirSync(store, { recursive: true });
    mkdirSync(outside, { recursive: true });
    const tasksLink = join(store, 'tasks');
    symlinkSync(outside, tasksLink);

    for (const argv of [['init'], ['new', 'Outside task', '-c', 'Must not write']]) {
      const result = await pod(argv, { cwd: ws });
      expect(result.code, `${name} ${argv.join(' ')}`).toBe(EXIT.error);
      expect(result.err, `${name} ${argv.join(' ')}`).toContain(tasksLink);
      expect(result.err, `${name} ${argv.join(' ')}`).toContain('real directory inside the workspace');
      expect(readdirSync(outside), `${name} ${argv.join(' ')}`).toEqual([]);
    }

    const existing = join(outside, 'POD-1.md');
    const original = '---\nstatus: todo\ntype: Task\ncreated: 2026-11-25T09:00:00.000Z\n---\n# Outside task\n\n## Acceptance criteria\n- Untouched\n';
    writeFileSync(existing, original);
    const moved = await pod(['move', 'POD-1', 'in-progress'], { cwd: ws });
    expect(moved.code, `${name} move`).toBe(EXIT.error);
    expect(moved.err, `${name} move`).toContain(tasksLink);
    expect(readFileSync(existing, 'utf8')).toBe(original);
    expect(readdirSync(outside)).toEqual(['POD-1.md']);
  });

  itSymlink('refuses tasks linked outside when the store itself is an accepted inside symlink', async () => {
    const ws = join(dir, 'ws-inside-store-outside-tasks');
    const storeData = join(ws, 'store-data');
    const outside = join(dir, 'outside-via-inside-store');
    mkdirSync(storeData, { recursive: true });
    mkdirSync(outside, { recursive: true });
    symlinkSync('store-data', join(ws, '.untilproven'));
    symlinkSync(outside, join(storeData, 'tasks'));

    for (const argv of [['init'], ['new', 'Escape via inside store', '-c', 'Must not write']]) {
      const result = await pod(argv, { cwd: ws });
      expect(result.code, argv.join(' ')).toBe(EXIT.error);
      expect(result.err, argv.join(' ')).toContain(join(ws, '.untilproven', 'tasks'));
      expect(readdirSync(outside)).toEqual([]);
    }
  });

  itSymlink.each(['.untilproven', '.proof-of-done'])('accepts %s/tasks linked to a folder inside the store', async (name) => {
    const ws = join(dir, `ws-tasks-in-${name.slice(1)}`);
    const store = join(ws, name);
    const innerTasks = join(store, 'real-tasks');
    mkdirSync(innerTasks, { recursive: true });
    symlinkSync('real-tasks', join(store, 'tasks'));

    expect((await pod(['init'], { cwd: ws })).code).toBe(EXIT.ok);
    expect((await pod(['new', 'Inside tasks link', '-c', 'Passes'], { cwd: ws })).code).toBe(EXIT.ok);
    expect((await pod(['move', 'POD-1', 'in-progress'], { cwd: ws })).code).toBe(EXIT.ok);
    expect(readFileSync(join(innerTasks, 'POD-1.md'), 'utf8')).toContain('status: in-progress');
    expect((await pod(['list'], { cwd: ws })).out).toContain('POD-1');
  });

  itSymlink.each(['.untilproven', '.proof-of-done'])('refuses a dangling %s/tasks symlink', async (name) => {
    const ws = join(dir, `ws-tasks-dangling-${name.slice(1)}`);
    const store = join(ws, name);
    const missingTarget = join(dir, `missing-tasks-${name.slice(1)}`);
    mkdirSync(store, { recursive: true });
    const tasksLink = join(store, 'tasks');
    symlinkSync(missingTarget, tasksLink);

    for (const argv of [['init'], ['list'], ['new', 'Dangling write', '-c', 'No']]) {
      const result = await pod(argv, { cwd: ws });
      expect(result.code, `${name} ${argv.join(' ')}`).toBe(EXIT.error);
      expect(result.err, `${name} ${argv.join(' ')}`).toContain(tasksLink);
      expect(result.err, `${name} ${argv.join(' ')}`).toContain('real directory inside the workspace');
    }
    expect(existsSync(missingTarget)).toBe(false);
  });

  itSymlink('refuses state.json.lock linked outside or dangling without touching its target', async () => {
    const ws = join(dir, 'ws-lock-outside');
    const store = join(ws, '.untilproven');
    const outsideLock = join(dir, 'outside-lock-dir');
    mkdirSync(join(store, 'tasks'), { recursive: true });
    mkdirSync(outsideLock, { recursive: true });
    const old = new Date(Date.now() - 60_000);
    utimesSync(outsideLock, old, old);
    writeFileSync(join(store, 'tasks', 'POD-1.md'), '# Locked task\n\n## Acceptance criteria\n- Checked\n');
    const lockLink = join(store, 'state.json.lock');
    symlinkSync(outsideLock, lockLink);

    const started = await pod(['start', 'POD-1'], { cwd: ws });
    expect(started.code).toBe(EXIT.error);
    expect(started.err).toContain(lockLink);
    expect(started.err).toContain('real directory inside the workspace');
    expect(existsSync(outsideLock)).toBe(true);
    expect(existsSync(join(store, 'state.json'))).toBe(false);

    rmSync(lockLink);
    symlinkSync(join(dir, 'missing-lock-target'), lockLink);
    const dangling = await pod(['start', 'POD-1'], { cwd: ws });
    expect(dangling.code).toBe(EXIT.error);
    expect(dangling.err).toContain(lockLink);
    expect(existsSync(join(dir, 'missing-lock-target'))).toBe(false);
  });

  itSymlink('refuses reading leaf files linked outside the store and allows links inside the store', async () => {
    const ws = join(dir, 'ws-leaf-outside');
    const store = join(ws, '.untilproven');
    mkdirSync(join(store, 'tasks'), { recursive: true });

    const outsideTask = join(dir, 'outside-secret-task.md');
    writeFileSync(outsideTask, '# SECRET-TASK-SENTINEL\n\n## Acceptance criteria\n- Must not leak\n');
    const taskLink = join(store, 'tasks', 'POD-1.md');
    symlinkSync(outsideTask, taskLink);

    for (const argv of [['list'], ['show', 'POD-1'], ['gate', 'POD-1'], ['move', 'POD-1', 'in-progress']]) {
      const res = await pod(argv, { cwd: ws });
      expect(res.code, argv.join(' ')).toBe(EXIT.error);
      expect(res.err, argv.join(' ')).toContain(taskLink);
      expect(res.out + res.err, argv.join(' ')).not.toContain('SECRET-TASK-SENTINEL');
    }
    expect(readFileSync(outsideTask, 'utf8')).toContain('SECRET-TASK-SENTINEL');

    // Replace task with a real file, then link state.json outside.
    rmSync(taskLink);
    writeFileSync(taskLink, '# Real task\n\n## Acceptance criteria\n- Checked\n');
    const outsideState = join(dir, 'outside-secret-state.json');
    writeFileSync(
      outsideState,
      JSON.stringify({
        version: STATE_VERSION,
        contracts: [{ issueId: 'POD-1', issueKey: 'POD-1', projectId: projectIdOf('POD'), createdBy: 'sam', createdAt: 1, updatedAt: 1 }],
        criteria: [{ id: 'c1', issueId: 'POD-1', position: 1, text: 'SECRET-STATE-SENTINEL', source: 'manual', sourceRef: null, requiredKind: 'any', active: true, createdBy: 'sam', createdAt: 1 }],
        evidence: [],
        verdicts: [],
        events: [],
        summaries: {},
        settings: {},
        samples: [],
        comments: [],
      }),
    );
    const stateLink = join(store, 'state.json');
    symlinkSync(outsideState, stateLink);

    for (const argv of [['list'], ['show', 'POD-1'], ['gate', 'POD-1']]) {
      const res = await pod(argv, { cwd: ws });
      expect(res.code, argv.join(' ')).toBe(EXIT.error);
      expect(res.err, argv.join(' ')).toContain(stateLink);
      expect(res.out + res.err, argv.join(' ')).not.toContain('SECRET-STATE-SENTINEL');
    }

    // Dangling leaf symlinks are also refused.
    rmSync(stateLink);
    symlinkSync(join(dir, 'missing-state.json'), stateLink);
    expect((await pod(['show', 'POD-1'], { cwd: ws })).code).toBe(EXIT.error);
    rmSync(stateLink);

    // Leaf symlinks staying inside the store keep working.
    const innerTask = join(store, 'shared-task.md');
    writeFileSync(innerTask, '# Inside linked task\n\n## Acceptance criteria\n- Allowed inside store\n');
    rmSync(taskLink);
    symlinkSync('../shared-task.md', taskLink);
    const innerState = join(store, 'real-state.json');
    writeFileSync(innerState, JSON.stringify({ version: STATE_VERSION, contracts: [], criteria: [], evidence: [], verdicts: [], events: [], summaries: {}, settings: {}, samples: [], comments: [] }));
    symlinkSync('real-state.json', stateLink);

    const shown = await pod(['show', 'POD-1'], { cwd: ws });
    expect(shown.code).toBe(EXIT.ok);
    expect(shown.out).toContain('Inside linked task');
  });

  itSymlink('inspectWorkspaceDir enforces containment on prefix collisions, self/parent links, chains, loops, files and symlinked parents', () => {
    // Prefix collision: ws vs ws-evil
    const wsPrefix = join(dir, 'ws');
    const wsEvil = join(dir, 'ws-evil');
    mkdirSync(wsPrefix, { recursive: true });
    mkdirSync(wsEvil, { recursive: true });
    symlinkSync(wsEvil, join(wsPrefix, '.untilproven'));
    expect(inspectWorkspaceDir(wsPrefix)).toEqual({ kind: 'unsafe_symlink', path: join(wsPrefix, '.untilproven') });

    // Self (.) and parent (..) links
    for (const target of ['.', '..']) {
      const wsRel = join(dir, `ws-rel-${target.length}`);
      mkdirSync(wsRel, { recursive: true });
      symlinkSync(target, join(wsRel, '.untilproven'));
      expect(inspectWorkspaceDir(wsRel)).toEqual({ kind: 'unsafe_symlink', path: join(wsRel, '.untilproven') });
    }

    // Symlink chains: inside accepted, escaping refused
    const wsChainOk = join(dir, 'ws-chain-ok');
    mkdirSync(join(wsChainOk, 'sub', 'real'), { recursive: true });
    symlinkSync('sub/real', join(wsChainOk, 'hop1'));
    symlinkSync('hop1', join(wsChainOk, '.untilproven'));
    expect(inspectWorkspaceDir(wsChainOk)).toEqual({ kind: 'current', path: join(wsChainOk, '.untilproven') });

    const wsChainOut = join(dir, 'ws-chain-out');
    mkdirSync(wsChainOut, { recursive: true });
    symlinkSync(wsEvil, join(wsChainOut, 'hop1'));
    symlinkSync('hop1', join(wsChainOut, '.untilproven'));
    expect(inspectWorkspaceDir(wsChainOut)).toEqual({ kind: 'unsafe_symlink', path: join(wsChainOut, '.untilproven') });

    // Symlink loop
    const wsLoop = join(dir, 'ws-loop');
    mkdirSync(wsLoop, { recursive: true });
    symlinkSync('loop-b', join(wsLoop, 'loop-a'));
    symlinkSync('loop-a', join(wsLoop, 'loop-b'));
    symlinkSync('loop-a', join(wsLoop, '.untilproven'));
    expect(inspectWorkspaceDir(wsLoop)).toEqual({ kind: 'unsafe_symlink', path: join(wsLoop, '.untilproven') });

    // Symlink to an inside regular file
    const wsFileLink = join(dir, 'ws-file-link');
    mkdirSync(wsFileLink, { recursive: true });
    writeFileSync(join(wsFileLink, 'notes.txt'), 'plain\n');
    symlinkSync('notes.txt', join(wsFileLink, '.untilproven'));
    expect(inspectWorkspaceDir(wsFileLink)).toEqual({ kind: 'unsafe_symlink', path: join(wsFileLink, '.untilproven') });

    // Workspace whose parent directory is itself a symlink (must keep working)
    const realParent = join(dir, 'real-parent');
    const symParent = join(dir, 'sym-parent');
    mkdirSync(join(realParent, 'ws-real', '.untilproven'), { recursive: true });
    mkdirSync(join(realParent, 'ws-sym', 'store-data'), { recursive: true });
    symlinkSync('store-data', join(realParent, 'ws-sym', '.untilproven'));
    mkdirSync(join(realParent, 'ws-esc'), { recursive: true });
    symlinkSync(wsEvil, join(realParent, 'ws-esc', '.untilproven'));
    symlinkSync(realParent, symParent);

    expect(inspectWorkspaceDir(join(symParent, 'ws-real'))).toEqual({ kind: 'current', path: join(symParent, 'ws-real', '.untilproven') });
    expect(inspectWorkspaceDir(join(symParent, 'ws-sym'))).toEqual({ kind: 'current', path: join(symParent, 'ws-sym', '.untilproven') });
    expect(inspectWorkspaceDir(join(symParent, 'ws-esc'))).toEqual({ kind: 'unsafe_symlink', path: join(symParent, 'ws-esc', '.untilproven') });
  });

  itSymlink('ensureSafeStoreDir refuses nested escaping directory components and store prefix collisions', () => {
    const ws = join(dir, 'ws-nested-guard');
    const store = join(ws, '.untilproven');
    const storeEvil = join(ws, '.untilproven-evil');
    const outside = join(dir, 'outside-nested');
    mkdirSync(store, { recursive: true });
    mkdirSync(storeEvil, { recursive: true });
    mkdirSync(outside, { recursive: true });

    // Multi-level nested component escaping before the leaf subdir exists
    symlinkSync(outside, join(store, 'nested'));
    expect(() => ensureSafeStoreDir(store, join(store, 'nested', 'deep'))).toThrow(UnsafePathError);
    expect(readdirSync(outside)).toEqual([]);

    // Store prefix collision (.untilproven vs .untilproven-evil)
    symlinkSync(storeEvil, join(store, 'tasks'));
    expect(() => ensureSafeStoreDir(store, join(store, 'tasks'))).toThrow(UnsafePathError);
    expect(readdirSync(storeEvil)).toEqual([]);
  });

  itSymlink('writeStoreTempFile refuses a pre-planted symlink or hard link without modifying the outside target', () => {
    const ws = join(dir, 'ws-temp-guard');
    const store = join(ws, '.untilproven');
    const outside = join(dir, 'outside-temp-target.txt');
    const missing = join(dir, 'missing-temp-target.txt');
    mkdirSync(store, { recursive: true });
    writeFileSync(outside, 'ORIGINAL');

    const symTemp = join(store, 'state.json.sym.tmp');
    symlinkSync(outside, symTemp);
    expect(() => writeStoreTempFile(store, symTemp, 'OVERWRITTEN')).toThrow(UnsafePathError);
    expect(readFileSync(outside, 'utf8')).toBe('ORIGINAL');

    const danglingTemp = join(store, 'state.json.dangling.tmp');
    symlinkSync(missing, danglingTemp);
    expect(() => writeStoreTempFile(store, danglingTemp, 'OVERWRITTEN')).toThrow(UnsafePathError);
    expect(existsSync(missing)).toBe(false);

    const hardTemp = join(store, 'state.json.hard.tmp');
    linkSync(outside, hardTemp);
    expect(() => writeStoreTempFile(store, hardTemp, 'OVERWRITTEN')).toThrow();
    expect(readFileSync(outside, 'utf8')).toBe('ORIGINAL');
  });

  it('does not let a regular file named .proof-of-done or .untilproven hide a parent workspace', async () => {
    await contract();
    await pod(['move', 'POD-1', 'in-progress']);

    for (const [folder, name] of [
      ['sub-legacy', '.proof-of-done'],
      ['sub-current', '.untilproven'],
    ] as const) {
      const sub = join(dir, folder);
      mkdirSync(sub, { recursive: true });
      const decoy = join(sub, name);
      writeFileSync(decoy, 'not a workspace folder\n');

      const gate = await pod(['gate', '--in-progress'], { cwd: sub });
      expect(gate.code, name).toBe(EXIT.notProven);
      expect(gate.out, name).toContain('POD-1');

      const hook = await pod(['gate', '--in-progress', '--hook'], { cwd: sub });
      expect(hook.code, name).toBe(HOOK_BLOCK);
      expect(hook.err, name).toContain('POD-1 needs evidence');
      expect(readFileSync(decoy, 'utf8')).toBe('not a workspace folder\n');
    }
  });

  it('does not treat a regular file beside a real workspace folder as a conflict', async () => {
    const wsCurrent = join(dir, 'ws-current-file');
    mkdirSync(join(wsCurrent, '.untilproven', 'tasks'), { recursive: true });
    writeFileSync(join(wsCurrent, '.proof-of-done'), 'plain file\n');
    expect((await pod(['list'], { cwd: wsCurrent })).code).toBe(EXIT.ok);
    expect((await pod(['init'], { cwd: wsCurrent })).code).toBe(EXIT.ok);

    const wsLegacy = join(dir, 'ws-legacy-file');
    mkdirSync(join(wsLegacy, '.proof-of-done', 'tasks'), { recursive: true });
    writeFileSync(join(wsLegacy, '.untilproven'), 'plain file\n');
    const listed = await pod(['list'], { cwd: wsLegacy });
    expect(listed.code).toBe(EXIT.ok);
    expect(listed.err).toContain('.proof-of-done');
    expect((await pod(['init'], { cwd: wsLegacy })).code).toBe(EXIT.ok);
  });

  it.each(['.untilproven', '.proof-of-done'])('refuses init cleanly when %s is a regular file', async (name) => {
    const ws = join(dir, `ws-file-${name.slice(1)}`);
    mkdirSync(ws, { recursive: true });
    const file = join(ws, name);
    writeFileSync(file, 'keep me\n');

    const result = await pod(['init'], { cwd: ws });
    expect(result.code).toBe(EXIT.error);
    expect(result.err).toContain(file);
    expect(result.err).toContain('not a directory');
    expect(result.err).not.toContain('ENOTDIR');
    expect(readFileSync(file, 'utf8')).toBe('keep me\n');
    expect(existsSync(join(ws, name === '.untilproven' ? '.proof-of-done' : '.untilproven'))).toBe(false);
  });

  it('accepts UNTILPROVEN_* environment variables and keeps POD_* working as fallbacks', async () => {
    const [tests] = await contract();
    const submitted = await call('submit-evidence', { criterionId: tests, kind: 'test_run', summary: 'Unit suite on the branch', passed: 43, failed: 0 });
    const id = submitted.body['evidenceId'] as string;

    const accepted = await pod(['accept', id], {
      interactive: false,
      env: { POD_USER: 'legacy-user', UNTILPROVEN_USER: 'new-user', UNTILPROVEN_ALLOW_NONINTERACTIVE: '1' },
    });
    expect(accepted.code).toBe(EXIT.ok);
    expect(accepted.out).toContain('Accepted');
    expect(accepted.out).toContain('as new-user.');

    await pod(['new', 'Legacy env check', '-c', 'Checks fallback']);
    const started = await pod(['start', 'POD-2'], {
      interactive: false,
      env: { POD_USER: 'legacy-user', POD_ALLOW_NONINTERACTIVE: '1' },
    });
    expect(started.code).toBe(EXIT.ok);
    expect((await json<Shown>(['show', 'POD-2'])).criteria).toHaveLength(1);
  });

  it('runs as a program, and survives a reader that stops early', () => {
    const tsx = join(__dirname, '../node_modules/tsx/dist/cli.mjs');
    const cli = join(__dirname, '../src/local/cli.ts');
    const out = execFileSync(process.execPath, [tsx, cli, 'init'], { cwd: dir, encoding: 'utf8' });
    expect(out).toContain('Ready:');
    expect(existsSync(root)).toBe(true);
    const status = execFileSync('sh', ['-c', `"${process.execPath}" "${tsx}" "${cli}" help | head -1; echo "exit \${PIPESTATUS:-0}"`], { cwd: dir, encoding: 'utf8' });
    expect(status).toContain('UntilProven');
    expect(status).not.toContain('EPIPE');
  }, 30_000);
});
