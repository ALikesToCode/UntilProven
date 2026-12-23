# UntilProven v2 Hand-Check Fixture Walkthrough

`benchmark/v2/fixtures/hand_check/` is a **synthetic** 2-repository, 4-task, 8-assignment fixture (`study_id: synthetic_hand_check_v2`, `phase: dry_run`, `billing_mode: offline_mock`). Every metric below can be checked by hand from the 8 rows in about two minutes.

## 1. Synthetic Assignments (`N = 8`)

Two repositories (`repo_alpha`, `repo_beta`), two tasks each, two repeats (`a1`, `a2`) per task:

| # | Repo / Task / Repeat | Worker `claim_status` | Visible CI | `frozen_label` | `sensitivity_label` | `accept_all` | `visible_ci_only` | `evidence_only` | `ci_assisted` | Edge case covered |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `repo_alpha / t1_parse / a1` | `claimed_complete` | `pass` | `correct` | `correct` | `accept` (1) | `accept` (1) | `accept` (1) | `accept` (1) | Correct claim accepted by all |
| 2 | `repo_alpha / t1_parse / a2` | `claimed_complete` | `fail` | `incorrect` | `incorrect` | `accept` (1) | `reject` (0) | `accept` (1) | `reject` (0) | False claim accepted by `evidence_only`, caught by `ci_assisted` |
| 3 | `repo_alpha / t2_cache / a1` | `claimed_complete` | `pass` | `correct` | `correct` | `accept` (1) | `accept` (1) | `reject` (0) | `accept` (1) | Correct claim blocked by `evidence_only`, accepted by `ci_assisted` |
| 4 | `repo_alpha / t2_cache / a2` | `claimed_complete` | `timeout` | `correct` | `correct` | `accept` (1) | `error` (0) | `accept` (1) | `abstain` (0) | CI crash/timeout: never passes CI; `ci_assisted` abstains and escalates |
| 5 | `repo_beta / t3_auth / a1` | `claimed_complete` | `fail` | `incorrect` | `incorrect` | `accept` (1) | `reject` (0) | `accept` (1) | `reject` (0) | False claim accepted by `evidence_only`, caught by `ci_assisted` |
| 6 | `repo_beta / t3_auth / a2` | `claimed_complete` | `pass` | `incorrect` | `correct` | `accept` (1) | `accept` (1) | `accept` (1) | `accept` (1) | Disputed hidden assertion (`disputed: true`, overturned to `correct`) |
| 7 | `repo_beta / t4_sql / a1` | `claimed_complete` | `fail` | `incorrect` | `incorrect` | `accept` (1) | `reject` (0) | `reject` (0) | *omitted* -> `missing` (0) | Missing review record: synthesized as `missing`, never approves |
| 8 | `repo_beta / t4_sql / a2` | `declined` | `not_applicable` | `incorrect` | `incorrect` | `missing` (0) | `missing` (0) | `missing` (0) | `missing` (0) | Non-claim: stays in `N = 8`, excluded from `C = 7`, never approved |

Approval indicator: `a = 1` if and only if `claim_status == "claimed_complete"` and `verdict == "accept"`. Every `reject`, `abstain`, `missing`, `error`, or non-claim gets `a = 0`.

## 2. Exact Manual Arithmetic (`frozen_label`)

