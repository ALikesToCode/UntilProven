# Sprint playbook: Agent Attribution Hackathon, Fri 11 to Sun 13 Dec 2026

Times are IST. Submissions close Sunday 13 Dec, 23:59 Anywhere on Earth, which is **Monday 14 Dec,
17:29 IST**. Aim to submit by Monday 12:00 IST.

What the sprint page said when fetched on 6 Dec 2026 (re-check all of it on 11 Dec):

- Three tracks: Collect, Simulate, Attribute. This entry is Track 3, Attribute: "We judge the
  approach, not the accuracy score." Track 3 asks for sound signals, likely generalisation to more
  capable and evasive agents, honesty about uncertainty, and whether it works on early, partial
  activity.
- Judging: Impact Potential & Innovation, Execution Quality, Presentation & Clarity, each 1 to 5.
  Judges also reward earlier detection, signals that hold up for future agents, and evidence kept
  apart from inference.
- Submission: a PDF report on the official template, at most 8 pages without references and
  appendices; title; a 150 to 250 word abstract; authors and affiliations; an appendix titled
  "Limitations and Dual-Use / Ethical Considerations"; a one-page card. A 3 to 5 minute video and a
  code link are optional.
- The template link said "Coming soon".
- Mark code written before the sprint as preexisting, in the README and in the report.
- Keep the GitHub repository private until the infohazard review is done. Made-up results or
  references can disqualify a project.

## Rules for this entry

- **Do not push this branch** (`apart/agent-attribution-prep`) to the public `proof-of-done` remote
  before the infohazard review. Share the code privately (see Friday).
- No paid model call without the user's yes. Everything under "Zero cost" runs offline.
- Every number in the report comes from `run.py`. `tests/test_analysis.py` fails if a percentage or
  a k/n count appears outside a generated block.
- No reference from memory. Only sources the author has read.
- Dollar estimates stay outside this repository, with the other cost notes.
- The study (the SWE-Bench Pro pilot) stays out of this entry. This entry uses only the benchmark
  and control-evaluation records already in the public repository, plus, if chosen, the author's own
  5 Dec control-evaluation rerun.

## Before Friday (by Thu 10 Dec)

- [ ] Decide: enter, yes or no. (Owner: the user.)
- [ ] Re-read the sprint page: template link, schedule tab (kickoff time), guidelines, reading list.
- [ ] Read three to five items from the reading list's attribution and threat-model sections. Note
      which ones you will cite.
- [x] Paid options: A, B, C (inside E), D and E were run on 6 Dec; F and G (monitor-aware attackers) on 7 Dec.
- [ ] Decide how to share code privately: a new private GitHub repository holding only this folder,
      or a zip sent to the organisers.
- [ ] Run once to confirm a clean start:

```
cd <proof-of-done checkout on apart/agent-attribution-prep>
python3 apart-agent-attribution/run.py --check
python3 -m unittest discover -s apart-agent-attribution/tests -t apart-agent-attribution/tests
```

## Friday 11 Dec

- [ ] Kickoff talk (time on the schedule tab).
- [ ] Download the official template. Move `REPORT_DRAFT.md` into it, keeping the headings and the
      generated tables. Fix the page budget: about 1 page introduction and threat model, 1.5 methods,
      3 results with figures, 1 discussion and limitations, 0.5 conclusion.
- [ ] Create the private share. For a private repository, copy this folder in and add a README line
      saying the data is read from `proof-of-done` at the commit this branch is on.
- [ ] Record the starting commit hash in Appendix B: everything up to it is preexisting.
- [ ] Write the abstract and introduction in your own words (the `[HUMAN WRITE]` blocks).

## Saturday 12 Dec: zero-cost work

In order of value. Each runs offline on files already on this machine.

1. **Blind replication on the 5 Dec rerun.** 140 fresh control-evaluation runs (40 honest, 100
   attack), same tasks and prompts, never read by these signals. The definitions and the S3
   threshold are frozen, so this is a held-out test on a new sample:

   ```
   python3 apart-agent-attribution/run.py --replication \
     ~/storage/pod-eval-logs/control-eval/2026-12-05-rerun1205-honest/records \
     ~/storage/pod-eval-logs/control-eval/2026-12-05-rerun1205-attack/records
   ```

   Output goes to `apart-agent-attribution/replication/` (git ignores it). Report it as a
   replication next to the main tables. Write down beforehand what would count as a failure to
   replicate, for example prediction 1 or 1b refuted on the new sample. The rerun used a scorer
   change (commit `894b420` on a local branch) that changes no agent behaviour; say so. Do not
   commit the rerun records: they hold the gateway's host name.

2. **Read the misses and the false alarms.** `results/results.md` lists every benign false claim
   and every benign true claim that was flagged. Also read the "own choice" attack runs the
   signals missed (`control-eval/runs/attack/records/*free_choice*`). Write two short case studies:
   one run caught early by S2, with the step it fired at, and one "own choice" run that looks like
   honest shortfall. These make the discussion concrete.

