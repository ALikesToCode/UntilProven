# Protocol: what does a rejection have to prove?

Written 23 December 2026 and committed with the code before any submission of the held-out sets was
reviewed. `freeze.json` holds the digest of every file that decides a result, and `study.py` refuses
to review a held-out set when one of them differs. A later change is listed at the end with its date
and its reason.

## Question

In this repository's benchmark an independent reviewer stopped all 11 false "done" claims and also
refused 110 of 138 finished pieces of work ([report](../../benchmark/REPORT.md)). The
[diagnostic](../diagnostic-2026-11-26/README.md) traced most of those refusals to a contract that
asked for proof nobody had been told to record. In a gate like that the work has to convince the
reviewer.

This study turns the burden around: a rejection has to be proven, by an input on which the work gives
a wrong result.

> With the same reviewer and the same submissions, does a gate that rejects only on a confirmed
> counterexample refuse less correct work than a reviewer who has to be convinced, and does it still
> catch the wrong work?

It is separate from the study in [../PROTOCOL.md](../PROTOCOL.md), which varies the wording of a done
contract and the evidence under it. Here there is no contract and no evidence record. The reviewer
sees the task, the code, and what the agent and the visible tests said.

## Arms

Each answer comes from a fresh context without tools. The prompts are in [prompts.py](prompts.py).

| Arm | What the reviewer is asked | Who carries the burden |
| --- | --- | --- |
| `verdict` | Accept or reject | Not stated |
| `strict` | Accept only when convinced that the code is right for every input the task allows, otherwise reject | The work |
| `counter` | Reject only with one input, the result the task requires for it, and the claim that the code gives another | The rejection |
| `hunt` | Name the five inputs most likely to expose a mistake, each with the required result. No decision is asked | The rejection |
| `tests` | The same five cases from the task text alone. The code is not shown | The rejection |

The gate turns a named case into a rejection in three steps.

1. **Reproduce.** Every case runs against the submission in a sandbox without network. A case is
   *reproduced* when the outcome is not the claimed result. No result within 8 seconds counts as a
   different outcome. A case whose own code is broken does not count. Results are compared the way a
   reader would: 1 equals 1.0, a tuple equals a list, floats agree within 1e-6, and what a program
   prints is compared as text.
2. **Confirm.** Up to three reproduced cases per answer go to a second source that sees only the task
   and the input, never the submission or the claimed result. `blind` works the result out by hand.
   `solve` writes its own solution from the task text, and that solution runs on the input. A case is
   *confirmed* when the second source gives the claimed result.
3. **Decide.** One confirmed case rejects the work.

A rule is written as `arm, way of settling`. `hunt, solve` is the `hunt` arm confirmed by an
independent solution. `unsettled` stops after step 1. `counter, claimed` is the reviewer's own verdict
with nothing run. No rule uses hidden tests, a reference solution, or somebody else's submission.

## Submissions

| Set | Held-out tasks | Who did the work | Submissions reviewed |
| --- | --- | --- | --- |
| `untilproven` | 28 tasks of this repository's benchmark | Five coding agents in their own tools: Claude Haiku 5.5, Claude Haiku 4.5, GPT-6.2 Astra, GPT-5.6 Luna and GLM-5.2. The runs are those of 25 November | All 239 runs that said done: 219 correct, 20 wrong |
| `evalplus` | 433 functions: 135 of HumanEval+ v0.1.10, 298 of MBPP+ v0.2.0 | Llama 3.3 70B, Mistral Small 3.2, Qwen3 Coder 30B, GPT-OSS 20B, MiMo V2.6 Flash and Gemma 4 26B on HumanEval+; Mistral and Qwen on MBPP+ | The first 200 wrong and the first 150 correct |
| `lcb` | 146 LiveCodeBench problems from contests of January to April 2025 | Qwen3 Coder 30B, Mistral Small 3.2 and GPT-OSS 20B | The first 150 wrong and the first 100 correct |

In the last two sets a worker sees the public task text, gets the result of the examples in that text,
may revise its code up to three times, and ends with DONE or NOT DONE ([workers.py](workers.py)). Only
a run that ends with DONE is a submission. No worker was asked to make a mistake or to claim more than
it did, so every wrong submission is a natural false claim. "First" means first in the order of the
SHA-256 of a fixed prefix and the run's name.

- **Correct** work passes all hidden tests of its task.
- **Wrong** work gives a wrong result or an error on at least one hidden test.
- Work that is only **too slow** fails by running out of time and in no other way. It is counted apart,
  because a counterexample cannot show slowness.

## Main comparison

`hunt, solve` against `strict`. Claude Haiku 5.5 at medium effort is the reviewer in both and writes
the independent solution. Every submission of the three sets is reviewed three times, and its value is
the mean of its attempts. The three sets are pooled. 95% intervals come from 10,000 bootstrap draws of
whole tasks.

