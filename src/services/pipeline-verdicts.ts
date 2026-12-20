import { newId } from '../core/ids';
import { failedNote, latestVerdict, sameCommit, unstableRun } from '../core/proof';
import { Criterion, Evidence, Verdict } from '../core/types';
import { ContractBundle, EventRow } from '../store/types';

interface PipelineReview {
  source: 'receipt' | 'verification';
  mayApprove: boolean;
  droppedFrom: number | null;
  now: () => number;
}

function decide(item: Evidence, decision: Verdict['decision'], channel: 'ci' | 'check', reason: string, at: number): Verdict {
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

/** A reported result and a locally executed pipeline run have the same effect on earlier proof. */
export function pipelineDecisions(run: Evidence, before: ContractBundle, review: PipelineReview): Verdict[] {
  const commit = run.details.commit;
  if (!commit || run.channel !== 'ci' || unstableRun(run)) return [];
  const short = commit.slice(0, 7);
  const { source, mayApprove, droppedFrom, now } = review;
  const decisions: Verdict[] = [];
  for (const prior of before.evidence) {
    if (prior.issueId !== run.issueId || prior.criterionId !== run.criterionId || prior.kind !== run.kind) continue;
    if (!prior.checksPassed || unstableRun(prior) || !prior.details.commit || !sameCommit(prior.details.commit, commit)) continue;
    const standing = latestVerdict(prior.id, before.verdicts);
    if (!run.checksPassed) {
      if (prior.channel === 'ci' || standing?.decision === 'rejected') continue;
      const reason = source === 'receipt'
        ? `The project's pipeline reported on the same commit (${short}), and its result does not pass: ${failedNote(run)}`
        : `Independent verification on commit ${short} failed: ${failedNote(run)}`;
      decisions.push(decide(prior, 'rejected', 'check', reason, now()));
      continue;
    }
    if (run.kind !== 'test_run' || prior.channel !== 'ci') continue;
    // Only the pipeline's own approvals are withdrawn on a drop. Recovery
    // clears pending drops and leaves a reviewer's decision in place.
    if (droppedFrom !== null) {
      if (standing?.decision !== 'accepted' || standing.channel !== 'ci') continue;
      const reason = `A rerun of the same commit (${short}) passed fewer tests (${run.details.passed} instead of ${droppedFrom}), so this result waits for a person to review the rerun.`;
      decisions.push(decide(prior, 'rejected', 'ci', reason, now()));
    } else if (!standing && prior.checks.some(check => check.id === 'test_run.count_dropped')) {
      const reason = `Superseded by a later rerun of commit ${short} that passed ${run.details.passed} tests.`;
      decisions.push(decide(prior, 'rejected', 'ci', reason, now()));
    }
  }
  if (run.checksPassed && droppedFrom === null && mayApprove) {
    const reason = source === 'receipt'
      ? `Reported by the project's pipeline for commit ${short}.`
      : `Verified by authenticated pipeline execution on commit ${short}.`;
    decisions.push(decide(run, 'accepted', 'ci', reason, now()));
  }
  return decisions;
}

export function verdictEvent(projectId: string, criterion: Criterion, verdict: Verdict): EventRow {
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
