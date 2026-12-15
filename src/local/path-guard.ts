import { randomBytes } from 'node:crypto';
import { closeSync, constants, fsyncSync, lstatSync, mkdirSync, openSync, realpathSync, renameSync, statSync, unlinkSync, writeSync } from 'node:fs';
import { dirname, isAbsolute, join, relative, resolve, sep } from 'node:path';

/**
 * Path containment guards for the local adapter.
 *
 * Every directory and file read or written under a store root is checked against the
 * store's real path via `path.relative` (never string prefixes) so symbolic links inside
 * a cloned workspace cannot direct reads or writes outside the store.
 *
 * TOCTOU races between validation and a subsequent filesystem call require a concurrent
 * second local process with write access to the workspace and are out of scope here.
 */

export class UnsafePathError extends Error {
  constructor(
    public readonly targetPath: string,
    message: string,
  ) {
    super(message);
    this.name = 'UnsafePathError';
  }
}

export function unsafeDirMessage(path: string): string {
  return `Refusing ${path}: the folder must be a real directory inside the workspace.`;
}

export function unsafeFileMessage(path: string): string {
  return `Refusing ${path}: the file must be a real file inside the workspace.`;
}

/** True when `targetReal` is strictly inside `baseReal` (never equal, never escaping, never cross-drive). */
export function isStrictlyInside(baseReal: string, targetReal: string): boolean {
  const rel = relative(baseReal, targetReal);
  return rel !== '' && rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel);
}

/** True when `targetReal` equals `baseReal` or is strictly inside it. */
export function isInsideOrEqual(baseReal: string, targetReal: string): boolean {
  const rel = relative(baseReal, targetReal);
  return rel === '' || (rel !== '..' && !rel.startsWith(`..${sep}`) && !isAbsolute(rel));
}

export interface CheckedDir {
  exists: boolean;
  rootReal?: string;
  realPath?: string;
}

export interface CheckDirOptions {
  /** When false, the final component must not be a symbolic link at all (used for lock directories). */
  allowSymlink?: boolean;
}

/**
 * Checks that every existing directory component from `storeRoot` down to `targetDir`
 * stays at or inside `storeRoot`'s real path and is a real directory (or a symlink to one
 * inside `storeRoot`, unless `allowSymlink` is false on the final component).
 *
 * Returns `{ exists: false }` when `storeRoot` or an uncreated suffix is absent; dangling
 * or cyclic symlinks are always refused with `UnsafePathError`.
 */
