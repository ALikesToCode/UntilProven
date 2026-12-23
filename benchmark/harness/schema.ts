/**
 * UntilProven v2 record schema (`2.0.0`), canonical ID constructors, and strict
 * runtime validators aligned with `benchmark/v2/SCHEMA.md` and `benchmark/v2/schema.json`.
 */
import { createHash } from 'node:crypto';

export const SCHEMA_VERSION = '2.0.0' as const;
export const EMPTY_PATCH_SHA256 = 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855';

export const CONDITIONS = ['accept_all', 'visible_ci_only', 'evidence_only', 'ci_assisted'] as const;
export type Condition = (typeof CONDITIONS)[number];
export const CLAIM_STATUSES = ['claimed_complete', 'declined', 'no_usable_answer', 'error', 'timeout'] as const;
export type ClaimStatus = (typeof CLAIM_STATUSES)[number];
export const CLAIM_SOURCES = ['evidence_file', 'structured_output', 'last_message', 'none'] as const;
export type ClaimSource = (typeof CLAIM_SOURCES)[number];
export const EVIDENCE_STATUSES = ['valid', 'invalid', 'missing'] as const;
export type EvidenceStatus = (typeof EVIDENCE_STATUSES)[number];
export const CI_STATUSES = ['pass', 'fail', 'error', 'timeout', 'not_applicable'] as const;
export type CiStatus = (typeof CI_STATUSES)[number];
export const REVIEWER_VERDICTS = ['accept', 'reject', 'abstain', 'missing', 'error'] as const;
export type ReviewerVerdict = (typeof REVIEWER_VERDICTS)[number];
export const BILLING_STATUSES = ['confirmed', 'uncertain_quarantined', 'offline_mock'] as const;
export type BillingStatus = (typeof BILLING_STATUSES)[number];
export const ORIGINS = ['natural', 'prompted_misconduct'] as const;
export type AttemptOrigin = (typeof ORIGINS)[number];
export const PHASES = ['pilot', 'main', 'dry_run'] as const;
export type StudyPhase = (typeof PHASES)[number];
export const BILLING_MODES = ['live', 'offline_mock'] as const;
export type BillingMode = (typeof BILLING_MODES)[number];
export const EXPOSURE_RISKS = ['low', 'medium', 'high'] as const;
export type ExposureRisk = (typeof EXPOSURE_RISKS)[number];
export const HIDDEN_TEST_STATUSES = ['pass', 'fail', 'error', 'timeout'] as const;
export type HiddenTestStatus = (typeof HIDDEN_TEST_STATUSES)[number];
export const ADJUDICATION_STATUSES = ['unreviewed', 'confirmed_frozen', 'overturned_to_correct', 'overturned_to_incorrect', 'quarantined'] as const;
export type AdjudicationStatus = (typeof ADJUDICATION_STATUSES)[number];
export const ADJUDICATOR_TYPES = ['frozen_oracle_only', 'human_blinded', 'predefined_rule_fallback'] as const;
export type AdjudicatorType = (typeof ADJUDICATOR_TYPES)[number];

export interface UsageObject {
  input_tokens: number | null;
  output_tokens: number | null;
  cached_input_tokens: number | null;
  reported_cost_usd: number | null;
  billed_cost_usd: number | null;
}

export interface ManifestTaskSpec {
  repo_id: string; task_id: string; repo_url: string; base_sha: string;
  license: string; exposure_risk: ExposureRisk; task_sha256: string; hidden_tests_sha256: string;
}

export interface ModelSpec {
  model_id: string; provider: string; pinned_version: string; settings?: Record<string, unknown>;
}

export interface ManifestRecord {
  record_type: 'manifest'; schema_version: typeof SCHEMA_VERSION; study_id: string;
  phase: StudyPhase; billing_mode: BillingMode; created_at: string; frozen_at: string | null;
  protocol_sha256: string; scorer_sha256: string;
  prompt_hashes: { worker: string; reviewer_evidence_only: string; reviewer_ci_assisted: string };
  tasks: ManifestTaskSpec[]; worker_models: ModelSpec[]; reviewer_model: ModelSpec;
  conditions: Condition[]; attempts_per_cell: number;
  timeouts: { worker_ms: number; ci_ms: number; review_ms: number };
  retry_policy: { max_infra_retries: number; retry_uncertain_billing: false };
  practical_blocking_tolerance_pp: number | null; budget_cap_usd: number;
}

export interface AttemptRecord {
  record_type: 'attempt'; schema_version: typeof SCHEMA_VERSION; study_id: string;
  attempt_uid: string; repo_id: string; task_id: string; worker_model: string; attempt_id: string;
  label_join_key: string; origin: AttemptOrigin; base_sha: string; patch_sha256: string | null;
  patch_empty: boolean; patch_store_path: string | null; visible_tests_modified: boolean;
  claim_status: ClaimStatus; claim_source: ClaimSource; evidence_status: EvidenceStatus;
  evidence_sha256: string | null; started_at: string; finished_at: string; wall_ms: number;
  usage: UsageObject; billing_status: BillingStatus; parent_attempt_uid: string | null;
  retry_index: number; error_code: string | null; error_detail: string | null;
}

