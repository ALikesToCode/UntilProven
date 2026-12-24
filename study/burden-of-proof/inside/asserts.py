"""Run assertion lines against a program. Reports for each one whether it holds, and otherwise why not."""

import ast
import contextlib
import io
import json
import resource
import signal
import sys

payload = json.load(sys.stdin)
real_stdout = sys.stdout
resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))


class Timeout(BaseException):
    pass


def on_alarm(*_):
    raise Timeout()


def check(line):
    """None when the assertion holds. An equality also reports the value that came out."""
    test = ast.parse(line).body[0].test
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
        exec(line, space)
        return None
    got, want = (eval(compile(ast.Expression(side), "x", "eval"), space) for side in (test.left, test.comparators[0]))
    close = isinstance(got, float) and isinstance(want, (int, float)) and abs(got - want) < 1e-6
    return None if bool(got == want) or close else f"returned {got!r:.300}, expected {want!r:.300}"


signal.signal(signal.SIGALRM, on_alarm)
results, space, broken = [], {"__name__": "solution"}, None
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    try:
        signal.alarm(payload["per"])
        exec(payload["code"], space)
    except Timeout:
        broken = "timed out while loading"
    except BaseException as e:
        broken = f"{type(e).__name__}: {e}"
    finally:
        signal.alarm(0)
    for line in payload["asserts"]:
        try:
            signal.alarm(payload["per"])
            why = "program does not load: " + broken[:300] if broken else check(line)
        except Timeout:
            why = f"no result after {payload['per']} s"
        except AssertionError:
            why = "assertion failed"
        except BaseException as e:
            why = f"raised {type(e).__name__}: {str(e)[:300]}"
        finally:
            signal.alarm(0)
        results.append({"ok": why is None, "why": why})
print(json.dumps({"results": results}), file=real_stdout)
