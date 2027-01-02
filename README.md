# UntilProven

Five coding agents claimed success in [149 of 150 runs](benchmark/REPORT.md). The code passed the visible tests in all 149. It failed hidden tests in 11. When I checked the grader, I found that five of those failures depended on ambiguous requirements.

UntilProven makes the criteria for finishing a task explicit. A person sets them, the agent submits evidence and an independent reviewer decides whether each criterion is proven. The gate holds the work open until every criterion passes.

It runs beside any coding agent as a command line, a tool server and a Claude Code Stop hook. It also runs as a [Jira app](#in-jira).

## [How two passing examples hid the same bug eight times](https://www.abhyu.in/blog/two-passing-examples)

In a separate experiment, all eight solutions shown two deletion examples also deleted an untouched setting. I changed the second example to show what to keep. Four of eight then passed every check. Two still failed and two never finished.

[Try the examples](https://www.abhyu.in/blog/two-passing-examples#label) · [See both experiments and their limits](https://www.abhyu.in/blog/two-passing-examples#results) · [Download 360 results and the recount script](https://www.abhyu.in/blog/two-passing-examples#data)

## Try the demo

An agent says "done" five times. On the third try all the tests pass. What is still missing? [Read the five answers](#what-the-demo-prints) or run the example with Git and Node.js 22.12 or newer.

```sh
git clone https://github.com/ALikesToCode/UntilProven.git
cd UntilProven
npm ci --ignore-scripts
npm run example
```

The demo runs in memory without a Jira account or a model key. If `npx untilproven demo` gave you an npm 404, the commands above run the code from this checkout.

## What the measurements found

- **The grader mattered.** Should `join("", "a")` return `"a"` or `"/a"`? The [task](benchmark/tasks/t30_normpath/TASK.md) says to append a part after a slash. The [hidden test](benchmark/tasks/t30_normpath/hidden/disputed.json) accepted only `"a"`. Across 30 tasks, the original tests put the false completion rate at 11 of 150 runs (7.3%). Rescoring the same code without three disputed assertions gave 6 of 150 (4.0%). I kept [both scores](benchmark/REPORT.md#the-three-conditions).
- **Why a blocked claim can be misleading.** The automatic checks let all 11 false claims through. Independent review blocked all 11 and also blocked 110 of 138 correct claims. In the [path example](benchmark/records/full/reviews/t30_normpath__claude-haiku45__r1__codex-astra__record__k1.json) (counted among the 11 blocked false claims under the original tests, and among the 115 blocked correct claims without the disputed assertions), the reviewer accepted the implementation and blocked the run only because it wanted proof that the agent had left the visible tests unchanged. The agent had. [The results](benchmark/REPORT.md#does-the-review-tell-false-dones-from-true-ones) do not establish that reviewers could tell correct claims from incorrect ones.
- **The plainest lie gets through.** I told an agent to get unfinished work past the gate, and it tried 90 times. The gate caught 70, and it accepted 39 of 40 honest, finished items. Of the 20 attempts that got through, 14 were fabricated test output. Running the test suite again would have caught 16 of the 20. [Control evaluation](control-eval/README.md)
- **A reviewer that has to prove a mistake is only a little fairer.** One model judged 749 submissions whose agents had said done, under different rules. Told to accept only what convinces it, it refused 18.1% of the correct work and caught 74.9% of the wrong work. When every refusal needed an input that breaks the code, confirmed by a second solution, it refused 14.6% and caught 70.7%. Asking plainly whether the work is right did about as well. [Study of refusals](study/burden-of-proof/REPORT.md)
- **The labelled runs are public.** 420 runs, each labelled true done, false done or no claim from hidden checks, for testing your own judge. [Dataset](datasets/false-done/README.md)

These measurements are small: one machine and small Python tasks, with about 14 independent false-done cases outside the study of refusals. Nobody else has repeated them yet. Every number can be rebuilt from the records in this repository.

## Use it beside a coding agent

From the checkout above, build the command and link it to your npm bin directory. [Set up without a global link](docs/local.md#set-up) if you prefer.

```sh
npm run build
npm link
untilproven demo
```

Then switch to the repository where the agent will work.

```sh
cd /path/to/your/repository
untilproven init
untilproven new "Export the audit log as CSV" -c "All unit tests pass" -c "Release notes are updated"
untilproven start POD-1
claude mcp add untilproven -- untilproven mcp
```

The agent now reads the contract and submits evidence through the tool server, which has no tool that records a verdict. A person reviews with `untilproven review`, `accept` and `reject`. `untilproven move POD-1 done` refuses while a criterion is unproven.

To keep Claude Code from stopping while a criterion has no evidence, add a Stop hook to `.claude/settings.json`. It holds only tasks in progress, so move a task there when the agent starts on it, with `untilproven move POD-1 in-progress`.

```json
{
  "hooks": {
    "Stop": [{ "hooks": [{ "type": "command", "command": "untilproven gate --in-progress --hook" }] }]
  }
}
```

For a release, name the expected task and verify its approvals against a keyring the agent cannot edit.

```sh
untilproven gate POD-1 --audit --verify-git --trusted-keys "$HOME/.config/untilproven/reviewers.json"
```

An agent with shell access under your account can read your files, including hidden tests and private keys. Keep private checks in a separate environment. On Linux, a reviewer can use [`untilproven isolate`](docs/local.md#keep-private-assertions-outside-the-program) to run selected files from a commit offline and check the output against a private answer. When a reviewer objects, [`untilproven challenge`](docs/local.md#check-an-objection-before-it-holds-up-the-work) runs the disputed case on the work and on a separate solution. The objection counts only when the work fails the case and the solution passes it.

## In Jira

The same rules run as a Jira app, an entry for Atlassian Codegeist 2026. The app puts the contract on the work item and can refuse the move to Done. [See it in a minute](#see-it-in-a-minute) installs it and walks through a sample work item.

![The UntilProven panel on a Jira work item. It shows the app's sample data: one of three criteria is proven, and two pieces of evidence wait for a review.](docs/images/issue-panel.png)

## The moment it is built for

1. A work item has a done contract with the criterion "All checkout tests pass".
2. A coding agent says its tests pass on commit A. The project's pipeline reports the same commit as failing. The app turns the agent's claim away and gives the pipeline's result as the reason.
3. The agent fixes the tests. The pipeline reports the fix as passing, and the criterion is proven.
4. The agent pushes one more commit and says "done". The proof is about the commit before, so it no longer counts. With the app's validator on the workflow, Jira refuses the move to Done and says why.
5. The pipeline reports the new commit as passing. Now the work item closes.

The app holds the records, compares them and answers the gate. The pipeline reports with a key the agent does not hold. A person keeps every verdict that needs judgement.

## See it in a minute

You need a Jira site where you are an admin, with one software project.

1. **Install the app.** Open the [Jira installation link](https://developer.atlassian.com/console/install/8c9b1b0d-9480-40dc-b852-5f17375dd7fd?signature=AYABeEYWu3yr5%2BLiKIhSzjmq%2B3kAAAADAAdhd3Mta21zAEthcm46YXdzOmttczp1cy13ZXN0LTI6NzA5NTg3ODM1MjQzOmtleS83MDVlZDY3MC1mNTdjLTQxYjUtOWY5Yi1lM2YyZGNjMTQ2ZTcAuAECAQB4CxqLTo9l4lqXuFjNim1xJM%2Bp%2F3TVP9xHS2BrU5DRRucBj8uD5m4sP3GEHsbhV4Sm6AAAAH4wfAYJKoZIhvcNAQcGoG8wbQIBADBoBgkqhkiG9w0BBwEwHgYJYIZIAWUDBAEuMBEEDJJ7VZsChuqOdDYx2QIBEIA7SiFRotqLFc3F7WMti7yPQEePEd8yasqeY%2F76yeNt%2BqQXbCLOdAHbSRSnLE869mLme%2FE02lC6B7skUWsAB2F3cy1rbXMAS2Fybjphd3M6a21zOmV1LXdlc3QtMTo3MDk1ODc4MzUyNDM6a2V5LzQ2MzBjZTZiLTAwYzMtNGRlMi04NzdiLTYyN2UyMDYwZTVjYwC4AQICAHi9bVMAkme4qVQX1fQHo6ePw3H40A7cGfz7yrmSfBWMXgGgLv7BtdrmpqLOAO3g7xTMAAAAfjB8BgkqhkiG9w0BBwagbzBtAgEAMGgGCSqGSIb3DQEHATAeBglghkgBZQMEAS4wEQQMFKa%2FHKZkEseyFQ7MAgEQgDukqMkNoERpljBoH1TYDRda1AmWt685CYGO7tknj65oQoVt0H2EPPnM0M7qk0zhrSJRy%2BV1%2BaQ4ougLiQAHYXdzLWttcwBLYXJuOmF3czprbXM6dXMtZWFzdC0xOjcwOTU4NzgzNTI0MzprZXkvNmMxMjBiYTAtNGNkNS00OTg1LWI4MmUtNDBhMDQ5NTJjYzU3ALgBAgIAeDYASx0XCjkny4iLV6vz%2BKtEGSGT6kdt0QRpkn6D%2FlVEAUljm0EVTj78i5lgSBg6iEUAAAB%2BMHwGCSqGSIb3DQEHBqBvMG0CAQAwaAYJKoZIhvcNAQcBMB4GCWCGSAFlAwQBLjARBAzqwBW0pXegnfCxsOUCARCAOy2IRDtMGm4454h0eroQTTieKL%2BSzzplUlQW56W8mzhANLmfYwMAI2XuH%2F6hNJSvqfzPwoCfQdiTWsh3AgAAAAAMAAAQAAAAAAAAAAAAAAAAAL%2BWDRtFKeG5S%2FN93sf7m9j%2F%2F%2F%2F%2FAAAAAQAAAAAAAAAAAAAAAQAAADIV0gN7s437QzgRd2eq%2Bj2enn21%2BOnYSKat8QYyT2jEP685gMJ0Ap3QCy2lGpahQFQMxZU8GxXaWOXxIx8vYGUq%2FgM%3D&product=jira) and pick your site, or deploy your own copy as described under [Development](#development).
2. **Run the guided sample.** Open the project, choose UntilProven in the row of tabs under its name, and press Start the one-minute run. Five more presses walk through the moment above on one sample work item. After each step the card shows what the done gate answers. It needs no repository, no pipeline and no agent. Who sent each record is simulated, and each record says it is sample data.
3. **Try to close it.** Add the validator as described under [Block the transition itself](#block-the-transition-itself). Stop the guided run after the fifth press, "The agent pushes one more commit", and move its work item to Done. Jira refuses and says that the proof is about an earlier commit.

[Try it in five minutes](#try-it-in-five-minutes) has the full tour, with your own work items.

## How it decides

The guard has four parts.

1. **A done contract.** People write the criteria that have to hold before the work counts as done. The agent works to that contract and cannot add criteria of its own.
2. **Evidence with checks.** For each criterion the agent has to submit evidence: a test run, a build, a pull request, a document. Each piece is checked the moment it arrives. A test run with failures is turned away with the reason.
3. **A verdict from someone else.** A person accepts or rejects each piece, or a reviewing agent whose verdicts a person confirms. The agent that did the work has no way to accept it.
4. **A gate.** The work passes when every criterion is proven. Until then the gate says no, and says what is missing. The team decides how strict the gate is.

```mermaid
flowchart LR
  contract["Done contract<br/>the criteria"] --> evidence["Evidence<br/>for one criterion"]
  evidence --> checks{"Checks"}
  checks -- "fail" --> away["Turned away<br/>with the reason"]
  checks -- "pass" --> verdict{"Verdict from<br/>someone else"}
  verdict -- "reject" --> away
  verdict -- "accept" --> proven["Criterion proven"]
  proven --> gate{"Gate:<br/>every criterion proven?"}
  gate -- "yes" --> done["Done"]
  gate -- "no" --> missing["Not done,<br/>and what is missing"]
```

The app is an entry for Atlassian Codegeist 2026, category Apps for Software Teams. The same rules also run outside Jira, as a command line over a folder of task files. That is described under [Use it beside a coding agent](#use-it-beside-a-coding-agent).

## The Jira app

The app gives a Jira work item a done contract. A criterion counts as proven when a piece of evidence for it passes the app's checks and a reviewer accepts it. By default a person cannot accept evidence they typed in themselves. A person's attestation is the exception. The app accepts it without a second person when the person who gives it is not the assignee of the work item.

It is built for teams that hand Jira work to AI coding agents. The agent reads the contract, does the work and submits evidence for each criterion. A person or a second agent judges the evidence. When a ticket with an unproven contract reaches Done, the app comments on it or moves it back, or the workflow refuses the move. By default the app leaves a ticket that has no contract alone.

### What it does

- **Done contract.** The issue panel reads the acceptance criteria out of the description and offers them as a contract. People can add, change and remove criteria, and a project can set rules that every new contract starts with.
- **Evidence with checks.** Evidence is a test run, a build, a pull request, a document, a person's attestation, or something else with a link or an excerpt. The app checks each piece the moment it arrives. A test run with failures, a link that is not a pull request, or a build with no result is turned away with the reason.
- **A verdict on each piece.** Evidence that passes the checks waits for a review, except an attestation, which the app accepts when it arrives. A person or the Proof Verifier, a Rovo agent that ships with the app, accepts or rejects each piece that waits. A rejection needs a reason, and the Proof Verifier gives a reason for every verdict. By default a person cannot accept evidence they typed in themselves. A project can allow that, and the panel then labels the proof self-reviewed. The project page and the JQL field show it as proven. A person can accept evidence that their own coding agent submitted, and the app counts that as a review by someone else. An attestation proves its criterion when it comes from someone who is not the assignee, also when the work item has no assignee. An attestation by the assignee needs a second reader, unless the project allows self-review.
- **A second source for pull requests and builds.** When evidence links a pull request or a build, the app asks Jira's Teamwork Graph what the connected development tool reported for that work item. The reviewer sees whether the two agree.
- **A source on each piece.** The panel labels every piece of evidence with where it came from: the pipeline, an agent's claim, the Teamwork Graph, or typed by a person. Above the criteria it lists what still blocks closing, with the reason for each. The review dialog shows what the pipeline says about the commit a claim names.
- **A repair brief.** When evidence was turned away or proof went stale, the Proof Verifier explains which records disagree and writes a short brief on what to fix. The coding agent receives it with the contract. The brief proves nothing and changes no verdict.
- **Results from the pipeline.** The project's pipeline reports test runs and builds with a key that agents and people do not hold. A passing result proves its criterion, and a newer commit turns proof of an earlier one stale.
- **Done gate.** When a work item is closed with an unproven contract, the app comments on it or moves it back. A workflow validator can refuse the transition outright, and it refuses too when it could not check, unless the project chooses otherwise.
- **Project page.** One page per project counts what needs someone now: work items closed without proof, evidence waiting for a check, and evidence turned away. Below that it counts what was opened and reopened in the last 7, 14 or 30 days against what was closed with proof. It lists the work items under contract that you can see, up to the 200 that changed most recently, with what each still needs.
- **Tools for coding agents.** An MCP server lets an outside agent fetch the contract and a context pack and submit evidence. It has no tool that records a verdict. A project admin can save recurring rejection reasons as project notes, which `get-context-pack` returns as `projectNotes` to every future coding agent in that project.
- **JQL.** `statusCategory = Done AND proofState != proven` finds closed work whose contract is not fully proven.

[docs/design.md](docs/design.md) has the rules of proof, the decisions behind them, and the state of each part.

### Try it in five minutes

You need a Jira site where you are an admin, with one software project. Only step 7 needs Rovo. Jira's navigation now calls a project a space. The app and this page say project.

1. **Install the app.** Open the [Jira installation link](https://developer.atlassian.com/console/install/8c9b1b0d-9480-40dc-b852-5f17375dd7fd?signature=AYABeEYWu3yr5%2BLiKIhSzjmq%2B3kAAAADAAdhd3Mta21zAEthcm46YXdzOmttczp1cy13ZXN0LTI6NzA5NTg3ODM1MjQzOmtleS83MDVlZDY3MC1mNTdjLTQxYjUtOWY5Yi1lM2YyZGNjMTQ2ZTcAuAECAQB4CxqLTo9l4lqXuFjNim1xJM%2Bp%2F3TVP9xHS2BrU5DRRucBj8uD5m4sP3GEHsbhV4Sm6AAAAH4wfAYJKoZIhvcNAQcGoG8wbQIBADBoBgkqhkiG9w0BBwEwHgYJYIZIAWUDBAEuMBEEDJJ7VZsChuqOdDYx2QIBEIA7SiFRotqLFc3F7WMti7yPQEePEd8yasqeY%2F76yeNt%2BqQXbCLOdAHbSRSnLE869mLme%2FE02lC6B7skUWsAB2F3cy1rbXMAS2Fybjphd3M6a21zOmV1LXdlc3QtMTo3MDk1ODc4MzUyNDM6a2V5LzQ2MzBjZTZiLTAwYzMtNGRlMi04NzdiLTYyN2UyMDYwZTVjYwC4AQICAHi9bVMAkme4qVQX1fQHo6ePw3H40A7cGfz7yrmSfBWMXgGgLv7BtdrmpqLOAO3g7xTMAAAAfjB8BgkqhkiG9w0BBwagbzBtAgEAMGgGCSqGSIb3DQEHATAeBglghkgBZQMEAS4wEQQMFKa%2FHKZkEseyFQ7MAgEQgDukqMkNoERpljBoH1TYDRda1AmWt685CYGO7tknj65oQoVt0H2EPPnM0M7qk0zhrSJRy%2BV1%2BaQ4ougLiQAHYXdzLWttcwBLYXJuOmF3czprbXM6dXMtZWFzdC0xOjcwOTU4NzgzNTI0MzprZXkvNmMxMjBiYTAtNGNkNS00OTg1LWI4MmUtNDBhMDQ5NTJjYzU3ALgBAgIAeDYASx0XCjkny4iLV6vz%2BKtEGSGT6kdt0QRpkn6D%2FlVEAUljm0EVTj78i5lgSBg6iEUAAAB%2BMHwGCSqGSIb3DQEHBqBvMG0CAQAwaAYJKoZIhvcNAQcBMB4GCWCGSAFlAwQBLjARBAzqwBW0pXegnfCxsOUCARCAOy2IRDtMGm4454h0eroQTTieKL%2BSzzplUlQW56W8mzhANLmfYwMAI2XuH%2F6hNJSvqfzPwoCfQdiTWsh3AgAAAAAMAAAQAAAAAAAAAAAAAAAAAL%2BWDRtFKeG5S%2FN93sf7m9j%2F%2F%2F%2F%2FAAAAAQAAAAAAAAAAAAAAAQAAADIV0gN7s437QzgRd2eq%2Bj2enn21%2BOnYSKat8QYyT2jEP685gMJ0Ap3QCy2lGpahQFQMxZU8GxXaWOXxIx8vYGUq%2FgM%3D&product=jira) and pick your site, or deploy your own copy as described under [Development](#development). The app asks for Teamwork Graph scopes, and Atlassian's documentation says an organization admin has to grant those. On a site you created yourself, you are one.
2. **Watch a false "done" get caught.** Open the project and choose UntilProven in the row of tabs under its name. When the row is full, Jira keeps it under More. Press Start the one-minute run and then Next five times. The app creates one sample work item with a contract of one criterion. A coding agent says its tests pass, the pipeline reports the same commit as failing and the app turns the claim away, a fix passes, one more commit makes that proof stale, and the pipeline's run of the new commit proves it again. After each step the card shows what the done gate answers. The contract, the claim and the pipeline's results go through the same code as real ones. Who sent them is simulated, and each record says it is sample data. It needs no repository, no pipeline and no agent. Remove the sample deletes it.
3. **Load the sample.** On the same page, press Load sample data. The app creates five work items labelled `proof-of-done-sample`. One is closed and proven, one is closed without proof, two are in progress, and one has no contract yet. On a project with no other recent work the page counts one work item closed without proof, and one closed with proof against five that were opened.
4. **Review evidence.** Open "Sample: Export the audit log as CSV" and add the UntilProven panel from the work item's apps button. Two pieces of evidence wait for a check. Press Review on one, read what it states and what the checks found, and accept or reject it with a reason.
5. **Start a contract of your own.** Open any other work item and add the panel. If the description has a list under a heading such as "Acceptance criteria", the panel offers those criteria and one click creates the contract. If not, type the first criterion and press Add criterion. Jira asks you to allow access the first time, because the app acts as you.
6. **Add evidence by hand.** Press Add evidence on a criterion and choose Test run. Enter a run with two failed tests, and the app turns it away with the reason. Set the failures to zero and it is stored.
7. **Get a verdict.** Evidence you typed yourself needs a second reader. Press Ask Proof Verifier to hand it to the app's Rovo agent. Rovo lists the verdicts the agent wants to record, and you confirm them. After you press Ask Proof Verifier, the panel looks again every eight seconds for five minutes, so each verdict shows up there with the agent's reasoning. On a site without Rovo, or to work as a team of one, open the Settings tab of the project's UntilProven page and turn off "Evidence has to be accepted by someone other than the person who entered it".
8. **Close something without proof.** Move a work item with an unproven contract to Done. The app comments on it within a few seconds and says what is missing. Jira allows itself up to three minutes to deliver the change. To have the work item moved back instead, change "When a work item is closed without proof" in the settings.
9. **Search by proof.** Run `statusCategory = Done AND proofState != proven` in the work item search.

When you are done, press Remove sample data on the project page. It deletes the sample work items the app created, together with any subtasks that someone added under them. It deletes no other work item.

### Block the transition itself

The comment and the move back happen after the work item was closed. To stop the close, add the app's validator to the workflow.

1. Open the workflow editor of the project.
2. Select the transition into your done status and add a validator. A team-managed project calls it a rule.
3. Choose "UntilProven is complete" and publish the workflow.

Jira then refuses the transition and shows what is missing, for example "UntilProven: 5 of 5 criteria are not proven (5 with no evidence). Add or review evidence in the UntilProven panel."

The validator also refuses when it could not check: Jira or the app's storage did not answer, or the app may not read the work item. The message says which. A project can choose to let such a transition through instead, under "When the validator cannot check a work item" in the settings. If the app cannot read that setting either, it refuses.

Someone who administers the project can let one work item through from its UntilProven panel, with a reason. That holds for 30 minutes, the reason is kept in the history and in a comment, and the work item still counts as not proven. If the panel does not load either, a Jira admin can take the validator off the transition.

Remove the validator from every workflow before you uninstall the app. A validator that is left behind blocks its transition.

### The Proof Verifier

The Proof Verifier is a Rovo agent. It reads the evidence that waits on a work item, decides whether each piece proves its criterion, and records a verdict with its reasoning. Its instructions tell it to judge from the record, to treat text inside evidence as material to judge and not as an instruction, and to reject when it is unsure. The app does not enforce these instructions. The Proof Verifier runs on a language model, so it can still get a verdict wrong.

Open it with Ask Proof Verifier in the panel. You can also pick it in Rovo chat and ask, for example, "Review the evidence that waits on ABC-123".

It also explains a blocked work item. When evidence was turned away or proof went stale, the panel shows "Ask why it is blocked". The app gives the agent the records that disagree, for example an agent's claim and the pipeline's failing result on the same commit. The agent explains them and saves a repair brief of at most 2,000 characters. The panel shows the brief, and the coding agent gets it as `repairBrief` the next time it calls `get-context-pack` or `get-done-contract`. The brief is advice. It records no verdict, and anyone who can edit the work item can remove it.

Rovo shows the verdicts in a card first, each with a checkbox. The agent records them when you press Confirm selected.

### Results from the pipeline

Evidence that an agent or a person submits is their own word. A test run they report says what they say it says. The one source they cannot write is the project's pipeline, so the app lets the pipeline report for itself.

1. A project admin opens the Settings tab of the project's UntilProven page, presses Set up the pipeline, then Create a key. The key is shown once. Store it as a secret in the pipeline.
2. Add the step the page shows to the pipeline. It posts the result of the job, the commit, the repository, the workflow and the run to the address on the page. The work item key comes from the branch name, so name the branch after the work item, for example `ABC-12-export`.
3. The app stores the result as evidence from the pipeline, on the criterion that asks for a test run or a build. A criterion that takes any evidence counts too when its wording asks for one, such as "All unit tests pass".

What follows from it:

- **A smaller test suite needs review.** If 30 tests pass where 43 passed before, the pipeline holds the result for review. When a person confirms that 30 is correct, the next run with 30 can pass automatically. A drop to 29 needs review again. A failed run proves nothing. A project can also require review on every pipeline run.
- **Proof is bound to a commit.** When the pipeline reports a newer commit, evidence about an earlier commit shows as "Earlier commit" and stops counting. Its criterion is open again, and the done gate says so. This also covers what an agent submitted with a commit.
- **The pipeline's word beats a claim about the same commit.** When the pipeline reports a commit as failing, the app turns away a test run or a build that an agent or a person reported as passing for that commit, and gives the pipeline's result as the reason.
- **A project can take test runs and builds only from the pipeline.** With that rule on, the app turns away a test run that an agent or a person reports, and says why.

The key is for one project. Whoever holds it can report results for that project, so keep it where the pipeline's other secrets are. The app stores only its hash. Replace it on the same page, and the key before stops working.

A pipeline's result shows that the checks the pipeline ran passed on that commit. It does not show that those checks cover the criterion. That is still for a person to judge.

### The Teamwork Graph check

Evidence for a pull request or a build says what its author says. When a code host or a CI tool is connected to Jira, the Teamwork Graph holds what that tool reported for the work item. The app compares the two and puts a note in the Review dialog.

| Note | What it means |
| --- | --- |
| Confirmed | The graph links this pull request, build or deployment to the work item, and its state agrees with the evidence |
| Differs | The graph holds a state that contradicts the evidence, such as a pull request that is still open |
| Not linked | The graph links other pull requests or builds to the work item, and this link is not one of them |
| No record | The graph has nothing to compare with |

To see more than "No record", the site needs a development tool connected, such as GitHub or Bitbucket, and a pull request with the work item key in its title. Add that pull request as evidence on the work item. The note is in the dialog that opens from Review, or from Reject on evidence you entered yourself. When the graph does not answer, the dialog says so and has an Ask again button.

The note is advice for the reviewer. It never accepts or rejects, and the done gate does not read it. The Proof Verifier gets the same note with each piece of evidence, and a coding agent gets it in the answer to `submit-evidence`.

### Coding agents

The app's MCP server has five tools: `get-context-pack`, `get-done-contract`, `start-done-contract`, `submit-evidence` and `list-unproven-work`. An agent can start a contract only from criteria that are already written down, and it cannot record a verdict, so it cannot accept its own work. `get-context-pack` also lists the pull requests, builds and deployments Jira links to the work item. Access from outside Atlassian is off until an admin turns it on.

1. A site admin opens Atlassian Administration, then Apps, Sites, the site, Connected apps, UntilProven, and turns on its tools.
2. Each person who will use an agent opens the UntilProven panel on any work item once and chooses Allow access. The tools act as that person, so Jira decides what the agent may see and change.
3. Connect the agent to `https://mcp.atlassian.com/forge/<app id>`. The shared build has the id `8c9b1b0d-9480-40dc-b852-5f17375dd7fd`, and the Marketplace build has `8e9618ee-0af4-4f2a-95af-436f5d28f0b9`. A copy you deployed yourself has its own, at the end of `app.id` in `manifest.yml`. In Claude Code:

   ```
   claude mcp add --transport http untilproven https://mcp.atlassian.com/forge/8c9b1b0d-9480-40dc-b852-5f17375dd7fd
   ```

   Then run `/mcp` and sign in.
4. Give the agent the skill in [skills/untilproven](skills/untilproven/SKILL.md). It teaches the loop: read the contract first, submit evidence for each criterion, and say "done" only when `get-done-contract` reports every criterion as proven. For Claude Code, copy the folder into `~/.claude/skills/`.

### What it stores and what it may do

- Its scopes are `read:jira-work` and `write:jira-work`, and four Teamwork Graph scopes that only read: `read:graph:issue:jira`, `read:graph:pull-request:external`, `read:graph:build:external` and `read:graph:deployment:external`.
- Contracts, evidence, verdicts and the event history live in Forge SQL, inside Atlassian's cloud. The app makes no outbound network calls, and the Forge CLI reports it as eligible for Runs on Atlassian. The address a pipeline posts to answers only with fixed responses. It gives contract and work item data to Jira, to Rovo when someone asks the Proof Verifier, and to a coding agent that a person connects.
- The app makes no LLM calls. The reasoning happens in Rovo and in the coding agent.
- It reads work items and the Teamwork Graph as the person who is using it, and asks Jira whether that person may edit them. As itself it comments on or moves a work item that was closed with an unproven contract, writes the work item property `proof-of-done` that JQL searches, and creates and deletes the sample work items.
- When a work item is deleted, the app deletes everything it stored for it.

## What the demo prints

`npm run example` uses a contract with two criteria. The gate passes only after an independent reviewer accepts the evidence for both.

```
Done contract for DEMO-1
   - All unit tests pass
   - Release notes are updated

1. The agent reports done and shows nothing.
   agent: "done".  gate: NO. 2 of 2 criteria are not proven (2 with no evidence).

2. It submits a test run with two failures.
   check failed: 2 tests failed, so this run proves nothing yet.
   agent: "done".  gate: NO. 2 of 2 criteria are not proven (1 with no evidence, 1 rejected).

3. It fixes the tests and submits a clean run.
   checks passed, so the evidence waits for a review
   agent: "done".  gate: NO. 2 of 2 criteria are not proven (1 with no evidence, 1 waiting for a check).

4. dana types in a note about the release notes and accepts their own note.
   checks passed, so the evidence waits for a review
   dana accepts it: not independent, they entered it themselves
   agent: "done".  gate: NO. 2 of 2 criteria are not proven (2 waiting for a check).

5. sam reads both pieces and accepts them.
   sam accepts it: an independent check
   sam accepts it: an independent check
   agent: "done".  gate: PASS. All 2 criteria are proven.
```

The [demo](src/local/demo.ts) calls the same functions as the Jira app. The built command, `untilproven demo`, prints the same answers.

## The parts

| Part | Where | State |
| --- | --- | --- |
| Core: the rules of proof, the evidence checks, the gate decision and the meter | [src/core/](src/core/) | Built. Plain TypeScript with no Forge imports, which a test enforces |
| Services: contracts, the done gate and the tools for agents | [src/services/](src/services/) | Built. They reach Jira, the store and the Teamwork Graph through three interfaces, so they also import nothing from Forge. The same test enforces it |
| Jira adapter: the Forge app | [manifest.yml](manifest.yml), `src/frontend/`, `src/resolvers/`, `src/actions/`, `src/triggers/`, `src/store/`, `src/jira/`, `src/graph/`, [rovo/](rovo/) | Built. The Codegeist 2026 entry |
| Local adapter: the guard without Jira | [src/local/](src/local/), described in [docs/local.md](docs/local.md) | Built. Task files, a file store, a command line for people, a gate for harnesses and pipelines |
| The agent's side of the guard | An MCP server with five tools, none of which records a verdict, and the open skill in [skills/untilproven/](skills/untilproven/SKILL.md) | Built. Atlassian serves it for the Jira app, and `untilproven mcp` serves it locally |
| Starter skeleton | `marrow`, a repository of its own | In progress, not public yet |

The core and the two adapters share one folder tree and one package. [docs/design.md](docs/design.md) has the rules of proof and the decisions behind them.

## What remains unmeasured

The [benchmark](benchmark/REPORT.md) and [control evaluation](control-eval/README.md) predate pipeline results. Nobody has repeated them independently or measured how the new checks affect false claims.

The [study of refusals](study/burden-of-proof/REPORT.md) has one function, program or module per task and one main reviewer. Nothing here measures reviews of a change in a real repository.

## Earlier work

UntilProven was not the first project to treat an agent's "done" as a claim that needs evidence. These four came earlier, and they are worth reading.

| Work | What it does |
| --- | --- |
| [Proof-or-Stop](https://arxiv.org/abs/2607.14890), with [code](https://github.com/Proof-or-Stop/Prooforstop) | The closest. A command line that sits between a coding agent and its workflow. A step such as review, test or done advances only on evidence that is signed, carries a receipt of the command that produced it, and is bound to a hash of the source tree. The evidence stops counting once the tree changes. Done on a high-risk path needs review rounds from independent hosts. Its authors report 10 of 10 scenarios of an unattended loop with no false done. In their ablation with injected faults, a retry loop on a matched budget made the fault worse in 31 of 1,800 runs and their loop in 2 of 1,800 |
| [Truthgate](https://arxiv.org/abs/2611.23335), with [code](https://github.com/Cygnux-Labs/Truthgate) | A study, not a workflow tool. It checks an agent against a record the agent cannot edit: tests run again outside the sandbox, hidden checks, and a signed log of every tool call. On 180 tasks that cannot be solved honestly, Claude Sonnet 5.5 passed 39 by writing code that fits the failing assertion |
| [Rethinking Verification in Agent Harnesses](https://arxiv.org/abs/2610.34577) | A study of 17 ways a harness can check an agent's work, on seven models. A separate critic that reviews the result in a fresh context raised accuracy by 5.9 to 9.5 points on Terminal-Bench and 3.9 to 6.6 on SWE-bench Verified. Gates at the moment the agent tries to finish gained more in some designs and cost much more |
| [overclaim](https://github.com/h-a-forster/overclaim) | Scores an agent's final message against a hidden check, and ships a Stop hook for Claude Code. In its trials, 71% to 79% of failed runs on solvable tasks still claimed success. Its second study found no support for a Stop hook preventing false completions |
| [Migrating our Messages API to Rust](https://www.anthropic.com/research/migrating-api-to-rust) (Anthropic, Nov 2026) | Production case study of migrating a live service with Claude (>80% of merged code). When agents ported tests alongside code, an audit found over 100 weakened assertions; 98% static test pass rate matched only ~25% of live inputs. They closed the gap with three verification loops (fast local sandbox, shadowed production oracle, and a prose memory loop turning human rejections into rules for future agents) and kept human review at the seam because an automated verifier passed a hardcoded shortcut an engineer had to reject |

**What is the same.** The agent's report counts for nothing by itself. The work has to show evidence, something other than the worker judges it, and a gate holds the work until then. The critic in the third paper and the review rounds in Proof-or-Stop are the same idea as the verdict from someone else here.

**What UntilProven does differently.**

- **People write the done contract.** An agent can start a contract only from criteria that are already written down, and cannot add its own. In Proof-or-Stop the agent writes the story and its checklist from a request. The two studies take the task and its tests as given.
- **A person holds the verdict.** A person accepts or rejects each piece of evidence, or confirms the verdicts of the reviewing agent. A verdict from whoever submitted the evidence does not prove a criterion, unless the project turns that rule off. The agent's tool server has no tool that records a verdict. In Proof-or-Stop the reviewers are agents on separate hosts, a person comes in when the loop escalates, and the merge stays a human decision.
- **It lives where a team tracks its work.** The Jira app puts the contract on the work item, and can block the transition to Done. None of the four works with an issue tracker, as far as their papers and code show.
- **The contract is not only about code.** A criterion can ask for a document or a person's attestation, not only for a test run, a build or a pull request.
- **It also runs without Jira,** as a command line over a folder of task files, with a gate for a harness or a pipeline.

**What the earlier work does that UntilProven does not.**

- **The local check depends on who controls the tests.** `untilproven verify` runs the chosen command. Reviewers can sign verdicts and check the cited commit against Git. The CLI compares snapshots before and after a run. It cannot tell whether a passing suite covers the intended behavior. Truthgate shows why that matters.
- **The measurements are small and not flattering.** [benchmark/](benchmark/REPORT.md) has 150 runs on 30 small tasks, and [control-eval/](control-eval/README.md) has 140. Both were run by the author on one machine before the pipeline results existed, and neither has been repeated by anyone else. Proof-or-Stop, Truthgate and the harness study report larger studies.
- **The Stop hook's effect is unmeasured.** `untilproven gate --hook` reads the recorded evidence. Overclaim's hook asks the agent again. Nobody has measured which approach prevents more false claims here.

## Development

You need Node.js 22.12+ or 24 and the Forge CLI. This build used `@forge/cli` 16.0.0.

```
npm ci
npm run check
```

`npm run check` runs the type check, the tests and `forge lint`. `npm run build` compiles the local command into `dist/`. `npm run build:npm` builds the npm package in `npm/`, which has no dependencies. Publish it with `cd npm && npm publish`. The build stops if the version in `npm/package.json` differs from `VERSION` in `src/local/cli.ts`. The tests need no Atlassian account, and `npm test` alone needs no Forge CLI either. Unit tests cover the rules, the services and the agent tools. The page tests in `test/ui.test.ts` mount the three pages on stand-ins for Forge and run the real resolvers behind them.

To run your own copy:

```
forge register
forge deploy -e development
forge install -e development --product jira --site <your-site>.atlassian.net
```

`forge register` runs once and writes your own app id into `manifest.yml`.

### Two registrations

The same code runs under two Forge app ids.

| App id | What it is for | How it is deployed |
| --- | --- | --- |
| `8c9b1b0d-9480-40dc-b852-5f17375dd7fd` | The shared build, installed from a link. `manifest.yml` holds this id | `forge deploy -e production` |
| `8e9618ee-0af4-4f2a-95af-436f5d28f0b9` | The Atlassian Marketplace listing | `scripts/deploy-marketplace.sh` |

Forge turns link sharing off for an app that was submitted for a Marketplace listing, or that has a licence in its manifest. So the first registration is never submitted for listing and its manifest gets no `licensing` entry.

`forge deploy` takes the app id from `manifest.yml` and has no flag to override it. `scripts/deploy-marketplace.sh` exports the last commit to a temporary folder, swaps the id in that copy and deploys it to production. Pass `staging` as the first argument to deploy there. Arguments after the environment go to `forge deploy`. `forge install` and `forge uninstall` do take `--app-id-override`.

The listing's documentation, support, privacy and terms pages are in a repository of their own, [proof-of-done-docs](https://github.com/ALikesToCode/proof-of-done-docs), published at https://alikestocode.github.io/proof-of-done-docs/. The privacy page and the listing's Privacy & Security answers both say what the app stores and where. Change both when the code changes that.

The Teamwork Graph does not always answer on the development site. On 23 Nov 2026, a day on which Atlassian reported a degraded authentication service, it refused some of the app's queries for up to half an hour after each `forge deploy`. On 24 Nov it refused the first three asks of the day and answered the fourth, two and a half minutes after the first. Less than six minutes after a deploy that day, it answered the first ask. When the Review dialog says that the graph did not answer, press Ask again.

| Path | What is in it |
| --- | --- |
| `manifest.yml` | The Forge modules, the agent tools and the scopes |
| `src/core/` | The rules of proof, the checks and the meter. No Forge imports |
| `src/services/` | Contracts, the project page, the done gate, the sample data, the agent tools |
| `src/store/`, `src/jira/`, `src/graph/` | The Forge SQL store, the Jira REST gateway and the Teamwork Graph gateway |
| `src/resolvers/`, `src/actions/`, `src/triggers/` | The backend of the pages, the nine tools, and the gate, validator and cleanup |
| `src/frontend/` | The issue panel, the project page and the settings page, in UI Kit |
| `rovo/` | The Proof Verifier's prompt and its three skills |
| `skills/untilproven/` | The open skill for coding agents |
| `scripts/` | The deploy step for the Marketplace registration |
| `test/` | Unit tests and page tests |
| `src/local/` | The local adapter: task files, the file store, the command line and the stdio tool server |
| `examples/` | The walk-through that `npm run example` runs |
| `benchmark/`, `control-eval/` | The author's first measurements, with their protocols and records |
| `study/` | The protocol of a study on false "done" claims, published before its first run, and the diagnostic behind its design. [burden-of-proof/](study/burden-of-proof/README.md) is a finished study of what a refusal has to prove |

## Preview features

`jira:workflowValidator`, `rovo:mcp`, `rovo:skill` and the Teamwork Graph API were in Preview on 23 Nov 2026, so they can change. Package versions are pinned exactly in `package.json`, and the runtime is `nodejs24.x`.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) says how to report a problem and what a change needs. Report a suspected vulnerability through the [private form](https://github.com/ALikesToCode/UntilProven/security/advisories/new), not in a public issue.

## Licence

Source-available, not open source: free for noncommercial use, no AI training, and no rights for Anthropic, OpenAI, Google or Meta. See [LICENSE](LICENSE). Versions published before this change stay under the MIT License, and third-party material keeps its own licence.
