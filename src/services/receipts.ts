import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { checksPassed, runChecks } from '../core/checks';
import { PodError } from '../core/errors';
import { newId } from '../core/ids';
import { kindFor } from '../core/kinds';
import { failedNote, highestPassed, isStale, latestVerdict, pipelineCommit, sameCommit, summarize, unstableRun } from '../core/proof';
import { Receipt, formatPipelineKey, parseReceipt, projectOfKey } from '../core/receipt';
import { Criterion, Evidence, ProjectSettings, Verdict } from '../core/types';
import { IssueInfo, JiraGateway } from '../jira/gateway';
import { ContractBundle, ContractStore } from '../store/types';
import { requireAdmin } from './project';
import { saveProof } from './proof-sync';

/**
 * What happened to a receipt. A static web trigger can only answer with one of a fixed
 * set of responses, so every outcome a pipeline can act on has a name here.
 */
export type ReceiptOutcome =
  /** Stored, and the result passes. */
  | 'recorded'
  /** Stored, and the result does not pass: failed tests or a failed build. */
  | 'recorded_failing'
  /** The same result for the same commit was already stored. */
  | 'duplicate'
  /** No key, a key for no project, or a key that has been replaced. */
  | 'unauthorized'
  /** Not a receipt. */
  | 'invalid'
  /** None of the named work items is in the key's project, or none has a done contract. */
  | 'no_work_item'
  /** The contract has no criterion that asks for this kind of evidence. */
  | 'no_criterion';

export interface ReceiptResult {
  outcome: ReceiptOutcome;
  /** For the log and the tests. Never sent back to the caller. */
  note: string;
  /** The work items the receipt was stored on. */
  issueKeys: string[];
}

export interface PipelineKeyStatus {
  exists: boolean;
  createdAt: number | null;
  createdBy: string | null;
  lastUsedAt: number | null;
}

/** The criterion id of a receipt kept only for its commit. No criterion has it. */
export const NO_CRITERION = '-';

const hashOf = (key: string): string => createHash('sha256').update(key, 'utf8').digest('hex');

function sameHash(a: string, b: string): boolean {
  const left = Buffer.from(a, 'utf8');
  const right = Buffer.from(b, 'utf8');
  return left.length === right.length && timingSafeEqual(left, right);
}

/**
 * Takes results straight from a project's pipeline.
 *
 * Everything else an agent can influence reaches the app as the agent's own words. A
 * receipt does not: it is sent by the pipeline with a key that only the project's
 * admins and its pipeline hold. So a receipt can prove a criterion with no person in
 * between, and a receipt for a newer commit turns the proof of an older one stale.
 */
export class ReceiptService {
  private readonly now: () => number;

  constructor(
    private readonly store: ContractStore,
    private readonly jira: JiraGateway,
    now?: () => number,
  ) {
    this.now = now ?? (() => Date.now());
  }

  /** Makes a new key for the project and returns it. It is shown once: only its hash is stored. */
  async createKey(projectId: string, actorAccountId: string | null): Promise<string> {
    const project = await this.adminProject(projectId, "create the pipeline's key");
    const now = this.now();
    const key = formatPipelineKey(project.id, randomBytes(24).toString('hex'));
    const before = await this.store.getPipelineKey(project.id);
    await this.store.savePipelineKey({ projectId: project.id, hash: hashOf(key), createdBy: actorAccountId, createdAt: now, lastUsedAt: null });
    await this.event(project.id, null, before ? 'pipeline.key_replaced' : 'pipeline.key_created', actorAccountId, 'ui', {});
    return key;
  }

  /** Removes the project's key, so no pipeline can report until a new one is made. */
  async revokeKey(projectId: string, actorAccountId: string | null): Promise<void> {
    const project = await this.adminProject(projectId, "remove the pipeline's key");
    if (!(await this.store.getPipelineKey(project.id))) return;
    await this.store.deletePipelineKey(project.id);
    await this.event(project.id, null, 'pipeline.key_removed', actorAccountId, 'ui', {});
  }

