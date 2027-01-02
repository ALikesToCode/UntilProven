import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { VERSION } from '../src/local/cli';

const root = join(__dirname, '..');
const read = (path: string) => readFileSync(join(root, path), 'utf8');

describe('the npm package', () => {
  const manifest = JSON.parse(read('npm/package.json'));

  it('uses the unscoped untilproven name and repository links', () => {
    expect(manifest.name).toBe('untilproven');
    expect(manifest.homepage).toBe('https://github.com/ALikesToCode/UntilProven#readme');
    expect(manifest.bugs).toBe('https://github.com/ALikesToCode/UntilProven/issues');
    expect(manifest.repository).toEqual({
      type: 'git',
      url: 'git+https://github.com/ALikesToCode/UntilProven.git',
      directory: 'npm',
    });
  });

  it('has the version the command line reports', () => {
    expect(manifest.version).toBe(VERSION);
  });

  it('installs nothing else', () => {
    expect(manifest.dependencies ?? {}).toEqual({});
    expect(manifest.peerDependencies ?? {}).toEqual({});
  });

  it('points its command at the built command line', () => {
    expect(manifest.bin).toEqual({ untilproven: 'dist/local/cli.js' });
  });

  it('ships the renamed open skill and documents its path', () => {
    expect(existsSync(join(root, 'skills/untilproven/SKILL.md'))).toBe(true);
    expect(read('npm/README.md')).toContain('skills/untilproven/SKILL.md');
  });

  it('is the package the docs tell people to run', () => {
    for (const doc of ['README.md', 'docs/local.md', 'npm/README.md']) {
      const named = [...read(doc).matchAll(/(?:npx|npm install -g) (@?[\w./-]+)/g)].map((m) => m[1]);
      expect(named.length, doc).toBeGreaterThan(0);
      expect(new Set(named), doc).toEqual(new Set([manifest.name]));
    }
  });
});

describe('the repository package', () => {
  const rootManifest = JSON.parse(read('package.json'));
  const lock = JSON.parse(read('package-lock.json')) as {
    packages: Record<string, { optional?: boolean; engines?: { node?: string } }>;
  };

  it('declares a Node.js engines range that matches the test runner and ESM dependencies', () => {
    const declared: string = rootManifest.engines?.node ?? '';
    const match = /^>=(\d+)(?:\.(\d+))?(?:\.(\d+))?$/.exec(declared);
    expect(match, `expected a >=X[.Y[.Z]] engines.node range, got ${declared}`).not.toBeNull();
    const major = Number(match![1]);
    const minor = Number(match![2] ?? 0);
    // Node 22.12.0 is the floor for vitest/vite/rolldown and for CJS require() of ESM-only htmlparser2 in @forge/manifest.
    expect(major > 22 || (major === 22 && minor >= 12), `engines.node ${declared} allows Node <22.12.0`).toBe(true);
    expect(lock.packages['']?.engines?.node).toBe(declared);
    for (const [name, pkg] of Object.entries(lock.packages)) {
      if (!name || pkg.optional || !pkg.engines?.node) continue;
      for (const floor of pkg.engines.node.matchAll(/(?:\^|>=)22\.(\d+)(?:\.(\d+))?/g)) {
        const needMinor = Number(floor[1]);
        expect(major > 22 || minor >= needMinor, `${name} requires Node 22.${needMinor}+, root allows ${declared}`).toBe(true);
      }
    }
  });

  it('keeps only overrides that match a package in the lockfile', () => {
    const installed = new Set(
      Object.keys(lock.packages)
        .filter(Boolean)
        .map((path) => path.slice(path.lastIndexOf('node_modules/') + 'node_modules/'.length)),
    );
    const overrides: Record<string, unknown> = rootManifest.overrides ?? {};
    const check = (entries: Record<string, unknown>) => {
      for (const [key, value] of Object.entries(entries)) {
        if (key === '.') continue;
        const name = key.startsWith('@')
          ? key.replace(/^(@[^/]+\/[^@]+)(?:@.*)?$/, '$1')
          : key.replace(/^([^@]+)(?:@.*)?$/, '$1');
        expect(installed.has(name), `override ${name} matches no package in package-lock.json`).toBe(true);
        if (value && typeof value === 'object') check(value as Record<string, unknown>);
      }
    };
    check(overrides);
  });
});
