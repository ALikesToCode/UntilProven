import { existsSync, mkdirSync, mkdtempSync, readdirSync, rmSync, rmdirSync, symlinkSync, unlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const fsHooks = vi.hoisted(() => ({
  beforeRealpath: null as ((path: string) => void) | null,
  beforeRename: null as ((oldPath: string, newPath: string) => void) | null,
  beforeWriteSync: null as (() => void) | null,
  beforeReadFile: null as ((path: string) => void) | null,
}));

vi.mock('node:fs', async () => {
  const actual = await vi.importActual<typeof import('node:fs')>('node:fs');
  return {
    ...actual,
    realpathSync: Object.assign(
      ((path: Parameters<typeof actual.realpathSync>[0], options?: Parameters<typeof actual.realpathSync>[1]) => {
        fsHooks.beforeRealpath?.(String(path));
        return actual.realpathSync(path, options as never);
      }) as typeof actual.realpathSync,
      { native: actual.realpathSync.native },
    ),
    renameSync: ((oldPath: Parameters<typeof actual.renameSync>[0], newPath: Parameters<typeof actual.renameSync>[1]) => {
      fsHooks.beforeRename?.(String(oldPath), String(newPath));
      return actual.renameSync(oldPath, newPath);
    }) as typeof actual.renameSync,
    writeSync: ((...args: Parameters<typeof actual.writeSync>) => {
      fsHooks.beforeWriteSync?.();
      return (actual.writeSync as (...a: unknown[]) => number)(...args);
    }) as typeof actual.writeSync,
    readFileSync: ((...args: Parameters<typeof actual.readFileSync>) => {
      fsHooks.beforeReadFile?.(String(args[0]));
      return (actual.readFileSync as (...a: unknown[]) => unknown)(...args);
    }) as typeof actual.readFileSync,
  };
});

import { FileStore, STATE_VERSION } from '../src/local/file-store';
import { UnsafePathError, assertSafeStoreDir } from '../src/local/path-guard';
import { TaskFolder } from '../src/local/tasks';

const SYMLINKS = (() => {
  const probe = mkdtempSync(join(tmpdir(), 'pod-guard-sym-probe-'));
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
let store: string;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'pod-path-guard-'));
  store = join(dir, '.untilproven');
  mkdirSync(store, { recursive: true });
});

afterEach(() => {
  fsHooks.beforeRealpath = null;
  fsHooks.beforeRename = null;
  fsHooks.beforeWriteSync = null;
  fsHooks.beforeReadFile = null;
  rmSync(dir, { recursive: true, force: true });
});

describe('path-guard concurrent lock release and temp cleanup', () => {
  it('treats a real directory removed between lstatSync and realpathSync as absent instead of unsafe', () => {
    const lockDir = join(store, 'state.json.lock');
    mkdirSync(lockDir);
    let removed = false;
    fsHooks.beforeRealpath = (p) => {
      if (!removed && resolve(p) === resolve(lockDir)) {
        removed = true;
        rmdirSync(lockDir);
      }
    };

    const checked = assertSafeStoreDir(store, lockDir, { allowSymlink: false });
    expect(removed).toBe(true);
    expect(checked.exists).toBe(false);
  });

  it('lets FileStore acquire the lock when another process removes state.json.lock between lstatSync and realpathSync', async () => {
    const file = join(store, 'state.json');
    const lockDir = `${file}.lock`;
    mkdirSync(lockDir);
    let removed = false;
    fsHooks.beforeRealpath = (p) => {
      if (!removed && resolve(p) === resolve(lockDir)) {
        removed = true;
        rmdirSync(lockDir);
      }
    };

    const fsStore = new FileStore(file, store);
    await fsStore.insertEvent({ id: 'after-race', projectId: '1', issueId: 'POD-1', type: 'test', at: 1, actorAccountId: null, channel: null, data: {} });
    expect(removed).toBe(true);
    expect(fsStore.read().events.map((e) => e.id)).toEqual(['after-race']);
    expect(existsSync(lockDir)).toBe(false);
  });

  itSymlink('still refuses a dangling symlink even though realpathSync throws ENOENT', () => {
    const missing = join(dir, 'missing-target');
    const lockLink = join(store, 'state.json.lock');
    const tasksLink = join(store, 'tasks');
    symlinkSync(missing, lockLink);
    symlinkSync(missing, tasksLink);

    expect(() => assertSafeStoreDir(store, lockLink, { allowSymlink: false })).toThrow(UnsafePathError);
    expect(() => assertSafeStoreDir(store, tasksLink)).toThrow(UnsafePathError);
  });

  it('cleans up temporary files when writeSync or renameSync fails', async () => {
    const file = join(store, 'state.json');
    const fsStore = new FileStore(file, store);
    const event = { id: 'e1', projectId: '1', issueId: 'POD-1', type: 'test', at: 1, actorAccountId: null, channel: null, data: {} };

    fsHooks.beforeWriteSync = () => {
      throw Object.assign(new Error('disk full'), { code: 'ENOSPC' });
    };
    await expect(fsStore.insertEvent(event)).rejects.toThrow(/disk full/);
    expect(readdirSync(store).filter((n) => n.endsWith('.tmp'))).toEqual([]);
    fsHooks.beforeWriteSync = null;

    fsHooks.beforeRename = () => {
      throw Object.assign(new Error('rename failed'), { code: 'EIO' });
    };
    await expect(fsStore.insertEvent(event)).rejects.toThrow(/rename failed/);
    expect(readdirSync(store).filter((n) => n.endsWith('.tmp'))).toEqual([]);
  });

  it('handles files disappearing between guard check and readFileSync cleanly', () => {
    const stateFile = join(store, 'state.json');
    writeFileSync(stateFile, JSON.stringify({ version: STATE_VERSION }));
    fsHooks.beforeReadFile = (p) => {
      if (resolve(p) === resolve(stateFile) && existsSync(stateFile)) unlinkSync(stateFile);
    };
    expect(new FileStore(stateFile, store).read().events).toEqual([]);

    const tasksDir = join(store, 'tasks');
    mkdirSync(tasksDir, { recursive: true });
    const taskFile = join(tasksDir, 'POD-1.md');
    writeFileSync(taskFile, '# Vanishing task\n');
    fsHooks.beforeReadFile = (p) => {
      if (resolve(p) === resolve(taskFile) && existsSync(taskFile)) unlinkSync(taskFile);
    };
    expect(new TaskFolder(tasksDir, store).get('POD-1')).toBeNull();
  });
});
