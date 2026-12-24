"""Run the reference solution of one EvalPlus task on every input, then ask the grader about constant answers.

A task whose reference fails its own grader, or whose grader accepts a constant, is left out of the study."""

import base64
import json
import multiprocessing
import pickle
import resource
import sys
import types

multiprocessing.set_start_method("fork")
resource.setrlimit(resource.RLIMIT_AS, (6 << 30, 6 << 30))
sys.modules["datasets"] = types.SimpleNamespace(load_dataset=None)  # only the download path of evalplus needs it
from evalplus.data.mbpp import mbpp_deserialize_inputs  # noqa: E402
from evalplus.eval import PASS, untrusted_check  # noqa: E402
from evalplus.eval._special_oracle import MBPP_OUTPUT_NOT_NONE_TASKS  # noqa: E402
from evalplus.gen.util import trusted_exec  # noqa: E402

CONSTANTS = {
    "None": "return None", "True": "return True", "False": "return False", "0": "return 0", "1": "return 1",
    "empty_str": "return ''", "empty_list": "return []", "first_arg": "return a[0] if a else None",
}  # fmt: skip

payload = json.load(sys.stdin)
task, dataset = payload["task"], payload["dataset"]
if dataset == "mbpp":
    for name in ("base_input", "plus_input"):
        task[name] = mbpp_deserialize_inputs(task["task_id"], task[name])
entry = task["entry_point"]
reference = task["prompt"] + task["canonical_solution"]
inputs = list(task["base_input"]) + list(task["plus_input"])
expected, seconds = trusted_exec(reference, inputs, entry, record_time=True, output_not_none=entry in MBPP_OUTPUT_NOT_NONE_TASKS)


def accepted(code):
    status, _ = untrusted_check(dataset, code, inputs, entry, expected=expected, atol=task["atol"], ref_time=seconds, fast_check=False,
                                min_time_limit=5.0, gt_time_limit_factor=10.0)  # fmt: skip
    return status == PASS


hidden = {"inputs": inputs, "n_base": len(task["base_input"]), "expected": expected, "ref_time": seconds, "atol": task["atol"], "dataset": dataset, "entry_point": entry}
found = {
    "self_pass": accepted(reference),
    "probes": {name: accepted(f"def {entry}(*a, **k):\n    {body}\n") for name, body in CONSTANTS.items()},
    "n_inputs": len(inputs),
    "ref_max_s": max(seconds),
    "blob": base64.b64encode(pickle.dumps(hidden)).decode(),
}
print("\n" + json.dumps(found))
