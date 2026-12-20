# UntilProven without Jira

The local adapter puts the same guard on agents that work from a repository with no Jira site. Tasks are Markdown files, the store is one JSON file, and the rules are the ones the Jira app runs: the same contract, the same checks, the same verdict rule and the same gate.

It has three users.

- **A person** writes the criteria, reviews evidence and closes work, at the command line.
- **An agent** reads the contract and submits evidence, through a tool server with five tools. It has no tool that records a verdict.
- **A harness or a pipeline** asks the gate, and gets an exit code.

## Set up

Use Git and Node.js 22 or newer. If `npx untilproven demo` returned an npm 404, build from source. If you already [ran the example](../README.md#try-the-demo), start at `npm run build` in the same checkout.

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

The file name is the key. `status` is `todo`, `in-progress` or `done`. Write a task in any editor. The commands add `created` and `status-changed` dates. A file without them counts as created, and as closed if it says `done`, when the file was last changed. The app reads criteria from a list under a heading or a label such as "Acceptance criteria", "Definition of done" or "Done when", the same way the Jira app reads a description.

Commit `.untilproven/` with the code. The store, `state.json`, then shows in a pull request who accepted what.

## What a person does

| Command | What it does |
| --- | --- |
| `untilproven list` | Every task and where its proof stands |
| `untilproven show POD-1` | The contract, with each criterion's id, its evidence and the verdicts |
| `untilproven criterion POD-1 "The export has a header row" --needs test_run` | Adds a criterion. `--needs` limits it to one kind of evidence |
| `untilproven review [KEY] [--base REF]` | The evidence that waits for a verdict, with git commit/tree checks and changed test files vs `--base` |
| `untilproven verify KEY CRITERION_ID [--kind test_run\|build] [--key KEY] [--sign-key PATH] -- <cmd...>` | Runs a check command independently without persisting raw output, test names, fixtures, or command arguments |
| `untilproven pipeline-key PROJECT create\|status\|revoke` | Creates, inspects or revokes the project's pipeline receipt key |
| `untilproven receipt [--key KEY] --file PATH` | Ingests a pipeline receipt JSON using the project's pipeline key |
| `untilproven keygen --out PATH [--pub PATH] [--name NAME]` | Creates an Ed25519 signing keypair for reviewer verdicts (store private key outside the repo) |
| `untilproven accept EVIDENCE_ID [--sign-key PATH]` | Accepts one piece, optionally signing the verdict |
| `untilproven reject EVIDENCE_ID --reason "One test is not the suite." [--sign-key PATH]` | Rejects one piece. A rejection needs a reason |
| `untilproven attest POD-1 CRITERION_ID "I read the notes and the export is listed." [--sign-key PATH]` | Gives your word for a criterion. It proves the criterion when you are not the assignee |
| `untilproven move POD-1 done` | Closes the task. The command refuses while a criterion is unproven |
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

Name the tasks, or choose them with `--all`, `--closed` or `--in-progress`. `--json` prints the result as JSON.

**In a pipeline.** This step fails the build when a task was closed without proof, also when someone set `status: done` in the file by hand:

```
untilproven gate --closed
```

For stronger enforcement against a writable checkout, combine `--audit`, `--verify-git`, and `--trusted-keys PATH` (or `UNTILPROVEN_TRUSTED_KEYS`):

```
untilproven gate --closed --audit --verify-git --trusted-keys /path/outside/repo/reviewers.json
```

- `--audit` re-checks stored mechanical check results, verdict independence, and the append-only event log against direct edits to `state.json`.
- `--verify-git` fails if the git working tree has uncommitted code changes outside `.untilproven/`, or if proving `test_run`/`build` evidence names no commit, a missing commit, or a commit other than `HEAD`.
- `--trusted-keys PATH` requires every checked task to have an active contract where every criterion is proven by an independent verdict carrying a valid Ed25519 signature from `PATH`, ignoring writable `gateMode: "off"` or `requireIndependent: false` overrides in `state.json`. It refuses keyrings inside `.untilproven/`. In CI, load `PATH` from outside the untrusted branch.

**In an agent harness.** With `--hook`, the gate is built for the moment an agent wants to stop. It exits with 2 and lists the open criteria on stderr while the agent can still add evidence. When all that is left is a person's review, it exits with 0 and says that the work is not done yet. In Claude Code, a Stop hook reads exit code 2 as "do not stop" and hands stderr to the agent. In `.claude/settings.json`:

```json
{
  "hooks": {
    "Stop": [{ "hooks": [{ "type": "command", "command": "untilproven gate --in-progress --hook" }] }]
  }
}
```

Claude Code lets the agent stop after a Stop hook has held it eight times in a row with no tool call in between.

## Read access vs. authority to prove work

A coding agent legitimately needs to read the task description, acceptance criteria, rejection reasons, project notes, and repository source files so it can do the work. Reading those files is not by itself a security failure when **authority to prove work** is kept separate from **read access**:

- **Self-reported evidence is never independent proof.** Test counts, commit IDs, and pasted terminal excerpts submitted through `submit-evidence` are labelled as self-reported claims. Mechanical checks catch malformed commits, missing commits once a pipeline tracks commits, failing runner summaries in excerpts, and skipped or shrunk test counts, while `review` compares cited commits against real git state and shows changed test files against `--base`.
- **Independent execution without leaking private checks.** Run `untilproven verify` (or CI `untilproven receipt`) outside the agent's session. `verify` never persists raw stdout/stderr, private test names, fixtures, command arguments, or secrets into `state.json`, and strips `UNTILPROVEN_*` and `POD_*` environment variables before spawning the command. Without a valid project pipeline key (`--key` / `UNTILPROVEN_PIPELINE_KEY`), `verify` records `ui` evidence that still waits for review and never auto-proves as `ci`. Any dirty working tree or file/HEAD change during command execution holds the result for review instead of auto-proving.
- **Preventing forged verdicts in a writable checkout.** Use `untilproven settings PROJECT --pipeline-only on` so self-reported test runs and builds are rejected at arrival, sign reviewer/pipeline verdicts with Ed25519 (`--sign-key` / `UNTILPROVEN_SIGNING_KEY`), and enforce `untilproven gate --closed --audit --verify-git --trusted-keys PATH` in CI.

## What the local adapter cannot promise

- **A shared OS account cannot enforce privacy or isolation.** Hiding files in another folder or changing file permissions inside the same user account does not isolate an unsandboxed agent with shell access. If the agent can run shell commands as the same user, it can read any file or environment variable readable by that user, including private signing keys, pipeline keys, or local hidden test files. Keep private keys, pipeline secrets, hidden checks, and trusted keyrings in a separate CI runner, container, or OS account that the coding agent cannot read, and run verification commands isolated from real secrets.
- **Interactive terminal checks are only friction in a shared account.** Commands that decide something (`accept`, `reject`, `attest`, `start`, `criterion`, `verify`, `settings`, `pipeline-key`, `keygen`) refuse to run outside a terminal unless `UNTILPROVEN_ALLOW_NONINTERACTIVE=1` (or `POD_ALLOW_NONINTERACTIVE=1`) is set. An agent given a PTY or that variable gets past that check; cryptographic signatures verified against an external keyring (`--trusted-keys`) and CI execution are what actually prevent forgery.
- **Anyone who can write the folder can edit `state.json`.** `untilproven audit` and `gate --audit --trusted-keys` detect direct tampering (forged `checksPassed`, forged `independent`, missing events, disabled settings, altered criterion wording or evidence details after signing), and committing `.untilproven/` makes edits visible in review, but filesystem write access in a shared checkout cannot be revoked by the CLI itself.
- **No external pull-request second source.** The Jira app compares pull requests and builds with Teamwork Graph. Locally, use git checks (`review --base`, `gate --verify-git`), `verify`, and CI `receipt`.
- **No reviewing agent.** The Jira app has the Proof Verifier. Locally, a person or authenticated CI pipeline gives every verdict.
- **One file.** Every command reads the whole store. Nobody has measured it on a store with thousands of tasks.