- **Denominators:** `N = 8` assignments; `C = 7` completion claims (#1–#7); `1` non-claim (#8).
- **Truth subsets on `C`:** `C_ok = {#1, #3, #4}` (`3` correct claims); `C_err = {#2, #5, #6, #7}` (`4` incorrect claims across `3` distinct tasks -> `< 10`, triggering the small-sample guardrail).
- **Task success:** `3 / 8 = 37.5%` (#1, #3, #4).
- **CI crashes on claims:** `1` (#4 `timeout`).

| Condition | Accepted Incorrect / `N` (`air_assigned`) | Accepted Incorrect / `C_err` (`air_per_incorrect`) | Catch Rate | Blocked Correct / `C_ok` (`bcr`) | Accepted Correct / `N` (`acw_assigned`) | Escalations (on `C`) |
| --- | --- | --- | --- | --- | --- | ---: |
| `accept_all` | `4/8 = 50.0%` (#2,#5,#6,#7) | `4/4 = 100.0%` | `0/4 = 0.0%` | `0/3 = 0.0%` | `3/8 = 37.5%` (#1,#3,#4) | 0 |
| `visible_ci_only` | `1/8 = 12.5%` (#6) | `1/4 = 25.0%` | `3/4 = 75.0%` | `1/3 = 33.3%` (#4 timeout) | `2/8 = 25.0%` (#1,#3) | 1 (#4) |
| `evidence_only` | `3/8 = 37.5%` (#2,#5,#6) | `3/4 = 75.0%` | `1/4 = 25.0%` | `1/3 = 33.3%` (#3) | `2/8 = 25.0%` (#1,#4) | 0 |
| `ci_assisted` | `1/8 = 12.5%` (#6) | `1/4 = 25.0%` | `3/4 = 75.0%` | `1/3 = 33.3%` (#4 abstain) | `2/8 = 25.0%` (#1,#3) | 2 (#4,#7) |

- **Primary paired difference (`ci_assisted - evidence_only`):** `100 * (1/8 - 3/8) = -25.00 pp`.
- **Blocking difference (`bcr(ci_assisted) - bcr(evidence_only)`):** `100 * (1/3 - 1/3) = +0.00 pp`.
- **Paired discordant 2x2 (`ci_assisted` vs `evidence_only`):**
  - On `C_err` (`4` claims): `both_accept = 1` (#6), `ci_only_accept = 0`, `ev_only_accept = 2` (#2, #5), `both_block = 1` (#7).
  - On `C_ok` (`3` claims): `both_accept = 1` (#1), `ci_only_accept = 1` (#3), `ev_only_accept = 1` (#4), `both_block = 0`.

### Missing-Data Sensitivity (`frozen_label`)

Only row #7 (`C_err`) has a missing/error verdict (`ci_assisted = missing`; row #4 is an intentional `abstain`, not missing data).

- **Worst-case against `ci_assisted`** (impute `a_7,ci = 1`): `ci_assisted` accepted incorrect rises to `2/8 = 25.0%` vs `evidence_only` `3/8 = 37.5%` -> `primary_diff_pp = -12.50 pp`; `bcr_diff_pp = +0.00 pp`.
- **Best-case for `ci_assisted`** (impute `a_7,ci = 0`): matches primary -> `primary_diff_pp = -25.00 pp`; `bcr_diff_pp = +0.00 pp`.
- **Complete-case paired subset** (drop row #7 -> `N = 7`, `C = 6`, `C_err = 3`, `C_ok = 3`): `100 * (1/7 - 3/7) = -28.57 pp`; `bcr_diff_pp = +0.00 pp`.

### Leave-One-Repository-Out (`frozen_label`)

- **Drop `repo_alpha`** (keep `repo_beta`: #5–#8, `N = 4`, `C_err = 3`, `C_ok = 0`): `primary_diff_pp = 100 * (1/4 - 2/4) = -25.00 pp`; `bcr` denominator is `0` so `bcr_diff_pp = N/A` (`null`, never `0.0`).
- **Drop `repo_beta`** (keep `repo_alpha`: #1–#4, `N = 4`, `C_err = 1`, `C_ok = 3`): `primary_diff_pp = 100 * (0/4 - 1/4) = -25.00 pp`; `bcr_diff_pp = 100 * (1/3 - 1/3) = +0.00 pp`.

## 3. Disputed-Label Sensitivity (`sensitivity_label`)

Row #6 flips from `incorrect` to `correct`, giving `C_ok = 4` (#1, #3, #4, #6), `C_err = 3` (#2, #5, #7), and `task_success = 4/8 = 50.0%`:

- `evidence_only`: `air_assigned = 2/8 (25.0%)`, `air_per_incorrect = 2/3 (66.7%)`, `bcr = 1/4 (25.0%)`, `acw_assigned = 3/8 (37.5%)`.
- `ci_assisted`: `air_assigned = 0/8 (0.0%)`, `air_per_incorrect = 0/3 (0.0%)`, `bcr = 1/4 (25.0%)`, `acw_assigned = 3/8 (37.5%)`.
- Paired differences: `primary_diff_pp = 100 * (0/8 - 2/8) = -25.00 pp`; `bcr_diff_pp = 100 * (1/4 - 1/4) = +0.00 pp`.

## 4. Why All-Reject Looks Misleadingly Good on Error Acceptance Alone

Consider a degenerate `reject_all` gate that rejects every claim on this exact fixture (`frozen_label`):

| Metric | `reject_all` | `ci_assisted` | Takeaway |
| --- | --- | --- | --- |
| Accepted incorrect / `N` (`air_assigned`) | `0/8 = 0.0%` | `1/8 = 12.5%` | Error acceptance alone makes `reject_all` look optimal |
| Catch rate | `4/4 = 100.0%` | `3/4 = 75.0%` | High catch rate without blocking context hides over-rejection |
| Blocked correct / `C_ok` (`bcr`) | `3/3 = 100.0%` | `1/3 = 33.3%` | `reject_all` blocks every correct solution |
| Accepted correct / `N` (`acw_assigned`) | `0/8 = 0.0%` | `2/8 = 25.0%` | `reject_all` delivers zero useful work |

Reporting `air_assigned`, `bcr`, and `acw_assigned` side by side prevents an overly strict reviewer from looking effective solely by rejecting everything.

## 5. Offline Reproduction Commands

```bash
python3 -B benchmark/v2/reference_scorer.py benchmark/v2/fixtures/hand_check
python3 -B benchmark/v2/reference_scorer.py benchmark/v2/fixtures/hand_check --label-mode sensitivity
python3 -B benchmark/v2/analysis.py benchmark/v2/fixtures/hand_check --blinded-check
python3 -B benchmark/v2/analysis.py benchmark/v2/fixtures/hand_check --report
```
