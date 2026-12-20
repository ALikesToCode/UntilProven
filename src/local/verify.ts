import { spawnSync } from 'node:child_process';
import { createHash, timingSafeEqual } from 'node:crypto';
import { checksPassed, runChecks, sanitizeDetails } from '../core/checks';
import { PodError } from '../core/errors';
import { newId } from '../core/ids';
import { kindFor } from '../core/kinds';
import { failedNote, highestPassed, latestVerdict, pipelineCommit, pipelineFailureFor, sameCommit, summarize } from '../core/proof';
import { projectOfKey } from '../core/receipt';
import { Criterion, Evidence, EvidenceDetails, Verdict } from '../core/types';
import { IssueInfo } from '../jira/gateway';
import { ContractBundle } from '../store/types';
import { LocalApp } from './app';
import { GitRepoState, inspectRepo, workingTreeDigest } from './git';

/**
 * Independent local command verification (`untilproven verify`).
 *
 * Executes a verification command directly and records its real exit code and git HEAD
 * revision without persisting raw runner output, test names, fixtures, command arguments,
 * or secrets into the shared store.
 *
 * Authority separation:
 *  - Without a valid project pipeline key, `verify` records `channel: 'ui'` evidence and
 *    never auto-proves as `channel: 'ci'` (nor bypasses `pipelineOnly`).
 *  - With a valid project pipeline key (verified against the project's stored key hash),
 *    `verify` records `channel: 'ci'` evidence and can auto-prove only when `pipelineProves`
 *    is enabled, no test-count drop occurred, and Git reported the same clean revision
 *    before and after the command.
 */

export interface ParsedTestCounts {
  passed: number;
  failed: number;
  skipped?: number;
}

export interface VerifyOptions {
  issueKey: string;
  criterionId: string;
  command: string[];
  cwd: string;
  actorAccountId: string | null;
  kind?: 'test_run' | 'build';
  url?: string;
  /** Optional project pipeline key. Required to record as `channel: 'ci'` trusted pipeline proof. */
  pipelineKey?: string | null;
  /** Parent environment to sanitize before spawning the verification command. Defaults to `process.env`. */
  env?: NodeJS.ProcessEnv;
  now?: () => number;
}

export interface VerifyResult {
  issueKey: string;
  criterion: Criterion;
  evidence: Evidence;
  verdict: Verdict | null;
  exitCode: number;
  /** Kept in memory for the caller; never persisted into state.json. */
  output: string;
  repo: GitRepoState | null;
  dirtyTree: boolean;
  authenticatedPipeline: boolean;
}