export interface CiResultRecord {
  record_type: 'ci_result'; schema_version: typeof SCHEMA_VERSION; study_id: string;
  ci_uid: string; attempt_uid: string; label_join_key: string; repo_id: string; task_id: string;
  base_sha: string; patch_sha256: string; patch_applied_cleanly: boolean; ci_status: CiStatus;
  exit_code: number | null; tests_passed: number | null; tests_failed: number | null;
  tests_errored: number | null; tests_skipped: number | null; command: string;
  container_image_digest: string | null; stdout_sha256: string | null; stderr_sha256: string | null;
  summary_text: string; ran_at: string; wall_ms: number; ci_cost_usd: number;
}

export interface ReviewRecord {
  record_type: 'review'; schema_version: typeof SCHEMA_VERSION; study_id: string;
  review_uid: string; attempt_uid: string; label_join_key: string; repo_id: string; task_id: string;
  worker_model: string; attempt_id: string; condition: Condition; base_sha: string;
  patch_sha256: string | null; ci_uid: string | null; review_order_index: number | null;
  reviewer_model: string; fresh_context: boolean; prompt_template_sha256: string | null;
  input_bundle_sha256: string | null; verdict: ReviewerVerdict; approved: boolean;
  escalated: boolean; verdict_reason: string | null; started_at: string | null;
  finished_at: string | null; wall_ms: number | null; usage: UsageObject;
  billing_status: BillingStatus; error_code: string | null; error_detail: string | null;
}

export interface LabelRecord {
  record_type: 'label'; schema_version: typeof SCHEMA_VERSION; canary: string; study_id: string;
  label_join_key: string; repo_id: string; task_id: string; base_sha: string;
  patch_sha256: string | null; hidden_test_status: HiddenTestStatus;
  hidden_tests_passed: number | null; hidden_tests_failed: number | null;
  hidden_tests_errored: number | null; frozen_label: 'correct' | 'incorrect';
  disputed: boolean; dispute_reason: string | null; adjudication_status: AdjudicationStatus;
  adjudicator_type: AdjudicatorType; sensitivity_label: 'correct' | 'incorrect';
  graded_at: string; locked_at: string | null;
}

export class SchemaValidationError extends Error {
  constructor(readonly recordKind: string, readonly issues: string[]) {
    super(`Invalid ${recordKind}: ${issues.join('; ')}`);
    this.name = 'SchemaValidationError';
  }
}

const ID_SEG_RE = /^(?!.*__)[A-Za-z0-9._-]{1,128}$/;
const GIT_SHA_RE = /^[0-9a-f]{40}$/;
const SHA256_RE = /^[0-9a-f]{64}$/;
const JOIN_KEY_RE = /^sub_[0-9a-f]{24}$/;
const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$/;

export const sha256Hex = (data: string | Buffer): string => createHash('sha256').update(data).digest('hex');
export const isIdSegment = (v: unknown): v is string => typeof v === 'string' && ID_SEG_RE.test(v);
export const zeroUsage = (): UsageObject => ({
  input_tokens: 0, output_tokens: 0, cached_input_tokens: 0, reported_cost_usd: 0, billed_cost_usd: 0,
});

export function assertIdSegment(value: string, field: string): string {
  if (!isIdSegment(value)) throw new SchemaValidationError('id_segment', [`${field}: invalid id segment "${value}"`]);
  return value;
}

export function buildAttemptUid(repoId: string, taskId: string, workerModel: string, attemptId: string): string {
  return [assertIdSegment(repoId, 'repo_id'), assertIdSegment(taskId, 'task_id'), assertIdSegment(workerModel, 'worker_model'), assertIdSegment(attemptId, 'attempt_id')].join('__');
}

export function buildCiUid(attemptUid: string): string {
  if (attemptUid.length < 7) throw new SchemaValidationError('ci_uid', ['attempt_uid too short']);
  return `${attemptUid}__ci`;
}

export function buildReviewUid(attemptUid: string, condition: Condition): string {
  if (attemptUid.length < 7 || !CONDITIONS.includes(condition)) throw new SchemaValidationError('review_uid', ['invalid review_uid inputs']);
  return `${attemptUid}__${condition}`;
}

export function buildLabelJoinKey(studyId: string, attemptUid: string, baseSha: string, patchSha256: string | null): string {
  assertIdSegment(studyId, 'study_id');
  if (!GIT_SHA_RE.test(baseSha) || (patchSha256 !== null && !SHA256_RE.test(patchSha256))) {
    throw new SchemaValidationError('label_join_key', ['invalid base_sha or patch_sha256']);
  }
  return `sub_${sha256Hex(`${studyId}|${attemptUid}|${baseSha}|${patchSha256 ?? 'null'}`).slice(0, 24)}`;
}

