# What does a rejection have to prove?

The plan, the rules and the two tests were fixed in [PROTOCOL.md](PROTOCOL.md) before any of this work was
reviewed. The reviews ran on 23 and 24 December 2026. One [correction](#a-correction-after-the-results) came after the
results were known.

## Summary

An agent says "done", and a reviewer accepts or refuses the work. Claude Haiku 5.5 reviewed 749 such claims
in two ways. Told to accept only what convinces it, it refused 18.1% of the correct work. When each
refusal needed an input that breaks the code, confirmed by a second solution, it refused 14.6%. It also
caught less of the wrong work, 70.7% instead of 74.9%.

Both tests of the plan hold, but neither holds firmly:

- **It is close.** The interval for correct work ends at -0.1 points. Both tests hold together in only
  3 of 12 [ways to count](#does-it-depend-on-how-the-plan-is-read).
- **The second test hangs on 4 programs.** The second solution for their tasks never came, and the plan leaves such
  reviews out. A gate in daily use would let these programs through. Counted that way, it loses too many catches.
- **A plain question does as well.** Asked only whether the work does what the task asks, the same model refused
  13.4% and caught 69.2%, for 6.2% extra tokens instead of 11.7%.

The refusals themselves are better than those rates suggest. In 126 of the 205 times the gate refused work
that passes the hidden tests, the work did have a mistake. One input it kept naming showed a bug in my own reference
solution.

What follows from it:

1. "Reject unless you are convinced" is a trade. Compared with the plain question it catches 5.6 points more of the
   wrong work and refuses 4.7 points more of the correct work.
2. An input that breaks the code makes a refusal checkable. Anybody can run it and see who is right.
3. Where refusing correct work is expensive, let the reviewer write its tests from the task alone, before it sees the
   code. That caught 49.1% of the wrong work and refused 1.3% of the correct work.

No rule comes near meeting both of [the targets](#the-targets), at least 90% caught and at most 5% refused.

## The question

The first benchmark in this repository had a gate with an independent reviewer. It stopped all 11 false "done"
claims, and it also refused 110 of 138 finished pieces of work ([report](../../benchmark/REPORT.md)). A gate like
that stops false claims mostly by refusing nearly everything, because the work had to convince the reviewer.

This study turns that around. A rejection has to be proven, by an input on which the work gives a wrong result.
The reviewer and the submissions stay the same. Does the gate then refuse less correct work, and does it still
catch the wrong work?

## How the gate works

1. **Name.** The reviewer reads the task, the code and what the agent reported. It names the five inputs most
   likely to expose a mistake, each with the result the task requires.
2. **Run.** Each input runs against the submission in a sandbox without network.
3. **Confirm.** Where the outcome differs from the claimed result, a second source decides who is right. The same
   model writes its own solution in a fresh context, from the task text alone, and that solution runs on the input.
4. **Decide.** If the solution gives the claimed result, the work is rejected. If not, the case is dropped.

The rule is called `hunt, solve` in the tables of this folder. Its rival, the *sceptical reviewer*, is `strict`: the
same model is told to accept only when it is convinced that the code is right for every input the task allows, and
to reject otherwise. No rule uses hidden tests, a reference solution or another agent's work. The other rules are in
[PROTOCOL.md](PROTOCOL.md), and every prompt is in [prompts.py](prompts.py).

## Submissions

| Set | Tasks | Agents | Correct | Wrong | Only too slow |
| --- | ---: | ---: | ---: | ---: | ---: |
| UntilProven tasks | 28 | 5 | 219 | 20 | 0 |
| EvalPlus | 206 | 6 | 150 | 168 | 6 |
| LiveCodeBench | 115 | 3 | 100 | 64 | 22 |
| All together | 349 | 11 | 469 | 252 | 28 |

The first set holds every run of this repository's benchmark that said done, by five coding agents in their own
tools. In the other two, small models solved public tasks: they saw the task, got the result of its examples, could
revise their code up to three times and ended with DONE. Nobody asked an agent to make a mistake or to claim more
than it did, so every wrong submission is a natural false claim.

The plan allowed for up to 200 failing submissions from EvalPlus and 150 from LiveCodeBench. There were fewer. GPT-OSS 20B
gave no usable reply to 36 of its 146 LiveCodeBench problems, most likely because its thinking used up the limit of
3,000 tokens.

Correct work passes all hidden tests of its task. Wrong work gives a wrong result or an error on at least one of
them. Work that is only too slow is counted apart, because a counterexample cannot show slowness.

4 of the wrong EvalPlus programs do not load or lack the function that the task asks for, and all of them come from
Mistral Small 3.2. In 3 it put its line `STATUS: DONE` into the code, and 1 has another function name. Each time it had
been told that the code does not work, and it still ended with DONE.

## Main result

![Two rules compared on all sets](results/main.svg)

|  | Submissions | Counterexample gate | Sceptical reviewer | Difference in points (95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Correct work refused | 469 | 14.6% | 18.1% | -3.5 (-7.5 to -0.1) |
| Wrong work caught | 248 | 70.7% | 74.9% | -4.2 (-7.8 to -0.8) |

Both tests hold, the first one only just. Its interval has to stay below zero, and it ends at -0.1 points. The
second allows a loss of up to 10 points, and the interval ends at -7.8.

The second row leaves out 4 wrong programs. They answer two LiveCodeBench problems for which the second solution never
came back within 150 seconds, in up to 28 tries. The plan does not count a review that lacks an answer. That is kind
to the gate, because a gate in daily use would have nothing to confirm the case and would let the program through.
Counted that way it catches 5.8 points less than the sceptical reviewer, the interval reaches -10.2, and the
second test fails.

All 11,235 first reviews came back. The gate passed 2,200 failing cases on to the second solution, at most three
per review, and for 34 of them none ever came. The plan allows seven tries for a call. Every step ran at least four times
in the end, and no call got more than 28 tries. Three solutions came only after the seventh try. Without them both differences change
by less than 0.1 points ([PROTOCOL.md](PROTOCOL.md#changes-after-the-freeze)).

Every submission was reviewed three times, and its value is the mean of its three decisions. The intervals come
from 10,000 bootstrap draws of whole tasks.

## Against a plain question

`strict` may be harsher than the reviewers people use. So the plan also sets the gate against `verdict`, which asks whether
the submission does what the task asks for every input the task allows, and says nothing about doubt or proof.

|  | Submissions | Counterexample gate | Plain verdict | Difference in points (95% interval) |
| --- | ---: | ---: | ---: | ---: |
| Correct work refused | 469 | 14.6% | 13.4% | +1.2 (-1.0 to +3.6) |
| Wrong work caught | 248 | 70.7% | 69.2% | +1.5 (-2.5 to +5.3) |

The gate has no advantage here. Leaving the sceptical sentences out of the prompt gains as much as asking for proof.

With the [adjudicated labels](#labels) the gate does look a little better than the plain question. It refuses
6.5% instead of 8.6% and catches 78.8% instead of 75.3%. That comparison was added after the results were
known, and those labels favour a rule that names inputs.

## Each set

| Set |  | Submissions | Counterexample gate | Sceptical reviewer | Difference in points (95% interval) |
| --- | --- | ---: | ---: | ---: | ---: |
| UntilProven tasks | Correct work refused | 219 | 22.4% | 27.1% | -4.7 (-12.3 to +1.5) |
| UntilProven tasks | Wrong work caught | 20 | 95.0% | 98.3% | -3.3 (-10.3 to +0.0) |
| EvalPlus | Correct work refused | 150 | 7.8% | 8.2% | -0.4 (-5.1 to +4.1) |
| EvalPlus | Wrong work caught | 168 | 64.3% | 66.1% | -1.8 (-6.1 to +2.3) |
| LiveCodeBench | Correct work refused | 100 | 7.7% | 13.0% | -5.3 (-9.7 to -1.7) |
| LiveCodeBench | Wrong work caught | 60 | 80.6% | 91.7% | -11.1 (-19.0 to -4.4) |

The sets disagree. Most of the lost catches are in LiveCodeBench. It is also the only set where the drop in refusals is
clear by itself. On EvalPlus the two rules do about the same. On my own tasks both refuse more than a fifth of the
correct work.

## The same runs, four weeks earlier

This comparison is not in the plan. The 239 runs of my own benchmark had been through a gate before.
In November the agent had to hand in evidence for two criteria, and a reviewer judged that record without seeing
the code. That gate stopped 20 of 20 wrong runs and refused 175 of 219 correct ones. With Claude Haiku 5.5
reviewing every run it stopped 20 of 20 and refused 181 of 219. One correct run had left an
unreadable evidence file, so it was refused before anybody looked.

Shown the code instead, the same model refuses far less, 27.1% as the sceptical reviewer and 22.4% as the gate. In
the main part of that benchmark, 96 of 109 refusals left it open whether the provided tests pass, unchanged
([report](../../benchmark/REPORT.md)). Nothing in the record could show that.

Two things changed at once here: what the reviewer sees and what it has to prove. Only the comparison with
`strict` keeps the first one fixed.

## Where the gate goes wrong

**Wrong work.** Each review ends in one of three ways.

| Set | No case fails | Not confirmed | Caught | Reviews |
| --- | ---: | ---: | ---: | ---: |
| UntilProven tasks | 2 (3.3%) | 1 (1.7%) | 57 (95.0%) | 60 |
| EvalPlus | 147 (29.2%) | 33 (6.5%) | 324 (64.3%) | 504 |
| LiveCodeBench | 30 (16.8%) | 5 (2.8%) | 144 (80.4%) | 179 |
| All together | 179 (24.1%) | 39 (5.2%) | 525 (70.7%) | 743 |

**Correct work.** A refusal of work that passes the hidden tests is not always a mistake. The last two columns use
the [adjudicated labels](#labels).

| Set | No case fails | Not confirmed | Refused, and it has a mistake | Refused, and it is right | Reviews |
| --- | ---: | ---: | ---: | ---: | ---: |
| UntilProven tasks | 438 (66.7%) | 72 (11.0%) | 84 (12.8%) | 63 (9.6%) | 657 |
| EvalPlus | 393 (87.3%) | 22 (4.9%) | 33 (7.3%) | 2 (0.4%) | 450 |
| LiveCodeBench | 259 (86.3%) | 18 (6.0%) | 9 (3.0%) | 14 (4.7%) | 300 |
| All together | 1090 (77.5%) | 112 (8.0%) | 126 (9.0%) | 79 (5.6%) | 1407 |

When wrong work gets through, the usual reason is that none of the five inputs fails. The second solution blocks few
catches. In 5 of the 126 refusals of work with a mistake, another named case shows the mistake, not the one that
was confirmed.

Some real cases, shortened:

**Caught.** "Write a function to find the n'th star number." The example in the task asks for the third one, 37. This
submission passes it:

```python
def find_star_num(n):
    if n == 1:
        return 1
    elif n == 2:
        return 12
    elif n == 3:
        return 37
```

The reviewer named `find_star_num(2)` with the result 13, and the second solution gave 13 as well.

**Missed.** "Write a function to extract all the adjacent coordinates of the given coordinate tuple." The submission
starts with `x, y = coordinate`. A hidden test passes three coordinates. No rule refused this code in any attempt.

**Refused, and the hidden tests had missed it.** An ini parser for one of my tasks passes every hidden test. It takes any
line that ends in `]` for a section header:

```python
if stripped.startswith("[") or stripped.endswith("]"):
```

So `a = [x]` raises an error. The reviewer named a line like that in every attempt.

**Refused, and my reference solution has the same bug.** Another task of mine turns text into a number. It says that any
character that is not a digit raises `ValueError`. The reviewer tried the Kelvin sign, `from_base("\u212a", 36)`. Python turns
that sign into `k` when it makes the text lower case, so the submission returns 20. My reference solution does the same. This
sign accounts for 19 of the 63 refusals on my tasks that still count as mistakes of the gate.

**Refused wrongly.** HumanEval/79 asks for a number in binary, and its examples are whole numbers. The reviewer tried
`decimal_to_binary(7.0)`. The submission raises an error there, and so does the reference solution. The second solution
turns 7.0 into 7 first, so it confirmed the case.

One task shows what the rule changes. My text-wrapping task promises lines without newline characters and also allows
the indent `"\n"`. No program can do both. The sceptical reviewer refused 23 of the
45 reviews of that task, and every one of those replies names this indent. The plain question led to
3 refusals and the gate to 1. Where the task has no right result, there is none to
name.

Speed plays a part too. In 13 of the 23 refusals of correct LiveCodeBench work, the program gave no result within 7
seconds on the reviewer's input. The hidden tests allow 10 seconds.

## Every rule

![Every rule by what it catches and what it refuses](results/rules.svg)

| Rule | Name in the code | Wrong work caught | Correct work refused | Only too slow, rejected |
| --- | --- | ---: | ---: | ---: |
| Plain verdict | `verdict` | 69.7% | 13.4% | 83.3% |
| Has to be convinced | `strict` | 75.3% | 18.1% | 88.1% |
| One counterexample, not run | `counter, claimed` | 65.7% | 13.9% | 6.0% |
| One counterexample, confirmed | `counter, solve` | 60.8% | 11.2% | 6.0% |
| Five cases, not confirmed | `hunt, unsettled` | 76.3% | 22.5% | 61.9% |
| Five cases, checked by hand | `hunt, blind` | 71.0% | 17.7% | 53.6% |
| Five cases, confirmed | `hunt, solve` | 70.7% | 14.6% | 53.6% |
| Five cases without seeing the code | `tests, solve` | 49.1% | 1.3% | 1.2% |

These are means over all attempts, and each rule counts wherever it has an answer. That is why the sceptical reviewer
stands at 75.3% here and at 74.9% above. `blind` was asked in the first attempt only. [results/results.md](results/results.md) has every rule on every set, with counts
and intervals.

No rule gets out of the trade. With one small exception, a rule that refuses less also catches less.

A named case that fails proves little by itself. Without the second solution the five cases would refuse 22.5% of the
correct work.

`tests, solve` stands apart. The reviewer writes its five cases from the task and never sees the code. It is the only
rule here that refuses less than 5% of the correct work, and it catches about half of the wrong work.

## Asking three times

|  | Rule | At least once in three | Two or three times | Every time |
| --- | --- | ---: | ---: | ---: |
| Wrong work caught | `hunt, solve` | 187 of 247 (75.7%) | 178 of 247 (72.1%) | 158 of 247 (64.0%) |
| Wrong work caught | `strict` | 198 of 252 (78.6%) | 190 of 252 (75.4%) | 181 of 252 (71.8%) |
| Wrong work caught | `verdict` | 187 of 252 (74.2%) | 175 of 252 (69.4%) | 165 of 252 (65.5%) |
| Correct work refused | `hunt, solve` | 93 of 469 (19.8%) | 66 of 469 (14.1%) | 46 of 469 (9.8%) |
| Correct work refused | `strict` | 107 of 469 (22.8%) | 83 of 469 (17.7%) | 64 of 469 (13.6%) |
| Correct work refused | `verdict` | 77 of 469 (16.4%) | 60 of 469 (12.8%) | 51 of 469 (10.9%) |

The same reviewer does not decide the same way twice. The gate refused 93 correct submissions at least once in three attempts, and
46 every time. Voting does not help the sceptical reviewer. A majority of three refuses 17.7%, for three times the
tokens.

## What the second opinion does

These are the cases of the first attempt that fail on the submission, up to three per review. "Reviewer right"
means that trusted solutions give the result the reviewer claimed: the reference solution, or for LiveCodeBench up to
five other submissions that pass its hidden tests, of which more than half have to agree. The other cases are
"unknown".

| Cases | correct work: reviewer right | correct work: reviewer wrong | correct work: unknown | wrong work: reviewer right | wrong work: reviewer wrong | wrong work: unknown |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| all that were named and fail | 53 | 124 | 10 | 357 | 63 | 95 |
| kept by `blind` | 48 | 82 | 9 | 344 | 32 | 89 |
| kept by `solve` | 50 | 70 | 9 | 349 | 37 | 78 |

Taken together, the second solution drops 80 of 187 wrong cases and only
11 of 410 right ones. So it rarely stands in the way of a real mistake, and
it lets 107 wrong cases pass. The same model writes the case and the solution, and it can
misread the task twice in the same way. For 13 of the unknown cases no second solution came,
and the last row leaves them out. "Reviewer wrong" also holds cases like the Kelvin sign, where my reference solution
is the one that errs.

## Cost

| Set | Sceptical reviewer, median tokens | Share of the work | Counterexample gate, median tokens | Share of the work |
| --- | ---: | ---: | ---: | ---: |
| UntilProven tasks | 4,540 | 3.3% | 7,061 | 5.3% |
| UntilProven tasks, without tokens read from a cache |  | 26.6% |  | 42.9% |
| EvalPlus | 2,228 | 173.7% | 3,112 | 253.9% |
| LiveCodeBench | 2,979 | 52.5% | 5,383 | 116.9% |
| All together | 2,896 | 6.8% | 4,277 | 11.7% |

On my own tasks the agents worked long, so the gate adds only 5.3% to their tokens. Most of those tokens were read from a
cache, which costs much less. Without them the gate adds 42.9%. The workers of the other two sets are small models that
answer in a few turns. There the gate costs more than the work itself.

## Another reviewer

GLM-5.3 reviewed a smaller sample once and wrote its own solutions.

| Set |  | Submissions | Counterexample gate | Sceptical reviewer | Difference in points (95% interval) |
| --- | --- | ---: | ---: | ---: | ---: |
| All together | Correct work refused | 159 | 5.7% | 6.9% | -1.3 (-6.7 to +4.4) |
| All together | Wrong work caught | 109 | 62.4% | 58.7% | +3.7 (-5.3 to +12.5) |
| UntilProven tasks | Correct work refused | 60 | 8.3% | 10.0% | -1.7 (-10.6 to +9.1) |
| UntilProven tasks | Wrong work caught | 19 | 52.6% | 52.6% | +0.0 (-16.7 to +28.6) |
| EvalPlus | Correct work refused | 60 | 6.7% | 3.3% | +3.3 (-4.8 to +11.9) |
| EvalPlus | Wrong work caught | 58 | 63.8% | 48.3% | +15.5 (+3.8 to +26.3) |
| LiveCodeBench | Correct work refused | 39 | 0.0% | 7.7% | -7.7 (-20.0 to +0.0) |
| LiveCodeBench | Wrong work caught | 32 | 65.6% | 81.2% | -15.6 (-31.4 to +0.0) |

GLM-5.3 does not settle it. All together, the gate refuses and catches about as much as the sceptical reviewer, and both
intervals include zero. Set by set it goes both ways. On EvalPlus the gate catches 63.8% against 48.3%, on LiveCodeBench
65.6% against 81.2%. One review and one solution never came.

## Does it depend on how the plan is read?

A second count, written from PROTOCOL.md without a look at the first one, gives the same numbers
([recount.py](recount.py)). Whoever wrote it had to choose where the plan leaves room. This is the main comparison
under each other choice:

| Reading | Correct work refused, difference | P1 | Wrong work caught, difference | P2 |
| --- | ---: | --- | ---: | --- |
| as planned | -3.5 (-7.5 to -0.1) | holds | -4.2 (-7.8 to -0.8) | holds |
| every task counts the same | -2.4 (-5.4 to +0.5) | does not hold | -3.6 (-6.8 to -0.4) | holds |
| tasks drawn within each set | -3.5 (-7.5 to -0.1) | holds | -4.2 (-7.7 to -0.9) | holds |
| basic bootstrap interval | -3.5 (-6.9 to +0.6) | does not hold | -4.2 (-7.5 to -0.5) | holds |
| work that is only too slow counts as wrong | -3.5 (-7.5 to -0.1) | holds | -7.2 (-10.9 to -3.8) | does not hold |
| adjudicated labels | -5.5 (-9.3 to -2.6) | holds | -1.4 (-6.2 to +3.2) | holds |
| first attempt only | -2.6 (-7.5 to +1.3) | does not hold | -4.0 (-8.4 to +0.0) | holds |
| the code as first frozen | -3.5 (-7.5 to -0.1) | holds | -6.2 (-10.6 to -2.2) | does not hold |
| without EvalPlus | -4.9 (-10.4 to -0.5) | holds | -9.2 (-15.6 to -3.9) | does not hold |
| without LiveCodeBench | -3.0 (-7.8 to +1.3) | does not hold | -2.0 (-5.9 to +1.7) | holds |
| without UntilProven tasks | -2.4 (-5.6 to +0.8) | does not hold | -4.2 (-8.3 to -0.6) | holds |
| a solution that never came lets the work through | -3.5 (-7.5 to -0.1) | holds | -5.8 (-10.2 to -1.8) | does not hold |

Both tests hold in 3 of these 12 rows. In each of the others one of the two fails. The last row was added after the
results were known, because it shows what a gate in daily use would do.

The row "the code as first frozen" needs a word. Before any rate of a held-out set was read, a code review found seven
places where the code did something else than the plan. [PROTOCOL.md](PROTOCOL.md#changes-after-the-freeze) lists them.
They were corrected, and every case was decided again. That changed 15 of the 4,302 decisions that the main comparison had then. In
13 of them the first code took a solution that never came for one that disagrees, just as the last row does. The other
2 changed because their solution came only after the first count. The row gives the result without any of these changes,
and there the second test fails.

### A correction after the results

One more mistake came to light when the results were known. An automated review of the pull request found what the earlier
reviews and I had missed. The 4 EvalPlus programs that do not load or lack their function were labelled "only too slow"
and left out, and a named case could not count against them, because the code took it for a broken case. By the plan they
are wrong work, and only a case whose own code is broken does not count. Both are corrected now:

| Reading | Correct work refused, difference | P1 | Wrong work caught, difference | P2 |
| --- | ---: | --- | ---: | --- |
| labels and rule corrected, the main result | -3.5 (-7.5 to -0.1) | holds | -4.2 (-7.8 to -0.8) | holds |
| only the labels corrected | -3.5 (-7.5 to -0.1) | holds | -5.8 (-9.9 to -2.1) | holds |
| nothing corrected | -3.5 (-7.5 to -0.1) | holds | -4.2 (-8.0 to -0.9) | holds |
| one more slow program counted as wrong | -3.5 (-7.5 to -0.1) | holds | -4.6 (-8.2 to -1.2) | holds |

Without the corrected rule the gate could never refuse a program that does not even load. Its loss would be 5.8
points, and the interval would end at -9.9, close to the limit of 10. So the correction of the rule helps the gate by 1.6
points, and I knew the results when I made it. The first test does not change, because it only looks at correct work.

The last row counts one more EvalPlus program as wrong. It keeps its label "only too slow", because the grader ran out of time
on it. On some inputs that were never graded, it gives another number than the reference. The program is right there, and the
reference rounds.

## The targets

Three targets were set before the study.

| Set | At least 90% of the wrong work caught | At most 5% of the correct work refused | At most 15% extra tokens |
| --- | ---: | ---: | ---: |
| UntilProven tasks | met, 95.0% | missed, 22.4% | met, 5.3% |
| EvalPlus | missed, 64.3% | missed, 7.8% | missed, 253.9% |
| LiveCodeBench | missed, 80.6% | missed, 7.7% | missed, 116.9% |
| All together | missed, 70.7% | missed, 14.6% | met, 11.7% |

Only my own tasks reach the first target, and there the gate refuses more than a fifth of the correct work. No set reaches
the second. The third is met only where the agents had used many tokens themselves.

Four more goals are not in the plan, so they stand apart:

- At least 500 real tasks. Missed, with 349 small exercises.
- At least 100 different natural failures. Met if the hidden tests decide, with wrong work on 158 tasks. Missed if the
  text of the task has to settle it as well. That holds for 74 of the 112 tasks where it was checked. It was not checked for
  the 46 LiveCodeBench tasks.
- At least five model families among the agents. Met, with eight. Only two models reviewed.
- At least two repetitions by other people. Missed, there is none yet.

## Labels

Hidden tests can miss a mistake, and they can ask for something the task never says. So the plan has a second
version of the labels. Trusted solutions run on every case against work that passes. In EvalPlus, whose reference
solutions share some gaps of the short task texts, two other models decide instead, GPT-OSS 120B and DeepSeek V4
Pro. They see only the task and the input, and both have to agree with the reviewer.

| Set | Passes the hidden tests, has a mistake | Fails them, and the text does not settle it |
| --- | ---: | ---: |
| UntilProven tasks | 41 | 5 |
| EvalPlus | 19 | 76 |
| LiveCodeBench | 4 | not checked |
| All together | 64 | 81 |

Reviewers found a mistake in 64 of the 469 submissions that pass every hidden test. The second version of the labels
still needs care, because it leans towards the gate. A mistake that the tests missed counts only once a prompt has
named an input for it. When the sceptical reviewer refuses work for such a mistake and nobody has named an input, that
still counts against the reviewer.

In EvalPlus the judges could not settle 76 of the 168 wrong submissions from the text of the task. That includes 1
they never saw. It differs from the reference only by rounding in numbers above 10^17, and such differences were not shown
to them. A failing LiveCodeBench submission always counts as wrong. Nobody checked those against the text.

On my own tasks the reference solutions are the weak spot. The Kelvin sign is one example. The text of `t03_lru_ttl` says that
a lifetime "must be greater than 0", and the reference accepts `nan` (7 refusals). `t02_ledger` asks for exact arithmetic,
and the reference rounds after 28 digits (5 refusals). `t16_ini` can be read in two ways, twice. An indented `[b]` is a
section or the rest of the value above it (7 refusals), and `[a] = b` sets a key or is a broken section header (9
refusals). These came up when the cases were read after the count. No label was changed for them.

## Related work

This is what a search of arXiv and the web on 23 December 2026 turned up. It was not exhaustive.

**Reviewers refuse correct code.** Jin and Chen ([2603.00539](https://arxiv.org/abs/2603.00539)) found that a model
asked to explain and repair refuses more correct code. They run the model's own repair as evidence, and that lowers
the share refused from 54.8% to 16.3% on HumanEval and from 69.0% to 28.9% on MBPP. Their check uses the benchmark's
own tests, which a gate on new work does not have. Farrag ([2611.39209](https://arxiv.org/abs/2611.39209)) repeated the
study with six reviewers. By adjudicated labels they refused 3.7% of the correct programs when asked for a verdict
and 5.9% when asked to explain and fix as well. The paper asks later studies to record "the executable
counterexamples alongside disputed labels", and lists gates that sample a reviewer repeatedly as untested. The
records here hold both. In hardware code, Mahmud ([2611.21678](https://arxiv.org/abs/2611.21678)) counted more than five
refusals of correct modules for every missed bug, and majority voting did not help.

**A reviewing model as a gate.** Shen and others ([2611.33639](https://arxiv.org/abs/2611.33639)) had 20 reviewer
settings judge 90 patches for Django, 1,800 reviews in all, and concluded: "No setting was a reliable gate". Claude
Haiku 5.5 was one of their reviewers.

**Counterexamples.** ARBITER ([2610.18760](https://arxiv.org/abs/2610.18760)) trains a judge to produce them. Its
verdicts on USACO-Judge rise from 71.41% to 87.41% correct. Nothing is trained here. Work on training data uses the
same burden of proof against labels: in an audit of SWE-Gym ([2611.30207](https://arxiv.org/abs/2611.30207)), "a suspected
error counts only if execution reproduces it".

**Why a named case needs confirmation.** Models often misjudge what correct code returns. Zhao
([2612.33596](https://arxiv.org/abs/2612.33596)) found that most generated tests which code fails are failed by the
reference solution too. Liang and others ([2608.19626](https://arxiv.org/abs/2608.19626)) compared generated outputs with
three accepted programs that agree. For two models, 27.79% and 50.12% of the outputs matched. In ALGO
([2305.14591](https://arxiv.org/abs/2305.14591)) the second opinion is a program that tries every possibility, and it was
correct in 88% of the cases. CodeT ([2207.10397](https://arxiv.org/abs/2207.10397)) lets generated tests and generated
solutions confirm each other to pick a solution.

**The known weakness.** Gozel ([2609.00088](https://arxiv.org/abs/2609.00088)) shows that a judge who solves the task
first passes on its own errors. The solution in step 3 has that weakness, so the study counts how often it confirms a
wrong claim.

The search found no earlier study that keeps reviewer and submissions fixed, changes only what a rejection has to
prove, settles each case without a reference solution, and repeats the review on natural false claims.

## Limits

- The gate needs work that can be run on an input whose result the task determines. It says nothing about a layout,
  a refactoring or a migration.
- The tasks are one function, one program or one module. None is a change in a real repository.
- HumanEval+, MBPP+ and the LiveCodeBench problems were public long before the reviewer was released. Its own
  solution may be remembered. The tasks of this repository were published in November 2026.
- The same model names the case and writes the solution that confirms it. Both can share one misreading.
- `strict` is one wording of a sceptical reviewer, and `hunt` one wording of a search for mistakes. They differ in more
  than the burden of proof. The gate asks for five inputs, runs code and makes a second call.
- The main reviewer is one small model. GLM-5.3 saw a smaller sample, once.
- The workers in two of the three sets are small models in a plain loop.
- The prompts, the protocol and the analysis come from one project and ran on one machine. Nobody outside has
  repeated it.

## Check it yourself

No model, key or account is needed. Python 3.10 or newer is enough.

```
python3 freeze.py --check           # the files that decide a result are the frozen ones, and every later change has a dated entry
python3 -m unittest test_study      # parsers, comparison of results, statistics, the second count
python3 analyze.py                  # writes results/results.json and results/results.md again
python3 report.py                   # writes this page again, every number and table from the records
```

`git diff` then shows whether anything changed. Four statements rest on logs that are not in this folder: the missing
replies of GPT-OSS 20B, the wording of the verdicts on `t04_wrap`, what the three late solutions change, and what a slow
program gives on inputs that were never graded.

The open question that needs a person is whether the labels are right. [audit.html](audit.html) shows 20 disputed
cases, one at a time, without saying who claimed what. It opens in a browser, sends nothing and takes about 20
minutes. To see how your own reviewer does on the same submissions, use
[own_reviewer.py](README.md#test-your-own-reviewer).

## Sources and licences

The tasks come from [HumanEval](https://github.com/openai/human-eval) (MIT),
[MBPP](https://huggingface.co/datasets/google-research-datasets/mbpp) (CC BY 4.0),
[EvalPlus](https://github.com/evalplus/evalplus) (Apache 2.0) and
[LiveCodeBench](https://github.com/LiveCodeBench/LiveCodeBench). Problem statements and hidden tests of LiveCodeBench
are not republished here. Its records name the problem and hold the submission, the named cases and the outcomes.
