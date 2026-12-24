import { WARNING_CHECK_IDS } from '../core/checks';
import { countReviewNote, pipelineComparisonNote, unstableRun } from '../core/proof';
import { ContractView, CriterionView, EvidenceView } from '../services/view';
import { AuditReport } from './audit';
import { GitRepoState, inspectEvidenceGit } from './git';

/** Terminal formatting and help text for the local command line. */

export function usageText(version: string): string {
  return `UntilProven ${version}: a guard for work handed to AI agents.

Usage: untilproven <command> [options]

See it first
  demo                              An agent says "done" five times and the gate answers.
                                    Needs no folder and no account

Set up and write work
  init                              Create the .untilproven folder here
  new "<summary>" [-c "<criterion>"]...  [--project KEY] [--assignee NAME]
                                    Create a task file with its acceptance criteria
  list                              Every task and where its proof stands
  show KEY                          The contract of a task, with evidence and ids

Hold the contract (a person)
  start KEY                         Create the contract from the task's criteria
  criterion KEY "<text>" [--needs KIND] [--replace ID]
                                    Add or replace a criterion. A change needs new proof
  criterion KEY --retire ID         Retire a criterion removed from the task file
  attest KEY CRITERION_ID "<statement>" [--sign-key PATH]
                                    Give your word for a criterion
  settings PROJECT [--gate off|warn|bounce] [--independent on|off] [--require-contract on|off]
                   [--pipeline-only on|off] [--pipeline-proves on|off]
  pipeline-key PROJECT create|status|revoke
                                    Manage the project's pipeline receipt key
  keygen --out PATH [--pub PATH] [--name NAME]
                                    Create an Ed25519 signing keypair for reviewer verdicts

Review and verify evidence (a person or pipeline)
  isolate --allow PATH [--allow PATH] [--commit SHA] -- <cmd...>
                                    Run selected Git files offline on Linux and return JSON without recording proof
  challenge --allow PATH [--allow PATH] [--commit SHA] --expect FILE --solution PATH=FILE -- <cmd...>
                                    Test an objection: the work fails the case and a separate solution passes it
  review [KEY] [--base REF]         Evidence that waits for a verdict, with git checks
  verify KEY CRITERION_ID [--kind test_run|build] [--url URL] [--key PIPELINE_KEY] [--sign-key PATH] -- <cmd...>
                                    Run a check command independently without saving raw output or args
  receipt [--key KEY] --file PATH   Ingest a pipeline receipt JSON using the project's pipeline key
  accept EVIDENCE_ID [--reason "<why>"] [--sign-key PATH]
  reject EVIDENCE_ID --reason "<why>" [--sign-key PATH]

Hold the gate and audit
  move KEY todo|in-progress|done    Change the status under the project's gate policy
  move KEY done [--audit] [--verify-git] [--trusted-keys PATH]
                                    Run the requested checks before closing
  gate KEY... | --all | --closed | --in-progress [--audit] [--verify-git] [--trusted-keys PATH]
                                    Exit 0 when proven, 1 when not, 2 on an error
  gate ... --hook                   Exit 2 for missing evidence or failed integrity checks.
                                    The default hook lets the agent stop for human review.
  audit [KEY...] [--base REF] [--verify-git] [--trusted-keys PATH]
                                    Check store integrity, signatures, task drift, and git commits
  meter PROJECT [--days 7|14|30]    Is the project climbing, busy or stalled

For the agent
  mcp                               Serve the agent's five tools over stdio

Options for every command
  --dir PATH    The .untilproven folder. Default: $UNTILPROVEN_DIR, else the nearest one at or above here
  --as NAME     Who you are. Default: $UNTILPROVEN_USER (or $POD_USER), then your login name
  --json        Print JSON where the command has a JSON form
`;
}

const STANDING: Record<EvidenceView['standing'], string> = {
  failed_checks: 'failed its checks',
  stale: 'about an earlier commit',
  pending: 'waits for a review',
  accepted: 'accepted',
  self_accepted: 'accepted by its submitter',
  rejected: 'rejected',
};

const STATE: Record<CriterionView['state'], string> = {
  unproven: 'no evidence',
  submitted: 'waits for a review',
  proven: 'PROVEN',
  rejected: 'evidence turned away',
};

export function evidenceSource(evidence: EvidenceView): string {
  if (evidence.channel === 'ci') {
    if (unstableRun(evidence)) return 'pipeline [changed checkout, review only]';
    return 'pipeline [reported result]';
  }
  if (evidence.channel === 'agent') {
    return `agent ${evidence.agentName ?? 'unnamed'} for ${evidence.actorAccountId ?? 'nobody'} [self-reported claim]`;
  }
  if (evidence.channel === 'sample') return 'sample data';
  return `${evidence.actorAccountId ?? 'unknown'} [local submission]`;
}

