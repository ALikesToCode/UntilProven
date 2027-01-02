# UntilProven without Jira

The local adapter puts the same guard on agents that work from a repository with no Jira site. Tasks are Markdown files, the store is one JSON file, and the rules are the ones the Jira app runs: the same contract, the same checks, the same verdict rule and the same gate.

It has three users.

- **A person** writes the criteria, reviews evidence and closes work, at the command line.
- **An agent** reads the contract and submits evidence, through a tool server with five tools. It has no tool that records a verdict.
- **A harness or a pipeline** asks the gate, and gets an exit code.

## Set up

Use Git and Node.js 22.12 or newer. If `npx untilproven demo` returned an npm 404, build from source. If you already [ran the example](../README.md#try-the-demo), start at `npm run build` in the same checkout.

```sh
git clone https://github.com/ALikesToCode/UntilProven.git
cd UntilProven
npm ci --ignore-scripts
npm run build
node dist/local/cli.js demo
```

The fifth attempt should end with `gate: PASS. All 2 criteria are proven.` You can use `node /absolute/path/to/UntilProven/dist/local/cli.js` in place of `untilproven` in the commands below.

To make `untilproven` available in other repositories, run these commands in the checkout. Keep the checkout in place while the link is in use.

```sh
npm link
untilproven demo
```

In the repository your agents work in:

```
untilproven init
untilproven new "Export the audit log as CSV" -c "All unit tests pass" -c "Release notes are updated"
untilproven start POD-1
```

`init` creates `.untilproven/`. `new` writes `.untilproven/tasks/POD-1.md`, and `start` turns the criteria in that file into the contract. If a checkout still uses `.proof-of-done/`, `untilproven` keeps reading and writing it until you rename it to `.untilproven/`.

## Task files

```
---
status: todo
type: Task
assignee: dana
---
# Export the audit log as CSV

## Acceptance criteria

- All unit tests pass
- Release notes are updated
```

The file name is the key. Set `status` to `todo`, `in-progress` or `done`. A missing status defaults to `todo`. If the status is blank, unknown or repeated, the command names the file and stops. This keeps a typo from hiding work from `gate --closed` or `gate --in-progress`.

Write a task in any editor. The commands add `created` and `status-changed` dates. A file without them counts as created, and as closed if it says `done`, when the file was last changed. The app reads criteria from a list under a heading or a label such as "Acceptance criteria", "Definition of done" or "Done when", the same way the Jira app reads a description.

Use up to 40 distinct criteria, each 3 to 500 characters long. Exact duplicates count once. Reword lines that differ only in letter case. If a requirement falls outside these limits, `start` stops before creating a partial contract and an audit reports `task.criteria_incomplete` on an existing contract.

If you commit `.untilproven/` with the code, a pull request shows who accepted what. Everyone who can read the checkout can read the task files and `state.json`. For private records, use a store the agent cannot access.

## What a person does

| Command | What it does |
| --- | --- |
| `untilproven list` | Every task and where its proof stands |
| `untilproven show POD-1` | The contract, with each criterion's id, its evidence and the verdicts |
| `untilproven criterion POD-1 "The export has a header row" --needs test_run` | Adds a criterion. `--needs` limits it to one kind of evidence |
| `untilproven criterion POD-1 "The export includes tax" --replace ID` | Replaces a criterion and keeps its evidence kind unless you give `--needs`. The new wording needs fresh proof |
| `untilproven criterion POD-1 --retire ID` | Retires a requirement while keeping its history. Remove the corresponding line from the task file first |
| `untilproven review [KEY] [--base REF]` | The evidence that waits for a verdict, with git commit/tree checks and changed test files vs `--base` |
| `untilproven isolate --allow PATH [--allow PATH] [--commit SHA] -- <cmd...>` | Runs a command offline against selected committed files on Linux. Returns JSON without changing the store |
| `untilproven challenge --allow PATH [--commit SHA] --expect FILE --solution PATH=FILE -- <cmd...>` | Tests a reviewer's objection the same way. Exit 0 when the work fails the case and a separate solution passes it |
| `untilproven verify KEY CRITERION_ID [--kind test_run\|build] [--key KEY] [--sign-key PATH] -- <cmd...>` | Runs a check command independently without persisting raw output, test names, fixtures, or command arguments |
| `untilproven pipeline-key PROJECT create\|status\|revoke` | Creates, inspects or revokes the project's pipeline receipt key |
| `untilproven receipt [--key KEY] --file PATH` | Ingests a pipeline receipt JSON using the project's pipeline key |
| `untilproven keygen --out PATH [--pub PATH] [--name NAME]` | Creates an Ed25519 signing keypair for reviewer verdicts (store private key outside the repo) |
| `untilproven accept EVIDENCE_ID [--sign-key PATH]` | Accepts one piece, optionally signing the verdict |
| `untilproven reject EVIDENCE_ID --reason "One test is not the suite." [--sign-key PATH]` | Rejects one piece. A rejection needs a reason |
| `untilproven attest POD-1 CRITERION_ID "I read the notes and the export is listed." [--sign-key PATH]` | Gives your word for a criterion. It proves the criterion when you are not the assignee |
| `untilproven move POD-1 done` | Closes the task under the project's gate policy |
| `untilproven move POD-1 done --audit` | Checks the task file and proof history before changing the status |
| `untilproven settings POD --gate off` | Changes what the project enforces. Also `--independent on\|off`, `--require-contract on\|off`, `--pipeline-only on\|off`, `--pipeline-proves on\|off` |
| `untilproven audit [KEY...] [--base REF] [--verify-git] [--trusted-keys PATH]` | Audits store integrity, task criteria drift, git commits, and trusted signatures |
| `untilproven meter POD` | Whether the project is climbing, busy or stalled |

The command takes your name from `--as`, then from `UNTILPROVEN_USER` (or `POD_USER`), then from your login name. To keep the store outside the checkout, pass `--dir PATH` or set `UNTILPROVEN_DIR`.

## Connect an agent

The tool server speaks the Model Context Protocol over stdio. In Claude Code, from the repository the agent works in:

```
claude mcp add untilproven -- untilproven mcp
```

Any other MCP client starts the same command, `untilproven mcp`. Then give the agent the skill in [skills/untilproven](../skills/untilproven/SKILL.md).

The server offers `get-context-pack`, `get-done-contract`, `start-done-contract`, `submit-evidence` and `list-unproven-work`. Evidence is recorded under the name of the person who started the server.

## Hold the gate

`untilproven gate` answers with an exit code.

| Exit code | Meaning |
| --- | --- |
| 0 | Every task that was asked about passes the gate |
| 1 | At least one does not, and the output says what is missing |
| 2 | The command could not tell: a wrong key, an unreadable store |

Give the gate the task keys you expect, or use one filter (`--all`, `--closed` or `--in-progress`). `--json` prints the result as JSON. The plain `untilproven gate --closed` checks project policy for tasks marked done. It can pass when no tasks are closed.

For a release, keep the expected keys in a reviewer-controlled job. A change to a task's status then cannot take it out of the check. To check the entire store, use `gate --all --audit`. It also reports contracts whose task files are missing.

```sh
untilproven gate POD-1 --audit --verify-git --trusted-keys "$HOME/.config/untilproven/reviewers.json"
```

- `--audit` checks evidence, decisions and settings against the events in the store. It also compares the task file with the active contract. `untilproven audit POD-1 --base origin/main` also lists changed test files.
- `--verify-git` requires a clean Git checkout apart from store changes. Test runs and builds that prove a criterion must cite a commit that resolves to `HEAD`. Signing a run on edited files cannot satisfy this check. Run it again on the clean commit and sign the new result.
- `--trusted-keys` requires an independent, signed approval for every active criterion, even when project settings allow self-review or turn off the gate. At least one of those approvals must cover the current set of criteria. Removing a requirement after review can therefore require fresh approval. The gate refuses keyrings inside the store or the Git checkout. Protect the external keyring from edits.

Both `--audit` and `--trusted-keys` block a task if a requirement in the file has no active match. This includes tasks whose contract was never started and requirements someone retired earlier. They also block a task if a requirement imported from the file disappears or changes wording. Case matters. Extra spaces and checkbox marks do not. You can still keep additional criteria in the contract alone.

If the gate reports `task.criteria_drift`, check the file first. Restore accidental edits. For an intended change, run `untilproven show POD-1` and copy the old criterion ID. Use `criterion` with the new wording and `--replace ID`, or `--retire ID` if the requirement no longer applies. Add new requirements with `criterion` alone. Review fresh evidence and run the gate again.

Any of these options makes an empty selection an error. You can pass the same three options to `move POD-1 done` to check before closing. A failed check leaves the status unchanged. `UNTILPROVEN_TRUSTED_KEYS` supplies the keyring path for the gate, audit and move to done. It still lets you reopen a task that needs another review. `show` displays the recorded decisions and signature labels.

**In an agent harness.** The default `--hook` exits with 2 and lists missing evidence on stderr. It lets the agent stop when only a person's review or attestation remains. An explicit integrity check that fails also returns 2. For a release decision, omit `--hook` entirely. The command rejects `--hook=false` as a usage error. A Claude Code Stop hook in `.claude/settings.json` can ask about work in progress.

```json
{
  "hooks": {
    "Stop": [{ "hooks": [{ "type": "command", "command": "untilproven gate --in-progress --hook" }] }]
  }
}
```

Claude Code lets the agent stop after a Stop hook has held it eight times in a row with no tool call in between.

## What an agent can read

An agent can use the five tools to read the task, see the criteria and rejection reasons, and submit evidence. It has no tool to accept a claim. Its shell may have much wider access. An agent running under your OS account can read the same files and edit anything you can edit. A second directory, a terminal prompt or a different `--as` name cannot separate those permissions.

Give the agent the requirements and useful feedback. Keep hidden tests, expected answers and credentials in a separate account or isolated CI job. Treat a copied log or a claimed pass count as a lead to check. Review changed tests with `untilproven review POD-1 --base origin/main` before relying on a result.

## Keep private assertions outside the program

Use a separate reviewer account or CI runner with a trusted copy of UntilProven. On Linux, `isolate` needs Git and Bubblewrap at `/usr/bin/git` and `/usr/bin/bwrap`, with user namespaces enabled. Bubblewrap must support `--ro-bind-data`, `--json-status-fd` and `--disable-userns`. It stops if isolation fails. You can try it without a task or store.

```sh
untilproven isolate --allow README.md -- wc -l README.md
```

Each `--allow` names a file or directory relative to the repository root. The command reads regular files from Git HEAD under `/work`. Local edits and untracked files stay out. The selection rejects hidden entries, links, submodules and common key filenames. Check the contents yourself before sharing a directory. Set `--commit` to the full revision you reviewed to refuse a different HEAD.

UntilProven pipes each selected file directly from the Git snapshot to Bubblewrap. The child sees read-only source, system tools in `/usr/bin`, system libraries and `/usr/share/nodejs` when present. It gets a fresh environment, a private temporary directory and no external network. It receives the arguments you pass. Keep expected answers, keys and private tests outside the selection and arguments. Other processes running under your account retain their usual permissions. Use a dedicated runner for untrusted work that needs stronger resource limits or a separate kernel.

For example, suppose `app.cjs` adds two numbers. Save this test on the reviewer machine outside the proposed checkout. Only the two inputs reach the program. The reviewer compares the answer, so a program that prints a passing test count fails this check.

```js
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';

test('adds two numbers', () => {
  const { REVIEW_CLI, REVIEW_COMMIT } = process.env;
  assert.ok(REVIEW_CLI && REVIEW_COMMIT);
  const output = execFileSync(REVIEW_CLI, [
    'isolate', '--commit', REVIEW_COMMIT, '--allow', 'app.cjs',
    '--', 'node', 'app.cjs', '8', '5',
  ], { encoding: 'utf8' });
  const result = JSON.parse(output);
  assert.equal(result.commit, REVIEW_COMMIT);
  assert.equal(result.exitCode, 0);
  assert.equal(result.stdout.trim(), '13');
});
```

Set `REVIEW_CLI` to the trusted executable's absolute path and `REVIEW_COMMIT` to the expected commit from the review. Run the test with `verify` as shown below. Its assertions decide whether the output is right. Keep the test runner and its logs private.

```sh
untilproven verify POD-1 CRITERION_ID --kind test_run -- node --test --test-reporter=tap /checks/add.test.mjs
```

`isolate` prints one JSON object containing `commit`, `exitCode`, `stdout` and `stderr`. Treat these streams as untrusted data. The command exits 0 on success, 1 for a failed program and 2 for a setup or execution error. The limits are 4096 files, 32 MiB of source, 64 MiB of temporary space, 60 seconds and 1 MiB across both output streams. Select fewer files if the runner reaches its open file limit. A successful exit records no approval.

## Check an objection before it holds up the work

A reviewer who has to be convinced also turns correct work away. With `challenge` an objection counts only when a run shows the mistake. The reviewer brings the output the task requires for one command, and a separate solution to the task.

Write that solution in a fresh context, from the task text alone. Whoever writes it must not have seen the work, or it repeats the work's reading of the task.

```sh
untilproven challenge --commit "$REVIEW_COMMIT" --allow app.cjs \
  --expect /checks/expected.txt --solution app.cjs=/checks/own-app.cjs -- node app.cjs 8 5
```

The command runs in the same offline sandbox as `isolate`, with the same limits. It runs on the committed files first and then with your solution in the place of `app.cjs`. Each solution file keeps its own executable bit.

| The work | Your solution | Answer |
| --- | --- | --- |
| Prints the expected output | Doesn't run | Exit 1. The case shows no mistake |
| Prints something else, fails, or breaks a limit | Prints the expected output | Exit 0. The objection is confirmed |
| Prints something else, fails, or breaks a limit | Doesn't print it either | Exit 1. Check the expected output |

It prints one JSON object with `confirmed`, a `reason`, the commit and both runs, and it changes no store. A person decides what follows. To hold the work up, copy the reason:

```sh
untilproven reject EVIDENCE_ID --reason "The command \"node app.cjs 8 5\" should print \"13\". The work prints \"85\"."
```

The agent can read the reason, so use a case you can give away. Spaces and tabs at the end of a line and empty lines at the end don't count. Any other character does, also an invisible one such as a non-breaking space. Only UTF-8 text can match, so a run that prints anything else has the `stdout` `null` and counts as wrong. To check a picture or an archive, print a checksum with `sh -c 'node app.cjs > /tmp/out && sha256sum < /tmp/out'`. To check an exit code, print it with `sh -c 'node app.cjs; echo "exit $?"'`. Pick cases that don't depend on the time or on chance, and stop after three per piece of evidence.

This needs work you can run on an input whose result the task settles. It says nothing about a layout, a refactoring or a migration. Your solution can also share your own misreading of the task. A committed file that you select and don't replace runs beside your solution too, so select as few as the command needs.

The [study of refusals](../study/burden-of-proof/REPORT.md) measured this step with a model as the reviewer. The separate solution dropped 80 of 187 wrong cases and kept 399 of 410 right ones. The other 107 wrong cases passed. There, one model wrote both the case and the solution, and it can misread a task twice in the same way. Taken as a whole, the gate did no better than asking the same model plainly whether the work is right. What `challenge` adds is an objection that anybody can run again.

## Run an independent check

Use a trusted copy of the CLI. Choose the command and the tests outside the proposed change. Replace `CRITERION_ID` with the id from `show`. This example assumes a Node test suite in the reviewer's environment.

```sh
untilproven show POD-1
untilproven verify POD-1 CRITERION_ID --kind test_run -- node --test --test-reporter=tap /checks/export.test.mjs
```

A local pass waits for another reviewer. Exit 0 from `verify` means the evidence passed its checks. It can still be waiting for approval. The verifier stores counts, exit status and revision information. It leaves command arguments, test names and raw output out of the shared store. Keep secrets out of URLs, summaries and receipt fields, which readers can see.

For pipeline results, enable `untilproven settings POD --pipeline-only on` to reject self-reported tests and builds. A project owner can create the receipt key with `untilproven pipeline-key POD create`. Store the result as `UNTILPROVEN_PIPELINE_KEY` in the trusted job. A noninteractive job using `verify` also needs `UNTILPROVEN_ALLOW_NONINTERACTIVE=1`.

`verify` compares Git before and after the command. It discards the result if HEAD changes. A run on edited files stays in the history for review. It cannot change the pipeline result for a commit or set the expected test count.

Use a full checkout for `verify` and `--verify-git`. Both stop when a tracked path outside the store has the [assume-unchanged or skip-worktree flag](https://git-scm.com/docs/git-ls-files). These flags can hide edits from Git status. UntilProven leaves the index flags alone.

On a clean checkout, a drop in passing tests holds the result for review. If a person accepts the smaller suite, its count becomes the new minimum for that criterion. A higher count reported since that run raises the minimum again. Rejecting an incorrect count removes it from the comparison. A retry or an automatic decision cannot lower the minimum.

When the full suite passes again on the same commit, the pipeline takes the earlier drop out of the review queue. A failed pipeline rerun on the same revision retires the earlier pipeline pass for that criterion and evidence kind. A fresh signed pass can restore proof.

If the task, contract, evidence, verdicts, project settings or pipeline key change during a check, `verify` discards the result. Review the changes before running the check again. Updates to other tasks can proceed.

If a separate runner already did the work, `untilproven receipt --file result.json` imports its result. For tests, supply `issue`, `commit`, `passed` and `failed`. For a build, supply `issue`, `commit`, `kind` set to `build` and `status`. Check that the runner produced the file.

Send `passed` and `failed` together. Counts must be whole numbers from 0 to 10,000,000. Omit optional fields you don't have. An invalid count, status format or exit code stops the import without changing the recorded proof.

If you include `status` with test counts, use the job's final result. A cancelled job can report passing tests before it stops. UntilProven requires a passing status such as `success` or `passed` when present. A nonzero `exitCode` fails a test run or build even if its other fields indicate success.

Give each execution a unique `run`, including the attempt number when a job runs again. Use a string of up to 64 characters or a non-negative safe integer. Resend the same receipt for a delivery retry. This keeps old results from reopening a recovered run or clearing a review hold. Without a run ID, identical counts can also mean a fresh run.

## Sign a review

On a reviewer account, create the key once. Choose two different, unused paths outside the checkout and the store. Keep the private file away from the agent and any untrusted test process. Give the release job a protected copy of the public keyring. Use a separate key per project.

```sh
untilproven keygen --out "$HOME/.config/untilproven/reviewer.key" --pub "$HOME/.config/untilproven/reviewers.json"
untilproven review POD-1
```

Check the evidence first. Replace `EVIDENCE_ID` with the id you reviewed. Run the gate after every required approval is in.

```sh
untilproven accept EVIDENCE_ID --sign-key "$HOME/.config/untilproven/reviewer.key"
untilproven gate POD-1 --audit --verify-git --trusted-keys "$HOME/.config/untilproven/reviewers.json"
```

A trusted job can sign its own verdicts with `UNTILPROVEN_SIGNING_KEY`. If the tests run code supplied by the agent, separate execution from signing. Run the tests without credentials and import the trusted runner's receipt in the signing job. The verifier strips `POD_*` and `UNTILPROVEN_*` from its child environment. Other environment variables and files readable by that user remain accessible.

## What the local adapter cannot promise

- **Test quality.** A program can print a plausible summary. A passing suite can miss the bug. Check the test selection, assertions and skipped cases.
- **A permanent record.** A signature authenticates one decision, the evidence and the criteria recorded at review time. The strict gate requires the v2 format. Earlier experimental signatures lack the reviewed set of criteria. Someone who controls the whole store can restore an older copy. Keep the expected task list, contract and latest records under separate control.
- **Continuous file monitoring.** Git snapshots can miss temporary edits reverted before the command exits, ignored files and dependencies outside the checkout.
- **Jira integrations.** The local adapter has no Teamwork Graph or Rovo reviewer. A person or authenticated pipeline can approve evidence.
- **Large projects.** The adapter reads one JSON store. Performance on thousands of tasks remains unmeasured.
