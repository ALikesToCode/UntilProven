/**
 * Exact-commit visible CI adapter for UntilProven v2.
 *
 * Runs visible CI checks ONLY against the exact immutable `(base_sha, patch_sha256)`
 * snapshot in an isolated clean temp checkout with bounded timeouts.
 * Strictly blocks hidden test access, rejects stale/mismatched commits, and never
 * counts a crash or timeout as a passing check.
 */
import { createHmac, timingSafeEqual } from 'node:crypto';
import { cpSync, existsSync, mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join, relative, resolve } from 'node:path';
import type { ReceiptResult } from '../../src/services/receipts';
import type { GateSession } from './gate';
import { run, runIsolatedUnittest } from './lib';
import { applyPatchToCleanCheckout, loadAndVerifyPatch, snapshotCommitId } from './patch-store';
import {
  CiResultRecord,
  CiStatus,
  SCHEMA_VERSION,
  assertCiResultRecord,
  buildCiUid,
  sha256Hex,
} from './schema';

export class CiBindingError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'CiBindingError';
  }
}

export class HiddenTestIsolationError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'HiddenTestIsolationError';
  }
}

const FORBIDDEN_HIDDEN_PATTERNS = [
  /test_hidden/i,
  /(?:^|[\\/])hidden(?:[\\/]|$)/i,
  /labels\.jsonl/i,
  /(?:^|[\\/])sealed(?:[\\/]|$)/i,
];

/** Rejects any path, command, or checkout file that would expose hidden acceptance tests to visible CI. */
export function assertNoHiddenTestAccess(context: {
  command?: string;
  args?: readonly string[];
  visibleTestOverlayPath?: string | null;
  checkoutDir?: string;
}): void {
  const stringsToCheck: string[] = [];
  if (context.command) stringsToCheck.push(context.command);
  if (context.args) stringsToCheck.push(...context.args);
  if (context.visibleTestOverlayPath) stringsToCheck.push(context.visibleTestOverlayPath);

  for (const item of stringsToCheck) {
    for (const pattern of FORBIDDEN_HIDDEN_PATTERNS) {
      if (pattern.test(item)) {
        throw new HiddenTestIsolationError(`Visible CI blocked forbidden hidden-test reference: "${item}"`);
      }
    }
  }

  if (context.checkoutDir && existsSync(context.checkoutDir)) {
    const stack = [context.checkoutDir];
    while (stack.length > 0) {
      const dir = stack.pop()!;
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        if (entry.name === '.git') continue;
        const full = join(dir, entry.name);
        const rel = relative(context.checkoutDir, full);
        for (const pattern of FORBIDDEN_HIDDEN_PATTERNS) {
          if (pattern.test(entry.name) || pattern.test(rel)) {
            throw new HiddenTestIsolationError(`Visible CI checkout contains forbidden hidden path: "${rel}"`);
          }
        }
        if (entry.isDirectory()) stack.push(full);
      }
    }
  }
}

/** Deterministic canonical payload signed to bind a `CiResultRecord` to its immutable commit & patch. */
function ciSignaturePayload(record: CiResultRecord): string {
  return JSON.stringify({
    schema_version: record.schema_version,
    study_id: record.study_id,
    ci_uid: record.ci_uid,
    attempt_uid: record.attempt_uid,
    label_join_key: record.label_join_key,
    base_sha: record.base_sha,
    patch_sha256: record.patch_sha256,
    patch_applied_cleanly: record.patch_applied_cleanly,
    ci_status: record.ci_status,
    exit_code: record.exit_code,
    stdout_sha256: record.stdout_sha256,
    stderr_sha256: record.stderr_sha256,
  });
}

export function signCiResult(record: CiResultRecord, hmacKey: string): string {
  return createHmac('sha256', hmacKey).update(ciSignaturePayload(record), 'utf8').digest('hex');
}

export function verifyCiResultSignature(record: CiResultRecord, signature: string, hmacKey: string): boolean {
  const expected = signCiResult(record, hmacKey);
  const a = Buffer.from(expected, 'utf8');
  const b = Buffer.from(signature, 'utf8');
  return a.length === b.length && timingSafeEqual(a, b);
}