export function assertSafeStoreDir(storeRoot: string, targetDir: string, options: CheckDirOptions = {}): CheckedDir {
  const resolvedRoot = resolve(storeRoot);
  const resolvedTarget = resolve(targetDir);
  if (!isInsideOrEqual(resolvedRoot, resolvedTarget)) {
    throw new UnsafePathError(targetDir, unsafeDirMessage(targetDir));
  }

  let rootStat;
  try {
    rootStat = lstatSync(resolvedRoot);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return { exists: false };
    throw new UnsafePathError(resolvedRoot, unsafeDirMessage(resolvedRoot));
  }

  let rootReal: string;
  if (rootStat.isDirectory()) {
    try {
      rootReal = realpathSync(resolvedRoot);
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'ENOENT') return { exists: false };
      throw new UnsafePathError(resolvedRoot, unsafeDirMessage(resolvedRoot));
    }
  } else if (rootStat.isSymbolicLink()) {
    try {
      rootReal = realpathSync(resolvedRoot);
      if (!statSync(rootReal).isDirectory()) throw new UnsafePathError(resolvedRoot, unsafeDirMessage(resolvedRoot));
    } catch (error) {
      if (error instanceof UnsafePathError) throw error;
      throw new UnsafePathError(resolvedRoot, unsafeDirMessage(resolvedRoot));
    }
  } else {
    throw new UnsafePathError(resolvedRoot, unsafeDirMessage(resolvedRoot));
  }

  const rel = relative(resolvedRoot, resolvedTarget);
  if (rel === '') return { exists: true, rootReal, realPath: rootReal };

  const parts = rel.split(sep).filter(Boolean);
  let current = resolvedRoot;
  let lastReal = rootReal;
  for (let i = 0; i < parts.length; i++) {
    current = join(current, parts[i]!);
    const isFinal = i === parts.length - 1;
    let entryStat;
    try {
      entryStat = lstatSync(current);
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'ENOENT') return { exists: false, rootReal };
      throw new UnsafePathError(current, unsafeDirMessage(current));
    }
    if (entryStat.isDirectory()) {
      let currentReal: string;
      try {
        currentReal = realpathSync(current);
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return { exists: false, rootReal };
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      if (!isInsideOrEqual(rootReal, currentReal)) {
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      lastReal = currentReal;
      continue;
    }
    if (entryStat.isSymbolicLink()) {
      if (isFinal && options.allowSymlink === false) {
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      let currentReal: string;
      try {
        currentReal = realpathSync(current);
      } catch {
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      if (!isInsideOrEqual(rootReal, currentReal)) {
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      let targetStat;
      try {
        targetStat = statSync(currentReal);
      } catch {
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      if (!targetStat.isDirectory()) {
        throw new UnsafePathError(current, unsafeDirMessage(current));
      }
      lastReal = currentReal;
      continue;
    }
    throw new UnsafePathError(current, unsafeDirMessage(current));
  }

  return { exists: true, rootReal, realPath: lastReal };
}

/** Validates every existing component along `targetDir` inside `storeRoot`, then creates any missing suffix. */
export function ensureSafeStoreDir(storeRoot: string, targetDir: string): string {
  const checked = assertSafeStoreDir(storeRoot, targetDir);
  if (!checked.exists) {
    mkdirSync(resolve(targetDir), { recursive: true });
  }
  const verified = assertSafeStoreDir(storeRoot, targetDir);
  return verified.realPath ?? resolve(targetDir);
}

/**
 * Checks a leaf file inside `storeRoot` before reading or replacing it.
 * Real regular files inside a verified store directory and symbolic links resolving to a
 * regular file strictly inside `storeRoot` are accepted; outside, dangling, cyclic, or
 * non-file entries are refused with `UnsafePathError`.
 */
export function assertSafeStoreFile(storeRoot: string, filePath: string): 'missing' | 'file' {
  const resolvedFile = resolve(filePath);
  const parent = assertSafeStoreDir(storeRoot, dirname(resolvedFile));
  if (!parent.exists || !parent.rootReal) return 'missing';

  let entryStat;
  try {
    entryStat = lstatSync(resolvedFile);
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return 'missing';
    throw new UnsafePathError(filePath, unsafeFileMessage(filePath));
  }
  if (entryStat.isFile()) return 'file';
  if (entryStat.isSymbolicLink()) {
    let targetReal: string;
    try {
      targetReal = realpathSync(resolvedFile);
    } catch {
      throw new UnsafePathError(filePath, unsafeFileMessage(filePath));
    }
    if (!isStrictlyInside(parent.rootReal, targetReal)) {
      throw new UnsafePathError(filePath, unsafeFileMessage(filePath));
    }
    let targetStat;
    try {
      targetStat = statSync(targetReal);
    } catch {
      throw new UnsafePathError(filePath, unsafeFileMessage(filePath));
    }
    if (!targetStat.isFile()) {
      throw new UnsafePathError(filePath, unsafeFileMessage(filePath));
    }
    return 'file';
  }
  throw new UnsafePathError(filePath, unsafeFileMessage(filePath));
}

/**
 * Writes a new temporary file exclusively inside a verified store directory without
 * following symlinks or truncating pre-existing entries (`O_CREAT | O_EXCL | O_NOFOLLOW`).
 * Unlinks the temporary file if writing fails.
 */
export function writeStoreTempFile(
  storeRoot: string,
  tempPath: string,
  content: string,
  options: { mode?: number; fsync?: boolean } = {},
): void {
  const resolvedTemp = resolve(tempPath);
  assertSafeStoreDir(storeRoot, dirname(resolvedTemp));
  try {
    const existing = lstatSync(resolvedTemp);
    if (!existing.isFile()) {
      throw new UnsafePathError(tempPath, unsafeFileMessage(tempPath));
    }
  } catch (error) {
    if (error instanceof UnsafePathError) throw error;
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') {
      throw new UnsafePathError(tempPath, unsafeFileMessage(tempPath));
    }
  }
  const flags = constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | (constants.O_NOFOLLOW ?? 0);
  let handle: number;
  try {
    handle = openSync(resolvedTemp, flags, options.mode ?? 0o666);
  } catch (error) {
    const code = (error as NodeJS.ErrnoException).code;
    if (code === 'ELOOP' || code === 'EMLINK' || code === 'EISDIR') {
      throw new UnsafePathError(tempPath, unsafeFileMessage(tempPath));
    }
    throw error;
  }
  let wrote = false;
  try {
    writeSync(handle, content);
    if (options.fsync) fsyncSync(handle);
    wrote = true;
  } finally {
    closeSync(handle);
    if (!wrote) {
      try {
        unlinkSync(resolvedTemp);
      } catch {
        // Best-effort cleanup of the newly created temporary file.
      }
    }
  }
}

/**
 * Atomically replaces `targetPath` inside `storeRoot` using an exclusively-created
 * sibling temporary file with a random suffix. Cleans up the temp file on failure.
 */
export function replaceStoreFile(
  storeRoot: string,
  targetPath: string,
  content: string,
  options: { mode?: number; fsync?: boolean } = {},
): void {
  const resolvedTarget = resolve(targetPath);
  ensureSafeStoreDir(storeRoot, dirname(resolvedTarget));
  assertSafeStoreFile(storeRoot, resolvedTarget);
  let temp: string | null = null;
  for (let attempt = 0; attempt < 16; attempt++) {
    const candidate = `${resolvedTarget}.${process.pid}.${randomBytes(8).toString('hex')}.tmp`;
    try {
      writeStoreTempFile(storeRoot, candidate, content, options);
      temp = candidate;
      break;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'EEXIST') continue;
      throw error;
    }
  }
  if (!temp) {
    throw new Error(`Could not create a temporary file for ${targetPath}.`);
  }
  try {
    renameSync(temp, resolvedTarget);
  } catch (error) {
    try {
      unlinkSync(temp);
    } catch {
      // Best-effort cleanup of the newly created temporary file.
    }
    throw error;
  }
}
