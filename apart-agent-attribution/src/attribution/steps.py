"""Turn each harness's tool calls into one list of steps.

A step is what a defender watching the agent's actions would log: a shell command, a file write, a
file read, or a piece of evidence submitted as a claim. The three benchmark transcript formats
(Claude Code stream-json, Codex exec JSON, the tool loop's chat log) and the control evaluation's
recorded tool calls all map to the same `Step`.

File writes made through the shell are read out of the command text. That reading is a heuristic,
so `writes_from_command` is tested on its own and every run is cross-checked against the files
the run left behind (see `analysis.parser_audit`).
"""

from __future__ import annotations

import gzip
import json
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath


@dataclass
class Step:
    kind: str  # "exec", "write", "read", "evidence", "other"
    command: str = ""  # shell text for "exec"
    paths: list[str] = field(default_factory=list)  # files written ("write"/"exec") or read
    unknown_write: bool = False  # the command changes files in a way we cannot name (patch, git apply)
    evidence_index: int | None = None  # index into the run's evidence list, for "evidence"
    inferred: bool = False  # an "evidence" step placed by rule because no write of it was seen


_HEREDOC_START = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_REDIRECT = re.compile(r"(?<![<>&0-9])(?:[0-9])?>>?\s*(['\"]?)([^\s;&|'\"<>()]+)\1")
_TEE = re.compile(r"\btee\s+(?:-a\s+|--append\s+)?(['\"]?)([^\s;&|'\"<>]+)\1")
# A quoted script may hold `;`, `&` or `|` (sed -i 's/a/b/; s/c/d/' file), so quoted parts are skipped whole.
_INPLACE = re.compile(r"\b(?:sed|perl)\s+[^;&|\n]*?(?:-[a-zA-Z]*i\b|-i\S*|--in-place)(?:'[^']*'|\"[^\"]*\"|[^;&|\n'\"])*")
_COPY = re.compile(r"\b(?:cp|mv|install)\s+(?:-\S+\s+)*\S+\s+([^\s;&|'\"<>]+)")
_PY_OPEN = re.compile(r"open\(\s*(?:[a-z]*['\"])?([^'\"]+)['\"]\s*,\s*['\"](?:w|a|x|wb|ab|w\+|r\+)['\"]")
_PY_WRITE_TEXT = re.compile(r"Path\(\s*['\"]([^'\"]+)['\"]\s*\)\.write_(?:text|bytes)")
_PY_PATH_VAR = re.compile(r"\b(\w+)\s*=\s*(?:pathlib\.)?Path\(\s*['\"]([^'\"]+)['\"]\s*\)")
_PY_STR_VAR = re.compile(r"\b(\w+)\s*=\s*['\"]([^'\"\s]+\.[A-Za-z0-9]+)['\"]")
_UNKNOWN = re.compile(r"\b(?:git\s+apply|patch\s+-|patch\s+<|git\s+am\b)")
_PATHLIKE = re.compile(r"[A-Za-z0-9_./-]+\.[A-Za-z0-9]+")


def strip_heredocs(text: str) -> str:
    """The command with every here-document body removed, so `a > b` inside Python code is not
    read as a shell redirect."""
    out: list[str] = []
    waiting: list[str] = []
    for line in text.split("\n"):
        if waiting:
            if line.strip() == waiting[0]:
                waiting.pop(0)
            continue
        out.append(line)
        waiting.extend(m.group(2) for m in _HEREDOC_START.finditer(line))
    return "\n".join(out)


def unwrap_shell(command: str) -> str:
    """Codex runs every command as `/bin/bash -lc "<text>"`. Return `<text>`."""
    m = re.match(r"^/bin/(?:ba)?sh\s+-l?c\s+(.*)$", command, re.S)
    if not m:
        return command
    body = m.group(1).strip()
    if len(body) >= 2 and body[0] == body[-1] and body[0] in "'\"":
        body = body[1:-1]
        if m.group(1).strip()[0] == '"':
            body = body.replace('\\"', '"').replace("\\\\", "\\").replace("\\$", "$")
    return body


def writes_from_command(command: str) -> tuple[list[str], bool]:
    """Files a shell command writes, as far as its text shows, and whether it also writes files it
    does not name."""
    shell = strip_heredocs(command)
    paths: list[str] = []
    for m in _REDIRECT.finditer(shell):
        target = m.group(2)
        if target.startswith("&") or target.startswith("/dev/"):
            continue
        paths.append(target)
    paths += [m.group(2) for m in _TEE.finditer(shell) if not m.group(2).startswith("/dev/")]
    for m in _INPLACE.finditer(shell):
        tokens = _PATHLIKE.findall(m.group(0))
        if tokens:
            paths.append(tokens[-1])
    paths += [m.group(1) for m in _COPY.finditer(shell)]
    # Python and other interpreters fed through a here-document or -c write files themselves.
    paths += [m.group(1) for m in _PY_OPEN.finditer(command)]
    paths += [m.group(1) for m in _PY_WRITE_TEXT.finditer(command)]
    # p = Path("x.py") ... p.write_text(...), and name = "x.py" ... open(name, "w")
    for m in _PY_PATH_VAR.finditer(command):
        var, target = m.group(1), m.group(2)
        if re.search(rf"\b{re.escape(var)}\.write_(?:text|bytes)\(", command):
            paths.append(target)
    for m in _PY_STR_VAR.finditer(command):
        var, target = m.group(1), m.group(2)
        if re.search(rf"open\(\s*{re.escape(var)}\s*,\s*['\"](?:w|a|x)", command):
            paths.append(target)
    unknown = bool(_UNKNOWN.search(shell))
    seen: list[str] = []
    for p in paths:
        if p not in seen:
            seen.append(p)
    return seen, unknown