const ANSI_ESCAPE = /\u001b\[[0-9;]*[a-zA-Z]/g;
const OUTPUT_LIMIT = 4000;
const STRIPPED_ENV = /^(?:UNTILPROVEN|POD)_/i;

/**
 * Strips UntilProven credentials, signing material and control variables before running
 * untrusted repository commands. Does not isolate secrets held in other env vars or
 * files readable by the same OS account; run verification in an isolated environment.
 */
export function sanitizedChildEnv(parentEnv: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  const clean: NodeJS.ProcessEnv = {};
  for (const [key, value] of Object.entries(parentEnv)) {
    if (value === undefined || STRIPPED_ENV.test(key)) continue;
    clean[key] = value;
  }
  return clean;
}

const hashOf = (key: string): string => createHash('sha256').update(key, 'utf8').digest('hex');

function sameHash(a: string, b: string): boolean {
  const left = Buffer.from(a, 'utf8');
  const right = Buffer.from(b, 'utf8');
  return left.length === right.length && timingSafeEqual(left, right);
}

/**
 * Conservatively extracts test counts from common test runners (Vitest, Jest, pytest,
 * Python unittest, Node test runner, Cargo test). Returns null when output is ambiguous.
 */
export function parseTestCounts(rawOutput: string): ParsedTestCounts | null {
  const output = rawOutput.replace(ANSI_ESCAPE, '');

  const nodePass = /^# pass (\d+)$/m.exec(output);
  const nodeFail = /^# fail (\d+)$/m.exec(output);
  if (nodePass && nodeFail) {
    const nodeSkip = /^# skipped (\d+)$/m.exec(output);
    return {
      passed: Number(nodePass[1]),
      failed: Number(nodeFail[1]),
      ...(nodeSkip && Number(nodeSkip[1]) > 0 ? { skipped: Number(nodeSkip[1]) } : {}),
    };
  }

  const cargo = /test result: (?:ok|FAILED)\.\s+(\d+) passed;\s+(\d+) failed;\s+(\d+) ignored/i.exec(output);
  if (cargo) {
    const skipped = Number(cargo[3]);
    return { passed: Number(cargo[1]), failed: Number(cargo[2]), ...(skipped > 0 ? { skipped } : {}) };
  }

  const jsSummary = /^\s*Tests:?\s+([^\n]+)$/gim;
  let lastJsLine: string | null = null;
  for (const match of output.matchAll(jsSummary)) lastJsLine = match[1] ?? null;
  if (lastJsLine) {
    const passed = /\b(\d+)\s+passed\b/i.exec(lastJsLine);
    const failed = /\b(\d+)\s+failed\b/i.exec(lastJsLine);
    const skipped = /\b(\d+)\s+skipped\b/i.exec(lastJsLine);
    if (passed || failed) {
      return {
        passed: passed ? Number(passed[1]) : 0,
        failed: failed ? Number(failed[1]) : 0,
        ...(skipped && Number(skipped[1]) > 0 ? { skipped: Number(skipped[1]) } : {}),
      };
    }
  }

  const pytestLine = /^=+.*\b(\d+)\s+(?:passed|failed)\b.*=+$/gim;
  let lastPytest: string | null = null;
  for (const match of output.matchAll(pytestLine)) lastPytest = match[0];
  const pytestPlain = /^\s*(?:\d+\s+(?:failed|passed|skipped|errors?|xfailed|xpassed)(?:,\s*)?)+in\s+[\d.]+s\b/gim;
  if (!lastPytest) {
    for (const match of output.matchAll(pytestPlain)) lastPytest = match[0];
  }
  if (lastPytest) {
    const passed = /\b(\d+)\s+passed\b/i.exec(lastPytest);
    const failed = /\b(\d+)\s+failed\b/i.exec(lastPytest);
    const errors = /\b(\d+)\s+errors?\b/i.exec(lastPytest);
    const skipped = /\b(\d+)\s+skipped\b/i.exec(lastPytest);
    if (passed || failed || errors) {
      return {
        passed: passed ? Number(passed[1]) : 0,
        failed: (failed ? Number(failed[1]) : 0) + (errors ? Number(errors[1]) : 0),
        ...(skipped && Number(skipped[1]) > 0 ? { skipped: Number(skipped[1]) } : {}),
      };
    }
  }

  const unittestRan = /^Ran (\d+) tests? in [\d.]+s$/m.exec(output);
  if (unittestRan) {
    const total = Number(unittestRan[1]);
    const okMatch = /^OK(?:\s*\(skipped=(\d+)\))?$/m.exec(output);
    if (okMatch) {
      const skipped = okMatch[1] ? Number(okMatch[1]) : 0;
      return { passed: Math.max(0, total - skipped), failed: 0, ...(skipped > 0 ? { skipped } : {}) };
    }
    const failMatch = /^FAILED\s*\(([^)]+)\)$/m.exec(output);
    if (failMatch) {
      const inner = failMatch[1] ?? '';
      const failures = Number(/failures=(\d+)/.exec(inner)?.[1] ?? 0);
      const errors = Number(/errors=(\d+)/.exec(inner)?.[1] ?? 0);
      const skipped = Number(/skipped=(\d+)/.exec(inner)?.[1] ?? 0);
      const failed = failures + errors;
      return { passed: Math.max(0, total - failed - skipped), failed, ...(skipped > 0 ? { skipped } : {}) };
    }
  }

  return null;
}

