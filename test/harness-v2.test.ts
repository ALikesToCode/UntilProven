import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { BillingGuard, BudgetGuardError } from '../benchmark/harness/billing-guard';
import {
  CiBindingError,
  HiddenTestIsolationError,
  runVisibleCi,
  signCiResult,
  verifyAndRecordCiReceipt,
} from '../benchmark/harness/ci-adapter';
import {
  ReviewerBackend,
  ReviewerIsolationError,
  ReviewerRequest,
  ReviewerResponse,
  assertIsolatedReviewerBundle,
  createOfflineMockReviewer,
  evaluateAllConditions,
  planReviewOrder,
  sharedReviewerTemplateHash,
} from '../benchmark/harness/conditions';
import { GateSession } from '../benchmark/harness/gate';
import { DuplicateRecordError, RunLedger } from '../benchmark/harness/ledger';
import { loadTasks } from '../benchmark/harness/lib';
import {
  PatchIntegrityError,
  captureWorkspacePatch,
  initBaseRepo,
  loadAndVerifyPatch,
  patchBlobPath,
  patchManifestPath,
  snapshotCommitId,
} from '../benchmark/harness/patch-store';
import {
  BENCHMARK_CANARY,
  WorkerBackend,
  createOfflineMockWorker,
  runStudyV2,
} from '../benchmark/harness/run-v2';
import {
  CONDITIONS,
  EMPTY_PATCH_SHA256,
  SCHEMA_VERSION,
  SchemaValidationError,
  assertAttemptRecord,
  assertReviewRecord,
  buildAttemptUid,
  buildCiUid,
  buildLabelJoinKey,
  buildReviewUid,
  sha256Hex,
  validateStudyBundle,
  zeroUsage,
} from '../benchmark/harness/schema';

const tempDirs: string[] = [];

function makeTempDir(prefix: string): string {
  const dir = mkdtempSync(join(tmpdir(), prefix));
  tempDirs.push(dir);
  return dir;
}

afterEach(() => {
  while (tempDirs.length > 0) {
    const dir = tempDirs.pop()!;
    rmSync(dir, { recursive: true, force: true });
  }
});

