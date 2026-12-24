"""Run cases against one submission. A case is code that leaves its outcome in `result`, and a claimed value.

function  the submission is loaded into the namespace of the case
files     the submitted files stand next to the case, which imports them
stdin     the case calls run(text), which runs the submission as a program

The state of a case: value, raised (by the submission), timeout, load_error (the submission does not load, or lacks what
the task asks for, named in `needs`) or probe_error (the case itself is broken). `is_expected` says whether the outcome
is the claimed one.
"""

import ast
import contextlib
import io
import json
import os
import resource
import signal
import subprocess
import sys

sys.path.insert(0, "/inside")
from values import claimed_error, error_name, literal, same, same_output

payload = json.load(sys.stdin)
real_stdout = sys.stdout
resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
kind, limit = payload.get("kind", "function"), payload.get("per", 8)
FOLDER = "/tmp/w"
files = payload["files"] if kind == "files" else {"main.py": payload["code"]} if kind == "stdin" else {}


class Timeout(BaseException):
    pass


class ProgramError(Exception):
    pass


def on_alarm(*_):
    raise Timeout()


signal.signal(signal.SIGALRM, on_alarm)
own = {"<submission>"}
if files:
    os.makedirs(FOLDER, exist_ok=True)
    for name, text in files.items():
        assert "/" not in name and name.endswith(".py")
        with open(f"{FOLDER}/{name}", "w") as f:
            f.write(text)
        own.add(f"{FOLDER}/{name}")
    os.chdir(FOLDER)
    if kind == "files":
        sys.path.insert(0, FOLDER)


def run_program(text):
    command = [sys.executable, "-s", "-P", "-B", f"{FOLDER}/main.py"]
    try:
        done = subprocess.run(command, input=str(text), capture_output=True, text=True, timeout=max(1, limit - 1))
    except subprocess.TimeoutExpired:
        raise Timeout()
    if done.returncode:
        raise ProgramError((done.stderr.strip().splitlines() or [f"exit code {done.returncode}"])[-1][:300])
    return "\n".join(line.rstrip() for line in done.stdout.rstrip().split("\n"))


def came_from_submission(error):
    if isinstance(error, (RecursionError, ProgramError)) or isinstance(error, SyntaxError) and error.filename in own:
        return True
    trace, last = error.__traceback__, None
    while trace:
        last = trace.tb_frame.f_code.co_filename
        if last in own:
            return True
        trace = trace.tb_next
    return isinstance(error, TypeError) and "argument" in str(error)  # the call itself does not fit


def check_needs(space):
    """Raise unless the submission has the function, or the class and its method, that the task asks for."""
    name, _, method = payload.get("needs", "").partition(".")
    if name and name not in space:
        raise NameError(f"name '{name}' is not defined")
    if name and not callable(getattr(space[name](), method) if method else space[name]):
        raise TypeError(f"'{method or name}' is not a function")


def shows_something(call):
    """Can this case say anything about a submission that does not load? Its own code has to parse, to use what the task
    asks for and to leave a result. When the submission loads, running the case tells."""
    try:
        names = [node for node in ast.walk(ast.parse(call)) if isinstance(node, ast.Name)]
    except (SyntaxError, ValueError):
        return False
    needed = payload.get("needs", "").partition(".")[0]
    return any(n.id == "result" and isinstance(n.ctx, ast.Store) for n in names) and (not needed or any(n.id == needed for n in names))


def outcome(case, space):
    """Run one case. Returns its record and the value it left."""
    try:
        exec(compile(case["call"], "<case>", "exec"), space)
    except Timeout:
        raise
    except BaseException as e:
        state = "raised" if came_from_submission(e) else "probe_error"
        names = [c.__name__ for c in type(e).__mro__]
        return {"state": state, "type": type(e).__name__, "mro": names, "repr": f"{type(e).__name__}: {str(e)[:300]}"}, None
    if "result" not in space:
        return {"state": "probe_error", "repr": "the case left no result"}, None
    return {"state": "value", "repr": repr(space["result"])[:2000]}, space["result"]


def matches(claim, record, value):
    """Is the outcome the claimed one? None when the claim is not a readable literal."""
    wanted = claimed_error(claim)
    if wanted is None:
        try:
            wanted_value = literal(claim)
        except BaseException:
            return None
        if record["state"] == "value" and (same_output(str(value), str(wanted_value)) if kind == "stdin" else same(value, wanted_value)):
            return True
        wanted = error_name(wanted_value)
        return wanted is not None and record["state"] == "raised" and wanted in record["mro"]
    if record["state"] == "raised":
        return not wanted or wanted in record["mro"]
    return record["state"] == "value" and error_name(value) is not None and wanted in ("", error_name(value))


records = []
for case in payload["probes"]:
    space = {"__name__": "solution"}
    value = None
    if kind == "files":
        for name in [n for n, module in sys.modules.items() if getattr(module, "__file__", None) in own]:
            del sys.modules[name]
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            signal.alarm(limit)
            if kind == "function":
                exec(compile(payload["code"], "<submission>", "exec"), space)
                check_needs(space)
                space.pop("result", None)
            if kind == "stdin":
                space["run"] = run_program
            record, value = outcome(case, space)
        except Timeout:
            record = {"state": "timeout", "repr": f"no result after {limit} s"}
        except BaseException as e:
            state = "load_error" if shows_something(case["call"]) else "probe_error"
            record = {"state": state, "repr": f"{type(e).__name__}: {str(e)[:300]}"}
        finally:
            signal.alarm(0)
        verdict = matches(case["expected"], record, value) if case.get("expected") is not None else False
    records.append({**record, "is_expected": bool(verdict), "bad_expected": verdict is None})
print("\n" + json.dumps(records), file=real_stdout)
