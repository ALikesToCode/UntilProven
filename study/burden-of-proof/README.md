# What does a rejection have to prove?

A reviewer that has to be convinced refuses correct work. This study keeps the reviewer and the
submissions fixed and changes only what a rejection has to prove: nothing, or an input on which the
work gives a wrong result, confirmed by a solution written without seeing the work.

[REPORT.md](REPORT.md) has the result. When a rejection needs a confirmed input, the reviewer refuses less correct
work and catches less wrong work. Both tests of the plan hold, but only just, and asking plainly whether the work is
right does about as well. The plan is in [PROTOCOL.md](PROTOCOL.md), fixed before the held-out sets were reviewed.

| Path | What it holds |
| --- | --- |
| [prompts.py](prompts.py) | Every prompt of the study |
| [review.py](review.py) | The arms, and the steps from a named case to a rejection |
| [workers.py](workers.py) | How the submissions on public tasks were written |
| [submissions.py](submissions.py), [evalplus_tasks.py](evalplus_tasks.py), [lcb.py](lcb.py) | The three sources of submissions and their labels |
| [sandbox.py](sandbox.py), `inside/` | Runs untrusted code without network or files |
| [referee.py](referee.py), [adjudicate.py](adjudicate.py) | Who was right about a disputed case. Only the analysis uses it |
| [analyze.py](analyze.py), [stats.py](stats.py) | The numbers and their intervals |
| [config.json](config.json), [freeze.py](freeze.py), `freeze.json` | The sets, the models, and the digests of all of the above |
| `results/` | One record per submission with every decision, and the tables. `first-freeze.jsonl` holds what the code as first frozen decided |
| [recount.py](recount.py) | A second count, written from the protocol without a look at `analyze.py`. A test compares the two |
| [readings.py](readings.py) | The main comparison under other readings of the plan, and without the correction made after the results |
| [breakdown.py](breakdown.py), [charts.py](charts.py), [audit.py](audit.py), [own_reviewer.py](own_reviewer.py) | Where misses and false alarms come from, the charts, a page for people to judge cases, a test for your own reviewer |
| [report.py](report.py), `REPORT.md.in` | The text of the report, and the script that fills in every number and table |

The scripts in the last four rows were written after the freeze. They read the records and change no result.

## Replay the numbers

For the two main tables, [build a standalone ZIP](replay/README.md). It carries only the decisions, labels,
numeric identifiers, token counts and call times. It also compares both reviewers on the same submissions and
shows what changes if one benchmark is left out.

Python 3.10 or newer, standard library only. No model, key or sandbox is needed:

```
python3 freeze.py --check           # the files that decide a result are the frozen ones
python3 analyze.py                  # reads results/records-*.jsonl, writes results/results.json and results.md
python3 charts.py && python3 report.py
python3 -m unittest test_study      # the parsers, the comparison of results, the statistics
```

## Test your own reviewer

The same submissions work for any reviewer, a model or a person:

```
python3 own_reviewer.py items >items.jsonl            # task, code and report of every submission, no labels
python3 own_reviewer.py score your-decisions.jsonl    # {"run": "...", "reject": true} per line
```

The second command prints what your reviewer catches and what it wrongly refuses, next to the two gates of
the study on the same submissions, with intervals. LiveCodeBench statements are not in this folder, so
those items carry the question id instead of the text.

## Run it again

This needs Linux with `bubblewrap`, a Python environment with `evalplus` 0.3.1, the `claude` command
line for the main reviewer, and an OpenAI-compatible endpoint for the other models.

```
export STUDY_DATA=/path/to/a/folder STUDY_PYTHON=/path/to/venv/bin/python
export STUDY_BASE_URL=https://... STUDY_API_KEY=...

python3 evalplus_tasks.py build     # from the release files, see the top of the file
python3 lcb.py build
python3 workers.py '{"set": "lcb", "split": "held_out", "models": ["..."], "out": "out/lcb_runs.jsonl"}'
python3 lcb.py label out/lcb_runs.jsonl out/lcb_labels.jsonl
python3 study.py review lcb         # any set of config.json
python3 study.py adjudicate evalplus
python3 export.py untilproven evalplus lcb
```

Every step resumes where it stopped. LiveCodeBench statements and tests are not in this folder. Its
records carry the problem ids, the submissions, the named cases and the outcomes.