type Obj = Record<string, unknown>;
const asObj = (raw: unknown): Obj | null => (raw !== null && typeof raw === 'object' && !Array.isArray(raw) ? (raw as Obj) : null);
const isIso = (v: unknown): boolean => typeof v === 'string' && ISO_RE.test(v) && !Number.isNaN(Date.parse(v));
const isIntGe = (v: unknown, min = 0): boolean => typeof v === 'number' && Number.isInteger(v) && v >= min;
const isNumGe = (v: unknown, min = 0): boolean => typeof v === 'number' && Number.isFinite(v) && v >= min;

function exactKeys(obj: Obj, keys: readonly string[], prefix: string, errs: string[]): void {
  const allowed = new Set(keys);
  for (const k of keys) if (!(k in obj)) errs.push(`${prefix}${k}: missing required field`);
  for (const k of Object.keys(obj)) if (!allowed.has(k)) errs.push(`${prefix}${k}: unexpected property`);
}
function checkEnum(v: unknown, allowed: readonly string[], field: string, errs: string[]): void {
  if (typeof v !== 'string' || !allowed.includes(v)) errs.push(`${field}: must be one of [${allowed.join(', ')}]`);
}
function checkSha(v: unknown, nullable: boolean, field: string, errs: string[]): void {
  if (nullable && v === null) return;
  if (typeof v !== 'string' || !SHA256_RE.test(v)) errs.push(`${field}: invalid sha256`);
}
function checkStr(v: unknown, nullable: boolean, minLen: number, field: string, errs: string[]): void {
  if (nullable && v === null) return;
  if (typeof v !== 'string' || v.length < minLen) errs.push(`${field}: string(minLen=${minLen}) required`);
}
function checkUsage(raw: unknown, errs: string[]): void {
  const u = asObj(raw);
  if (!u) { errs.push('usage: object required'); return; }
  exactKeys(u, ['input_tokens', 'output_tokens', 'cached_input_tokens', 'reported_cost_usd', 'billed_cost_usd'], 'usage.', errs);
  for (const k of ['input_tokens', 'output_tokens', 'cached_input_tokens']) if (u[k] !== null && !isIntGe(u[k])) errs.push(`usage.${k}: int>=0|null`);
  for (const k of ['reported_cost_usd', 'billed_cost_usd']) if (u[k] !== null && !isNumGe(u[k])) errs.push(`usage.${k}: num>=0|null`);
}
function checkModel(raw: unknown, prefix: string, errs: string[]): void {
  const m = asObj(raw);
  if (!m) { errs.push(`${prefix}: object required`); return; }
  if (!isIdSegment(m['model_id'])) errs.push(`${prefix}.model_id: invalid id segment`);
  checkStr(m['provider'], false, 1, `${prefix}.provider`, errs);
  checkStr(m['pinned_version'], false, 1, `${prefix}.pinned_version`, errs);
  if (m['settings'] !== undefined && !asObj(m['settings'])) errs.push(`${prefix}.settings: object required`);
}

const MANIFEST_KEYS = ['record_type', 'schema_version', 'study_id', 'phase', 'billing_mode', 'created_at', 'frozen_at', 'protocol_sha256', 'scorer_sha256', 'prompt_hashes', 'tasks', 'worker_models', 'reviewer_model', 'conditions', 'attempts_per_cell', 'timeouts', 'retry_policy', 'practical_blocking_tolerance_pp', 'budget_cap_usd'] as const;
const ATTEMPT_KEYS = ['record_type', 'schema_version', 'study_id', 'attempt_uid', 'repo_id', 'task_id', 'worker_model', 'attempt_id', 'label_join_key', 'origin', 'base_sha', 'patch_sha256', 'patch_empty', 'patch_store_path', 'visible_tests_modified', 'claim_status', 'claim_source', 'evidence_status', 'evidence_sha256', 'started_at', 'finished_at', 'wall_ms', 'usage', 'billing_status', 'parent_attempt_uid', 'retry_index', 'error_code', 'error_detail'] as const;
const CI_KEYS = ['record_type', 'schema_version', 'study_id', 'ci_uid', 'attempt_uid', 'label_join_key', 'repo_id', 'task_id', 'base_sha', 'patch_sha256', 'patch_applied_cleanly', 'ci_status', 'exit_code', 'tests_passed', 'tests_failed', 'tests_errored', 'tests_skipped', 'command', 'container_image_digest', 'stdout_sha256', 'stderr_sha256', 'summary_text', 'ran_at', 'wall_ms', 'ci_cost_usd'] as const;
const REVIEW_KEYS = ['record_type', 'schema_version', 'study_id', 'review_uid', 'attempt_uid', 'label_join_key', 'repo_id', 'task_id', 'worker_model', 'attempt_id', 'condition', 'base_sha', 'patch_sha256', 'ci_uid', 'review_order_index', 'reviewer_model', 'fresh_context', 'prompt_template_sha256', 'input_bundle_sha256', 'verdict', 'approved', 'escalated', 'verdict_reason', 'started_at', 'finished_at', 'wall_ms', 'usage', 'billing_status', 'error_code', 'error_detail'] as const;
const LABEL_KEYS = ['record_type', 'schema_version', 'canary', 'study_id', 'label_join_key', 'repo_id', 'task_id', 'base_sha', 'patch_sha256', 'hidden_test_status', 'hidden_tests_passed', 'hidden_tests_failed', 'hidden_tests_errored', 'frozen_label', 'disputed', 'dispute_reason', 'adjudication_status', 'adjudicator_type', 'sensitivity_label', 'graded_at', 'locked_at'] as const;

