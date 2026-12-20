import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { EXIT, run } from '../src/local/cli';
import { parseTask } from '../src/local/tasks';

let workspace: string;
let root: string;
let now: number;

beforeEach(async () => {
  workspace = mkdtempSync(join(tmpdir(), 'untilproven-gate-'));
  root = join(workspace, '.untilproven');
  now = Date.UTC(2026, 11, 19);
  expect((await cli('init')).code).toBe(EXIT.ok);
});

afterEach(() => rmSync(workspace, { recursive: true, force: true }));

async function cli(...args: string[]) {
  const out: string[] = [];
  const err: string[] = [];
  const code = await run(args, {
    cwd: workspace,
    now: () => ++now,
    interactive: true,
    env: { UNTILPROVEN_USER: 'reviewer' },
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