  async keyStatus(projectId: string): Promise<PipelineKeyStatus> {
    const key = await this.store.getPipelineKey(projectId);
    return { exists: key !== null, createdAt: key?.createdAt ?? null, createdBy: key?.createdBy ?? null, lastUsedAt: key?.lastUsedAt ?? null };
  }

  /** A receipt arrived from outside. `key` is what the caller sent as its key, `body` the raw request body. */
  async accept(key: string | null, body: string): Promise<ReceiptResult> {
    const none = (outcome: ReceiptOutcome, note: string): ReceiptResult => ({ outcome, note, issueKeys: [] });
    const projectId = key ? projectOfKey(key) : null;
    if (!key || !projectId) return none('unauthorized', 'No pipeline key in the request.');
    const stored = await this.store.getPipelineKey(projectId);
    // Compared even when the project has no key, so a wrong project and a wrong key take the same path.
    if (!sameHash(hashOf(key.trim()), stored?.hash ?? hashOf('')) || !stored) {
      return none('unauthorized', `The key is not the current key of project ${projectId}.`);
    }
    const receipt = parseReceipt(body);
    if (typeof receipt === 'string') return none('invalid', receipt);

    const settings = await this.store.getSettings(projectId);
    const results: ReceiptOutcome[] = [];
    const storedOn: string[] = [];
    for (const issueKey of receipt.issueKeys) {
      const issue = await this.jira.getIssue(issueKey, 'app');
      // A key speaks for one project. A receipt that names a work item elsewhere is ignored, not an error.
      if (!issue || issue.projectId !== projectId) continue;
      const outcome = await this.storeOn(issue, receipt, settings);
      results.push(outcome);
      if (outcome === 'recorded' || outcome === 'recorded_failing') storedOn.push(issue.key);
    }
    await this.store.markPipelineKeyUsed(projectId, this.now());

    const pick = (outcome: ReceiptOutcome, note: string): ReceiptResult => ({ outcome, note, issueKeys: storedOn });
    if (results.includes('recorded_failing')) return pick('recorded_failing', `Stored a result that does not pass on ${storedOn.join(', ')}.`);
    if (results.includes('recorded')) return pick('recorded', `Stored on ${storedOn.join(', ')}.`);
    if (results.includes('duplicate')) return pick('duplicate', 'This result was already stored.');
    if (results.includes('no_criterion')) return pick('no_criterion', `No criterion asks for ${receipt.kind === 'build' ? 'a build' : 'a test run'}.`);
    return pick('no_work_item', 'None of the named work items is in this project with a done contract.');
  }

  /**
   * Stores a simulated result on a work item the app made as sample data, the way a
   * receipt from a pipeline is stored. No key is asked for, and that is why this takes
   * sample work items only: on any other work item the key is the whole point.
   */
  async acceptSample(issue: IssueInfo, body: string): Promise<ReceiptOutcome> {
    const samples = await this.store.listSampleIssues(issue.projectId);
    if (!samples.some((sample) => sample.issueId === issue.id)) {
      throw new PodError('forbidden', 'Only a sample work item takes a simulated pipeline result.');
    }
    const receipt = parseReceipt(body);
    if (typeof receipt === 'string') throw new PodError('invalid', receipt);
    return this.storeOn(issue, receipt, await this.store.getSettings(issue.projectId));
  }