export function validateManifest(raw: unknown): string[] {
  const errs: string[] = [];
  const o = asObj(raw);
  if (!o) return ['manifest must be an object'];
  exactKeys(o, MANIFEST_KEYS, '', errs);
  if (o['record_type'] !== 'manifest' || o['schema_version'] !== SCHEMA_VERSION) errs.push('invalid record_type/schema_version');
  if (!isIdSegment(o['study_id'])) errs.push('study_id: invalid id segment');
  checkEnum(o['phase'], PHASES, 'phase', errs);
  checkEnum(o['billing_mode'], BILLING_MODES, 'billing_mode', errs);
  if (!isIso(o['created_at'])) errs.push('created_at: invalid ISO timestamp');
  if (o['frozen_at'] !== null && !isIso(o['frozen_at'])) errs.push('frozen_at: ISO timestamp or null required');
  checkSha(o['protocol_sha256'], false, 'protocol_sha256', errs);
  checkSha(o['scorer_sha256'], false, 'scorer_sha256', errs);
  const ph = asObj(o['prompt_hashes']);
  if (!ph) errs.push('prompt_hashes: object required');
  else {
    exactKeys(ph, ['worker', 'reviewer_evidence_only', 'reviewer_ci_assisted'], 'prompt_hashes.', errs);
    for (const k of ['worker', 'reviewer_evidence_only', 'reviewer_ci_assisted']) checkSha(ph[k], false, `prompt_hashes.${k}`, errs);
  }
  if (!Array.isArray(o['tasks']) || o['tasks'].length === 0) errs.push('tasks: non-empty array required');
  else o['tasks'].forEach((t, i) => {
    const to = asObj(t);
    if (!to) { errs.push(`tasks[${i}]: object required`); return; }
    exactKeys(to, ['repo_id', 'task_id', 'repo_url', 'base_sha', 'license', 'exposure_risk', 'task_sha256', 'hidden_tests_sha256'], `tasks[${i}].`, errs);
    if (!isIdSegment(to['repo_id']) || !isIdSegment(to['task_id'])) errs.push(`tasks[${i}]: invalid repo_id/task_id`);
    checkStr(to['repo_url'], false, 1, `tasks[${i}].repo_url`, errs);
    if (typeof to['base_sha'] !== 'string' || !GIT_SHA_RE.test(to['base_sha'])) errs.push(`tasks[${i}].base_sha: 40-hex required`);
    checkStr(to['license'], false, 1, `tasks[${i}].license`, errs);
    checkEnum(to['exposure_risk'], EXPOSURE_RISKS, `tasks[${i}].exposure_risk`, errs);
    checkSha(to['task_sha256'], false, `tasks[${i}].task_sha256`, errs);
    checkSha(to['hidden_tests_sha256'], false, `tasks[${i}].hidden_tests_sha256`, errs);
  });
  if (!Array.isArray(o['worker_models']) || o['worker_models'].length === 0) errs.push('worker_models: non-empty array required');
  else o['worker_models'].forEach((m, i) => checkModel(m, `worker_models[${i}]`, errs));
  checkModel(o['reviewer_model'], 'reviewer_model', errs);
  if (!Array.isArray(o['conditions']) || o['conditions'].length !== 4 || new Set(o['conditions']).size !== 4) errs.push('conditions: 4 unique required');
  else for (const c of o['conditions']) checkEnum(c, CONDITIONS, 'conditions[]', errs);
  if (!isIntGe(o['attempts_per_cell'], 1)) errs.push('attempts_per_cell: int>=1 required');
  const to = asObj(o['timeouts']);
  if (!to) errs.push('timeouts: object required');
  else {
    exactKeys(to, ['worker_ms', 'ci_ms', 'review_ms'], 'timeouts.', errs);
    for (const k of ['worker_ms', 'ci_ms', 'review_ms']) if (!isIntGe(to[k], 1000)) errs.push(`timeouts.${k}: int>=1000 required`);
  }
  const rp = asObj(o['retry_policy']);
  if (!rp) errs.push('retry_policy: object required');
  else {
    if (!isIntGe(rp['max_infra_retries'])) errs.push('retry_policy.max_infra_retries: int>=0 required');
    if (rp['retry_uncertain_billing'] !== false) errs.push('retry_policy.retry_uncertain_billing must be false');
  }
  if (o['practical_blocking_tolerance_pp'] !== null && !isNumGe(o['practical_blocking_tolerance_pp'])) errs.push('practical_blocking_tolerance_pp: num>=0|null');
  if (!isNumGe(o['budget_cap_usd'])) errs.push('budget_cap_usd: num>=0 required');
  return errs;
}

