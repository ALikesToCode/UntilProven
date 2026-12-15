// Puts what the npm package needs next to npm/package.json, after `tsc` has written
// npm/dist. The package has no dependencies: the command line uses only Node built-ins.
import { chmodSync, cpSync, readFileSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const pkg = join(root, 'npm');

rmSync(join(pkg, 'skills'), { recursive: true, force: true });
cpSync(join(root, 'skills'), join(pkg, 'skills'), { recursive: true });
cpSync(join(root, 'LICENSE'), join(pkg, 'LICENSE'));

const cliPath = join(pkg, 'dist', 'local', 'cli.js');
const manifest = JSON.parse(readFileSync(join(pkg, 'package.json'), 'utf8'));
const cli = readFileSync(cliPath, 'utf8');
const version = /exports\.VERSION = '([^']+)'/.exec(cli)?.[1];
if (version !== manifest.version) {
  console.error(`npm/package.json says ${manifest.version}, the command line says ${version}. Make them the same.`);
  process.exit(1);
}
if (!cli.startsWith('#!/usr/bin/env node')) {
  console.error('npm/dist/local/cli.js lost its #! line.');
  process.exit(1);
}
chmodSync(cliPath, 0o755);
console.log(`Staged ${manifest.name}@${manifest.version} in npm/. Next: cd npm && npm pack, or npm publish.`);