export interface VisibleCiRequest {
  studyId: string;
  attemptUid: string;
  labelJoinKey: string;
  repoId: string;
  taskId: string;
  baseSha: string;
  patchSha256: string;
  sourceRepoDir: string;
  patchStoreDir: string;
  /** Optional untouched visible test file overlaid onto the clean checkout before running CI. */
  visibleTestOverlayPath?: string;
  /** Optional custom command (defaults to `python3 -I -B -m unittest test_visible -v`). */
  command?: string;
  args?: string[];
  parseMode?: 'unittest' | 'exit_code';
  timeoutMs?: number;
  containerImageDigest?: string | null;
  hmacKey?: string;
}

export interface VisibleCiOutcome {
  record: CiResultRecord;
  snapshotCommit: string;
  signature: string | null;
  stdout: string;
  stderr: string;
}

function parseUnittestOutput(output: string): {
  ran: number | null;
  passed: number | null;
  failed: number | null;
  errored: number | null;
  skipped: number | null;
  hasOkBanner: boolean;
} {
  const ranMatch = /^Ran (\d+) tests?/m.exec(output);
  if (!ranMatch) {
    return { ran: null, passed: null, failed: null, errored: null, skipped: null, hasOkBanner: false };
  }
  const ran = Number(ranMatch[1]);
  const failed = Number(/failures=(\d+)/.exec(output)?.[1] ?? 0);
  const errored = Number(/errors=(\d+)/.exec(output)?.[1] ?? 0);
  const skipped = Number(/skipped=(\d+)/.exec(output)?.[1] ?? 0);
  const passed = Math.max(0, ran - failed - errored - skipped);
  const hasOkBanner = /^OK\b/m.test(output);
  return { ran, passed, failed, errored, skipped, hasOkBanner };
}

function buildSummaryText(
  ciStatus: CiStatus,
  baseSha: string,
  patchSha256: string,
  counts: { passed: number | null; failed: number | null; errored: number | null; skipped: number | null },
  detail: string,
): string {
  const shortBase = baseSha.slice(0, 10);
  const shortPatch = patchSha256.slice(0, 12);
  const countStr =
    counts.passed !== null
      ? ` passed=${counts.passed} failed=${counts.failed ?? 0} errored=${counts.errored ?? 0} skipped=${counts.skipped ?? 0}`
      : '';
  const cleanDetail = detail.replace(/\s+/g, ' ').trim().slice(0, 400);
  return `visible-ci status=${ciStatus} base=${shortBase} patch=${shortPatch}${countStr}${cleanDetail ? ` | ${cleanDetail}` : ''}`;
}

/**
 * Executes visible CI against the exact immutable `(baseSha, patchSha256)` snapshot in a
 * fresh isolated checkout and emits a validated (and optionally HMAC-signed) `CiResultRecord`.
 */
