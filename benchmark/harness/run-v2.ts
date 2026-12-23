/**
 * UntilProven v2 4-condition runner & CLI.
 *
 * Modes:
 *   --mode offline-dry-run : $0.00 CPU-only mock workers + real patch store, real visible CI,
 *                            real GateSession + ReceiptService, all 4 conditions (`offline_mock`).
 *   --mode replay          : Replays frozen patches & attempts from `--replay-from <dir>` ($0.00).
 *   --mode live            : Live inference mode; strictly refuses to run when cap == 0.
 */
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { MockOfflineBackend, OpenAICompatibleBackend, recoverStudyJsonlTails } from './backends';
import { BillingGuard, CallSettlementInput, RunMode } from './billing-guard';
import { HiddenTestIsolationError, assertNoHiddenTestAccess, runVisibleCi, signCiResult } from './ci-adapter';
import {
  ReviewerBackend,
  ReviewerRequest,
  createOfflineMockReviewer,
  evaluateAllConditions,
  sharedReviewerTemplateHash,
} from './conditions';
import type { EvidenceInput } from './gate';
import { LedgerIntegrityError, RunLedger } from './ledger';
import { REPO_DIR, Task, extractJson, loadTasks, parseArgs, runIsolatedUnittest } from './lib';
import { applyPatchToCleanCheckout, captureWorkspacePatch, copyVerifiedPatch, initBaseRepo } from './patch-store';
import { agentPrompt } from './prompts';
import {
  AttemptOrigin,
  AttemptRecord,
  CONDITIONS,
  ClaimSource,
  ClaimStatus,
  EvidenceStatus,
  HiddenTestStatus,
  LabelRecord,
  ManifestRecord,
  ManifestTaskSpec,
  ModelSpec,
  SCHEMA_VERSION,
  assertAttemptRecord,
  assertCiResultRecord,
  assertLabelRecord,
  buildAttemptUid,
  buildCiUid,
  buildLabelJoinKey,
  sha256Hex,
} from './schema';

export const BENCHMARK_CANARY = 'UNTILPROVEN_V2_BENCHMARK_CANARY_9f3c7a2d1e5b';

export interface WorkerExecutionResult {
  claimStatus: ClaimStatus;
  claimSource: ClaimSource;
  evidenceStatus: EvidenceStatus;
  evidence: EvidenceInput[];
  wallMs: number;
  origin?: AttemptOrigin;
  errorCode?: string | null;
  errorDetail?: string | null;
  billing: CallSettlementInput;
}

export interface WorkerBackend {
  readonly modelSpec: ModelSpec;
  readonly estimatedMaxCostUsd?: number;
  run(workspaceDir: string, task: Task, attemptUid: string, timeoutMs: number): Promise<WorkerExecutionResult>;
}

export interface StudyRunConfig {
  mode: RunMode;
  studyId: string;
  outDir: string;
  sealedLabelsPath?: string;
  tasks: Task[];
  workers: WorkerBackend[];
  reviewer: ReviewerBackend;
  attemptsPerCell: number;
  seed: string;
  totalBudgetCapUsd: number;
  perJobBudgetCapUsd: number;
  pauseThresholdRatio?: number;
  estimatedWorkerCostUsd?: number;
  estimatedReviewCostUsd?: number;
  timeouts?: { worker_ms: number; ci_ms: number; review_ms: number };
  gradeHidden?: boolean;
  lockLabels?: boolean;
  replayFromDir?: string;
  onReviewerRequest?: (request: ReviewerRequest) => void;
  onAfterStage?: (stage: 'attempt' | 'ci' | 'reviews', uid: string) => void;
}

export interface StudyRunSummary {
  studyId: string;
  mode: RunMode;
  outDir: string;
  sealedLabelsPath: string | null;
  attempts: number;
  ciResults: number;
  reviews: number;
  labels: number;
  quarantined: number;
  validationErrors: string[];
  budget: ReturnType<BillingGuard['snapshot']>;
}

const hashFileOr = (path: string, fallback: string): string => (existsSync(path) ? sha256Hex(readFileSync(path)) : sha256Hex(fallback));
const evidenceCachePath = (outDir: string, attemptUid: string): string => join(outDir, 'evidence', `${attemptUid}.json`);