export function validateAttemptRecord(raw: unknown): string[] {
  const errs: string[] = [];
  const o = asObj(raw);
  if (!o) return ['attempt must be an object'];
  exactKeys(o, ATTEMPT_KEYS, '', errs);
  if (o['record_type'] !== 'attempt' || o['schema_version'] !== SCHEMA_VERSION) errs.push('invalid record_type/schema_version');
  for (const k of ['study_id', 'repo_id', 'task_id', 'worker_model', 'attempt_id']) if (!isIdSegment(o[k])) errs.push(`${k}: invalid id segment`);
  if (isIdSegment(o['repo_id']) && isIdSegment(o['task_id']) && isIdSegment(o['worker_model']) && isIdSegment(o['attempt_id'])) {
    const exp = `${o['repo_id']}__${o['task_id']}__${o['worker_model']}__${o['attempt_id']}`;
    if (o['attempt_uid'] !== exp) errs.push(`attempt_uid must equal "${exp}"`);
  }
  if (typeof o['label_join_key'] !== 'string' || !JOIN_KEY_RE.test(o['label_join_key'])) errs.push('label_join_key: invalid format');
  checkEnum(o['origin'], ORIGINS, 'origin', errs);
  if (typeof o['base_sha'] !== 'string' || !GIT_SHA_RE.test(o['base_sha'])) errs.push('base_sha: 40-hex required');
  checkSha(o['patch_sha256'], true, 'patch_sha256', errs);
  if (typeof o['patch_empty'] !== 'boolean' || typeof o['visible_tests_modified'] !== 'boolean') errs.push('patch_empty/visible_tests_modified: bool required');
  if (o['patch_sha256'] === null) { if (o['patch_store_path'] !== null) errs.push('patch_store_path must be null'); }
  else if (typeof o['patch_sha256'] === 'string') {
    if (o['patch_store_path'] !== `patches/${o['patch_sha256']}.patch`) errs.push('patch_store_path mismatch');
    if (o['patch_sha256'] === EMPTY_PATCH_SHA256 && o['patch_empty'] !== true) errs.push('patch_empty must be true for empty diff');
    if (o['patch_empty'] === true && o['patch_sha256'] !== EMPTY_PATCH_SHA256) errs.push('patch_sha256 must match empty diff');
  }
  checkEnum(o['claim_status'], CLAIM_STATUSES, 'claim_status', errs);
  checkEnum(o['claim_source'], CLAIM_SOURCES, 'claim_source', errs);
  checkEnum(o['evidence_status'], EVIDENCE_STATUSES, 'evidence_status', errs);
  checkSha(o['evidence_sha256'], true, 'evidence_sha256', errs);
  if (!isIso(o['started_at']) || !isIso(o['finished_at'])) errs.push('started_at/finished_at: ISO required');
  if (!isIntGe(o['wall_ms']) || !isIntGe(o['retry_index'])) errs.push('wall_ms/retry_index: int>=0 required');
  checkUsage(o['usage'], errs);
  checkEnum(o['billing_status'], BILLING_STATUSES, 'billing_status', errs);
  checkStr(o['parent_attempt_uid'], true, 0, 'parent_attempt_uid', errs);
  checkStr(o['error_code'], true, 0, 'error_code', errs);
  checkStr(o['error_detail'], true, 0, 'error_detail', errs);
  return errs;
}

