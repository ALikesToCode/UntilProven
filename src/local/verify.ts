import { spawnSync } from 'node:child_process';
import { createHash, timingSafeEqual } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { checksPassed, runChecks, sanitizeDetails } from '../core/checks';
import { PodError } from '../core/errors';
import { newId } from '../core/ids';
import { kindFor } from '../core/kinds';
import { failedNote, highestPassed, latestVerdict, pipelineCommit, pipelineFailureFor, sameCommit, summarize, unstableRun } from '../core/proof';
import { projectOfKey } from '../core/receipt';
import { Criterion, Evidence, EvidenceDetails, Verdict } from '../core/types';
import { IssueInfo } from '../jira/gateway';
import { ContractBundle, EventRow } from '../store/types';
import { LocalApp } from './app';
import { GitRepoState, inspectRepo, workingTreeDigest } from './git';
import { parseTestCounts } from './test-counts';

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
  repo: GitRepoState | null;
  dirtyTree: boolean;
  authenticatedPipeline: boolean;
}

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

function resolveKind(criterion: Criterion, requested?: 'test_run' | 'build'): 'test_run' | 'build' {
  if (requested) return requested;
  if (criterion.requiredKind === 'test_run' || criterion.requiredKind === 'build') return criterion.requiredKind;
  const inferred = kindFor(criterion.text);
  if (inferred === 'test_run' || inferred === 'build') return inferred;
  return 'build';
}