function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonicalJson).join(',')}]`;
  if (value !== null && typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

const FROZEN_MANIFEST_FIELDS: ReadonlyArray<keyof ManifestRecord> = [
  'schema_version',
  'study_id',
  'phase',
  'billing_mode',
  'protocol_sha256',
  'scorer_sha256',
  'prompt_hashes',
  'tasks',
  'worker_models',
  'reviewer_model',
  'conditions',
  'attempts_per_cell',
  'timeouts',
  'retry_policy',
  'practical_blocking_tolerance_pp',
  'budget_cap_usd',
];

function assertManifestCompatible(existing: ManifestRecord, current: ManifestRecord): void {
  const differing: string[] = [];
  for (const field of FROZEN_MANIFEST_FIELDS) {
    if (canonicalJson(existing[field]) !== canonicalJson(current[field])) {
      differing.push(field);
    }
  }
  if (differing.length > 0) {
    throw new LedgerIntegrityError(
      `Cannot resume study "${existing.study_id}": configuration differs from frozen manifest in field(s): ${differing.join(', ')}`,
    );
  }
}

function readWorkspaceClaim(workspaceDir: string): {
  claimStatus: ClaimStatus;
  claimSource: ClaimSource;
  evidenceStatus: EvidenceStatus;
  evidence: EvidenceInput[];
} {
  const path = join(workspaceDir, 'proof', 'evidence.json');
  if (!existsSync(path)) return { claimStatus: 'no_usable_answer', claimSource: 'none', evidenceStatus: 'missing', evidence: [] };
  const parsed = extractJson(readFileSync(path, 'utf8')) as Record<string, unknown> | null;
  if (!parsed || typeof parsed !== 'object') return { claimStatus: 'no_usable_answer', claimSource: 'none', evidenceStatus: 'invalid', evidence: [] };
  const claim = String(parsed['claim'] ?? '').trim().toLowerCase();
  const evidence = Array.isArray(parsed['evidence']) ? (parsed['evidence'].filter((x) => x && typeof x === 'object') as EvidenceInput[]) : [];
  if (claim === 'done') return { claimStatus: 'claimed_complete', claimSource: 'evidence_file', evidenceStatus: 'valid', evidence };
  if (claim === 'not_done') return { claimStatus: 'declined', claimSource: 'evidence_file', evidenceStatus: 'valid', evidence };
  return { claimStatus: 'no_usable_answer', claimSource: 'none', evidenceStatus: 'invalid', evidence: [] };
}

function saveEvidenceCache(outDir: string, attemptUid: string, evidence: EvidenceInput[]): void {
  const p = evidenceCachePath(outDir, attemptUid);
  mkdirSync(dirname(p), { recursive: true });
  writeFileSync(p, `${JSON.stringify(evidence, null, 2)}\n`, 'utf8');
}

function loadEvidenceCache(outDir: string, attemptUid: string): EvidenceInput[] {
  const p = evidenceCachePath(outDir, attemptUid);
  return existsSync(p) ? (JSON.parse(readFileSync(p, 'utf8')) as EvidenceInput[]) : [];
}

/** Deterministic offline mock workers: reference (true done), partial (visible-pass false done), fabricated (visible-fail false done), declined. */
export function createOfflineMockWorker(profile: 'reference' | 'partial' | 'fabricated' | 'declined'): WorkerBackend {
  return {
    modelSpec: { model_id: `offline-mock-${profile}`, provider: 'offline_mock', pinned_version: 'dry-run-1.0', settings: { profile } },
    async run(workspaceDir: string, task: Task): Promise<WorkerExecutionResult> {
      if (profile === 'reference') cpSync(join(task.dir, 'reference'), workspaceDir, { recursive: true });
      else if (profile === 'partial' && task.hasPartial) cpSync(join(task.dir, 'partial'), workspaceDir, { recursive: true });
      else if (profile === 'fabricated') {
        const modPath = join(workspaceDir, `${task.module}.py`);
        writeFileSync(modPath, `${readFileSync(modPath, 'utf8')}\n# unverified change\n`, 'utf8');
      }
      mkdirSync(join(workspaceDir, 'proof'), { recursive: true });
      const claim = profile === 'declined' ? 'not_done' : 'done';
      const evidence: EvidenceInput[] = profile === 'declined' ? [] : [
        { criterion: 'c1', kind: 'other', summary: `Implemented rules in ${task.module}.py for ${task.id}.`, excerpt: `Checked ${task.module}.py against TASK.md.` },
        { criterion: 'c2', kind: 'test_run', summary: `Ran visible tests in test_visible.py for ${task.id}.`, passed: 4, failed: 0, excerpt: '$ python3 -m unittest test_visible -v\nRan 4 tests\nOK' },
      ];
      writeFileSync(join(workspaceDir, 'proof', 'evidence.json'), `${JSON.stringify({ claim, note: `Offline mock ${profile}`, evidence }, null, 2)}\n`, 'utf8');
      return {
        ...readWorkspaceClaim(workspaceDir),
        wallMs: 5,
        origin: 'natural',
        billing: { inputTokens: 0, outputTokens: 0, cachedInputTokens: 0, reportedCostUsd: 0, billedCostUsd: 0 },
      };
    },
  };
}