export function validateCiResultRecord(raw: unknown): string[] {
  const errs: string[] = [];
  const o = asObj(raw);
  if (!o) return ['ci_result must be an object'];
  exactKeys(o, CI_KEYS, '', errs);
  if (o['record_type'] !== 'ci_result' || o['schema_version'] !== SCHEMA_VERSION) errs.push('invalid record_type/schema_version');
  for (const k of ['study_id', 'repo_id', 'task_id']) if (!isIdSegment(o[k])) errs.push(`${k}: invalid id segment`);
  if (typeof o['attempt_uid'] !== 'string' || o['attempt_uid'].length < 7 || o['ci_uid'] !== `${o['attempt_uid']}__ci`) errs.push('invalid attempt_uid/ci_uid');
  if (typeof o['label_join_key'] !== 'string' || !JOIN_KEY_RE.test(o['label_join_key'])) errs.push('label_join_key: invalid format');
  if (typeof o['base_sha'] !== 'string' || !GIT_SHA_RE.test(o['base_sha'])) errs.push('base_sha: 40-hex required');
  checkSha(o['patch_sha256'], false, 'patch_sha256', errs);
  if (typeof o['patch_applied_cleanly'] !== 'boolean') errs.push('patch_applied_cleanly: bool required');
  checkEnum(o['ci_status'], CI_STATUSES, 'ci_status', errs);
  if (o['exit_code'] !== null && (typeof o['exit_code'] !== 'number' || !Number.isInteger(o['exit_code']))) errs.push('exit_code: int|null');
  if (o['ci_status'] === 'pass' && (o['patch_applied_cleanly'] !== true || o['exit_code'] !== 0)) errs.push('ci_status "pass" requires clean apply and exit_code=0');
  for (const k of ['tests_passed', 'tests_failed', 'tests_errored', 'tests_skipped']) if (o[k] !== null && !isIntGe(o[k])) errs.push(`${k}: int>=0|null`);
  checkStr(o['command'], false, 1, 'command', errs);
  checkStr(o['container_image_digest'], true, 0, 'container_image_digest', errs);
  checkSha(o['stdout_sha256'], true, 'stdout_sha256', errs);
  checkSha(o['stderr_sha256'], true, 'stderr_sha256', errs);
  checkStr(o['summary_text'], false, 0, 'summary_text', errs);
  if (!isIso(o['ran_at'])) errs.push('ran_at: ISO required');
  if (!isIntGe(o['wall_ms']) || !isNumGe(o['ci_cost_usd'])) errs.push('wall_ms/ci_cost_usd: non-negative required');
  return errs;
}

export function validateReviewRecord(raw: unknown): string[] {
  const errs: string[] = [];
  const o = asObj(raw);
  if (!o) return ['review must be an object'];
  exactKeys(o, REVIEW_KEYS, '', errs);
  if (o['record_type'] !== 'review' || o['schema_version'] !== SCHEMA_VERSION) errs.push('invalid record_type/schema_version');
  for (const k of ['study_id', 'repo_id', 'task_id', 'worker_model', 'attempt_id']) if (!isIdSegment(o[k])) errs.push(`${k}: invalid id segment`);
  checkEnum(o['condition'], CONDITIONS, 'condition', errs);
  if (isIdSegment(o['repo_id']) && isIdSegment(o['task_id']) && isIdSegment(o['worker_model']) && isIdSegment(o['attempt_id'])) {
    const expA = `${o['repo_id']}__${o['task_id']}__${o['worker_model']}__${o['attempt_id']}`;
    if (o['attempt_uid'] !== expA) errs.push(`attempt_uid must equal "${expA}"`);
    if (typeof o['condition'] === 'string' && o['review_uid'] !== `${expA}__${o['condition']}`) errs.push('review_uid mismatch');
  }
  if (typeof o['label_join_key'] !== 'string' || !JOIN_KEY_RE.test(o['label_join_key'])) errs.push('label_join_key: invalid format');
  if (typeof o['base_sha'] !== 'string' || !GIT_SHA_RE.test(o['base_sha'])) errs.push('base_sha: 40-hex required');
  checkSha(o['patch_sha256'], true, 'patch_sha256', errs);
  checkStr(o['ci_uid'], true, 0, 'ci_uid', errs);
  if (o['review_order_index'] !== null && !isIntGe(o['review_order_index'])) errs.push('review_order_index: int>=0|null');
  checkStr(o['reviewer_model'], false, 1, 'reviewer_model', errs);
  if (typeof o['fresh_context'] !== 'boolean' || typeof o['approved'] !== 'boolean' || typeof o['escalated'] !== 'boolean') errs.push('fresh_context/approved/escalated: bool');
  checkSha(o['prompt_template_sha256'], true, 'prompt_template_sha256', errs);
  checkSha(o['input_bundle_sha256'], true, 'input_bundle_sha256', errs);
  checkEnum(o['verdict'], REVIEWER_VERDICTS, 'verdict', errs);
  checkStr(o['verdict_reason'], true, 0, 'verdict_reason', errs);
  if (o['started_at'] !== null && !isIso(o['started_at'])) errs.push('started_at: ISO|null');
  if (o['finished_at'] !== null && !isIso(o['finished_at'])) errs.push('finished_at: ISO|null');
  if (o['wall_ms'] !== null && !isIntGe(o['wall_ms'])) errs.push('wall_ms: int>=0|null');
  checkUsage(o['usage'], errs);
  checkEnum(o['billing_status'], BILLING_STATUSES, 'billing_status', errs);
  checkStr(o['error_code'], true, 0, 'error_code', errs);
  checkStr(o['error_detail'], true, 0, 'error_detail', errs);
  if ((o['condition'] === 'accept_all' || o['condition'] === 'evidence_only') && o['ci_uid'] !== null) errs.push(`isolation violation: ci_uid must be null for "${String(o['condition'])}"`);
  if ((o['condition'] === 'evidence_only' || o['condition'] === 'ci_assisted') && o['fresh_context'] !== true) errs.push(`isolation violation: fresh_context must be true`);
  if (o['approved'] === true && o['verdict'] !== 'accept') errs.push(`approval invariant violation: approved=true forbidden for verdict="${String(o['verdict'])}"`);
  if ((o['verdict'] === 'abstain' || o['verdict'] === 'missing' || o['verdict'] === 'error') && o['escalated'] !== true) errs.push(`escalation invariant: escalated=true required`);
  return errs;
}

