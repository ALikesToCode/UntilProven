import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { recoverTruncatedJsonlTail } from '../benchmark/harness/backends';
import { ReviewerBackend, createOfflineMockReviewer } from '../benchmark/harness/conditions';
import { RunLedger } from '../benchmark/harness/ledger';
import { REPO_DIR, loadTasks, run } from '../benchmark/harness/lib';
import {
  applyPatchToCleanCheckout,
  captureWorkspacePatch,
  initBaseRepo,
} from '../benchmark/harness/patch-store';
import { WorkerBackend, createOfflineMockWorker, runStudyV2 } from '../benchmark/harness/run-v2';
import {
  CONDITIONS,
  EMPTY_PATCH_SHA256,
  SCHEMA_VERSION,
  assertAttemptRecord,
  buildAttemptUid,
  buildLabelJoinKey,
  buildReviewUid,
  sha256Hex,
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

describe('UntilProven v2 review fixes', () => {
  it('captures and materializes non-ASCII and whitespace filenames using NUL-delimited git output', async () => {
    const wsDir = makeTempDir('up-fix-utf8-ws-');
    const storeDir = makeTempDir('up-fix-utf8-store-');
    const destDir = makeTempDir('up-fix-utf8-dest-');

    writeFileSync(join(wsDir, 'base.py'), 'x = 1\n', 'utf8');
    const baseSha = await initBaseRepo(wsDir);

    writeFileSync(join(wsDir, 'café.py'), 'VALUE = "crème"\n', 'utf8');
    writeFileSync(join(wsDir, ' spaced .txt'), 'hello\n', 'utf8');

    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    expect(stored.manifest.file_list.map((f) => f.path)).toEqual([' spaced .txt', 'café.py']);
    expect(stored.manifest.file_list.every((f) => f.status === 'added' && f.sha256 !== null)).toBe(true);

    const materialized = await applyPatchToCleanCheckout(
      wsDir,
      destDir,
      baseSha,
      storeDir,
      stored.manifest.patch_sha256,
    );
    expect(materialized.appliedCleanly).toBe(true);
    expect(existsSync(join(destDir, 'café.py'))).toBe(true);
    expect(readFileSync(join(destDir, 'café.py'), 'utf8')).toBe('VALUE = "crème"\n');
    expect(existsSync(join(destDir, ' spaced .txt'))).toBe(true);
    expect(readFileSync(join(destDir, ' spaced .txt'), 'utf8')).toBe('hello\n');
  });

  it('persists one terminal error attempt for an interrupted live worker assignment, keeps quarantine, and includes it in scorer denominators', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const outDir = makeTempDir('up-fix-interrupted-');
    const sealedLabelsPath = join(makeTempDir('up-fix-interrupted-sealed-'), 'labels.jsonl');

    let crashCalls = 0;
    const crashingWorker: WorkerBackend = {
      modelSpec: { model_id: 'live-crash-worker', provider: 'sim', pinned_version: '1.0' },
      async run() {
        crashCalls += 1;
        throw new Error('CRASH_MID_DISPATCH');
      },
    };
    const okWorker: WorkerBackend = {
      modelSpec: { model_id: 'live-ok-worker', provider: 'sim', pinned_version: '1.0' },
      async run(ws, t) {
        const inner = await createOfflineMockWorker('reference').run(ws, t, 'ignored', 10_000);
        return {
          ...inner,
          billing: { inputTokens: 100, outputTokens: 50, cachedInputTokens: 0, reportedCostUsd: 0.01, billedCostUsd: 0.01 },
        };
      },
    };
    const baseRev = createOfflineMockReviewer('live-sim-reviewer');
    const liveReviewer: ReviewerBackend = {
      modelSpec: { model_id: 'live-sim-reviewer', provider: 'sim', pinned_version: '1.0' },
      async review(req) {
        const inner = await baseRev.review(req);
        return {
          ...inner,
          billing: { inputTokens: 50, outputTokens: 20, cachedInputTokens: 0, reportedCostUsd: 0.005, billedCostUsd: 0.005 },
        };
      },
    };

    const runConfig = {
      mode: 'live' as const,
      studyId: 'fix-interrupted-assignment',
      outDir,
      sealedLabelsPath,
      tasks: [task],
      workers: [crashingWorker, okWorker],
      reviewer: liveReviewer,
      attemptsPerCell: 1,
      seed: 'interrupted-seed',
      totalBudgetCapUsd: 5.0,
      perJobBudgetCapUsd: 1.0,
      estimatedWorkerCostUsd: 0.25,
      estimatedReviewCostUsd: 0.05,
      gradeHidden: true,
      lockLabels: true,
    };

    // Run 1 crashes mid-flight after recording worker dispatch start.
    await expect(runStudyV2(runConfig)).rejects.toThrow('CRASH_MID_DISPATCH');
    expect(crashCalls).toBe(1);

    // Run 2 resumes: must NOT retry crashingWorker, must write 1 terminal error attempt, and complete okWorker.
    const resumed = await runStudyV2(runConfig);
    expect(crashCalls).toBe(1);
    expect(resumed.validationErrors).toEqual([]);
    expect(resumed.attempts).toBe(2);
    expect(resumed.reviews).toBe(8);
    expect(resumed.labels).toBe(2);
    expect(resumed.quarantined).toBe(1);
    expect(resumed.budget.quarantinedExposureUsd).toBeCloseTo(0.25, 6);

    const crashUid = buildAttemptUid('untilproven-bench', task.id, 'live-crash-worker', 'a1');
    const ledger = RunLedger.open(outDir);
    const errAttempt = ledger.getAttempt(crashUid);
    expect(errAttempt).toBeDefined();
    expect(errAttempt!.claim_status).toBe('error');
    expect(errAttempt!.billing_status).toBe('uncertain_quarantined');
    expect(errAttempt!.patch_sha256).toBeNull();
    expect(ledger.shouldDispatch('attempt', crashUid)).toEqual({
      dispatch: false,
      reason: 'uncertain_quarantined',
    });
    for (const cond of CONDITIONS) {
      const rev = ledger.getReview(buildReviewUid(crashUid, cond))!;
      expect(rev.approved).toBe(false);
      expect(rev.verdict).toBe('missing');
    }

    // Run 3 resumes again: idempotent, still no retry, no duplicate attempt, exposure preserved.
    const resumedAgain = await runStudyV2(runConfig);
    expect(crashCalls).toBe(1);
    expect(resumedAgain.attempts).toBe(2);
    expect(resumedAgain.quarantined).toBe(1);
    expect(resumedAgain.budget.quarantinedExposureUsd).toBeCloseTo(0.25, 6);

    // Both Python scorers must include the interrupted error attempt in the assigned-run denominator (N=2).
    const scorerRes = await run('python3', [
      '-B', 'benchmark/v2/reference_scorer.py', outDir, '--labels', sealedLabelsPath, '--json',
    ]);
    expect(scorerRes.code, `${scorerRes.stdout}\n${scorerRes.stderr}`).toBe(0);
    const scored = JSON.parse(scorerRes.stdout) as {
      counts: { assigned_runs: number; task_success_count: number; task_success_rate: number; worker_status_counts: { error: number } };
      operational: { worker_quarantined_count: number };
    };
    expect(scored.counts.assigned_runs).toBe(2);
    expect(scored.counts.worker_status_counts.error).toBe(1);
    expect(scored.counts.task_success_count).toBe(1);
    expect(scored.counts.task_success_rate).toBeCloseTo(0.5, 6);
    expect(scored.operational.worker_quarantined_count).toBe(1);

    const replayRes = await run('python3', ['-B', 'benchmark/v2/replay.py', outDir, '--labels', sealedLabelsPath]);
    expect(replayRes.code, `${replayRes.stdout}\n${replayRes.stderr}`).toBe(0);
  });

  it('restores the trailing newline after a complete unterminated JSONL record so subsequent appends stay valid', () => {
    const dir = makeTempDir('up-fix-jsonl-nl-');
    const now = new Date().toISOString();
    const baseSha = 'a'.repeat(40);
    const makeAttempt = (attemptId: string) => {
      const uid = buildAttemptUid('repo1', 't01_duration', 'worker1', attemptId);
      return assertAttemptRecord({
        record_type: 'attempt',
        schema_version: SCHEMA_VERSION,
        study_id: 'jsonl-nl-study',
        attempt_uid: uid,
        repo_id: 'repo1',
        task_id: 't01_duration',
        worker_model: 'worker1',
        attempt_id: attemptId,
        label_join_key: buildLabelJoinKey('jsonl-nl-study', uid, baseSha, EMPTY_PATCH_SHA256),
        origin: 'natural',
        base_sha: baseSha,
        patch_sha256: EMPTY_PATCH_SHA256,
        patch_empty: true,
        patch_store_path: `patches/${EMPTY_PATCH_SHA256}.patch`,
        visible_tests_modified: false,
        claim_status: 'declined',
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
    };

    const a1 = makeAttempt('a1');
    const a2 = makeAttempt('a2');
    const attemptsPath = join(dir, 'attempts.jsonl');
    // Write a complete JSON record WITHOUT trailing newline.
    writeFileSync(attemptsPath, JSON.stringify(a1), 'utf8');

    const recovery = recoverTruncatedJsonlTail(attemptsPath);
    expect(recovery.recovered).toBe(true);
    expect(recovery.truncatedBytes).toBe(0);
    expect(readFileSync(attemptsPath, 'utf8').endsWith('\n')).toBe(true);

    const ledger = RunLedger.open(dir);
    expect(ledger.listAttempts()).toHaveLength(1);
    ledger.appendAttempt(a2);

    // Reopening after the subsequent append must succeed without `Corrupt JSONL` (`}{`).
    const reopened = RunLedger.open(dir);
    expect(reopened.listAttempts().map((a) => a.attempt_id)).toEqual(['a1', 'a2']);
  });

  it('freezes the digest of the scorer itself, so a changed scorer cannot resume a study', async () => {
    const outDir = makeTempDir('up-fix-scorer-sha-');
    const config = {
      mode: 'offline-dry-run' as const,
      studyId: 'fix-scorer-sha',
      outDir,
      tasks: loadTasks(['t01_duration']),
      workers: [createOfflineMockWorker('reference')],
      reviewer: createOfflineMockReviewer('rev-scorer-sha'),
      attemptsPerCell: 1,
      seed: 'scorer-sha-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
    };
    await runStudyV2(config);

    const manifestPath = join(outDir, 'manifest.json');
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
    expect(manifest.scorer_sha256).toBe(sha256Hex(readFileSync(join(REPO_DIR, 'benchmark', 'v2', 'reference_scorer.py'))));

    writeFileSync(manifestPath, JSON.stringify({ ...manifest, scorer_sha256: sha256Hex('another scorer') }));
    await expect(runStudyV2(config)).rejects.toThrow('scorer_sha256');
  });
});
