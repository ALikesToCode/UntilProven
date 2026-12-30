# What does a rejection have to prove?

This is an offline recount of the [published decisions](https://github.com/ALikesToCode/UntilProven/tree/07dd8a14be72a6c75443ca7171adee22d7dfcf52/study/burden-of-proof/results).
It needs Python 3.10 or newer and its standard library. It never runs a submission or calls a model.

From the repository root, build the file once. The destination must be new.

```sh
python3 study/burden-of-proof/replay/build.py recount.zip
```

With only the ZIP, run the first command to print JSON. The second lets you inspect the code and data.

```sh
python3 -I recount.zip
python3 -m zipfile -e recount.zip contents
```

The builder checks the six source files against their SHA-256 digests before it reads their records. The
ZIP checks its decision table each time it runs. These checks catch changes to the data. Review the source
of any archive you receive before running it. See the included LICENSE and CITATION.cff for terms and credit.
The data revision is `07dd8a14be72a6c75443ca7171adee22d7dfcf52`.

## What counts as a rejection?

Each line of `decisions.jsonl` is one submission for one reviewer. The numeric task and submission identifiers
match across reviewers. The builder checks that each shared submission has the same task, worker, code,
report and hidden-test label in both exports. Neither the code nor the report goes in the ZIP.

- `strict` rejects unless the reviewer is convinced. `verdict` asks directly if the work is right.
- `gate` rejects if a separate solution from the same model confirms at least one failing case named by the reviewer.
- `primary` is Claude Haiku 5.5, with three attempts per submission. `secondary` is GLM-5.3, with one attempt on
  a smaller sample and no plain verdict.
- `pass` and `fail` refer to hidden tests. A submission that only ran too slowly has label `timeout` and sits
  outside both rates. The primary sample has 469 passes, 252 failures and 28 timeouts across 349 tasks.

Average each rule's available decisions within a submission. Keep submissions with an answer on both sides.
Each submission gets one vote. Differences in percentage points subtract the comparison rule from the gate.
For the 95% intervals, draw whole tasks with replacement 10,000 times with seed 20261223. Keep all the
paired differences within each task together. Use sorted draws 251 and 9,750, counting from one.

Against the strict rule, the gate refuses 14.6% instead of 18.1% of passing submissions. It catches 70.7%
instead of 74.9% of 248 failing submissions. Four failing submissions lack a solution in every attempt.
An attempt marked `unconfirmed` counts only in the sensitivity check. Its value says whether any available
solution confirmed a case. With those attempts included, the catch difference falls to −5.82 points and
the lower bound reaches −10.20. That misses the planned limit of a ten-point loss.

The [report](https://github.com/ALikesToCode/UntilProven/blob/07dd8a14be72a6c75443ca7171adee22d7dfcf52/study/burden-of-proof/REPORT.md)
describes the correction after the results were known, disputed labels, and other readings of the
[protocol](https://github.com/ALikesToCode/UntilProven/blob/07dd8a14be72a6c75443ca7171adee22d7dfcf52/study/burden-of-proof/PROTOCOL.md).
This recount uses the corrected records and original hidden-test labels. It cannot verify the labels themselves.

## Two exploratory comparisons

**Matched reviewers.** `matched_first_attempt` compares only the first attempt on identical submissions with
both decisions present for both reviewers. Subtract the primary gate-minus-strict difference from the
secondary one within each submission. On 106 failures that change is +13.21 points. Leave out EvalPlus
and it is +2.08 points on 48 failures, with an interval spanning zero. All three omissions are in the output.
The solver changes with the reviewer. These comparisons were chosen after the study and have no adjustment
for multiple comparisons.

**Call time and tokens.** `resources` includes timeout-only submissions and keeps attempts with complete calls
for every rule compared. On 2,234 of 2,247 primary attempts the median recorded model times were 14.4 seconds
for the gate, 9.4 for strict and 7.8 for the plain question. Each decision carries prompt plus completion tokens
and time in tenths of a second. The gate adds one solution call when needed, even if several cases use it.
A solution shared across submissions is charged once per affected attempt. The 95th percentile uses the
nearest rank. The original cost table uses each rule's own available attempts and the upper middle token
count. Here all rules use the same attempts and the median averages the middle two when needed.

This measures recorded calls only. It excludes retry delays, missing calls and sandbox time. It cannot
establish actual billing, throughput or end-to-end latency. Both exploratory comparisons reuse existing
decisions. Independent replication would require new reviews.
