import { lstatSync, realpathSync, statSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { AgentService } from '../services/agent';
import { ContractService } from '../services/contracts';
import { GateService } from '../services/gate';
import { ProjectService } from '../services/project';
import { ReceiptService } from '../services/receipts';
import { FileStore, storeFile } from './file-store';
import { LocalWorkGateway } from './local-gateway';
import { isStrictlyInside } from './path-guard';
import { VerdictSigner } from './signing';
import { TaskFolder } from './tasks';

/** The folder that holds the task files and the store. */
export const HOME = '.untilproven';
/** The folder name used before the rename. Still read and written when only it exists. */
export const LEGACY_HOME = '.proof-of-done';

export interface LocalApp {
  root: string;
  tasks: TaskFolder;
  store: FileStore;
  work: LocalWorkGateway;
  contracts: ContractService;
  projects: ProjectService;
  gate: GateService;
  receipts: ReceiptService;
  agent: AgentService;
}

type EntryState =
  | { kind: 'missing' }
  | { kind: 'dir'; path: string }
  | { kind: 'not_dir'; path: string }
  | { kind: 'unsafe_symlink'; path: string };

export type DirInspection =
  | { kind: 'none' }
  | { kind: 'current'; path: string }
  | { kind: 'legacy'; path: string }
  | { kind: 'conflict'; dir: string; current: string; legacy: string }
  | { kind: 'not_dir'; path: string }
  | { kind: 'unsafe_symlink'; path: string };

export type FoundRoot =
  | { kind: 'current'; path: string }
  | { kind: 'legacy'; path: string }
  | { kind: 'conflict'; dir: string; current: string; legacy: string }
  | { kind: 'unsafe_symlink'; path: string };

/**
 * Inspects one candidate folder (`dir/name`) without following symlinks outside `dir`.
 * Real directories and symlinks resolving to a real directory strictly inside `dir` are
 * accepted; outside, dangling, self, or non-directory symlinks are refused.
 */
function inspectEntry(dir: string, name: string): EntryState {
  const candidate = join(dir, name);
  let linkStat;
  try {
    linkStat = lstatSync(candidate);
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === 'ENOENT' || code === 'ENOTDIR') return { kind: 'missing' };
    throw error;
  }
  if (linkStat.isDirectory()) return { kind: 'dir', path: candidate };
  if (!linkStat.isSymbolicLink()) return { kind: 'not_dir', path: candidate };

  let parentReal: string;
  let targetReal: string;
  try {
    parentReal = realpathSync(dir);
    targetReal = realpathSync(candidate);
  } catch {
    return { kind: 'unsafe_symlink', path: candidate };
  }
  if (!isStrictlyInside(parentReal, targetReal)) return { kind: 'unsafe_symlink', path: candidate };
  try {
    return statSync(targetReal).isDirectory() ? { kind: 'dir', path: candidate } : { kind: 'unsafe_symlink', path: candidate };
  } catch {
    return { kind: 'unsafe_symlink', path: candidate };
  }
}

/** Inspects `dir` for `.untilproven` and `.proof-of-done` with one shared set of rules. */
export function inspectWorkspaceDir(dir: string): DirInspection {
  const resolved = resolve(dir);
  const current = inspectEntry(resolved, HOME);
  const legacy = inspectEntry(resolved, LEGACY_HOME);

  if (current.kind === 'unsafe_symlink') return current;
  if (legacy.kind === 'unsafe_symlink') return legacy;
  if (current.kind === 'dir' && legacy.kind === 'dir') {
    return { kind: 'conflict', dir: resolved, current: current.path, legacy: legacy.path };
  }
  if (current.kind === 'dir') return { kind: 'current', path: current.path };
  if (legacy.kind === 'dir') return { kind: 'legacy', path: legacy.path };
  if (current.kind === 'not_dir') return current;
  if (legacy.kind === 'not_dir') return legacy;
  return { kind: 'none' };
}

/**
 * The nearest `.untilproven` folder at or above `from`, or `.proof-of-done` when
 * only the old name exists. Reports a conflict if both folders sit in the same directory,
 * refuses symlinks outside their parent directory or dangling symlinks, and skips regular files.
 */
export function locateRoot(from: string): FoundRoot | null {
  let dir = resolve(from);
  for (;;) {
    const found = inspectWorkspaceDir(dir);
    if (found.kind !== 'none' && found.kind !== 'not_dir') return found;
    const parent = dirname(dir);
    if (parent === dir) return null;
    dir = parent;
  }
}

/** The nearest `.untilproven` (or legacy `.proof-of-done`) folder at or above `from`, or null. */
export function findRoot(from: string): string | null {
  const found = locateRoot(from);
  if (!found || found.kind === 'conflict' || found.kind === 'unsafe_symlink') return null;
  return found.path;
}

/**
 * The same services the Jira app runs, on a folder of task files and a JSON store.
 * There is no Teamwork Graph here, so a pull request or a build gets no second source.
 */
export function openLocal(root: string, now?: () => number, sign?: VerdictSigner): LocalApp {
  const tasks = new TaskFolder(join(root, 'tasks'), root);
  const store = new FileStore(storeFile(root), root, sign);
  const work = new LocalWorkGateway(tasks, store, now);
  const contracts = new ContractService(store, work, now);
  const projects = new ProjectService(store, work, now);
  const gate = new GateService(store, work, now);
  const receipts = new ReceiptService(store, work, now);
  const agent = new AgentService(contracts, projects, work, store, { linked: async () => null });
  return { root, tasks, store, work, contracts, projects, gate, receipts, agent };
}
