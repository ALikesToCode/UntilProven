import { createHash } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { COMMIT_ID } from '../core/checks';
import { PodError } from '../core/errors';
import { Evidence } from '../core/types';

/**
 * Read-only git inspection for the local adapter.
 *
 * Coding agents often cite commits that do not exist, cite earlier commits after making
 * further edits, or modify test files in the shared checkout. These helpers query git
 * directly without shell interpolation so `review`, `verify`, `audit` and `gate` can
 * compare claims against actual repository state.
 */

export interface GitRepoState {
  root: string;
  head: string | null;
  branch: string | null;
  /** True when files outside `.untilproven/` and `.proof-of-done/` have uncommitted changes. */
  dirty: boolean;
  changedCodeFiles: string[];
  changedStoreFiles: string[];
  testFilesChanged: string[];
}

export interface GitEvidenceFinding {
  severity: 'error' | 'warning';
  code: string;
  note: string;
}

export interface BaseDiffSummary {
  baseRef: string;
  baseCommit: string;
  codeFiles: string[];
  testFiles: string[];
  storeFiles: string[];
}

const TEST_FILE = /(?:^|\/)(?:tests?|__tests__|specs?)\/|\.(?:test|spec)\.[^/]+$|(?:^|\/)test_[^/]+\.py$|_test\.(?:py|go|rb|rs)$/i;
const STORE_FILE = /(?:^|\/)(?:\.untilproven|\.proof-of-done)(?:\/|$)/;

export function isTestFilePath(filePath: string): boolean {
  return TEST_FILE.test(filePath.replace(/\\/g, '/'));
}

export function isStoreFilePath(filePath: string): boolean {
  return STORE_FILE.test(filePath.replace(/\\/g, '/'));
}

function runGit(cwd: string, args: string[], maxBuffer = 1024 * 1024): string | null {
  try {
    return execFileSync('git', args, {
      cwd,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      maxBuffer,
      timeout: 10_000,
    });
  } catch {
    return null;
  }
}

function statusEntries(root: string): string[] {
  // Count a rename as a deletion and an addition, even when one end is in the store.
  const output = runGit(root, ['status', '--porcelain=v1', '-z', '--no-renames', '--untracked-files=all', '--ignore-submodules=none']);
  if (output === null) throw new PodError('invalid', 'Could not read git status. Check the index before retrying.');
  return output.split('\0').filter(Boolean);
}

/** A clean status cannot rule out edits when Git has been told to skip tracked paths. */
export function requireVisibleChanges(root: string): void {
  const index = runGit(root, ['ls-files', '--cached', '-v', '-z'], 32 * 1024 * 1024);
  if (index === null) throw new PodError('invalid', 'Could not check the Git index for hidden changes.');
  for (const entry of index.split('\0')) {
    if (!/^[a-zS] /.test(entry) || isStoreFilePath(entry.slice(2))) continue;
    throw new PodError('invalid', 'Git can hide edits on this checkout. Use a full checkout without assume-unchanged or skip-worktree flags.');
  }
}

/** Inspects the git repository containing `cwd`, or returns null when not in a git worktree. */
export function inspectRepo(cwd: string): GitRepoState | null {
  const top = runGit(cwd, ['rev-parse', '--show-toplevel']);
  if (!top) return null;
  const root = top.trim();
  if (!root) return null;

  const rawHead = runGit(root, ['rev-parse', '--verify', '--quiet', 'HEAD']);
  const head = rawHead ? rawHead.trim().toLowerCase() : null;
  const rawBranch = runGit(root, ['symbolic-ref', '--short', 'HEAD']);
  const branch = rawBranch ? rawBranch.trim() : null;
  const allChanged = statusEntries(root).map((entry) => entry.slice(3));
  const changedStoreFiles = allChanged.filter(isStoreFilePath);
  const changedCodeFiles = allChanged.filter((file) => !isStoreFilePath(file));
  const testFilesChanged = changedCodeFiles.filter(isTestFilePath);

  return {
    root,
    head: head && COMMIT_ID.test(head) ? head : null,
    branch,
    dirty: changedCodeFiles.length > 0,
    changedCodeFiles,
    changedStoreFiles,
    testFilesChanged,
  };
}

/**
 * SHA-256 digest of current HEAD + code status + tracked code diff (excluding `.untilproven/`
 * and `.proof-of-done/`). Snapshots detect changes that persist until the command exits.
 */
export function workingTreeDigest(repoRoot: string): string | null {
  requireVisibleChanges(repoRoot);
  const head = runGit(repoRoot, ['rev-parse', '--verify', '--quiet', 'HEAD'])?.trim() ?? '';
  const codeStatus = statusEntries(repoRoot).filter((entry) => !isStoreFilePath(entry.slice(3))).join('\0');
  const paths = ['--no-ext-diff', '--no-textconv', '--', '.', ':!.untilproven', ':!.proof-of-done'];
  const diff = runGit(repoRoot, ['diff', ...paths]);
  const staged = runGit(repoRoot, ['diff', '--cached', ...paths]);
  if (diff === null || staged === null) return null;
  return createHash('sha256')
    .update(`head:${head}\nstatus:${codeStatus}\ndiff:${diff}\nstaged:${staged}`, 'utf8')
    .digest('hex');
}

