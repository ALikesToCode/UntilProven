# Proof of Done

Coding agents said they were done in 149 of 150 runs I measured. In 11 of them the hidden tests failed, and each of the 11 came with well-formed evidence of passing tests. Proof of Done is a gate for that moment. People write the done contract. The agent has to submit evidence that passes checks. Someone other than the agent gives the verdict. The work does not count as done until every criterion is proven.

```
npx @alikestocode/proof-of-done demo
```

That shows an agent saying "done" five times and the gate's answer each time. It needs Node.js 22 or newer and nothing else.

## Use it beside a coding agent

```
npm install -g @alikestocode/proof-of-done
cd /path/to/your/repository
proof-of-done init
proof-of-done new "Export the audit log as CSV" -c "All unit tests pass" -c "Release notes are updated"
proof-of-done start POD-1
claude mcp add proof-of-done -- proof-of-done mcp
```

The agent reads the contract and submits evidence through the tool server, which has no tool that records a verdict. A person reviews with `proof-of-done review`, `accept` and `reject`. `proof-of-done move POD-1 done` refuses while a criterion is unproven. `proof-of-done gate` answers a pipeline or an agent harness with an exit code, and `proof-of-done gate --in-progress --hook` works as a Claude Code Stop hook.

The skill that teaches an agent the loop is in `skills/proof-of-done/SKILL.md` inside this package.

## More

The measurements, the labelled runs, every command and the Jira app are in the repository: https://github.com/ALikesToCode/proof-of-done

MIT licence.
