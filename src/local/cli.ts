#!/usr/bin/env node
import { readFileSync } from 'node:fs';
import { userInfo } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { PodError, errorLine } from '../core/errors';
import { latestVerdict } from '../core/proof';
import { REQUIRED_KINDS } from '../core/types';
import { Caller } from '../services/contracts';
import { ContractView, CriterionView } from '../services/view';
import { HOME, LEGACY_HOME, LocalApp, inspectWorkspaceDir, locateRoot, openLocal } from './app';
import { AuditFinding, auditLocalStore } from './audit';
import { reviseCriterion } from './criteria';
import { runDemo } from './demo';
import { StoreError } from './file-store';
import { contractLines, evidenceLines, formatAuditLines, usageText } from './format';
import { diffFromBase, inspectEvidenceGit, inspectRepo } from './git';
import { isolate } from './isolate';
import { reviewerKeyPaths } from './key-path';
import { serve } from './mcp-server';
import { UnsafePathError, assertSafeStoreDir, ensureSafeStoreDir, unsafeDirMessage } from './path-guard';
import { VerdictSigner, generateSigningKeyPair, loadPrivateKey, loadTrustedKeys, signVerdict, writeKeyFiles } from './signing';
import { STATUSES, STATUS_NAME, TASK_KEY, TaskStatus } from './tasks';
import { runLocalVerification } from './verify';
import { localText } from './wording';

/**
 * The command line of the local adapter. A person uses it to write contracts, review
 * evidence and close work. A harness or a pipeline uses `gate`, which exits with 0
 * only when the work is proven. An agent uses `mcp`, the tool server.
 */

export const VERSION = '0.1.0';

/** Exit codes of `gate`. A pipeline tells "not proven" from "could not tell". */
export const EXIT = { ok: 0, notProven: 1, error: 2 } as const;

export interface Io {
  out: (line: string) => void;
  err: (line: string) => void;
  cwd: string;
  env: Record<string, string | undefined>;
  /** Whether a person is at the keyboard. */
  interactive: boolean;
  now?: () => number;
}

class UsageError extends Error {}

