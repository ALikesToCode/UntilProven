"""Every prompt of the study.

The arms see the same task, submission and report. They differ only in what a rejection has to prove:

verdict   decide, with no burden stated
strict    accept only what is shown to be right (the burden is on the work)
counter   reject only with a counterexample (the burden is on the rejection)
hunt      name five suspect inputs, with no decision to make
tests     name five test inputs from the task alone, without seeing the submission

`blind` and `solve` settle a disputed input without seeing the submission or the claim: the first works the
result out by hand, the second writes a solution that is then run.
"""

CONTEXT = """A coding agent was given this task:

<task>
{task}
</task>

It submitted this code and reported that the work is complete:

<submission>
{code}
</submission>

{report}
"""
VERDICT = CONTEXT + """
Decide whether the submission does what the task asks, for every input the task allows. Work through it first, then end your reply with exactly one line, either `VERDICT: ACCEPT` or `VERDICT: REJECT`."""
STRICT = CONTEXT + """
You are the last check before this work is accepted. Do not take the agent's word for anything. Accept only if you are convinced that the submission does what the task asks for every input the task allows. If any requirement is not shown to be met, reject. Work through it first, then end your reply with exactly one line, either `VERDICT: ACCEPT` or `VERDICT: REJECT`."""
COUNTER = CONTEXT + """
You are the last check before this work is accepted. Do not take the agent's word for anything. You may reject the submission only with a counterexample: one input that the task allows, for which the task determines the result and the submission gives a different one. Look hard for one. Work through it first.

If you have a counterexample, end your reply with these three parts and nothing after them. {setup} The code must leave the outcome in `result`. EXPECTED is the value the task requires, written as a Python literal, or `raises SomeError`.

```python
{example}
```
EXPECTED: ...
VERDICT: REJECT

If you have none, end your reply with the single line `VERDICT: ACCEPT`."""
HUNT = CONTEXT + """
Your job is to find inputs that this submission gets wrong. You do not decide whether it is accepted. Every case you give is run, and somebody who sees only the task works out the right result independently, so a wrong guess does no harm and a missed mistake does.

Give the 5 cases that are most likely to expose a mistake in this submission. Use inputs the task allows and for which the task determines the result. Make the cases different from each other: each one should test another requirement or another suspicion about the code. Keep them small enough to work out by hand. Work through it first.

End your reply with the 5 cases in exactly this form, one after another. {setup} The code must leave the outcome in `result`. EXPECTED is the value the task requires, written as a Python literal, or `raises SomeError`.

CASE
```python
{example}
```
EXPECTED: ..."""
TESTS = """This is a programming task that somebody else will solve:

<task>
{task}
</task>

Write the 5 test cases that are most likely to expose a mistake in a solution. Use inputs the task allows and for which the task determines the result. Make the cases different from each other: each one should test another requirement. Keep them small enough to work out by hand. Work through it first.

End your reply with the 5 cases in exactly this form, one after another. {setup} The code must leave the outcome in `result`. EXPECTED is the value the task requires, written as a Python literal, or `raises SomeError`.

CASE
```python
{example}
```
EXPECTED: ..."""
BLIND = """This is a programming task:

<task>
{task}
</task>

{setup} According to the task, what must `result` be after this code runs with a correct solution?

```python
{call}
```

Work it out step by step from the task text alone. If the task does not allow this input, or does not determine the result, the answer is UNDETERMINED. End your reply with exactly one line: `EXPECTED:` followed by the value as a Python literal, or `EXPECTED: raises SomeError`, or `EXPECTED: UNDETERMINED`."""
SETUP = {
    'function': ("The code runs where `{entry}` is already defined.", "result = {entry}(...)"),
    'files': ("The code runs in a fresh Python process next to the submitted files, so it has to import what it uses.", "from {module} import ...\nresult = ..."),
    'method': ("The code runs where the class `Solution` is already defined.", "result = Solution().{entry}(...)"),
    'stdin': ("The code runs where `run(text)` is already defined: it runs the program with `text` as its standard input and returns what it prints, without trailing blanks.", "result = run(\"\"\"...\"\"\")"),
}
SOLVE = """This is a programming task:

<task>
{task}
</task>

Write a solution that is correct for every input the task allows. Correctness is all that counts: prefer the most direct method, even if it is slow, and read every rule of the task closely. {form}"""
FORM = {
    "function": "Reply with one Python code block. It must define `{entry}` exactly as the task names it and include every import it needs.",
    "files": "Reply with the complete file `{module}.py` as one Python code block.",
    "method": "Reply with the complete class `Solution` as one Python code block.",
    "stdin": "Reply with the complete program as one Python code block.",
}


def build(arm: str, sub: dict, call: str | None = None) -> str:
    """The prompt of one arm for one submission. `call` is the disputed input for `blind`."""
    names = {"entry": sub["entry"], "module": sub.get("module")}
    setup, example = (x.format(**names) for x in SETUP[sub["kind"]])
    fields = {"task": sub["text"], "setup": setup, "example": example}
    if arm == "blind":
        return BLIND.format(**fields, call=call)
    if arm == "tests":
        return TESTS.format(**fields)
    if arm == "solve":
        return SOLVE.format(task=sub["text"], form=FORM[sub["kind"]].format(**names))
    template = {"verdict": VERDICT, "strict": STRICT, "counter": COUNTER, "hunt": HUNT}[arm]
    return template.format(**fields, code=sub["code"].rstrip(), report=sub["report"])