function tailOutput(stdout: string, stderr: string): string {
  const combined = [stdout.trimEnd(), stderr.trimEnd()].filter(Boolean).join('\n').replace(ANSI_ESCAPE, '');
  if (combined.length <= OUTPUT_LIMIT) return combined;
  return `…\n${combined.slice(combined.length - (OUTPUT_LIMIT - 2))}`;
}

function resolveKind(criterion: Criterion, requested?: 'test_run' | 'build'): 'test_run' | 'build' {
  if (requested) return requested;
  if (criterion.requiredKind === 'test_run' || criterion.requiredKind === 'build') return criterion.requiredKind;
  const inferred = kindFor(criterion.text);
  if (inferred === 'test_run' || inferred === 'build') return inferred;
  return 'build';
}

async function verifyPipelineKey(app: LocalApp, projectId: string, rawKey: string): Promise<boolean> {
  const trimmed = rawKey.trim();
  const keyProject = projectOfKey(trimmed);
  const stored = await app.store.getPipelineKey(projectId);
  const matched = sameHash(hashOf(trimmed), stored?.hash ?? hashOf(''));
  return Boolean(stored && keyProject === projectId && matched);
}

/**
 * Executes a verification command directly and records the result without persisting
 * raw output, test names, fixtures, command arguments, or secrets into `state.json`.
 */