export async function runVisibleCi(request: VisibleCiRequest): Promise<VisibleCiOutcome> {
  const useCustomCommand = request.command !== undefined || request.args !== undefined;
  const command = request.command ?? 'python3';
  const args = request.args ?? ['-I', '-B', '-S', '-m', 'unittest', 'test_visible', '-v'];
  const parseMode = request.parseMode ?? 'unittest';
  const timeoutMs = request.timeoutMs ?? 60_000;
  const commandLine = `${command} ${args.join(' ')}`.trim();

  assertNoHiddenTestAccess({
    command,
    args,
    visibleTestOverlayPath: request.visibleTestOverlayPath ?? null,
  });

  // Verify immutable patch integrity & exact (baseSha, patchSha256) binding before execution.
  loadAndVerifyPatch(request.patchStoreDir, request.baseSha, request.patchSha256);

  const ciUid = buildCiUid(request.attemptUid);
  const started = Date.now();
  const checkoutDir = mkdtempSync(join(tmpdir(), 'up-ci-'));
  try {
    const materialized = await applyPatchToCleanCheckout(
      request.sourceRepoDir,
      checkoutDir,
      request.baseSha,
      request.patchStoreDir,
      request.patchSha256,
    );

    if (!materialized.appliedCleanly) {
      const stderr = materialized.stderr || 'git apply failed on clean base checkout';
      const record = assertCiResultRecord({
        record_type: 'ci_result',
        schema_version: SCHEMA_VERSION,
        study_id: request.studyId,
        ci_uid: ciUid,
        attempt_uid: request.attemptUid,
        label_join_key: request.labelJoinKey,
        repo_id: request.repoId,
        task_id: request.taskId,
        base_sha: request.baseSha,
        patch_sha256: request.patchSha256,
        patch_applied_cleanly: false,
        ci_status: 'fail',
        exit_code: null,
        tests_passed: null,
        tests_failed: null,
        tests_errored: null,
        tests_skipped: null,
        command: commandLine,
        container_image_digest: request.containerImageDigest ?? 'local-cpu-isolated',
        stdout_sha256: sha256Hex(''),
        stderr_sha256: sha256Hex(stderr),
        summary_text: buildSummaryText(
          'fail',
          request.baseSha,
          request.patchSha256,
          { passed: null, failed: null, errored: null, skipped: null },
          `Patch failed to apply cleanly: ${stderr}`,
        ),
        ran_at: new Date().toISOString(),
        wall_ms: Math.max(0, Date.now() - started),
        ci_cost_usd: 0,
      });
      return {
        record,
        snapshotCommit: materialized.snapshotCommit,
        signature: request.hmacKey ? signCiResult(record, request.hmacKey) : null,
        stdout: '',
        stderr,
      };
    }

    if (request.visibleTestOverlayPath) {
      const overlayAbs = resolve(request.visibleTestOverlayPath);
      cpSync(overlayAbs, join(checkoutDir, basename(overlayAbs)));
    }

    // Confirm checkout itself holds zero hidden test artifacts before launching subprocess.
    assertNoHiddenTestAccess({ checkoutDir });

    let ciStatus: CiStatus;
    let exitCode: number | null;
    let stdout: string;
    let stderr: string;
    let wallMs: number;
    let counts: { passed: number | null; failed: number | null; errored: number | null; skipped: number | null };

    if (!useCustomCommand) {
      // Always execute visible unittest through the isolated hardened runner (reusing harbor/grade.py)
      // regardless of parseMode, so fake banners, os._exit(0), SkipTest, and module/package shadowing
      // can never pass visible CI.
      const testFilePath = request.visibleTestOverlayPath
        ? resolve(request.visibleTestOverlayPath)
        : join(checkoutDir, 'test_visible.py');
      const iso = await runIsolatedUnittest(checkoutDir, testFilePath, timeoutMs);
      stdout = iso.stdout;
      stderr = iso.stderr;
      wallMs = iso.wallMs;
      exitCode = iso.timedOut ? null : iso.exitCode;
      counts = iso.reportOk
        ? {
            passed: iso.passed,
            failed: iso.failed,
            errored: iso.errors,
            skipped: iso.skipped,
          }
        : { passed: null, failed: null, errored: null, skipped: null };

      if (iso.timedOut) {
        ciStatus = 'timeout';
      } else if (!iso.reportOk || iso.exitCode === null || iso.expected <= 0 || iso.ran !== iso.expected) {
        ciStatus = 'error';
      } else if (iso.ok) {
        ciStatus = 'pass';
      } else {
        ciStatus = 'fail';
      }
    } else {
      const proc = await run(command, args, {
        cwd: checkoutDir,
        timeoutMs,
        env: {
          PATH: process.env['PATH'] ?? '/usr/bin:/bin',
          HOME: checkoutDir,
          LANG: 'C.UTF-8',
          PYTHONDONTWRITEBYTECODE: '1',
        },
      });
      stdout = proc.stdout;
      stderr = proc.stderr;
      wallMs = proc.wallMs;
      exitCode = proc.timedOut ? null : proc.code;
      const combinedCustom = `${proc.stderr}\n${proc.stdout}`;
      const parsed = parseMode === 'unittest' ? parseUnittestOutput(combinedCustom) : {
        ran: null,
        passed: null,
        failed: null,
        errored: null,
        skipped: null,
        hasOkBanner: false,
      };
      counts = { passed: parsed.passed, failed: parsed.failed, errored: parsed.errored, skipped: parsed.skipped };

      if (proc.timedOut) {
        ciStatus = 'timeout';
        exitCode = null;
      } else if (proc.code === null) {
        ciStatus = 'error';
        exitCode = null;
      } else if (proc.code !== 0) {
        ciStatus = 'fail';
      } else {
        // Custom unverified commands (including exit_code mode) cannot prove a pass from a bare
        // exit code 0 alone without a structured, token-verified test report.
        ciStatus = 'error';
      }
    }

    const combined = `${stderr}\n${stdout}`;
    const tail = combined.trim().slice(-350);
    const record = assertCiResultRecord({
      record_type: 'ci_result',
      schema_version: SCHEMA_VERSION,
      study_id: request.studyId,
      ci_uid: ciUid,
      attempt_uid: request.attemptUid,
      label_join_key: request.labelJoinKey,
      repo_id: request.repoId,
      task_id: request.taskId,
      base_sha: request.baseSha,
      patch_sha256: request.patchSha256,
      patch_applied_cleanly: true,
      ci_status: ciStatus,
      exit_code: exitCode,
      tests_passed: counts.passed,
      tests_failed: counts.failed,
      tests_errored: counts.errored,
      tests_skipped: counts.skipped,
      command: commandLine,
      container_image_digest: request.containerImageDigest ?? 'local-cpu-isolated',
      stdout_sha256: sha256Hex(stdout),
      stderr_sha256: sha256Hex(stderr),
      summary_text: buildSummaryText(ciStatus, request.baseSha, request.patchSha256, counts, tail),
      ran_at: new Date().toISOString(),
      wall_ms: Math.max(0, wallMs),
      ci_cost_usd: 0,
    });

    return {
      record,
      snapshotCommit: materialized.snapshotCommit,
      signature: request.hmacKey ? signCiResult(record, request.hmacKey) : null,
      stdout,
      stderr,
    };
  } finally {
    rmSync(checkoutDir, { recursive: true, force: true });
  }
}

