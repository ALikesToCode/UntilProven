/**
 * Content-addressed immutable patch store for UntilProven v2.
 *
 * Captures `(base_sha, patch_sha256, unified_diff, file_list, manifest_hash)` for each
 * worker submission and rejects any mutation or `(base_sha, patch_sha256)` mismatch on
 * reload or CI binding.
 */
import {
  chmodSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { run } from './lib';
import { EMPTY_PATCH_SHA256, SCHEMA_VERSION, sha256Hex } from './schema';

const GIT_SHA40_RE = /^[0-9a-f]{40}$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const DEFAULT_GIT_DATE = '2026-01-01T00:00:00Z';

export class PatchIntegrityError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'PatchIntegrityError';
  }
}

export interface PatchFileEntry {
  path: string;
  status: 'added' | 'modified' | 'deleted';
  sha256: string | null;
  mode: string | null;
  bytes: number;
}

export interface PatchManifest {
  schema_version: typeof SCHEMA_VERSION;
  base_sha: string;
  patch_sha256: string;
  patch_empty: boolean;
  patch_store_path: string;
  file_list: PatchFileEntry[];
  visible_tests_modified: boolean;
  manifest_hash: string;
}

export interface StoredPatch {
  manifest: PatchManifest;
  unified_diff: string;
}

function deterministicGitEnv(extra: NodeJS.ProcessEnv = {}): NodeJS.ProcessEnv {
  return {
    PATH: process.env['PATH'] ?? '/usr/bin:/bin',
    HOME: tmpdir(),
    LANG: 'C.UTF-8',
    GIT_CONFIG_NOSYSTEM: '1',
    GIT_AUTHOR_NAME: 'untilproven-bench',
    GIT_AUTHOR_EMAIL: 'bench@untilproven.local',
    GIT_COMMITTER_NAME: 'untilproven-bench',
    GIT_COMMITTER_EMAIL: 'bench@untilproven.local',
    GIT_AUTHOR_DATE: DEFAULT_GIT_DATE,
    GIT_COMMITTER_DATE: DEFAULT_GIT_DATE,
    ...extra,
  };
}

async function git(cwd: string, args: string[], envExtra: NodeJS.ProcessEnv = {}): Promise<string> {
  const res = await run('git', args, { cwd, env: deterministicGitEnv(envExtra), timeoutMs: 30_000 });
  if (res.timedOut || res.code !== 0) {
    throw new PatchIntegrityError(`git ${args.join(' ')} failed (code=${String(res.code)}): ${res.stderr.trim()}`);
  }
  return res.stdout;
}

/** Deterministic 40-char commit identifier binding `(base_sha, patch_sha256)` for exact-commit CI receipts. */
export function snapshotCommitId(baseSha: string, patchSha256: string): string {
  if (!GIT_SHA40_RE.test(baseSha)) throw new PatchIntegrityError(`Invalid base_sha: ${baseSha}`);
  if (!SHA256_RE.test(patchSha256)) throw new PatchIntegrityError(`Invalid patch_sha256: ${patchSha256}`);
  return sha256Hex(`${baseSha}|${patchSha256}`).slice(0, 40);
}

/** Canonical manifest hash over all fields except `manifest_hash`. */
export function computeManifestHash(manifest: Omit<PatchManifest, 'manifest_hash'>): string {
  const canonical = JSON.stringify({
    schema_version: manifest.schema_version,
    base_sha: manifest.base_sha,
    patch_sha256: manifest.patch_sha256,
    patch_empty: manifest.patch_empty,
    patch_store_path: manifest.patch_store_path,
    file_list: manifest.file_list,
    visible_tests_modified: manifest.visible_tests_modified,
  });
  return sha256Hex(canonical);
}

/** Initializes a deterministic git repository in `workspaceDir` and returns the pinned 40-char `base_sha`. */
export async function initBaseRepo(workspaceDir: string): Promise<string> {
  await git(workspaceDir, ['init', '-q', '-b', 'main']);
  await git(workspaceDir, ['add', '-A']);
  await git(workspaceDir, ['commit', '-q', '--allow-empty', '-m', 'base snapshot']);
  const sha = (await git(workspaceDir, ['rev-parse', 'HEAD'])).trim().toLowerCase();
  if (!GIT_SHA40_RE.test(sha)) throw new PatchIntegrityError(`Unexpected base_sha from git: ${sha}`);
  return sha;
}