  private async storeOn(issue: IssueInfo, receipt: Receipt, settings: ProjectSettings): Promise<ReceiptOutcome> {
    const before = await this.store.getBundle(issue.id);
    if (!before.contract) return 'no_work_item';
    // A criterion that takes any evidence is the pipeline's too when its wording asks for
    // this kind: "All unit tests pass" is about a test run whether or not someone set the field.
    const criteria = before.criteria.filter(
      (c) => c.active && (c.requiredKind === receipt.kind || (c.requiredKind === 'any' && kindFor(c.text) === receipt.kind)),
    );
    const matchesReceipt = (e: Evidence) =>
      e.channel === 'ci' && e.kind === receipt.kind && !unstableRun(e) && isDeepStrictEqual(e.details, receipt.details);
    const prior = receipt.details.run ? before.evidence.find(matchesReceipt) : undefined;
    if (criteria.length === 0) {
      if (!prior) await this.noteCommit(issue, receipt, before, settings);
      return 'no_criterion';
    }

    let stored = false;
    let passing = true;
    for (const criterion of criteria) {
      const own = before.evidence.filter((e) => e.criterionId === criterion.id && !unstableRun(e));
      // A retry can finish delivery to an existing criterion. It cannot prove a
      // requirement added after the run or change a verdict on that execution.
      if (prior && (criterion.createdAt >= prior.createdAt || own.some(matchesReceipt))) continue;
      const previousPassed = receipt.kind === 'test_run' ? highestPassed(before.evidence, criterion.id, ['ci']) : null;
      const checks = runChecks({
        requiredKind: criterion.requiredKind,
        kind: receipt.kind,
        summary: receipt.summary,
        url: receipt.url,
        details: receipt.details,
        channel: 'ci',
        previousPassed,
      });
      const incomingChecksPassed = checksPassed(checks);
      const countDropped = incomingChecksPassed && checks.some((check) => check.id === 'test_run.count_dropped');
      const currentCommit = pipelineCommit(before.evidence);
      const hasStandingCiPass =
        !receipt.details.run &&
        receipt.kind === 'test_run' &&
        typeof receipt.details.passed === 'number' &&
        own.some((e) => {
          if (e.channel !== 'ci' || e.kind !== receipt.kind || !e.checksPassed) return false;
          if (isStale(e, currentCommit)) return false;
          if (!e.details.commit || !sameCommit(e.details.commit, receipt.details.commit)) return false;
          if (typeof e.details.passed !== 'number' || e.details.passed <= receipt.details.passed!) return false;
          const standing = latestVerdict(e.id, before.verdicts);
          return standing?.decision === 'accepted' && standing.channel === 'ci';
        });
      // Without a run id identical counts can be a genuine recovery or a fresh drop.
      const duplicate = !receipt.details.run && own.some((e) => {
        if (!matchesReceipt(e)) return false;
        if (isStale(e, currentCommit)) return true;
        const standing = latestVerdict(e.id, before.verdicts);
        if (standing?.decision === 'rejected' && standing.channel === 'ci') return false;
        if (
          hasStandingCiPass &&
          countDropped &&
          (standing?.decision === 'rejected' || (standing?.decision === 'accepted' && standing.channel === 'ci'))
        ) {
          return false;
        }
        return true;
      });
      if (duplicate) continue;
      const now = this.now();
      const evidence: Evidence = {
        id: newId(now),
        criterionId: criterion.id,
        issueId: issue.id,
        kind: receipt.kind,
        summary: receipt.summary,
        url: receipt.url,
        details: receipt.details,
        channel: 'ci',
        actorAccountId: null,
        agentName: null,
        checks,
        checksPassed: incomingChecksPassed,
        createdAt: now,
      };
      await this.store.insertEvidence(evidence, issue.projectId);
      await this.event(issue.projectId, issue.id, 'evidence.submitted', null, 'ci', {
        evidenceId: evidence.id,
        criterionId: criterion.id,
        text: criterion.text,
        kind: receipt.kind,
        checksPassed: evidence.checksPassed,
        commit: receipt.details.commit,
      });
      stored = true;
      if (!evidence.checksPassed) {
        passing = false;
        await this.turnAwayClaims(issue, criterion, evidence, before);
        continue;
      }
      if (countDropped && previousPassed !== null) await this.holdEarlierRuns(issue, criterion, evidence, before, previousPassed);
      if (!countDropped && receipt.kind === 'test_run') await this.supersedeHeldDrops(issue, criterion, evidence, before);
      if (!settings.pipelineProves || countDropped) continue;
      const verdict: Verdict = {
        id: newId(now),
        evidenceId: evidence.id,
        criterionId: criterion.id,
        issueId: issue.id,
        decision: 'accepted',
        reason: `Reported by the project's pipeline for commit ${receipt.details.commit.slice(0, 7)}.`,
        channel: 'ci',
        actorAccountId: null,
        independent: true,
        createdAt: now,
      };
      await this.store.insertVerdict(verdict, issue.projectId);
      await this.event(issue.projectId, issue.id, 'verdict.recorded', null, 'ci', {
        evidenceId: evidence.id,
        criterionId: criterion.id,
        text: criterion.text,
        decision: 'accepted',
        by: 'ci',
        independent: true,
        reason: verdict.reason,
      });
    }
    if (!stored) return 'duplicate';

    await this.settle(issue, before, receipt.details.commit, settings);
    return passing ? 'recorded' : 'recorded_failing';
  }