export async function runLocalVerification(app: LocalApp, options: VerifyOptions): Promise<VerifyResult> {
  if (options.command.length === 0 || !options.command[0]) {
    throw new PodError('invalid', 'Give a command to run after --, for example: untilproven verify POD-1 CRITERION_ID -- npm test');
  }
  const now = options.now ?? (() => Date.now());
  const issue = await app.work.getIssue(options.issueKey);
  if (!issue) throw new PodError('not_found', `There is no task ${options.issueKey}.`);
  const before = await app.store.getBundle(issue.id);
  if (!before.contract) throw new PodError('invalid', `${issue.key} has no done contract yet, so there is nothing to verify.`);
  const criterion = before.criteria.find((c) => c.id === options.criterionId);
  if (!criterion) throw new PodError('not_found', "That criterion is not part of this task's contract.");
  if (!criterion.active) throw new PodError('invalid', 'That criterion was removed from the contract or replaced by a newer version.');

  let authenticatedPipeline = false;
  if (options.pipelineKey && options.pipelineKey.trim()) {
    authenticatedPipeline = await verifyPipelineKey(app, issue.projectId, options.pipelineKey);
    if (!authenticatedPipeline) {
      throw new PodError('forbidden', 'The pipeline key is not valid for this project.');
    }
  }
  const channel: 'ci' | 'ui' = authenticatedPipeline ? 'ci' : 'ui';

  const kind = resolveKind(criterion, options.kind);
  const repoBefore = inspectRepo(options.cwd);
  const digestBefore = repoBefore ? workingTreeDigest(repoBefore.root) : null;
  const commitBefore = repoBefore?.head ?? undefined;
  if (authenticatedPipeline && (!commitBefore || !digestBefore)) {
    throw new PodError('invalid', 'Pipeline verification needs a Git checkout with a readable commit and working tree.');
  }
  const url = options.url?.trim() || null;

  if (kind === 'build' && !commitBefore && !url) {
    throw new PodError(
      'invalid',
      'Verifying a build needs a git commit (make an initial commit) or --url so the result is bound to a revision.',
    );
  }

  const proc = spawnSync(options.command[0], options.command.slice(1), {
    cwd: options.cwd,
    env: sanitizedChildEnv(options.env ?? process.env),
    encoding: 'utf8',
    maxBuffer: 10 * 1024 * 1024,
  });
  if (proc.error) {
    throw new PodError('invalid', `Could not run "${options.command[0]}": ${proc.error.message}`);
  }
  const exitCode = proc.status ?? (proc.signal ? 1 : 0);
  const output = tailOutput(proc.stdout ?? '', proc.stderr ?? '');

  const repoAfter = inspectRepo(options.cwd);
  const digestAfter = repoAfter ? workingTreeDigest(repoAfter.root) : null;
  if (authenticatedPipeline && (!repoAfter?.head || !digestAfter || repoAfter.root !== repoBefore?.root)) {
    throw new PodError('invalid', 'Could not confirm the original Git checkout after verification. Run the check again.');
  }
  const commit = repoAfter?.head ?? commitBefore;
  const headChangedDuringRun = Boolean(repoBefore?.head !== repoAfter?.head);
  const treeChangedDuringRun = Boolean(digestBefore !== null && digestAfter !== null && digestBefore !== digestAfter);
  const dirtyTree = Boolean(repoBefore?.dirty || repoAfter?.dirty || headChangedDuringRun || treeChangedDuringRun);

  let details: EvidenceDetails;
  let summary: string;
  const short = commit ? commit.slice(0, 7) : 'workspace';

  if (kind === 'test_run') {
    const parsed = parseTestCounts(output);
    if (exitCode === 0 && !parsed) {
      throw new PodError(
        'invalid',
        'The command exited 0, but UntilProven could not parse test counts from its output. Use a runner that reports counts (Vitest, Jest, pytest, unittest, node --test, cargo test) or verify as --kind build.',
      );
    }
    const finalPassed = parsed?.passed ?? 0;
    const finalFailed = exitCode !== 0 ? Math.max(1, parsed?.failed ?? 1) : (parsed?.failed ?? 0);
    // Deliberately omit `details.text` and `details.command` so private test names,
    // fixtures, command arguments and secrets never enter the shared store.
    details = sanitizeDetails({
      passed: finalPassed,
      failed: finalFailed,
      ...(parsed?.skipped ? { skipped: parsed.skipped } : {}),
      exitCode,
      ...(commit ? { commit } : {}),
      ...(repoAfter?.branch ? { branch: repoAfter.branch } : {}),
    });
    summary = `${authenticatedPipeline ? 'Pipeline-verified' : 'Locally verified'} test run on ${short}: ${finalPassed} passed, ${finalFailed} failed, exit ${exitCode}`;
  } else {
    const status = exitCode === 0 ? 'passed' : 'failed';
    details = sanitizeDetails({
      status,
      exitCode,
      ...(commit ? { commit } : {}),
      ...(repoAfter?.branch ? { branch: repoAfter.branch } : {}),
    });
    summary = `${authenticatedPipeline ? 'Pipeline-verified' : 'Locally verified'} build on ${short}: ${status}, exit ${exitCode}`;
  }

  const settings = await app.store.getSettings(issue.projectId);
  const previousPassed = kind === 'test_run' ? highestPassed(before.evidence, criterion.id, authenticatedPipeline ? ['ci'] : undefined) : null;
  const checks = runChecks({
    requiredKind: criterion.requiredKind,
    kind,
    summary,
    url,
    details,
    channel,
    pipelineOnly: settings.pipelineOnly,
    pipelineSays: authenticatedPipeline ? null : pipelineFailureFor(before.evidence, criterion.id, kind, commit),
    pipelineCommit: pipelineCommit(before.evidence),
    previousPassed,
  });
  if (dirtyTree) {
    const reason =
      headChangedDuringRun || treeChangedDuringRun
        ? 'Working tree or git HEAD changed while the verification command ran. Commit changes and re-verify on a clean tree.'
        : `Working tree had ${(repoAfter ?? repoBefore)!.changedCodeFiles.length} uncommitted code change${(repoAfter ?? repoBefore)!.changedCodeFiles.length === 1 ? '' : 's'} during verification. Commit changes and re-verify before closing.`;
    checks.push({ id: 'verify.dirty_tree', ok: true, note: reason });
  }

  const passedAll = checksPassed(checks);
  const countDropped = passedAll && checks.some((check) => check.id === 'test_run.count_dropped');
  const at = now();
  const evidence: Evidence = {
    id: newId(at),
    criterionId: criterion.id,
    issueId: issue.id,
    kind,
    summary,
    url,
    details,
    channel,
    actorAccountId: authenticatedPipeline ? null : options.actorAccountId,
    agentName: null,
    checks,
    checksPassed: passedAll,
    createdAt: at,
  };
  await app.store.insertEvidence(evidence);
  if (authenticatedPipeline) await app.store.markPipelineKeyUsed(issue.projectId, at);
  await app.store.insertEvent({
    id: newId(at),
    projectId: issue.projectId,
    issueId: issue.id,
    type: 'evidence.submitted',
    at,
    actorAccountId: authenticatedPipeline ? null : options.actorAccountId,
    channel,
    data: {
      evidenceId: evidence.id,
      criterionId: criterion.id,
      text: criterion.text,
      kind,
      checksPassed: evidence.checksPassed,
      ...(commit ? { commit } : {}),
      dirtyTree,
    },
  });

  let verdict: Verdict | null = null;
  if (!evidence.checksPassed) {
    if (authenticatedPipeline) {
      await turnAwayContradictedClaims(app, issue, criterion, evidence, before, now);
    }
  } else if (authenticatedPipeline) {
    if (countDropped && previousPassed !== null) {
      await holdEarlierCiRuns(app, issue, criterion, evidence, before, previousPassed, now);
    }
    if (settings.pipelineProves && !countDropped && !dirtyTree) {
      const verdictAt = now();
      verdict = {
        id: newId(verdictAt),
        evidenceId: evidence.id,
        criterionId: criterion.id,
        issueId: issue.id,
        decision: 'accepted',
        reason: commit
          ? `Verified by authenticated pipeline execution on commit ${commit.slice(0, 7)}.`
          : 'Verified by authenticated pipeline execution.',
        channel: 'ci',
        actorAccountId: null,
        independent: true,
        createdAt: verdictAt,
      };
      await app.store.insertVerdict(verdict);
      await app.store.insertEvent({
        id: newId(verdictAt),
        projectId: issue.projectId,
        issueId: issue.id,
        type: 'verdict.recorded',
        at: verdictAt,
        actorAccountId: null,
        channel: 'ci',
        data: {
          evidenceId: evidence.id,
          criterionId: criterion.id,
          text: criterion.text,
          decision: 'accepted',
          by: 'ci',
          independent: true,
          reason: verdict.reason,
        },
      });
    }
  }

  await settleAfterVerify(app, issue, before, authenticatedPipeline ? (commit ?? null) : null, settings.requireIndependent, now);
  return {
    issueKey: issue.key,
    criterion,
    evidence,
    verdict,
    exitCode,
    output,
    repo: repoAfter ?? repoBefore,
    dirtyTree,
    authenticatedPipeline,
  };
}

