import { lstatSync, realpathSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { PodError } from '../core/errors';
import { isInsideOrEqual } from './path-guard';

// Worktrees have a .git file. This check must still run when Git or the index is unavailable.
function checkoutRoot(cwd: string): string | undefined {
  for (let dir = realpathSync(cwd); ; dir = dirname(dir)) {
    if (lstatSync(join(dir, '.git'), { throwIfNoEntry: false })) return dir;
    if (dir === dirname(dir)) return;
  }
}

/** Check the path as supplied and where each existing part points, before creating any directories. */
export function reviewerKeyPaths(cwd: string, store?: string) {
  const checkout = checkoutRoot(cwd);
  const roots = [
    ...(store ? [{ dir: store, label: 'the .untilproven store folder' }] : []),
    ...(checkout ? [{ dir: checkout, label: 'the Git checkout' }] : []),
  ].map(({ dir, label }) => ({ dir: resolve(dir), real: lstatSync(dir, { throwIfNoEntry: false }) && realpathSync(dir), label }));

  return (path: string, option: string): string => {
    const resolved = resolve(cwd, path);
    for (let part = resolved; ; part = dirname(part)) {
      const target = lstatSync(part, { throwIfNoEntry: false }) && realpathSync(part);
      for (const root of roots) {
        if (isInsideOrEqual(root.dir, part) || (target && root.real && isInsideOrEqual(root.real, target))) {
          throw new PodError('invalid', `Refusing ${option} inside ${root.label}. Keep reviewer keys outside ${root.label}.`);
        }
      }
      if (part === dirname(part)) break;
    }
    return resolved;
  };
}
