# UntilProven

Coding agents said they were done in 149 of 150 runs I measured. In 11 of them the hidden tests failed, and each of the 11 came with well-formed evidence of passing tests. UntilProven is a gate for that moment. People write the done contract. The agent has to submit evidence that passes checks. Someone other than the agent gives the verdict. The work does not count as done until every criterion is proven.

```
npx untilproven demo
```

That shows an agent saying "done" five times and the gate's answer each time. It needs Node.js 22 or newer and nothing else.

## Use it beside a coding agent

```
npm install -g untilproven
cd /path/to/your/repository
untilproven init
untilproven new "Export the audit log as CSV" -c "All unit tests pass" -c "Release notes are updated"
untilproven start POD-1
claude mcp add untilproven -- untilproven mcp
```

The agent reads the contract and submits evidence through the tool server, which has no tool that records a verdict. A person reviews with `untilproven review`, `accept` and `reject`. `untilproven move POD-1 done` refuses while a criterion is unproven. `untilproven gate` answers a pipeline or an agent harness with an exit code, and `untilproven gate --in-progress --hook` works as a Claude Code Stop hook.

The skill that teaches an agent the loop is in `skills/untilproven/SKILL.md` inside this package.

## More

The measurements, the labelled runs, every command and the Jira app are in the repository: https://github.com/ALikesToCode/UntilProven

Source-available, not open source: free for noncommercial use, no AI training, and no rights for Anthropic, OpenAI, Google or Meta. The terms are in `LICENSE` inside this package.