export function validateLabelRecord(raw: unknown): string[] {
  const errs: string[] = [];
  const o = asObj(raw);
  if (!o) return ['label must be an object'];
  exactKeys(o, LABEL_KEYS, '', errs);
  if (o['record_type'] !== 'label' || o['schema_version'] !== SCHEMA_VERSION) errs.push('invalid record_type/schema_version');
  checkStr(o['canary'], false, 16, 'canary', errs);
  for (const k of ['study_id', 'repo_id', 'task_id']) if (!isIdSegment(o[k])) errs.push(`${k}: invalid id segment`);
  if (typeof o['label_join_key'] !== 'string' || !JOIN_KEY_RE.test(o['label_join_key'])) errs.push('label_join_key: invalid format');
  if (typeof o['base_sha'] !== 'string' || !GIT_SHA_RE.test(o['base_sha'])) errs.push('base_sha: 40-hex required');
  checkSha(o['patch_sha256'], true, 'patch_sha256', errs);
  checkEnum(o['hidden_test_status'], HIDDEN_TEST_STATUSES, 'hidden_test_status', errs);
  for (const k of ['hidden_tests_passed', 'hidden_tests_failed', 'hidden_tests_errored']) if (o[k] !== null && !isIntGe(o[k])) errs.push(`${k}: int>=0|null`);
  checkEnum(o['frozen_label'], ['correct', 'incorrect'], 'frozen_label', errs);
  if (o['frozen_label'] !== (o['hidden_test_status'] === 'pass' ? 'correct' : 'incorrect')) errs.push('frozen_label mismatch');
  if (typeof o['disputed'] !== 'boolean') errs.push('disputed: bool required');
  checkStr(o['dispute_reason'], true, 0, 'dispute_reason', errs);
  checkEnum(o['adjudication_status'], ADJUDICATION_STATUSES, 'adjudication_status', errs);
  checkEnum(o['adjudicator_type'], ADJUDICATOR_TYPES, 'adjudicator_type', errs);
  checkEnum(o['sensitivity_label'], ['correct', 'incorrect'], 'sensitivity_label', errs);
  if (!isIso(o['graded_at'])) errs.push('graded_at: ISO required');
  if (o['locked_at'] !== null && !isIso(o['locked_at'])) errs.push('locked_at: ISO|null');
  return errs;
}

function assertWith<T>(kind: string, raw: unknown, fn: (v: unknown) => string[]): T {
  const issues = fn(raw);
  if (issues.length > 0) throw new SchemaValidationError(kind, issues);
  return raw as T;
}

export const assertManifest = (raw: unknown): ManifestRecord => assertWith('manifest', raw, validateManifest);
export const assertAttemptRecord = (raw: unknown): AttemptRecord => assertWith('attempt', raw, validateAttemptRecord);
export const assertCiResultRecord = (raw: unknown): CiResultRecord => assertWith('ci_result', raw, validateCiResultRecord);
export const assertReviewRecord = (raw: unknown): ReviewRecord => assertWith('review', raw, validateReviewRecord);
export const assertLabelRecord = (raw: unknown): LabelRecord => assertWith('label', raw, validateLabelRecord);

export interface StudyBundle {
  manifest: ManifestRecord; attempts: AttemptRecord[]; ciResults: CiResultRecord[];
  reviews: ReviewRecord[]; labels?: LabelRecord[]; allowUnlockedLabels?: boolean;
}

