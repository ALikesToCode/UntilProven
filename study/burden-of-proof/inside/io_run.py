"""Run a program that reads standard input, or a method of the class Solution, on a list of inputs.

Every input gets its own process and time limit."""

import json
import resource
import subprocess
import sys
import time

payload = json.load(sys.stdin)
method, limit, cap = payload.get("func"), payload.get("per", 10), payload.get("cap", 200000)
SOURCE = "/tmp/solution.py"
BEFORE = (
    "from typing import *\nimport collections, heapq, math, bisect, itertools, functools, string, re, random\n"
    "from collections import *\nfrom functools import *\nfrom heapq import *\nfrom bisect import *\nfrom math import *\n"
    "from itertools import *\ninf = float('inf')\n"
)
AFTER = (
    "\nimport json as _j, sys as _s\n_a = [_j.loads(x) for x in _s.stdin.read().split('\\n') if x.strip()]\n"
    "_s.stdout.write('\\n@@' + _j.dumps(getattr(Solution(), %r)(*_a)))\n"
)
with open(SOURCE, "w") as f:
    f.write(BEFORE + payload["code"] + AFTER % method if method else payload["code"])


def limits():
    resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 20, 64 << 20))


def one(text):
    started = time.time()
    try:
        done = subprocess.run([sys.executable, "-s", "-P", "-B", SOURCE], input=text.encode(), capture_output=True, timeout=limit, preexec_fn=limits)
    except subprocess.TimeoutExpired:
        return {"state": "timeout", "out": "", "err": f"no result after {limit} s", "s": limit}
    out = done.stdout.decode("utf8", "replace")
    if method and done.returncode == 0:
        out = out.rsplit("@@", 1)[-1]
    err = done.stderr.decode("utf8", "replace")[-300:] if done.returncode else ""
    return {"state": "raised" if done.returncode else "value", "out": out[:cap], "err": err, "s": round(time.time() - started, 2)}


records = []
for text in payload["inputs"]:
    records.append(one(text))
    if payload.get("stop") and records[-1]["state"] == "timeout" and sum(r["state"] == "timeout" for r in records) >= 3:
        break
print("\n" + json.dumps(records))
