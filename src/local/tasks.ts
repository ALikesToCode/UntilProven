import { readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { createHash } from 'node:crypto';
import { PodError } from '../core/errors';
import { UnsafePathError, assertSafeStoreDir, assertSafeStoreFile, ensureSafeStoreDir, replaceStoreFile, unsafeFileMessage } from './path-guard';

/**
 * Work items of the local adapter: one Markdown file per task.
 *
 *     ---
 *     status: todo
 *     assignee: dana
 *     ---
 *     # Export the audit log as CSV
 *
 *     ## Acceptance criteria
 *     - All unit tests pass
 *
 * The file name is the key, as in `POD-7.md`. People write and change these files in
 * any editor, and they belong in version control.
 */

export const STATUSES = ['todo', 'in-progress', 'done'] as const;
export type TaskStatus = (typeof STATUSES)[number];

export const STATUS_NAME: Record<TaskStatus, string> = { todo: 'To Do', 'in-progress': 'In Progress', done: 'Done' };
/** The category names the services share with Jira. */
export const STATUS_CATEGORY: Record<TaskStatus, string> = { todo: 'new', 'in-progress': 'indeterminate', done: 'done' };

export const TASK_KEY = /^([A-Za-z][A-Za-z0-9_]{0,63})-(\d{1,12})$/;

export interface Task {
  key: string;
  projectKey: string;
  summary: string;
  body: string;
  status: TaskStatus;
  type: string;
  assignee: string | null;
  parent: string | null;
  labels: string[];
  /** Epoch milliseconds. */
  created: number;
  /** When the status last moved between to do, in progress and done. */
  statusChanged: number | null;
}

const FRONT = /^---[ \t]*\n([\s\S]*?)\n---[ \t]*(?:\n|$)/;

const toStatus = (key: string, raw: string | undefined): TaskStatus => {
  if (raw === undefined) return 'todo';
  const value = raw.toLowerCase().replace(/[\s_]+/g, '-');
  if (value === 'todo' || value === 'to-do') return 'todo';
  if (value === 'done' || value === 'closed') return 'done';
  if (value === 'in-progress' || value === 'doing' || value === 'started') return 'in-progress';
  throw new PodError('invalid', `tasks/${key}.md has an invalid status. Use todo, in-progress or done.`);
};

const toTime = (raw: string | undefined): number | null => {
  if (!raw) return null;
  const time = Date.parse(raw);
  return Number.isNaN(time) ? null : time;
};

/**
 * Reads a task file. `fileTime` stands in where a file written by hand gives no date:
 * for when the task was created, and for when it was closed if it says `status: done`.
 */
export function parseTask(key: string, source: string, fileTime: number): Task {
  const text = source.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  const fields: Record<string, string> = {};
  const front = FRONT.exec(text);
  if (!front && /^---[ \t]*\n/.test(text) && /^\s*status\s*:/im.test(text)) {
    throw new PodError('invalid', `tasks/${key}.md has an unfinished header. End the status section with --- on its own line.`);
  }
  for (const line of (front?.[1] ?? '').split('\n')) {
    const field = /^([A-Za-z][A-Za-z-]*)\s*:\s*(.*)$/.exec(line.trim());
    if (!field) continue;
    const name = field[1]!.toLowerCase();
    if (name === 'status' && fields[name] !== undefined) {
      throw new PodError('invalid', `tasks/${key}.md has more than one status. Keep a single status field.`);
    }
    fields[name] = field[2]!.trim();
  }
  const rest = front ? text.slice(front[0].length) : text;
  const title = /^\s*#\s+(.+?)\s*$/m.exec(rest);
  const body = title ? rest.slice(rest.indexOf(title[0]) + title[0].length) : rest;
  const status = toStatus(key, fields['status']);
  const created = toTime(fields['created']) ?? fileTime;
  return {
    key,
    projectKey: TASK_KEY.exec(key)?.[1] ?? key,
    summary: (title?.[1] ?? key).trim().slice(0, 255),
    body: body.trim(),
    status,
    type: fields['type'] || 'Task',
    assignee: fields['assignee'] || null,
    parent: fields['parent'] && TASK_KEY.test(fields['parent']) ? fields['parent'] : null,
    labels: (fields['labels'] ?? '')
      .split(',')
      .map((label) => label.trim())
      .filter(Boolean),
    created,
    statusChanged: toTime(fields['status-changed']) ?? (status === 'done' ? Math.max(fileTime, created) : null),
  };
}

export function formatTask(task: Task): string {
  const front = [
    `status: ${task.status}`,
    `type: ${task.type}`,
    ...(task.assignee ? [`assignee: ${task.assignee}`] : []),
    ...(task.parent ? [`parent: ${task.parent}`] : []),
    ...(task.labels.length > 0 ? [`labels: ${task.labels.join(', ')}`] : []),
    `created: ${new Date(task.created).toISOString()}`,
    ...(task.statusChanged !== null ? [`status-changed: ${new Date(task.statusChanged).toISOString()}`] : []),
  ];
  return `---\n${front.join('\n')}\n---\n# ${task.summary}\n\n${task.body}\n`;
}

/** A number that stands for a project key where the services want a numeric id. Stable across machines. */
export function projectIdOf(projectKey: string): string {
  const digest = createHash('sha256').update(projectKey.toUpperCase()).digest();
  return String(digest.readUIntBE(0, 6));
}

export class TaskFolder {
  private readonly storeRoot: string;

  constructor(
    private readonly dir: string,
    storeRoot?: string,
  ) {
    this.storeRoot = storeRoot ? resolve(storeRoot) : dirname(resolve(dir));
  }

  private path(key: string): string {
    return join(this.dir, `${key}.md`);
  }

  keys(): string[] {
    if (!assertSafeStoreDir(this.storeRoot, this.dir).exists) return [];
    return readdirSync(this.dir)
      .filter((name) => name.endsWith('.md') && TASK_KEY.test(name.slice(0, -3)))
      .map((name) => name.slice(0, -3))
      .sort((a, b) => a.localeCompare(b, 'en', { numeric: true }));
  }

  /** The task with that key, whatever the case of its letters. */
  get(key: string): Task | null {
    if (!TASK_KEY.test(key)) return null;
    const direct = this.path(key);
    let actual: string | undefined;
    if (assertSafeStoreFile(this.storeRoot, direct) === 'file') {
      actual = key;
    } else {
      actual = this.keys().find((k) => k.toLowerCase() === key.toLowerCase());
      if (!actual) return null;
      if (assertSafeStoreFile(this.storeRoot, this.path(actual)) !== 'file') return null;
    }
    const file = this.path(actual);
    try {
      return parseTask(actual, readFileSync(file, 'utf8'), Math.floor(statSync(file).mtimeMs));
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null;
      throw error;
    }
  }

  all(): Task[] {
    return this.keys()
      .map((key) => this.get(key))
      .filter((task): task is Task => task !== null);
  }

  save(task: Task): void {
    if (!TASK_KEY.test(task.key)) {
      throw new UnsafePathError(this.path(task.key), unsafeFileMessage(this.path(task.key)));
    }
    replaceStoreFile(this.storeRoot, this.path(task.key), formatTask(task));
  }

  /**
   * Creates the file of a new task under the next free key of its project. Two
   * commands that run at once cannot get the same key: the file is created only if
   * it does not exist, and the loser takes the next number.
   */
  create(projectKey: string, task: Omit<Task, 'key' | 'projectKey'>): Task {
    if (!TASK_KEY.test(`${projectKey}-1`)) {
      throw new UnsafePathError(this.path(`${projectKey}-1`), unsafeFileMessage(this.path(`${projectKey}-1`)));
    }
    ensureSafeStoreDir(this.storeRoot, this.dir);
    for (let attempt = 0; attempt < 100; attempt++) {
      const key = this.nextKey(projectKey);
      if (!TASK_KEY.test(key)) {
        throw new UnsafePathError(this.path(key), unsafeFileMessage(this.path(key)));
      }
      const created: Task = { ...task, key, projectKey };
      try {
        writeFileSync(this.path(created.key), formatTask(created), { flag: 'wx' });
        return created;
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
      }
    }
    throw new Error(`Could not find a free key in project ${projectKey}.`);
  }

  /** The next free key of a project, as in `POD-8`. */
  nextKey(projectKey: string): string {
    let highest = 0;
    for (const key of this.keys()) {
      const match = TASK_KEY.exec(key);
      if (match && match[1]!.toLowerCase() === projectKey.toLowerCase()) highest = Math.max(highest, Number(match[2]));
    }
    return `${projectKey}-${highest + 1}`;
  }
}