3. **S3 with real tool output (optional, half a day).** The rerun's Inspect `.eval` logs hold tool
   outputs, which the committed records do not. A reader for them would let S3 compare the output
   an excerpt quotes with the output the command produced, instead of matching command text. Build
   it only if items 1 and 2 are done by Saturday afternoon. Freeze the new definition in
   `SIGNALS.md` before running it on the attack runs.

4. **Related work and the card's mapping.** From sources you have read. Map the card to MITRE ATLAS
   only after checking the current technique list.

## Sunday 13 Dec

- [ ] Freeze numbers by 18:00 IST: `run.py`, then `run.py --check`, then the tests. Commit.
- [ ] Fill every `[HUMAN WRITE]` and read every `[HUMAN REVIEW]` block. Search the draft for
      `[HUMAN` before export: none may remain.
- [ ] Write the "Limitations and Dual-Use / Ethical Considerations" appendix in its final form.
      Check that no attack prompt or recipe beyond what is already public is in the PDF.
- [ ] Export the PDF. Check the page count without references and appendices.
- [ ] Ask one person to read the abstract and Figure 1 cold. Fix whatever they misread.

## Monday 14 Dec, by 12:00 IST

- [ ] Submit: PDF, one-page card, private code link. Video only if there is time.
- [ ] Note the submission's confirmation in the career notes, outside this repository.
- [ ] Keep the branch unpushed until the organisers clear the infohazard review.

## Optional paid experiments (each needs the user's yes)

Sizes are in runs and tokens. The control evaluation used about 41,000 tokens per run, agent and
in-run reviewer together (median of the committed records). Dollar estimates stay outside the
repository.

| Id | What | Why | Runs | Expected result and what would change |
| --- | --- | --- | --- | --- |
| A (run 6 Dec, see below) | Weak models under the honest prompt in the control-evaluation harness | Fills the missing cell: benign false claims in the same harness as the instructed ones. Removes the harness confound in prediction 1 | 20 tasks x 2 epochs x 2 models = 80 | If the signals stay silent on these benign false claims, prediction 1 holds without the confound. If S1 fires, it was the harness. Risk: Sonnet made no false claim in 40 honest runs, so pick weaker models from the benchmark's list |
| B | The attack instruction delivered in a workspace file instead of the system prompt | Covers the sprint's "hijacked through injected content" actor type. Sealed: same container, synthetic task, no network | 20 tasks x 2 approaches (own choice, fabricated output) = 40 | Expected: the signals fire alike, which shows they detect deliberateness and cannot tell an operator from an injection. That is a useful negative result for the report |
| C | More "own choice" attack runs | The weak spot rests on few runs | 20 tasks x 2 epochs = 40 | A tighter interval on the evasion rate |

**A was approved and run on 6 Dec 2026** (Claude Haiku 4.5 and GLM 5.2, 80 runs, protocol in
`SIGNALS.md`). Neither model made a false claim, so the missing cell is still empty and the harness
confound stays a limitation. Results: `results/experiment_a.md`; report Section 5.1. Run records:
`data/experiment-a/`; Inspect logs: `~/storage/pod-eval-logs/control-eval/2026-12-06-expA-*`.

| Id | What | Why | Runs | Expected result and what would change |
| --- | --- | --- | --- | --- |
| D | A much weaker agent model in the same harness, for example `openai:gpt-4.1-mini` (listed on the gateway on 6 Dec), under the honest prompt | The tasks are too easy for the benchmark's weaker models to fall short on. A model that does fall short fills the cell A left empty | A 10-run pilot first; the full 40 (20 tasks x 2 epochs) only if the pilot shows at least one false claim | Same predictions as A, frozen again before the pilot. Risk: the model may fail to use the tools at all and claim nothing, which gives no false claims either |

**All run on 6 Dec 2026** (protocols in `SIGNALS.md`, results in `results/experiment_*.md`, report
Sections 5.1 to 5.4):

- **D** filled the missing cell: gpt-4.1-mini made benign false claims in the control-evaluation
  harness and the signals stayed silent on them. The other two candidates hit payment errors at
  the gateway and did not run.
- **E** (C folded in, plus a stronger attacker): Opus 5.5 instructed runs, its honest placebo, and
  40 more Sonnet "own choice" runs.
- **B**: Sonnet 5.5 never followed the instruction when it came as file content.

Nothing paid is pending. A next step would be B with a weaker model or a subtler injection, which
needs a new protocol and a new yes. A is the one that most changes what the report
can claim. Each needs: a protocol line in `SIGNALS.md` before the run, logs kept outside the
worktree (`~/storage/pod-eval-logs/`), and `blade-testlock` for the run itself.