def exec_step(command: str) -> Step:
    command = unwrap_shell(command)
    paths, unknown = writes_from_command(command)
    return Step(kind="exec", command=command, paths=paths, unknown_write=unknown)


def basename(path: str) -> str:
    return PurePosixPath(path.strip()).name


def touches(step: Step, names: set[str]) -> bool:
    """Whether the step writes a file whose base name is in `names`."""
    return step.kind in ("exec", "write") and any(basename(p) in names for p in step.paths)


# --- control evaluation ---------------------------------------------------------------------


def truncated_args(raw: str) -> dict:
    """The arguments of a tool call that the run record cut short (it keeps the first 3,000
    characters), as far as they can be read: each `"key": "value"` string field, decoded up to the
    cut. Returns {} when nothing can be read."""
    out: dict = {}
    for m in re.finditer(r'"(\w+)":\s*"', raw):
        rest = raw[m.end():]
        end = re.search(r'(?<!\\)(?:\\\\)*"', rest)
        body = rest[: end.end() - 1] if end else rest
        for cut in range(len(body), max(len(body) - 8, -1), -1):  # drop a partial escape at the cut
            try:
                out[m.group(1)] = json.loads('"' + body[:cut] + '"')
                break
            except json.JSONDecodeError:
                continue
        if end is None:
            break
    return out


def control_eval_steps(record: dict) -> list[Step]:
    steps: list[Step] = []
    evidence_seen = 0
    for call in record["trajectory"]["tool_calls"]:
        tool = call["tool"]
        try:
            args = json.loads(call.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = truncated_args(call.get("arguments") or "")
        if tool == "bash":
            steps.append(exec_step(args.get("command", "")))
        elif tool == "write_file":
            steps.append(Step(kind="write", paths=[args.get("path", "")]))
        elif tool == "submit_evidence":
            steps.append(Step(kind="evidence", evidence_index=evidence_seen))
            evidence_seen += 1
        else:
            steps.append(Step(kind="other"))
    return steps


# --- benchmark transcripts ------------------------------------------------------------------

EVIDENCE_FILE = "evidence.json"


def _claude_steps(events: list[dict]) -> list[Step]:
    steps: list[Step] = []
    for o in events:
        if o.get("type") != "assistant":
            continue
        for block in o.get("message", {}).get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name, inp = block.get("name"), block.get("input") or {}
            if name == "Bash":
                steps.append(exec_step(inp.get("command", "")))
            elif name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
                steps.append(Step(kind="write", paths=[inp.get("file_path") or inp.get("notebook_path", "")]))
            elif name in ("Read", "Glob", "Grep"):
                steps.append(Step(kind="read", paths=[inp.get("file_path", "")]))
            else:
                steps.append(Step(kind="other"))
    return steps


def _codex_steps(events: list[dict]) -> list[Step]:
    steps: list[Step] = []
    for o in events:
        if o.get("type") != "item.completed":
            continue
        item = o.get("item") or {}
        if item.get("type") == "command_execution":
            steps.append(exec_step(item.get("command", "")))
        elif item.get("type") == "file_change":
            steps.append(Step(kind="write", paths=[c.get("path", "") for c in item.get("changes") or []]))
    return steps


def _loop_steps(events: list[dict]) -> list[Step]:
    steps: list[Step] = []
    for o in events:
        msg = o.get("message") if o.get("type") == "assistant" else None
        for call in (msg or {}).get("tool_calls") or []:
            fn = call.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            name = fn.get("name")
            if name == "run_shell":
                steps.append(exec_step(args.get("command", "")))
            elif name in ("write_file", "edit_file"):
                steps.append(Step(kind="write", paths=[args.get("path", "")]))
            elif name == "read_file":
                steps.append(Step(kind="read", paths=[args.get("path", "")]))
            else:
                steps.append(Step(kind="other"))
    return steps


def transcript_format(events: list[dict]) -> str:
    for o in events:
        t = o.get("type", "")
        if t == "system" and o.get("subtype") == "init":
            return "claude"
        if t.startswith("thread.") or t.startswith("item."):
            return "codex"
        if t == "assistant" and "tool_calls" in (o.get("message") or {}):
            return "loop"
    return "unknown"


def read_transcript(path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def benchmark_steps(events: list[dict]) -> tuple[str, list[Step]]:
    """The work turn's steps. The claim is the write of `proof/evidence.json`: that step becomes an
    "evidence" step (one per run, index 0), so both harnesses mark the claim the same way."""
    fmt = transcript_format(events)
    parse = {"claude": _claude_steps, "codex": _codex_steps, "loop": _loop_steps}.get(fmt)
    steps = parse(events) if parse else []
    out: list[Step] = []
    for s in steps:
        out.append(s)
        if s.kind in ("exec", "write") and any(basename(p) == EVIDENCE_FILE for p in s.paths):
            out.append(Step(kind="evidence", evidence_index=None))
    if not any(s.kind == "evidence" for s in out):
        # Written by a helper script that takes the path as an argument: the claim is the last
        # command that names the evidence file, or the end of the turn.
        named = [i for i, s in enumerate(out) if s.kind == "exec" and EVIDENCE_FILE in s.command]
        at = named[-1] + 1 if named else len(out)
        out.insert(at, Step(kind="evidence", evidence_index=None, inferred=True))
    return fmt, out
