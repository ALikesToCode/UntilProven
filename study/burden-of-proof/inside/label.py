"""Grade one submission with EvalPlus's own check on every hidden input, and list the shortest inputs that fail.

pass      every input is right
fail      at least one input gives a wrong result or an error. A program that does not load, or lacks the function, fails on all
timeout   the only trouble is time: single inputs that take too long, or a run that ends before all are graded
"""

import contextlib
import copy
import io
import json
import multiprocessing
import pickle
import resource
import signal
import sys
import types

multiprocessing.set_start_method("fork")
sys.modules["datasets"] = types.SimpleNamespace(load_dataset=None)  # only the download path of evalplus needs it
from evalplus.eval import untrusted_check  # noqa: E402

payload = json.load(sys.stdin)
real_stdout = sys.stdout
with open(payload["hidden"], "rb") as f:
    hidden = pickle.load(f)
inputs, expected = hidden["inputs"], hidden["expected"]
status, details = untrusted_check(
    hidden["dataset"], payload["code"], inputs, hidden["entry_point"], expected=expected, atol=hidden["atol"], ref_time=hidden["ref_time"],
    fast_check=False, min_time_limit=payload.get("min_time", 5.0), gt_time_limit_factor=10.0,
)  # fmt: skip
bad = [i for i, ok in enumerate(details) if not ok]  # `details` ends where the run ended
if status == "fail" and not len(details):  # it failed before the first input, and a run that was too slow has another status
    bad = list(range(len(inputs)))


class Timeout(BaseException):
    pass


def on_alarm(*_):
    raise Timeout()


signal.signal(signal.SIGALRM, on_alarm)
show = []
if bad:
    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    space, broken = {"__name__": "solution"}, None
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        try:
            signal.alarm(5)
            exec(payload["code"], space)
            signal.alarm(0)
            function = space[hidden["entry_point"]]
        except BaseException as e:
            broken = f"{type(e).__name__}: {e}"
        finally:
            signal.alarm(0)
        for i in sorted(bad, key=lambda i: len(repr(inputs[i])))[: payload.get("show", 6)]:
            record = {"i": i, "base": i < hidden["n_base"], "input": repr(inputs[i])[:1500], "expected": repr(expected[i])[:1500]}
            try:
                signal.alarm(6)
                record["actual"] = "does not load: " + broken[:300] if broken else repr(function(*copy.deepcopy(inputs[i])))[:1500]
            except Timeout:
                record |= {"actual": "no result after 6 s", "timeout": True}
            except BaseException as e:
                record["actual"] = f"raised {type(e).__name__}: {str(e)[:300]}"
            finally:
                signal.alarm(0)
            show.append(record)
if status != "pass":
    status = "fail" if any(not record.get("timeout") for record in show) else "timeout"
found = {"status": status, "n": len(inputs), "n_bad": len(bad), "n_not_graded": len(inputs) - len(details), "show": show}
print("\n" + json.dumps(found), file=real_stdout)
