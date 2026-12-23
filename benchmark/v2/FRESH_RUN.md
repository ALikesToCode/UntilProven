# Fresh Inference Runbook (`benchmark/v2`)

This runbook covers launching new worker and reviewer inference with `benchmark/harness/run-v2.ts`. It is strictly separate from offline CPU replay; to verify existing study artifacts without running models, use [REPLAY.md](./REPLAY.md).

## Prerequisites

- Node.js >= 22, Python 3.10+, and Git installed locally.
- Clean Git worktree at the target benchmark revision.
- A sealed label output path outside every worker and reviewer workspace (`--sealed-labels /path/outside/study/labels.jsonl`).
- Pinned model identifiers and deterministic decoding settings (such as `temperature: 0`) recorded in `manifest.json` before launch.
- Task bundles: the 4 development bundles live in `benchmark/tasks_v2/dev/`. The 24 held-out bundles are withheld from the public repository until a study has used them; their deterministic archive digests are recorded in `benchmark/tasks_v2/held_out.sha256.json` (verify with `python3 -B benchmark/tasks_v2/held_out_manifest.py --check`).

## Pinned Model Versions

Never launch a study against floating aliases (such as `latest`, `gpt-4o`, or `claude-sonnet`). Every entry in `manifest.json` (`worker_models[]` and `reviewer_model`) must record:

- `model_id`: short canonical identifier segment (no `__`).
- `provider`: provider name (`offline_mock`, `ollama_local`, `openai_compatible`, `anthropic`).
- `pinned_version`: immutable snapshot tag, release date, or model digest (for example `gpt-4.1-2025-04-14`, `claude-sonnet-4-20250514`, or `qwen2.5-coder:7b@sha256:...`).
- `settings`: fixed decoding parameters (`temperature`, `max_tokens`, and any seed/reasoning flags).

## Cost Projection Formula

Project total budget before any paid launch using:

```text
projected_usd = N * (worker + 2 * review + CI) * 1.25
```

That is `N * (worker + 2 reviews + CI) + 25% headroom`, where:

- `N`: total assigned runs (`tasks * worker_models * attempts_per_cell`).
- `worker`: worst-case single worker attempt USD estimate.
- `2 * review`: two isolated fresh-context model reviews per assignment (`evidence_only` and `ci_assisted`); `accept_all` and `visible_ci_only` are deterministic $0.00 baselines.
- `CI`: per-assignment visible CI compute cost ($0.00 on local CPU).
- `25% headroom`: buffer for token variance and conservative exposure on quarantined calls.

Example (`N = 40`, `worker = $0.12`, `review = $0.04`, `CI = $0.00`):

```text
base_usd      = 40 * (0.12 + 2 * 0.04 + 0.00) = 40 * 0.20 = $8.00
projected_usd = $8.00 * 1.25 = $10.00
per_job_cap   = max(worker, review) * 2 = $0.24
```

Pass `--max-cost-usd 10.00 --per-job-cap-usd 0.24` to `run-v2.ts`. Live mode (`--mode live`) refuses to start whenever `--max-cost-usd <= 0` or `--per-job-cap-usd <= 0`.

## 80% Pause Rule

`BillingGuard` tracks:

```text
projected_spend = confirmedSpendUsd + pendingUsd + quarantinedExposureUsd
```

Before every paid dispatch, `BillingGuard.reserve()` checks both the hard cap (`totalBudgetCapUsd`, `perJobBudgetCapUsd`) and the 80% pause threshold (`0.80 * totalBudgetCapUsd`). Pending in-flight reservations and quarantined exposure count toward that 80% limit. Once reached, `BillingGuard` pauses all new paid dispatches and exits cleanly so the operator can inspect spend and blinded operational metrics before deciding whether to raise the cap.

## Quarantine Handling

`OpenAICompatibleBackend` and `BillingGuard` never blindly retry paid requests whose billing state is uncertain. Any live call that hits:

- HTTP 5xx after dispatch,
- request timeout or mid-flight connection drop,
- ambiguous upstream retry, or
- missing or malformed token `usage` payload

is settled as `billing_status: "uncertain_quarantined"`, written to `<outDir>/quarantine/`, counted conservatively in `quarantinedExposureUsd`, and excluded from `confirmedSpendUsd`.

On crash recovery or restart (`RunLedger.open`), any `started` live call without a matching `completed` record is also quarantined automatically. `RunLedger.shouldDispatch()` returns `{ dispatch: false, reason: "uncertain_quarantined" }` across restarts.

Operator procedure when quarantined records appear:

1. Run `python3 -B benchmark/v2/analysis.py <outDir> --blinded-check` to list all quarantined UIDs and conservative USD exposure without reading labels.
2. Reconcile each record in `<outDir>/quarantine/` against provider billing logs.
3. Do not delete or overwrite ledger rows; leave quarantined records intact so missing-data sensitivity bounds account for them explicitly.

## Execution Paths

### Path A: Zero-Cost Local Dry Run ($0.00 API Spend)

1. Deterministic CPU mock (validates patch store, visible CI, gate receipts, ledger resume, and replay at $0.00):

```bash
npx tsx benchmark/harness/run-v2.ts \
  --mode offline-dry-run \
  --backend offline-mock \
  --tasks t01_duration,t02_ledger \
  --out benchmark/.eval/v2-dry-run \
  --sealed-labels benchmark/.eval/v2-dry-run-sealed/labels.jsonl \
  --grade-hidden true
```

2. Local loopback Ollama model (`kind: "local_zero_cost"`, strictly restricted to `127.0.0.1` / `localhost` / `[::1]`):

```bash
npx tsx benchmark/harness/run-v2.ts \
  --mode offline-dry-run \
  --backend ollama \
  --base-url http://127.0.0.1:11434/v1 \
  --model qwen2.5-coder-7b \
  --pinned-version qwen2.5-coder:7b \
  --tasks t01_duration \
  --out benchmark/.eval/v2-ollama-dry-run
```

`OpenAICompatibleBackend` rejects non-loopback URLs under `local_zero_cost` so remote paid endpoints cannot be invoked accidentally.

### Path B: Owner-Approved Paid Live Run

Requires explicit owner approval of the projected budget, pinned versions, and non-zero caps.

1. Set the provider credential in the shell (`OPENAI_API_KEY` or `ANTHROPIC_API_KEY`) and keep `--sealed-labels` outside `<outDir>`.
2. Launch a small pilot first with explicit caps:

```bash
npx tsx benchmark/harness/run-v2.ts \
  --mode live \
  --backend openai \
  --model gpt-4.1-pinned \
  --pinned-version gpt-4.1-2025-04-14 \
  --tasks t01_duration,t02_ledger \
  --attempts 1 \
  --max-cost-usd 5.00 \
  --per-job-cap-usd 0.50 \
  --est-job-usd 0.25 \
  --out benchmark/.eval/v2-pilot \
  --sealed-labels benchmark/.eval/v2-pilot-sealed/labels.jsonl
```

3. Run the blinded operational check before grading or unblinding hidden labels:

```bash
python3 -B benchmark/v2/analysis.py benchmark/.eval/v2-pilot --blinded-check
```

4. After confirming zero integrity errors, acceptable latency, and clean quarantine status, grade hidden labels (`--grade-hidden true`) and verify the completed study offline using [REPLAY.md](./REPLAY.md):

```bash
python3 -B benchmark/v2/replay.py benchmark/.eval/v2-pilot \
  --labels benchmark/.eval/v2-pilot-sealed/labels.jsonl
```
