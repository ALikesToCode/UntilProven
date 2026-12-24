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
  'expect',
  'solution',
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

function checkGateOptions({ positional, flags, rest }: Args): void {
  const [command, , status] = positional;
  if (command !== 'gate' && command !== 'audit' && command !== 'move') return;
  if (rest.length) throw new UsageError(`${command} does not take arguments after --. Put options before it.`);
  if (command === 'move' && positional.length > 3) throw new UsageError('Use move KEY STATUS for one task at a time.');
  const allowed = new Set(['dir', 'as', 'json', 'help', 'version']);
  if (command !== 'move' || status === 'done') {
    allowed.add('verify-git');
    allowed.add('trusted-keys');
    if (command !== 'audit') allowed.add('audit');
  }
  if (command === 'gate') for (const name of ['closed', 'all', 'in-progress', 'hook']) allowed.add(name);
  if (command === 'audit') allowed.add('base');
  for (const [name, values] of flags) {
    if (!allowed.has(name)) throw new UsageError(`Cannot use --${name} with ${command}${command === 'move' ? ' ' + status : ''}.`);
    if (values.length > 1) throw new UsageError(`Give --${name} only once.`);
  }
}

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
    if (BOOLEAN_FLAGS.has(name) && value !== undefined && value !== 'true') {
      throw new UsageError(`Use --${name} to enable it or omit the option to disable it.`);
    }
    if (value === undefined && !BOOLEAN_FLAGS.has(name)) {
      value = argv[++i];
      if (value === undefined || value === '--' || /^--[a-z][a-z-]*(?:=|$)/.test(value)) {
        throw new UsageError(`--${name} needs a value. Use --${name}=VALUE if the value starts with --.`);
      }
    }
    flags.set(name, [...(flags.get(name) ?? []), value ?? 'true']);
  }
  const args = { positional, flags, rest };
  checkGateOptions(args);
  return args;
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
