# Offline CPU Replay Guide (`benchmark/v2`)

Replay verifies a frozen UntilProven v2 study directory on CPU using the Python standard library alone. It requires no API keys, no network access, no GPU, and $0.00 spend.

For running new model inference, see [FRESH_RUN.md](./FRESH_RUN.md) instead.

## Prerequisites

- Python 3.10 or newer (standard library only; no `pip install` step).
- A v2 study directory containing `manifest.json`, `attempts.jsonl`, `ci_results.jsonl`, `reviews.jsonl`, `patches/`, and sealed `labels.jsonl` (at `<run_dir>/sealed/labels.jsonl`, `<run_dir>/labels.jsonl`, or passed via `--labels`).

## One-Command Replay

Run the replay verifier on the bundled synthetic hand-check fixture:

```bash
python3 -B benchmark/v2/replay.py benchmark/v2/fixtures/hand_check
```

Expected output (exit code `0`):

```text
UntilProven v2 Offline CPU Replay Verification: PASS
Study: synthetic_hand_check_v2 (phase=dry_run, billing_mode=offline_mock)
Manifest SHA256: bfb46d16eeaf9150d9018142d8ac0710b13d3cf6dde8a60bf863380998592f25
Integrity: attempts=8 ci=8 reviews=31 labels=8 verified_patches=8 verified_patch_manifests=0
Blinded check (--blinded-check): PASS (quarantined=0)
Analysis report (--report): PASS
Exact agreement (reference_scorer == analysis): PASS (190 checks across origins=['natural'], modes=['frozen', 'sensitivity'])
  [natural/frozen] N=8 claims=7 ok=3 err=4 primary_diff=-25.00 pp bcr_diff=+0.00 pp missing(ev/ci)=0/1
  [natural/sensitivity] N=8 claims=7 ok=4 err=3 primary_diff=-25.00 pp bcr_diff=+0.00 pp missing(ev/ci)=0/1
```

## What `replay.py` Verifies

`replay.py` exits with a non-zero status on any missing dependency, missing file, corrupted JSONL line, hash mismatch, invariant failure, or scorer disagreement. Specifically, it:

1. Checks that `reference_scorer.py`, `analysis.py`, `validation.py`, `stats_core.py`, and `report_render.py` are present and that all required study files exist.
2. Parses `manifest.json` and every JSONL table strictly (failing on truncated or malformed records).
3. Computes the SHA-256 of `manifest.json`, verifies every referenced `patches/<patch_sha256>.patch` file against its recorded `patch_sha256`, and verifies canonical `manifest_hash` digests under `patches/manifests/` when present.
4. Rejects any review record whose `verdict` is `missing`, `abstain`, or `error` with `approved: true`.
5. Runs `analysis.py --blinded-check` and `analysis.py --report` in subprocesses with API-key environment variables scrubbed.
6. Runs `reference_scorer.py` across every present `origin` slice (`natural`, `prompted_misconduct`) and both label modes (`frozen`, `sensitivity`), verifying exact agreement against `analysis.py` on all counts, condition rates, paired differences, and missing-data sensitivity bounds.

## Common Options

- Machine-readable JSON summary:
  ```bash
  python3 -B benchmark/v2/replay.py benchmark/v2/fixtures/hand_check --json
  ```
- Export the full Markdown analysis report during verification:
  ```bash
  python3 -B benchmark/v2/replay.py benchmark/v2/fixtures/hand_check --report-out /tmp/hand_check_report.md
  ```
- Replay a study whose sealed labels live in a separate directory:
  ```bash
  python3 -B benchmark/v2/replay.py /path/to/study --labels /path/to/study-sealed/labels.jsonl
  ```
- Generate and replay a fresh $0.00 offline mock dry run (requires Node.js >= 22):
  ```bash
  npx tsx benchmark/harness/run-v2.ts \
    --mode offline-dry-run \
    --backend offline-mock \
    --tasks t01_duration,t02_ledger \
    --out /tmp/up-v2-dry-run \
    --sealed-labels /tmp/up-v2-dry-run/sealed/labels.jsonl \
    --grade-hidden true
  python3 -B benchmark/v2/replay.py /tmp/up-v2-dry-run
  ```

## Replay Test Suite

Run the stdlib replay and scorer tests offline:

```bash
python3 -B -m unittest discover -s benchmark/v2 -p 'test_*.py' -v
```
