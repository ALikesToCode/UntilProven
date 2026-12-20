import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { EXIT, run } from '../src/local/cli';
import { parseTestCounts } from '../src/local/test-counts';
import { git } from './helpers/git';

describe('offline checks of selected committed files', () => {
  let cwd: string;
  let head: string;

  beforeEach(() => {
    cwd = mkdtempSync(join(tmpdir(), 'untilproven-fixture-'));
    git(cwd, 'init', '--quiet');
    mkdirSync(join(cwd, 'src'));
    writeFileSync(join(cwd, 'src', 'hello.txt'), 'original');
    writeFileSync(join(cwd, 'src', 'hello world.txt'), 'more');
    writeFileSync(join(cwd, 'src-other.txt'), 'private');
    mkdirSync(join(cwd, '.untilproven'));
    writeFileSync(join(cwd, '.untilproven', 'state.json'), 'private');
    mkdirSync(join(cwd, 'mixed'));
    writeFileSync(join(cwd, 'mixed', '.env'), 'private');
    writeFileSync(join(cwd, 'mixed', 'review.key'), 'private');
    symlinkSync('../src-other.txt', join(cwd, 'alias'));
    git(cwd, 'add', '.');
    git(cwd, 'commit', '--quiet', '-m', 'Prepare the test input');
    head = git(cwd, 'rev-parse', 'HEAD');
    writeFileSync(join(cwd, 'src', 'hello.txt'), 'local change');
    writeFileSync(join(cwd, 'src', 'extra.txt'), 'untracked');
  });

  afterEach(() => rmSync(cwd, { recursive: true, force: true }));

  async function cli(args: string[], from = cwd) {
    const out: string[] = [];
    const err: string[] = [];
    const code = await run(args, {
      cwd: from, interactive: false,
      env: { SYNTHETIC_TEST_VALUE: 'private', HOME: cwd, UNTILPROVEN_USER: 'reviewer' },
      out: line => out.push(line), err: line => err.push(line),
    });
    return { code, out: out.join('\n'), err: err.join('\n') };
  }

  it('requires explicit inputs and a command, and never ignores isolation options on verify', async () => {
    for (const args of [
      ['isolate', '--', 'true'],
      ['isolate', '--allow', 'src'],
      ['isolate', '--allow', 'src', '--commit', head, '--commit', head, '--', 'true'],
      ['verify', 'POD-1', 'criterion', '--allow', 'src', '--', 'true'],
      ['isolate', '--allow', 'src', '--key', 'unused', '--', 'true'],
    ]) {
      const result = await cli(args);
      expect(result.code).toBe(EXIT.error);
      expect(result.err).toContain('isolate');
      expect(result.out).toBe('');
    }
  });

  it('rejects whole trees, hidden files, keys, links, untracked files and stale pins', async () => {
    const paths = ['.', '..', '../src', '/usr', 'src/../src', 'src//hello.txt', '.git', '.untilproven', 'mixed',
      'mixed/review.key', 'alias', 'src/extra.txt', 'src/hello*', 'absent'];
    for (const path of paths) {
      const result = await cli(['isolate', '--allow', path, '--', 'true']);
      expect(result.code, path).toBe(EXIT.error);
      expect(result.out, path).toBe('');
    }
    for (const pin of ['HEAD', head.slice(0, 9), '0'.repeat(40)]) {
      const result = await cli(['isolate', '--commit', pin, '--allow', 'src', '--', 'true']);
      expect(result.code).toBe(EXIT.error);
    }
  });

  function supported() {
    return process.platform === 'linux' && existsSync('/usr/bin/bwrap') &&
      spawnSync('/usr/bin/bwrap', ['--unshare-all', '--unshare-user', '--disable-userns', '--new-session',
        '--ro-bind', '/usr', '/usr', '--ro-bind', '/lib', '/lib', '--ro-bind-try', '/lib64', '/lib64', '--', '/usr/bin/true']).status === 0;
  }

  it.runIf(process.platform === 'linux')('reports an exhausted descriptor limit without running the command or printing its arguments', () => {
    for (let i = 0; i < 80; i++) writeFileSync(join(cwd, 'src', String(i)), 'abc');
    git(cwd, 'add', 'src');
    git(cwd, 'commit', '--quiet', '-m', 'Select more files than a small descriptor limit permits');
    const loader = createRequire(import.meta.url).resolve('tsx');
    const result = spawnSync('/bin/sh', [
      '-c', 'ulimit -n 64 && exec "$@"', 'check', process.execPath, '--import', loader,
      join(process.cwd(), 'src/local/cli.ts'), 'isolate', '--allow', 'src', '--', 'echo', 'synthetic-argument',
    ], {
      cwd, encoding: 'utf8', timeout: 10_000,
      // Cold tsx cache writes can exhaust the limit before the CLI starts.
      env: { ...process.env, TSX_DISABLE_CACHE: '1' },
    });
    expect(result.status, result.stderr).toBe(EXIT.error);
    expect(result.stdout).toBe('');
    expect(result.stderr).toContain('Cannot start Bubblewrap');
    expect(result.stderr).not.toMatch(/synthetic-argument|Unhandled|TypeError/);
  });

  it('passes committed bytes into the sandbox without binding a host source directory', async () => {
    mkdirSync(join(cwd, 'bundle'));
    writeFileSync(join(cwd, 'bundle', 'bytes'), Buffer.alloc(512 * 1024, 0xff));
    writeFileSync(join(cwd, 'bundle', 'empty'), '');
    writeFileSync(join(cwd, 'bundle', 'check'), `#!/bin/sh
set -eu
test "$(wc -c < bundle/bytes)" -eq 524288
test ! -s bundle/empty
if grep -q ' /work ' /proc/self/mountinfo; then exit 3; fi
if (echo changed > bundle/new) 2>/dev/null; then exit 4; fi
if (echo changed > bundle/bytes) 2>/dev/null; then exit 5; fi
od -An -t u1 -N 2 bundle/bytes
`, { mode: 0o755 });
    git(cwd, 'add', 'bundle');
    git(cwd, 'commit', '--quiet', '-m', 'Include an executable and binary input');
    const result = await cli(['isolate', '--allow', 'bundle', '--', './bundle/check']);
    if (!supported()) {
      expect(result.code).toBe(EXIT.error);
      expect(result.out).toBe('');
      return;
    }
    expect(result.code, result.err || result.out).toBe(EXIT.ok);
    expect(JSON.parse(result.out).stdout.trim().split(/\s+/)).toEqual(['255', '255']);
  });

  it('executes only a read-only Git snapshot, or refuses to run when namespaces are unavailable', async () => {
    const script = `
      set -eu
      test "$PWD" = /work
      test "$HOME" = /tmp
      test -z "\${SYNTHETIC_TEST_VALUE:-}\${UNTILPROVEN_USER:-}\${GIT_DIR:-}"
      test "$(cat src/hello.txt)" = original
      test "$(cat 'src/hello world.txt')" = more
      test ! -e src/extra.txt
      test ! -e src-other.txt
      test ! -e .git
      test ! -e .untilproven
      test ! -e "$1"
      test ! -e /home
      test ! -e /run
      test ! -e /etc
      test ! -e /sys
      test "$(wc -l < /proc/net/dev)" -eq 3
      if (echo changed > src/hello.txt) 2>/dev/null; then exit 7; fi
      echo temp > /tmp/scratch
      printf 'checked\\n# pass 100\\n# fail 0\\n'
    `;
    const flags = ['isolate', '--allow', 'src', '--commit', head, '--'];
    const result = await cli([...flags, 'sh', '-c', script, 'check', join(cwd, 'src-other.txt')], join(cwd, 'src'));
    if (!supported()) {
      expect(result.code).toBe(EXIT.error);
      expect(result.err).toMatch(/Linux|Bubblewrap|namespace/i);
      expect(result.out).toBe('');
      return;
    }
    expect(result.code, result.err || result.out).toBe(EXIT.ok);
    expect(result.out.split('\n')).toHaveLength(1);
    expect(JSON.parse(result.out)).toEqual({ commit: head, exitCode: 0, stdout: 'checked\n# pass 100\n# fail 0\n', stderr: '' });
    expect(parseTestCounts(result.out)).toBeNull();
    expect(readFileSync(join(cwd, 'src', 'hello.txt'), 'utf8')).toBe('local change');
    const limited = await cli([
      'isolate', '--allow', 'src/hello.txt', '--allow', 'src-other.txt', '--', 'sh', '-c',
      'test ! -e "src/hello world.txt" && test -e src-other.txt && cat src/hello.txt',
    ]);
    expect(limited.code).toBe(EXIT.ok);
    expect(JSON.parse(limited.out).stdout).toBe('original');
    const failed = await cli([...flags, 'sh', '-c', 'test ! -e /tmp/scratch || exit 8; echo bad >&2; exit 12']);
    expect(failed.code).toBe(EXIT.notProven);
    expect(JSON.parse(failed.out)).toMatchObject({ exitCode: 12, stdout: '', stderr: 'bad\n' });
    const misleading = await cli([...flags, 'sh', '-c', 'echo "bwrap: synthetic" >&2; exit 1']);
    expect(misleading.code).toBe(EXIT.notProven);
    expect(JSON.parse(misleading.out)).toMatchObject({ exitCode: 1, stderr: 'bwrap: synthetic\n' });
    const missing = await cli([...flags, 'no-such-check-command']);
    expect(missing.code).toBe(EXIT.error);
    expect(missing.out).toBe('');
    const excessive = await cli([...flags, 'head', '-c', '1048577', '/dev/zero']);
    expect(excessive.code).toBe(EXIT.error);
    expect(excessive.err).toContain('1 MiB');
    expect(excessive.out).toBe('');
    const mixed = await cli([...flags, 'sh', '-c', 'head -c 600000 /dev/zero; head -c 600000 /dev/zero >&2']);
    expect(mixed.code).toBe(EXIT.error);
    expect(mixed.err).toContain('1 MiB');
    expect(mixed.out).toBe('');
  });
});