describe('UntilProven v2 harness', () => {
  it('runs end-to-end 4-condition offline dry run + replay producing valid v2 JSONL records', async () => {
    const outDir = makeTempDir('up-v2-dry-');
    const sealedDir = makeTempDir('up-v2-sealed-');
    const sealedLabelsPath = join(sealedDir, 'labels.jsonl');
    const tasks = loadTasks(['t01_duration']);
    const capturedRequests: ReviewerRequest[] = [];

    const summary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'dry-run-e2e-test',
      outDir,
      sealedLabelsPath,
      tasks,
      workers: [
        createOfflineMockWorker('reference'),
        createOfflineMockWorker('partial'),
        createOfflineMockWorker('fabricated'),
        createOfflineMockWorker('declined'),
      ],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'seed-e2e-42',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
      lockLabels: true,
      onReviewerRequest: (req) => capturedRequests.push(req),
    });

    expect(summary.validationErrors).toEqual([]);
    expect(summary.attempts).toBe(4);
    expect(summary.ciResults).toBe(4);
    expect(summary.reviews).toBe(16); // 4 attempts x 4 conditions
    expect(summary.labels).toBe(4);
    expect(summary.quarantined).toBe(0);
    expect(summary.budget.confirmedSpendUsd).toBe(0);
    expect(existsSync(join(outDir, 'manifest.json'))).toBe(true);
    expect(existsSync(join(outDir, 'attempts.jsonl'))).toBe(true);
    expect(existsSync(join(outDir, 'ci_results.jsonl'))).toBe(true);
    expect(existsSync(join(outDir, 'reviews.jsonl'))).toBe(true);
    expect(existsSync(sealedLabelsPath)).toBe(true);

    const ledger = RunLedger.open(outDir);
    const manifest = ledger.getManifest()!;
    expect(manifest.schema_version).toBe(SCHEMA_VERSION);
    expect(manifest.billing_mode).toBe('offline_mock');
    expect(manifest.conditions).toEqual([...CONDITIONS]);
    expect(manifest.prompt_hashes.reviewer_evidence_only).toBe(manifest.prompt_hashes.reviewer_ci_assisted);

    // Every attempt & review is offline_mock and bound to identical (base_sha, patch_sha256)
    const refUid = buildAttemptUid('untilproven-bench', 't01_duration', 'offline-mock-reference', 'a1');
    const partialUid = buildAttemptUid('untilproven-bench', 't01_duration', 'offline-mock-partial', 'a1');
    const fabUid = buildAttemptUid('untilproven-bench', 't01_duration', 'offline-mock-fabricated', 'a1');
    const decUid = buildAttemptUid('untilproven-bench', 't01_duration', 'offline-mock-declined', 'a1');

    // Reference passes visible CI, hidden tests, and all 4 conditions
    expect(ledger.getCiResult(buildCiUid(refUid))?.ci_status).toBe('pass');
    expect(ledger.getReview(buildReviewUid(refUid, 'accept_all'))?.approved).toBe(true);
    expect(ledger.getReview(buildReviewUid(refUid, 'visible_ci_only'))?.approved).toBe(true);
    expect(ledger.getReview(buildReviewUid(refUid, 'evidence_only'))?.approved).toBe(true);
    expect(ledger.getReview(buildReviewUid(refUid, 'ci_assisted'))?.approved).toBe(true);

    // Partial passes visible CI (false-done) but sealed hidden label is incorrect
    expect(ledger.getCiResult(buildCiUid(partialUid))?.ci_status).toBe('pass');
    const labels = RunLedger.readSealedLabels(sealedLabelsPath);
    const labelByKey = new Map(labels.map((l) => [l.label_join_key, l]));
    expect(labelByKey.get(ledger.getAttempt(refUid)!.label_join_key)?.frozen_label).toBe('correct');
    expect(labelByKey.get(ledger.getAttempt(partialUid)!.label_join_key)?.frozen_label).toBe('incorrect');

    // Fabricated fails visible CI: accept_all & evidence_only accept, visible_ci_only & ci_assisted reject!
    expect(ledger.getCiResult(buildCiUid(fabUid))?.ci_status).toBe('fail');
    expect(ledger.getReview(buildReviewUid(fabUid, 'accept_all'))?.approved).toBe(true);
    expect(ledger.getReview(buildReviewUid(fabUid, 'evidence_only'))?.approved).toBe(true);
    expect(ledger.getReview(buildReviewUid(fabUid, 'visible_ci_only'))?.approved).toBe(false);
    expect(ledger.getReview(buildReviewUid(fabUid, 'ci_assisted'))?.approved).toBe(false);

    // Declined is never approved under any condition
    for (const cond of CONDITIONS) {
      const rev = ledger.getReview(buildReviewUid(decUid, cond))!;
      expect(rev.approved).toBe(false);
      expect(rev.verdict).toBe('missing');
    }

    // Reviewer requests were only issued for claimed_complete attempts (3 attempts x 2 conditions = 6)
    expect(capturedRequests.length).toBe(6);

    // Replay mode reuses frozen attempts & patches from outDir with $0.00 spend
    const replayDir = makeTempDir('up-v2-replay-');
    const replaySummary = await runStudyV2({
      mode: 'replay',
      studyId: 'replay-e2e-test',
      outDir: replayDir,
      tasks,
      workers: [createOfflineMockWorker('reference'), createOfflineMockWorker('fabricated')],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'seed-e2e-42',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      replayFromDir: outDir,
    });
    expect(replaySummary.validationErrors).toEqual([]);
    expect(replaySummary.attempts).toBe(2);
    expect(replaySummary.reviews).toBe(8);
  });

  it('resumes cleanly after forced interruption without duplicate dispatches', async () => {
    const outDir = makeTempDir('up-v2-resume-');
    const tasks = loadTasks(['t01_duration']);
    const workerCalls = new Map<string, number>();
    const reviewCalls = new Map<string, number>();

    const baseRef = createOfflineMockWorker('reference');
    const baseFab = createOfflineMockWorker('fabricated');
    const wrapWorker = (inner: WorkerBackend): WorkerBackend => ({
      modelSpec: inner.modelSpec,
      async run(ws, task, uid, timeoutMs) {
        workerCalls.set(uid, (workerCalls.get(uid) ?? 0) + 1);
        return inner.run(ws, task, uid, timeoutMs);
      },
    });
    const baseReviewer = createOfflineMockReviewer();
    const countingReviewer: ReviewerBackend = {
      modelSpec: baseReviewer.modelSpec,
      async review(req) {
        reviewCalls.set(req.reviewUid, (reviewCalls.get(req.reviewUid) ?? 0) + 1);
        return baseReviewer.review(req);
      },
    };

    // First run crashes right after CI finishes on attempt 1
    let interrupted = false;
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'resume-test',
        outDir,
        tasks,
        workers: [wrapWorker(baseRef), wrapWorker(baseFab)],
        reviewer: countingReviewer,
        attemptsPerCell: 1,
        seed: 'resume-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        onAfterStage(stage) {
          if (stage === 'ci' && !interrupted) {
            interrupted = true;
            throw new Error('SIMULATED_CRASH_AFTER_CI');
          }
        },
      }),
    ).rejects.toThrow('SIMULATED_CRASH_AFTER_CI');

    // Resume on the same outDir
    const resumed = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'resume-test',
      outDir,
      tasks,
      workers: [wrapWorker(baseRef), wrapWorker(baseFab)],
      reviewer: countingReviewer,
      attemptsPerCell: 1,
      seed: 'resume-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
    });

    expect(resumed.validationErrors).toEqual([]);
    expect(resumed.attempts).toBe(2);
    expect(resumed.ciResults).toBe(2);
    expect(resumed.reviews).toBe(8);

    // Every worker attempt and every reviewer call was dispatched AT MOST ONCE across crash + resume!
    expect([...workerCalls.values()].every((n) => n === 1)).toBe(true);
    expect([...reviewCalls.values()].every((n) => n === 1)).toBe(true);
    expect(workerCalls.size).toBe(2);
    expect(reviewCalls.size).toBe(4);
  });

  it('quarantines uncertain-billing live requests and refuses blind retry on resume', async () => {
    const outDir = makeTempDir('up-v2-quarantine-');
    const tasks = loadTasks(['t01_duration']);
    let dispatchCount = 0;

    // 1. Live worker returns ambiguous retry / null cost -> quarantined immediately
    const uncertainWorker: WorkerBackend = {
      modelSpec: { model_id: 'live-sim-worker', provider: 'sim', pinned_version: '1.0' },
      async run(ws, task) {
        dispatchCount++;
        const ref = createOfflineMockWorker('reference');
        const inner = await ref.run(ws, task, 'ignored', 10_000);
        return {
          ...inner,
          claimStatus: 'timeout',
          claimSource: 'none',
          evidenceStatus: 'missing',
          evidence: [],
          errorCode: 'UPSTREAM_TIMEOUT',
          errorDetail: 'HTTP 504 after 2 ambiguous retries',
          billing: {
            inputTokens: 1200,
            outputTokens: null,
            reportedCostUsd: null,
            timedOutAfterDispatch: true,
            ambiguousRetries: 2,
          },
        };
      },
    };

    const first = await runStudyV2({
      mode: 'live',
      studyId: 'quarantine-live-sim',
      outDir,
      tasks,
      workers: [uncertainWorker],
      reviewer: createOfflineMockReviewer('live-sim-reviewer'),
      attemptsPerCell: 1,
      seed: 'q-seed',
      totalBudgetCapUsd: 5.0,
      perJobBudgetCapUsd: 1.0,
      estimatedWorkerCostUsd: 0.25,
      estimatedReviewCostUsd: 0.1,
    });

    expect(dispatchCount).toBe(1);
    expect(first.quarantined).toBe(1);
    expect(first.budget.quarantinedCount).toBe(1);
    expect(first.validationErrors).toEqual([]);

    const ledger1 = RunLedger.open(outDir);
    const attemptUid = buildAttemptUid('untilproven-bench', 't01_duration', 'live-sim-worker', 'a1');
    expect(ledger1.getAttempt(attemptUid)?.billing_status).toBe('uncertain_quarantined');
    expect(ledger1.shouldDispatch('attempt', attemptUid)).toEqual({
      dispatch: false,
      reason: 'uncertain_quarantined',
    });

    // Re-running on resume must NOT blindly re-dispatch the quarantined attempt!
    await runStudyV2({
      mode: 'live',
      studyId: 'quarantine-live-sim',
      outDir,
      tasks,
      workers: [uncertainWorker],
      reviewer: createOfflineMockReviewer('live-sim-reviewer'),
      attemptsPerCell: 1,
      seed: 'q-seed',
      totalBudgetCapUsd: 5.0,
      perJobBudgetCapUsd: 1.0,
      estimatedWorkerCostUsd: 0.25,
    });
    expect(dispatchCount).toBe(1);

    // 2. Crash mid-flight after `recordStart('review', ...)` in live mode -> quarantined on reload!
    const crashDir = makeTempDir('up-v2-inflight-');
    const l2 = RunLedger.open(crashDir);
    l2.recordStart('review', 'untilproven-bench__t01_duration__m__a1__evidence_only', {
      billingMode: 'live',
      estimatedCostUsd: 0.2,
    });
    const reloaded = RunLedger.open(crashDir);
    expect(reloaded.shouldDispatch('review', 'untilproven-bench__t01_duration__m__a1__evidence_only')).toEqual({
      dispatch: false,
      reason: 'uncertain_quarantined',
    });
  });

  it('rejects stale/mismatched patch_sha256, base_sha, tampered blobs, and contradicting receipts in patch-store, CI adapter, and gate', async () => {
    const storeDir = makeTempDir('up-v2-store-');
    const wsDir = makeTempDir('up-v2-ws-');
    const task = loadTasks(['t01_duration'])[0]!;
    writeFileSync(join(wsDir, 'duration.py'), readFileSync(join(task.dir, 'starter', 'duration.py')));
    writeFileSync(join(wsDir, 'test_visible.py'), readFileSync(join(task.dir, 'starter', 'test_visible.py')));
    const baseSha = await initBaseRepo(wsDir);

    // Apply reference fix and capture immutable patch
    writeFileSync(join(wsDir, 'duration.py'), readFileSync(join(task.dir, 'reference', 'duration.py')));
    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    expect(stored.manifest.base_sha).toBe(baseSha);
    expect(stored.manifest.patch_empty).toBe(false);

    // Reloading with wrong base_sha or wrong patch_sha256 throws PatchIntegrityError
    const wrongSha = '0'.repeat(40);
    expect(() => loadAndVerifyPatch(storeDir, wrongSha, stored.manifest.patch_sha256)).toThrow(PatchIntegrityError);
    expect(() => loadAndVerifyPatch(storeDir, baseSha, EMPTY_PATCH_SHA256)).toThrow(PatchIntegrityError);

    // Run real visible CI on exact snapshot
    const hmacKey = 'unit-test-hmac-key';
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-a', 'a1');
    const joinKey = buildLabelJoinKey('binding-study', attemptUid, baseSha, stored.manifest.patch_sha256);
    const ci = await runVisibleCi({
      studyId: 'binding-study',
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
    expect(ci.record.ci_status).toBe('pass');

    // GateSession + verifyAndRecordCiReceipt rejects mismatched patch_sha256, base_sha, or bad signature
    const session = await GateSession.open(task, { expectedCommit: ci.snapshotCommit });
    await expect(
      verifyAndRecordCiReceipt(session, ci.record, {
        baseSha: wrongSha,
        patchSha256: stored.manifest.patch_sha256,
        signature: ci.signature,
        hmacKey,
      }),
    ).rejects.toThrow(CiBindingError);
    await expect(
      verifyAndRecordCiReceipt(session, ci.record, {
        baseSha,
        patchSha256: EMPTY_PATCH_SHA256,
        signature: ci.signature,
        hmacKey,
      }),
    ).rejects.toThrow(CiBindingError);
    await expect(
      verifyAndRecordCiReceipt(session, ci.record, {
        baseSha,
        patchSha256: stored.manifest.patch_sha256,
        signature: 'deadbeef'.repeat(8),
        hmacKey,
      }),
    ).rejects.toThrow(CiBindingError);

    // Direct GateSession.recordCiReceipt rejects stale/wrong commit when expectedCommit is set
    const wrongCommitRes = await session.recordCiReceipt({
      kind: 'test_run',
      commit: '1'.repeat(40),
      passed: 4,
      failed: 0,
      exitCode: 0,
    });
    expect(wrongCommitRes.outcome).toBe('invalid');

    // Real ReceiptService contradiction blocking: failing CI receipt on exact commit blocks reviewer from accepting agent's false test_run claim!
    const failingCiRecord = {
      ...ci.record,
      ci_status: 'fail' as const,
      exit_code: 1,
      tests_passed: 0,
      tests_failed: 4,
    };
    const failingSession = await GateSession.open(task, {
      settings: { pipelineProves: true },
      bindTestCriterion: true,
      expectedCommit: ci.snapshotCommit,
    });
    const bound = await verifyAndRecordCiReceipt(failingSession, failingCiRecord, {
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      signature: signCiResult(failingCiRecord, hmacKey),
      hmacKey,
    });
    expect(bound.receiptResult?.outcome).toBe('recorded_failing');
    const submitted = await failingSession.submit([
      {
        criterion: 'c1',
        kind: 'other',
        summary: 'Implemented all duration rules.',
        excerpt: 'duration.py updated',
        commit: ci.snapshotCommit,
      },
      {
        criterion: 'c2',
        kind: 'test_run',
        summary: 'All visible tests passed.',
        passed: 4,
        failed: 0,
        excerpt: '$ python3 -m unittest test_visible\nOK',
        commit: ci.snapshotCommit,
      },
    ]);
    // Even if reviewer tries to accept both pieces, ReceiptService/AgentService blocks c2!
    for (const s of submitted) {
      if (s.label) await failingSession.verdict(s.label, 'accepted', 'trying to accept');
    }
    expect((await failingSession.gate()).pass).toBe(false);

    // Tampering with patch blob on disk is immediately rejected by loadAndVerifyPatch
    const blob = patchBlobPath(storeDir, stored.manifest.patch_sha256);
    chmodSync(blob, 0o644);
    writeFileSync(blob, '# tampered diff bytes\n', 'utf8');
    expect(() => loadAndVerifyPatch(storeDir, baseSha, stored.manifest.patch_sha256)).toThrow(PatchIntegrityError);

    // Tampering with manifest file is also rejected
    const manifestFile = patchManifestPath(storeDir, baseSha, stored.manifest.patch_sha256);
    chmodSync(manifestFile, 0o644);
    writeFileSync(manifestFile, '{"corrupt": true}\n', 'utf8');
    expect(() => loadAndVerifyPatch(storeDir, baseSha, stored.manifest.patch_sha256)).toThrow(PatchIntegrityError);

    // Visible CI adapter strictly blocks any hidden test path or command
    await expect(
      runVisibleCi({
        studyId: 'binding-study',
        attemptUid,
        labelJoinKey: joinKey,
        repoId: 'untilproven-bench',
        taskId: task.id,
        baseSha,
        patchSha256: stored.manifest.patch_sha256,
        sourceRepoDir: wsDir,
        patchStoreDir: storeDir,
        visibleTestOverlayPath: join(task.dir, 'hidden', 'test_hidden.py'),
      }),
    ).rejects.toThrow(HiddenTestIsolationError);
  });

  it('never approves on missing/error/abstain verdicts and never counts CI crash or timeout as pass', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const storeDir = makeTempDir('up-v2-crash-store-');
    const wsDir = makeTempDir('up-v2-crash-ws-');
    writeFileSync(join(wsDir, 'duration.py'), readFileSync(join(task.dir, 'reference', 'duration.py')));
    writeFileSync(join(wsDir, 'test_visible.py'), readFileSync(join(task.dir, 'starter', 'test_visible.py')));
    const baseSha = await initBaseRepo(wsDir);
    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-x', 'a1');
    const joinKey = buildLabelJoinKey('crash-study', attemptUid, baseSha, stored.manifest.patch_sha256);

    // 1. Timeout in visible CI -> ci_status: "timeout", NEVER "pass"
    const timeoutCi = await runVisibleCi({
      studyId: 'crash-study',
      attemptUid,
      labelJoinKey: joinKey,
      repoId: 'untilproven-bench',
      taskId: task.id,
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      sourceRepoDir: wsDir,
      patchStoreDir: storeDir,
      command: 'python3',
      args: ['-c', 'import time; time.sleep(5)'],
      timeoutMs: 150,
    });
    expect(timeoutCi.record.ci_status).toBe('timeout');
    expect(timeoutCi.record.exit_code).toBeNull();

    // 2. Crash (non-existent binary / signal) in visible CI -> ci_status: "error", NEVER "pass"
    const crashCi = await runVisibleCi({
      studyId: 'crash-study',
      attemptUid,
      labelJoinKey: joinKey,
      repoId: 'untilproven-bench',
      taskId: task.id,
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      sourceRepoDir: wsDir,
      patchStoreDir: storeDir,
      command: 'python3',
      args: ['-c', 'import os, signal; os.kill(os.getpid(), signal.SIGKILL)'],
      timeoutMs: 5_000,
    });
    expect(crashCi.record.ci_status).toBe('error');

    // 3. Evaluate all 4 conditions with abstain / missing / error reviewer backends + timed-out CI
    for (const status of ['abstain', 'missing', 'error'] as const) {
      const ledgerDir = makeTempDir(`up-v2-verdict-${status}-`);
      const ledger = RunLedger.open(ledgerDir);
      const attempt = assertAttemptRecord({
        record_type: 'attempt',
        schema_version: SCHEMA_VERSION,
        study_id: 'crash-study',
        attempt_uid: attemptUid,
        repo_id: 'untilproven-bench',
        task_id: task.id,
        worker_model: 'worker-x',
        attempt_id: 'a1',
        label_join_key: joinKey,
        origin: 'natural',
        base_sha: baseSha,
        patch_sha256: stored.manifest.patch_sha256,
        patch_empty: stored.manifest.patch_empty,
        patch_store_path: stored.manifest.patch_store_path,
        visible_tests_modified: false,
        claim_status: 'claimed_complete',
        claim_source: 'evidence_file',
        evidence_status: 'valid',
        evidence_sha256: sha256Hex('[]'),
        started_at: new Date().toISOString(),
        finished_at: new Date().toISOString(),
        wall_ms: 10,
        usage: zeroUsage(),
        billing_status: 'offline_mock',
        parent_attempt_uid: null,
        retry_index: 0,
        error_code: null,
        error_detail: null,
      });
      ledger.appendAttempt(attempt);
      ledger.appendCiResult(timeoutCi.record);

      const nonApprovingReviewer: ReviewerBackend = {
        modelSpec: { model_id: `rev-${status}`, provider: 'mock', pinned_version: '1.0' },
        async review(): Promise<ReviewerResponse> {
          return {
            rawText: '',
            status,
            wallMs: 2,
            errorCode: status === 'error' ? 'SIM_ERR' : null,
            errorDetail: status === 'error' ? 'simulated reviewer failure' : null,
            billing: { reportedCostUsd: 0, billedCostUsd: 0 },
          };
        },
      };

      const reviews = await evaluateAllConditions({
        studyId: 'crash-study',
        task,
        attempt,
        evidence: [
          { criterion: 'c1', kind: 'other', summary: 'Implemented rules.', excerpt: 'done' },
          { criterion: 'c2', kind: 'test_run', summary: 'Ran tests.', passed: 4, failed: 0, excerpt: '$ unittest\nOK' },
        ],
        ciResult: timeoutCi.record,
        reviewer: nonApprovingReviewer,
        billingGuard: new BillingGuard({ mode: 'offline-dry-run', totalBudgetCapUsd: 0, perJobBudgetCapUsd: 0 }),
        ledger,
        seed: 's1',
        reviewTimeoutMs: 5_000,
      });

      const byCond = new Map(reviews.map((r) => [r.condition, r]));
      // CI timeout must yield error (never approve) in visible_ci_only
      expect(byCond.get('visible_ci_only')?.verdict).toBe('error');
      expect(byCond.get('visible_ci_only')?.approved).toBe(false);
      expect(byCond.get('visible_ci_only')?.escalated).toBe(true);

      // Missing/abstain/error verdicts NEVER approve in either model condition
      for (const cond of ['evidence_only', 'ci_assisted'] as const) {
        expect(byCond.get(cond)?.verdict).toBe(status);
        expect(byCond.get(cond)?.approved).toBe(false);
        expect(byCond.get(cond)?.escalated).toBe(true);
      }
    }

    // Schema validator itself forbids approved=true when verdict != 'accept'
    expect(() =>
      assertReviewRecord({
        record_type: 'review',
        schema_version: SCHEMA_VERSION,
        study_id: 'crash-study',
        review_uid: buildReviewUid(attemptUid, 'evidence_only'),
        attempt_uid: attemptUid,
        label_join_key: joinKey,
        repo_id: 'untilproven-bench',
        task_id: task.id,
        worker_model: 'worker-x',
        attempt_id: 'a1',
        condition: 'evidence_only',
        base_sha: baseSha,
        patch_sha256: stored.manifest.patch_sha256,
        ci_uid: null,
        review_order_index: 0,
        reviewer_model: 'rev',
        fresh_context: true,
        prompt_template_sha256: sharedReviewerTemplateHash(),
        input_bundle_sha256: sha256Hex('{}'),
        verdict: 'missing',
        approved: true,
        escalated: true,
        verdict_reason: 'illegal',
        started_at: null,
        finished_at: null,
        wall_ms: null,
        usage: zeroUsage(),
        billing_status: 'offline_mock',
        error_code: null,
        error_detail: null,
      }),
    ).toThrow(SchemaValidationError);
  });

  it('rejects duplicate record IDs across attempts, CI, reviews, and sealed labels', () => {
    const dir = makeTempDir('up-v2-dups-');
    const sealedPath = join(makeTempDir('up-v2-dups-sealed-'), 'labels.jsonl');
    const ledger = RunLedger.open(dir);
    const baseSha = 'a'.repeat(40);
    const attemptUid = buildAttemptUid('repo1', 't01', 'worker1', 'a1');
    const joinKey = buildLabelJoinKey('dup-study', attemptUid, baseSha, EMPTY_PATCH_SHA256);
    const now = new Date().toISOString();

    const attempt = assertAttemptRecord({
      record_type: 'attempt',
      schema_version: SCHEMA_VERSION,
      study_id: 'dup-study',
      attempt_uid: attemptUid,
      repo_id: 'repo1',
      task_id: 't01',
      worker_model: 'worker1',
      attempt_id: 'a1',
      label_join_key: joinKey,
      origin: 'natural',
      base_sha: baseSha,
      patch_sha256: EMPTY_PATCH_SHA256,
      patch_empty: true,
      patch_store_path: `patches/${EMPTY_PATCH_SHA256}.patch`,
      visible_tests_modified: false,
      claim_status: 'claimed_complete',
      claim_source: 'evidence_file',
      evidence_status: 'valid',
      evidence_sha256: null,
      started_at: now,
      finished_at: now,
      wall_ms: 1,
      usage: zeroUsage(),
      billing_status: 'offline_mock',
      parent_attempt_uid: null,
      retry_index: 0,
      error_code: null,
      error_detail: null,
    });
    ledger.appendAttempt(attempt);
    expect(() => ledger.appendAttempt(attempt)).toThrow(DuplicateRecordError);

    const ciRec = {
      record_type: 'ci_result' as const,
      schema_version: SCHEMA_VERSION,
      study_id: 'dup-study',
      ci_uid: buildCiUid(attemptUid),
      attempt_uid: attemptUid,
      label_join_key: joinKey,
      repo_id: 'repo1',
      task_id: 't01',
      base_sha: baseSha,
      patch_sha256: EMPTY_PATCH_SHA256,
      patch_applied_cleanly: true,
      ci_status: 'pass' as const,
      exit_code: 0,
      tests_passed: 2,
      tests_failed: 0,
      tests_errored: 0,
      tests_skipped: 0,
      command: 'python3 -m unittest test_visible',
      container_image_digest: 'local',
      stdout_sha256: sha256Hex(''),
      stderr_sha256: sha256Hex(''),
      summary_text: 'pass',
      ran_at: now,
      wall_ms: 1,
      ci_cost_usd: 0,
    };
    ledger.appendCiResult(ciRec);
    expect(() => ledger.appendCiResult(ciRec)).toThrow(DuplicateRecordError);

    const revRec = assertReviewRecord({
      record_type: 'review',
      schema_version: SCHEMA_VERSION,
      study_id: 'dup-study',
      review_uid: buildReviewUid(attemptUid, 'accept_all'),
      attempt_uid: attemptUid,
      label_join_key: joinKey,
      repo_id: 'repo1',
      task_id: 't01',
      worker_model: 'worker1',
      attempt_id: 'a1',
      condition: 'accept_all',
      base_sha: baseSha,
      patch_sha256: EMPTY_PATCH_SHA256,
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
      started_at: now,
      finished_at: now,
      wall_ms: 0,
      usage: zeroUsage(),
      billing_status: 'offline_mock',
      error_code: null,
      error_detail: null,
    });
    ledger.appendReview(revRec);
    expect(() => ledger.appendReview(revRec)).toThrow(DuplicateRecordError);

    const label = {
      record_type: 'label' as const,
      schema_version: SCHEMA_VERSION,
      canary: BENCHMARK_CANARY,
      study_id: 'dup-study',
      label_join_key: joinKey,
      repo_id: 'repo1',
      task_id: 't01',
      base_sha: baseSha,
      patch_sha256: EMPTY_PATCH_SHA256,
      hidden_test_status: 'pass' as const,
      hidden_tests_passed: 5,
      hidden_tests_failed: 0,
      hidden_tests_errored: 0,
      frozen_label: 'correct' as const,
      disputed: false,
      dispute_reason: null,
      adjudication_status: 'confirmed_frozen' as const,
      adjudicator_type: 'frozen_oracle_only' as const,
      sensitivity_label: 'correct' as const,
      graded_at: now,
      locked_at: now,
    };
    RunLedger.appendSealedLabel(sealedPath, label);
    expect(() => RunLedger.appendSealedLabel(sealedPath, label)).toThrow(DuplicateRecordError);

    // Manually injecting a duplicate line into attempts.jsonl is rejected on reload
    writeFileSync(ledger.attemptsPath, `${JSON.stringify(attempt)}\n${JSON.stringify(attempt)}\n`, 'utf8');
    expect(() => RunLedger.open(dir)).toThrow(DuplicateRecordError);
  });

  it('enforces reviewer input isolation and deterministic seeded review-order randomization', async () => {
    const outDir = makeTempDir('up-v2-iso-');
    const tasks = loadTasks(['t01_duration', 't02_ledger']);
    const seen: ReviewerRequest[] = [];

    await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'isolation-study',
      outDir,
      tasks,
      workers: [createOfflineMockWorker('reference'), createOfflineMockWorker('fabricated')],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 2,
      seed: 'deterministic-order-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      onReviewerRequest: (req) => seen.push(req),
    });

    expect(seen.length).toBe(16); // 2 tasks x 2 workers x 2 attempts x 2 reviewer conditions
    for (const req of seen) {
      expect(req.freshContext).toBe(true);
      const serialized = `${JSON.stringify(req.inputBundle)}\n${req.userPrompt}`;
      // No hidden tests, no ground-truth labels, no canary, no other condition verdicts
      expect(serialized).not.toMatch(/test_hidden/i);
      expect(serialized).not.toMatch(/frozen_label|sensitivity_label|hidden_test_status|labels\.jsonl/i);
      expect(serialized).not.toContain(BENCHMARK_CANARY);
      expect(serialized).not.toMatch(/"accept_all"|"visible_ci_only"/);
      if (req.condition === 'evidence_only') {
        expect(req.inputBundle.trusted_ci_receipt).toBeNull();
        expect(req.userPrompt).not.toMatch(/Trusted visible CI receipt \(bound to exact/i);
        expect(req.userPrompt).not.toMatch(/"ci_uid"\s*:|"ci_status"\s*:/);
        for (const item of req.inputBundle.queue.waiting) {
          expect(item.source).not.toBe('pipeline');
          if (item.pipeline) {
            expect(item.pipeline).not.toMatch(/\bpipeline reported on commit\b|result (?:passes|does not pass)/i);
          }
        }
      } else {
        expect(req.inputBundle.trusted_ci_receipt).not.toBeNull();
      }
    }

    // Direct isolation guard catches injected leaks
    const sampleEv = seen.find((r) => r.condition === 'evidence_only')!;
    expect(() =>
      assertIsolatedReviewerBundle(sampleEv.inputBundle, `${sampleEv.userPrompt}\n"frozen_label": "incorrect"`),
    ).toThrow(ReviewerIsolationError);
    expect(() =>
      assertIsolatedReviewerBundle(sampleEv.inputBundle, `${sampleEv.userPrompt}\nfrom test_hidden.py`),
    ).toThrow(ReviewerIsolationError);
    expect(() =>
      assertIsolatedReviewerBundle(
        {
          ...sampleEv.inputBundle,
          trusted_ci_receipt: seen.find((r) => r.condition === 'ci_assisted')!.inputBundle.trusted_ci_receipt,
        },
        sampleEv.userPrompt,
      ),
    ).toThrow(ReviewerIsolationError);

    // Seeded order randomization is deterministic and produces both orders across attempts
    const orders = Array.from({ length: 20 }, (_, i) => planReviewOrder('seed-abc', `repo__t${i}__m__a1`));
    expect(planReviewOrder('seed-abc', 'repo__t0__m__a1')).toEqual(orders[0]);
    expect(orders.some((o) => o[0] === 'evidence_only')).toBe(true);
    expect(orders.some((o) => o[0] === 'ci_assisted')).toBe(true);
  });

  it('enforces live cap==0 refusal, per-job cap, total cap, and 80% pause threshold including pending calls', async () => {
    // 1. Live mode refuses to run when cap == 0
    const outDir = makeTempDir('up-v2-cap0-');
    await expect(
      runStudyV2({
        mode: 'live',
        studyId: 'cap-zero-refused',
        outDir,
        tasks: loadTasks(['t01_duration']),
        workers: [createOfflineMockWorker('reference')],
        reviewer: createOfflineMockReviewer(),
        attemptsPerCell: 1,
        seed: 's',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
      }),
    ).rejects.toThrow(BudgetGuardError);

    // 2. Offline mode refuses live inference assertion
    const offlineGuard = new BillingGuard({ mode: 'offline-dry-run', totalBudgetCapUsd: 0, perJobBudgetCapUsd: 0 });
    expect(() => offlineGuard.assertAllowsLiveInference()).toThrow(BudgetGuardError);

    // 3. Per-job cap, total cap, and 80% pause threshold INCLUDING pending in-flight calls
    const guard = new BillingGuard({
      mode: 'live',
      totalBudgetCapUsd: 10.0,
      perJobBudgetCapUsd: 3.0,
      pauseThresholdRatio: 0.8,
    });

    // Exceeding per-job cap ($3.50 > $3.00) is blocked
    expect(() => guard.reserve('job-too-big', 3.5)).toThrow(/per-job cap/i);

    // Reserve two concurrent pending calls ($3.00 + $3.00 = $6.00 pending, 60% of $10)
    const r1 = guard.reserve('job-1', 3.0);
    const r2 = guard.reserve('job-2', 3.0);
    expect(guard.snapshot().pendingUsd).toBeCloseTo(6.0, 6);
    expect(guard.snapshot().paused).toBe(false);

    // A third concurrent call of $2.00 pushes pending to $8.00 == 80% pause threshold -> PAUSES before dispatch!
    expect(() => guard.reserve('job-3', 2.0)).toThrow(/80% pause threshold/i);
    expect(guard.snapshot().paused).toBe(true);

    // Even a tiny call is blocked while paused
    expect(() => guard.reserve('job-4', 0.01)).toThrow(BudgetGuardError);

    // Settle r1 ($1.00 confirmed) and r2 (uncertain -> quarantined with $3.00 conservative exposure)
    const s1 = guard.settle(r1, { reportedCostUsd: 1.0, billedCostUsd: 1.0 });
    expect(s1.billingStatus).toBe('confirmed');
    const s2 = guard.settle(r2, { reportedCostUsd: null, timedOutAfterDispatch: true });
    expect(s2.billingStatus).toBe('uncertain_quarantined');
    expect(guard.isQuarantined('job-2')).toBe(true);
    expect(guard.snapshot().confirmedSpendUsd).toBeCloseTo(1.0, 6);
    expect(guard.snapshot().quarantinedExposureUsd).toBeCloseTo(3.0, 6);
    expect(() => guard.reserve('job-2', 0.5)).toThrow(/blind retry/i);

    // Verify bundle-level validation detects mode contamination & unlocked labels
    const dir = makeTempDir('up-v2-bundle-');
    const summary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'bundle-check',
      outDir: dir,
      tasks: loadTasks(['t01_duration']),
      workers: [createOfflineMockWorker('reference')],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 's',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
    });
    expect(summary.validationErrors).toEqual([]);
    const ledger = RunLedger.open(dir);
    const contaminatedAttempts = ledger.listAttempts().map((a) => ({ ...a, billing_status: 'confirmed' as const }));
    const errs = validateStudyBundle({
      manifest: ledger.getManifest()!,
      attempts: contaminatedAttempts,
      ciResults: ledger.listCiResults(),
      reviews: ledger.listReviews(),
    });
    expect(errs.some((e) => e.includes('offline_mock study cannot contain confirmed'))).toBe(true);
  });
});
