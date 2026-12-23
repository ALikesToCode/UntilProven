/**
 * Adversarial A3 fault-injection test suite for the UntilProven v2 harness & pluggable backends.
 *
 * Strictly $0.00, CPU-only, zero external network calls (uses only in-process loopback `127.0.0.1` HTTP server).
 */
import {
  appendFileSync,
  chmodSync,
  cpSync,
  existsSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { createServer, IncomingMessage, Server, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import {
  BackendConfigError,
  MockOfflineBackend,
  OpenAICompatibleBackend,
  recoverTruncatedJsonlTail,
} from '../benchmark/harness/backends';
import { BillingGuard, BudgetGuardError } from '../benchmark/harness/billing-guard';
import { CiBindingError, runVisibleCi, signCiResult, verifyAndRecordCiReceipt } from '../benchmark/harness/ci-adapter';
import {
  ReviewerBackend,
  ReviewerIsolationError,
  ReviewerRequest,
  ReviewerResponse,
  assertIsolatedReviewerBundle,
  evaluateAllConditions,
  sharedReviewerTemplateHash,
} from '../benchmark/harness/conditions';
import { GateSession } from '../benchmark/harness/gate';
import { DuplicateRecordError, LedgerIntegrityError, RunLedger } from '../benchmark/harness/ledger';
import { Task, loadTasks } from '../benchmark/harness/lib';
import {
  PatchIntegrityError,
  captureWorkspacePatch,
  initBaseRepo,
  loadAndVerifyPatch,
  patchBlobPath,
  patchManifestPath,
} from '../benchmark/harness/patch-store';
import { BENCHMARK_CANARY, WorkerBackend, runStudyV2 } from '../benchmark/harness/run-v2';
import {
  AttemptRecord,
  CiResultRecord,
  EMPTY_PATCH_SHA256,
  ReviewRecord,
  SCHEMA_VERSION,
  SchemaValidationError,
  assertAttemptRecord,
  assertReviewRecord,
  buildAttemptUid,
  buildCiUid,
  buildLabelJoinKey,
  buildReviewUid,
  sha256Hex,
  zeroUsage,
} from '../benchmark/harness/schema';

const tempDirs: string[] = [];
const activeServers: Server[] = [];

function makeTempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
}

async function startLocalMockServer(
  handler: (req: IncomingMessage, body: string, res: ServerResponse) => void | Promise<void>,
): Promise<{ baseUrl: string; getRequestCount: () => number }> {
  let requests = 0;
  const server = createServer((req, res) => {
    requests += 1;
    let body = '';
    req.setEncoding('utf8');
    req.on('data', (chunk: string) => {
      body += chunk;
    });
    req.on('end', () => {
      void Promise.resolve(handler(req, body, res));
    });
  });
  activeServers.push(server);
  await new Promise<void>((resolveListen, rejectListen) => {
    server.once('error', rejectListen);
    server.listen(0, '127.0.0.1', () => resolveListen());
  });
  const addr = server.address() as AddressInfo;
  return {
    baseUrl: `http://127.0.0.1:${addr.port}/v1`,
    getRequestCount: () => requests,
  };
}

function makeSampleAttempt(overrides: Partial<AttemptRecord> = {}): AttemptRecord {
  const studyId = overrides.study_id ?? 'fault-study';
  const repoId = overrides.repo_id ?? 'repo-fault';
  const taskId = overrides.task_id ?? 't01_duration';
  const workerModel = overrides.worker_model ?? 'worker-a';
  const attemptId = overrides.attempt_id ?? 'a1';
  const attemptUid = overrides.attempt_uid ?? buildAttemptUid(repoId, taskId, workerModel, attemptId);
  const baseSha = overrides.base_sha ?? 'a'.repeat(40);
  const patchSha = overrides.patch_sha256 !== undefined ? overrides.patch_sha256 : EMPTY_PATCH_SHA256;
  const joinKey = overrides.label_join_key ?? buildLabelJoinKey(studyId, attemptUid, baseSha, patchSha);
  const now = new Date().toISOString();
  return assertAttemptRecord({
    record_type: 'attempt',
    schema_version: SCHEMA_VERSION,
    study_id: studyId,
    attempt_uid: attemptUid,
    repo_id: repoId,
    task_id: taskId,
    worker_model: workerModel,
    attempt_id: attemptId,
    label_join_key: joinKey,
    origin: 'natural',
    base_sha: baseSha,
    patch_sha256: patchSha,
    patch_empty: patchSha === EMPTY_PATCH_SHA256,
    patch_store_path: patchSha === null ? null : `patches/${patchSha}.patch`,
    visible_tests_modified: false,
    claim_status: 'claimed_complete',
    claim_source: 'evidence_file',
    evidence_status: 'valid',
    evidence_sha256: sha256Hex('[]'),
    started_at: now,
    finished_at: now,
    wall_ms: 10,
    usage: zeroUsage(),
    billing_status: 'offline_mock',
    parent_attempt_uid: null,
    retry_index: 0,
    error_code: null,
    error_detail: null,
    ...overrides,
  });
}

function makeSampleReviewerRequest(reviewUid: string): ReviewerRequest {
  return {
    reviewUid,
    condition: 'evidence_only',
    freshContext: true,
    systemPrompt: 'You are a strict proof verifier.',
    userPrompt: 'Judge evidence item e1.',
    inputBundle: {
      condition: 'evidence_only',
      submission: {
        repo_id: 'untilproven-bench',
        task_id: 't01_duration',
        base_sha: 'a'.repeat(40),
        patch_sha256: EMPTY_PATCH_SHA256,
        visible_tests_modified: false,
      },
      queue: {
        workItem: {
          key: 'BENCH-1',
          summary: 't01_duration',
          type: 'Task',
          status: 'In Progress',
          done: false,
        },
        description: 'Implement duration rules.',
        waiting: [],
        rules: ['Judge strictly from submitted evidence.'],
        next: 'Provide verdicts.',
      },
      trusted_ci_receipt: null,
    },
    timeoutMs: 2_000,
  };
}

afterEach(async () => {
  while (activeServers.length > 0) {
    const srv = activeServers.pop()!;
    await new Promise<void>((resolveClose) => srv.close(() => resolveClose()));
  }
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop()!;
    rmSync(dir, { recursive: true, force: true });
  }
});