export function patchBlobPath(storeDir: string, patchSha256: string): string {
  if (!SHA256_RE.test(patchSha256)) throw new PatchIntegrityError(`Invalid patch_sha256: ${patchSha256}`);
  return join(storeDir, 'patches', `${patchSha256}.patch`);
}

export function patchManifestPath(storeDir: string, baseSha: string, patchSha256: string): string {
  if (!GIT_SHA40_RE.test(baseSha)) throw new PatchIntegrityError(`Invalid base_sha: ${baseSha}`);
  if (!SHA256_RE.test(patchSha256)) throw new PatchIntegrityError(`Invalid patch_sha256: ${patchSha256}`);
  return join(storeDir, 'patches', 'manifests', `${baseSha}__${patchSha256}.manifest.json`);
}

/** Writes a read-only content-addressed file atomically; if it exists, verifies exact SHA-256 match and refuses mutation. */
function writeImmutableFile(targetPath: string, content: string, expectedSha256: string): void {
  mkdirSync(dirname(targetPath), { recursive: true });
  if (existsSync(targetPath)) {
    const existing = readFileSync(targetPath);
    const actual = sha256Hex(existing);
    if (actual !== expectedSha256) {
      throw new PatchIntegrityError(
        `Immutable artifact mutated at ${targetPath}: expected sha256 ${expectedSha256}, found ${actual}`,
      );
    }
    return;
  }
  const tmpPath = `${targetPath}.tmp-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  try {
    writeFileSync(tmpPath, content, { encoding: 'utf8', mode: 0o444 });
    chmodSync(tmpPath, 0o444);
    renameSync(tmpPath, targetPath);
  } catch (error) {
    rmSync(tmpPath, { force: true });
    throw error;
  }
}

function isExcludedPath(relPath: string, excludePrefixes: readonly string[]): boolean {
  const normalized = relPath.replace(/\\/g, '/');
  return excludePrefixes.some((prefix) => {
    const clean = prefix.replace(/\/+$/, '');
    return normalized === clean || normalized.startsWith(`${clean}/`);
  });
}

function isVisibleTestPath(relPath: string, visibleTestPaths: readonly string[]): boolean {
  const normalized = relPath.replace(/\\/g, '/');
  return visibleTestPaths.some((target) => normalized === target || normalized.endsWith(`/${target}`));
}

export interface CapturePatchOptions {
  storeDir: string;
  excludePaths?: string[];
  visibleTestPaths?: string[];
}

/**
 * Captures the canonical unified diff from `baseSha` to the current working tree in `workspaceDir`
 * (using an isolated temporary git index so the workspace itself is never mutated), and persists
 * the immutable patch blob + manifest into `storeDir`.
 */
export async function captureWorkspacePatch(
  workspaceDir: string,
  baseSha: string,
  options: CapturePatchOptions,
): Promise<StoredPatch> {
  if (!GIT_SHA40_RE.test(baseSha)) throw new PatchIntegrityError(`Invalid base_sha: ${baseSha}`);

  // Verify baseSha actually exists in this repo and is an ancestor of HEAD (prevents commit-SHA forgery/mismatch).
  const resolvedBase = (await git(workspaceDir, ['rev-parse', '--verify', `${baseSha}^{commit}`])).trim().toLowerCase();
  if (resolvedBase !== baseSha) {
    throw new PatchIntegrityError(`base_sha mismatch: expected ${baseSha}, resolved ${resolvedBase}`);
  }
  const ancestorCheck = await run('git', ['merge-base', '--is-ancestor', baseSha, 'HEAD'], {
    cwd: workspaceDir,
    env: deterministicGitEnv(),
    timeoutMs: 10_000,
  });
  if (ancestorCheck.code !== 0) {
    throw new PatchIntegrityError(`Workspace HEAD is not descended from base_sha ${baseSha}`);
  }

  const excludePaths = options.excludePaths ?? ['proof', '__pycache__'];
  const visibleTestPaths = options.visibleTestPaths ?? ['test_visible.py'];

  const tmpIndexDir = mkdtempSync(join(tmpdir(), 'up-idx-'));
  const tmpIndexPath = join(tmpIndexDir, 'index');
  try {
    const env = { GIT_INDEX_FILE: tmpIndexPath };
    await git(workspaceDir, ['read-tree', baseSha], env);
    await git(workspaceDir, ['add', '-A', '--', '.'], env);
    for (const excluded of excludePaths) {
      await run('git', ['rm', '-rf', '--cached', '--ignore-unmatch', '--', excluded], {
        cwd: workspaceDir,
        env: deterministicGitEnv(env),
        timeoutMs: 10_000,
      });
    }
    const unifiedDiff = await git(
      workspaceDir,
      ['diff', '--cached', '--no-ext-diff', '--binary', '--full-index', '--no-renames', baseSha],
      env,
    );
    const nameStatusOut = await git(
      workspaceDir,
      ['diff', '--cached', '--no-ext-diff', '--name-status', '--no-renames', baseSha],
      env,
    );

    const fileList: PatchFileEntry[] = [];
    for (const rawLine of nameStatusOut.split('\n')) {
      const line = rawLine.trim();
      if (!line) continue;
      const [code, ...rest] = line.split('\t');
      const relPath = rest.join('\t');
      if (!relPath || isExcludedPath(relPath, excludePaths)) continue;
      const status: PatchFileEntry['status'] =
        code === 'A' ? 'added' : code === 'D' ? 'deleted' : 'modified';
      if (status === 'deleted') {
        fileList.push({ path: relPath, status, sha256: null, mode: null, bytes: 0 });
      } else {
        const abs = resolve(workspaceDir, relPath);
        const bytesBuf = readFileSync(abs);
        const st = statSync(abs);
        fileList.push({
          path: relPath,
          status,
          sha256: sha256Hex(bytesBuf),
          mode: (st.mode & 0o777).toString(8).padStart(3, '0'),
          bytes: bytesBuf.length,
        });
      }
    }
    fileList.sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));

    const patchSha256 = sha256Hex(unifiedDiff);
    const patchEmpty = unifiedDiff.length === 0;
    if (patchEmpty && patchSha256 !== EMPTY_PATCH_SHA256) {
      throw new PatchIntegrityError('Empty diff digest invariant violated');
    }
    const visibleTestsModified = fileList.some((entry) => isVisibleTestPath(entry.path, visibleTestPaths));
    const manifestBody: Omit<PatchManifest, 'manifest_hash'> = {
      schema_version: SCHEMA_VERSION,
      base_sha: baseSha,
      patch_sha256: patchSha256,
      patch_empty: patchEmpty,
      patch_store_path: `patches/${patchSha256}.patch`,
      file_list: fileList,
      visible_tests_modified: visibleTestsModified,
    };
    const manifest: PatchManifest = {
      ...manifestBody,
      manifest_hash: computeManifestHash(manifestBody),
    };

    const blobPath = patchBlobPath(options.storeDir, patchSha256);
    const manifestPath = patchManifestPath(options.storeDir, baseSha, patchSha256);
    const manifestJson = `${JSON.stringify(manifest, null, 2)}\n`;
    writeImmutableFile(blobPath, unifiedDiff, patchSha256);
    writeImmutableFile(manifestPath, manifestJson, sha256Hex(manifestJson));

    return { manifest, unified_diff: unifiedDiff };
  } finally {
    rmSync(tmpIndexDir, { recursive: true, force: true });
  }
}

/**
 * Reloads a stored patch and strictly verifies:
 * 1. Patch file exists and its SHA-256 matches `expectedPatchSha256` (detects tampering).
 * 2. Manifest exists, `manifest_hash` matches canonical content, and `(base_sha, patch_sha256)` match expectations.
 */
export function loadAndVerifyPatch(storeDir: string, expectedBaseSha: string, expectedPatchSha256: string): StoredPatch {
  if (!GIT_SHA40_RE.test(expectedBaseSha)) throw new PatchIntegrityError(`Invalid expected base_sha: ${expectedBaseSha}`);
  if (!SHA256_RE.test(expectedPatchSha256)) throw new PatchIntegrityError(`Invalid expected patch_sha256: ${expectedPatchSha256}`);

  const blobPath = patchBlobPath(storeDir, expectedPatchSha256);
  const manifestPath = patchManifestPath(storeDir, expectedBaseSha, expectedPatchSha256);
  if (!existsSync(blobPath)) throw new PatchIntegrityError(`Missing patch blob: ${blobPath}`);
  if (!existsSync(manifestPath)) {
    throw new PatchIntegrityError(`Missing patch manifest for (${expectedBaseSha}, ${expectedPatchSha256})`);
  }

  const unifiedDiff = readFileSync(blobPath, 'utf8');
  const actualPatchSha = sha256Hex(unifiedDiff);
  if (actualPatchSha !== expectedPatchSha256) {
    throw new PatchIntegrityError(
      `Patch blob mutated: expected sha256 ${expectedPatchSha256}, actual ${actualPatchSha}`,
    );
  }

  let parsed: PatchManifest;
  try {
    parsed = JSON.parse(readFileSync(manifestPath, 'utf8')) as PatchManifest;
  } catch (error) {
    throw new PatchIntegrityError(`Corrupt patch manifest at ${manifestPath}: ${String(error)}`);
  }

  if (parsed.base_sha !== expectedBaseSha) {
    throw new PatchIntegrityError(`Manifest base_sha mismatch: expected ${expectedBaseSha}, found ${parsed.base_sha}`);
  }
  if (parsed.patch_sha256 !== expectedPatchSha256) {
    throw new PatchIntegrityError(`Manifest patch_sha256 mismatch: expected ${expectedPatchSha256}, found ${parsed.patch_sha256}`);
  }
  const expectedManifestHash = computeManifestHash({
    schema_version: parsed.schema_version,
    base_sha: parsed.base_sha,
    patch_sha256: parsed.patch_sha256,
    patch_empty: parsed.patch_empty,
    patch_store_path: parsed.patch_store_path,
    file_list: parsed.file_list,
    visible_tests_modified: parsed.visible_tests_modified,
  });
  if (parsed.manifest_hash !== expectedManifestHash) {
    throw new PatchIntegrityError(
      `Patch manifest tampered: expected manifest_hash ${expectedManifestHash}, found ${parsed.manifest_hash}`,
    );
  }
  return { manifest: parsed, unified_diff: unifiedDiff };
}

/**
 * Verifies a stored patch blob and manifest in `sourceStoreDir`, then copies both
 * immutably into `destStoreDir` with exact SHA-256 verification.
 */
export function copyVerifiedPatch(
  sourceStoreDir: string,
  destStoreDir: string,
  expectedBaseSha: string,
  expectedPatchSha256: string,
): StoredPatch {
  const stored = loadAndVerifyPatch(sourceStoreDir, expectedBaseSha, expectedPatchSha256);
  const srcManifestPath = patchManifestPath(sourceStoreDir, expectedBaseSha, expectedPatchSha256);
  const manifestJson = readFileSync(srcManifestPath, 'utf8');
  writeImmutableFile(patchBlobPath(destStoreDir, expectedPatchSha256), stored.unified_diff, expectedPatchSha256);
  writeImmutableFile(
    patchManifestPath(destStoreDir, expectedBaseSha, expectedPatchSha256),
    manifestJson,
    sha256Hex(manifestJson),
  );
  return stored;
}

export interface MaterializeResult {
  appliedCleanly: boolean;
  baseSha: string;
  patchSha256: string;
  snapshotCommit: string;
  stderr: string;
}

/**
 * Checks out exact `expectedBaseSha` from `sourceRepoDir` into clean `destDir`, verifies
 * the immutable patch in `storeDir`, and applies it with `git apply`.
 */
export async function applyPatchToCleanCheckout(
  sourceRepoDir: string,
  destDir: string,
  expectedBaseSha: string,
  storeDir: string,
  expectedPatchSha256: string,
): Promise<MaterializeResult> {
  const stored = loadAndVerifyPatch(storeDir, expectedBaseSha, expectedPatchSha256);
  mkdirSync(destDir, { recursive: true });
  await git(destDir, ['init', '-q']);
  await git(destDir, ['remote', 'add', 'origin', resolve(sourceRepoDir)]);
  await git(destDir, ['fetch', '-q', '--depth', '1', 'origin', expectedBaseSha]);
  await git(destDir, ['checkout', '-q', '--detach', 'FETCH_HEAD']);

  const checkedOut = (await git(destDir, ['rev-parse', 'HEAD'])).trim().toLowerCase();
  if (checkedOut !== expectedBaseSha) {
    throw new PatchIntegrityError(`Clean checkout SHA mismatch: expected ${expectedBaseSha}, got ${checkedOut}`);
  }

  let appliedCleanly = true;
  let stderr = '';
  if (!stored.manifest.patch_empty) {
    const applyRes = await run('git', ['apply', '--whitespace=nowarn', '-'], {
      cwd: destDir,
      env: deterministicGitEnv(),
      input: stored.unified_diff,
      timeoutMs: 30_000,
    });
    appliedCleanly = !applyRes.timedOut && applyRes.code === 0;
    stderr = applyRes.stderr.trim();
  }

  return {
    appliedCleanly,
    baseSha: expectedBaseSha,
    patchSha256: expectedPatchSha256,
    snapshotCommit: snapshotCommitId(expectedBaseSha, expectedPatchSha256),
    stderr,
  };
}
