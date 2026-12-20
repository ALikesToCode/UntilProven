import { checksPassed, runChecks } from '../core/checks';
import { PodError } from '../core/errors';
import { inspectCriteria } from '../core/extract';
import {
  attestationIndependent,
  criterionProof,
  evidenceStanding,
  gateDecision,
  isIndependent,
  latestVerdict,
  pipelineCommit,
  summarize,
  unstableRun,
  withRerunCheck,
} from '../core/proof';
import { NO_CRITERION } from '../services/receipts';
import { LocalApp } from './app';
import { BaseDiffSummary, GitRepoState, diffFromBase, inspectEvidenceGit, inspectRepo, requireVisibleChanges } from './git';
import { markdownToAdf } from './markdown';
import { TrustedKeyEntry, activeCriteriaDigest, verifyVerdictSignature } from './signing';
import { projectIdOf } from './tasks';

/**
 * Store integrity, signature, and git-reality auditing for the local adapter.
 *
 * In a shared checkout, `.untilproven/state.json` and `.untilproven/tasks/*.md` are
 * ordinary files. This module detects direct tampering (forged `checksPassed`, forged
 * `independent`, injected verdicts without matching audit events, criteria drift),
 * verifies Ed25519 reviewer signatures against a trusted keyring, and checks code
 * evidence commits against git.
 */

export interface AuditFinding {
  severity: 'error' | 'warning';
  code: string;
  issueKey: string | null;
  message: string;
}

export interface AuditOptions {
  /** Task keys to audit. Empty/omitted audits every task and contract in the store. */
  keys?: string[];
  cwd: string;
  trustedKeys?: Map<string, TrustedKeyEntry> | null;
  /** When true, git commit mismatches / dirty working tree on proving evidence count as errors. */
  strictGit?: boolean;
  /** Optional git ref (e.g. `origin/main`) to report modified code, test, and store files against. */
  baseRef?: string | null;
}

export interface AuditReport {
  ok: boolean;
  errors: number;
  warnings: number;
  checkedTasks: string[];
  findings: AuditFinding[];
  git: {
    head: string | null;
    branch: string | null;
    dirty: boolean;
    changedCodeFiles: string[];
    testFilesChanged: string[];
    changedStoreFiles: string[];
  } | null;
  baseDiff: BaseDiffSummary | null;
}

const normText = (value: string): string => value.replace(/\s+/g, ' ').trim();