  /**
   * A rerun of a commit passed fewer tests than before. The newest run of a commit is the
   * pipeline's word on it, so the acceptance the pipeline gave an earlier run of the same
   * commit no longer stands, and the rerun waits for a person. Acceptances a person gave
   * are left alone: that person reviewed what they accepted.
   */
  private async holdEarlierRuns(
    issue: IssueInfo,
    criterion: Criterion,
    rerun: Evidence,
    before: ContractBundle,
    previousPassed: number,
  ): Promise<void> {
    const commit = rerun.details.commit ?? '';
    for (const earlier of before.evidence) {
      if (earlier.criterionId !== criterion.id || earlier.channel !== 'ci' || earlier.kind !== rerun.kind || unstableRun(earlier)) continue;
      if (!earlier.details.commit || !sameCommit(earlier.details.commit, commit)) continue;
      const standing = latestVerdict(earlier.id, before.verdicts);
      if (standing?.decision !== 'accepted' || standing.channel !== 'ci') continue;
      const now = this.now();
      const reason = `A rerun of the same commit (${commit.slice(0, 7)}) passed fewer tests (${rerun.details.passed} instead of ${previousPassed}), so this result waits for a person to review the rerun.`;
      await this.store.insertVerdict(
        {
          id: newId(now),
          evidenceId: earlier.id,
          criterionId: criterion.id,
          issueId: issue.id,
          decision: 'rejected',
          reason,
          channel: 'ci',
          actorAccountId: null,
          independent: true,
          createdAt: now,
        },
        issue.projectId,
      );
      await this.event(issue.projectId, issue.id, 'verdict.recorded', null, 'ci', {
        evidenceId: earlier.id,
        criterionId: criterion.id,
        text: criterion.text,
        decision: 'rejected',
        by: 'ci',
        independent: true,
        reason,
      });
    }
  }

  /**
   * A later rerun of the same commit passed without a test-count drop, superseding any
   * earlier dropped-count rerun that was still waiting for review. Leaves runs with a
   * person's or verifier's verdict alone.
   */
  private async supersedeHeldDrops(
    issue: IssueInfo,
    criterion: Criterion,
    restored: Evidence,
    before: ContractBundle,
  ): Promise<void> {
    const commit = restored.details.commit ?? '';
    for (const earlier of before.evidence) {
      if (earlier.criterionId !== criterion.id || earlier.channel !== 'ci' || earlier.kind !== restored.kind || !earlier.checksPassed || unstableRun(earlier)) continue;
      if (!earlier.details.commit || !sameCommit(earlier.details.commit, commit)) continue;
      if (!earlier.checks.some((check) => check.id === 'test_run.count_dropped')) continue;
      if (latestVerdict(earlier.id, before.verdicts) !== null) continue;
      const now = this.now();
      const reason = `Superseded by a later rerun of commit ${commit.slice(0, 7)} that passed ${restored.details.passed} tests.`;
      await this.store.insertVerdict(
        {
          id: newId(now),
          evidenceId: earlier.id,
          criterionId: criterion.id,
          issueId: issue.id,
          decision: 'rejected',
          reason,
          channel: 'ci',
          actorAccountId: null,
          independent: true,
          createdAt: now,
        },
        issue.projectId,
      );
      await this.event(issue.projectId, issue.id, 'verdict.recorded', null, 'ci', {
        evidenceId: earlier.id,
        criterionId: criterion.id,
        text: criterion.text,
        decision: 'rejected',
        by: 'ci',
        independent: true,
        reason,
      });
    }
  }