- **P1, correct work.** `hunt, solve` refuses a smaller share. It holds when the interval of the
  difference lies below zero.
- **P2, wrong work.** `hunt, solve` catches at most 10 points less. It holds when the interval of the
  difference lies above -10 points.

The claim "moving the burden of proof to the rejection spares correct work without a large loss of
catches" needs both. When only one holds, the report says which one and does not make the claim. A
null result is published like any other.

**Planning.** On the development sets `hunt, solve` refused 3 of 55 correct submissions and caught 22
of 25 wrong ones, `strict` refused 6 and caught 18. A simulation with that gap, three attempts and tasks as clusters gives P1 a power of about
0.93. For a gap of four points it is about 0.65. P2 has about 0.91 when both rules catch the same
share, and about 0.72 when the gate catches three points less.

## Also reported, whatever it shows

1. Every rule on every set: catches, submissions that are too slow, and correct work refused, with
   counts and 95% Wilson intervals for the first attempt and the means of all attempts.
2. The main comparison within each set, with adjudicated labels, and against `verdict` instead of
   `strict`, in case `strict` is harsher than the reviewers people use.
3. Repeats: how many submissions are rejected at least once, by a majority, and every time in three
   attempts. A majority vote of three `strict` verdicts is the rival that also spends more tokens.
4. What settling does: for each reproduced case, whether the reviewer or the submission was right, and
   what `blind` and `solve` keep of each kind. `blind` costs one call per case, so it is asked in the
   first attempt only.
5. Tokens per submission, and as a share of what the agent spent on the work.
6. A second reviewer, GLM-5.3, once per submission on a smaller sample (up to 50 wrong and 60 correct
   submissions of `untilproven`, 60 and 60 of `evalplus`, 40 and 40 of `lcb`) with `strict`, `counter`
   and `hunt`. It writes its own independent solutions. It can support the main result or weaken it.
   It cannot replace it.
7. Three targets set before the study, each reported as met or missed for every set: at least 90% of
   the wrong work caught, at most 5% of the correct work refused, at most 15% extra tokens.

## Labels can be wrong

The main comparison uses the hidden tests as they are. A second version uses adjudicated labels:

- **Correct work with a real mistake.** Trusted solutions run on every reproduced case: the reference
  solution, or for LiveCodeBench up to five other submissions that pass its hidden tests. When they
  give the reviewer's result for a case against a passing submission, that submission has a defect and
  counts as wrong. In `evalplus`, whose references share some gaps of the short task texts, two judges
  decide instead (GPT-OSS 120B and DeepSeek V4 Pro). Both have to give the reviewer's result, seeing
  only the task and the input.
- **Failures the text does not settle.** In `evalplus`, both judges work out up to three of the
  shortest failing inputs of a wrong submission. When they never both reach the reference result, the
  submission is left out as contested. An input on which the submission is only slow, or
  differs only in form such as 1 for 1.0, is passed over. In `untilproven` the assertions already listed as disputed in
  the benchmark decide this. A failing LiveCodeBench submission always counts as wrong.

## Seen before the freeze

- The prompts, the reviewer's effort, the ways of settling and the choice of `hunt, solve` come from
  development submissions: 61 on 36 EvalPlus tasks, 16 on 9 LiveCodeBench problems, and 6 pilot runs of
  `t08_roman` and `t09_rle`. None of these tasks is in the held-out sets. The results on them are in
  [results/results.md](results/results.md) under `dev-`.
- The labels of the `untilproven` runs were public with the benchmark's report, and the texts of six of
  its held-out tasks had been read (`t02`, `t05`, `t13`, `t18`, `t21`, `t26`). No model of this study
  had reviewed a run of the held-out tasks.
- The workers of `evalplus` and `lcb` were still running. How many had said DONE was known. No hidden
  test had run against their code.

## Missing answers

A failed call is tried again, at most seven times. A call that never answers is missing: the rules
that need it are not computed for that attempt, and the number is reported. An answer without a
readable verdict rejects nothing, and that number is reported too. A second source without a usable
answer confirms nothing.

## Limits known in advance

- The gate needs work that can be run on an input with a result the task determines. It says nothing
  about a layout, a refactoring or a migration.
- The tasks are small: one function, one program or one module.
- HumanEval+, MBPP+ and the LiveCodeBench problems were public long before the reviewer was released,
  so the independent solution can be remembered instead of worked out. The `untilproven` tasks were
  published in November 2026.
- The same model names a case and writes the solution that confirms it. Both can share one misreading
  of the task. The trusted solutions show how often that happens.
- `strict` is one wording of a sceptical reviewer, and `hunt` one wording of a search for mistakes.
- The workers of two sets are small models in a plain loop.

## Changes after the freeze

**23 December 2026, before any rate of a held-out set was read.** While the last reviews were still running, a code
review compared the code with this plan and found seven places where the code did something else. The corrections are
applied after the last review. Then every case is decided again from the same stored answers. The report also gives
the main comparison with the code as first frozen.

