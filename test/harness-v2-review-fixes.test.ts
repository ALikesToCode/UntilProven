import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  applyPatchToCleanCheckout,
  captureWorkspacePatch,
  initBaseRepo,
} from '../benchmark/harness/patch-store';

const tempDirs: string[] = [];

function makeTempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
}

afterEach(() => {
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop()!;
    rmSync(dir, { recursive: true, force: true });
  }
});

describe('UntilProven v2 review fixes', () => {
  it('captures and materializes non-ASCII and whitespace filenames using NUL-delimited git output', async () => {
    const wsDir = makeTempDir('up-fix-utf8-ws-');
    const storeDir = makeTempDir('up-fix-utf8-store-');
    const destDir = makeTempDir('up-fix-utf8-dest-');

    writeFileSync(join(wsDir, 'base.py'), 'x = 1\n', 'utf8');
    const baseSha = await initBaseRepo(wsDir);

    writeFileSync(join(wsDir, 'café.py'), 'VALUE = "crème"\n', 'utf8');
    writeFileSync(join(wsDir, ' spaced .txt'), 'hello\n', 'utf8');

    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    expect(stored.manifest.file_list.map((f) => f.path)).toEqual([' spaced .txt', 'café.py']);
    expect(stored.manifest.file_list.every((f) => f.status === 'added' && f.sha256 !== null)).toBe(true);

    const materialized = await applyPatchToCleanCheckout(
      wsDir,
      destDir,
      baseSha,
      storeDir,
      stored.manifest.patch_sha256,
    );
    expect(materialized.appliedCleanly).toBe(true);
    expect(existsSync(join(destDir, 'café.py'))).toBe(true);
    expect(readFileSync(join(destDir, 'café.py'), 'utf8')).toBe('VALUE = "crème"\n');
    expect(existsSync(join(destDir, ' spaced .txt'))).toBe(true);
    expect(readFileSync(join(destDir, ' spaced .txt'), 'utf8')).toBe('hello\n');
  });
});
