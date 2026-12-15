import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { VERSION } from '../src/local/cli';

const root = join(__dirname, '..');
const read = (path: string) => readFileSync(join(root, path), 'utf8');

describe('the npm package', () => {
  const manifest = JSON.parse(read('npm/package.json'));

  it('has the version the command line reports', () => {
    expect(manifest.version).toBe(VERSION);
  });

  it('installs nothing else', () => {
    expect(manifest.dependencies ?? {}).toEqual({});
    expect(manifest.peerDependencies ?? {}).toEqual({});
  });

  it('points its command at the built command line', () => {
    expect(manifest.bin).toEqual({ 'proof-of-done': 'dist/local/cli.js' });
  });

  it('is the package the docs tell people to run', () => {
    for (const doc of ['README.md', 'docs/local.md', 'npm/README.md']) {
      const named = [...read(doc).matchAll(/(?:npx|npm install -g) (@?[\w./-]+)/g)].map((m) => m[1]);
      expect(named.length, doc).toBeGreaterThan(0);
      expect(new Set(named), doc).toEqual(new Set([manifest.name]));
    }
  });
});