export interface GateCiBindingResult {
  recorded: boolean;
  snapshotCommit: string;
  receiptResult: ReceiptResult | null;
  reason: string;
}

/**
 * Verifies exact `(base_sha, patch_sha256)` binding and optional HMAC signature, then records
 * a trusted CI receipt into `GateSession` via `ReceiptService`.
 *
 * - Rejects stale/mismatched `base_sha` or `patch_sha256` with `CiBindingError`.
 * - Never sends a passing receipt when `ci_status` is `fail`, `error`, `timeout`, or `not_applicable`.
 */
export async function verifyAndRecordCiReceipt(
  session: GateSession,
  ciResult: CiResultRecord,
  expected: { baseSha: string; patchSha256: string; signature?: string | null; hmacKey?: string },
): Promise<GateCiBindingResult> {
  assertCiResultRecord(ciResult);
  if (ciResult.base_sha !== expected.baseSha) {
    throw new CiBindingError(
      `Stale/mismatched base_sha on ${ciResult.ci_uid}: expected ${expected.baseSha}, got ${ciResult.base_sha}`,
    );
  }
  if (ciResult.patch_sha256 !== expected.patchSha256) {
    throw new CiBindingError(
      `Stale/mismatched patch_sha256 on ${ciResult.ci_uid}: expected ${expected.patchSha256}, got ${ciResult.patch_sha256}`,
    );
  }
  if (expected.hmacKey) {
    if (!expected.signature || !verifyCiResultSignature(ciResult, expected.signature, expected.hmacKey)) {
      throw new CiBindingError(`Invalid or missing CI receipt signature on ${ciResult.ci_uid}`);
    }
  }

  const commit = snapshotCommitId(expected.baseSha, expected.patchSha256);

  // Crash/timeout/not_applicable NEVER produce a passing receipt.
  if (ciResult.ci_status === 'error' || ciResult.ci_status === 'timeout' || ciResult.ci_status === 'not_applicable') {
    return {
      recorded: false,
      snapshotCommit: commit,
      receiptResult: null,
      reason: `Visible CI status "${ciResult.ci_status}" cannot prove work`,
    };
  }

  const isPass = ciResult.ci_status === 'pass' && ciResult.patch_applied_cleanly && ciResult.exit_code === 0;
  const failedCount = isPass ? 0 : Math.max(1, (ciResult.tests_failed ?? 0) + (ciResult.tests_errored ?? 0));
  const passedCount = isPass ? Math.max(1, ciResult.tests_passed ?? 1) : (ciResult.tests_passed ?? 0);

  const receiptResult = await session.recordCiReceipt(
    {
      kind: 'test_run',
      commit,
      passed: passedCount,
      failed: failedCount,
      ...(ciResult.tests_skipped !== null ? { skipped: ciResult.tests_skipped } : {}),
      exitCode: isPass ? 0 : (ciResult.exit_code ?? 1),
      run: ciResult.ci_uid.slice(0, 64),
      workflow: 'visible-ci',
      summary: ciResult.summary_text.slice(0, 300),
    },
    { expectedCommit: commit },
  );

  return {
    recorded: receiptResult.outcome === 'recorded' || receiptResult.outcome === 'recorded_failing',
    snapshotCommit: commit,
    receiptResult,
    reason: receiptResult.note,
  };
}
