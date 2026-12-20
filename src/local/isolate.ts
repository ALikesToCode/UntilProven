import { spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { PodError } from '../core/errors';
import { exportSelection } from './isolated-files';

export interface IsolatedResult {
  commit: string;
  exitCode: number;
  stdout: string;
  stderr: string;
}

function runOffline(source: string, command: string[]) {
  const args = [
    '--unshare-all', '--unshare-user', '--disable-userns', '--die-with-parent', '--new-session',
    '--cap-drop', 'ALL', '--clearenv', '--hostname', 'untilproven', '--json-status-fd', '3',
    '--ro-bind', '/usr/bin', '/usr/bin', '--ro-bind', '/usr/lib', '/usr/lib',
    '--ro-bind-try', '/usr/lib64', '/usr/lib64', '--ro-bind-try', '/usr/share/nodejs', '/usr/share/nodejs',
    '--symlink', 'usr/bin', '/bin', '--ro-bind', '/lib', '/lib', '--ro-bind-try', '/lib64', '/lib64',
    '--proc', '/proc', '--dev', '/dev', '--size', '67108864', '--tmpfs', '/tmp',
    '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp', '--setenv', 'LANG', 'C.UTF-8',
    '--ro-bind', source, '/work', '--chdir', '/work', '--remount-ro', '/',
    '--', ...command,
  ];
  const child = spawnSync('/usr/bin/bwrap', args, {
    cwd: '/', env: {}, stdio: ['ignore', 'pipe', 'pipe', 'pipe'], encoding: 'utf8',
    timeout: 60_000, killSignal: 'SIGKILL', maxBuffer: 1024 * 1024,
  });
  if (child.error || child.status === null) {
    const code = (child.error as NodeJS.ErrnoException | undefined)?.code;
    if (code === 'ETIMEDOUT' || code === 'ENOBUFS') {
      throw new PodError('invalid', 'The isolated command exceeded 60 seconds or 1 MiB of output.');
    }
    throw new PodError('invalid', 'Cannot run the isolated command. Check Bubblewrap at /usr/bin/bwrap and Linux user namespaces.');
  }
  // Only Bubblewrap's status pipe can tell us that exec succeeded. The program owns stderr.
  const status = child.output[3]?.trim().split('\n').at(-1);
  if (!status || JSON.parse(status)?.['exit-code'] !== child.status) {
    throw new PodError('invalid', 'Bubblewrap could not run the command. Check namespace permissions and the executable under /usr/bin.');
  }
  return { exitCode: child.status, stdout: child.stdout, stderr: child.stderr };
}

/** The caller owns assertions and decisions. Only the proposed program runs in the child. */
export function isolate(cwd: string, paths: string[], command: string[], pin?: string): IsolatedResult {
  if (!command[0] || !paths.length) {
    throw new PodError('invalid', 'Use isolate --allow PATH [--allow PATH] [--commit SHA] -- COMMAND [ARGS].');
  }
  if (process.platform !== 'linux') throw new PodError('invalid', 'The isolate command requires Linux and Bubblewrap.');
  const source = mkdtempSync('/tmp/untilproven-input-');
  try {
    const commit = exportSelection(cwd, source, paths, pin);
    return { commit, ...runOffline(source, command) };
  } finally {
    rmSync(source, { recursive: true, force: true });
  }
}