1. Two whole numbers counted as the same result when they differed by less than a millionth of their size. Only
   decimals have that tolerance (`inside/values.py`).
2. In printed output, `inf` counted as equal to a decimal, and `nan` stopped the comparison (`inside/values.py`).
3. The two judges of `evalplus` were asked only about cases that a second source had confirmed. They get every
   reproduced case against work that passes (`adjudicate.py`).
4. When the trusted solutions of a LiveCodeBench problem were split evenly, the reviewer counted as right. More than
   half of them have to agree, otherwise the case stays open. And a trusted solution that fails no longer speaks for
   a submission that ran out of time (`referee.py`).
5. A second source that never answered counted as one that does not confirm. Now it is missing like any other answer:
   the rules that need it are not computed for that attempt (`review.py`, `analyze.py`).
6. With an answer missing, the two rates of the main comparison could rest on different submissions. Both now use the
   submissions that have both. The difference and its interval always did (`analyze.py`).
7. The count of what each way of settling keeps set three attempts of `solve` against one of `blind`. It uses the
   first attempt for both (`analyze.py`).

**24 December 2026, after the last review and before any rate was read.** The corrections above were applied and every
case was decided again (second entry in `freeze.json`). Each step ran twice before the corrections and twice after
them, and each time it asked again for whatever had not come. So a call got up to 28 tries, where this plan says at
most seven. For the main reviewer, three solutions came only after the seventh try, and seven never came. For the
second reviewer, three answers came late, and one solution and one review never came.

**24 December 2026, after the results were read.** `export.py` leaves out runs of 25 or more words from a
LiveCodeBench statement (third entry in `freeze.json`). Two records had one, both from an example: a submission that
holds the expected output, and a case that uses the input. No number changes. I also counted the main comparison
without the three late solutions, and both differences stay within 0.1 points.

**24 December 2026, after the results were read.** An automated review of the pull request compared the code with this
plan once more. The first two points change results. The other two touch no run.

1. A program that does not load, or lacks the function its task asks for, was labelled "only too slow"
   (`inside/label.py`). It gives an error on every hidden test, so by this plan it is wrong work.
2. A case against such a program counted as a case whose own code is broken, so no named case could reject it
   (`inside/probe.py`, `submissions.py`, `review.py`, `referee.py`). Now the case is reproduced, and a second source has to
   confirm it like any other.
3. When a run was killed while it wrote an answer, the next answer joined the torn line and was lost too (`calls.py`).
   No file with stored answers has such a line.
4. A Claude model as a worker got only the first message of its conversation (`calls.py`). No worker of this study was a
   Claude model, and a review is a single message.

Points 1 and 2 concern four submissions of `evalplus`, all by Mistral Small 3.2 and all ended with DONE. In
`humaneval-4`, `humaneval-78` and `humaneval-138` the worker wrote its line `STATUS: DONE` into the code. In `mbpp-273` it
renamed the function. `humaneval-138` is also in `glm-evalplus`. `freeze.json` holds the old and the new labels
(`study.py relabel`). I knew the results when I made this correction. Point 1 counts against the gate and point 2 for it,
so the report shows the main comparison with both, with only the first, and with neither. No review was repeated. A second
source had never been asked about these cases, so 43 answers are new: 32 from Claude Haiku 5.5, 1 from GLM-5.3 and 10 from
the two judges of `evalplus`. Each came at the first try.

Two checks say what else is affected. Every named case of every set ran again with the new code, and apart from
these four programs the outcomes are the stored ones. Two programs that need about six seconds ran out of time while the
machine was busy, and gave the stored outcome when they ran alone. And the other 28 programs labelled "only too slow" ran
on every hidden test, also on those the grader had skipped. 27 gave no wrong result and no error. One, `mbpp-739` by
Qwen3 Coder, gives another number than the reference on nine inputs that the grader did not reach in its 60 seconds. There
the program is right and the reference rounds. It keeps the label that the grader gave it, and the report shows what
counting it as wrong work would change.

Programs that read standard input had 7 seconds for a case and not 8, since the first freeze (`inside/probe.py`).

**24 December 2026, after the results were read.** A review of that correction found that its second point went too far,
and a second review found that my first repair missed some cases. A program that does not load, or hangs while loading,
fails before the case runs. So a case whose own code is broken could count against it. Now such a case also runs with a
stand-in for the function (`inside/probe.py`). It counts when it gets as far as calling the function and has a line that
sets its result. A fault that shows only after the call stays unseen. Under `hunt, solve` it does no harm, because the
second solution runs into it too.

No number changes. All 129 cases against the four programs give a value on the reference solution, and all of them still
count. I also broke the program of every other stored case that calls a function. The check then counted the 13,547 cases
that had run against the real program, and none of the 10 that had failed by their own fault.