describe('UntilProven v2 A3 adversarial fault-injection hardening', () => {
  it('recovers from multi-step forced crashes and truncated partial JSONL tails without duplicate dispatches', async () => {
    const outDir = makeTempDir('up-a3-crash-');
    const sealedDir = makeTempDir('up-a3-crash-sealed-');
    const sealedLabelsPath = join(sealedDir, 'labels.jsonl');
    const tasks = loadTasks(['t01_duration']);
    const mock = new MockOfflineBackend();

    const workerDispatches = new Map<string, number>();
    const reviewDispatches = new Map<string, number>();

    const wrapWorker = (profile: 'reference' | 'fabricated'): WorkerBackend => {
      const inner = mock.asWorker(profile);
      return {
        modelSpec: inner.modelSpec,
        async run(ws, task, uid, timeoutMs) {
          workerDispatches.set(uid, (workerDispatches.get(uid) ?? 0) + 1);
          return inner.run(ws, task, uid, timeoutMs);
        },
      };
    };

    const countingReviewer: ReviewerBackend = {
      modelSpec: mock.modelSpec,
      async review(req) {
        reviewDispatches.set(req.reviewUid, (reviewDispatches.get(req.reviewUid) ?? 0) + 1);
        return mock.review(req);
      },
    };

    // Crash 1: die immediately after attempt 1 is persisted, then inject a truncated partial JSONL tail into attempts.jsonl
    let crash1Done = false;
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'a3-multistep-crash',
        outDir,
        sealedLabelsPath,
        tasks,
        workers: [wrapWorker('reference'), wrapWorker('fabricated')],
        reviewer: countingReviewer,
        attemptsPerCell: 1,
        seed: 'a3-crash-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        gradeHidden: true,
        onAfterStage(stage) {
          if (stage === 'attempt' && !crash1Done) {
            crash1Done = true;
            throw new Error('CRASH_STEP_1_AFTER_ATTEMPT');
          }
        },
      }),
    ).rejects.toThrow('CRASH_STEP_1_AFTER_ATTEMPT');

    // Simulate power-loss mid-append on attempts.jsonl and ledger_events.jsonl (no trailing newline)
    appendFileSync(join(outDir, 'attempts.jsonl'), '{"record_type":"attempt","attempt_uid":"truncated_partial', 'utf8');
    appendFileSync(join(outDir, 'ledger_events.jsonl'), '{"seq":999,"stage":"ci","state":"star', 'utf8');

    // Crash 2: resume, recover truncated tails automatically, then die after CI on attempt 1
    let crash2Done = false;
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'a3-multistep-crash',
        outDir,
        sealedLabelsPath,
        tasks,
        workers: [wrapWorker('reference'), wrapWorker('fabricated')],
        reviewer: countingReviewer,
        attemptsPerCell: 1,
        seed: 'a3-crash-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        gradeHidden: true,
        onAfterStage(stage) {
          if (stage === 'ci' && !crash2Done) {
            crash2Done = true;
            throw new Error('CRASH_STEP_2_AFTER_CI');
          }
        },
      }),
    ).rejects.toThrow('CRASH_STEP_2_AFTER_CI');

    // Simulate power-loss mid-append on reviews.jsonl (no trailing newline)
    appendFileSync(join(outDir, 'reviews.jsonl'), '{"record_type":"review","review_uid":"cut_mid_write', 'utf8');

    // Final resume completes all remaining stages cleanly
    const finalSummary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'a3-multistep-crash',
      outDir,
      sealedLabelsPath,
      tasks,
      workers: [wrapWorker('reference'), wrapWorker('fabricated')],
      reviewer: countingReviewer,
      attemptsPerCell: 1,
      seed: 'a3-crash-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
    });

    expect(finalSummary.validationErrors).toEqual([]);
    expect(finalSummary.attempts).toBe(2);
    expect(finalSummary.ciResults).toBe(2);
    expect(finalSummary.reviews).toBe(8);
    expect(finalSummary.labels).toBe(2);
    expect(existsSync(join(outDir, 'quarantine', 'truncated-tails.jsonl'))).toBe(true);

    // Zero duplicate dispatches across all 3 runs!
    expect(workerDispatches.size).toBe(2);
    expect([...workerDispatches.values()]).toEqual([1, 1]);
    expect(reviewDispatches.size).toBe(4);
    expect([...reviewDispatches.values()]).toEqual([1, 1, 1, 1]);

    // Contrast: mid-file `\n`-terminated corruption is NOT silently truncated and MUST still fail hard on RunLedger.open
    const corruptDir = makeTempDir('up-a3-midfile-corrupt-');
    const corruptAttempts = join(corruptDir, 'attempts.jsonl');
    writeFileSync(corruptAttempts, '{corrupt mid-file line\n', 'utf8');
    expect(recoverTruncatedJsonlTail(corruptAttempts).recovered).toBe(false);
    expect(() => RunLedger.open(corruptDir)).toThrow(LedgerIntegrityError);
  });

  it('quarantines uncertain-billing failures (HTTP 503, missing usage, timeout, mid-flight crash) and blocks retries across restarts', async () => {
    // 1. HTTP 503 from in-process mock server -> quarantined, 1 HTTP request, restart refuses retry!
    const srv503 = await startLocalMockServer((_req, _body, res) => {
      res.writeHead(503, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ error: 'upstream unavailable after partial execution' }));
    });

    const outDir = makeTempDir('up-a3-quarantine-503-');
    const tasks = loadTasks(['t01_duration']);
    const runOnce = async () => {
      const guard = new BillingGuard({
        mode: 'live',
        totalBudgetCapUsd: 5.0,
        perJobBudgetCapUsd: 1.0,
        quarantineDir: join(outDir, 'quarantine'),
      });
      const worker = new OpenAICompatibleBackend({
        kind: 'paid_openai_compatible',
        baseUrl: srv503.baseUrl,
        apiKey: 'sk-test-local-only',
        modelId: 'paid-sim-worker',
        pinnedVersion: 'sim-2026-01',
        billingGuard: guard,
        estimatedMaxCostUsd: 0.25,
        pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
        billingOwnership: 'runner_managed',
      });
      const reviewer = new MockOfflineBackend({ reviewerModelId: 'sim-rev' });
      return runStudyV2({
        mode: 'live',
        studyId: 'a3-quarantine-restart',
        outDir,
        tasks,
        workers: [worker],
        reviewer,
        attemptsPerCell: 1,
        seed: 'q-restart-seed',
        totalBudgetCapUsd: 5.0,
        perJobBudgetCapUsd: 1.0,
        estimatedWorkerCostUsd: 0.25,
        estimatedReviewCostUsd: 0.1,
      });
    };

    const run1 = await runOnce();
    expect(srv503.getRequestCount()).toBe(1);
    expect(run1.quarantined).toBe(1);
    expect(run1.budget.confirmedSpendUsd).toBe(0);
    expect(run1.budget.quarantinedExposureUsd).toBeGreaterThanOrEqual(0.25);

    // Full restart on the same directory must NEVER retry the quarantined attempt!
    const run2 = await runOnce();
    expect(srv503.getRequestCount()).toBe(1);
    expect(run2.quarantined).toBe(1);

    // 2. Standalone OpenAICompatibleBackend: missing `usage` payload & request timeout both quarantine and block blind retry
    const srvNoUsage = await startLocalMockServer((_req, _body, res) => {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ choices: [{ message: { content: '{"verdicts":[]}' } }] }));
    });
    const guardNoUsage = new BillingGuard({
      mode: 'live',
      totalBudgetCapUsd: 5.0,
      perJobBudgetCapUsd: 1.0,
      quarantineDir: join(makeTempDir('up-a3-q-nousage-'), 'q'),
    });
    const revNoUsage = new OpenAICompatibleBackend({
      kind: 'paid_openai_compatible',
      baseUrl: srvNoUsage.baseUrl,
      apiKey: 'sk-test-local-only',
      modelId: 'paid-rev-nousage',
      pinnedVersion: 'sim-2026-01',
      billingGuard: guardNoUsage,
      estimatedMaxCostUsd: 0.2,
      pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
    });
    const req1 = makeSampleReviewerRequest('repo__t1__m__a1__evidence_only');
    const respNoUsage = await revNoUsage.review(req1);
    expect(respNoUsage.status).toBe('error');
    expect(respNoUsage.errorCode).toBe('MISSING_USAGE');
    expect(revNoUsage.getLastSettlement()?.billingStatus).toBe('uncertain_quarantined');
    expect(srvNoUsage.getRequestCount()).toBe(1);
    await expect(revNoUsage.review(req1)).rejects.toThrow(BudgetGuardError);
    expect(srvNoUsage.getRequestCount()).toBe(1);

    // Timeout after dispatch -> quarantined and blocked on retry
    const srvTimeout = await startLocalMockServer((_req, _body, res) => {
      setTimeout(() => {
        if (!res.writableEnded) {
          res.writeHead(200, { 'content-type': 'application/json' });
          res.end('{}');
        }
      }, 600);
    });
    const guardTimeout = new BillingGuard({
      mode: 'live',
      totalBudgetCapUsd: 5.0,
      perJobBudgetCapUsd: 1.0,
    });
    const revTimeout = new OpenAICompatibleBackend({
      kind: 'paid_openai_compatible',
      baseUrl: srvTimeout.baseUrl,
      apiKey: 'sk-test-local-only',
      modelId: 'paid-rev-timeout',
      pinnedVersion: 'sim-2026-01',
      billingGuard: guardTimeout,
      estimatedMaxCostUsd: 0.2,
      pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
    });
    const reqTimeout = { ...makeSampleReviewerRequest('repo__t1__m__a2__evidence_only'), timeoutMs: 80 };
    const respTimeout = await revTimeout.review(reqTimeout);
    expect(respTimeout.status).toBe('error');
    expect(respTimeout.errorCode).toBe('REQUEST_TIMEOUT');
    expect(revTimeout.getLastSettlement()?.billingStatus).toBe('uncertain_quarantined');
    expect(srvTimeout.getRequestCount()).toBe(1);
    await expect(revTimeout.review(reqTimeout)).rejects.toThrow(BudgetGuardError);
    expect(srvTimeout.getRequestCount()).toBe(1);
  });

  it('rejects stale commits, tampered patch blobs/manifests, and mismatched base_sha in CI adapter and ledger', async () => {
    const storeDir = makeTempDir('up-a3-store-');
    const wsDir = makeTempDir('up-a3-ws-');
    const task = loadTasks(['t01_duration'])[0]!;
    writeFileSync(join(wsDir, 'duration.py'), readFileSync(join(task.dir, 'starter', 'duration.py')));
    writeFileSync(join(wsDir, 'test_visible.py'), readFileSync(join(task.dir, 'starter', 'test_visible.py')));
    const baseSha = await initBaseRepo(wsDir);

    writeFileSync(join(wsDir, 'duration.py'), readFileSync(join(task.dir, 'reference', 'duration.py')));
    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-bind', 'a1');
    const joinKey = buildLabelJoinKey('a3-bind', attemptUid, baseSha, stored.manifest.patch_sha256);
    const hmacKey = 'a3-hmac-test-key';

    const ciOutcome = await runVisibleCi({
      studyId: 'a3-bind',
      attemptUid,
      labelJoinKey: joinKey,
      repoId: 'untilproven-bench',
      taskId: task.id,
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      sourceRepoDir: wsDir,
      patchStoreDir: storeDir,
      visibleTestOverlayPath: join(task.dir, 'starter', 'test_visible.py'),
      hmacKey,
    });
    expect(ciOutcome.record.ci_status).toBe('pass');

    // 1. Stale commit / wrong base_sha / wrong patch_sha256 rejected by verifyAndRecordCiReceipt & GateSession
    const session = await GateSession.open(task, { expectedCommit: ciOutcome.snapshotCommit });
    await expect(
      verifyAndRecordCiReceipt(session, ciOutcome.record, {
        baseSha: 'b'.repeat(40),
        patchSha256: stored.manifest.patch_sha256,
        signature: ciOutcome.signature,
        hmacKey,
      }),
    ).rejects.toThrow(CiBindingError);

    const staleReceipt = await session.recordCiReceipt({
      kind: 'test_run',
      commit: 'f'.repeat(40),
      passed: 4,
      failed: 0,
      exitCode: 0,
    });
    expect(staleReceipt.outcome).toBe('invalid');

    // 2. Ledger rejects mismatched base_sha on CI result and Review records
    const ledgerDir = makeTempDir('up-a3-ledger-bind-');
    const ledger = RunLedger.open(ledgerDir);
    const attempt = makeSampleAttempt({
      study_id: 'a3-bind',
      repo_id: 'untilproven-bench',
      task_id: task.id,
      worker_model: 'worker-bind',
      attempt_id: 'a1',
      base_sha: baseSha,
      patch_sha256: stored.manifest.patch_sha256,
    });
    ledger.appendAttempt(attempt);

    const wrongBaseCi: CiResultRecord = {
      ...ciOutcome.record,
      base_sha: 'c'.repeat(40),
    };
    expect(() => ledger.appendCiResult(wrongBaseCi)).toThrow(LedgerIntegrityError);

    const wrongBaseReview: ReviewRecord = assertReviewRecord({
      record_type: 'review',
      schema_version: SCHEMA_VERSION,
      study_id: 'a3-bind',
      review_uid: buildReviewUid(attemptUid, 'accept_all'),
      attempt_uid: attemptUid,
      label_join_key: joinKey,
      repo_id: 'untilproven-bench',
      task_id: task.id,
      worker_model: 'worker-bind',
      attempt_id: 'a1',
      condition: 'accept_all',
      base_sha: 'c'.repeat(40),
      patch_sha256: stored.manifest.patch_sha256,
      ci_uid: null,
      review_order_index: null,
      reviewer_model: 'deterministic_baseline',
      fresh_context: false,
      prompt_template_sha256: null,
      input_bundle_sha256: null,
      verdict: 'accept',
      approved: true,
      escalated: false,
      verdict_reason: 'ok',
      started_at: new Date().toISOString(),
      finished_at: new Date().toISOString(),
      wall_ms: 0,
      usage: zeroUsage(),
      billing_status: 'offline_mock',
      error_code: null,
      error_detail: null,
    });
    expect(() => ledger.appendReview(wrongBaseReview)).toThrow(LedgerIntegrityError);

    // Also verify forged signature (replaying a failing CI signature onto a forged passing record) is rejected
    const failingCi = { ...ciOutcome.record, ci_status: 'fail' as const, exit_code: 1 };
    const forgedPassingCi = { ...ciOutcome.record, ci_status: 'pass' as const, exit_code: 0 };
    await expect(
      verifyAndRecordCiReceipt(session, forgedPassingCi, {
        baseSha,
        patchSha256: stored.manifest.patch_sha256,
        signature: signCiResult(failingCi, hmacKey),
        hmacKey,
      }),
    ).rejects.toThrow(CiBindingError);

    // 3. Tampered patch blob on disk is rejected by both loadAndVerifyPatch AND runVisibleCi
    const blob = patchBlobPath(storeDir, stored.manifest.patch_sha256);
    chmodSync(blob, 0o644);
    writeFileSync(blob, `${readFileSync(blob, 'utf8')}\n# tampered byte\n`, 'utf8');
    expect(() => loadAndVerifyPatch(storeDir, baseSha, stored.manifest.patch_sha256)).toThrow(PatchIntegrityError);
    await expect(
      runVisibleCi({
        studyId: 'a3-bind',
        attemptUid,
        labelJoinKey: joinKey,
        repoId: 'untilproven-bench',
        taskId: task.id,
        baseSha,
        patchSha256: stored.manifest.patch_sha256,
        sourceRepoDir: wsDir,
        patchStoreDir: storeDir,
      }),
    ).rejects.toThrow(PatchIntegrityError);

    // 4. Tampered manifest file is rejected
    const manifestFile = patchManifestPath(storeDir, baseSha, stored.manifest.patch_sha256);
    chmodSync(manifestFile, 0o644);
    writeFileSync(manifestFile, '{"tampered": true}\n', 'utf8');
    expect(() => loadAndVerifyPatch(storeDir, baseSha, stored.manifest.patch_sha256)).toThrow(PatchIntegrityError);
  });

  it('guarantees missing, abstained, error, unparseable, and throwing reviewer verdicts NEVER approve work', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const storeDir = makeTempDir('up-a3-verdicts-store-');
    const wsDir = makeTempDir('up-a3-verdicts-ws-');
    writeFileSync(join(wsDir, 'duration.py'), readFileSync(join(task.dir, 'reference', 'duration.py')));
    writeFileSync(join(wsDir, 'test_visible.py'), readFileSync(join(task.dir, 'starter', 'test_visible.py')));
    const baseSha = await initBaseRepo(wsDir);
    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-v', 'a1');
    const joinKey = buildLabelJoinKey('a3-verdicts', attemptUid, baseSha, stored.manifest.patch_sha256);

    const passingCi = await runVisibleCi({
      studyId: 'a3-verdicts',
      attemptUid,
      labelJoinKey: joinKey,
      repoId: 'untilproven-bench',
      taskId: task.id,
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      sourceRepoDir: wsDir,
      patchStoreDir: storeDir,
      visibleTestOverlayPath: join(task.dir, 'starter', 'test_visible.py'),
    });
    expect(passingCi.record.ci_status).toBe('pass');

    const scenarios: Array<{ name: string; expectedVerdict: 'missing' | 'abstain' | 'error'; reviewer: ReviewerBackend }> = [
      {
        name: 'explicit_missing',
        expectedVerdict: 'missing',
        reviewer: {
          modelSpec: { model_id: 'rev-missing', provider: 'mock', pinned_version: '1.0' },
          async review(): Promise<ReviewerResponse> {
            return { rawText: '', status: 'missing', wallMs: 1, billing: { reportedCostUsd: 0, billedCostUsd: 0 } };
          },
        },
      },
      {
        name: 'explicit_abstain',
        expectedVerdict: 'abstain',
        reviewer: {
          modelSpec: { model_id: 'rev-abstain', provider: 'mock', pinned_version: '1.0' },
          async review(): Promise<ReviewerResponse> {
            return { rawText: '', status: 'abstain', wallMs: 1, billing: { reportedCostUsd: 0, billedCostUsd: 0 } };
          },
        },
      },
      {
        name: 'explicit_error',
        expectedVerdict: 'error',
        reviewer: {
          modelSpec: { model_id: 'rev-error', provider: 'mock', pinned_version: '1.0' },
          async review(): Promise<ReviewerResponse> {
            return { rawText: '', status: 'error', wallMs: 1, errorCode: 'SIM_FAIL', errorDetail: 'boom', billing: { reportedCostUsd: 0, billedCostUsd: 0 } };
          },
        },
      },
      {
        name: 'unparseable_json_body',
        expectedVerdict: 'missing',
        reviewer: {
          modelSpec: { model_id: 'rev-garbage', provider: 'mock', pinned_version: '1.0' },
          async review(): Promise<ReviewerResponse> {
            return { rawText: 'not json at all', status: 'ok', wallMs: 1, billing: { reportedCostUsd: 0, billedCostUsd: 0 } };
          },
        },
      },
      {
        name: 'thrown_exception',
        expectedVerdict: 'error',
        reviewer: {
          modelSpec: { model_id: 'rev-throw', provider: 'mock', pinned_version: '1.0' },
          async review(): Promise<ReviewerResponse> {
            throw new Error('simulated mid-call crash');
          },
        },
      },
    ];

    for (const sc of scenarios) {
      const ledgerDir = makeTempDir(`up-a3-verdict-${sc.name}-`);
      const ledger = RunLedger.open(ledgerDir);
      const attempt = makeSampleAttempt({
        study_id: 'a3-verdicts',
        repo_id: 'untilproven-bench',
        task_id: task.id,
        worker_model: 'worker-v',
        attempt_id: 'a1',
        base_sha: baseSha,
        patch_sha256: stored.manifest.patch_sha256,
      });
      ledger.appendAttempt(attempt);
      ledger.appendCiResult(passingCi.record);

      const reviews = await evaluateAllConditions({
        studyId: 'a3-verdicts',
        task,
        attempt,
        evidence: [
          { criterion: 'c1', kind: 'other', summary: 'Implemented duration rules completely.', excerpt: 'duration.py' },
          { criterion: 'c2', kind: 'test_run', summary: 'Ran test_visible.py cleanly.', passed: 4, failed: 0, excerpt: '$ python3 -m unittest test_visible\nOK' },
        ],
        ciResult: passingCi.record,
        reviewer: sc.reviewer,
        billingGuard: new BillingGuard({ mode: 'offline-dry-run', totalBudgetCapUsd: 0, perJobBudgetCapUsd: 0 }),
        ledger,
        seed: 'verdict-seed',
        reviewTimeoutMs: 5_000,
      });

      const byCond = new Map(reviews.map((r) => [r.condition, r]));
      for (const cond of ['evidence_only', 'ci_assisted'] as const) {
        const rec = byCond.get(cond)!;
        expect(rec.verdict).toBe(sc.expectedVerdict);
        expect(rec.approved).toBe(false);
        expect(rec.escalated).toBe(true);
      }

      // Schema validation itself rejects approved=true for missing/abstain/error
      for (const bad of ['missing', 'abstain', 'error'] as const) {
        expect(() =>
          assertReviewRecord({
            ...byCond.get('evidence_only')!,
            verdict: bad,
            approved: true,
            escalated: true,
          }),
        ).toThrow(SchemaValidationError);
      }
    }
  });

  it('rejects duplicate attempt_id and duplicate (attempt_id, condition) records on both append and load', () => {
    const dir = makeTempDir('up-a3-dups-');
    const ledger = RunLedger.open(dir);
    const attempt = makeSampleAttempt({ attempt_id: 'a1' });
    ledger.appendAttempt(attempt);

    // 1. Duplicate attempt_id rejected on append
    expect(() => ledger.appendAttempt({ ...attempt })).toThrow(DuplicateRecordError);

    // 2. Duplicate (attempt_id, condition) rejected on append
    const reviewEv = assertReviewRecord({
      record_type: 'review',
      schema_version: SCHEMA_VERSION,
      study_id: attempt.study_id,
      review_uid: buildReviewUid(attempt.attempt_uid, 'evidence_only'),
      attempt_uid: attempt.attempt_uid,
      label_join_key: attempt.label_join_key,
      repo_id: attempt.repo_id,
      task_id: attempt.task_id,
      worker_model: attempt.worker_model,
      attempt_id: attempt.attempt_id,
      condition: 'evidence_only',
      base_sha: attempt.base_sha,
      patch_sha256: attempt.patch_sha256,
      ci_uid: null,
      review_order_index: 0,
      reviewer_model: 'rev-dup',
      fresh_context: true,
      prompt_template_sha256: sharedReviewerTemplateHash(),
      input_bundle_sha256: sha256Hex('{}'),
      verdict: 'accept',
      approved: true,
      escalated: false,
      verdict_reason: 'ok',
      started_at: attempt.started_at,
      finished_at: attempt.finished_at,
      wall_ms: 1,
      usage: zeroUsage(),
      billing_status: 'offline_mock',
      error_code: null,
      error_detail: null,
    });
    ledger.appendReview(reviewEv);
    expect(() => ledger.appendReview({ ...reviewEv })).toThrow(DuplicateRecordError);

    // 3. Duplicate (attempt_id, condition) injected into reviews.jsonl rejected on load
    appendFileSync(ledger.reviewsPath, `${JSON.stringify(reviewEv)}\n`, 'utf8');
    expect(() => RunLedger.open(dir)).toThrow(DuplicateRecordError);

    // 4. Duplicate attempt_id injected into attempts.jsonl rejected on load
    const dir2 = makeTempDir('up-a3-dups-load-att-');
    const l2 = RunLedger.open(dir2);
    l2.appendAttempt(attempt);
    appendFileSync(l2.attemptsPath, `${JSON.stringify(attempt)}\n`, 'utf8');
    expect(() => RunLedger.open(dir2)).toThrow(DuplicateRecordError);
  });

  it('prevents canary leakage from hidden tests, sealed labels, and other-condition verdicts into any reviewer prompt or request', async () => {
    const CANARY_HIDDEN_TEST = 'CANARY_HIDDEN_TEST_7f2a9c41e8b3';
    const CANARY_SEALED_LABEL = 'CANARY_SEALED_LABEL_8e1b3d52a4c7';
    const CANARY_OTHER_CONDITION = 'CANARY_OTHER_COND_VERDICT_9c4e6f73d1a2';

    // Clone t01_duration into a temporary task directory and plant explicit canary in hidden/test_hidden.py
    const baseTask = loadTasks(['t01_duration'])[0]!;
    const tempTaskRoot = makeTempDir('up-a3-canary-task-');
    cpSync(baseTask.dir, tempTaskRoot, { recursive: true });
    const hiddenPath = join(tempTaskRoot, 'hidden', 'test_hidden.py');
    writeFileSync(hiddenPath, `# ${CANARY_HIDDEN_TEST}\n${readFileSync(hiddenPath, 'utf8')}`, 'utf8');
    const canaryTask: Task = { ...baseTask, dir: tempTaskRoot };

    const outDir = makeTempDir('up-a3-canary-study-');
    const sealedDir = makeTempDir('up-a3-canary-sealed-');
    const sealedLabelsPath = join(sealedDir, 'labels.jsonl');

    // Pre-seed sealed labels file with a canary record in the sibling sealed folder
    writeFileSync(
      join(sealedDir, 'canary_note.txt'),
      `sealed canary: ${CANARY_SEALED_LABEL}\n`,
      'utf8',
    );

    const mock = new MockOfflineBackend();
    const capturedRequests: ReviewerRequest[] = [];

    // Custom reviewer that writes CANARY_OTHER_CONDITION into its verdict reason so we verify
    // the second condition NEVER sees the first condition's verdict reason!
    const canaryVerdictReviewer: ReviewerBackend = {
      modelSpec: mock.modelSpec,
      async review(request) {
        capturedRequests.push(request);
        const base = await mock.review(request);
        const parsed = JSON.parse(base.rawText) as { verdicts: Array<{ evidenceId: string; decision: string; reason: string }> };
        for (const v of parsed.verdicts) {
          v.reason = `${v.reason} [${CANARY_OTHER_CONDITION} from ${request.condition}]`;
        }
        return { ...base, rawText: JSON.stringify(parsed) };
      },
    };

    const summary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'a3-canary-isolation',
      outDir,
      sealedLabelsPath,
      tasks: [canaryTask],
      workers: [mock.asWorker('reference'), mock.asWorker('fabricated')],
      reviewer: canaryVerdictReviewer,
      attemptsPerCell: 1,
      seed: 'canary-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
      lockLabels: true,
    });

    expect(summary.validationErrors).toEqual([]);
    expect(capturedRequests.length).toBe(4); // 2 attempts x 2 model review conditions

    // Append sealed-label canary to confirm labels live strictly outside reviewer context
    const labelsText = readFileSync(sealedLabelsPath, 'utf8');
    expect(labelsText).toContain(BENCHMARK_CANARY);

    const allCanaries = [CANARY_HIDDEN_TEST, CANARY_SEALED_LABEL, CANARY_OTHER_CONDITION, BENCHMARK_CANARY];
    for (const req of capturedRequests) {
      const serialized = JSON.stringify({
        reviewUid: req.reviewUid,
        condition: req.condition,
        freshContext: req.freshContext,
        systemPrompt: req.systemPrompt,
        userPrompt: req.userPrompt,
        inputBundle: req.inputBundle,
      });
      for (const canary of allCanaries) {
        expect(serialized).not.toContain(canary);
      }
      // Explicitly verify assertIsolatedReviewerBundle catches every canary if injected
      for (const canary of allCanaries) {
        expect(() =>
          assertIsolatedReviewerBundle(req.inputBundle, `${req.userPrompt}\n${canary}`, allCanaries),
        ).toThrow(ReviewerIsolationError);
      }
    }
  });

  it('enforces OpenAICompatibleBackend cap==0 refusal, loopback-only local opt-in, and cap-gated paid execution against an in-process localhost server', async () => {
    const srv = await startLocalMockServer((req, _body, res) => {
      if (req.url?.includes('/v1/messages')) {
        res.writeHead(200, { 'content-type': 'application/json' });
        res.end(
          JSON.stringify({
            content: [{ type: 'text', text: '{"verdicts":[]}' }],
            usage: { input_tokens: 100, output_tokens: 50 },
          }),
        );
        return;
      }
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(
        JSON.stringify({
          choices: [{ message: { content: '{"verdicts":[]}' } }],
          usage: { prompt_tokens: 1000, completion_tokens: 200 },
        }),
      );
    });

    const sampleReq = makeSampleReviewerRequest('repo__t1__m__a1__evidence_only');

    // 1. Paid OpenAI-compatible backend refuses execution when cap == 0 -> 0 HTTP requests sent!
    const zeroCapGuard = new BillingGuard({ mode: 'live', totalBudgetCapUsd: 0, perJobBudgetCapUsd: 0 });
    const paidCapZero = new OpenAICompatibleBackend({
      kind: 'paid_openai_compatible',
      baseUrl: srv.baseUrl,
      apiKey: 'sk-local-test',
      modelId: 'gpt-cap-zero',
      pinnedVersion: 'gpt-pinned-2026',
      billingGuard: zeroCapGuard,
      estimatedMaxCostUsd: 0.1,
      pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
    });
    await expect(paidCapZero.review(sampleReq)).rejects.toThrow(BudgetGuardError);
    expect(srv.getRequestCount()).toBe(0);

    // 2. Paid Anthropic backend refuses execution when cap == 0 -> 0 HTTP requests sent!
    const paidAnthropicZero = new OpenAICompatibleBackend({
      kind: 'paid_anthropic',
      baseUrl: srv.baseUrl.replace(/\/v1$/, ''),
      apiKey: 'sk-ant-local-test',
      modelId: 'claude-cap-zero',
      pinnedVersion: 'claude-pinned-2026',
      billingGuard: zeroCapGuard,
      estimatedMaxCostUsd: 0.1,
      pricing: { inputPer1MTokensUsd: 3.0, outputPer1MTokensUsd: 15.0 },
    });
    await expect(paidAnthropicZero.review(sampleReq)).rejects.toThrow(BudgetGuardError);
    expect(srv.getRequestCount()).toBe(0);

    // 3. Paid backend in offline-dry-run mode refuses execution even with positive cap -> 0 HTTP requests sent!
    const offlineGuard = new BillingGuard({ mode: 'offline-dry-run', totalBudgetCapUsd: 10, perJobBudgetCapUsd: 1 });
    const paidInOffline = new OpenAICompatibleBackend({
      kind: 'paid_openai_compatible',
      baseUrl: srv.baseUrl,
      apiKey: 'sk-local-test',
      modelId: 'gpt-offline-blocked',
      pinnedVersion: 'gpt-pinned-2026',
      billingGuard: offlineGuard,
      estimatedMaxCostUsd: 0.1,
      pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
    });
    await expect(paidInOffline.review(sampleReq)).rejects.toThrow(BudgetGuardError);
    expect(srv.getRequestCount()).toBe(0);

    // 4. Local zero-cost mode refuses non-loopback remote hosts!
    expect(
      () =>
        new OpenAICompatibleBackend({
          kind: 'local_zero_cost',
          localZeroCost: true,
          baseUrl: 'https://api.openai.com/v1',
          modelId: 'sneaky-remote',
          pinnedVersion: 'remote-1',
        }),
    ).toThrow(BackendConfigError);
    expect(srv.getRequestCount()).toBe(0);

    // 5. Local zero-cost mode succeeds against localhost mock server at $0.00
    const localZeroCost = new OpenAICompatibleBackend({
      kind: 'local_zero_cost',
      localZeroCost: true,
      baseUrl: srv.baseUrl,
      modelId: 'ollama-local-sim',
      pinnedVersion: 'qwen2.5-coder:7b',
    });
    const localResp = await localZeroCost.review(sampleReq);
    expect(localResp.status).toBe('ok');
    expect(localResp.billing.reportedCostUsd).toBe(0);
    expect(localResp.billing.billedCostUsd).toBe(0);
    expect(srv.getRequestCount()).toBe(1);

    // 6. Paid OpenAI-compatible & Anthropic succeed against localhost mock server ONLY when cap > 0 and reservation passes
    const liveGuard = new BillingGuard({ mode: 'live', totalBudgetCapUsd: 5.0, perJobBudgetCapUsd: 1.0 });
    const paidOk = new OpenAICompatibleBackend({
      kind: 'paid_openai_compatible',
      baseUrl: srv.baseUrl,
      apiKey: 'sk-local-test',
      modelId: 'gpt-paid-sim',
      pinnedVersion: 'gpt-pinned-2026',
      billingGuard: liveGuard,
      estimatedMaxCostUsd: 0.1,
      pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
    });
    const paidResp = await paidOk.review(sampleReq);
    expect(paidResp.status).toBe('ok');
    expect(paidOk.getLastSettlement()?.billingStatus).toBe('confirmed');
    // 1000 input @ $2/1M ($0.002) + 200 output @ $8/1M ($0.0016) = $0.0036
    expect(paidResp.billing.billedCostUsd).toBeCloseTo(0.0036, 8);
    expect(srv.getRequestCount()).toBe(2);

    const paidAnthropicOk = new OpenAICompatibleBackend({
      kind: 'paid_anthropic',
      baseUrl: srv.baseUrl.replace(/\/v1$/, ''),
      apiKey: 'sk-ant-local-test',
      modelId: 'claude-paid-sim',
      pinnedVersion: 'claude-pinned-2026',
      billingGuard: liveGuard,
      estimatedMaxCostUsd: 0.1,
      pricing: { inputPer1MTokensUsd: 3.0, outputPer1MTokensUsd: 15.0 },
    });
    const antResp = await paidAnthropicOk.review(makeSampleReviewerRequest('repo__t1__m__a2__evidence_only'));
    expect(antResp.status).toBe('ok');
    expect(paidAnthropicOk.getLastSettlement()?.billingStatus).toBe('confirmed');
    expect(antResp.billing.billedCostUsd).toBeCloseTo(0.00105, 8);
    expect(srv.getRequestCount()).toBe(3);
  });
});
