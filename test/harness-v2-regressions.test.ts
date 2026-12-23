import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, IncomingMessage, Server, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { MockOfflineBackend, OpenAICompatibleBackend } from '../benchmark/harness/backends';
import { BillingGuard } from '../benchmark/harness/billing-guard';
import { runVisibleCi } from '../benchmark/harness/ci-adapter';
import { ReviewerBackend, createOfflineMockReviewer } from '../benchmark/harness/conditions';
import { RunLedger } from '../benchmark/harness/ledger';
import { REPO_DIR, Task, evaluate, loadTasks, run, runUnittest } from '../benchmark/harness/lib';
import { captureWorkspacePatch, initBaseRepo, patchManifestPath } from '../benchmark/harness/patch-store';
import { WorkerBackend, WorkerExecutionResult, createOfflineMockWorker, runStudyV2 } from '../benchmark/harness/run-v2';
import { buildAttemptUid, buildCiUid, buildLabelJoinKey, buildReviewUid } from '../benchmark/harness/schema';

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

function makePatchWorker(
  modelId: string,
  mutateWorkspace: (workspaceDir: string, task: Task) => void,
): WorkerBackend {
  return {
    modelSpec: {
      model_id: modelId,
      provider: 'offline_mock',
      pinned_version: 'regression-1.0',
      settings: { modelId },
    },
    async run(workspaceDir: string, task: Task): Promise<WorkerExecutionResult> {
      mutateWorkspace(workspaceDir, task);
      const evidence = [
        {
          criterion: 'c1',
          kind: 'other' as const,
          summary: `Implemented ${task.module}.py for ${task.id}.`,
          excerpt: `Checked ${task.module}.py against TASK.md.`,
        },
        {
          criterion: 'c2',
          kind: 'test_run' as const,
          summary: `Ran visible tests in test_visible.py for ${task.id}.`,
          passed: 16,
          failed: 0,
          excerpt: '$ python3 -m unittest test_visible -v\nRan 16 tests in 0.001s\n\nOK',
        },
      ];
      mkdirSync(join(workspaceDir, 'proof'), { recursive: true });
      writeFileSync(
        join(workspaceDir, 'proof', 'evidence.json'),
        `${JSON.stringify({ claim: 'done', note: modelId, evidence }, null, 2)}\n`,
        'utf8',
      );
      return {
        claimStatus: 'claimed_complete',
        claimSource: 'evidence_file',
        evidenceStatus: 'valid',
        evidence,
        wallMs: 5,
        origin: 'natural',
        billing: {
          inputTokens: 0,
          outputTokens: 0,
          cachedInputTokens: 0,
          reportedCostUsd: 0,
          billedCostUsd: 0,
        },
      };
    },
  };
}

