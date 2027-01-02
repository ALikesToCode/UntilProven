import { createHash } from 'node:crypto';
import { mkdtempSync, readFileSync, rmSync, truncateSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { judge, Outcome } from '../src/local/challenge';
import { EXIT, run } from '../src/local/cli';
import { git } from './helpers/git';
import { sandboxWorks } from './helpers/sandbox';

const printed = (stdout: string | null, exitCode = 0): Outcome => ({ exitCode, stdout, stderr: '' });

describe('what an objection has to prove', () => {
  const command = ['node', 'sum.cjs', '8', '5'];

  it('holds only when the work differs and the separate solution gives the claimed output', () => {
    expect(judge('13\n', command, printed('85\n'), printed('13\n')).confirmed).toBe(true);
    expect(judge('13\n', command, printed('13\n'), undefined).confirmed).toBe(false);
    expect(judge('13\n', command, printed('13\n'), printed('13\n')).confirmed).toBe(false);
    expect(judge('13\n', command, printed('85\n'), printed('85\n')).confirmed).toBe(false);
    expect(judge('13\n', command, printed('85\n'), printed('14\n')).confirmed).toBe(false);
  });

  it('counts a run without a result against the work, and never for the reviewer', () => {
    expect(judge('13', command, null, printed('13')).confirmed).toBe(true);
    expect(judge('13', command, printed('13', 1), printed('13')).confirmed).toBe(true);
    expect(judge('13', command, printed('85'), null).confirmed).toBe(false);
    expect(judge('13', command, printed('85'), printed('13', 1)).confirmed).toBe(false);
    expect(judge('13', command, null, null).confirmed).toBe(false);
  });

  it('ignores blanks at the end of a line or of the output, and nothing else', () => {
    expect(judge('a\nb', command, printed('a \t\r\nb\r\n  \n\n'), undefined).reason).toContain('shows no mistake');
    expect(judge('', command, printed('  \t\r\n\n'), undefined).reason).toContain('shows no mistake');
    for (const other of ['a\n b', 'a b', 'A\nb', 'a\n\nb', 'a\uFEFF\nb', 'a\nb\uFEFF\n', 'a\nb\n\uFEFF\n', 'a\u00a0\nb']) {
      expect(judge('a\nb', command, printed(other), printed('a\nb\n')).confirmed, JSON.stringify(other)).toBe(true);
    }
    expect(judge('', command, printed('\uFEFF'), printed('')).confirmed).toBe(true);
    expect(judge('', command, printed('wrong'), printed('\uFEFF')).confirmed).toBe(false);
  });

  it.each([' ', '\t', '\r', '\n'])('compares a full megabyte of %j before the last character without delay', (blank) => {
    const started = performance.now();
    expect(judge('x', command, printed(`${blank.repeat(1024 * 1024 - 1)}x`), printed('x')).confirmed).toBe(true);
    expect(performance.now() - started).toBeLessThan(2000);
  });

  it('never takes output that is not text for the expected output', () => {
    const other = judge('\ufffd', command, printed(null), printed('\ufffd'));
    expect(other.confirmed).toBe(true);
    expect(other.reason).toContain('The work prints something that is not UTF-8 text.');
    expect(judge('\ufffd', command, printed('85'), printed(null)).confirmed).toBe(false);
  });

  it('quotes and cuts what a program printed, so the reason fits a rejection', () => {
    const long = '\u0001'.repeat(5000);
    const { reason } = judge(long, ['sh', '-c', long], printed(long + 'work'), printed(long));
    expect(reason.length).toBeLessThan(2000);
    expect(reason).not.toMatch(/[\u0000-\u001f]/);
  });
});

describe('untilproven challenge', () => {
  let cwd: string;
  let head: string;

  beforeEach(() => {
    cwd = mkdtempSync(join(tmpdir(), 'untilproven-challenge-'));
    git(cwd, 'init', '--quiet');
    // A task: print the sum of both numbers. The work joins them instead.
    writeFileSync(join(cwd, 'sum.sh'), 'echo "$1$2"\n');
    writeFileSync(join(cwd, 'notes.txt'), 'one\n');
    git(cwd, 'add', '.');
    git(cwd, 'commit', '--quiet', '-m', 'Add the two numbers');
    head = git(cwd, 'rev-parse', 'HEAD');
    writeFileSync(join(cwd, 'own.sh'), 'echo "$(($1 + $2))"\n');
    writeFileSync(join(cwd, 'same-mistake.sh'), 'echo "$1$2"\n');
    writeFileSync(join(cwd, 'broken.sh'), 'exit 3\n');
    writeFileSync(join(cwd, 'expected.txt'), '13\n');
    // The working tree is repaired, the commit isn't. Only the commit counts.
    writeFileSync(join(cwd, 'sum.sh'), 'echo "$(($1 + $2))"\n');
  });

  afterEach(() => rmSync(cwd, { recursive: true, force: true }));

  async function cli(...args: string[]) {
    const out: string[] = [];
    const err: string[] = [];
    const code = await run(args, { cwd, interactive: false, env: { HOME: cwd }, out: (line) => out.push(line), err: (line) => err.push(line) });
    return { code, out: out.join('\n'), err: err.join('\n') };
  }

  const challenge = (solution: string, numbers = ['8', '5'], ...more: string[]) =>
    cli('challenge', '--allow', 'sum.sh', '--expect', 'expected.txt', '--solution', `sum.sh=${solution}`, ...more, '--', 'sh', 'sum.sh', ...numbers);

  it('needs a selection, an expected output, a solution and a command', async () => {
    const [allow, wanted, solution, tail] = [['--allow', 'sum.sh'], ['--expect', 'expected.txt'], ['--solution', 'sum.sh=own.sh'], ['--', 'true']];
    for (const args of [
      [...wanted, ...solution, ...tail], [...allow, ...solution, ...tail], [...allow, ...wanted, ...tail], [...allow, ...wanted, ...solution],
      [...allow, ...wanted, ...wanted, ...solution, ...tail], [...allow, ...wanted, ...solution, '--reason', 'unused', ...tail],
    ]) {
      const result = await cli('challenge', ...args);
      expect(result.code, args.join(' ')).toBe(EXIT.error);
      expect(result.err).toContain('challenge');
      expect(result.out).toBe('');
    }
    for (const option of ['--expect', '--solution']) {
      const result = await cli('isolate', '--allow', 'sum.sh', option, 'x', '--', 'true');
      expect(result.code, option).toBe(EXIT.error);
    }
    expect((await cli('verify', 'POD-1', 'criterion', '--expect', 'x', '--', 'true')).code).toBe(EXIT.error);
  });

  it('refuses a missing file, a stale commit and a solution for a file outside the selection', async () => {
    for (const args of [
      ['--allow', 'sum.sh', '--expect', 'absent', '--solution', 'sum.sh=own.sh'],
      ['--allow', 'sum.sh', '--expect', 'expected.txt', '--solution', 'sum.sh=absent'],
      ['--allow', 'sum.sh', '--expect', 'expected.txt', '--solution', 'sum.sh='],
      ['--allow', 'sum.sh', '--expect', 'expected.txt', '--solution', 'own.sh'],
      ['--allow', 'sum.sh', '--expect', 'expected.txt', '--solution', 'notes.txt=own.sh'],
      ['--allow', 'sum.sh', '--commit', '0'.repeat(40), '--expect', 'expected.txt', '--solution', 'sum.sh=own.sh'],
    ]) {
      const result = await cli('challenge', ...args, '--', 'sh', 'sum.sh', '8', '5');
      expect(result.code, args.join(' ')).toBe(EXIT.error);
      expect(result.out).toBe('');
    }
  });

  it('refuses an expected output that is not text', async () => {
    writeFileSync(join(cwd, 'expected.txt'), Buffer.from([0xff]));
    const result = await challenge('own.sh');
    expect(result.code).toBe(EXIT.error);
    expect(result.err).toContain('expected.txt is not UTF-8 text');
    expect(result.out).toBe('');
  });

  it('refuses two solutions for one file, so the digest names the one that ran', async () => {
    const result = await challenge('own.sh', ['8', '5'], '--solution', 'sum.sh=same-mistake.sh');
    expect(result.code).toBe(EXIT.error);
    expect(result.err).toContain('only one --solution for sum.sh');
    expect(result.out).toBe('');
  });

  it('enforces the 32 MiB source limit on the separate solution too', async () => {
    const mib = 1024 * 1024;
    const huge = join(cwd, 'huge.sh');
    writeFileSync(huge, '');
    truncateSync(huge, 32 * mib + 1);
    const overSingle = await challenge('huge.sh');
    expect(overSingle.code).toBe(EXIT.error);
    expect(overSingle.err).toContain('32 MiB');
    expect(overSingle.out).toBe('');

    const pad = join(cwd, 'pad.bin');
    writeFileSync(pad, Buffer.alloc(17 * mib));
    git(cwd, 'add', 'pad.bin');
    git(cwd, 'commit', '--quiet', '-m', 'Add a 17 MiB file');
    const medium = join(cwd, 'medium.sh');
    writeFileSync(medium, '');
    truncateSync(medium, 16 * mib);
    const overTotal = await cli(
      'challenge', '--allow', 'sum.sh', '--allow', 'pad.bin', '--expect', 'expected.txt',
      '--solution', 'sum.sh=medium.sh', '--', 'sh', 'sum.sh', '8', '5',
    );
    expect(overTotal.code).toBe(EXIT.error);
    expect(overTotal.err).toContain('32 MiB');
    expect(overTotal.out).toBe('');

    if (sandboxWorks()) {
      const withinLimit = await cli(
        'challenge', '--allow', 'sum.sh', '--allow', 'pad.bin', '--expect', 'expected.txt',
        '--solution', 'pad.bin=medium.sh', '--solution', 'sum.sh=own.sh', '--', 'sh', 'sum.sh', '8', '5',
      );
      expect(withinLimit.code, withinLimit.err || withinLimit.out).toBe(EXIT.ok);
      expect(JSON.parse(withinLimit.out)).toMatchObject({ confirmed: true, solution: { stdout: '13\n' } });
    }
  });

  it('validates --solution pairs when a committed path contains =', async () => {
    writeFileSync(join(cwd, 'a=b.sh'), 'echo "$1$2"\n');
    git(cwd, 'add', 'a=b.sh');
    git(cwd, 'commit', '--quiet', '-m', 'Add a path with an equals sign');
    const missingFile = await cli(
      'challenge', '--allow', 'a=b.sh', '--expect', 'expected.txt', '--solution', 'a=b.sh=', '--', 'sh', 'a=b.sh', '8', '5',
    );
    expect(missingFile.code).toBe(EXIT.error);
    expect(missingFile.err).toContain('Use --solution PATH=FILE.');
    const duplicate = await cli(
      'challenge', '--allow', 'a=b.sh', '--expect', 'expected.txt',
      '--solution', 'a=b.sh=own.sh', '--solution', 'a=b.sh=same-mistake.sh', '--', 'sh', 'a=b.sh', '8', '5',
    );
    expect(duplicate.code).toBe(EXIT.error);
    expect(duplicate.err).toContain('only one --solution for a=b.sh');
  });

  it('says on another system that the sandbox needs Linux', async () => {
    const here = Object.getOwnPropertyDescriptor(process, 'platform')!;
    Object.defineProperty(process, 'platform', { ...here, value: 'darwin' });
    try {
      for (const result of [await challenge('own.sh'), await cli('isolate', '--allow', 'sum.sh', '--', 'true')]) {
        expect(result.code).toBe(EXIT.error);
        expect(result.err).toContain('requires Linux');
      }
    } finally {
      Object.defineProperty(process, 'platform', here);
    }
  });

  it.runIf(sandboxWorks())('confirms a mistake of the committed work and names everything a rejection needs', async () => {
    const result = await challenge('own.sh', ['8', '5'], '--commit', head);
    expect(result.code, result.err || result.out).toBe(EXIT.ok);
    const { reason, ...rest } = JSON.parse(result.out);
    expect(rest).toEqual({
      commit: head, confirmed: true, expected: '13\n',
      work: { exitCode: 0, stdout: '85\n', stderr: '' }, solution: { exitCode: 0, stdout: '13\n', stderr: '' },
    });
    for (const part of ['sh sum.sh 8 5', '"13"', '"85"', head.slice(0, 12), 'sha256']) expect(reason).toContain(part);
  });

  it.runIf(sandboxWorks())('drops the objection when the work is right or the solution does not back it', async () => {
    writeFileSync(join(cwd, 'expected.txt'), '85\n');
    const right = await challenge('own.sh');
    expect(right.code).toBe(EXIT.notProven);
    expect(JSON.parse(right.out)).toMatchObject({ confirmed: false, work: { stdout: '85\n' } });
    expect(JSON.parse(right.out)).not.toHaveProperty('solution');
    writeFileSync(join(cwd, 'expected.txt'), '13\n');
    for (const solution of ['same-mistake.sh', 'broken.sh']) {
      const result = await challenge(solution);
      expect(result.code, solution).toBe(EXIT.notProven);
      expect(JSON.parse(result.out).reason).toContain("doesn't confirm");
    }
  });

  it.runIf(sandboxWorks())('tells other bytes from the text they would be decoded to', async () => {
    writeFileSync(join(cwd, 'expected.txt'), '\ufffd');
    writeFileSync(join(cwd, 'sum.sh'), "printf '\\200'\n");
    git(cwd, 'commit', '--quiet', '-am', 'Print a byte that is not text');
    writeFileSync(join(cwd, 'own.sh'), "printf '\\357\\277\\275'\n");
    const wrong = await challenge('own.sh');
    expect(wrong.code, wrong.err || wrong.out).toBe(EXIT.ok);
    expect(JSON.parse(wrong.out)).toMatchObject({ confirmed: true, work: { exitCode: 0, stdout: null }, solution: { stdout: '\ufffd' } });
    writeFileSync(join(cwd, 'expected.txt'), '13\n');
    writeFileSync(join(cwd, 'own.sh'), "printf '\\377'\n");
    const unproven = await challenge('own.sh');
    expect(unproven.code).toBe(EXIT.notProven);
    expect(JSON.parse(unproven.out)).toMatchObject({ confirmed: false, solution: { exitCode: 0, stdout: null } });
  });

  it.runIf(sandboxWorks())('replaces a committed path containing = without breaking the plain form', async () => {
    writeFileSync(join(cwd, 'a=b.sh'), 'echo "$1$2"\n');
    writeFileSync(join(cwd, 'a'), 'echo wrong\n');
    git(cwd, 'add', 'a=b.sh', 'a');
    git(cwd, 'commit', '--quiet', '-m', 'Add paths with and without =');
    writeFileSync(join(cwd, 'own=1.sh'), 'echo "$(($1 + $2))"\n');

    const withEquals = await cli(
      'challenge', '--allow', 'a=b.sh', '--allow', 'a', '--expect', 'expected.txt',
      '--solution', 'a=b.sh=own=1.sh', '--', 'sh', 'a=b.sh', '8', '5',
    );
    expect(withEquals.code, withEquals.err || withEquals.out).toBe(EXIT.ok);
    expect(JSON.parse(withEquals.out)).toMatchObject({ confirmed: true, solution: { stdout: '13\n' } });

    const inlineFlag = await cli(
      'challenge', '--allow', 'a=b.sh', '--expect', 'expected.txt',
      '--solution=a=b.sh=own=1.sh', '--', 'sh', 'a=b.sh', '8', '5',
    );
    expect(inlineFlag.code, inlineFlag.err || inlineFlag.out).toBe(EXIT.ok);
    expect(JSON.parse(inlineFlag.out)).toMatchObject({ confirmed: true, solution: { stdout: '13\n' } });

    const plainTarget = await cli(
      'challenge', '--allow', 'a=b.sh', '--allow', 'a', '--expect', 'expected.txt',
      '--solution', 'a=own=1.sh', '--', 'sh', 'a', '8', '5',
    );
    expect(plainTarget.code, plainTarget.err || plainTarget.out).toBe(EXIT.ok);
    expect(JSON.parse(plainTarget.out)).toMatchObject({ confirmed: true, solution: { stdout: '13\n' } });
  });

  it.runIf(sandboxWorks())('uses the separate solution file mode so a missing executable bit shows up', async () => {
    writeFileSync(join(cwd, 'run.sh'), '#!/bin/sh\necho 13\n', { mode: 0o644 });
    writeFileSync(join(cwd, 'wrong-exec.sh'), '#!/bin/sh\necho 85\n', { mode: 0o755 });
    git(cwd, 'add', 'run.sh', 'wrong-exec.sh');
    git(cwd, 'commit', '--quiet', '-m', 'Add executable and non-executable scripts');
    writeFileSync(join(cwd, 'exec-own.sh'), '#!/bin/sh\necho 13\n', { mode: 0o755 });
    writeFileSync(join(cwd, 'plain-own.sh'), '#!/bin/sh\necho 13\n', { mode: 0o644 });

    const missingBit = await cli(
      'challenge', '--allow', 'run.sh', '--expect', 'expected.txt',
      '--solution', 'run.sh=exec-own.sh', '--', 'sh', '-c', './run.sh',
    );
    expect(missingBit.code, missingBit.err || missingBit.out).toBe(EXIT.ok);
    expect(JSON.parse(missingBit.out)).toMatchObject({
      confirmed: true,
      work: { exitCode: 126 },
      solution: { exitCode: 0, stdout: '13\n' },
    });

    const solutionMissingBit = await cli(
      'challenge', '--allow', 'wrong-exec.sh', '--expect', 'expected.txt',
      '--solution', 'wrong-exec.sh=plain-own.sh', '--', 'sh', '-c', './wrong-exec.sh',
    );
    expect(solutionMissingBit.code).toBe(EXIT.notProven);
    expect(JSON.parse(solutionMissingBit.out)).toMatchObject({
      confirmed: false,
      work: { exitCode: 0, stdout: '85\n' },
      solution: { exitCode: 126 },
    });
  });

  it.runIf(sandboxWorks())('takes work that floods its output as a wrong result', async () => {
    writeFileSync(join(cwd, 'sum.sh'), 'head -c 1048577 /dev/zero\n');
    git(cwd, 'commit', '--quiet', '-am', 'Print too much');
    const result = await challenge('own.sh');
    expect(result.code, result.err || result.out).toBe(EXIT.ok);
    expect(JSON.parse(result.out)).toMatchObject({ confirmed: true, work: null, solution: { stdout: '13\n' } });
  });

  it.runIf(sandboxWorks())('documents a checksum example that preserves a non-zero exit code', async () => {
    const doc = readFileSync(join(__dirname, '..', 'docs', 'local.md'), 'utf8');
    const match = /print a checksum with `sh -c '([^']+)'`/.exec(doc);
    expect(match, 'checksum example in docs/local.md').not.toBeNull();
    const snippet = match![1]!.replace('node app.cjs', 'sh sum.sh');

    const payload = Buffer.from([0x80, 0xff]);
    const digest = `${createHash('sha256').update(payload).digest('hex')}  -\n`;
    writeFileSync(join(cwd, 'expected.txt'), digest);
    writeFileSync(join(cwd, 'sum.sh'), "printf '\\200\\377'\nexit 7\n");
    git(cwd, 'commit', '--quiet', '-am', 'Print bytes then fail');
    writeFileSync(join(cwd, 'own.sh'), "printf '\\200\\377'\n");

    const failedAfterBytes = await cli(
      'challenge', '--allow', 'sum.sh', '--expect', 'expected.txt',
      '--solution', 'sum.sh=own.sh', '--', 'sh', '-c', snippet,
    );
    expect(failedAfterBytes.code, failedAfterBytes.err || failedAfterBytes.out).toBe(EXIT.ok);
    expect(JSON.parse(failedAfterBytes.out)).toMatchObject({
      confirmed: true,
      work: { exitCode: 7 },
      solution: { exitCode: 0, stdout: digest },
    });

    const emptyDigest = `${createHash('sha256').update(Buffer.alloc(0)).digest('hex')}  -\n`;
    writeFileSync(join(cwd, 'expected.txt'), emptyDigest);
    writeFileSync(join(cwd, 'sum.sh'), 'exit 3\n');
    git(cwd, 'commit', '--quiet', '-am', 'Fail with empty output');
    writeFileSync(join(cwd, 'own.sh'), ':\n');

    const failedEmpty = await cli(
      'challenge', '--allow', 'sum.sh', '--expect', 'expected.txt',
      '--solution', 'sum.sh=own.sh', '--', 'sh', '-c', snippet,
    );
    expect(failedEmpty.code, failedEmpty.err || failedEmpty.out).toBe(EXIT.ok);
    expect(JSON.parse(failedEmpty.out)).toMatchObject({
      confirmed: true,
      work: { exitCode: 3 },
      solution: { exitCode: 0, stdout: emptyDigest },
    });
  });

  it.runIf(process.platform === 'linux' && !sandboxWorks())('says so when the sandbox cannot start', async () => {
    const result = await challenge('own.sh');
    expect(result.code).toBe(EXIT.error);
    expect(result.err).toMatch(/Bubblewrap|namespace/i);
    expect(result.out).toBe('');
  });
});