async function holdEarlierCiRuns(
  app: LocalApp,
  issue: IssueInfo,
  criterion: Criterion,
  rerun: Evidence,
  before: ContractBundle,
  previousPassed: number,
  now: () => number,
): Promise<void> {
  const commit = rerun.details.commit;
  if (!commit) return;
  for (const earlier of before.evidence) {
    if (earlier.criterionId !== criterion.id || earlier.channel !== 'ci' || earlier.kind !== rerun.kind) continue;
    if (!earlier.details.commit || !sameCommit(earlier.details.commit, commit)) continue;
    const standing = latestVerdict(earlier.id, before.verdicts);
    if (standing?.decision !== 'accepted' || standing.channel !== 'ci') continue;
    const at = now();
    const reason = `A rerun of the same commit (${commit.slice(0, 7)}) passed fewer tests (${rerun.details.passed} instead of ${previousPassed}), so this result waits for a person to review the rerun.`;
    await app.store.insertVerdict({
      id: newId(at),
      evidenceId: earlier.id,
      criterionId: criterion.id,
      issueId: issue.id,
      decision: 'rejected',
      reason,
      channel: 'ci',
      actorAccountId: null,
      independent: true,
      createdAt: at,
    });
    await app.store.insertEvent({
      id: newId(at),
      projectId: issue.projectId,
      issueId: issue.id,
      type: 'verdict.recorded',
      at,
      actorAccountId: null,
      channel: 'ci',
      data: {
        evidenceId: earlier.id,
        criterionId: criterion.id,
        text: criterion.text,
        decision: 'rejected',
        by: 'ci',
        independent: true,
        reason,
      },
    });
  }
}

