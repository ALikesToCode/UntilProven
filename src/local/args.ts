export class UsageError extends Error {}

export interface Args {
  positional: string[];
  flags: Map<string, string[]>;
  rest: string[];
}

const BOOLEAN_FLAGS = new Set(['json', 'all', 'closed', 'in-progress', 'hook', 'help', 'version', 'audit', 'verify-git']);
const VALUE_FLAGS = new Set([
  'allow',
  'commit',
  'dir',
  'as',
  'project',
  'assignee',
  'criterion',
  'needs',
  'replace',
  'retire',
  'reason',
  'gate',
  'independent',
  'require-contract',
  'pipeline-only',
  'pipeline-proves',
  'days',
  'sign-key',
  'trusted-keys',
  'base',
  'kind',
  'url',
  'out',
  'pub',
  'name',
  'key',
  'file',
]);
const SHORT: Record<string, string> = { c: 'criterion', h: 'help', v: 'version' };

export function parse(argv: string[]): Args {
  const positional: string[] = [];
  const flags = new Map<string, string[]>();
  const rest: string[] = [];
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i]!;
    if (arg === '--') {
      rest.push(...argv.slice(i + 1));
      break;
    }
    const long = /^--([a-z][a-z-]*)(?:=(.*))?$/.exec(arg);
    const short = /^-([a-z])$/.exec(arg);
    const name = long?.[1] ?? (short ? SHORT[short[1]!] : undefined);
    if (name && !BOOLEAN_FLAGS.has(name) && !VALUE_FLAGS.has(name)) throw new UsageError(`Unknown option ${arg}.`);
    if (!name) {
      if (/^-[^-]|^--./.test(arg) && !/^-?\d/.test(arg)) throw new UsageError(`Unknown option ${arg}.`);
      positional.push(arg);
      continue;
    }
    let value = long?.[2];
    if (value === undefined && !BOOLEAN_FLAGS.has(name)) {
      value = argv[++i];
      if (value === undefined) throw new UsageError(`--${name} needs a value.`);
    }
    flags.set(name, [...(flags.get(name) ?? []), value ?? 'true']);
  }
  return { positional, flags, rest };
}

export const flag = (args: Args, name: string): string | undefined => args.flags.get(name)?.at(-1);
export const has = (args: Args, name: string): boolean => args.flags.has(name);

export function need(args: Args, index: number, what: string): string {
  const value = args.positional[index];
  if (!value) throw new UsageError(`Give ${what}.`);
  return value;
}

export function onOff(value: string | undefined, name: string): boolean | undefined {
  if (value === undefined) return undefined;
  if (value === 'on') return true;
  if (value === 'off') return false;
  throw new UsageError(`--${name} takes on or off.`);
}