export function evidenceLines(
  evidence: EvidenceView,
  options: { criterionEvidence?: EvidenceView[]; repo?: GitRepoState | null; signedKeyId?: string | null } = {},
): string[] {
  const details = evidence.details;
  const lines = [`    ${evidence.id}  ${evidence.kind}, ${STANDING[evidence.standing]}, from ${evidenceSource(evidence)}`, `      ${evidence.summary}`];
  if (details.passed !== undefined || details.failed !== undefined) {
    const counts = [`${details.passed ?? '?'} passed`, `${details.failed ?? '?'} failed`];
    if (details.skipped !== undefined) counts.push(`${details.skipped} skipped`);
    lines.push(`      ${counts.join(', ')}`);
  }
  if (details.status) lines.push(`      status: ${details.status}`);
  if (details.exitCode !== undefined) lines.push(`      exit code: ${details.exitCode}`);
  if (details.command) lines.push(`      command: ${details.command}`);
  if (details.commit) lines.push(`      commit: ${details.commit}`);
  if (evidence.url) lines.push(`      ${evidence.url}`);
  if (details.text) lines.push(...details.text.split('\n').map((line) => `      | ${line}`));
  for (const check of evidence.checks.filter((c) => !c.ok)) lines.push(`      check failed: ${check.note}`);
  for (const check of evidence.checks.filter((c) => c.ok && WARNING_CHECK_IDS.has(c.id))) lines.push(`      warning: ${check.note}`);
  const reviewNote = evidence.canAccept && countReviewNote(evidence);
  if (reviewNote) lines.push(`      ${reviewNote}`);
  if (options.criterionEvidence) {
    const note = pipelineComparisonNote(options.criterionEvidence, evidence);
    if (note) lines.push(`      pipeline: ${note}`);
  }
  if (options.repo && (evidence.standing === 'pending' || evidence.standing === 'accepted' || evidence.standing === 'self_accepted')) {
    for (const finding of inspectEvidenceGit(options.repo, evidence)) {
      lines.push(`      git ${finding.severity}: ${finding.note}`);
    }
  }
  if (evidence.verdict) {
    const signed = options.signedKeyId ? ` [signature on file for ${options.signedKeyId}, trust unchecked]` : '';
    lines.push(`      ${evidence.verdict.decision} by ${evidence.verdict.actorAccountId ?? evidence.verdict.channel}${signed}: ${evidence.verdict.reason}`);
  }
  return lines;
}

export function contractLines(
  view: ContractView,
  options: { repo?: GitRepoState | null; signedByEvidenceId?: Map<string, string> } = {},
): string[] {
  const lines = [`${view.issue.key}  ${view.issue.summary}  [${view.issue.statusName}]`];
  if (!view.exists) {
    lines.push('  No done contract yet.');
    for (const s of view.suggestions) lines.push(`  would add: ${s.text}`);
    if (view.suggestions.length > 0) lines.push(`  Run: untilproven start ${view.issue.key}`);
    return lines;
  }
  lines.push(`  ${view.summary.proven} of ${view.summary.total} criteria proven. Project gate: ${view.gate.pass ? 'PASS' : 'NO'}. ${view.gate.reason}`);
  for (const criterion of view.criteria) {
    const needs = criterion.requiredKind === 'any' ? '' : `  (needs ${criterion.requiredKind})`;
    lines.push(`  ${criterion.id}  ${STATE[criterion.state]}: ${criterion.text}${needs}`);
    for (const evidence of criterion.evidence) {
      lines.push(
        ...evidenceLines(evidence, {
          criterionEvidence: criterion.evidence,
          repo: options.repo,
          signedKeyId: options.signedByEvidenceId?.get(evidence.id) ?? null,
        }),
      );
    }
  }
  return lines;
}

export function formatAuditLines(report: AuditReport): string[] {
  const lines: string[] = [];
  if (report.git) {
    const head = report.git.head ? report.git.head.slice(0, 7) : 'none';
    const state = report.git.dirty ? `${report.git.changedCodeFiles.length} uncommitted code change(s)` : 'clean working tree';
    lines.push(`Git: HEAD ${head}${report.git.branch ? ` (${report.git.branch})` : ''}, ${state}.`);
    if (report.git.testFilesChanged.length > 0) {
      lines.push(`  uncommitted test files: ${report.git.testFilesChanged.join(', ')}`);
    }
  }
  if (report.baseDiff) {
    lines.push(
      `Diff vs ${report.baseDiff.baseRef} (${report.baseDiff.baseCommit.slice(0, 7)}): ${report.baseDiff.codeFiles.length} code file(s), ${report.baseDiff.testFiles.length} test file(s), ${report.baseDiff.storeFiles.length} store file(s).`,
    );
    if (report.baseDiff.testFiles.length > 0) lines.push(`  changed test files: ${report.baseDiff.testFiles.join(', ')}`);
    if (report.baseDiff.storeFiles.length > 0) lines.push(`  changed store files: ${report.baseDiff.storeFiles.join(', ')}`);
  }
  for (const finding of report.findings) {
    const prefix = finding.severity === 'error' ? 'ERROR' : 'WARN ';
    const task = finding.issueKey ? ` ${finding.issueKey}` : '';
    lines.push(`${prefix}${task} [${finding.code}] ${finding.message}`);
  }
  lines.push(
    report.ok
      ? `Audit: OK (${report.checkedTasks.length} task(s), ${report.warnings} warning(s)).`
      : `Audit: FAILED (${report.errors} error(s), ${report.warnings} warning(s)).`,
  );
  return lines;
}