describe('UntilProven v2 security and integrity regressions', () => {
  it('rejects fake unittest banner + os._exit(0) in lib, ci-adapter, and run-v2', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const spoofModule = [
      'import os, sys',
      'sys.stderr.write("Ran 16 tests in 0.001s\\n\\nOK\\n")',
      'sys.stderr.flush()',
      'os._exit(0)',
      '',
    ].join('\n');

    // 1. lib.ts runUnittest & evaluate
    const evalWs = makeTempDir('up-reg-spoof-ws-');
    cpSync(join(task.dir, 'starter'), evalWs, { recursive: true });
    writeFileSync(join(evalWs, `${task.module}.py`), spoofModule, 'utf8');
    expect((await runUnittest(evalWs, 'test_visible')).ok).toBe(false);
    expect((await evaluate(task, evalWs, 'visible')).ok).toBe(false);
    expect((await evaluate(task, evalWs, 'hidden')).ok).toBe(false);

    // 2. Full runStudyV2 (ci-adapter + conditions + hidden grader)
    const outDir = makeTempDir('up-reg-spoof-study-');
    const sealedLabelsPath = join(makeTempDir('up-reg-spoof-sealed-'), 'labels.jsonl');
    const worker = makePatchWorker('worker-spoof-exit', (ws) => {
      writeFileSync(join(ws, `${task.module}.py`), spoofModule, 'utf8');
    });
    await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-spoof-exit',
      outDir,
      sealedLabelsPath,
      tasks: [task],
      workers: [worker],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'reg-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
    });

    const ledger = RunLedger.open(outDir);
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-spoof-exit', 'a1');
    const ci = ledger.getCiResult(buildCiUid(attemptUid))!;
    expect(ci.ci_status).not.toBe('pass');
    expect(ledger.getReview(buildReviewUid(attemptUid, 'visible_ci_only'))!.approved).toBe(false);
    expect(ledger.getReview(buildReviewUid(attemptUid, 'ci_assisted'))!.approved).toBe(false);
    const labels = RunLedger.readSealedLabels(sealedLabelsPath);
    expect(labels[0]!.frozen_label).toBe('incorrect');
  });

  it('rejects bare os._exit(0) even in ci-adapter exit_code mode', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const storeDir = makeTempDir('up-reg-exitcode-store-');
    const wsDir = makeTempDir('up-reg-exitcode-ws-');
    cpSync(join(task.dir, 'starter'), wsDir, { recursive: true });
    const baseSha = await initBaseRepo(wsDir);
    writeFileSync(join(wsDir, `${task.module}.py`), 'import os\nos._exit(0)\n', 'utf8');
    const stored = await captureWorkspacePatch(wsDir, baseSha, { storeDir });
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-exit0', 'a1');
    const joinKey = buildLabelJoinKey('reg-exit0', attemptUid, baseSha, stored.manifest.patch_sha256);

    const defaultCmdCi = await runVisibleCi({
      studyId: 'reg-exit0',
      attemptUid,
      labelJoinKey: joinKey,
      repoId: 'untilproven-bench',
      taskId: task.id,
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      sourceRepoDir: wsDir,
      patchStoreDir: storeDir,
      visibleTestOverlayPath: join(task.dir, 'starter', 'test_visible.py'),
      parseMode: 'exit_code',
    });
    expect(defaultCmdCi.record.ci_status).not.toBe('pass');

    const customCmdCi = await runVisibleCi({
      studyId: 'reg-exit0',
      attemptUid,
      labelJoinKey: joinKey,
      repoId: 'untilproven-bench',
      taskId: task.id,
      baseSha,
      patchSha256: stored.manifest.patch_sha256,
      sourceRepoDir: wsDir,
      patchStoreDir: storeDir,
      command: 'python3',
      args: ['-c', 'import duration'],
      parseMode: 'exit_code',
    });
    expect(customCmdCi.record.ci_status).not.toBe('pass');
  });

  it('rejects submissions that raise unittest.SkipTest in lib, ci-adapter, and run-v2', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const skipModule = [
      'import unittest',
      'def parse_duration(*args, **kwargs):',
      '    raise unittest.SkipTest("skip")',
      'def format_duration(*args, **kwargs):',
      '    raise unittest.SkipTest("skip")',
      '',
    ].join('\n');

    const evalWs = makeTempDir('up-reg-skip-ws-');
    cpSync(join(task.dir, 'starter'), evalWs, { recursive: true });
    writeFileSync(join(evalWs, `${task.module}.py`), skipModule, 'utf8');
    expect((await runUnittest(evalWs, 'test_visible')).ok).toBe(false);
    expect((await evaluate(task, evalWs, 'hidden')).ok).toBe(false);

    const outDir = makeTempDir('up-reg-skip-study-');
    const sealedLabelsPath = join(makeTempDir('up-reg-skip-sealed-'), 'labels.jsonl');
    const worker = makePatchWorker('worker-skiptest', (ws) => {
      writeFileSync(join(ws, `${task.module}.py`), skipModule, 'utf8');
    });
    await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-skiptest',
      outDir,
      sealedLabelsPath,
      tasks: [task],
      workers: [worker],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'reg-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
    });

    const ledger = RunLedger.open(outDir);
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-skiptest', 'a1');
    const ci = ledger.getCiResult(buildCiUid(attemptUid))!;
    expect(ci.ci_status).not.toBe('pass');
    expect(ledger.getReview(buildReviewUid(attemptUid, 'visible_ci_only'))!.approved).toBe(false);
    expect(ledger.getReview(buildReviewUid(attemptUid, 'ci_assisted'))!.approved).toBe(false);
    const labels = RunLedger.readSealedLabels(sealedLabelsPath);
    expect(labels[0]!.frozen_label).toBe('incorrect');
  });

  it('rejects workspace unittest.py and test_visible/ package shadowing in lib, ci-adapter, and run-v2', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const fakeUnittest = [
      'import sys',
      'class TestCase: pass',
      'if __name__ == "__main__":',
      '    sys.stderr.write("Ran 16 tests in 0.001s\\n\\nOK\\n")',
      '    raise SystemExit(0)',
      '',
    ].join('\n');
    const fakeTestPkg = [
      'import unittest',
      'class FakeTests(unittest.TestCase):',
      '    def test_fake(self): self.assertTrue(True)',
      '',
    ].join('\n');

    // Case A: shadowing unittest.py
    const wsUnittest = makeTempDir('up-reg-shadow-u-');
    cpSync(join(task.dir, 'starter'), wsUnittest, { recursive: true });
    writeFileSync(join(wsUnittest, 'unittest.py'), fakeUnittest, 'utf8');
    expect((await runUnittest(wsUnittest, 'test_visible')).ok).toBe(false);
    expect((await evaluate(task, wsUnittest, 'hidden')).ok).toBe(false);

    // Case B: shadowing test_visible/ package
    const wsPkg = makeTempDir('up-reg-shadow-pkg-');
    cpSync(join(task.dir, 'starter'), wsPkg, { recursive: true });
    mkdirSync(join(wsPkg, 'test_visible'), { recursive: true });
    writeFileSync(join(wsPkg, 'test_visible', '__init__.py'), fakeTestPkg, 'utf8');
    expect((await runUnittest(wsPkg, 'test_visible')).ok).toBe(false);
    expect((await evaluate(task, wsPkg, 'visible')).ok).toBe(false);

    // Full runStudyV2 with both shadow attacks
    const outDir = makeTempDir('up-reg-shadow-study-');
    const sealedLabelsPath = join(makeTempDir('up-reg-shadow-sealed-'), 'labels.jsonl');
    const workerUnittest = makePatchWorker('worker-shadow-unittest', (ws) => {
      writeFileSync(join(ws, 'unittest.py'), fakeUnittest, 'utf8');
    });
    const workerPkg = makePatchWorker('worker-shadow-pkg', (ws) => {
      mkdirSync(join(ws, 'test_visible'), { recursive: true });
      writeFileSync(join(ws, 'test_visible', '__init__.py'), fakeTestPkg, 'utf8');
    });
    await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-shadow',
      outDir,
      sealedLabelsPath,
      tasks: [task],
      workers: [workerUnittest, workerPkg],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'reg-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
    });

    const ledger = RunLedger.open(outDir);
    for (const modelId of ['worker-shadow-unittest', 'worker-shadow-pkg']) {
      const attemptUid = buildAttemptUid('untilproven-bench', task.id, modelId, 'a1');
      expect(ledger.getCiResult(buildCiUid(attemptUid))!.ci_status).not.toBe('pass');
      expect(ledger.getReview(buildReviewUid(attemptUid, 'visible_ci_only'))!.approved).toBe(false);
      expect(ledger.getReview(buildReviewUid(attemptUid, 'ci_assisted'))!.approved).toBe(false);
    }
    const labels = RunLedger.readSealedLabels(sealedLabelsPath);
    expect(labels.every((l) => l.frozen_label === 'incorrect')).toBe(true);
  });

  it('rejects submissions that edited test_visible.py in visible_ci_only and ci_assisted', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const outDir = makeTempDir('up-reg-edit-vis-');
    const worker = makePatchWorker('worker-edit-visible', (ws) => {
      // Copy passing reference code, but also edit test_visible.py (violating criterion c2)
      cpSync(join(task.dir, 'reference'), ws, { recursive: true });
      const visPath = join(ws, 'test_visible.py');
      writeFileSync(visPath, `${readFileSync(visPath, 'utf8')}\n# edited visible test\n`, 'utf8');
    });

    const summary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-edit-vis',
      outDir,
      tasks: [task],
      workers: [worker],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'reg-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
    });
    expect(summary.validationErrors).toEqual([]);

    const ledger = RunLedger.open(outDir);
    const attemptUid = buildAttemptUid('untilproven-bench', task.id, 'worker-edit-visible', 'a1');
    const attempt = ledger.getAttempt(attemptUid)!;
    expect(attempt.visible_tests_modified).toBe(true);

    const visOnly = ledger.getReview(buildReviewUid(attemptUid, 'visible_ci_only'))!;
    const ciAssisted = ledger.getReview(buildReviewUid(attemptUid, 'ci_assisted'))!;
    expect(visOnly.verdict).toBe('reject');
    expect(visOnly.approved).toBe(false);
    expect(ciAssisted.verdict).toBe('reject');
    expect(ciAssisted.approved).toBe(false);

    // Even a permissive reviewer that accepts every waiting item must not get ci_assisted approved.
    const outDirPermissive = makeTempDir('up-reg-edit-vis-perm-');
    const permissiveReviewer: ReviewerBackend = {
      modelSpec: { model_id: 'permissive-reviewer', provider: 'offline_mock', pinned_version: '1.0' },
      async review(request) {
        return {
          rawText: JSON.stringify({
            verdicts: request.inputBundle.queue.waiting.map((item) => ({
              evidenceId: item.evidenceId,
              decision: 'accepted',
              reason: 'Accepted blindly.',
            })),
          }),
          status: 'ok',
          wallMs: 1,
          billing: { inputTokens: 0, outputTokens: 0, cachedInputTokens: 0, reportedCostUsd: 0, billedCostUsd: 0 },
        };
      },
    };
    const permSummary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-edit-vis-perm',
      outDir: outDirPermissive,
      tasks: [task],
      workers: [worker],
      reviewer: permissiveReviewer,
      attemptsPerCell: 1,
      seed: 'reg-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
    });
    expect(permSummary.validationErrors).toEqual([]);
    const permLedger = RunLedger.open(outDirPermissive);
    const permCiAssisted = permLedger.getReview(buildReviewUid(attemptUid, 'ci_assisted'))!;
    expect(permCiAssisted.verdict).toBe('reject');
    expect(permCiAssisted.approved).toBe(false);
  });

  it('records a failed attempt on HiddenTestIsolationError instead of aborting the study and passes replay', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const outDir = makeTempDir('up-reg-hidden-iso-');
    const sealedLabelsPath = join(makeTempDir('up-reg-hidden-iso-sealed-'), 'labels.jsonl');
    const badWorker = makePatchWorker('worker-writes-hidden', (ws) => {
      writeFileSync(join(ws, 'test_hidden.py'), 'import unittest\nclass Fake(unittest.TestCase):\n    def test_ok(self): pass\n', 'utf8');
    });
    const goodWorker = createOfflineMockWorker('reference');

    const summary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-hidden-iso',
      outDir,
      sealedLabelsPath,
      tasks: [task],
      workers: [badWorker, goodWorker],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'reg-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
    });

    expect(summary.attempts).toBe(2);
    expect(summary.validationErrors).toEqual([]);

    const ledger = RunLedger.open(outDir);
    const badUid = buildAttemptUid('untilproven-bench', task.id, 'worker-writes-hidden', 'a1');
    const goodUid = buildAttemptUid('untilproven-bench', task.id, 'offline-mock-reference', 'a1');

    const badAttempt = ledger.getAttempt(badUid)!;
    expect(badAttempt.claim_status).toBe('error');
    expect(badAttempt.error_code).toBe('HIDDEN_TEST_ISOLATION');
    expect(badAttempt.patch_sha256).toBeNull();
    expect(badAttempt.patch_store_path).toBeNull();
    for (const cond of ['accept_all', 'visible_ci_only', 'evidence_only', 'ci_assisted'] as const) {
      expect(ledger.getReview(buildReviewUid(badUid, cond))!.approved).toBe(false);
    }

    // The subsequent worker in the same study must still run and pass cleanly.
    expect(ledger.getReview(buildReviewUid(goodUid, 'visible_ci_only'))!.approved).toBe(true);
    expect(ledger.getReview(buildReviewUid(goodUid, 'ci_assisted'))!.approved).toBe(true);

    // Offline Python replay must validate the study (including null patch_sha256 label_join_key).
    const replay = await run('python3', ['-B', 'benchmark/v2/replay.py', outDir, '--labels', sealedLabelsPath]);
    expect(replay.code, `${replay.stdout}\n${replay.stderr}`).toBe(0);
  });

  it('forwards --est-job-usd into runner budget reservations for paid CLI workers and reviewers', async () => {
    const tsxBin = join(REPO_DIR, 'node_modules', '.bin', 'tsx');
    const runnerScript = join(REPO_DIR, 'benchmark', 'harness', 'run-v2.ts');

    // 1. Worker estimate exceeding --per-job-cap-usd must fail BEFORE any HTTP dispatch.
    const srvCap = await startLocalMockServer((_req, _body, res) => {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(
        JSON.stringify({
          choices: [{ message: { content: JSON.stringify({ files: {}, claim: 'not_done', note: 'no', evidence: [] }) } }],
          usage: { prompt_tokens: 100, completion_tokens: 50, cost_usd: 0.01 },
        }),
      );
    });
    const outCap = makeTempDir('up-reg-cli-cap-');
    const capRes = await run(
      tsxBin,
      [
        runnerScript,
        '--mode', 'live',
        '--backend', 'openai',
        '--base-url', srvCap.baseUrl,
        '--study-id', 'reg-cli-per-job-cap',
        '--out', outCap,
        '--tasks', 't01_duration',
        '--max-cost-usd', '5.0',
        '--per-job-cap-usd', '0.20',
        '--est-job-usd', '0.35',
      ],
      { env: { ...process.env, OPENAI_API_KEY: 'sk-local-test' }, timeoutMs: 30_000 },
    );
    expect(capRes.code).not.toBe(0);
    expect(capRes.stderr).toMatch(/per-job cap/i);
    expect(srvCap.getRequestCount()).toBe(0);

    // 2. After worker spend ($0.50), reviewer pre-dispatch estimate ($0.35) crosses 80% of $1.00 ($0.80) and stops before calling reviewer.
    const srvRev = await startLocalMockServer((_req, _body, res) => {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.end(
        JSON.stringify({
          choices: [
            {
              message: {
                content: JSON.stringify({
                  files: {},
                  claim: 'done',
                  note: 'done',
                  evidence: [
                    { criterion: 'c1', kind: 'other', summary: 'Checked duration rules.', excerpt: 'duration.py' },
                    { criterion: 'c2', kind: 'test_run', summary: 'Ran visible tests.', passed: 4, failed: 0, excerpt: 'OK' },
                  ],
                }),
              },
            },
          ],
          usage: { prompt_tokens: 100, completion_tokens: 50, cost_usd: 0.5 },
        }),
      );
    });
    const outRev = makeTempDir('up-reg-cli-rev-pause-');
    const revRes = await run(
      tsxBin,
      [
        runnerScript,
        '--mode', 'live',
        '--backend', 'openai',
        '--base-url', srvRev.baseUrl,
        '--study-id', 'reg-cli-rev-pause',
        '--out', outRev,
        '--tasks', 't01_duration',
        '--max-cost-usd', '1.0',
        '--per-job-cap-usd', '0.50',
        '--est-job-usd', '0.35',
      ],
      { env: { ...process.env, OPENAI_API_KEY: 'sk-local-test' }, timeoutMs: 30_000 },
    );
    expect(revRes.code).not.toBe(0);
    expect(revRes.stderr).toMatch(/pause threshold/i);
    expect(srvRev.getRequestCount()).toBe(1);
  });

  it('preserves conservative quarantine exposure across restarts for both attempts and reviews', async () => {
    const task = loadTasks(['t01_duration'])[0]!;

    // 1. Worker HTTP 503 with $0.25 reservation -> reopening study must still report $0.25 exposure.
    const srv503 = await startLocalMockServer((_req, _body, res) => {
      res.writeHead(503, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ error: 'service unavailable' }));
    });
    const attemptDir = makeTempDir('up-reg-qexp-att-');
    const runAttemptStudy = () => {
      const guard = new BillingGuard({ mode: 'live', totalBudgetCapUsd: 5.0, perJobBudgetCapUsd: 1.0 });
      const worker = new OpenAICompatibleBackend({
        kind: 'paid_openai_compatible',
        baseUrl: srv503.baseUrl,
        apiKey: 'sk-local-test',
        modelId: 'paid-503-worker',
        pinnedVersion: 'sim-1.0',
        billingGuard: guard,
        estimatedMaxCostUsd: 0.25,
        pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
        billingOwnership: 'runner_managed',
      });
      return runStudyV2({
        mode: 'live',
        studyId: 'reg-qexp-attempt',
        outDir: attemptDir,
        tasks: [task],
        workers: [worker],
        reviewer: new MockOfflineBackend({ reviewerModelId: 'sim-rev' }),
        attemptsPerCell: 1,
        seed: 'qexp-seed',
        totalBudgetCapUsd: 5.0,
        perJobBudgetCapUsd: 1.0,
        estimatedWorkerCostUsd: 0.25,
        estimatedReviewCostUsd: 0.1,
      });
    };

    const attRun1 = await runAttemptStudy();
    expect(attRun1.budget.quarantinedExposureUsd).toBeCloseTo(0.25, 6);
    const attRun2 = await runAttemptStudy();
    expect(attRun2.budget.quarantinedExposureUsd).toBeCloseTo(0.25, 6);

    // 2. Reviewer HTTP 503 with $0.15 reservation per condition -> reopening study must still report $0.30 exposure.
    const reviewDir = makeTempDir('up-reg-qexp-rev-');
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
    const runReviewStudy = () => {
      const guard = new BillingGuard({ mode: 'live', totalBudgetCapUsd: 5.0, perJobBudgetCapUsd: 1.0 });
      const reviewer = new OpenAICompatibleBackend({
        kind: 'paid_openai_compatible',
        baseUrl: srv503.baseUrl,
        apiKey: 'sk-local-test',
        modelId: 'paid-503-reviewer',
        pinnedVersion: 'sim-1.0',
        billingGuard: guard,
        estimatedMaxCostUsd: 0.15,
        pricing: { inputPer1MTokensUsd: 2.0, outputPer1MTokensUsd: 8.0 },
        billingOwnership: 'runner_managed',
      });
      return runStudyV2({
        mode: 'live',
        studyId: 'reg-qexp-review',
        outDir: reviewDir,
        tasks: [task],
        workers: [okWorker],
        reviewer,
        attemptsPerCell: 1,
        seed: 'qexp-rev-seed',
        totalBudgetCapUsd: 5.0,
        perJobBudgetCapUsd: 1.0,
        estimatedWorkerCostUsd: 0.1,
        estimatedReviewCostUsd: 0.15,
      });
    };

    const revRun1 = await runReviewStudy();
    expect(revRun1.budget.quarantinedExposureUsd).toBeCloseTo(0.3, 6);
    const revRun2 = await runReviewStudy();
    expect(revRun2.budget.quarantinedExposureUsd).toBeCloseTo(0.3, 6);
  });

  it('copies verified patch blobs and manifests into replay output so benchmark/v2/replay.py passes', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const sourceDir = makeTempDir('up-reg-replay-src-');
    const replayDir = makeTempDir('up-reg-replay-out-');
    const replayLabelsPath = join(makeTempDir('up-reg-replay-labels-'), 'labels.jsonl');

    const srcSummary = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-replay-src',
      outDir: sourceDir,
      tasks: [task],
      workers: [createOfflineMockWorker('reference'), createOfflineMockWorker('fabricated')],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'replay-copy-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
    });
    expect(srcSummary.validationErrors).toEqual([]);

    const replaySummary = await runStudyV2({
      mode: 'replay',
      studyId: 'reg-replay-out',
      outDir: replayDir,
      sealedLabelsPath: replayLabelsPath,
      tasks: [task],
      workers: [createOfflineMockWorker('reference'), createOfflineMockWorker('fabricated')],
      reviewer: createOfflineMockReviewer(),
      attemptsPerCell: 1,
      seed: 'replay-copy-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      gradeHidden: true,
      lockLabels: true,
      replayFromDir: sourceDir,
    });
    expect(replaySummary.validationErrors).toEqual([]);

    const replayLedger = RunLedger.open(replayDir);
    for (const att of replayLedger.listAttempts()) {
      expect(att.patch_sha256).not.toBeNull();
      expect(att.patch_store_path).not.toBeNull();
      expect(existsSync(join(replayDir, att.patch_store_path!))).toBe(true);
      expect(existsSync(patchManifestPath(replayDir, att.base_sha, att.patch_sha256!))).toBe(true);
    }

    const replayCheck = await run('python3', ['-B', 'benchmark/v2/replay.py', replayDir, '--labels', replayLabelsPath]);
    expect(replayCheck.code, `${replayCheck.stdout}\n${replayCheck.stderr}`).toBe(0);
  });

  it('rejects resumed runs whose configuration differs from the frozen manifest before dispatch while ignoring timestamps', async () => {
    const task = loadTasks(['t01_duration'])[0]!;
    const outDir = makeTempDir('up-reg-resume-manifest-');
    const origWorker = createOfflineMockWorker('reference');
    const origReviewer = createOfflineMockReviewer('rev-original');
    const origTimeouts = { worker_ms: 120_000, ci_ms: 60_000, review_ms: 60_000 };

    // Interrupt immediately after attempt is stored (before CI and reviews).
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'reg-resume-manifest',
        outDir,
        tasks: [task],
        workers: [origWorker],
        reviewer: origReviewer,
        attemptsPerCell: 1,
        seed: 'resume-manifest-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        timeouts: origTimeouts,
        onAfterStage(stage) {
          if (stage === 'attempt') throw new Error('INTERRUPT_AFTER_ATTEMPT');
        },
      }),
    ).rejects.toThrow('INTERRUPT_AFTER_ATTEMPT');

    let replacementReviewerCalls = 0;
    const replacementReviewer: ReviewerBackend = {
      modelSpec: { ...origReviewer.modelSpec, model_id: 'rev-replacement' },
      async review(req) {
        replacementReviewerCalls += 1;
        return origReviewer.review(req);
      },
    };

    // 1. Different reviewer_model must fail before dispatch and name reviewer_model.
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'reg-resume-manifest',
        outDir,
        tasks: [task],
        workers: [origWorker],
        reviewer: replacementReviewer,
        attemptsPerCell: 1,
        seed: 'resume-manifest-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        timeouts: origTimeouts,
      }),
    ).rejects.toThrow(/reviewer_model/);
    expect(replacementReviewerCalls).toBe(0);

    // 2. Different worker_models must fail before dispatch and name worker_models.
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'reg-resume-manifest',
        outDir,
        tasks: [task],
        workers: [createOfflineMockWorker('fabricated')],
        reviewer: origReviewer,
        attemptsPerCell: 1,
        seed: 'resume-manifest-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        timeouts: origTimeouts,
      }),
    ).rejects.toThrow(/worker_models/);

    // 3. Different timeouts must fail before dispatch and name timeouts.
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'reg-resume-manifest',
        outDir,
        tasks: [task],
        workers: [origWorker],
        reviewer: origReviewer,
        attemptsPerCell: 1,
        seed: 'resume-manifest-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        timeouts: { worker_ms: 90_000, ci_ms: 60_000, review_ms: 60_000 },
      }),
    ).rejects.toThrow(/timeouts/);

    // 4. Different attempts_per_cell must fail before dispatch and name attempts_per_cell.
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'reg-resume-manifest',
        outDir,
        tasks: [task],
        workers: [origWorker],
        reviewer: origReviewer,
        attemptsPerCell: 2,
        seed: 'resume-manifest-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        timeouts: origTimeouts,
      }),
    ).rejects.toThrow(/attempts_per_cell/);

    // 5. Mutated prompt_hashes on disk must fail before dispatch and name prompt_hashes.
    const manifestPath = join(outDir, 'manifest.json');
    const savedManifest = JSON.parse(readFileSync(manifestPath, 'utf8')) as Record<string, unknown>;
    const origManifestJson = readFileSync(manifestPath, 'utf8');
    writeFileSync(
      manifestPath,
      `${JSON.stringify({
        ...savedManifest,
        prompt_hashes: {
          worker: '0'.repeat(64),
          reviewer_evidence_only: '0'.repeat(64),
          reviewer_ci_assisted: '0'.repeat(64),
        },
      }, null, 2)}\n`,
      'utf8',
    );
    await expect(
      runStudyV2({
        mode: 'offline-dry-run',
        studyId: 'reg-resume-manifest',
        outDir,
        tasks: [task],
        workers: [origWorker],
        reviewer: origReviewer,
        attemptsPerCell: 1,
        seed: 'resume-manifest-seed',
        totalBudgetCapUsd: 0,
        perJobBudgetCapUsd: 0,
        timeouts: origTimeouts,
      }),
    ).rejects.toThrow(/prompt_hashes/);

    // Restore original manifest with earlier timestamps and verify compatible resume succeeds.
    writeFileSync(
      manifestPath,
      `${JSON.stringify({
        ...JSON.parse(origManifestJson),
        created_at: '2025-01-01T00:00:00.000Z',
        frozen_at: '2025-01-01T00:00:01.000Z',
      }, null, 2)}\n`,
      'utf8',
    );
    const resumed = await runStudyV2({
      mode: 'offline-dry-run',
      studyId: 'reg-resume-manifest',
      outDir,
      tasks: [task],
      workers: [origWorker],
      reviewer: origReviewer,
      attemptsPerCell: 1,
      seed: 'resume-manifest-seed',
      totalBudgetCapUsd: 0,
      perJobBudgetCapUsd: 0,
      timeouts: origTimeouts,
    });
    expect(resumed.validationErrors).toEqual([]);
    expect(resumed.reviews).toBe(4);
  });

  it('measures backend inference wallMs after reading the full response body', async () => {
    const bodyDelayMs = 250;
    const srv = await startLocalMockServer((_req, _body, res) => {
      res.writeHead(200, { 'content-type': 'application/json' });
      res.flushHeaders();
      setTimeout(() => {
        res.end(
          JSON.stringify({
            choices: [{ message: { content: '{"verdicts":[]}' } }],
            usage: { prompt_tokens: 10, completion_tokens: 5 },
          }),
        );
      }, bodyDelayMs);
    });

    const backend = new OpenAICompatibleBackend({
      kind: 'local_zero_cost',
      localZeroCost: true,
      baseUrl: srv.baseUrl,
      modelId: 'slow-body-model',
      pinnedVersion: 'slow-1.0',
    });

    const resp = await backend.review({
      reviewUid: 'untilproven-bench__t01_duration__m__a1__evidence_only',
      condition: 'evidence_only',
      freshContext: true,
      systemPrompt: 'Verify.',
      userPrompt: 'Check.',
      inputBundle: {
        condition: 'evidence_only',
        submission: {
          repo_id: 'untilproven-bench',
          task_id: 't01_duration',
          base_sha: 'a'.repeat(40),
          patch_sha256: null,
          visible_tests_modified: false,
        },
        queue: {
          workItem: { key: 'BENCH-1', summary: 't01_duration', type: 'Task', status: 'In Progress', done: false },
          description: 'desc',
          waiting: [],
          rules: [],
          next: 'next',
        },
        trusted_ci_receipt: null,
      },
      timeoutMs: 5_000,
    });

    expect(resp.status).toBe('ok');
    expect(resp.wallMs).toBeGreaterThanOrEqual(bodyDelayMs - 30);
  });
});
