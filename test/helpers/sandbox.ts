import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';

/** Whether this machine can start Bubblewrap with its own namespaces. Some CI runners cannot. */
export function sandboxWorks(): boolean {
  return process.platform === 'linux' && existsSync('/usr/bin/bwrap') &&
    spawnSync('/usr/bin/bwrap', ['--unshare-all', '--unshare-user', '--disable-userns', '--new-session',
      '--ro-bind', '/usr', '/usr', '--ro-bind', '/lib', '/lib', '--ro-bind-try', '/lib64', '/lib64', '--', '/usr/bin/true']).status === 0;
}
