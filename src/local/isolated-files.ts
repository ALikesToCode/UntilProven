import { spawnSync } from 'node:child_process';
import { PodError } from '../core/errors';

const MAX_FILES = 4096;
export const MAX_BYTES = 32 * 1024 * 1024;
const MAX_LIST = 2 * 1024 * 1024;
const SENSITIVE_NAME = /^(?:node_modules|credentials(?:\..*)?|id_(?:rsa|dsa|ecdsa|ed25519)|.*\.(?:key|pem|p12|pfx|jks))$/i;

interface FileEntry {
  path: string;
  oid: string;
  size: number;
  mode: number;
}

export interface SelectedFile {
  path: string;
  mode: number;
  bytes: Buffer;
}

/** Read committed objects without Git filters, replacement refs, network fetches or caller-supplied Git settings. */
function git(cwd: string, args: string[], input?: string): Buffer {
  const result = spawnSync('/usr/bin/git', ['--no-replace-objects', '--literal-pathspecs', ...args], {
    cwd, input, timeout: 15_000, killSignal: 'SIGKILL',
    maxBuffer: input ? MAX_BYTES + MAX_LIST : MAX_LIST,
    env: {
      PATH: '/usr/bin:/bin', LC_ALL: 'C', GIT_OPTIONAL_LOCKS: '0', GIT_NO_LAZY_FETCH: '1', GIT_ALLOW_PROTOCOL: '',
      GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: '/dev/null', GIT_TERMINAL_PROMPT: '0',
    },
  });
  if (result.error || result.status !== 0) {
    throw new PodError('invalid', 'Cannot read the selected Git snapshot. Check /usr/bin/git, the local objects and the selection size.');
  }
  return result.stdout;
}

function checkPath(path: string): void {
  if (/[\\\u0000-\u001f\u007f\ufffd]/u.test(path) ||
    path.split('/').some(part => !part || part.startsWith('.') || SENSITIVE_NAME.test(part))) {
    throw new PodError('invalid', 'Choose repository-relative source paths without hidden files, credentials or directory traversal.');
  }
}

function selectedFiles(cwd: string, commit: string, paths: string[]): FileEntry[] {
  const allowed = [...new Set(paths.map(path => path.replace(/\/$/, '')))];
  for (const path of allowed) checkPath(path);
  const tree = git(cwd, ['ls-tree', '-rzl', '--full-tree', commit, '--', ...allowed]);
  const entries: FileEntry[] = [];
  let total = 0;
  for (const row of tree.toString('utf8').split('\0')) {
    if (!row) continue;
    const match = /^(100644|100755) blob ([a-f0-9]{40}|[a-f0-9]{64}) +(\d+)\t(.+)$/u.exec(row);
    if (!match) throw new PodError('invalid', 'Select regular Git files only. Links and submodules cannot run in isolate.');
    const path = match[4]!;
    checkPath(path);
    if (!allowed.some(value => path === value || path.startsWith(value + '/'))) {
      throw new PodError('invalid', 'Git returned a path outside the selection.');
    }
    const size = Number(match[3]);
    total += size;
    if (entries.length >= MAX_FILES || total > MAX_BYTES) {
      throw new PodError('invalid', 'Select at most 4096 files and 32 MiB of committed source.');
    }
    entries.push({ path, oid: match[2]!, size, mode: match[1] === '100755' ? 0o500 : 0o400 });
  }
  for (const path of allowed) {
    if (!entries.some(entry => entry.path === path || entry.path.startsWith(path + '/'))) {
      throw new PodError('invalid', 'Each --allow path must name a file or directory committed at HEAD.');
    }
  }
  return entries;
}

/** Keep plain blobs in memory so no writable source copy sits between Git and the sandbox. */
export function readSelection(cwd: string, paths: string[], pin?: string): { commit: string; files: SelectedFile[] } {
  if (!paths.length) throw new PodError('invalid', 'Use isolate --allow PATH to choose files for the command.');
  const commit = git(cwd, ['rev-parse', '--verify', 'HEAD^{commit}']).toString('ascii').trim();
  if (!/^(?:[a-f0-9]{40}|[a-f0-9]{64})$/.test(commit) || (pin !== undefined && commit !== pin.toLowerCase())) {
    throw new PodError('invalid', 'The full --commit id must match the current Git HEAD.');
  }
  const entries = selectedFiles(cwd, commit, paths);
  const batch = git(cwd, ['cat-file', '--batch'], entries.map(entry => entry.oid + '\n').join(''));
  const files: SelectedFile[] = [];
  let offset = 0;
  for (const entry of entries) {
    const header = Buffer.from(`${entry.oid} blob ${entry.size}\n`);
    const start = offset + header.length;
    const end = start + entry.size;
    if (!batch.subarray(offset, start).equals(header) || batch[end] !== 10) {
      throw new PodError('invalid', 'Git returned incomplete or mismatched files. The command did not run.');
    }
    files.push({ path: entry.path, mode: entry.mode, bytes: batch.subarray(start, end) });
    offset = end + 1;
  }
  return { commit, files };
}