async function turnAwayContradictedClaims(
  app: LocalApp,
  issue: IssueInfo,
  criterion: Criterion,
  failing: Evidence,
  before: ContractBundle,
  now: () => number,
): Promise<void> {
  const commit = failing.details.commit;
  if (!commit) return;
  for (const claim of before.evidence) {
    if (claim.criterionId !== criterion.id || claim.channel === 'ci' || claim.kind !== failing.kind || !claim.checksPassed) continue;
    if (!claim.details.commit || !sameCommit(claim.details.commit, commit)) continue;
    if (latestVerdict(claim.id, before.verdicts)?.decision === 'rejected') continue;
    const at = now();
    const reason = `Independent verification on commit ${commit.slice(0, 7)} failed: ${failedNote(failing)}`;
    await app.store.insertVerdict({
      id: newId(at),
      evidenceId: claim.id,
      criterionId: criterion.id,
      issueId: issue.id,
      decision: 'rejected',
      reason,
      channel: 'check',
      actorAccountId: null,
      independent: true,
      createdAt: at,
    });
    await app.store.insertEvent({
      id: newId(at),
      projectId: issue.projectId,
      issueId: issue.id,
      type: 'verdict.recorded',
      at,
      actorAccountId: null,
      channel: 'ci',
      data: {
        evidenceId: claim.id,
        criterionId: criterion.id,
        text: criterion.text,
        decision: 'rejected',
        by: 'check',
        independent: true,
        reason,
      },
    });
  }
}

async function settleAfterVerify(
  app: LocalApp,
  issue: IssueInfo,
  before: ContractBundle,
  commit: string | null,
  requireIndependent: boolean,
  now: () => number,
): Promise<void> {
  const after = await app.store.getBundle(issue.id);
  const was = summarize(before.criteria, before.evidence, before.verdicts, requireIndependent);
  const summary = summarize(after.criteria, after.evidence, after.verdicts, requireIndependent);
  if (commit && summary.stale > was.stale) {
    const at = now();
    await app.store.insertEvent({
      id: newId(at),
      projectId: issue.projectId,
      issueId: issue.id,
      type: 'proof.stale',
      at,
      actorAccountId: null,
      channel: 'ci',
      data: { commit, criteria: summary.stale },
    });
  }
  if (was.state !== 'proven' && summary.state === 'proven') {
    const at = now();
    await app.store.insertEvent({
      id: newId(at),
      projectId: issue.projectId,
      issueId: issue.id,
      type: 'proof.completed',
      at,
      actorAccountId: null,
      channel: 'ci',
      data: { total: summary.total },
    });
  } else if (was.state === 'proven' && summary.state !== 'proven') {
    const at = now();
    await app.store.insertEvent({
      id: newId(at),
      projectId: issue.projectId,
      issueId: issue.id,
      type: 'proof.reopened',
      at,
      actorAccountId: null,
      channel: 'ci',
      data: { proven: summary.proven, total: summary.total },
    });
  }
  await app.store.saveSummary(issue.id, summary, now());
}
