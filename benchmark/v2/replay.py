#!/usr/bin/env python3
"""One-command offline CPU replay verifier for UntilProven v2 study directories.

Stdlib-only, $0.00, zero API keys, CPU-only verifier that checks:
  1. Required v2 analysis dependencies and study artifacts exist.
  2. `manifest.json` and every JSONL file parse cleanly without corruption.
  3. Every referenced patch blob matches its SHA-256 digest and every patch
     manifest in `patches/manifests/` matches its canonical `manifest_hash`.
  4. Missing / abstained / error verdicts never approve work.
  5. `analysis.py --blinded-check` passes with API-key env vars scrubbed.
  6. `analysis.py --report` passes with API-key env vars scrubbed.
  7. `reference_scorer.py` passes for every present origin and label mode
     (`frozen`, `sensitivity`) and matches `analysis.py` exactly on all shared
     counts, rates, paired differences, and missing-data sensitivity bounds.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REQUIRED_SCRIPTS = (
    "reference_scorer.py",
    "analysis.py",
    "validation.py",
    "stats_core.py",
    "report_render.py",
)
CONDITIONS = ("accept_all", "visible_ci_only", "evidence_only", "ci_assisted")
LABEL_MODES = ("frozen", "sensitivity")
SCRUBBED_ENV_KEYS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "AZURE_OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "MISTRAL_API_KEY",
    "XAI_API_KEY",
    "GROQ_API_KEY",
    "DEEPSEEK_API_KEY",
    "COHERE_API_KEY",
    "HF_TOKEN",
)


def _clean_offline_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in SCRUBBED_ENV_KEYS}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_jsonl_strict(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing required JSONL file: {path}")
    raw = path.read_text(encoding="utf-8")
    rows: list[dict[str, Any]] = []
    for lineno, line in enumerate(raw.splitlines(), 1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Corrupt JSONL at {path}:{lineno}: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError(f"Corrupt JSONL at {path}:{lineno}: expected JSON object, got {type(obj).__name__}")
        rows.append(obj)
    return rows


def resolve_labels_path(run_dir: Path, labels_path: Path | None = None) -> Path:
    if labels_path is not None:
        return labels_path
    sealed = run_dir / "sealed" / "labels.jsonl"
    if sealed.exists():
        return sealed
    return run_dir / "labels.jsonl"


def compute_patch_manifest_hash(manifest: dict[str, Any]) -> str:
    body = {
        "schema_version": manifest.get("schema_version"),
        "base_sha": manifest.get("base_sha"),
        "patch_sha256": manifest.get("patch_sha256"),
        "patch_empty": manifest.get("patch_empty"),
        "patch_store_path": manifest.get("patch_store_path"),
        "file_list": manifest.get("file_list"),
        "visible_tests_modified": manifest.get("visible_tests_modified"),
    }
    canonical = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return _sha256_bytes(canonical)


def verify_dependencies_and_files(run_dir: Path, labels_path: Path | None = None) -> dict[str, Any]:
    for script_name in REQUIRED_SCRIPTS:
        script_path = SCRIPT_DIR / script_name
        if not script_path.is_file():
            raise FileNotFoundError(f"Missing required benchmark v2 dependency: {script_path}")

    if not run_dir.is_dir():
        raise FileNotFoundError(f"Study directory does not exist: {run_dir}")

    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing required manifest file: {manifest_path}")
    manifest_bytes = manifest_path.read_bytes()
    manifest_sha256 = _sha256_bytes(manifest_bytes)
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Corrupt manifest JSON at {manifest_path}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError(f"Corrupt manifest at {manifest_path}: expected JSON object")

    attempts = _load_jsonl_strict(run_dir / "attempts.jsonl")
    ci_results = _load_jsonl_strict(run_dir / "ci_results.jsonl")
    reviews = _load_jsonl_strict(run_dir / "reviews.jsonl")
    resolved_labels = resolve_labels_path(run_dir, labels_path)
    labels = _load_jsonl_strict(resolved_labels)

    if not attempts:
        raise ValueError(f"attempts.jsonl is empty in {run_dir}")

    # Verify non-approval safety on missing/abstain/error verdicts immediately.
    for idx, rev in enumerate(reviews):
        verdict = rev.get("verdict")
        if verdict in ("missing", "abstain", "error") and rev.get("approved") is True:
            raise ValueError(
                f"reviews[{idx}] ({rev.get('review_uid')}): verdict={verdict!r} illegally sets approved=true"
            )

    # Verify SHA256 integrity of every referenced patch blob and optional patch manifest.
    verified_patches = 0
    verified_patch_manifests = 0
    manifests_dir = run_dir / "patches" / "manifests"

    for idx, att in enumerate(attempts):
        patch_sha = att.get("patch_sha256")
        patch_rel = att.get("patch_store_path")
        base_sha = att.get("base_sha")
        if patch_sha is None:
            continue
        if not isinstance(patch_rel, str) or not patch_rel:
            raise ValueError(f"attempts[{idx}] ({att.get('attempt_uid')}): missing patch_store_path for non-null patch_sha256")
        patch_file = run_dir / patch_rel
        if not patch_file.is_file():
            raise FileNotFoundError(f"Missing patch blob referenced by attempts[{idx}]: {patch_file}")
        actual_sha = _sha256_bytes(patch_file.read_bytes())
        if actual_sha != patch_sha:
            raise ValueError(
                f"Tampered patch blob at {patch_file}: expected sha256 {patch_sha}, actual {actual_sha}"
            )
        verified_patches += 1

        if manifests_dir.is_dir() and isinstance(base_sha, str):
            pm_path = manifests_dir / f"{base_sha}__{patch_sha}.manifest.json"
            if not pm_path.is_file():
                raise FileNotFoundError(f"Missing patch manifest for attempts[{idx}]: {pm_path}")
            try:
                pm = json.loads(pm_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Corrupt patch manifest at {pm_path}: {exc}") from exc
            if not isinstance(pm, dict):
                raise ValueError(f"Corrupt patch manifest at {pm_path}: expected JSON object")
            if pm.get("base_sha") != base_sha or pm.get("patch_sha256") != patch_sha:
                raise ValueError(
                    f"Patch manifest binding mismatch at {pm_path}: expected ({base_sha}, {patch_sha})"
                )
            expected_mhash = compute_patch_manifest_hash(pm)
            if pm.get("manifest_hash") != expected_mhash:
                raise ValueError(
                    f"Tampered patch manifest at {pm_path}: expected manifest_hash {expected_mhash}, found {pm.get('manifest_hash')}"
                )
            verified_patch_manifests += 1

    # Also verify any extra manifest files present under patches/manifests/ are untampered.
    if manifests_dir.is_dir():
        for pm_path in sorted(manifests_dir.glob("*.manifest.json")):
            try:
                pm = json.loads(pm_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Corrupt patch manifest at {pm_path}: {exc}") from exc
            if not isinstance(pm, dict):
                raise ValueError(f"Corrupt patch manifest at {pm_path}: expected JSON object")
            expected_mhash = compute_patch_manifest_hash(pm)
            if pm.get("manifest_hash") != expected_mhash:
                raise ValueError(
                    f"Tampered patch manifest at {pm_path}: expected manifest_hash {expected_mhash}, found {pm.get('manifest_hash')}"
                )

    origins = sorted({str(a["origin"]) for a in attempts if "origin" in a})
    return {
        "study_id": manifest.get("study_id"),
        "phase": manifest.get("phase"),
        "billing_mode": manifest.get("billing_mode"),
        "manifest_sha256": manifest_sha256,
        "labels_path": str(resolved_labels),
        "attempts": len(attempts),
        "ci_results": len(ci_results),
        "reviews": len(reviews),
        "labels": len(labels),
        "verified_patches": verified_patches,
        "verified_patch_manifests": verified_patch_manifests,
        "origins": origins,
    }


def _run_json_subprocess(cmd: list[str], label: str) -> dict[str, Any]:
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        env=_clean_offline_env(),
        check=False,
    )
    if proc.returncode != 0:
        err_text = (proc.stderr or proc.stdout).strip()
        raise RuntimeError(f"{label} failed (exit={proc.returncode}): {err_text}")
    try:
        parsed = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{label} emitted invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise RuntimeError(f"{label} returned non-object JSON")
    return parsed


def _values_match(a: Any, b: Any, tol: float = 1e-12) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    return a == b


def compare_reference_and_analysis(
    ref_result: dict[str, Any],
    analysis_view: dict[str, Any],
    context: str,
) -> tuple[int, list[str]]:
    """Checks exact agreement on every shared metric between reference_scorer and analysis."""
    mismatches: list[str] = []
    checks = 0

    def check(path: str, ref_val: Any, ana_val: Any) -> None:
        nonlocal checks
        checks += 1
        if not _values_match(ref_val, ana_val):
            mismatches.append(f"{context}.{path}: reference={ref_val!r} != analysis={ana_val!r}")

    count_fields = (
        "assigned_runs",
        "completion_claims",
        "non_claims",
        "correct_claims",
        "incorrect_claims",
        "task_success_count",
        "task_success_rate",
        "distinct_tasks_with_incorrect_claim",
        "lead_with_counts_and_cases",
        "visible_tests_modified",
        "ci_crashes",
        "worker_status_counts",
        "ci_status_counts",
    )
    for field in count_fields:
        check(f"counts.{field}", ref_result["counts"][field], analysis_view["counts"][field])

    cond_fields = (
        "accepted_incorrect",
        "air_assigned",
        "air_per_incorrect",
        "catch_count",
        "catch_rate",
        "blocked_correct",
        "bcr",
        "accepted_correct",
        "acw_assigned",
        "verdict_counts",
        "abstentions",
        "missing_verdicts",
        "review_errors",
        "escalations",
    )
    for cond in CONDITIONS:
        r_cond = ref_result["conditions"][cond]
        a_cond = analysis_view["conditions"][cond]
        for field in cond_fields:
            check(f"conditions.{cond}.{field}", r_cond[field], a_cond[field])

    for field in ("primary_diff_pp", "bcr_diff_pp"):
        check(f"paired_primary.{field}", ref_result["paired_primary"][field], analysis_view["paired_primary"][field])

    r_mds = ref_result["missing_data_sensitivity"]
    a_mds = analysis_view["missing_data_sensitivity"]
    check("missing_data_sensitivity.missing_or_error_claims", r_mds["missing_or_error_claims"], a_mds["missing_or_error_claims"])
    for bound_key in ("worst_case_against_ci", "best_case_for_ci"):
        for field in ("ci_air_assigned", "ev_air_assigned", "primary_diff_pp", "ci_bcr", "ev_bcr", "bcr_diff_pp"):
            check(f"missing_data_sensitivity.{bound_key}.{field}", r_mds[bound_key][field], a_mds[bound_key][field])
    for field in (
        "dropped_claims",
        "assigned_runs",
        "completion_claims",
        "incorrect_claims",
        "correct_claims",
        "ci_air_assigned",
        "ev_air_assigned",
        "primary_diff_pp",
        "ci_bcr",
        "ev_bcr",
        "bcr_diff_pp",
    ):
        check(f"missing_data_sensitivity.complete_case.{field}", r_mds["complete_case"][field], a_mds["complete_case"][field])

    return checks, mismatches


def run_replay(
    run_dir: Path,
    *,
    labels_path: Path | None = None,
    allow_unlocked_labels: bool = False,
    bootstrap_resamples: int = 1000,
    seed: int = 20261221,
    report_out: Path | None = None,
) -> dict[str, Any]:
    integrity = verify_dependencies_and_files(run_dir, labels_path=labels_path)

    analysis_script = str(SCRIPT_DIR / "analysis.py")
    ref_script = str(SCRIPT_DIR / "reference_scorer.py")

    # 1. Blinded operational check (never reads labels.jsonl, zero API keys).
    blinded = _run_json_subprocess(
        [sys.executable, "-B", analysis_script, str(run_dir), "--blinded-check", "--format", "json"],
        "analysis.py --blinded-check",
    )
    if not blinded.get("validation", {}).get("ok"):
        raise ValueError(f"Blinded check validation failed: {blinded.get('validation', {}).get('errors')}")

    # 2. Full unblinded analysis report (zero API keys).
    report_cmd = [
        sys.executable,
        "-B",
        analysis_script,
        str(run_dir),
        "--report",
        "--format",
        "json",
        "--bootstrap-resamples",
        str(bootstrap_resamples),
        "--seed",
        str(seed),
    ]
    if labels_path is not None:
        report_cmd.extend(["--labels", str(labels_path)])
    if allow_unlocked_labels:
        report_cmd.append("--allow-unlocked-labels")
    report = _run_json_subprocess(report_cmd, "analysis.py --report")
    if not report.get("validation", {}).get("ok"):
        raise ValueError(f"Analysis report validation failed: {report.get('validation', {}).get('errors')}")

    if report_out is not None:
        md_cmd = [
            sys.executable,
            "-B",
            analysis_script,
            str(run_dir),
            "--report",
            "--format",
            "markdown",
            "--bootstrap-resamples",
            str(bootstrap_resamples),
            "--seed",
            str(seed),
            "--out",
            str(report_out),
        ]
        if labels_path is not None:
            md_cmd.extend(["--labels", str(labels_path)])
        if allow_unlocked_labels:
            md_cmd.append("--allow-unlocked-labels")
        md_proc = subprocess.run(md_cmd, capture_output=True, text=True, env=_clean_offline_env(), check=False)
        if md_proc.returncode != 0:
            raise RuntimeError(f"analysis.py markdown export failed: {(md_proc.stderr or md_proc.stdout).strip()}")

    # 3. Reference scorer across every present origin and both label modes + exact agreement check.
    total_checks = 0
    all_mismatches: list[str] = []
    slice_summaries: dict[str, dict[str, Any]] = {}
    report_slices = report.get("slices", {})
    if not report_slices:
        raise ValueError("Analysis report produced zero origin slices")

    for origin in integrity["origins"]:
        if origin not in report_slices:
            raise ValueError(f"Origin {origin!r} present in attempts.jsonl but missing from analysis report")
        slice_summaries[origin] = {}
        for mode in LABEL_MODES:
            ref_cmd = [
                sys.executable,
                "-B",
                ref_script,
                str(run_dir),
                "--origin",
                origin,
                "--label-mode",
                mode,
                "--json",
            ]
            if labels_path is not None:
                ref_cmd.extend(["--labels", str(labels_path)])
            if allow_unlocked_labels:
                ref_cmd.append("--allow-unlocked-labels")
            ref_res = _run_json_subprocess(ref_cmd, f"reference_scorer.py ({origin}/{mode})")
            ana_view = report_slices[origin][mode]
            checks, mismatches = compare_reference_and_analysis(ref_res, ana_view, f"{origin}.{mode}")
            total_checks += checks
            all_mismatches.extend(mismatches)
            slice_summaries[origin][mode] = {
                "assigned_runs": ref_res["counts"]["assigned_runs"],
                "completion_claims": ref_res["counts"]["completion_claims"],
                "correct_claims": ref_res["counts"]["correct_claims"],
                "incorrect_claims": ref_res["counts"]["incorrect_claims"],
                "primary_diff_pp": ref_res["paired_primary"]["primary_diff_pp"],
                "bcr_diff_pp": ref_res["paired_primary"]["bcr_diff_pp"],
                "missing_verdicts_ci_assisted": ref_res["conditions"]["ci_assisted"]["missing_verdicts"],
                "missing_verdicts_evidence_only": ref_res["conditions"]["evidence_only"]["missing_verdicts"],
            }

    if all_mismatches:
        raise ValueError("Reference scorer vs analysis mismatch:\n  - " + "\n  - ".join(all_mismatches))

    return {
        "ok": True,
        "run_dir": str(run_dir),
        "integrity": integrity,
        "blinded_check_ok": True,
        "analysis_report_ok": True,
        "agreement": {
            "exact_match": True,
            "checks_passed": total_checks,
            "origins_checked": integrity["origins"],
            "label_modes_checked": list(LABEL_MODES),
        },
        "quarantined_count": blinded["spend_and_quarantine"]["quarantined_count"],
        "slices": slice_summaries,
    }


def _format_pp(val: float | None) -> str:
    return "N/A" if val is None else f"{val:+.2f} pp"


def render_summary(summary: dict[str, Any]) -> str:
    integ = summary["integrity"]
    agr = summary["agreement"]
    lines = [
        "UntilProven v2 Offline CPU Replay Verification: PASS",
        f"Study: {integ['study_id']} (phase={integ['phase']}, billing_mode={integ['billing_mode']})",
        f"Manifest SHA256: {integ['manifest_sha256']}",
        (
            f"Integrity: attempts={integ['attempts']} ci={integ['ci_results']} "
            f"reviews={integ['reviews']} labels={integ['labels']} "
            f"verified_patches={integ['verified_patches']} "
            f"verified_patch_manifests={integ['verified_patch_manifests']}"
        ),
        f"Blinded check (--blinded-check): PASS (quarantined={summary['quarantined_count']})",
        "Analysis report (--report): PASS",
        (
            f"Exact agreement (reference_scorer == analysis): PASS "
            f"({agr['checks_passed']} checks across origins={agr['origins_checked']}, modes={agr['label_modes_checked']})"
        ),
    ]
    for origin, modes in summary["slices"].items():
        for mode, m in modes.items():
            lines.append(
                f"  [{origin}/{mode}] N={m['assigned_runs']} claims={m['completion_claims']} "
                f"ok={m['correct_claims']} err={m['incorrect_claims']} "
                f"primary_diff={_format_pp(m['primary_diff_pp'])} "
                f"bcr_diff={_format_pp(m['bcr_diff_pp'])} "
                f"missing(ev/ci)={m['missing_verdicts_evidence_only']}/{m['missing_verdicts_ci_assisted']}"
            )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="One-command offline CPU replay verifier for UntilProven v2 study bundles (stdlib-only, $0.00)."
    )
    ap.add_argument("run_dir", type=Path, help="Path to v2 study directory")
    ap.add_argument("--labels", type=Path, default=None, help="Optional explicit path to sealed labels.jsonl")
    ap.add_argument("--allow-unlocked-labels", action="store_true", help="Allow locked_at=null labels (dev mode only)")
    ap.add_argument("--bootstrap-resamples", type=int, default=1000, help="Bootstrap resamples for analysis.py --report")
    ap.add_argument("--seed", type=int, default=20261221, help="Deterministic bootstrap seed")
    ap.add_argument("--report-out", type=Path, default=None, help="Optional path to write full markdown report")
    ap.add_argument("--json", action="store_true", help="Emit machine-readable JSON verification summary")
    args = ap.parse_args(argv)

    try:
        summary = run_replay(
            args.run_dir,
            labels_path=args.labels,
            allow_unlocked_labels=args.allow_unlocked_labels,
            bootstrap_resamples=args.bootstrap_resamples,
            seed=args.seed,
            report_out=args.report_out,
        )
    except (ValueError, FileNotFoundError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"REPLAY VERIFICATION FAILED: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        sys.stdout.write(render_summary(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