  /**
   * The pipeline ran a commit and it does not pass. Whatever an agent or a person said
   * about the same commit for the same criterion is turned away, with the pipeline's
   * result as the reason. Nobody has to notice the contradiction first.
   */
  private async turnAwayClaims(issue: IssueInfo, criterion: Criterion, failing: Evidence, before: ContractBundle): Promise<void> {
    const commit = failing.details.commit ?? '';
    for (const claim of before.evidence) {
      if (claim.criterionId !== criterion.id || claim.channel === 'ci' || claim.kind !== failing.kind || !claim.checksPassed || unstableRun(claim)) continue;
      if (!claim.details.commit || !sameCommit(claim.details.commit, commit)) continue;
      if (latestVerdict(claim.id, before.verdicts)?.decision === 'rejected') continue;
      const now = this.now();
      const reason = `The project's pipeline reported on the same commit (${commit.slice(0, 7)}), and its result does not pass: ${failedNote(failing)}`;
      await this.store.insertVerdict(
        {
          id: newId(now),
          evidenceId: claim.id,
          criterionId: criterion.id,
          issueId: issue.id,
          decision: 'rejected',
          reason,
          channel: 'check',
          actorAccountId: null,
          independent: true,
          createdAt: now,
        },
        issue.projectId,
      );
      await this.event(issue.projectId, issue.id, 'verdict.recorded', null, 'ci', {
        evidenceId: claim.id,
        criterionId: criterion.id,
        text: criterion.text,
        decision: 'rejected',
        by: 'check',
        independent: true,
        reason,
      });
    }
  }

  /**
   * A receipt that no criterion asks for still says which commit the work is at. It is
   * kept as evidence that belongs to no criterion: it can prove nothing, and it moves the
   * commit, so proof of an earlier commit goes stale.
   */
  private async noteCommit(issue: IssueInfo, receipt: Receipt, before: ContractBundle, settings: ProjectSettings): Promise<void> {
    if (before.evidence.some((e) => e.criterionId === NO_CRITERION && e.kind === receipt.kind && isDeepStrictEqual(e.details, receipt.details))) return;
    const now = this.now();
    await this.store.insertEvidence(
      {
        id: newId(now),
        criterionId: NO_CRITERION,
        issueId: issue.id,
        kind: receipt.kind,
        summary: receipt.summary,
        url: receipt.url,
        details: receipt.details,
        channel: 'ci',
        actorAccountId: null,
        agentName: null,
        checks: [],
        checksPassed: false,
        createdAt: now,
      },
      issue.projectId,
    );
    await this.settle(issue, before, receipt.details.commit, settings);
  }

  /** Stores the summary after a receipt, with the events for proof that went stale, was completed or was reopened. */
  private async settle(issue: IssueInfo, before: ContractBundle, commit: string, settings: ProjectSettings): Promise<void> {
    const after = await this.store.getBundle(issue.id);
    const was = summarize(before.criteria, before.evidence, before.verdicts, settings.requireIndependent);
    const summary = summarize(after.criteria, after.evidence, after.verdicts, settings.requireIndependent);
    if (summary.stale > was.stale) {
      await this.event(issue.projectId, issue.id, 'proof.stale', null, 'ci', { commit, criteria: summary.stale });
    }
    if (was.state !== 'proven' && summary.state === 'proven') {
      await this.event(issue.projectId, issue.id, 'proof.completed', null, 'ci', { total: summary.total });
    } else if (was.state === 'proven' && summary.state !== 'proven') {
      await this.event(issue.projectId, issue.id, 'proof.reopened', null, 'ci', { proven: summary.proven, total: summary.total });
    }
    await saveProof(this.store, this.jira, issue, summary, this.now());
  }

  private async adminProject(projectId: string, what: string) {
    const id = typeof projectId === 'string' ? projectId.trim() : '';
    const project = /^[A-Za-z0-9]{1,32}$/.test(id) ? await this.jira.getProject(id, 'user') : null;
    if (!project) throw new PodError('not_found', 'This project does not exist, or you do not have access to it.');
    await requireAdmin(this.jira, project, what);
    return project;
  }

  private event(
    projectId: string,
    issueId: string | null,
    type: string,
    actorAccountId: string | null,
    channel: string,
    data: Record<string, unknown>,
  ): Promise<void> {
    const at = this.now();
    return this.store.insertEvent({ id: newId(at), projectId, issueId, type, at, actorAccountId, channel, data });
  }
}