/** Resolves a hexadecimal commit id in `repoRoot` to its full SHA, or returns null when absent. */
export function resolveCommit(repoRoot: string, commit: string): string | null {
  const cleaned = commit.trim().toLowerCase();
  if (!COMMIT_ID.test(cleaned)) return null;
  const out = runGit(repoRoot, ['rev-parse', '--verify', '--quiet', `${cleaned}^{commit}`]);
  const resolved = out?.trim().toLowerCase() ?? '';
  return COMMIT_ID.test(resolved) ? resolved : null;
}

/** How many commits `headSha` is ahead of `commitSha`, or null if `commitSha` is not an ancestor of `headSha`. */
export function commitsBehindHead(repoRoot: string, commitSha: string, headSha: string): number | null {
  if (commitSha === headSha) return 0;
  const ancestor = runGit(repoRoot, ['merge-base', '--is-ancestor', commitSha, headSha]);
  if (ancestor === null) return null;
  const count = runGit(repoRoot, ['rev-list', '--count', `${commitSha}..${headSha}`]);
  const parsed = Number(count?.trim());
  return Number.isInteger(parsed) && parsed >= 0 ? parsed : null;
}

/** Lists files changed between `baseRef` and the current working tree (including untracked files). */
export function diffFromBase(repoRoot: string, baseRef: string): BaseDiffSummary | null {
  const ref = baseRef.trim();
  if (!ref || ref.startsWith('-')) return null;
  const baseOut = runGit(repoRoot, ['rev-parse', '--verify', '--quiet', `${ref}^{commit}`]);
  const baseCommit = baseOut?.trim().toLowerCase() ?? '';
  if (!COMMIT_ID.test(baseCommit)) return null;

  const trackedOut = runGit(repoRoot, ['diff', '--name-only', '-z', '--no-renames', '--ignore-submodules=none', baseCommit, '--']);
  const untrackedOut = runGit(repoRoot, ['ls-files', '-z', '--others', '--exclude-standard']);
  if (trackedOut === null || untrackedOut === null) throw new PodError('invalid', 'Could not list changes against the requested Git base.');
  const files = new Set([...trackedOut.split('\0'), ...untrackedOut.split('\0')].filter(Boolean));
  const all = [...files].sort();
  const storeFiles = all.filter(isStoreFilePath);
  const codeFiles = all.filter((file) => !isStoreFilePath(file));
  const testFiles = codeFiles.filter(isTestFilePath);
  return { baseRef: ref, baseCommit, codeFiles, testFiles, storeFiles };
}

/** Compares a piece of code-execution evidence against the actual git repository state. */
export function inspectEvidenceGit(
  repo: GitRepoState,
  evidence: Pick<Evidence, 'kind' | 'channel' | 'details'>,
): GitEvidenceFinding[] {
  if (evidence.kind !== 'test_run' && evidence.kind !== 'build') return [];
  const findings: GitEvidenceFinding[] = [];
  const commit = evidence.details.commit?.trim();

  if (!commit) {
    findings.push({
      severity: 'warning',
      code: 'git.no_commit',
      note: `No commit named; cannot tie this ${evidence.kind === 'test_run' ? 'test run' : 'build'} to a git revision.`,
    });
    if (repo.dirty) {
      findings.push({
        severity: 'warning',
        code: 'git.dirty_tree',
        note: `Working tree has ${repo.changedCodeFiles.length} uncommitted code change${repo.changedCodeFiles.length === 1 ? '' : 's'} outside .untilproven/.`,
      });
    }
    return findings;
  }

  if (!COMMIT_ID.test(commit)) {
    findings.push({
      severity: 'error',
      code: 'git.invalid_commit',
      note: `Commit "${commit}" is not a valid commit id.`,
    });
    return findings;
  }

  const resolved = resolveCommit(repo.root, commit);
  if (!resolved) {
    findings.push({
      severity: 'error',
      code: 'git.missing_commit',
      note: `Commit ${commit.slice(0, 7)} was not found in this git repository.`,
    });
    return findings;
  }

  if (repo.head && resolved !== repo.head) {
    const behind = commitsBehindHead(repo.root, resolved, repo.head);
    if (behind !== null && behind > 0) {
      findings.push({
        severity: 'warning',
        code: 'git.behind_head',
        note: `Evidence cites commit ${resolved.slice(0, 7)}, but git HEAD is ${repo.head.slice(0, 7)} (${behind} commit${behind === 1 ? '' : 's'} ahead).`,
      });
    } else {
      findings.push({
        severity: 'warning',
        code: 'git.different_commit',
        note: `Evidence cites commit ${resolved.slice(0, 7)}, which is not on the current HEAD (${repo.head.slice(0, 7)}).`,
      });
    }
  }

  if (repo.dirty) {
    findings.push({
      severity: 'warning',
      code: 'git.dirty_tree',
      note: `Working tree has ${repo.changedCodeFiles.length} uncommitted code change${repo.changedCodeFiles.length === 1 ? '' : 's'} outside .untilproven/ not captured by commit ${resolved.slice(0, 7)}.`,
    });
  }

  return findings;
}
