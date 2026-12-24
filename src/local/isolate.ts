import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { Readable, Writable } from 'node:stream';
import { PodError } from '../core/errors';
import { readSelection, SelectedFile } from './isolated-files';

export interface IsolatedResult {
  commit: string;
  exitCode: number;
  stdout: string;
  stderr: string;
}

/** The program ran and broke the time or output limit. */
export class LimitError extends PodError {}

const FIRST_FILE_FD = 4;

function sandboxArgs(files: SelectedFile[], command: string[]): string[] {
  return [
    '--unshare-all', '--unshare-user', '--disable-userns', '--die-with-parent', '--new-session',
    '--cap-drop', 'ALL', '--clearenv', '--hostname', 'untilproven', '--json-status-fd', '3',
    '--ro-bind', '/usr/bin', '/usr/bin', '--ro-bind', '/usr/lib', '/usr/lib',
    '--ro-bind-try', '/usr/lib64', '/usr/lib64', '--ro-bind-try', '/usr/share/nodejs', '/usr/share/nodejs',
    '--symlink', 'usr/bin', '/bin', '--ro-bind', '/lib', '/lib', '--ro-bind-try', '/lib64', '/lib64',
    '--proc', '/proc', '--dev', '/dev', '--size', '67108864', '--tmpfs', '/tmp',
    '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp', '--setenv', 'LANG', 'C.UTF-8',
    '--dir', '/work',
    ...files.flatMap(({ path, mode }, i) => [
      '--perms', mode.toString(8), '--ro-bind-data', String(FIRST_FILE_FD + i), '/work/' + path,
    ]),
    '--chdir', '/work', '--remount-ro', '/',
    '--', ...command,
  ];
}

async function openSandbox(files: SelectedFile[], command: string[]) {
  try {
    const child = spawn('/usr/bin/bwrap', sandboxArgs(files, command), {
      cwd: '/', env: {}, stdio: ['ignore', 'pipe', 'pipe', 'pipe', ...files.map(() => 'pipe' as const)],
    });
    // A descriptor limit can stop spawn before Node creates any of the pipes.
    await once(child, 'spawn');
    return child;
  } catch {
    throw new PodError('invalid', 'Cannot start Bubblewrap. Check /usr/bin/bwrap and reduce the number of selected files.');
  }
}

/** One offline run of a command against files held in memory. It returns the bytes, because decoding can lose some. */
export async function runOffline(files: SelectedFile[], command: string[]) {
  if (process.platform !== 'linux') throw new PodError('invalid', 'The offline sandbox requires Linux and Bubblewrap.');
  const child = await openSandbox(files, command);
  let failure: PodError | undefined;
  const stop = (error: PodError) => {
    failure ??= error;
    if (child.pid && !child.killed) child.kill('SIGKILL');
  };
  const limit = new LimitError('invalid', 'The isolated command exceeded 60 seconds or 1 MiB of output.');
  const pipeError = () => stop(new PodError('invalid', 'Bubblewrap could not transfer the selected files or results.'));
  const timer = setTimeout(() => stop(limit), 60_000);
  let captured = 0;
  const output = (fd: number) => {
    const chunks: Buffer[] = [];
    const pipe = child.stdio[fd];
    if (!(pipe instanceof Readable)) pipeError();
    else pipe.on('error', pipeError).on('data', (chunk: Buffer) => {
      if (fd !== 3) captured += chunk.length;
      if (captured > 1024 * 1024) stop(limit);
      else chunks.push(chunk);
    });
    return () => Buffer.concat(chunks);
  };
  const stdout = output(1);
  const stderr = output(2);
  const status = output(3);
  try {
    const closed = once(child, 'close');
    files.forEach(({ bytes }, i) => {
      const pipe = child.stdio[FIRST_FILE_FD + i];
      if (pipe instanceof Writable) pipe.on('error', pipeError).end(bytes);
      else pipeError();
    });
    await closed;
  } catch {
    pipeError();
  } finally {
    clearTimeout(timer);
  }
  if (failure) throw failure;
  // Only Bubblewrap's status pipe can tell us that exec succeeded. The program owns stderr.
  const last = status().toString('utf8').trim().split('\n').at(-1);
  if (child.exitCode === null || !last || JSON.parse(last)?.['exit-code'] !== child.exitCode) {
    throw new PodError('invalid', 'Bubblewrap could not run the command. Check namespace permissions and the executable under /usr/bin.');
  }
  return { exitCode: child.exitCode, stdout: stdout(), stderr: stderr() };
}

/** The caller owns assertions and decisions. Only the proposed program runs in the child. */
export async function isolate(cwd: string, paths: string[], command: string[], pin?: string): Promise<IsolatedResult> {
  if (!command[0] || !paths.length) {
    throw new PodError('invalid', 'Use isolate --allow PATH [--allow PATH] [--commit SHA] -- COMMAND [ARGS].');
  }
  const { commit, files } = readSelection(cwd, paths, pin);
  const { exitCode, stdout, stderr } = await runOffline(files, command);
  return { commit, exitCode, stdout: stdout.toString('utf8'), stderr: stderr.toString('utf8') };
}