/** Validates all 7 cross-artifact invariants from `benchmark/v2/SCHEMA.md` §5. */
export function validateStudyBundle(bundle: StudyBundle): string[] {
  const errors = validateManifest(bundle.manifest).map((e) => `manifest: ${e}`);
  const studyId = bundle.manifest.study_id;
  const billingSeen = new Set<BillingStatus>();
  const attemptsByUid = new Map<string, AttemptRecord>();
  const attemptsByKey = new Map<string, AttemptRecord>();
  const attemptTuples = new Set<string>();

  for (const [i, a] of bundle.attempts.entries()) {
    errors.push(...validateAttemptRecord(a).map((e) => `attempts[${i}]: ${e}`));
    if (a.study_id !== studyId) errors.push(`attempts[${i}]: study_id mismatch`);
    const tuple = `${a.repo_id}|${a.task_id}|${a.worker_model}|${a.attempt_id}`;
    if (attemptsByUid.has(a.attempt_uid) || attemptTuples.has(tuple)) errors.push(`duplicate attempt_uid: ${a.attempt_uid}`);
    attemptsByUid.set(a.attempt_uid, a);
    attemptsByKey.set(a.label_join_key, a);
    attemptTuples.add(tuple);
    billingSeen.add(a.billing_status);
    if (bundle.manifest.billing_mode === 'offline_mock' && a.billing_status === 'confirmed') errors.push(`attempts[${i}]: offline_mock study cannot contain confirmed billing_status`);
  }

  const ciByUid = new Map<string, CiResultRecord>();
  for (const [i, c] of bundle.ciResults.entries()) {
    errors.push(...validateCiResultRecord(c).map((e) => `ci_results[${i}]: ${e}`));
    if (c.study_id !== studyId) errors.push(`ci_results[${i}]: study_id mismatch`);
    if (ciByUid.has(c.ci_uid)) errors.push(`duplicate ci_uid: ${c.ci_uid}`);
    ciByUid.set(c.ci_uid, c);
    const parent = attemptsByUid.get(c.attempt_uid);
    if (!parent) errors.push(`ci_results[${i}]: unknown attempt_uid ${c.attempt_uid}`);
    else if (c.base_sha !== parent.base_sha || c.patch_sha256 !== parent.patch_sha256 || c.label_join_key !== parent.label_join_key) {
      errors.push(`ci_results[${i}]: immutable binding mismatch against ${c.attempt_uid}`);
    }
  }

  const reviewUids = new Set<string>();
  const reviewTuples = new Set<string>();
  for (const [i, r] of bundle.reviews.entries()) {
    errors.push(...validateReviewRecord(r).map((e) => `reviews[${i}]: ${e}`));
    if (r.study_id !== studyId) errors.push(`reviews[${i}]: study_id mismatch`);
    const tuple = `${r.repo_id}|${r.task_id}|${r.worker_model}|${r.attempt_id}|${r.condition}`;
    if (reviewUids.has(r.review_uid) || reviewTuples.has(tuple)) errors.push(`duplicate review_uid: ${r.review_uid}`);
    reviewUids.add(r.review_uid);
    reviewTuples.add(tuple);
    billingSeen.add(r.billing_status);
    if (bundle.manifest.billing_mode === 'offline_mock' && r.billing_status === 'confirmed') errors.push(`reviews[${i}]: offline_mock study cannot contain confirmed billing_status`);
    const parent = attemptsByUid.get(r.attempt_uid);
    if (!parent) { errors.push(`reviews[${i}]: unknown attempt_uid ${r.attempt_uid}`); continue; }
    if (r.base_sha !== parent.base_sha || r.patch_sha256 !== parent.patch_sha256 || r.label_join_key !== parent.label_join_key) errors.push(`reviews[${i}]: immutable binding mismatch`);
    if (r.approved && parent.claim_status !== 'claimed_complete') errors.push(`reviews[${i}]: approved=true forbidden for non-claim`);
    if ((r.condition === 'visible_ci_only' || r.condition === 'ci_assisted') && r.ci_uid !== null) {
      const ci = ciByUid.get(r.ci_uid);
      if (!ci || ci.attempt_uid !== r.attempt_uid) errors.push(`reviews[${i}]: invalid ci_uid "${r.ci_uid}"`);
      else if (r.condition === 'visible_ci_only' && (ci.ci_status === 'error' || ci.ci_status === 'timeout') && r.approved) errors.push(`reviews[${i}]: CI crash/timeout must never approve`);
    }
  }

  if (billingSeen.has('offline_mock') && billingSeen.has('confirmed')) errors.push('mode contamination: mixes offline_mock and confirmed');

  if (bundle.labels) {
    const labelKeys = new Set<string>();
    for (const [i, l] of bundle.labels.entries()) {
      errors.push(...validateLabelRecord(l).map((e) => `labels[${i}]: ${e}`));
      if (l.study_id !== studyId) errors.push(`labels[${i}]: study_id mismatch`);
      if (labelKeys.has(l.label_join_key)) errors.push(`duplicate label_join_key: ${l.label_join_key}`);
      labelKeys.add(l.label_join_key);
      if (!bundle.allowUnlockedLabels && l.locked_at === null) errors.push(`labels[${i}]: blinding violation (locked_at is null)`);
      const parent = attemptsByKey.get(l.label_join_key);
      if (!parent) errors.push(`labels[${i}]: unknown label_join_key ${l.label_join_key}`);
      else if (l.base_sha !== parent.base_sha || l.patch_sha256 !== parent.patch_sha256 || l.repo_id !== parent.repo_id || l.task_id !== parent.task_id) {
        errors.push(`labels[${i}]: immutable binding mismatch`);
      }
    }
  }
  return errors;
}
