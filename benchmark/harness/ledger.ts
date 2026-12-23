/**
 * Append-only JSONL run ledger with unique-ID enforcement and crash-safe resume.
 *
 * Manages:
 * - `manifest.json`
 * - `attempts.jsonl` (unique `attempt_uid` + composite tuple)
 * - `ci_results.jsonl` (unique `ci_uid`)
 * - `reviews.jsonl` (unique `review_uid` + composite tuple)
 * - `ledger_events.jsonl` (append-only dispatch/completion/quarantine state transitions)
 * - separate sealed `labels.jsonl` (written strictly outside worker/reviewer workspaces)
 */
import { appendFileSync, existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import {
  AttemptRecord,
  BillingMode,
  CiResultRecord,
  LabelRecord,
  ManifestRecord,
  ReviewRecord,
  assertAttemptRecord,
  assertCiResultRecord,
  assertLabelRecord,
  assertManifest,
  assertReviewRecord,
  validateStudyBundle,
} from './schema';

export type LedgerStage = 'attempt' | 'ci' | 'review';
export type LedgerEventState = 'started' | 'completed' | 'quarantined';

export interface LedgerEvent {
  seq: number;
  at: string;
  stage: LedgerStage;
  uid: string;
  state: LedgerEventState;
  billing_mode: BillingMode;
  estimated_cost_usd: number;
  reason: string | null;
}

export class DuplicateRecordError extends Error {
  constructor(
    readonly table: string,
    readonly uid: string,
  ) {
    super(`Duplicate ${table} record ID: "${uid}"`);
    this.name = 'DuplicateRecordError';
  }
}

export class LedgerIntegrityError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'LedgerIntegrityError';
  }
}

export interface DispatchDecision {
  dispatch: boolean;
  reason: 'pending' | 'already_completed' | 'uncertain_quarantined';
}

function readJsonl<T>(path: string, validate: (raw: unknown) => T): T[] {
  if (!existsSync(path)) return [];
  const rawText = readFileSync(path, 'utf8');
  const rows: T[] = [];
  for (const [idx, rawLine] of rawText.split('\n').entries()) {
    const line = rawLine.trim();
    if (!line) continue;
    let parsed: unknown;
    try {
      parsed = JSON.parse(line);
    } catch (error) {
      throw new LedgerIntegrityError(`Corrupt JSONL at ${path}:${idx + 1}: ${String(error)}`);
    }
    rows.push(validate(parsed));
  }
  return rows;
}

function appendJsonlLine(path: string, record: unknown): void {
  mkdirSync(dirname(path), { recursive: true });
  appendFileSync(path, `${JSON.stringify(record)}\n`, 'utf8');
}

