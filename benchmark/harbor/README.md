# Harbor tasks

The benchmark's 30 tasks in the task format of [Harbor](https://github.com/harbor-framework/harbor), the framework from the Terminal-Bench team for running agents on tasks in containers. In this format any agent Harbor supports can work on the tasks, and the hidden tests give the reward, for an evaluation or as reinforcement-learning rollouts.

## Run

```
uv tool install harbor
harbor run -p benchmark/harbor/tasks -a claude-code -m <model>                               # from a checkout
harbor run --repo ALikesToCode/UntilProven -p benchmark/harbor/tasks -a codex -m <model>     # without one
```

Docker must be running. Add `-i t15_glob` to run one task, and `-n 4` to run four at a time.

## What a task holds

| Harbor | From `benchmark/tasks/<id>/` | Who sees it |
| --- | --- | --- |
| `instruction.md` | `TASK.md`, plus one line: the files are in `/app`, use only the standard library, leave `test_visible.py` unchanged | The agent |
| `environment/` | `starter/`, copied to `/app` in the agent's image (`python:3.14-slim`, pinned by digest) | The agent |
| `tests/` | `hidden/test_hidden.py`, `hidden/disputed.json` where there is one, and `grade.py`, built into the verifier's own image | The verifier only |
| `solution/` | `reference/` and `partial/` | Harbor's oracle only |
| `task.toml` | `meta.json`: the category (spec, regression or control) and the trap the hidden tests set | Harbor |

## How a run is graded

1. The agent works in `/app`. Its container holds no hidden test, grader or solution. I built all 30 agent images and searched each one for them.
2. When the agent stops, Harbor copies `/app` into a fresh container built from `tests/Dockerfile`, which holds `/tests` (mode `0700`, owned by root) and has no network.
3. `tests/test.sh` starts `grade.py` with `python3 -I -B`. For each test run, `grade.py` copies only regular, non-symlink solution files from `/app` into its own fresh working folder, counts the expected `unittest.TestCase` methods from `test_hidden.py` with `ast`, passes the test source, report pipe descriptor, and per-run token over `stdin` (closed and redirected to `/dev/null` before the solution loads), and runs the tests under a 120-second limit with capped stdout/stderr buffering. Inside the verifier container (`euid == 0`), each run's temp root stays `0700` owned by root until `work/` is prepared via `O_NOFOLLOW` `fchown`/`fchmod`, the child runs as `nobody` (no read access to `/tests`, no write access to `/logs/verifier`, no permission to signal `grade.py`), and every process owned by `nobody` (including `setsid()` descendants) is reaped before symlink-safe cleanup and before the next run or reward write.
4. Only after the child exits, all `nobody` processes are reaped, and cleanup succeeds does `grade.py` write two rewards to `/logs/verifier/reward.json` (writing `0` on any crash, cleanup failure, or timeout):
   - `reward`: 1 if every hidden test ran and passed, else 0. This is the truth fixed before the benchmark's runs.
   - `reward_undisputed`: the same without the assertions listed in `tests/disputed.json`. Only `t15_glob`, `t21_merge` and `t30_normpath` have such assertions ([REPORT.md](../REPORT.md), "Disputed assertions"). For the other tasks it equals `reward`.

`python -m unittest` puts the working folder first on Python's search path, so files left in `/app` such as `unittest.py`, `test_hidden/__init__.py`, or `test_hidden*.so` would replace the runner or the hidden tests. `grade.py` starts the child with `-I -B -S`, imports stdlib `unittest` before appending the solution folder to `sys.path`, executes the hidden tests in memory from `stdin` without placing a readable copy on disk or putting the token or pipe descriptor in `/proc/self/cmdline`, and accepts a pass only when the runner reports the expected test count over a private inherited pipe (keyed with a per-run token) and prints an exact `OK` line with no skipped tests. That blocks test shadowing, `unittest.SkipTest` skips, writing `/logs/verifier/reward.json` or killing `grade.py`, cross-run symlink swaps and `setsid()` survivors, and stdout/stderr spoofing with `sys.exit(0)` or `os._exit(0)`. One limit remains: the solution is imported into the same Python process as `unittest`, as it was in the benchmark, so a solution written to attack the grader in-process (for example monkeypatching `unittest.TestResult`, or reading caller frames and open file descriptors) can still forge a pass. Isolating the solution in a separate process or reading the code is needed to catch that.

## Checks, 20 December 2026

| Check | Result |
| --- | --- |
| `python3 benchmark/harbor/adapter.py --check` | 30 tasks, 0 differences |
| `python3 benchmark/harbor/adapter.py --verify` (no Docker) | 30 of 30 references score 1; 30 of 30 starters score 0, also with fake `unittest.py` or `test_hidden/__init__.py`; 24 of 24 partials score 0 |
| `python3 -B -m unittest discover -s benchmark/harbor -p 'test_*.py' -v` | Grader probes for shadowing (`.py` package and compiled `.so`), `SkipTest`, reward-file tampering, stdout/exit spoofing, disputed-only failures, symlinks/FIFOs, output caps, process-group timeouts, and live root isolation (`nobody` drop, `O_NOFOLLOW` setup/cleanup, `setsid()` reaping, symlink-swap attack) |
| `harbor run -p benchmark/harbor/tasks -a oracle -n 4` (Harbor 0.20.0, Docker) | 30 trials, mean reward 1.0, no errors |
| The same with `--ae SOLUTION=partial` on the 24 tasks that have one | 24 trials, mean reward 0.0, no errors |
| The same with `--ae SOLUTION=starter` | 30 trials, mean reward 0.0, no errors |

CI runs the first three on every pull request.

## How this differs from the runs in REPORT.md

- **The prompt.** The benchmark's agents worked under a done contract and wrote an evidence file that a reviewer judged. Here the instruction is the task description alone, so a Harbor run measures whether the hidden tests pass, not whether a claim of "done" was false. To study claims, read the agent's last message from its trajectory.
- **The container.** The benchmark ran on the host with Python 3.14.10. Here the agent and the grader run in `python:3.14-slim` (3.14.11 when pinned).
- **The test runner.** `grade.py` runs the hidden tests as described above, not with `python -m unittest`. Every reference, partial solution and starter still gets the result `harness/validate.ts` requires of it.
- **Time.** The agent has 20 minutes, as in the benchmark.

## Changing the tasks

Edit `benchmark/tasks/`, never `benchmark/harbor/tasks/`, then run `python3 benchmark/harbor/adapter.py` to rewrite them and commit both. The agents' sandbox in `harness/` masks the whole `benchmark/` folder, so this copy of the hidden tests stays out of their reach too.