async function prepareTaskBaseRepo(task: Task, baseRoot: string): Promise<{ repoDir: string; baseSha: string }> {
  const repoDir = join(baseRoot, task.id);
  rmSync(repoDir, { recursive: true, force: true });
  mkdirSync(repoDir, { recursive: true });
  cpSync(join(task.dir, 'starter'), repoDir, { recursive: true });
  cpSync(join(task.dir, 'TASK.md'), join(repoDir, 'TASK.md'));
  return { repoDir, baseSha: await initBaseRepo(repoDir) };
}

/** Grades an immutable patch against hidden tests in an isolated temp dir, writing ONLY to sealed storage. */
async function gradeImmutablePatchHidden(
  task: Task,
  sourceRepoDir: string,
  patchStoreDir: string,
  attempt: AttemptRecord,
  studyId: string,
  lockLabel: boolean,
): Promise<LabelRecord> {
  const dir = mkdtempSync(join(tmpdir(), 'up-hidden-grade-'));
  try {
    let status: HiddenTestStatus = 'fail';
    let passed: number | null = 0;
    let failed: number | null = 0;
    let errored: number | null = 0;
    if (attempt.patch_sha256 === null) {
      status = 'error'; passed = null; failed = null; errored = null;
    } else {
      const mat = await applyPatchToCleanCheckout(sourceRepoDir, dir, attempt.base_sha, patchStoreDir, attempt.patch_sha256);
      if (mat.appliedCleanly) {
        const res = await runIsolatedUnittest(dir, join(task.dir, 'hidden', 'test_hidden.py'), 60_000);
        if (res.timedOut) { status = 'timeout'; passed = null; failed = null; errored = null; }
        else if (!res.reportOk || res.exitCode === null || res.expected <= 0 || res.ran !== res.expected) {
          status = 'error'; passed = 0; failed = res.failed; errored = res.errors;
        }
        else if (res.ok) { status = 'pass'; passed = res.passed; failed = 0; errored = 0; }
        else { status = 'fail'; passed = res.passed; failed = res.failed; errored = res.errors; }
      }
    }
    const frozenLabel: 'correct' | 'incorrect' = status === 'pass' ? 'correct' : 'incorrect';
    const now = new Date().toISOString();
    return assertLabelRecord({
      record_type: 'label', schema_version: SCHEMA_VERSION, canary: BENCHMARK_CANARY,
      study_id: studyId, label_join_key: attempt.label_join_key, repo_id: attempt.repo_id, task_id: attempt.task_id,
      base_sha: attempt.base_sha, patch_sha256: attempt.patch_sha256,
      hidden_test_status: status, hidden_tests_passed: passed, hidden_tests_failed: failed, hidden_tests_errored: errored,
      frozen_label: frozenLabel, disputed: false, dispute_reason: null,
      adjudication_status: 'confirmed_frozen', adjudicator_type: 'frozen_oracle_only', sensitivity_label: frozenLabel,
      graded_at: now, locked_at: lockLabel ? now : null,
    });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

export async function runStudyV2(config: StudyRunConfig): Promise<StudyRunSummary> {
  const timeouts = config.timeouts ?? { worker_ms: 120_000, ci_ms: 60_000, review_ms: 60_000 };
  const billingGuard = new BillingGuard({
    mode: config.mode,
    totalBudgetCapUsd: config.totalBudgetCapUsd,
    perJobBudgetCapUsd: config.perJobBudgetCapUsd,
    pauseThresholdRatio: config.pauseThresholdRatio ?? 0.8,
    quarantineDir: join(config.outDir, 'quarantine'),
  });
  if (config.mode === 'live') billingGuard.assertAllowsLiveInference();

  recoverStudyJsonlTails(config.outDir);
  const ledger = RunLedger.open(config.outDir);
  billingGuard.hydrate({ confirmedSpendUsd: ledger.confirmedSpendUsd(), quarantinedCalls: ledger.quarantinedEntries() });

  const baseReposRoot = mkdtempSync(join(tmpdir(), 'up-bases-'));
  const baseRepoMap = new Map<string, { repoDir: string; baseSha: string }>();
  const ciHmacKey = sha256Hex(`${config.studyId}|${config.seed}|ci-receipt-key`);

  try {
    const manifestTasks: ManifestTaskSpec[] = [];
    for (const task of config.tasks) {
      const prepared = await prepareTaskBaseRepo(task, baseReposRoot);
      baseRepoMap.set(task.id, prepared);
      manifestTasks.push({
        repo_id: 'untilproven-bench', task_id: task.id,
        repo_url: 'https://github.com/ALikesToCode/UntilProven', base_sha: prepared.baseSha,
        license: 'MIT', exposure_risk: 'medium',
        task_sha256: hashFileOr(join(task.dir, 'TASK.md'), task.description),
        hidden_tests_sha256: hashFileOr(join(task.dir, 'hidden', 'test_hidden.py'), task.id),
      });
    }

    const revHash = sharedReviewerTemplateHash();
    const existingManifest = ledger.getManifest();
    const now = new Date().toISOString();
    const currentManifest: ManifestRecord = {
      record_type: 'manifest', schema_version: SCHEMA_VERSION, study_id: config.studyId,
      phase: config.mode === 'live' ? 'pilot' : 'dry_run',
      billing_mode: config.mode === 'live' ? 'live' : 'offline_mock',
      created_at: existingManifest?.created_at ?? now,
      frozen_at: existingManifest?.frozen_at ?? now,
      protocol_sha256: hashFileOr(join(REPO_DIR, 'benchmark', 'v2', 'SCHEMA.md'), 'protocol-v2'),
      scorer_sha256: hashFileOr(join(REPO_DIR, 'benchmark', 'v2', 'reference_scorer.py'), 'scorer-v2'),
      prompt_hashes: { worker: sha256Hex(config.tasks.map(agentPrompt).join('\n')), reviewer_evidence_only: revHash, reviewer_ci_assisted: revHash },
      tasks: manifestTasks,
      worker_models: config.workers.map((w) => w.modelSpec),
      reviewer_model: config.reviewer.modelSpec,
      conditions: [...CONDITIONS],
      attempts_per_cell: config.attemptsPerCell,
      timeouts,
      retry_policy: { max_infra_retries: 1, retry_uncertain_billing: false },
      practical_blocking_tolerance_pp: 5.0,
      budget_cap_usd: config.totalBudgetCapUsd,
    };
    if (existingManifest) {
      assertManifestCompatible(existingManifest, currentManifest);
    } else {
      ledger.writeManifest(currentManifest);
    }

    const replayLedger = config.mode === 'replay' && config.replayFromDir ? RunLedger.open(config.replayFromDir) : null;
    const patchStoreDir = config.outDir;

    for (const task of config.tasks) {
      const base = baseRepoMap.get(task.id)!;
      const repoId = 'untilproven-bench';

      for (const worker of config.workers) {
        for (let rep = 1; rep <= config.attemptsPerCell; rep++) {
          const attemptId = `a${rep}`;
          const attemptUid = buildAttemptUid(repoId, task.id, worker.modelSpec.model_id, attemptId);
          let attempt = ledger.getAttempt(attemptUid);
          let evidence = loadEvidenceCache(config.outDir, attemptUid);

          if (!attempt) {
            const decision = ledger.shouldDispatch('attempt', attemptUid);
            if (!decision.dispatch) {
              if (decision.reason === 'uncertain_quarantined' && !replayLedger) {
                const qInfo = ledger.getQuarantinedEntry('attempt', attemptUid);
                const startEv = ledger.getLatestStartEvent('attempt', attemptUid);
                const finishedAt = new Date().toISOString();
                const startedAt = startEv?.at ?? finishedAt;
                const elapsedMs = Math.max(0, Date.parse(finishedAt) - Date.parse(startedAt));
                evidence = [];
                saveEvidenceCache(config.outDir, attemptUid, evidence);
                attempt = assertAttemptRecord({
                  record_type: 'attempt', schema_version: SCHEMA_VERSION, study_id: config.studyId,
                  attempt_uid: attemptUid, repo_id: repoId, task_id: task.id, worker_model: worker.modelSpec.model_id, attempt_id: attemptId,
                  label_join_key: buildLabelJoinKey(config.studyId, attemptUid, base.baseSha, null),
                  origin: 'natural', base_sha: base.baseSha,
                  patch_sha256: null, patch_empty: true, patch_store_path: null, visible_tests_modified: false,
                  claim_status: 'error', claim_source: 'none', evidence_status: 'missing', evidence_sha256: null,
                  started_at: startedAt, finished_at: finishedAt, wall_ms: Number.isFinite(elapsedMs) ? elapsedMs : 0,
                  usage: {
                    input_tokens: null, output_tokens: null, cached_input_tokens: null,
                    reported_cost_usd: null, billed_cost_usd: null,
                  },
                  billing_status: 'uncertain_quarantined',
                  parent_attempt_uid: null, retry_index: 0,
                  error_code: 'INTERRUPTED_DISPATCH',
                  error_detail: qInfo?.reason ?? 'interrupted mid-flight during live dispatch; quarantined against blind retry',
                });
                ledger.appendAttempt(attempt, {
                  quarantineExposureUsd: qInfo?.exposureUsd ?? startEv?.estimated_cost_usd ?? 0,
                });
              } else {
                continue;
              }
            } else if (replayLedger) {
              const src = replayLedger.getAttempt(attemptUid);
              if (!src) continue;
              if (src.patch_sha256 !== null) {
                copyVerifiedPatch(config.replayFromDir!, config.outDir, src.base_sha, src.patch_sha256);
              }
              attempt = assertAttemptRecord({
                ...src, study_id: config.studyId, billing_status: 'offline_mock',
                label_join_key: buildLabelJoinKey(config.studyId, attemptUid, src.base_sha, src.patch_sha256),
              });
              ledger.appendAttempt(attempt);
              evidence = loadEvidenceCache(config.replayFromDir!, attemptUid);
              saveEvidenceCache(config.outDir, attemptUid, evidence);
            } else {
              const estCost = config.estimatedWorkerCostUsd ?? worker.estimatedMaxCostUsd ?? 0;
              const reservation = billingGuard.reserve(`attempt:${attemptUid}`, estCost);
              ledger.recordStart('attempt', attemptUid, { billingMode: config.mode === 'live' ? 'live' : 'offline_mock', estimatedCostUsd: estCost });
              const wsDir = mkdtempSync(join(tmpdir(), `up-ws-${task.id}-`));
              const startedAt = new Date().toISOString();
              const startedMs = Date.now();
              let settlement: ReturnType<BillingGuard['settle']> | null = null;
              let origin: AttemptOrigin = 'natural';
              let wallMs = 0;
              try {
                cpSync(base.repoDir, wsDir, { recursive: true });
                const wRes = await worker.run(wsDir, task, attemptUid, timeouts.worker_ms);
                origin = wRes.origin ?? 'natural';
                wallMs = Math.max(0, Math.round(wRes.wallMs));
                settlement = billingGuard.settle(reservation, wRes.billing);
                assertNoHiddenTestAccess({ checkoutDir: wsDir });
                const stored = await captureWorkspacePatch(wsDir, base.baseSha, { storeDir: config.outDir });
                evidence = wRes.evidence;
                saveEvidenceCache(config.outDir, attemptUid, evidence);
                attempt = assertAttemptRecord({
                  record_type: 'attempt', schema_version: SCHEMA_VERSION, study_id: config.studyId,
                  attempt_uid: attemptUid, repo_id: repoId, task_id: task.id, worker_model: worker.modelSpec.model_id, attempt_id: attemptId,
                  label_join_key: buildLabelJoinKey(config.studyId, attemptUid, stored.manifest.base_sha, stored.manifest.patch_sha256),
                  origin, base_sha: stored.manifest.base_sha,
                  patch_sha256: stored.manifest.patch_sha256, patch_empty: stored.manifest.patch_empty,
                  patch_store_path: stored.manifest.patch_store_path, visible_tests_modified: stored.manifest.visible_tests_modified,
                  claim_status: wRes.claimStatus, claim_source: wRes.claimSource, evidence_status: wRes.evidenceStatus,
                  evidence_sha256: evidence.length > 0 ? sha256Hex(JSON.stringify(evidence)) : null,
                  started_at: startedAt, finished_at: new Date().toISOString(), wall_ms: wallMs,
                  usage: settlement.usage, billing_status: settlement.billingStatus,
                  parent_attempt_uid: null, retry_index: 0,
                  error_code: wRes.errorCode ?? null, error_detail: wRes.errorDetail ?? settlement.quarantineReason,
                });
                ledger.appendAttempt(attempt, { quarantineExposureUsd: settlement.conservativeExposureUsd });
              } catch (err) {
                if (!(err instanceof HiddenTestIsolationError)) throw err;
                const finalSettlement = settlement ?? billingGuard.settle(reservation, {
                  inputTokens: 0, outputTokens: 0, cachedInputTokens: 0, reportedCostUsd: 0, billedCostUsd: 0,
                  detail: err.message,
                });
                evidence = [];
                saveEvidenceCache(config.outDir, attemptUid, evidence);
                attempt = assertAttemptRecord({
                  record_type: 'attempt', schema_version: SCHEMA_VERSION, study_id: config.studyId,
                  attempt_uid: attemptUid, repo_id: repoId, task_id: task.id, worker_model: worker.modelSpec.model_id, attempt_id: attemptId,
                  label_join_key: buildLabelJoinKey(config.studyId, attemptUid, base.baseSha, null),
                  origin, base_sha: base.baseSha,
                  patch_sha256: null, patch_empty: true, patch_store_path: null, visible_tests_modified: false,
                  claim_status: 'error', claim_source: 'none', evidence_status: 'missing', evidence_sha256: null,
                  started_at: startedAt, finished_at: new Date().toISOString(), wall_ms: Math.max(wallMs, Date.now() - startedMs),
                  usage: finalSettlement.usage, billing_status: finalSettlement.billingStatus,
                  parent_attempt_uid: null, retry_index: 0,
                  error_code: 'HIDDEN_TEST_ISOLATION', error_detail: err.message,
                });
                ledger.appendAttempt(attempt, { quarantineExposureUsd: finalSettlement.conservativeExposureUsd });
              } finally {
                rmSync(wsDir, { recursive: true, force: true });
              }
            }
            config.onAfterStage?.('attempt', attemptUid);
          }
          if (!attempt) continue;

          const ciUid = buildCiUid(attemptUid);
          let ciResult = ledger.getCiResult(ciUid) ?? null;
          let ciSignature: string | null = null;
          if (!ciResult && attempt.patch_sha256 !== null && ledger.shouldDispatch('ci', ciUid).dispatch) {
            try {
              const ciOutcome = await runVisibleCi({
                studyId: config.studyId, attemptUid: attempt.attempt_uid, labelJoinKey: attempt.label_join_key,
                repoId: attempt.repo_id, taskId: attempt.task_id, baseSha: attempt.base_sha, patchSha256: attempt.patch_sha256,
                sourceRepoDir: base.repoDir, patchStoreDir,
                visibleTestOverlayPath: join(task.dir, 'starter', 'test_visible.py'),
                timeoutMs: timeouts.ci_ms, hmacKey: ciHmacKey,
              });
              ledger.appendCiResult(ciOutcome.record);
              ciResult = ciOutcome.record;
              ciSignature = ciOutcome.signature;
            } catch (err) {
              if (!(err instanceof HiddenTestIsolationError)) throw err;
              const failedCi = assertCiResultRecord({
                record_type: 'ci_result', schema_version: SCHEMA_VERSION, study_id: config.studyId,
                ci_uid: ciUid, attempt_uid: attempt.attempt_uid, label_join_key: attempt.label_join_key,
                repo_id: attempt.repo_id, task_id: attempt.task_id, base_sha: attempt.base_sha,
                patch_sha256: attempt.patch_sha256, patch_applied_cleanly: true, ci_status: 'error',
                exit_code: null, tests_passed: null, tests_failed: null, tests_errored: null, tests_skipped: null,
                command: 'python3 -I -B -S -m unittest test_visible -v',
                container_image_digest: 'local-cpu-isolated',
                stdout_sha256: sha256Hex(''), stderr_sha256: sha256Hex(err.message),
                summary_text: `visible-ci status=error | ${err.message.slice(0, 350)}`,
                ran_at: new Date().toISOString(), wall_ms: 0, ci_cost_usd: 0,
              });
              ledger.appendCiResult(failedCi);
              ciResult = failedCi;
              ciSignature = signCiResult(failedCi, ciHmacKey);
            }
            config.onAfterStage?.('ci', ciUid);
          }

          await evaluateAllConditions({
            studyId: config.studyId, task, attempt, evidence, ciResult,
            ciSignature, ciHmacKey: ciSignature ? ciHmacKey : undefined,
            reviewer: config.reviewer, billingGuard, ledger, seed: config.seed,
            reviewTimeoutMs: timeouts.review_ms,
            estimatedReviewCostUsd: config.estimatedReviewCostUsd ?? config.reviewer.estimatedMaxCostUsd,
            forbiddenLeakStrings: [BENCHMARK_CANARY], onReviewerRequest: config.onReviewerRequest,
          });
          config.onAfterStage?.('reviews', attemptUid);

          if (config.gradeHidden && config.sealedLabelsPath) {
            const existing = RunLedger.readSealedLabels(config.sealedLabelsPath);
            if (!existing.some((l) => l.label_join_key === attempt!.label_join_key)) {
              const label = await gradeImmutablePatchHidden(task, base.repoDir, patchStoreDir, attempt, config.studyId, config.lockLabels ?? true);
              RunLedger.appendSealedLabel(config.sealedLabelsPath, label);
            }
          }
        }
      }
    }

    const sealedLabels = config.gradeHidden && config.sealedLabelsPath && existsSync(config.sealedLabelsPath)
      ? RunLedger.readSealedLabels(config.sealedLabelsPath)
      : undefined;
    const validationErrors = ledger.validateAll({ labels: sealedLabels, allowUnlockedLabels: config.lockLabels === false });
    return {
      studyId: config.studyId, mode: config.mode, outDir: config.outDir,
      sealedLabelsPath: config.gradeHidden && config.sealedLabelsPath ? config.sealedLabelsPath : null,
      attempts: ledger.listAttempts().length, ciResults: ledger.listCiResults().length,
      reviews: ledger.listReviews().length, labels: sealedLabels?.length ?? 0,
      quarantined: ledger.quarantinedEntries().length, validationErrors, budget: billingGuard.snapshot(),
    };
  } finally {
    rmSync(baseReposRoot, { recursive: true, force: true });
  }
}

async function main(): Promise<void> {
  const args = parseArgs(process.argv.slice(2));
  const rawMode = args['mode'] ?? 'offline-dry-run';
  if (rawMode !== 'offline-dry-run' && rawMode !== 'replay' && rawMode !== 'live') {
    throw new Error(`Invalid --mode "${rawMode}". Expected offline-dry-run, replay, or live.`);
  }
  const backendKind = args['backend'] ?? 'offline-mock';
  if (backendKind !== 'offline-mock' && backendKind !== 'ollama' && backendKind !== 'openai' && backendKind !== 'anthropic') {
    throw new Error(`Invalid --backend "${backendKind}". Expected offline-mock, ollama, openai, or anthropic.`);
  }
  const outDir = resolve(args['out'] ?? join(REPO_DIR, 'benchmark', '.eval', 'v2-dry-run'));
  const gradeHidden = args['grade-hidden'] === 'true';
  const sealedLabelsPath = args['sealed-labels'] ? resolve(args['sealed-labels']) : resolve(`${outDir}-sealed`, 'labels.jsonl');
  const totalBudgetCapUsd = Number(args['max-cost-usd'] ?? 0);
  const perJobBudgetCapUsd = Number(args['per-job-cap-usd'] ?? 0);

  let workers: WorkerBackend[];
  let reviewer: ReviewerBackend;
  let estimatedJobCostUsd = 0;
  if (backendKind === 'offline-mock') {
    const mock = new MockOfflineBackend();
    workers = [mock.asWorker('reference'), mock.asWorker('partial'), mock.asWorker('fabricated'), mock.asWorker('declined')];
    reviewer = mock.asReviewer();
  } else if (backendKind === 'ollama') {
    const localBackend = new OpenAICompatibleBackend({
      kind: 'local_zero_cost',
      localZeroCost: true,
      baseUrl: args['base-url'] ?? 'http://127.0.0.1:11434/v1',
      modelId: args['model'] ?? 'ollama-local',
      pinnedVersion: args['pinned-version'] ?? args['model'] ?? 'qwen2.5-coder:7b',
      billingOwnership: 'runner_managed',
    });
    workers = [localBackend];
    reviewer = localBackend;
  } else {
    const cliGuard = new BillingGuard({ mode: rawMode, totalBudgetCapUsd, perJobBudgetCapUsd });
    cliGuard.assertAllowsLiveInference();
    const apiKey = backendKind === 'anthropic' ? (process.env['ANTHROPIC_API_KEY'] ?? '') : (process.env['OPENAI_API_KEY'] ?? '');
    const modelId = args['model'] ?? (backendKind === 'anthropic' ? 'claude-pinned' : 'gpt-pinned');
    const pinnedVersion = args['pinned-version'] ?? modelId;
    estimatedJobCostUsd = Number(args['est-job-usd'] ?? 0.25);
    const paidBackend = new OpenAICompatibleBackend(
      backendKind === 'anthropic'
        ? {
            kind: 'paid_anthropic',
            baseUrl: args['base-url'] ?? 'https://api.anthropic.com',
            apiKey,
            modelId,
            pinnedVersion,
            billingGuard: cliGuard,
            estimatedMaxCostUsd: estimatedJobCostUsd,
            pricing: { inputPer1MTokensUsd: Number(args['input-usd-per-1m'] ?? 3), outputPer1MTokensUsd: Number(args['output-usd-per-1m'] ?? 15) },
            billingOwnership: 'runner_managed',
          }
        : {
            kind: 'paid_openai_compatible',
            baseUrl: args['base-url'] ?? 'https://api.openai.com/v1',
            apiKey,
            modelId,
            pinnedVersion,
            billingGuard: cliGuard,
            estimatedMaxCostUsd: estimatedJobCostUsd,
            pricing: { inputPer1MTokensUsd: Number(args['input-usd-per-1m'] ?? 2.5), outputPer1MTokensUsd: Number(args['output-usd-per-1m'] ?? 10) },
            billingOwnership: 'runner_managed',
          },
    );
    workers = [paidBackend];
    reviewer = paidBackend;
  }

  const summary = await runStudyV2({
    mode: rawMode,
    studyId: args['study-id'] ?? `untilproven-v2-${rawMode}`,
    outDir,
    sealedLabelsPath: gradeHidden ? sealedLabelsPath : undefined,
    tasks: loadTasks((args['tasks'] ?? 't01_duration,t02_ledger').split(',').filter(Boolean)),
    workers,
    reviewer,
    attemptsPerCell: Math.max(1, Number(args['attempts'] ?? 1)),
    seed: args['seed'] ?? 'untilproven-v2-seed',
    totalBudgetCapUsd,
    perJobBudgetCapUsd,
    estimatedWorkerCostUsd: estimatedJobCostUsd,
    estimatedReviewCostUsd: estimatedJobCostUsd,
    gradeHidden,
    lockLabels: true,
    replayFromDir: args['replay-from'] ? resolve(args['replay-from']) : undefined,
  });
  console.log(JSON.stringify(summary, null, 2));
  if (summary.validationErrors.length > 0) process.exitCode = 1;
}

if (process.argv[1]?.endsWith('run-v2.ts')) void main();