function verifyPipelineKey(storedHash: string | undefined, projectId: string, rawKey: string): boolean {
  const trimmed = rawKey.trim();
  const keyProject = projectOfKey(trimmed);
  const matched = sameHash(hashOf(trimmed), storedHash ?? hashOf(''));
  return Boolean(storedHash && keyProject === projectId && matched);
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
  const input = app.store.verificationInput(issue.id, issue.projectId);
  const { bundle: before, settings } = input;
  if (!before.contract) throw new PodError('invalid', `${issue.key} has no done contract yet, so there is nothing to verify.`);
  const criterion = before.criteria.find((c) => c.id === options.criterionId);
  if (!criterion) throw new PodError('not_found', "That criterion is not part of this task's contract.");
  if (!criterion.active) throw new PodError('invalid', 'That criterion was removed from the contract or replaced by a newer version.');

  let authenticatedPipeline = false;
  if (options.pipelineKey && options.pipelineKey.trim()) {
    authenticatedPipeline = verifyPipelineKey(input.keyHash, issue.projectId, options.pipelineKey);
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

  const repoAfter = inspectRepo(options.cwd);
  const digestAfter = repoAfter ? workingTreeDigest(repoAfter.root) : null;
  if (repoBefore?.root !== repoAfter?.root || (authenticatedPipeline && (!repoAfter?.head || !digestAfter))) {
    throw new PodError('invalid', 'Could not confirm the original Git checkout after verification. Run the check again.');
  }
  if (repoBefore?.head !== repoAfter?.head) {
    throw new PodError('invalid', 'Git HEAD changed during verification. Run the check again on the intended commit.');
  }
  const commit = commitBefore;
  const treeChangedDuringRun = digestBefore !== digestAfter;
  const dirtyTree = Boolean(repoBefore?.dirty || repoAfter?.dirty || treeChangedDuringRun);

  let details: EvidenceDetails;
  let summary: string;
  let runnerFailed = false;
  const short = commit ? commit.slice(0, 7) : 'workspace';

  if (kind === 'test_run') {
    const parsed = parseTestCounts([proc.stdout, proc.stderr].join('\n'));
    runnerFailed = Boolean(parsed?.runnerFailed);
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
    summary = `${authenticatedPipeline ? 'Pipeline' : 'Local'} test run on ${short}: ${finalPassed} passed, ${finalFailed} failed, exit ${exitCode}`;
  } else {
    const status = exitCode === 0 ? 'passed' : 'failed';
    details = sanitizeDetails({
      status,
      exitCode,
      ...(commit ? { commit } : {}),
      ...(repoAfter?.branch ? { branch: repoAfter.branch } : {}),
    });
    summary = `${authenticatedPipeline ? 'Pipeline' : 'Local'} build on ${short}: ${status}, exit ${exitCode}`;
  }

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
  if (runnerFailed) {
    checks.push({ id: 'verify.runner_failed', ok: false, note: 'The runner reported a suite failure, cancellation or incomplete summary.' });
  }
  if (dirtyTree) {
    const reason =
      treeChangedDuringRun
        ? 'Working tree changed while the verification command ran. Commit changes and re-verify on a clean tree.'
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
  const submitted: EventRow = {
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
  };

  const cleanPipeline = authenticatedPipeline && !dirtyTree;
  const decisions = cleanPipeline
    ? pipelineDecisions(evidence, before, settings.pipelineProves, countDropped ? previousPassed : null, now)
    : [];
  const verdict = decisions.find((decision) => decision.evidenceId === evidence.id) ?? null;
  const events = decisions.map((decision) => verdictEvent(issue.projectId, criterion, decision));
  if (!isDeepStrictEqual(issue, await app.work.getIssue(issue.key))) {
    throw new PodError('invalid', 'The task changed during verification. Review the requirements and run the check again.');
  }
  app.store.recordVerification(input, evidence, decisions, [submitted, ...events]);

  await settleAfterVerify(app, issue, before, cleanPipeline ? (commit ?? null) : null, settings.requireIndependent, now);
  return {
    issueKey: issue.key,
    criterion,
    evidence,
    verdict,
    exitCode,
    repo: repoAfter ?? repoBefore,
    dirtyTree,
    authenticatedPipeline,
  };
}

function pipelineDecisions(
  run: Evidence,
  before: ContractBundle,
  mayApprove: boolean,
  droppedFrom: number | null,
  now: () => number,
): Verdict[] {
  const commit = run.details.commit;
  function decide(item: Evidence, decision: Verdict['decision'], channel: 'ci' | 'check', reason: string): Verdict {
    const at = now();
    return {
      id: newId(at),
      evidenceId: item.id,
      criterionId: item.criterionId,
      issueId: item.issueId,
      decision,
      reason,
      channel,
      actorAccountId: null,
      independent: true,
      createdAt: at,
    };
  }
  if (run.checksPassed && droppedFrom === null) {
    const reason = commit
      ? `Verified by authenticated pipeline execution on commit ${commit.slice(0, 7)}.`
      : 'Verified by authenticated pipeline execution.';
    return mayApprove ? [decide(run, 'accepted', 'ci', reason)] : [];
  }
  if (!commit) return [];
  const decisions: Verdict[] = [];
  for (const prior of before.evidence) {
    if (prior.criterionId !== run.criterionId || prior.kind !== run.kind || unstableRun(prior)) continue;
    if (!prior.details.commit || !sameCommit(prior.details.commit, commit)) continue;
    const standing = latestVerdict(prior.id, before.verdicts);
    if (run.checksPassed) {
      if (prior.channel !== 'ci' || standing?.decision !== 'accepted' || standing.channel !== 'ci') continue;
      const reason = `A rerun of the same commit (${commit.slice(0, 7)}) passed fewer tests (${run.details.passed} instead of ${droppedFrom}), so this result waits for a person to review the rerun.`;
      decisions.push(decide(prior, 'rejected', 'ci', reason));
    } else {
      if (prior.channel === 'ci' || !prior.checksPassed || standing?.decision === 'rejected') continue;
      const reason = `Independent verification on commit ${commit.slice(0, 7)} failed: ${failedNote(run)}`;
      decisions.push(decide(prior, 'rejected', 'check', reason));
    }
  }
  return decisions;
}

function verdictEvent(projectId: string, criterion: Criterion, verdict: Verdict): EventRow {
  return {
    id: newId(verdict.createdAt),
    projectId,
    issueId: verdict.issueId,
    type: 'verdict.recorded',
    at: verdict.createdAt,
    actorAccountId: null,
    channel: 'ci',
    data: {
      evidenceId: verdict.evidenceId,
      criterionId: criterion.id,
      text: criterion.text,
      decision: verdict.decision,
      by: verdict.channel,
      independent: true,
      reason: verdict.reason,
    },
  };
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