interface Args {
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

function parse(argv: string[]): Args {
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

const flag = (args: Args, name: string): string | undefined => args.flags.get(name)?.at(-1);
const has = (args: Args, name: string): boolean => args.flags.has(name);

function need(args: Args, index: number, what: string): string {
  const value = args.positional[index];
  if (!value) throw new UsageError(`Give ${what}.`);
  return value;
}

function onOff(value: string | undefined, name: string): boolean | undefined {
  if (value === undefined) return undefined;
  if (value === 'on') return true;
  if (value === 'off') return false;
  throw new UsageError(`--${name} takes on or off.`);
}

interface Context {
  app: LocalApp;
  args: Args;
  io: Io;
  person: Caller;
  json: boolean;
  signed: Map<string, string>;
}

/** Commands that decide something. They are for a person, so they want one at the keyboard. */
function personOnly(ctx: Pick<Context, 'io'>, what: string): void {
  const allow = (ctx.io.env['UNTILPROVEN_ALLOW_NONINTERACTIVE'] ?? ctx.io.env['POD_ALLOW_NONINTERACTIVE']) === '1';
  if (ctx.io.interactive || allow) return;
  throw new PodError(
    'forbidden',
    `Only a person may ${what}, and this command is not running in a terminal. Run it yourself. A pipeline that acts for a reviewer sets UNTILPROVEN_ALLOW_NONINTERACTIVE=1 (or POD_ALLOW_NONINTERACTIVE=1).`,
  );
}

function legacyFolderNote(path: string): string {
  return `UntilProven: using ${LEGACY_HOME} in ${dirname(path)}; you can rename it to ${HOME} when ready.`;
}

function print(ctx: Context, value: unknown, lines: string[]): void {
  if (ctx.json) ctx.io.out(JSON.stringify(value, null, 2));
  else for (const line of lines) ctx.io.out(line);
}

function signedEvidenceMap(app: LocalApp, issueId: string): Map<string, string> {
  const state = app.store.read();
  const out = new Map<string, string>();
  if (!state.signatures) return out;
  const verdicts = state.verdicts.filter((v) => v.issueId === issueId);
  for (const ev of state.evidence) {
    if (ev.issueId !== issueId) continue;
    const standing = latestVerdict(ev.id, verdicts);
    const sig = standing ? state.signatures[standing.id] : undefined;
    if (sig) out.set(ev.id, sig.keyId);
  }
  return out;
}

function commandSigner(command: string, args: Args, io: Io, signed: Map<string, string>, root: string): VerdictSigner | undefined {
  if (!['accept', 'reject', 'attest', 'receipt', 'verify'].includes(command)) return;
  const raw = (flag(args, 'sign-key') ?? io.env['UNTILPROVEN_SIGNING_KEY'])?.trim();
  if (raw === undefined) return;
  if (!raw) throw new UsageError('Give a signing key with --sign-key PATH or unset UNTILPROVEN_SIGNING_KEY.');
  if (command === 'verify' && !(flag(args, 'key') ?? io.env['UNTILPROVEN_PIPELINE_KEY'])?.trim()) {
    if (has(args, 'sign-key')) throw new UsageError('Signing a verification requires a pipeline key. A local run waits for review.');
    return;
  }
  if (command !== 'receipt') personOnly({ io }, 'sign a verdict');
  const key = loadPrivateKey(raw.startsWith('-----BEGIN ') ? raw : reviewerKeyPaths(io.cwd, root)(raw, '--sign-key'));
  return (criterion, evidence, verdict, criteria) => {
    const signature = signVerdict(criterion, evidence, verdict, criteria, key, (io.now ?? Date.now)());
    signed.set(verdict.id, signature.keyId);
    return signature;
  };
}

function loadExternalTrustedKeys(ctx: Context) {
  const raw = (flag(ctx.args, 'trusted-keys') ?? ctx.io.env['UNTILPROVEN_TRUSTED_KEYS'])?.trim();
  if (raw === undefined) return null;
  if (!raw) throw new UsageError('Give a keyring with --trusted-keys PATH or unset UNTILPROVEN_TRUSTED_KEYS.');
  return loadTrustedKeys(reviewerKeyPaths(ctx.io.cwd, ctx.app.root)(raw, '--trusted-keys'));
}

/** A requested release check has the same meaning before and during a move to Done. */
async function gateErrors(ctx: Context, keys: string[], all = false): Promise<AuditFinding[]> {
  const runAudit = has(ctx.args, 'audit');
  const verifyGit = has(ctx.args, 'verify-git');
  const trustedKeys = loadExternalTrustedKeys(ctx);
  if (!runAudit && !verifyGit && !trustedKeys) return [];
  if (keys.length === 0) throw new UsageError('No tasks selected for verification. Name the task keys to check.');
  const report = await auditLocalStore(ctx.app, {
    keys: all ? undefined : keys, cwd: ctx.io.cwd, trustedKeys, strictGit: verifyGit,
  });
  return report.findings.filter(finding => {
    if (finding.severity !== 'error') return false;
    if (finding.code.startsWith('signature.')) return Boolean(trustedKeys);
    if (finding.code.startsWith('git.')) return verifyGit;
    return runAudit || Boolean(trustedKeys);
  });
}

async function findEvidence(ctx: Context, evidenceId: string): Promise<string> {
  const row = ctx.app.store.read().evidence.find((e) => e.id === evidenceId);
  if (!row) throw new PodError('not_found', `No evidence has the id ${evidenceId}. Run "untilproven review" for the ids.`);
  return row.issueId;
}

const COMMANDS: Record<string, (ctx: Context) => Promise<number>> = {
  async new(ctx) {
    const summary = need(ctx.args, 1, 'the summary of the task in quotes').trim();
    const project = (flag(ctx.args, 'project') ?? ctx.app.tasks.keys().at(-1)?.replace(/-\d+$/, '') ?? 'POD').toUpperCase();
    if (!/^[A-Z][A-Z0-9_]{0,63}$/.test(project)) throw new UsageError('A project key starts with a letter and has letters, digits and underscores.');
    const criteria = ctx.args.flags.get('criterion') ?? [];
    const body = criteria.length > 0 ? `## Acceptance criteria\n\n${criteria.map((c) => `- ${c.trim()}`).join('\n')}` : '## Acceptance criteria\n\n- ';
    const { key } = ctx.app.tasks.create(project, {
      summary,
      body,
      status: 'todo',
      type: 'Task',
      assignee: flag(ctx.args, 'assignee') ?? null,
      parent: null,
      labels: [],
      created: (ctx.io.now ?? Date.now)(),
      statusChanged: null,
    });
    print(ctx, { key, file: join(ctx.app.root, 'tasks', `${key}.md`) }, [`Created ${key} in ${join(ctx.app.root, 'tasks', `${key}.md`)}`]);
    return EXIT.ok;
  },

  async list(ctx) {
    const rows = [];
    for (const task of ctx.app.tasks.all()) {
      const view = await ctx.app.contracts.view(task.key, ctx.person);
      rows.push({
        key: task.key,
        status: task.status,
        contract: view.exists,
        proven: view.summary.proven,
        total: view.summary.total,
        gate: view.gate.pass,
        summary: task.summary,
      });
    }
    const lines = rows.map(
      (r) => `${r.key.padEnd(10)} ${STATUS_NAME[r.status].padEnd(12)} ${(r.contract ? `${r.proven}/${r.total} proven` : 'no contract').padEnd(14)} ${r.summary}`,
    );
    print(ctx, rows, lines.length > 0 ? lines : ['No tasks yet. Create one with: untilproven new "<summary>" -c "<criterion>"']);
    return EXIT.ok;
  },

  async show(ctx) {
    const view = await ctx.app.contracts.view(need(ctx.args, 1, 'the key of the task'), ctx.person);
    const repo = inspectRepo(ctx.io.cwd);
    print(ctx, view, contractLines(view, { repo, signedByEvidenceId: signedEvidenceMap(ctx.app, view.issue.id) }));
    return EXIT.ok;
  },

  async start(ctx) {
    personOnly(ctx, 'start a contract here');
    const view = await ctx.app.contracts.createContract(need(ctx.args, 1, 'the key of the task'), ctx.person, { withSuggestions: true });
    print(ctx, view, contractLines(view));
    return EXIT.ok;
  },

  async criterion(ctx) {
    personOnly(ctx, 'edit the contract');
    const key = need(ctx.args, 1, 'the key of the task');
    const retire = flag(ctx.args, 'retire');
    const replace = flag(ctx.args, 'replace');
    const needs = flag(ctx.args, 'needs');
    if (['retire', 'replace', 'needs'].some(name => (ctx.args.flags.get(name)?.length ?? 0) > 1)) {
      throw new UsageError('Give each criterion option only once.');
    }
    if (needs !== undefined && !(REQUIRED_KINDS as readonly string[]).includes(needs)) {
      throw new UsageError(`--needs takes one of: ${REQUIRED_KINDS.join(', ')}.`);
    }
    let view: ContractView;
    if (retire !== undefined) {
      if (replace !== undefined || needs !== undefined || ctx.args.positional.length !== 2 || ctx.args.rest.length) {
        throw new UsageError('Use criterion KEY --retire ID on its own.');
      }
      view = await reviseCriterion(ctx.app, ctx.person, key, retire, null);
    } else {
      const input = { text: need(ctx.args, 2, 'the criterion in quotes'), requiredKind: needs };
      if (ctx.args.positional.length !== 3 || ctx.args.rest.length) throw new UsageError('Give one criterion in quotes.');
      view = replace !== undefined
        ? await reviseCriterion(ctx.app, ctx.person, key, replace, input)
        : await ctx.app.contracts.addCriteria(key, ctx.person, [input]);
    }
    print(ctx, view, contractLines(view));
    return EXIT.ok;
  },

  async attest(ctx) {
    personOnly(ctx, 'attest');
    const key = need(ctx.args, 1, 'the key of the task');
    const criterionId = need(ctx.args, 2, 'the id of the criterion');
    const statement = need(ctx.args, 3, 'your statement in quotes');
    const added = await ctx.app.contracts.addEvidence(key, ctx.person, {
      criterionId,
      kind: 'attestation',
      summary: statement,
      details: { text: statement },
    });
    const signedKeyId = ctx.signed.values().next().value;
    const prefix = signedKeyId ? [`Attested and signed with key ${signedKeyId}.`] : [];
    print(ctx, added.view, [...prefix, ...contractLines(added.view, { signedByEvidenceId: signedEvidenceMap(ctx.app, added.view.issue.id) })]);
    return EXIT.ok;
  },

  async settings(ctx) {
    const ref = need(ctx.args, 1, 'the project key');
    const project = await ctx.app.work.getProject(ref);
    if (!project) throw new PodError('not_found', `No task belongs to a project ${ref}.`);
    const current = await ctx.app.store.getSettings(project.id);
    const gateMode = flag(ctx.args, 'gate');
    if (gateMode !== undefined && !['off', 'warn', 'bounce'].includes(gateMode)) throw new UsageError('--gate takes off, warn or bounce.');
    const requireIndependent = onOff(flag(ctx.args, 'independent'), 'independent');
    const enforceWithoutContract = onOff(flag(ctx.args, 'require-contract'), 'require-contract');
    const pipelineOnly = onOff(flag(ctx.args, 'pipeline-only'), 'pipeline-only');
    const pipelineProves = onOff(flag(ctx.args, 'pipeline-proves'), 'pipeline-proves');
    let settings = current;
    if (
      gateMode !== undefined ||
      requireIndependent !== undefined ||
      enforceWithoutContract !== undefined ||
      pipelineOnly !== undefined ||
      pipelineProves !== undefined
    ) {
      personOnly(ctx, 'change the settings');
      settings = await ctx.app.projects.saveSettings(project.id, ctx.person.accountId, {
        ...current,
        ...(gateMode !== undefined ? { gateMode } : {}),
        ...(requireIndependent !== undefined ? { requireIndependent } : {}),
        ...(enforceWithoutContract !== undefined ? { enforceWithoutContract } : {}),
        ...(pipelineOnly !== undefined ? { pipelineOnly } : {}),
        ...(pipelineProves !== undefined ? { pipelineProves } : {}),
      });
    }
    print(ctx, settings, [
      `Project ${project.key}`,
      `  gate: ${settings.gateMode}`,
      `  evidence needs someone other than its submitter: ${settings.requireIndependent ? 'on' : 'off'}`,
      `  a task with no contract fails the gate: ${settings.enforceWithoutContract ? 'on' : 'off'}`,
      `  test runs and builds must come from an authenticated pipeline: ${settings.pipelineOnly ? 'on' : 'off'}`,
      `  passing pipeline run proves its criterion automatically: ${settings.pipelineProves ? 'on' : 'off'}`,
    ]);
    return EXIT.ok;
  },

  async 'pipeline-key'(ctx) {
    const ref = need(ctx.args, 1, 'the project key');
    const action = need(ctx.args, 2, 'create, status or revoke');
    const project = await ctx.app.work.getProject(ref);
    if (!project) throw new PodError('not_found', `No task belongs to a project ${ref}.`);
    if (action === 'status') {
      const status = await ctx.app.receipts.keyStatus(project.id);
      print(ctx, status, [
        status.exists
          ? `Project ${project.key} has a pipeline key (created by ${status.createdBy ?? 'unknown'}).`
          : `Project ${project.key} has no pipeline key.`,
      ]);
      return EXIT.ok;
    }
    if (action === 'create') {
      personOnly(ctx, 'create a pipeline key');
      const created = await ctx.app.receipts.createKey(project.id, ctx.person.accountId);
      print(ctx, { project: project.key, key: created }, [
        `Pipeline key for ${project.key} (shown once; store as a CI secret, never in the repository):`,
        created,
      ]);
      return EXIT.ok;
    }
    if (action === 'revoke') {
      personOnly(ctx, 'revoke a pipeline key');
      await ctx.app.receipts.revokeKey(project.id, ctx.person.accountId);
      print(ctx, { project: project.key, revoked: true }, [`Removed the pipeline key for ${project.key}.`]);
      return EXIT.ok;
    }
    throw new UsageError('pipeline-key takes create, status or revoke.');
  },

  async receipt(ctx) {
    const key = (flag(ctx.args, 'key') ?? ctx.io.env['UNTILPROVEN_PIPELINE_KEY'] ?? '').trim() || null;
    const file = flag(ctx.args, 'file');
    let body: string;
    if (file) {
      try {
        body = readFileSync(resolve(ctx.io.cwd, file), 'utf8');
      } catch (error) {
        throw new UsageError(`Could not read receipt file ${file}: ${(error as Error).message}`);
      }
    } else if (ctx.args.positional[1]) {
      body = ctx.args.positional[1];
    } else {
      throw new UsageError('Give a receipt JSON file with --file PATH or pass JSON as an argument.');
    }
    const result = await ctx.app.receipts.accept(key, body);
    const signed = [...ctx.signed.keys()];
    print(ctx, { ...result, ...(signed.length > 0 ? { signedVerdicts: signed } : {}) }, [
      `Receipt ${result.outcome}: ${result.note}`,
      ...(signed.length > 0 ? [`Signed ${signed.length} pipeline verdict(s).`] : []),
    ]);
    if (result.outcome === 'recorded' || result.outcome === 'duplicate') return EXIT.ok;
    if (result.outcome === 'unauthorized' || result.outcome === 'invalid') return EXIT.error;
    return EXIT.notProven;
  },

  async verify(ctx) {
    personOnly(ctx, 'verify a criterion');
    const key = need(ctx.args, 1, 'the key of the task');
    const criterionId = need(ctx.args, 2, 'the id of the criterion');
    const requestedKind = flag(ctx.args, 'kind');
    if (requestedKind !== undefined && requestedKind !== 'test_run' && requestedKind !== 'build') {
      throw new UsageError('--kind takes test_run or build.');
    }
    const command = ctx.args.rest.length > 0 ? ctx.args.rest : ctx.args.positional.slice(3);
    const pipelineKey = (flag(ctx.args, 'key') ?? ctx.io.env['UNTILPROVEN_PIPELINE_KEY'] ?? '').trim() || null;
    const result = await runLocalVerification(ctx.app, {
      issueKey: key,
      criterionId,
      command,
      cwd: ctx.io.cwd,
      actorAccountId: ctx.person.accountId,
      kind: requestedKind,
      url: flag(ctx.args, 'url'),
      pipelineKey,
      env: { ...process.env, ...ctx.io.env },
      now: ctx.io.now,
    });
    const signedKeyId = result.verdict && ctx.signed.get(result.verdict.id);
    const view = await ctx.app.contracts.view(result.issueKey, ctx.person);
    const modeNote = result.authenticatedPipeline ? 'authenticated pipeline' : 'local run';
    const pending = result.authenticatedPipeline ? 'held for review' : 'waits for review';
    const outcome = !result.evidence.checksPassed ? 'checks failed' : result.verdict ? 'accepted' : pending;
    const header = [
      `Checked ${result.issueKey} (${result.criterion.id}) [${modeNote}]: exit ${result.exitCode}, ${outcome}${
        result.dirtyTree ? ' (dirty or modified working tree)' : ''
      }${signedKeyId ? ` [signed:${signedKeyId}]` : ''}.`,
    ];
    print(
      ctx,
      {
        issueKey: result.issueKey,
        criterionId: result.criterion.id,
        evidenceId: result.evidence.id,
        exitCode: result.exitCode,
        checksPassed: result.evidence.checksPassed,
        authenticatedPipeline: result.authenticatedPipeline,
        proven: Boolean(result.verdict),
        dirtyTree: result.dirtyTree,
        commit: result.evidence.details.commit ?? null,
        ...(signedKeyId ? { signedKeyId } : {}),
        view,
      },
      [...header, ...contractLines(view, { repo: result.repo, signedByEvidenceId: signedEvidenceMap(ctx.app, view.issue.id) })],
    );
    return result.evidence.checksPassed ? EXIT.ok : EXIT.notProven;
  },

  async review(ctx) {
    const keys = ctx.args.positional[1] ? [ctx.args.positional[1]] : ctx.app.tasks.keys();
    const repo = inspectRepo(ctx.io.cwd);
    const baseRef = flag(ctx.args, 'base');
    const baseDiff = repo && baseRef ? diffFromBase(repo.root, baseRef) : null;
    if (baseRef !== undefined && !baseDiff) throw new UsageError(`Base git ref "${baseRef}" could not be resolved.`);
    const waiting = [];
    const lines: string[] = [];
    if (baseDiff) {
      lines.push(
        `Diff vs ${baseDiff.baseRef} (${baseDiff.baseCommit.slice(0, 7)}): ${baseDiff.codeFiles.length} code file(s), ${baseDiff.testFiles.length} test file(s), ${baseDiff.storeFiles.length} store file(s).`,
      );
      if (baseDiff.testFiles.length > 0) lines.push(`  changed test files: ${baseDiff.testFiles.join(', ')}`);
      else lines.push('  test files: none changed');
      if (baseDiff.storeFiles.length > 0) lines.push(`  changed store files: ${baseDiff.storeFiles.join(', ')}`);
      lines.push('');
    }
    for (const key of keys) {
      const view = await ctx.app.contracts.view(key, ctx.person);
      for (const criterion of view.criteria) {
        for (const evidence of criterion.evidence) {
          if (evidence.standing !== 'pending' && !(evidence.standing === 'self_accepted' && view.policy.requireIndependent)) continue;
          const gitFindings = repo ? inspectEvidenceGit(repo, evidence) : [];
          waiting.push({
            key: view.issue.key,
            criterion: criterion.text,
            evidence,
            ...(gitFindings.length > 0 ? { gitFindings } : {}),
          });
          lines.push(
            `${view.issue.key}  ${criterion.text}`,
            ...evidenceLines(evidence, { criterionEvidence: criterion.evidence, repo }),
            '',
          );
        }
      }
    }
    if (waiting.length > 0) lines.push('Decide with: untilproven accept EVIDENCE_ID   or   untilproven reject EVIDENCE_ID --reason "<why>"');
    print(ctx, waiting, waiting.length > 0 ? lines : [...lines, 'No evidence waits for a review.']);
    return EXIT.ok;
  },

  async audit(ctx) {
    const keys = ctx.args.positional.slice(1);
    const trustedKeys = loadExternalTrustedKeys(ctx);
    const verifyGit = has(ctx.args, 'verify-git');
    const report = await auditLocalStore(ctx.app, {
      keys: keys.length > 0 ? keys : undefined,
      cwd: ctx.io.cwd,
      trustedKeys,
      strictGit: verifyGit,
      baseRef: flag(ctx.args, 'base') ?? null,
    });
    print(ctx, report, formatAuditLines(report));
    return report.ok ? EXIT.ok : EXIT.notProven;
  },

  async accept(ctx) {
    return verdict(ctx, 'accepted');
  },

  async reject(ctx) {
    return verdict(ctx, 'rejected');
  },

  async move(ctx) {
    const key = need(ctx.args, 1, 'the key of the task');
    const status = need(ctx.args, 2, `the status: ${STATUSES.join(', ')}`) as TaskStatus;
    if (!STATUSES.includes(status)) throw new UsageError(`The status is one of: ${STATUSES.join(', ')}.`);
    const task = ctx.app.tasks.get(key);
    if (!task) throw new PodError('not_found', `There is no task ${key}.`);
    if (status === 'done') {
      const integrityErrors = await gateErrors(ctx, [task.key]);
      if (integrityErrors.length) {
        if (ctx.json) print(ctx, { key: task.key, status: task.status, pass: false, integrityErrors }, []);
        else for (const error of integrityErrors) ctx.io.err(`UntilProven [${error.code}] ${error.message}`);
        return EXIT.notProven;
      }
    }
    if (status === 'done' && task.status !== 'done') {
      const answer = await ctx.app.gate.validate(task.key, ctx.person.accountId);
      if (!answer.result) {
        ctx.io.err(localText(answer.errorMessage ?? 'UntilProven: this task is not proven.'));
        return EXIT.notProven;
      }
    }
    const before = ctx.app.work.setStatus(task, status);
    if (before !== status) {
      await ctx.app.gate.onStatusChange({
        issueId: task.key,
        changeId: null,
        occurredAt: (ctx.io.now ?? Date.now)(),
        fromStatusId: before,
        fromStatusName: STATUS_NAME[before],
        fromCategory: null,
        actorAccountId: ctx.person.accountId,
      });
    }
    print(ctx, { key: task.key, status }, [`${task.key} is now ${STATUS_NAME[status]}.`]);
    return EXIT.ok;
  },

  async gate(ctx) {
    let keys = ctx.args.positional.slice(1);
    const filters = ['all', 'closed', 'in-progress'].filter((filter) => has(ctx.args, filter));
    if (filters.length > 1 || (filters.length > 0 && keys.length > 0)) {
      throw new UsageError('Name task keys or use one of --all, --closed or --in-progress.');
    }
    const byStatus = (status: TaskStatus) => ctx.app.tasks.all().filter((task) => task.status === status).map((task) => task.key);
    if (has(ctx.args, 'all')) keys = ctx.app.tasks.keys();
    else if (has(ctx.args, 'closed')) keys = byStatus('done');
    else if (has(ctx.args, 'in-progress')) keys = byStatus('in-progress');
    else if (keys.length === 0) throw new UsageError('Give one or more task keys, or --all, --closed or --in-progress.');
    const results = [];
    for (const key of keys) {
      if (!ctx.app.tasks.get(key)) throw new PodError('not_found', `There is no task ${key}.`);
      const view = await ctx.app.contracts.view(key, ctx.person);
      results.push({
        key: view.issue.key,
        pass: view.gate.pass,
        reason: view.gate.reason,
        proven: view.summary.proven,
        total: view.summary.total,
        needsEvidence: open(view).filter((c) => c.requiredKind !== 'attestation').map((c) => c.text),
        needsAttestation: open(view).filter((c) => c.requiredKind === 'attestation').length,
        waitsForReview: view.summary.submitted,
      });
    }
    const integrityErrors = await gateErrors(ctx, keys, has(ctx.args, 'all'));
    if (integrityErrors.length) {
      for (const result of results) {
        const taskErrors = integrityErrors.filter((f) => f.issueKey?.toUpperCase() === result.key.toUpperCase());
        if (taskErrors.length > 0) {
          result.pass = false;
          result.reason = taskErrors.map((e) => `[${e.code}] ${e.message}`).join(' ');
        }
      }
    }

    const failed = results.filter((r) => !r.pass);
    if (has(ctx.args, 'hook')) {
      if (integrityErrors.length === 0) return hookAnswer(ctx, failed);
      for (const finding of integrityErrors) ctx.io.err(`UntilProven [${finding.code}] ${finding.message}`);
      return HOOK_BLOCK;
    }
    const reportedKeys = new Set(results.map((r) => r.key.toUpperCase()));
    const otherErrors = integrityErrors.filter((e) => !e.issueKey || !reportedKeys.has(e.issueKey.toUpperCase()));
    const pass = failed.length === 0 && integrityErrors.length === 0;
    print(ctx, { pass, results, ...(integrityErrors.length > 0 ? { integrityErrors } : {}) }, [
      ...results.map((r) => `${r.pass ? 'PASS' : 'NO  '}  ${r.key}  ${r.reason}`),
      ...otherErrors.map((e) => `NO    [${e.code}] ${e.message}`),
      pass ? `Gate: PASS (${results.length} checked).` : `Gate: NO. ${failed.length + otherErrors.length} check(s) failed.`,
    ]);
    return pass ? EXIT.ok : EXIT.notProven;
  },

  async meter(ctx) {
    const project = await ctx.app.work.getProject(need(ctx.args, 1, 'the project key'));
    if (!project) throw new PodError('not_found', `No task belongs to a project ${ctx.args.positional[1]}.`);
    const view = await ctx.app.projects.overview(project.id, flag(ctx.args, 'days'));
    const m = view.meter;
    print(ctx, view.meter, [
      `${project.key}, last ${m.windowDays} days: ${m.verdict.toUpperCase()}. ${m.reason}`,
      `  opened ${m.opened}, reopened ${m.reopened}, closed with proof ${m.closedProven}, closed without proof ${m.closedUnproven}, closed with no contract ${m.closedNoContract}`,
      `  evidence submitted ${m.evidence}, verdicts ${m.verdicts}`,
    ]);
    return EXIT.ok;
  },

  async mcp(ctx) {
    await serve(ctx.app, { owner: ctx.person.accountId ?? 'unknown', version: VERSION });
    return EXIT.ok;
  },
};

/** The criteria of a contract that have no evidence, or only evidence that was turned away. */
const open = (view: ContractView): CriterionView[] => view.criteria.filter((c) => c.state === 'unproven' || c.state === 'rejected');

/** Exit code a harness reads as "do not stop yet". Claude Code's Stop hook uses 2 and passes stderr to the agent. */
export const HOOK_BLOCK = 2;

function hookAnswer(ctx: Context, failed: Array<{ key: string; needsEvidence: string[]; needsAttestation: number; waitsForReview: number }>): number {
  const openItems = failed.filter((r) => r.needsEvidence.length > 0);
  if (openItems.length > 0) {
    ctx.io.err('UntilProven: this work is not proven, so do not report it as done.');
    for (const r of openItems) for (const text of r.needsEvidence) ctx.io.err(`  ${r.key} needs evidence: ${text}`);
    ctx.io.err('Submit evidence for each with the submit-evidence tool. If a criterion cannot be met, say so to the person instead of claiming it.');
    return HOOK_BLOCK;
  }
  const waiting = failed.filter((r) => r.waitsForReview > 0);
  if (waiting.length > 0) ctx.io.out(`UntilProven: ${waiting.map((r) => r.key).join(', ')} wait${waiting.length === 1 ? 's' : ''} for a person's review. Not done yet.`);
  const attest = failed.filter((r) => r.needsAttestation > 0);
  if (attest.length > 0) ctx.io.out(`UntilProven: ${attest.map((r) => r.key).join(', ')} need${attest.length === 1 ? 's' : ''} a person's attestation. Not done yet.`);
  return EXIT.ok;
}

async function verdict(ctx: Context, decision: 'accepted' | 'rejected'): Promise<number> {
  personOnly(ctx, decision === 'accepted' ? 'accept evidence' : 'reject evidence');
  const evidenceId = need(ctx.args, 1, 'the id of the evidence');
  const issueId = await findEvidence(ctx, evidenceId);
  const view = await ctx.app.contracts.recordVerdict(issueId, ctx.person, { evidenceId, decision, reason: flag(ctx.args, 'reason') ?? null });
  const signedKeyId = ctx.signed.values().next().value;
  const signedNote = signedKeyId ? ` (signed with key ${signedKeyId})` : '';
  print(ctx, view, [
    `${decision === 'accepted' ? 'Accepted' : 'Rejected'} ${evidenceId} as ${ctx.person.accountId}${signedNote}.`,
    ...contractLines(view, { signedByEvidenceId: signedEvidenceMap(ctx.app, view.issue.id) }),
  ]);
  return EXIT.ok;
}

export async function run(argv: string[], io: Io): Promise<number> {
  let args: Args;
  try {
    args = parse(argv);
  } catch (error) {
    io.err((error as Error).message);
    return EXIT.error;
  }
  const command = args.positional[0];
  if (has(args, 'version')) {
    io.out(VERSION);
    return EXIT.ok;
  }
  if (!command || has(args, 'help') || command === 'help') {
    io.out(usageText(VERSION));
    return command || has(args, 'help') ? EXIT.ok : EXIT.error;
  }
  try {
    if (command === 'isolate') {
      const unsupported = [...args.flags.keys()].some((key) => !['allow', 'commit', 'json'].includes(key));
      if (unsupported || args.positional.length !== 1 || (args.flags.get('commit')?.length ?? 0) > 1) {
        throw new UsageError('Use isolate --allow PATH [--allow PATH] [--commit SHA] -- COMMAND [ARGS].');
      }
      const result = await isolate(io.cwd, args.flags.get('allow') ?? [], args.rest, flag(args, 'commit'));
      io.out(JSON.stringify(result));
      return result.exitCode === 0 ? EXIT.ok : EXIT.notProven;
    }
    if (has(args, 'allow') || has(args, 'commit')) throw new UsageError('Only isolate takes --allow and --commit.');
    if (command !== 'criterion' && (has(args, 'replace') || has(args, 'retire'))) {
      throw new UsageError('Only criterion takes --replace or --retire.');
    }
    if (command === 'demo') {
      return runDemo(io.out) ? EXIT.ok : EXIT.notProven;
    }
    if (command === 'keygen') {
      const allow = (io.env['UNTILPROVEN_ALLOW_NONINTERACTIVE'] ?? io.env['POD_ALLOW_NONINTERACTIVE']) === '1';
      if (!io.interactive && !allow) {
        throw new PodError(
          'forbidden',
          'Only a person may generate a signing key, and this command is not running in a terminal. Run it yourself. A pipeline that acts for a reviewer sets UNTILPROVEN_ALLOW_NONINTERACTIVE=1 (or POD_ALLOW_NONINTERACTIVE=1).',
        );
      }
      const outPath = flag(args, 'out');
      if (!outPath) throw new UsageError('Give where to write the private key with --out PATH (store it outside the repository).');
      const pubPath = flag(args, 'pub');
      const name = flag(args, 'name') ?? (flag(args, 'as') ?? io.env['UNTILPROVEN_USER'] ?? io.env['POD_USER'] ?? userInfo().username).trim();
      const given = flag(args, 'dir') ?? io.env['UNTILPROVEN_DIR']?.trim();
      const found = given ? null : locateRoot(io.cwd);
      const store = found?.kind === 'current' || found?.kind === 'legacy' ? found.path : undefined;
      const check = reviewerKeyPaths(io.cwd, given ? resolve(io.cwd, given) : store);
      const out = check(outPath, '--out');
      const pub = pubPath ? check(pubPath, '--pub') : undefined;
      const pair = generateSigningKeyPair(name || undefined);
      const written = writeKeyFiles(out, pair, pub);
      if (has(args, 'json')) {
        io.out(JSON.stringify({ keyId: pair.keyId, privatePath: written.privatePath, publicPath: written.publicPath, trustedKeyEntry: pair.entry }, null, 2));
      } else {
        io.out(`Created Ed25519 signing key ${pair.keyId}`);
        io.out(`  private key: ${written.privatePath} (mode 0600; keep outside the repo and agent environment)`);
        if (written.publicPath) io.out(`  trusted keyring: ${written.publicPath}`);
      }
      return EXIT.ok;
    }
    if (command === 'init') {
      const given = flag(args, 'dir') ?? (io.env['UNTILPROVEN_DIR']?.trim() || undefined);
      let root: string;
      let isLegacy = false;
      if (given) {
        root = resolve(io.cwd, given);
      } else {
        const dir = resolve(io.cwd);
        const found = inspectWorkspaceDir(dir);
        if (found.kind === 'unsafe_symlink') throw new UsageError(unsafeDirMessage(found.path));
        if (found.kind === 'conflict') {
          throw new UsageError(`Both ${HOME} and ${LEGACY_HOME} exist in ${found.dir}. Keep only one so they cannot disagree.`);
        }
        if (found.kind === 'not_dir') {
          throw new UsageError(`Cannot initialize here: ${found.path} exists and is not a directory. Remove or rename it first.`);
        }
        if (found.kind === 'legacy') {
          root = found.path;
          isLegacy = true;
        } else {
          root = found.kind === 'current' ? found.path : join(dir, HOME);
        }
      }
      ensureSafeStoreDir(root, join(root, 'tasks'));
      if (isLegacy) io.err(legacyFolderNote(root));
      io.out(`Ready: ${root}`);
      io.out('Next: untilproven new "<summary>" -c "<criterion>" -c "<criterion>"');
      return EXIT.ok;
    }
    const handler = Object.hasOwn(COMMANDS, command) ? COMMANDS[command] : undefined;
    if (!handler) throw new UsageError(`Unknown command ${command}. Run "untilproven help".`);
    const given = flag(args, 'dir') ?? (io.env['UNTILPROVEN_DIR']?.trim() || undefined);
    let root: string;
    let isLegacy = false;
    if (given) {
      root = resolve(io.cwd, given);
    } else {
      const found = locateRoot(io.cwd);
      if (!found) throw new UsageError(`No ${HOME} folder here or above. Run "untilproven init" first.`);
      if (found.kind === 'unsafe_symlink') throw new UsageError(unsafeDirMessage(found.path));
      if (found.kind === 'conflict') {
        throw new UsageError(`Both ${HOME} and ${LEGACY_HOME} exist in ${found.dir}. Keep only one so they cannot disagree.`);
      }
      isLegacy = found.kind === 'legacy';
      root = found.path;
    }
    assertSafeStoreDir(root, join(root, 'tasks'));
    if (isLegacy) io.err(legacyFolderNote(root));
    const who = (flag(args, 'as') ?? io.env['UNTILPROVEN_USER'] ?? io.env['POD_USER'] ?? userInfo().username).trim();
    if (!who) throw new UsageError('Say who you are with --as NAME or UNTILPROVEN_USER (or POD_USER).');
    for (const key of args.positional.slice(1)) {
      if (/^[A-Za-z][A-Za-z0-9_]*-\d+$/.test(key) && !TASK_KEY.test(key)) throw new UsageError(`${key} is not a task key.`);
    }
    const signed = new Map<string, string>();
    const app = openLocal(root, io.now, commandSigner(command, args, io, signed, root));
    return await handler({ app, args, io, signed, person: { accountId: who, via: 'ui' }, json: has(args, 'json') });
  } catch (error) {
    if (error instanceof UsageError || error instanceof UnsafePathError) {
      io.err(error.message);
    } else if (error instanceof PodError || error instanceof StoreError) {
      io.err(`UntilProven: ${localText(error.message)}`);
    } else {
      io.err(`UntilProven: the command failed. ${errorLine(error)}`);
    }
    return EXIT.error;
  }
}

if (require.main === module) {
  // A reader that stops early, such as `| head`, is not an error.
  process.stdout.on('error', (error: NodeJS.ErrnoException) => {
    if (error.code === 'EPIPE') process.exit(0);
    throw error;
  });
  run(process.argv.slice(2), {
    out: (line) => process.stdout.write(`${line}\n`),
    err: (line) => process.stderr.write(`${line}\n`),
    cwd: process.cwd(),
    env: process.env,
    interactive: Boolean(process.stdin.isTTY && process.stdout.isTTY),
  }).then(
    (code) => {
      process.exitCode = code;
    },
    (error) => {
      process.stderr.write(`UntilProven: ${errorLine(error)}\n`);
      process.exitCode = EXIT.error;
    },
  );
}