export async function auditLocalStore(app: LocalApp, options: AuditOptions): Promise<AuditReport> {
  const state = app.store.read();
  const allTaskKeys = app.tasks.keys();
  const targetKeys = options.keys && options.keys.length > 0 ? options.keys : [...new Set([...allTaskKeys, ...state.contracts.map((c) => c.issueKey)])];
  const targetSet = new Set(targetKeys.map((k) => k.toUpperCase()));
  const inScope = (issueId: string | null): boolean => !options.keys || options.keys.length === 0 || (issueId !== null && targetSet.has(issueId.toUpperCase()));

  const findings: AuditFinding[] = [];
  const add = (severity: AuditFinding['severity'], code: string, issueKey: string | null, message: string) => {
    findings.push({ severity, code, issueKey, message });
  };

  const criteriaById = new Map(state.criteria.map((c) => [c.id, c]));
  const evidenceById = new Map(state.evidence.map((e) => [e.id, e]));
  const dirtyRuns = new Set(state.events
    .filter((event) => event.type === 'evidence.submitted' && event.data['dirtyTree'] === true)
    .map((event) => event.data['evidenceId']));

  // 0. Project settings tampering check (disabling gate or independence directly in state.json)
  for (const [projectId, rawSettings] of Object.entries(state.settings)) {
    const projectEvents = state.events.filter((e) => e.projectId === projectId && e.type === 'settings.changed');
    const latest = projectEvents.sort((a, b) => b.at - a.at || (a.id < b.id ? 1 : -1))[0];
    if (rawSettings.gateMode === 'off' && latest?.data['gateMode'] !== 'off') {
      add('error', 'store.settings_tampered', null, `Project ${projectId} has gateMode="off" without a matching settings.changed event.`);
    }
    if (!rawSettings.requireIndependent && latest?.data['requireIndependent'] !== false) {
      add('error', 'store.settings_tampered', null, `Project ${projectId} has requireIndependent=false without a matching settings.changed event.`);
    }
  }

  // 1. Contract audit trail
  for (const contract of state.contracts) {
    if (!inScope(contract.issueId)) continue;
    const hasEvent = state.events.some((e) => e.issueId === contract.issueId && e.type === 'contract.created');
    if (!hasEvent) {
      add('error', 'store.missing_event', contract.issueKey, `Contract for ${contract.issueKey} has no matching contract.created event.`);
    }
  }

  // 2. Evidence mechanical checks & audit trail
  for (const evidence of state.evidence) {
    if (!inScope(evidence.issueId)) continue;
    if (evidence.criterionId === NO_CRITERION) continue;
    const criterion = criteriaById.get(evidence.criterionId);
    if (!criterion || criterion.issueId !== evidence.issueId) {
      add('error', 'store.orphan_evidence', evidence.issueId, `Evidence ${evidence.id} references unknown criterion ${evidence.criterionId}.`);
      continue;
    }
    const hasEvent = state.events.some(
      (e) =>
        e.issueId === evidence.issueId &&
        e.type === 'evidence.submitted' &&
        e.data['evidenceId'] === evidence.id &&
        e.data['criterionId'] === evidence.criterionId,
    );
    if (!hasEvent) {
      add('error', 'store.missing_event', evidence.issueId, `Evidence ${evidence.id} has no matching evidence.submitted event.`);
    }
    if (evidence.checksPassed) {
      const recomputed = runChecks({
        requiredKind: criterion.requiredKind,
        kind: evidence.kind,
        summary: evidence.summary,
        url: evidence.url,
        details: evidence.details,
        channel: evidence.channel,
      });
      if (!checksPassed(recomputed)) {
        const failedNotes = recomputed
          .filter((c) => !c.ok)
          .map((c) => c.note)
          .join(' ');
        add(
          'error',
          'store.checks_tampered',
          evidence.issueId,
          `Evidence ${evidence.id} is marked checksPassed=true, but fails mechanical checks: ${failedNotes}`,
        );
      }
    }
  }

  // 3. Verdict independence, channel consistency, and audit trail
  for (const verdict of state.verdicts) {
    if (!inScope(verdict.issueId)) continue;
    const evidence = evidenceById.get(verdict.evidenceId);
    const criterion = criteriaById.get(verdict.criterionId);
    if (
      !evidence || !criterion || criterion.issueId !== verdict.issueId ||
      evidence.issueId !== verdict.issueId || evidence.criterionId !== criterion.id
    ) {
      add('error', 'store.orphan_verdict', verdict.issueId, `Verdict ${verdict.id} references missing evidence or criterion.`);
      continue;
    }
    if (verdict.decision === 'accepted' && !evidence.checksPassed) {
      add('error', 'store.accepted_failed_evidence', verdict.issueId, `Verdict ${verdict.id} accepts evidence ${evidence.id} whose checks failed.`);
    }
    if (verdict.channel === 'ci' && evidence.channel !== 'ci') {
      add('error', 'store.verdict_channel_mismatch', verdict.issueId, `Verdict ${verdict.id} claims channel "ci" for non-pipeline evidence ${evidence.id}.`);
    }
    const task = app.tasks.get(verdict.issueId);
    const expectedIndependent =
      verdict.channel === 'attestation'
        ? attestationIndependent(verdict.actorAccountId, task?.assignee ?? null)
        : isIndependent(evidence, { channel: verdict.channel, actorAccountId: verdict.actorAccountId });
    if (verdict.independent && !expectedIndependent) {
      add(
        'error',
        'store.independence_tampered',
        verdict.issueId,
        `Verdict ${verdict.id} is marked independent=true, but ${verdict.actorAccountId ?? 'unknown'} is not independent of evidence ${evidence.id}.`,
      );
    }
    const hasEvent = state.events.some(
      (e) =>
        e.issueId === verdict.issueId &&
        e.type === 'verdict.recorded' &&
        e.data['evidenceId'] === verdict.evidenceId &&
        e.data['decision'] === verdict.decision &&
        e.data['by'] === verdict.channel &&
        e.data['independent'] === verdict.independent &&
        (e.actorAccountId ?? null) === (verdict.actorAccountId ?? null),
    );
    if (!hasEvent) {
      add('error', 'store.missing_event', verdict.issueId, `Verdict ${verdict.id} has no matching verdict.recorded event.`);
    }
    if (options.trustedKeys && state.signatures?.[verdict.id]) {
      const checked = verifyVerdictSignature(criterion, evidence, verdict, state.signatures[verdict.id], options.trustedKeys);
      if (!checked.ok) {
        add('error', 'signature.invalid', verdict.issueId, `Verdict ${verdict.id} signature failed verification: ${checked.reason}`);
      }
    }
  }

  // 4. Per-task drift, closed-without-proof, signatures on proving verdicts, and git checks
  const repo: GitRepoState | null = inspectRepo(options.cwd);
  if (options.strictGit && !repo?.head) throw new PodError('invalid', '--verify-git requires a Git checkout with a readable HEAD commit.');
  if (options.strictGit && repo) requireVisibleChanges(repo.root);
  const baseDiff = repo && options.baseRef ? diffFromBase(repo.root, options.baseRef) : null;
  if (options.baseRef != null && !baseDiff) {
    add('error', 'git.invalid_base', null, `Base git ref "${options.baseRef}" could not be resolved.`);
  }
  if (repo && options.strictGit && repo.dirty) {
    add(
      'error',
      'git.dirty_tree',
      null,
      `Working tree has ${repo.changedCodeFiles.length} uncommitted code change${repo.changedCodeFiles.length === 1 ? '' : 's'} outside .untilproven/.`,
    );
  }

  for (const key of targetKeys) {
    const task = app.tasks.get(key);
    const contract = state.contracts.find((c) => c.issueId.toUpperCase() === key.toUpperCase()) ?? null;
    const issueId = task?.key ?? contract?.issueId ?? key;
    if (!task) {
      add('error', 'task.missing_file', issueId, `No task file was found for ${issueId}. Check the key or restore the file before auditing it.`);
    }
    const projectId = contract?.projectId ?? (task ? projectIdOf(task.projectKey) : null);
    const settings = projectId ? await app.store.getSettings(projectId) : null;
    const criteria = state.criteria.filter((c) => c.issueId === issueId);
    const activeCriteria = criteria.filter((c) => c.active);
    const evidence = state.evidence.filter((e) => e.issueId === issueId);
    const verdicts = state.verdicts.filter((v) => v.issueId === issueId);

    // Under a trusted-keys gate, a writable state.json cannot weaken proof by deleting the contract or turning off the gate.
    if (options.trustedKeys) {
      if (!contract || activeCriteria.length === 0) {
        add('error', 'signature.no_contract', issueId, `${issueId} has no active done contract to verify against trusted signatures.`);
      } else if (settings && settings.gateMode === 'off') {
        add('warning', 'store.gate_off', issueId, `Project settings have gateMode="off"; strict trusted-keys verification still requires signed independent proof.`);
      }
    }

    // Task file criteria drift
    if (task) {
      const file = inspectCriteria(markdownToAdf(task.body));
      for (const problem of file.problems) {
        add('error', 'task.criteria_incomplete', issueId, `tasks/${issueId}.md could not be checked in full. ${problem}`);
      }
      const fileSet = new Set(file.criteria.map((c) => normText(c.text)));
      const activeSet = new Set(activeCriteria.map((c) => normText(c.text)));
      for (const criterion of activeCriteria) {
        if (criterion.source === 'description' && !fileSet.has(normText(criterion.text))) {
          add(
            'error',
            'task.criteria_drift',
            issueId,
            `Contract criterion "${criterion.text}" came from the task file, but is no longer listed in tasks/${issueId}.md.`,
          );
        }
      }
      for (const text of fileSet) {
        if (!activeSet.has(text)) {
          add(
            'error',
            'task.criteria_drift',
            issueId,
            `tasks/${issueId}.md lists "${text}" without a matching active criterion. Add it to the contract or correct the task file.`,
          );
        }
      }
    }

    // Closed without proof check
    if (task && settings && task.status === 'done') {
      const summary = contract ? summarize(criteria, evidence, verdicts, settings.requireIndependent) : null;
      const decision = gateDecision(summary, settings);
      if (!decision.pass) {
        add('error', 'task.closed_without_proof', issueId, `${issueId} is marked done in its task file, but fails the gate: ${decision.reason}`);
      }
    }

    if (!contract || !settings) continue;
    const eligible = options.strictGit ? evidence.filter((item) => !unstableRun(item) && !dirtyRuns.has(item.id)) : evidence;
    const currentCommit = pipelineCommit(eligible);
    const currentDigest = options.trustedKeys ? activeCriteriaDigest(activeCriteria) : null;
    let signedCurrentContract = false;
    let allCriteriaSigned = activeCriteria.length > 0;

    for (const criterion of activeCriteria) {
      const own = eligible.filter((e) => e.criterionId === criterion.id).map((e) => withRerunCheck(e, eligible));
      if (eligible.length !== evidence.length &&
          criterionProof(criterion.id, evidence, verdicts, settings.requireIndependent).state === 'proven' &&
          criterionProof(criterion.id, eligible, verdicts, settings.requireIndependent).state !== 'proven') {
        add('error', 'git.unstable_run', issueId,
          `Criterion "${criterion.text}" relies on a run with uncommitted changes. Verify it again on a clean checkout.`);
      }

      // Required cryptographic signatures on every active criterion under --trusted-keys.
      // Always enforces independent verdicts regardless of writable settings.requireIndependent or gateMode.
      if (options.trustedKeys) {
        const strictProof = criterionProof(criterion.id, eligible, verdicts, true);
        if (strictProof.state !== 'proven') {
          allCriteriaSigned = false;
          add(
            'error',
            'signature.missing',
            issueId,
            `Criterion "${criterion.text}" is not independently proven (state: ${strictProof.state}).`,
          );
        } else {
          const proving = own.filter((item) => evidenceStanding(item, verdicts, currentCommit) === 'accepted');
          let hasValidSignature = false;
          let lastReason = 'No standing independent verdict is signed by a trusted key.';
          for (const item of proving) {
            const standingVerdict = latestVerdict(item.id, verdicts);
            if (!standingVerdict || !standingVerdict.independent) continue;
            const sig = state.signatures?.[standingVerdict.id];
            const checked = verifyVerdictSignature(criterion, item, standingVerdict, sig, options.trustedKeys);
            if (checked.ok) {
              hasValidSignature = true;
              if (sig?.contractDigest === currentDigest) signedCurrentContract = true;
              if (signedCurrentContract) break;
            }
            lastReason = checked.reason ?? lastReason;
          }
          if (!hasValidSignature) {
            allCriteriaSigned = false;
            add(
              'error',
              'signature.missing',
              issueId,
              `Criterion "${criterion.text}" is marked proven, but lacks a valid trusted signature: ${lastReason}`,
            );
          }
        }
      }

      // Git reality checks on standing code evidence
      if (repo) {
        for (const item of own) {
          if (item.kind !== 'test_run' && item.kind !== 'build') continue;
          const standing = evidenceStanding(item, verdicts, currentCommit);
          const isProving = standing === 'accepted' || (standing === 'self_accepted' && !settings.requireIndependent);
          if (!isProving && standing !== 'pending') continue;
          for (const finding of inspectEvidenceGit(repo, item)) {
            const severity = isProving ? (options.strictGit ? 'error' : finding.severity) : 'warning';
            add(severity, finding.code, issueId, `${item.id} (${criterion.text}): ${finding.note}`);
          }
        }
      }
    }
    // A new requirement can be reviewed separately. Removing one still needs a current approval.
    if (options.trustedKeys && allCriteriaSigned && !signedCurrentContract) {
      add(
        'error',
        'signature.contract_changed',
        issueId,
        `No standing approval covers the active criteria for ${issueId}. Review the changed contract and sign a fresh verdict.`,
      );
    }
  }

  const errors = findings.filter((f) => f.severity === 'error').length;
  const warnings = findings.filter((f) => f.severity === 'warning').length;
  return {
    ok: errors === 0,
    errors,
    warnings,
    checkedTasks: targetKeys,
    findings,
    git: repo
      ? {
          head: repo.head,
          branch: repo.branch,
          dirty: repo.dirty,
          changedCodeFiles: repo.changedCodeFiles,
          testFilesChanged: repo.testFilesChanged,
          changedStoreFiles: repo.changedStoreFiles,
        }
      : null,
    baseDiff,
  };
}