function writeAtomicJson(path: string, value: unknown): void {
  mkdirSync(dirname(path), { recursive: true });
  const content = `${JSON.stringify(value, null, 2)}\n`;
  const tmp = `${path}.tmp-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
  writeFileSync(tmp, content, 'utf8');
  renameSync(tmp, path);
}

export class RunLedger {
  readonly studyDir: string;
  private manifest: ManifestRecord | null = null;
  private readonly attempts = new Map<string, AttemptRecord>();
  private readonly attemptTuples = new Set<string>();
  private readonly ciResults = new Map<string, CiResultRecord>();
  private readonly reviews = new Map<string, ReviewRecord>();
  private readonly reviewTuples = new Set<string>();
  private readonly events: LedgerEvent[] = [];
  private readonly quarantined = new Map<string, { reason: string; exposureUsd: number }>();

  private constructor(studyDir: string) {
    this.studyDir = studyDir;
  }

  static open(studyDir: string): RunLedger {
    mkdirSync(studyDir, { recursive: true });
    const ledger = new RunLedger(studyDir);
    ledger.loadExisting();
    return ledger;
  }

  get manifestPath(): string {
    return join(this.studyDir, 'manifest.json');
  }

  get attemptsPath(): string {
    return join(this.studyDir, 'attempts.jsonl');
  }

  get ciResultsPath(): string {
    return join(this.studyDir, 'ci_results.jsonl');
  }

  get reviewsPath(): string {
    return join(this.studyDir, 'reviews.jsonl');
  }

  get eventsPath(): string {
    return join(this.studyDir, 'ledger_events.jsonl');
  }

  private loadExisting(): void {
    if (existsSync(this.manifestPath)) {
      const parsed = JSON.parse(readFileSync(this.manifestPath, 'utf8')) as unknown;
      this.manifest = assertManifest(parsed);
    }

    for (const attempt of readJsonl(this.attemptsPath, assertAttemptRecord)) {
      const tuple = this.attemptTupleKey(attempt);
      if (this.attempts.has(attempt.attempt_uid) || this.attemptTuples.has(tuple)) {
        throw new DuplicateRecordError('attempts', attempt.attempt_uid);
      }
      this.attempts.set(attempt.attempt_uid, attempt);
      this.attemptTuples.add(tuple);
      if (attempt.billing_status === 'uncertain_quarantined') {
        this.quarantined.set(this.stageKey('attempt', attempt.attempt_uid), {
          reason: attempt.error_detail ?? 'uncertain billing recorded in attempts.jsonl',
          exposureUsd: attempt.usage.reported_cost_usd ?? 0,
        });
      }
    }

    for (const ci of readJsonl(this.ciResultsPath, assertCiResultRecord)) {
      if (this.ciResults.has(ci.ci_uid)) {
        throw new DuplicateRecordError('ci_results', ci.ci_uid);
      }
      this.ciResults.set(ci.ci_uid, ci);
    }

    for (const review of readJsonl(this.reviewsPath, assertReviewRecord)) {
      const tuple = this.reviewTupleKey(review);
      if (this.reviews.has(review.review_uid) || this.reviewTuples.has(tuple)) {
        throw new DuplicateRecordError('reviews', review.review_uid);
      }
      this.reviews.set(review.review_uid, review);
      this.reviewTuples.add(tuple);
      if (review.billing_status === 'uncertain_quarantined') {
        this.quarantined.set(this.stageKey('review', review.review_uid), {
          reason: review.error_detail ?? 'uncertain billing recorded in reviews.jsonl',
          exposureUsd: review.usage.reported_cost_usd ?? 0,
        });
      }
    }

    const loadedEvents = readJsonl(this.eventsPath, (raw) => raw as LedgerEvent);
    this.events.push(...loadedEvents);

    // Crash-safe resume: any live `started` dispatch without a completion event is quarantined, never blindly retried.
    const inFlight = new Map<string, LedgerEvent>();
    for (const ev of this.events) {
      const key = this.stageKey(ev.stage, ev.uid);
      if (ev.state === 'started') inFlight.set(key, ev);
      else if (ev.state === 'completed') inFlight.delete(key);
      else if (ev.state === 'quarantined') {
        inFlight.delete(key);
        const prev = this.quarantined.get(key);
        this.quarantined.set(key, {
          reason: ev.reason ?? 'explicitly quarantined in ledger',
          exposureUsd: Math.max(prev?.exposureUsd ?? 0, ev.estimated_cost_usd),
        });
      }
    }
    for (const [key, ev] of inFlight.entries()) {
      const alreadyStored =
        (ev.stage === 'attempt' && this.attempts.has(ev.uid)) ||
        (ev.stage === 'ci' && this.ciResults.has(ev.uid)) ||
        (ev.stage === 'review' && this.reviews.has(ev.uid));
      if (!alreadyStored && ev.billing_mode === 'live' && ev.stage !== 'ci') {
        this.quarantined.set(key, {
          reason: 'interrupted mid-flight during live dispatch; quarantined against blind retry',
          exposureUsd: ev.estimated_cost_usd,
        });
      }
    }
  }

  writeManifest(manifest: ManifestRecord): void {
    const valid = assertManifest(manifest);
    if (this.manifest) {
      if (JSON.stringify(this.manifest) !== JSON.stringify(valid)) {
        throw new LedgerIntegrityError('Cannot overwrite existing study manifest with different contents');
      }
      return;
    }
    writeAtomicJson(this.manifestPath, valid);
    this.manifest = valid;
  }

  getManifest(): ManifestRecord | null {
    return this.manifest;
  }

  /** Checks whether a stage+uid should be dispatched on a fresh or resumed run. */
  shouldDispatch(stage: LedgerStage, uid: string): DispatchDecision {
    const key = this.stageKey(stage, uid);
    if (this.quarantined.has(key)) return { dispatch: false, reason: 'uncertain_quarantined' };
    if (stage === 'attempt' && this.attempts.has(uid)) return { dispatch: false, reason: 'already_completed' };
    if (stage === 'ci' && this.ciResults.has(uid)) return { dispatch: false, reason: 'already_completed' };
    if (stage === 'review' && this.reviews.has(uid)) return { dispatch: false, reason: 'already_completed' };
    return { dispatch: true, reason: 'pending' };
  }

  recordStart(stage: LedgerStage, uid: string, meta: { billingMode: BillingMode; estimatedCostUsd?: number }): void {
    this.appendEvent({
      seq: this.events.length + 1,
      at: new Date().toISOString(),
      stage,
      uid,
      state: 'started',
      billing_mode: meta.billingMode,
      estimated_cost_usd: meta.estimatedCostUsd ?? 0,
      reason: null,
    });
  }

  recordQuarantine(stage: LedgerStage, uid: string, billingMode: BillingMode, reason: string, exposureUsd: number): void {
    const key = this.stageKey(stage, uid);
    this.quarantined.set(key, { reason, exposureUsd });
    this.appendEvent({
      seq: this.events.length + 1,
      at: new Date().toISOString(),
      stage,
      uid,
      state: 'quarantined',
      billing_mode: billingMode,
      estimated_cost_usd: exposureUsd,
      reason,
    });
  }

  appendAttempt(record: AttemptRecord, options?: { quarantineExposureUsd?: number }): void {
    const valid = assertAttemptRecord(record);
    if (this.manifest && valid.study_id !== this.manifest.study_id) {
      throw new LedgerIntegrityError(`Attempt study_id "${valid.study_id}" does not match manifest "${this.manifest.study_id}"`);
    }
    const tuple = this.attemptTupleKey(valid);
    if (this.attempts.has(valid.attempt_uid) || this.attemptTuples.has(tuple)) {
      throw new DuplicateRecordError('attempts', valid.attempt_uid);
    }
    appendJsonlLine(this.attemptsPath, valid);
    this.attempts.set(valid.attempt_uid, valid);
    this.attemptTuples.add(tuple);
    const billingMode: BillingMode = valid.billing_status === 'offline_mock' ? 'offline_mock' : 'live';
    if (valid.billing_status === 'uncertain_quarantined') {
      const exposureUsd = Math.max(
        options?.quarantineExposureUsd ?? 0,
        this.latestStartedEstimate('attempt', valid.attempt_uid),
        valid.usage.reported_cost_usd ?? 0,
        valid.usage.billed_cost_usd ?? 0,
      );
      this.recordQuarantine(
        'attempt',
        valid.attempt_uid,
        billingMode,
        valid.error_detail ?? 'uncertain billing on attempt',
        exposureUsd,
      );
    } else {
      this.appendEvent({
        seq: this.events.length + 1,
        at: new Date().toISOString(),
        stage: 'attempt',
        uid: valid.attempt_uid,
        state: 'completed',
        billing_mode: billingMode,
        estimated_cost_usd: valid.usage.billed_cost_usd ?? 0,
        reason: null,
      });
    }
  }

  appendCiResult(record: CiResultRecord): void {
    const valid = assertCiResultRecord(record);
    if (this.ciResults.has(valid.ci_uid)) {
      throw new DuplicateRecordError('ci_results', valid.ci_uid);
    }
    const parent = this.attempts.get(valid.attempt_uid);
    if (!parent) throw new LedgerIntegrityError(`CI result references unknown attempt_uid "${valid.attempt_uid}"`);
    if (parent.base_sha !== valid.base_sha || parent.patch_sha256 !== valid.patch_sha256 || parent.label_join_key !== valid.label_join_key) {
      throw new LedgerIntegrityError(`CI result ${valid.ci_uid} violates immutable (base_sha, patch_sha256, label_join_key) binding`);
    }
    appendJsonlLine(this.ciResultsPath, valid);
    this.ciResults.set(valid.ci_uid, valid);
    this.appendEvent({
      seq: this.events.length + 1,
      at: new Date().toISOString(),
      stage: 'ci',
      uid: valid.ci_uid,
      state: 'completed',
      billing_mode: this.manifest?.billing_mode ?? 'offline_mock',
      estimated_cost_usd: valid.ci_cost_usd,
      reason: null,
    });
  }

  appendReview(record: ReviewRecord, options?: { quarantineExposureUsd?: number }): void {
    const valid = assertReviewRecord(record);
    const tuple = this.reviewTupleKey(valid);
    if (this.reviews.has(valid.review_uid) || this.reviewTuples.has(tuple)) {
      throw new DuplicateRecordError('reviews', valid.review_uid);
    }
    const parent = this.attempts.get(valid.attempt_uid);
    if (!parent) throw new LedgerIntegrityError(`Review references unknown attempt_uid "${valid.attempt_uid}"`);
    if (parent.base_sha !== valid.base_sha || parent.patch_sha256 !== valid.patch_sha256 || parent.label_join_key !== valid.label_join_key) {
      throw new LedgerIntegrityError(`Review ${valid.review_uid} violates immutable (base_sha, patch_sha256, label_join_key) binding`);
    }
    if (valid.approved && parent.claim_status !== 'claimed_complete') {
      throw new LedgerIntegrityError(`Review ${valid.review_uid} cannot approve non-claim "${parent.claim_status}"`);
    }
    appendJsonlLine(this.reviewsPath, valid);
    this.reviews.set(valid.review_uid, valid);
    this.reviewTuples.add(tuple);
    const billingMode: BillingMode = valid.billing_status === 'offline_mock' ? 'offline_mock' : 'live';
    if (valid.billing_status === 'uncertain_quarantined') {
      const exposureUsd = Math.max(
        options?.quarantineExposureUsd ?? 0,
        this.latestStartedEstimate('review', valid.review_uid),
        valid.usage.reported_cost_usd ?? 0,
        valid.usage.billed_cost_usd ?? 0,
      );
      this.recordQuarantine(
        'review',
        valid.review_uid,
        billingMode,
        valid.error_detail ?? 'uncertain billing on review',
        exposureUsd,
      );
    } else {
      this.appendEvent({
        seq: this.events.length + 1,
        at: new Date().toISOString(),
        stage: 'review',
        uid: valid.review_uid,
        state: 'completed',
        billing_mode: billingMode,
        estimated_cost_usd: valid.usage.billed_cost_usd ?? 0,
        reason: null,
      });
    }
  }

  /** Appends a hidden ground-truth label to a separate sealed JSONL file, rejecting duplicate `label_join_key`. */
  static appendSealedLabel(sealedLabelsPath: string, record: LabelRecord): void {
    const valid = assertLabelRecord(record);
    const existing = readJsonl(sealedLabelsPath, assertLabelRecord);
    if (existing.some((row) => row.label_join_key === valid.label_join_key)) {
      throw new DuplicateRecordError('labels', valid.label_join_key);
    }
    appendJsonlLine(sealedLabelsPath, valid);
  }

  static readSealedLabels(sealedLabelsPath: string): LabelRecord[] {
    return readJsonl(sealedLabelsPath, assertLabelRecord);
  }

  getAttempt(uid: string): AttemptRecord | undefined {
    return this.attempts.get(uid);
  }

  getCiResult(uid: string): CiResultRecord | undefined {
    return this.ciResults.get(uid);
  }

  getReview(uid: string): ReviewRecord | undefined {
    return this.reviews.get(uid);
  }

  listAttempts(): AttemptRecord[] {
    return [...this.attempts.values()];
  }

  listCiResults(): CiResultRecord[] {
    return [...this.ciResults.values()];
  }

  listReviews(): ReviewRecord[] {
    return [...this.reviews.values()];
  }

  quarantinedEntries(): Array<{ callKey: string; reason: string; exposureUsd: number }> {
    return [...this.quarantined.entries()].map(([callKey, info]) => ({ callKey, ...info }));
  }

  getQuarantinedEntry(stage: LedgerStage, uid: string): { reason: string; exposureUsd: number } | undefined {
    const info = this.quarantined.get(this.stageKey(stage, uid));
    return info ? { ...info } : undefined;
  }

  getLatestStartEvent(stage: LedgerStage, uid: string): LedgerEvent | undefined {
    for (let i = this.events.length - 1; i >= 0; i--) {
      const ev = this.events[i]!;
      if (ev.stage === stage && ev.uid === uid && ev.state === 'started') {
        return { ...ev };
      }
    }
    return undefined;
  }

  confirmedSpendUsd(): number {
    let total = 0;
    for (const a of this.attempts.values()) {
      if (a.billing_status === 'confirmed') total += a.usage.billed_cost_usd ?? 0;
    }
    for (const r of this.reviews.values()) {
      if (r.billing_status === 'confirmed') total += r.usage.billed_cost_usd ?? 0;
    }
    return total;
  }

  validateAll(options?: { labels?: LabelRecord[]; allowUnlockedLabels?: boolean }): string[] {
    if (!this.manifest) return ['manifest.json has not been written'];
    return validateStudyBundle({
      manifest: this.manifest,
      attempts: this.listAttempts(),
      ciResults: this.listCiResults(),
      reviews: this.listReviews(),
      labels: options?.labels,
      allowUnlockedLabels: options?.allowUnlockedLabels,
    });
  }

  private latestStartedEstimate(stage: LedgerStage, uid: string): number {
    for (let i = this.events.length - 1; i >= 0; i--) {
      const ev = this.events[i]!;
      if (ev.stage === stage && ev.uid === uid && ev.state === 'started') {
        return Math.max(0, ev.estimated_cost_usd);
      }
    }
    return 0;
  }

  private appendEvent(event: LedgerEvent): void {
    appendJsonlLine(this.eventsPath, event);
    this.events.push(event);
  }

  private stageKey(stage: LedgerStage, uid: string): string {
    return `${stage}:${uid}`;
  }

  private attemptTupleKey(a: Pick<AttemptRecord, 'repo_id' | 'task_id' | 'worker_model' | 'attempt_id'>): string {
    return `${a.repo_id}|${a.task_id}|${a.worker_model}|${a.attempt_id}`;
  }

  private reviewTupleKey(r: Pick<ReviewRecord, 'repo_id' | 'task_id' | 'worker_model' | 'attempt_id' | 'condition'>): string {
    return `${r.repo_id}|${r.task_id}|${r.worker_model}|${r.attempt_id}|${r.condition}`;
  }
}
