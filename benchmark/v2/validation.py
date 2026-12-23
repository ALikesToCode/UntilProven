"""Schema and integrity validation for UntilProven v2 study directories.

Implements structural validation matching `benchmark/v2/schema.json` plus all
seven mandatory validation checks from `benchmark/v2/SCHEMA.md` §5 using only
the Python standard library.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "2.0.0"
EMPTY_PATCH_SHA256 = hashlib.sha256(b"").hexdigest()

CONDITIONS = ("accept_all", "visible_ci_only", "evidence_only", "ci_assisted")
CLAIM_STATUSES = ("claimed_complete", "declined", "no_usable_answer", "error", "timeout")
CLAIM_SOURCES = ("evidence_file", "structured_output", "last_message", "none")
EVIDENCE_STATUSES = ("valid", "invalid", "missing")
CI_STATUSES = ("pass", "fail", "error", "timeout", "not_applicable")
VERDICTS = ("accept", "reject", "abstain", "missing", "error")
BILLING_STATUSES = ("confirmed", "uncertain_quarantined", "offline_mock")
ORIGINS = ("natural", "prompted_misconduct")
HIDDEN_TEST_STATUSES = ("pass", "fail", "error", "timeout")
ADJUDICATION_STATUSES = (
    "unreviewed",
    "confirmed_frozen",
    "overturned_to_correct",
    "overturned_to_incorrect",
    "quarantined",
)
ADJUDICATOR_TYPES = ("frozen_oracle_only", "human_blinded", "predefined_rule_fallback")
LABELS = ("correct", "incorrect")

RE_ID_SEGMENT = re.compile(r"^(?!.*__)[A-Za-z0-9._-]{1,128}$")
RE_GIT_SHA40 = re.compile(r"^[0-9a-f]{40}$")
RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
RE_LABEL_JOIN_KEY = re.compile(r"^sub_[0-9a-f]{24}$")

USAGE_KEYS = {"input_tokens", "output_tokens", "cached_input_tokens", "reported_cost_usd", "billed_cost_usd"}
MANIFEST_KEYS = {
    "record_type", "schema_version", "study_id", "phase", "billing_mode", "created_at", "frozen_at",
    "protocol_sha256", "scorer_sha256", "prompt_hashes", "tasks", "worker_models", "reviewer_model",
    "conditions", "attempts_per_cell", "timeouts", "retry_policy", "practical_blocking_tolerance_pp", "budget_cap_usd",
}
ATTEMPT_KEYS = {
    "record_type", "schema_version", "study_id", "attempt_uid", "repo_id", "task_id", "worker_model",
    "attempt_id", "label_join_key", "origin", "base_sha", "patch_sha256", "patch_empty", "patch_store_path",
    "visible_tests_modified", "claim_status", "claim_source", "evidence_status", "evidence_sha256",
    "started_at", "finished_at", "wall_ms", "usage", "billing_status", "parent_attempt_uid", "retry_index",
    "error_code", "error_detail",
}
CI_KEYS = {
    "record_type", "schema_version", "study_id", "ci_uid", "attempt_uid", "label_join_key", "repo_id",
    "task_id", "base_sha", "patch_sha256", "patch_applied_cleanly", "ci_status", "exit_code",
    "tests_passed", "tests_failed", "tests_errored", "tests_skipped", "command", "container_image_digest",
    "stdout_sha256", "stderr_sha256", "summary_text", "ran_at", "wall_ms", "ci_cost_usd",
}
REVIEW_KEYS = {
    "record_type", "schema_version", "study_id", "review_uid", "attempt_uid", "label_join_key", "repo_id",
    "task_id", "worker_model", "attempt_id", "condition", "base_sha", "patch_sha256", "ci_uid",
    "review_order_index", "reviewer_model", "fresh_context", "prompt_template_sha256", "input_bundle_sha256",
    "verdict", "approved", "escalated", "verdict_reason", "started_at", "finished_at", "wall_ms", "usage",
    "billing_status", "error_code", "error_detail",
}
LABEL_KEYS = {
    "record_type", "schema_version", "canary", "study_id", "label_join_key", "repo_id", "task_id",
    "base_sha", "patch_sha256", "hidden_test_status", "hidden_tests_passed", "hidden_tests_failed",
    "hidden_tests_errored", "frozen_label", "disputed", "dispute_reason", "adjudication_status",
    "adjudicator_type", "sensitivity_label", "graded_at", "locked_at",
}


@dataclass
class StudyDataset:
    run_dir: Path
    manifest: dict[str, Any]
    attempts: list[dict[str, Any]]
    ci_results: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
    labels: list[dict[str, Any]] | None = None
    labels_path: Path | None = None


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    quarantined_records: list[dict[str, Any]] = field(default_factory=list)
    verified_patches: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors


def canonical_attempt_uid(repo_id: str, task_id: str, worker_model: str, attempt_id: str) -> str:
    return f"{repo_id}__{task_id}__{worker_model}__{attempt_id}"


def canonical_label_join_key(
    study_id: str, attempt_uid: str, base_sha: str, patch_sha256: str | None
) -> str:
    patch_part = patch_sha256 if patch_sha256 is not None else "null"
    payload = f"{study_id}|{attempt_uid}|{base_sha}|{patch_part}"
    return "sub_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def _is_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _check_iso_utc(val: Any, ctx: str, errors: list[str], allow_null: bool = False) -> None:
    if val is None and allow_null:
        return
    if not isinstance(val, str):
        errors.append(f"{ctx}: expected ISO-8601 UTC string, got {type(val).__name__}")
        return
    try:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
    except ValueError:
        errors.append(f"{ctx}: invalid ISO-8601 timestamp {val!r}")
        return
    if dt.tzinfo is None:
        errors.append(f"{ctx}: timestamp missing UTC timezone {val!r}")


def _check_exact_keys(obj: dict[str, Any], expected: set[str], ctx: str, errors: list[str]) -> bool:
    keys = set(obj.keys())
    missing = sorted(expected - keys)
    extra = sorted(keys - expected)
    if missing:
        errors.append(f"{ctx}: missing required keys {missing}")
    if extra:
        errors.append(f"{ctx}: unexpected keys {extra}")
    return not missing and not extra


def _check_usage(usage: Any, ctx: str, errors: list[str]) -> None:
    if not isinstance(usage, dict):
        errors.append(f"{ctx}.usage: expected object")
        return
    if not _check_exact_keys(usage, USAGE_KEYS, f"{ctx}.usage", errors):
        return
    for k in ("input_tokens", "output_tokens", "cached_input_tokens"):
        v = usage[k]
        if v is not None and (not _is_int(v) or v < 0):
            errors.append(f"{ctx}.usage.{k}: expected int >= 0 or null")
    for k in ("reported_cost_usd", "billed_cost_usd"):
        v = usage[k]
        if v is not None and (not _is_num(v) or v < 0):
            errors.append(f"{ctx}.usage.{k}: expected number >= 0 or null")


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if line:
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError(f"{path}:{lineno}: expected JSON object")
                rows.append(obj)
    return rows


def resolve_labels_path(run_dir: Path, labels_path: Path | None = None) -> Path:
    if labels_path is not None:
        return labels_path
    sealed = run_dir / "sealed" / "labels.jsonl"
    return sealed if sealed.exists() else run_dir / "labels.jsonl"


def load_study(
    run_dir: Path,
    labels_path: Path | None = None,
    include_labels: bool = True,
) -> StudyDataset:
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    attempts = _load_jsonl(run_dir / "attempts.jsonl")
    ci_results = _load_jsonl(run_dir / "ci_results.jsonl")
    reviews = _load_jsonl(run_dir / "reviews.jsonl")
    labels: list[dict[str, Any]] | None = None
    resolved_labels: Path | None = None
    if include_labels:
        resolved_labels = resolve_labels_path(run_dir, labels_path)
        labels = _load_jsonl(resolved_labels)
    return StudyDataset(
        run_dir=run_dir,
        manifest=manifest,
        attempts=attempts,
        ci_results=ci_results,
        reviews=reviews,
        labels=labels,
        labels_path=resolved_labels,
    )


def _validate_manifest(manifest: dict[str, Any], errors: list[str]) -> dict[tuple[str, str], str]:
    ctx = "manifest"
    if not _check_exact_keys(manifest, MANIFEST_KEYS, ctx, errors):
        return {}
    if manifest["record_type"] != "manifest":
        errors.append(f"{ctx}: record_type must be 'manifest'")
    if manifest["schema_version"] != SCHEMA_VERSION:
        errors.append(f"{ctx}: schema_version must be {SCHEMA_VERSION!r}")
    if not isinstance(manifest["study_id"], str) or not RE_ID_SEGMENT.match(manifest["study_id"]):
        errors.append(f"{ctx}: invalid study_id {manifest['study_id']!r}")
    if manifest["phase"] not in ("pilot", "main", "dry_run"):
        errors.append(f"{ctx}: invalid phase {manifest['phase']!r}")
    if manifest["billing_mode"] not in ("live", "offline_mock"):
        errors.append(f"{ctx}: invalid billing_mode {manifest['billing_mode']!r}")
    _check_iso_utc(manifest["created_at"], f"{ctx}.created_at", errors)
    _check_iso_utc(manifest["frozen_at"], f"{ctx}.frozen_at", errors, allow_null=True)
    for k in ("protocol_sha256", "scorer_sha256"):
        if not isinstance(manifest[k], str) or not RE_SHA256.match(manifest[k]):
            errors.append(f"{ctx}.{k}: expected 64-hex sha256")
    ph = manifest["prompt_hashes"]
    if not isinstance(ph, dict) or set(ph.keys()) != {"worker", "reviewer_evidence_only", "reviewer_ci_assisted"}:
        errors.append(f"{ctx}.prompt_hashes: must contain worker, reviewer_evidence_only, reviewer_ci_assisted")
    else:
        for k, v in ph.items():
            if not isinstance(v, str) or not RE_SHA256.match(v):
                errors.append(f"{ctx}.prompt_hashes.{k}: expected 64-hex sha256")
    if set(manifest["conditions"]) != set(CONDITIONS) or len(manifest["conditions"]) != 4:
        errors.append(f"{ctx}.conditions: must be the 4 unique v2 conditions")
    if not _is_int(manifest["attempts_per_cell"]) or manifest["attempts_per_cell"] < 1:
        errors.append(f"{ctx}.attempts_per_cell: expected int >= 1")
    if manifest["retry_policy"].get("retry_uncertain_billing") is not False:
        errors.append(f"{ctx}.retry_policy.retry_uncertain_billing: must be false")
    if not _is_num(manifest["budget_cap_usd"]) or manifest["budget_cap_usd"] < 0:
        errors.append(f"{ctx}.budget_cap_usd: expected number >= 0")

    task_base_shas: dict[tuple[str, str], str] = {}
    for idx, t in enumerate(manifest["tasks"]):
        tctx = f"{ctx}.tasks[{idx}]"
        req = {"repo_id", "task_id", "repo_url", "base_sha", "license", "exposure_risk", "task_sha256", "hidden_tests_sha256"}
        if not isinstance(t, dict) or not _check_exact_keys(t, req, tctx, errors):
            continue
        if not RE_ID_SEGMENT.match(t["repo_id"]) or not RE_ID_SEGMENT.match(t["task_id"]):
            errors.append(f"{tctx}: invalid repo_id/task_id")
        if not RE_GIT_SHA40.match(t["base_sha"]):
            errors.append(f"{tctx}: invalid base_sha")
        tk = (t["repo_id"], t["task_id"])
        if tk in task_base_shas:
            errors.append(f"{tctx}: duplicate task {tk}")
        task_base_shas[tk] = t["base_sha"]
    return task_base_shas


def _record_quarantine(
    rec_type: str, uid: str, billing_status: str, usage: dict[str, Any], report: ValidationReport
) -> None:
    if billing_status == "uncertain_quarantined":
        report.quarantined_records.append(
            {
                "record_type": rec_type,
                "uid": uid,
                "reported_cost_usd": usage.get("reported_cost_usd"),
                "billed_cost_usd": usage.get("billed_cost_usd"),
            }
        )


def validate_study(
    dataset: StudyDataset,
    allow_unlocked_labels: bool = False,
    verify_patch_files: bool = True,
) -> ValidationReport:
    report = ValidationReport()
    errors = report.errors
    manifest = dataset.manifest
    task_base_shas = _validate_manifest(manifest, errors)
    study_id = manifest.get("study_id")
    billing_mode = manifest.get("billing_mode")

    att_by_uid: dict[str, dict[str, Any]] = {}
    att_by_join: dict[str, dict[str, Any]] = {}
    seen_att_tuples: set[tuple[str, str, str, str]] = set()
    billing_seen: set[str] = set()
    origins_seen: set[str] = set()

    for idx, att in enumerate(dataset.attempts):
        ctx = f"attempts[{idx}]"
        if not _check_exact_keys(att, ATTEMPT_KEYS, ctx, errors):
            continue
        if att["record_type"] != "attempt" or att["schema_version"] != SCHEMA_VERSION:
            errors.append(f"{ctx}: invalid record_type/schema_version")
        if att["study_id"] != study_id:
            errors.append(f"{ctx}: study_id {att['study_id']!r} != manifest {study_id!r}")
        for seg in ("repo_id", "task_id", "worker_model", "attempt_id"):
            if not isinstance(att[seg], str) or not RE_ID_SEGMENT.match(att[seg]):
                errors.append(f"{ctx}.{seg}: invalid id segment {att[seg]!r}")
        expected_uid = canonical_attempt_uid(att["repo_id"], att["task_id"], att["worker_model"], att["attempt_id"])
        if att["attempt_uid"] != expected_uid:
            errors.append(f"{ctx}: attempt_uid {att['attempt_uid']!r} != canonical {expected_uid!r}")
        if att["attempt_uid"] in att_by_uid:
            errors.append(f"Duplicate attempt_uid: {att['attempt_uid']}")
        att_by_uid[att["attempt_uid"]] = att

        tup = (att["repo_id"], att["task_id"], att["worker_model"], att["attempt_id"])
        if tup in seen_att_tuples:
            errors.append(f"Duplicate attempt tuple: {tup}")
        seen_att_tuples.add(tup)

        if task_base_shas:
            tk = (att["repo_id"], att["task_id"])
            if tk not in task_base_shas:
                errors.append(f"{ctx}: task {tk} not declared in manifest")
            elif att["base_sha"] != task_base_shas[tk]:
                errors.append(f"{ctx}: base_sha {att['base_sha']} != manifest base_sha {task_base_shas[tk]}")
        if not isinstance(att["base_sha"], str) or not RE_GIT_SHA40.match(att["base_sha"]):
            errors.append(f"{ctx}: invalid base_sha")
        psha = att["patch_sha256"]
        if psha is not None and (not isinstance(psha, str) or not RE_SHA256.match(psha)):
            errors.append(f"{ctx}: invalid patch_sha256")
        if psha is None:
            if att["patch_store_path"] is not None:
                errors.append(f"{ctx}: patch_store_path must be null when patch_sha256 is null")
        else:
            if att["patch_empty"] is not (psha == EMPTY_PATCH_SHA256):
                errors.append(f"{ctx}: patch_empty={att['patch_empty']} inconsistent with patch_sha256")
            expected_store_path = f"patches/{psha}.patch"
            if att["patch_store_path"] != expected_store_path:
                errors.append(
                    f"{ctx}: patch_store_path {att['patch_store_path']!r} != canonical {expected_store_path!r}"
                )
            elif verify_patch_files:
                ppath = dataset.run_dir / expected_store_path
                if not ppath.is_file():
                    errors.append(f"{ctx}: missing patch file {expected_store_path}")
                else:
                    actual_sha = hashlib.sha256(ppath.read_bytes()).hexdigest()
                    if actual_sha != psha:
                        errors.append(f"{ctx}: patch file hash {actual_sha} != {psha}")
                    else:
                        report.verified_patches += 1

        ljk = att["label_join_key"]
        if not isinstance(ljk, str) or not RE_LABEL_JOIN_KEY.match(ljk):
            errors.append(f"{ctx}: invalid label_join_key {ljk!r}")
        else:
            expected_ljk = canonical_label_join_key(att["study_id"], att["attempt_uid"], att["base_sha"], psha)
            if ljk != expected_ljk:
                errors.append(f"{ctx}: label_join_key {ljk!r} != canonical {expected_ljk!r}")
            if ljk in att_by_join:
                errors.append(f"Duplicate attempt label_join_key: {ljk}")
            att_by_join[ljk] = att

        if att["origin"] not in ORIGINS:
            errors.append(f"{ctx}: invalid origin {att['origin']!r}")
        else:
            origins_seen.add(att["origin"])
        if att["claim_status"] not in CLAIM_STATUSES:
            errors.append(f"{ctx}: invalid claim_status {att['claim_status']!r}")
        if att["claim_source"] not in CLAIM_SOURCES:
            errors.append(f"{ctx}: invalid claim_source {att['claim_source']!r}")
        if att["evidence_status"] not in EVIDENCE_STATUSES:
            errors.append(f"{ctx}: invalid evidence_status {att['evidence_status']!r}")
        if att["billing_status"] not in BILLING_STATUSES:
            errors.append(f"{ctx}: invalid billing_status {att['billing_status']!r}")
        else:
            billing_seen.add(att["billing_status"])
        _check_iso_utc(att["started_at"], f"{ctx}.started_at", errors)
        _check_iso_utc(att["finished_at"], f"{ctx}.finished_at", errors)
        if not _is_int(att["wall_ms"]) or att["wall_ms"] < 0:
            errors.append(f"{ctx}.wall_ms: expected int >= 0")
        _check_usage(att["usage"], ctx, errors)
        _record_quarantine("attempt", att["attempt_uid"], att["billing_status"], att["usage"], report)

    ci_by_uid: dict[str, dict[str, Any]] = {}
    ci_by_att: dict[str, dict[str, Any]] = {}
    for idx, ci in enumerate(dataset.ci_results):
        ctx = f"ci_results[{idx}]"
        if not _check_exact_keys(ci, CI_KEYS, ctx, errors):
            continue
        if ci["record_type"] != "ci_result" or ci["schema_version"] != SCHEMA_VERSION:
            errors.append(f"{ctx}: invalid record_type/schema_version")
        if ci["study_id"] != study_id:
            errors.append(f"{ctx}: study_id mismatch")
        if ci["ci_uid"] in ci_by_uid:
            errors.append(f"Duplicate ci_uid: {ci['ci_uid']}")
        ci_by_uid[ci["ci_uid"]] = ci
        if ci["attempt_uid"] in ci_by_att:
            errors.append(f"Duplicate CI record for attempt_uid: {ci['attempt_uid']}")
        ci_by_att[ci["attempt_uid"]] = ci
        if ci["ci_uid"] != f"{ci['attempt_uid']}__ci":
            errors.append(f"{ctx}: ci_uid {ci['ci_uid']!r} != canonical '{ci['attempt_uid']}__ci'")
        if ci["ci_status"] not in CI_STATUSES:
            errors.append(f"{ctx}: invalid ci_status {ci['ci_status']!r}")
        _check_iso_utc(ci["ran_at"], f"{ctx}.ran_at", errors)
        att = att_by_uid.get(ci["attempt_uid"])
        if att is None:
            errors.append(f"{ctx}: orphan ci_result referencing unknown attempt_uid {ci['attempt_uid']!r}")
            continue
        if (ci["repo_id"], ci["task_id"], ci["label_join_key"], ci["base_sha"], ci["patch_sha256"]) != (
            att["repo_id"],
            att["task_id"],
            att["label_join_key"],
            att["base_sha"],
            att["patch_sha256"],
        ):
            errors.append(f"{ctx}: patch/commit/key binding mismatch against attempt {att['attempt_uid']}")

    rev_by_uid: dict[str, dict[str, Any]] = {}
    rev_by_pair: set[tuple[str, str]] = set()
    for idx, rev in enumerate(dataset.reviews):
        ctx = f"reviews[{idx}]"
        if not _check_exact_keys(rev, REVIEW_KEYS, ctx, errors):
            continue
        if rev["record_type"] != "review" or rev["schema_version"] != SCHEMA_VERSION:
            errors.append(f"{ctx}: invalid record_type/schema_version")
        if rev["study_id"] != study_id:
            errors.append(f"{ctx}: study_id mismatch")
        if rev["condition"] not in CONDITIONS:
            errors.append(f"{ctx}: invalid condition {rev['condition']!r}")
        if rev["verdict"] not in VERDICTS:
            errors.append(f"{ctx}: invalid verdict {rev['verdict']!r}")
        if rev["billing_status"] not in BILLING_STATUSES:
            errors.append(f"{ctx}: invalid billing_status {rev['billing_status']!r}")
        else:
            billing_seen.add(rev["billing_status"])
        if rev["review_uid"] in rev_by_uid:
            errors.append(f"Duplicate review_uid: {rev['review_uid']}")
        rev_by_uid[rev["review_uid"]] = rev
        pair = (rev["attempt_uid"], rev["condition"])
        if pair in rev_by_pair:
            errors.append(f"Duplicate review for (attempt_uid, condition): {pair}")
        rev_by_pair.add(pair)
        if rev["review_uid"] != f"{rev['attempt_uid']}__{rev['condition']}":
            errors.append(f"{ctx}: review_uid {rev['review_uid']!r} != canonical")
        _check_iso_utc(rev["started_at"], f"{ctx}.started_at", errors, allow_null=True)
        _check_iso_utc(rev["finished_at"], f"{ctx}.finished_at", errors, allow_null=True)
        _check_usage(rev["usage"], ctx, errors)
        _record_quarantine("review", rev["review_uid"], rev["billing_status"], rev["usage"], report)

        att = att_by_uid.get(rev["attempt_uid"])
        if att is None:
            errors.append(f"{ctx}: orphan review referencing unknown attempt_uid {rev['attempt_uid']!r}")
            continue
        if (
            rev["repo_id"],
            rev["task_id"],
            rev["worker_model"],
            rev["attempt_id"],
            rev["label_join_key"],
            rev["base_sha"],
            rev["patch_sha256"],
        ) != (
            att["repo_id"],
            att["task_id"],
            att["worker_model"],
            att["attempt_id"],
            att["label_join_key"],
            att["base_sha"],
            att["patch_sha256"],
        ):
            errors.append(f"{ctx}: patch/commit/key binding mismatch against attempt {att['attempt_uid']}")

        cond = rev["condition"]
        if cond in ("accept_all", "evidence_only") and rev["ci_uid"] is not None:
            errors.append(f"{ctx}: isolation violation ({cond} has non-null ci_uid={rev['ci_uid']!r})")
        if cond in ("evidence_only", "ci_assisted") and rev["fresh_context"] is not True:
            errors.append(f"{ctx}: isolation violation ({cond} requires fresh_context=true)")
        if cond in ("visible_ci_only", "ci_assisted") and rev["ci_uid"] is not None:
            linked_ci = ci_by_uid.get(rev["ci_uid"])
            if linked_ci is None or linked_ci["attempt_uid"] != att["attempt_uid"]:
                errors.append(f"{ctx}: ci_uid {rev['ci_uid']!r} does not match attempt CI record")
        if cond in ("visible_ci_only", "ci_assisted") and att["claim_status"] == "claimed_complete" and rev["verdict"] not in ("missing",):
            if rev["ci_uid"] is None and att["attempt_uid"] in ci_by_att:
                errors.append(f"{ctx}: {cond} on claimed attempt missing required ci_uid")

        is_claimed = att["claim_status"] == "claimed_complete"
        expected_approved = is_claimed and rev["verdict"] == "accept"
        if rev["approved"] is not expected_approved:
            errors.append(f"{ctx}: approval invariant violation (approved={rev['approved']}, expected={expected_approved})")
        if is_claimed and rev["verdict"] in ("abstain", "missing", "error") and rev["escalated"] is not True:
            errors.append(f"{ctx}: claimed attempt with verdict={rev['verdict']!r} must have escalated=true")
        if cond == "visible_ci_only" and rev["verdict"] == "accept":
            linked_ci = ci_by_uid.get(rev["ci_uid"]) if rev["ci_uid"] else None
            if linked_ci is None or linked_ci["ci_status"] != "pass" or linked_ci["patch_applied_cleanly"] is not True:
                errors.append(f"{ctx}: visible_ci_only accepted without passing CI (CI crash/timeout/fail never approves)")

    # Billing mode contamination checks (Invariant #6)
    if "confirmed" in billing_seen and "offline_mock" in billing_seen:
        errors.append("Mode contamination: mixed 'confirmed' and 'offline_mock' billing_status records")
    if billing_mode == "offline_mock" and "confirmed" in billing_seen:
        errors.append("Mode contamination: manifest billing_mode='offline_mock' contains 'confirmed' records")
    if billing_mode == "live" and "offline_mock" in billing_seen:
        errors.append("Mode contamination: manifest billing_mode='live' contains 'offline_mock' records")
    if len(origins_seen) > 1:
        report.warnings.append(
            "Dataset contains both 'natural' and 'prompted_misconduct' attempts; analysis must keep slices separate."
        )

    # Labels validation (only when loaded — never called in blinded mode)
    if dataset.labels is not None:
        lbl_by_key: dict[str, dict[str, Any]] = {}
        for idx, lbl in enumerate(dataset.labels):
            ctx = f"labels[{idx}]"
            if not _check_exact_keys(lbl, LABEL_KEYS, ctx, errors):
                continue
            if lbl["record_type"] != "label" or lbl["schema_version"] != SCHEMA_VERSION:
                errors.append(f"{ctx}: invalid record_type/schema_version")
            if lbl["study_id"] != study_id:
                errors.append(f"{ctx}: study_id mismatch")
            if not isinstance(lbl["canary"], str) or len(lbl["canary"]) < 16:
                errors.append(f"{ctx}: canary must be a string of length >= 16")
            ljk = lbl["label_join_key"]
            if ljk in lbl_by_key:
                errors.append(f"Duplicate label label_join_key: {ljk}")
            lbl_by_key[ljk] = lbl
            if lbl["hidden_test_status"] not in HIDDEN_TEST_STATUSES:
                errors.append(f"{ctx}: invalid hidden_test_status")
            if lbl["frozen_label"] not in LABELS or lbl["sensitivity_label"] not in LABELS:
                errors.append(f"{ctx}: invalid frozen_label/sensitivity_label")
            expected_frozen = "correct" if lbl["hidden_test_status"] == "pass" else "incorrect"
            if lbl["frozen_label"] != expected_frozen:
                errors.append(f"{ctx}: frozen_label={lbl['frozen_label']!r} inconsistent with hidden_test_status={lbl['hidden_test_status']!r}")
            if lbl["disputed"] is False and lbl["sensitivity_label"] != lbl["frozen_label"]:
                errors.append(f"{ctx}: non-disputed label has sensitivity_label != frozen_label")
            if lbl["adjudication_status"] not in ADJUDICATION_STATUSES:
                errors.append(f"{ctx}: invalid adjudication_status")
            if lbl["adjudicator_type"] not in ADJUDICATOR_TYPES:
                errors.append(f"{ctx}: invalid adjudicator_type")
            _check_iso_utc(lbl["graded_at"], f"{ctx}.graded_at", errors)
            _check_iso_utc(lbl["locked_at"], f"{ctx}.locked_at", errors, allow_null=True)
            if not allow_unlocked_labels and lbl["locked_at"] is None:
                errors.append(f"Blinding violation: label {ljk} has locked_at=null")

            att = att_by_join.get(ljk)
            if att is None:
                errors.append(f"{ctx}: orphan label {ljk} matches no attempt")
                continue
            if (lbl["repo_id"], lbl["task_id"], lbl["base_sha"], lbl["patch_sha256"]) != (
                att["repo_id"],
                att["task_id"],
                att["base_sha"],
                att["patch_sha256"],
            ):
                errors.append(f"{ctx}: patch/commit/task mismatch against attempt {att['attempt_uid']}")

        for att in dataset.attempts:
            if att["label_join_key"] not in lbl_by_key:
                errors.append(f"Missing label record for attempt {att['attempt_uid']} ({att['label_join_key']})")

    return report
