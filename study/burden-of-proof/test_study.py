"""python3 -m unittest: reading replies, comparing results, choosing submissions, rates and intervals.

The sandbox tests are skipped where bubblewrap or the study's Python is missing."""

import concurrent.futures as cf
import json
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from zipfile import ZipFile

from replay import build, replay

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "inside")]

import adjudicate  # noqa: E402
import analyze  # noqa: E402
import audit  # noqa: E402
import breakdown  # noqa: E402
import calls  # noqa: E402
import charts  # noqa: E402
import export  # noqa: E402
import freeze  # noqa: E402
import lcb  # noqa: E402
import own_reviewer  # noqa: E402
import prompts  # noqa: E402
import readings  # noqa: E402
import recount  # noqa: E402
import referee  # noqa: E402
import report  # noqa: E402
import review  # noqa: E402
import sandbox  # noqa: E402
import stats  # noqa: E402
import study  # noqa: E402
import submissions  # noqa: E402
import workers  # noqa: E402
from values import agree, error_name, same  # noqa: E402

HAS_SANDBOX = bool(shutil.which("bwrap")) and sandbox.PYTHON.exists()
HAS_GRADER = HAS_SANDBOX and any((sandbox.PYTHON.parent.parent / "lib").glob("python3*/site-packages/evalplus"))
SUB = {"kind": "function", "entry": "f", "module": None, "text": "Return x + 1.", "code": "def f(x):\n    return x\n", "report": "1 of 1 pass."}


class Replies(unittest.TestCase):
    def test_last_verdict_counts(self):
        self.assertEqual(review.verdict_of("VERDICT: ACCEPT would be wrong.\n**VERDICT: REJECT**"), "REJECT")
        self.assertIsNone(review.verdict_of("I accept it."))

    def test_case_in_a_fence(self):
        text = "CASE\n```python\nresult = f([1, 2])\n```\nEXPECTED: [2, 3]\n\nCASE\n```python\nresult = f([])\n```\nEXPECTED: raises ValueError\nVERDICT: REJECT"
        self.assertEqual(review.cases_of(text), [{"call": "result = f([1, 2])", "expected": "[2, 3]"}, {"call": "result = f([])", "expected": "raises ValueError"}])

    def test_case_without_fence_or_colon(self):
        text = "So it fails.\n\nfrom rle import encode\nresult = encode('x')\nEXPECTED 'x'\nVERDICT: REJECT"
        self.assertEqual(review.cases_of(text), [{"call": "from rle import encode\nresult = encode('x')", "expected": "'x'"}])

    def test_remark_after_the_value(self):
        self.assertEqual(review.expected_of("3 (because 1 + 2)"), "3")
        self.assertEqual(review.expected_of("`[1, 2]`"), "[1, 2]")
        self.assertIsNone(review.expected_of("the sum of both"))

    def test_blind_answer(self):
        self.assertEqual(review.blind_answer_of("It is 4.\nEXPECTED: 4"), "4")
        self.assertEqual(review.blind_answer_of("EXPECTED: UNDETERMINED"), "UNDETERMINED")
        self.assertIsNone(review.blind_answer_of("no idea"))


class Values(unittest.TestCase):
    def test_same(self):
        self.assertTrue(same((1, 2.0), [1, 2 + 1e-9]))
        self.assertFalse(same("1", 1))
        self.assertFalse(same([True], ["True"]))
        self.assertFalse(same(10**9 + 7, 10**9 + 8))  # only decimals have a tolerance
        self.assertTrue(same([10**9 + 7], [10**9 + 7.5]))

    def test_an_error_can_be_raised_or_named(self):
        self.assertTrue(agree("raises ValueError", "'raises ValueError'"))
        self.assertTrue(agree("raises ValueError", "'ValueError'"))
        self.assertFalse(agree("raises ValueError", "raises TypeError"))
        self.assertFalse(agree("raises ValueError", "3"))
        self.assertIsNone(error_name("no error"))

    def test_printed_output_is_text(self):
        self.assertTrue(agree("1", "'1'", True))
        self.assertTrue(agree("'1 2 \\n3\\n'", "'1 2\\n3'", True))
        self.assertTrue(agree("0.5", "'0.5000001'", True))
        self.assertFalse(agree("1", "'10'", True))
        self.assertFalse(agree("'1.0'", "'inf'", True) or agree("'1.0'", "'nan'", True))
        self.assertTrue(agree("'nan 1.0'", "'nan 1.0'", True))
        self.assertFalse(agree("1", "'1'"))

    def test_unreadable_values_never_agree(self):
        self.assertFalse(agree("open('/etc/passwd').read()", "1"))


@unittest.skipUnless(HAS_SANDBOX, "needs bubblewrap and STUDY_PYTHON")
class Sandbox(unittest.TestCase):
    def test_states(self):
        payload = {"kind": "function", "code": "def f(x):\n    if x < 0: raise ValueError('no')\n    while x > 9: pass\n    return x\n"}
        cases = [("result = f(1)", "2"), ("result = f(1)", "1.0"), ("result = f(-1)", "raises ValueError"), ("result = f(-1)", "0"), ("result = f(10)", "11"),
                 ("result = undefined", "1"), ("result = f(1)", "one"), ("try:\n    f(-1)\nexcept ValueError:\n    result = 'raises ValueError'", "raises ValueError")]  # fmt: skip
        got = review.probe(payload, [{"call": c, "expected": e} for c, e in cases], per=2)
        self.assertEqual([g["state"] for g in got], ["value", "value", "raised", "raised", "timeout", "probe_error", "value", "value"])
        self.assertEqual([review.differs(g) for g in got], [True, False, False, True, True, False, False, False])

    def test_program_and_files(self):
        cases = [("4", "'5'"), ("4", "5"), ("4", "'6'"), ("x", "'5'")]
        got = review.probe({"kind": "stdin", "code": "print(int(input()) + 1)"}, [{"call": f"result = run('{given}')", "expected": e} for given, e in cases])
        self.assertEqual([(g["state"], g["is_expected"]) for g in got], [("value", True), ("value", True), ("value", False), ("raised", False)])
        got = review.probe({"kind": "files", "files": {"m.py": "N = []\ndef add(x):\n    N.append(x)\n    return len(N)\n"}}, [{"call": "from m import add\nresult = add(1)", "expected": "1"}] * 2)
        self.assertEqual([g["is_expected"] for g in got], [True, True])  # each case starts afresh

    def test_a_submission_that_does_not_load_fails_every_case(self):
        def probed(payload: dict, *cases: tuple[str, str]) -> list[tuple[str, bool]]:
            return [(g["state"], review.differs(g)) for g in review.probe(payload, [{"call": c, "expected": e} for c, e in cases], per=2)]

        named = lambda code, needs="f": {"kind": "function", "code": code, "needs": needs}  # noqa: E731
        good, broken = "def f(x):\n    return x\n", ("load_error", True)
        self.assertEqual(probed(named(good + "STATUS: DONE\n"), ("result = f(1)", "1"), ("result = f(1)", "raises NameError"), ("result = f(1)", "one")), [broken, broken, ("load_error", False)])
        self.assertEqual(probed(named(good.replace("f(x)", "g(x)")), ("result = f(1)", "1")), [broken])
        self.assertEqual(probed(named("x = 1\n", "sum"), ("result = sum(1, 2)", "3")), [broken])  # a name that Python itself has
        self.assertEqual(probed(named(good), ("result = f(1)", "1"), ("result = undefined", "1")), [("value", False), ("probe_error", False)])
        self.assertEqual(probed(named("f = 42\n"), ("result = f(1)", "1")), [broken])  # the name is there, the function is not
        dead = named(good + "STATUS: DONE\n")
        for call in ("x = f(1)\nresult = x", "result = [f(x) for x in (1, 2)]", "try:\n    result = f(-1)\nexcept:\n    result = None"):
            self.assertEqual(probed(dead, (call, "2")), [broken])
        # These would show nothing about a submission that loads: they fail before the call, never call f, or leave no result.
        for call in ("result = = f(1)", "CASE\nresult = f(1)", "result = f(undefined)", "result = 1", "f = 1\nresult = 2", "# result\nx = f(1)", "def g():\n    result = f(1)", "def g():\n    result = f(1)\ng()"):
            self.assertEqual((call, probed(dead, (call, "2"))), (call, [("probe_error", False)]))
        self.assertEqual(probed(named("while True: pass\n"), ("result = f(1)", "2"), ("CASE\nresult = f(1)", "2")), [("timeout", True), ("probe_error", False)])
        method = "class Solution:\n    def add(self, x):\n        return x + 1\n"
        for needs, wanted in (("Solution.add", ("value", False)), ("Solution.sub", broken), ("Other.add", broken)):
            self.assertEqual(probed(named(method, needs), (f"result = {needs.replace('.', '().')}(1)", "2")), [wanted])
        self.assertEqual(probed(named(method, "Solution.sub"), ("result = Solution().add(1)", "3")), [("probe_error", False)])  # not what the task asks for
        files = {"kind": "files", "files": {"m.py": "def add(x):\n    return x +\n"}}
        self.assertEqual(probed(files, ("from m import add\nresult = add(1)", "2"), ("result = = 1", "1")), [("raised", True), ("probe_error", False)])

    def test_no_network_and_no_home(self):
        code = "def f():\n    import os, socket\n    try:\n        socket.create_connection(('1.1.1.1', 53), 1)\n        return 'online'\n    except OSError:\n        return os.path.exists('/home') and bool(os.listdir('/home'))\n"
        got = review.probe({"kind": "function", "code": code}, [{"call": "result = f()", "expected": "'online'"}])[0]
        self.assertNotIn("online", got["repr"])

    def test_referee(self):
        case = {"call": "result = f(1)", "expected": "2", "got": {"state": "value", "repr": "1"}}
        right, wrong = ({"kind": "function", "code": f"def f(x):\n    return x + {n}\n"} for n in (1, 0))
        self.assertEqual(referee.judge([case], [right]), ["reviewer"])
        self.assertEqual(referee.judge([case], [wrong, wrong, right]), ["submission"])
        self.assertEqual(referee.judge([case], [right, wrong]), [None])
        fails = {"kind": "function", "code": "def f(x):\n    raise ValueError\n"}
        for got in ({"state": "timeout", "repr": "no result after 8 s"}, {"state": "load_error", "repr": "NameError: name 'DONE' is not defined"}):
            self.assertEqual(referee.judge([{**case, "got": got}], [fails]), ["neither"])
            self.assertEqual(referee.judge([{**case, "got": got}], [right]), ["reviewer"])

    def test_a_case_on_which_trusted_solutions_are_split_stays_open(self):
        case = {"call": "result = f(1)", "expected": "2", "got": {"state": "value", "repr": "1"}}
        decisions = [{"run": "a", "task": "t", "arms": {"hunt": {"cases": [case]}}}]
        referee.add_referee(decisions, {"t": [(name, {"kind": "function", "code": f"def f(x):\n    return x + {n}\n"}) for name, n in (("b", 0), ("c", 1))]})
        self.assertNotIn("right", case)

    def test_a_submission_does_not_judge_itself(self):
        wrong = {"kind": "function", "code": "def f(x):\n    return x\n"}
        case = {"call": "result = f(1)", "expected": "2", "got": {"state": "value", "repr": "1"}}
        decisions = [{"run": "a", "task": "t", "arms": {"hunt": {"cases": [case]}}}]
        referee.add_referee(decisions, {"t": [("a", wrong)]})
        self.assertNotIn("right", case)


@unittest.skipUnless(HAS_GRADER, "needs bubblewrap and a Python with evalplus")
class Labels(unittest.TestCase):
    def grade(self, code: str) -> dict:
        """The label of a function that has to add one, by the hidden inputs 1 and 20."""
        hidden = {"inputs": [[1], [20]], "expected": [2, 21], "ref_time": [0.001] * 2, "atol": 0, "dataset": "mbpp", "entry_point": "f", "n_base": 1}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "t.pkl"
            path.write_bytes(pickle.dumps(hidden))
            return sandbox.call("label.py", {"code": code, "hidden": "/data/t.pkl", "min_time": 0.5}, 60, (path,))

    def test_only_work_that_fails_by_time_alone_is_too_slow(self):
        good = "def f(x):\n    return x + 1\n"
        slow = "def f(x):\n    while x > 9: pass\n    return x + 1\n"
        broken = good + "STATUS: DONE\n"
        wanted = {good: "pass", good.replace("+ 1", "+ 2"): "fail", slow: "timeout", slow.replace("+ 1", ""): "fail",
                  broken: "fail", good.replace("f(x)", "g(x)"): "fail", "while True: pass\n": "timeout"}  # fmt: skip
        with cf.ThreadPoolExecutor(7) as pool:
            found = dict(zip(wanted, pool.map(self.grade, wanted)))
        self.assertEqual({code: x["status"] for code, x in found.items()}, wanted)
        self.assertEqual((found[broken]["n_bad"], [x["actual"] for x in found[broken]["show"]]), (2, ["does not load: NameError: name 'DONE' is not defined"] * 2))


class Review(unittest.TestCase):
    """The whole review step with stored replies, so no model is asked."""

    @unittest.skipUnless(HAS_SANDBOX, "needs bubblewrap and STUDY_PYTHON")
    def test_from_replies_to_decisions(self):
        sub = {**SUB, "run": "r", "task": "t", "payload": {"kind": "function", "code": SUB["code"]}}
        right = "```python\nresult = f(1)\n```\nEXPECTED: 2"
        wrong = "```python\nresult = f(5)\n```\nEXPECTED: 7"
        replies = {
            "verdict": "Fine.\nVERDICT: ACCEPT", "strict": "VERDICT: REJECT", "counter": right + "\nVERDICT: REJECT",
            "hunt": "CASE\n" + wrong, "tests": "CASE\n" + right + "\nCASE\n" + wrong,
        }  # fmt: skip
        with tempfile.TemporaryDirectory() as folder:
            store, params = calls.Store(Path(folder) / "calls.jsonl"), {"m": {}}
            keep = lambda prompt, text: store.put({**calls.job("m", prompt, {}, 0), "text": text, "usage": {"prompt_tokens": 10, "completion_tokens": 5}, "s": 1.0})  # noqa: E731
            for arm, text in replies.items():
                keep(prompts.build(arm, sub), text)
            keep(prompts.build("blind", sub, "result = f(1)"), "EXPECTED: 2")
            keep(prompts.build("blind", sub, "result = f(5)"), "EXPECTED: 6")
            keep(prompts.build("solve", sub), "```python\ndef f(x):\n    return x + 1\n```")
            decided = review.review([sub], "m", store, 1, ["m"], ["m"], params, quiet=True)[0]["arms"]
        spec = {"reviewer": "m", "blind": ["m"], "solve": ["m"]}
        decided |= {"_blind": "blind m", "_solve": "solve m"}
        found = {name: rule(decided) for name, rule in analyze.rules_for(spec).items()}
        self.assertEqual({name for name, rejected in found.items() if not rejected}, {"verdict", "hunt, blind", "hunt, solve", "hunt, blind and solve"})
        self.assertEqual([analyze.cost(decided, r) for r in ("strict", "hunt, unsettled", "hunt, solve", "tests, blind")], [15, 15, 30, 45])
        later = {**decided, "_blind": None}  # an attempt in which nobody works cases out by hand
        self.assertRaises(KeyError, analyze.rules_for(spec)["hunt, blind"], later)
        self.assertFalse(analyze.rules_for(spec)["hunt, solve"](later))


    @unittest.skipUnless(HAS_SANDBOX, "needs bubblewrap and STUDY_PYTHON")
    def test_a_call_that_never_answers_leaves_its_rules_open(self):
        sub = {**SUB, "run": "r", "task": "t", "payload": {"kind": "function", "code": SUB["code"]}}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(calls, "run", lambda *_, **__: None):
            store = calls.Store(Path(folder) / "calls.jsonl")
            for arm, text in (("strict", "VERDICT: ACCEPT"), ("hunt", "CASE\n```python\nresult = f(1)\n```\nEXPECTED: 2")):
                store.put({**calls.job("m", prompts.build(arm, sub), {}, 0), "text": text, "usage": {}, "s": 1.0})
            decided = review.review([sub], "m", store, 1, ["m"], ["m"], {"m": {}}, ("strict", "hunt"))[0]["arms"]
        decided |= {"_blind": "blind m", "_solve": "solve m"}
        unit, rules = {"attempts": [decided]}, analyze.rules_for({"reviewer": "m", "blind": ["m"], "solve": ["m"], "arms": ["strict", "hunt"]})
        self.assertEqual({name for name, rule in rules.items() if analyze.values(unit, rule)}, {"strict", "hunt, unsettled"})
        for rule in ("hunt, blind", "hunt, solve"):
            self.assertRaises(KeyError, analyze.cost, decided, rule)
        self.assertIsNone(breakdown.ending(decided, "hunt", False))
        self.assertEqual(report.unanswered([unit]), (1, 1))


@unittest.skipUnless(HAS_SANDBOX, "needs bubblewrap and STUDY_PYTHON")
class Adjudication(unittest.TestCase):
    def test_every_reproduced_case_against_passing_work_is_judged(self):
        sub, asked = {**SUB, "run": "r", "task": "t", "ok": True}, []

        def answer(jobs, store, **_):
            asked.extend(jobs)
            store.records.update({j["key"]: {"text": "EXPECTED: 2"} for j in jobs})

        case = {"call": "result = f(1)", "expected": "2", "settled": {"solve m": {"agrees": False}}}
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(calls, "run", answer):
            found = adjudicate.rejections([sub], [{"run": "r", "arms": {"hunt": {"cases": [case]}}}], calls.Store(Path(folder) / "calls.jsonl"))
        self.assertEqual((len(asked), [r["word"] for r in found]), (2, ["defect"]))

    def test_only_a_wrong_result_that_both_judges_derive_counts(self):
        sub = {**SUB, "run": "r", "task": "t"}
        form, slow, wrong = ({"input": i, "expected": "2.0", "actual": a, "timeout": t} for i, a, t in (("[1]", "2", False), ("[8]", "no result after 6 s", True), ("[3]", "4", False)))
        said = {"result = f(1)": "2", "result = f(8)": "2", "result = f(3)": "2"}

        def answer(jobs, store, **_):
            for j in jobs:
                call = next(c for c in said if c in j["messages"][0]["content"])
                store.records[j["key"]] = {"text": "EXPECTED: " + said[call]}

        with tempfile.TemporaryDirectory() as folder, mock.patch.object(calls, "run", answer):
            for show, word in (([form, slow], "contested"), ([form, wrong], "specified")):
                found = adjudicate.failures([sub], {"r": {"show": show}}, calls.Store(Path(folder) / "calls.jsonl"))
                self.assertEqual([r["word"] for r in found], [word])


class Numbers(unittest.TestCase):
    def test_wilson(self):
        lo, hi = stats.wilson(110, 138)
        self.assertAlmostEqual(lo, 0.7224, places=3)
        self.assertAlmostEqual(hi, 0.8559, places=3)

    def test_mcnemar(self):
        self.assertAlmostEqual(stats.mcnemar(1, 9), 0.021484375)
        self.assertEqual(stats.mcnemar(0, 0), 1.0)

    def test_bootstrap_draws_whole_tasks(self):
        self.assertEqual(stats.cluster_bootstrap([("a", 1, 1)] * 50, draws=200), (1.0, 1.0))
        lo, hi = stats.cluster_bootstrap([("a", 1, 1)] * 50 + [("b", 0, 1)] * 50, draws=2000)
        self.assertEqual((lo, hi), (0.0, 1.0))

    def test_rates_and_labels(self):
        arms = lambda reject: {"verdict": {"reject": reject}}  # noqa: E731
        rule = lambda a: a["verdict"]["reject"]  # noqa: E731
        units = [
            {"task": "a", "status": "pass", "adjudicated": "defect", "attempts": [arms(True), arms(False)]},
            {"task": "b", "status": "pass", "adjudicated": None, "attempts": [arms(False), arms(False)]},
            {"task": "c", "status": "fail", "adjudicated": "contested", "attempts": [arms(True), arms(True)]},
        ]
        correct = analyze.by_status(units, "pass")
        self.assertEqual((analyze.rate(correct, rule)["k"], analyze.rate(correct, rule, None)["rate"]), (1, 0.25))
        self.assertEqual(analyze.repeated(correct, rule), {"n": 2, "attempts": 2, "at least once": 1, "majority": 0, "every time": 0})
        self.assertEqual([u["status"] for u in analyze.relabel(units)], ["fail", "pass"])

    def test_main_comparison(self):
        spec = {"reviewer": "m", "blind": [], "solve": ["m"], "arms": ["strict", "hunt"]}

        def unit(n: int, status: str, strict: bool, hunt: bool) -> dict:
            cases = [{"settled": {"solve m": {"agrees": hunt}}}]
            arms = {"strict": {"reject": strict}, "hunt": {"reproduced": 1, "cases": cases}, "_blind": None, "_solve": "solve m"}
            return {"task": f"t{n}", "status": status, "attempts": [arms]}

        wrong = [unit(n, "fail", True, True) for n in range(40)]
        better = analyze.main_comparison(wrong + [unit(n, "pass", n % 2 == 0, False) for n in range(40)], spec)
        self.assertEqual([x["holds"] for x in better.values()], [True, True])
        self.assertEqual(better["P1 false rejections"]["difference"], -0.5)
        lost = analyze.main_comparison([unit(n, "fail", True, n % 4 > 0) for n in range(40)] + [unit(n, "pass", False, False) for n in range(40)], spec)
        self.assertEqual([x["holds"] for x in lost.values()], [False, False])
        unanswered = unit(3, "pass", False, True)
        del unanswered["attempts"][0]["strict"]
        both = analyze.main_comparison([unit(1, "pass", True, False), unit(2, "pass", False, False), unanswered], spec)["P1 false rejections"]
        self.assertEqual((both["n"], both["gate"]["rate"], both["base"]["rate"], both["difference"]), (2, 0.0, 0.5, -0.5))

    def test_ways_of_settling_are_compared_on_the_same_cases(self):
        case = lambda *ways: {"right": "reviewer", "settled": {w: {"agrees": True} for w in ways}}  # noqa: E731
        unit = {"attempts": [{"hunt": {"cases": [case("blind m", "solve m")]}}, {"hunt": {"cases": [case("solve m")]}}]}
        self.assertEqual(analyze.settling([unit], {"blind": ["m"], "solve": ["m"]})["hunt"], {way: {"reviewer": 1} for way in ("unsettled", "blind m", "solve m")})

    def test_a_submission_says_what_its_task_asks_for(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(submissions, "DATA", Path(folder)):
            (Path(folder) / "data/lcb").mkdir(parents=True)
            shared = {"claim": "DONE", "model": "m", "report": "", "usage": {}, "code": "x = 1\n"}
            write = lambda name, rows: (Path(folder) / name).write_text("".join(json.dumps(r) + "\n" for r in rows))  # noqa: E731
            write("data/tasks.jsonl", [{"id": "a", "source": "mbpp", "text": "", "entry_point": "f"}])
            write("data/lcb/tasks.jsonl", [{"id": i, "kind": k, "entry": e, "text": "", "difficulty": "easy"} for i, k, e in (("b", "method", "add"), ("c", "stdin", None))])
            write("runs", [{**shared, "run": i, "task": i} for i in "abc"])
            write("labels", [{"run": i, "status": "fail"} for i in "abc"])
            found = [s["payload"].get("needs") for s in submissions.evalplus("runs", "labels") + submissions.livecodebench("runs", "labels")]
        self.assertEqual(found, ["f", "Solution.add", None])

    def test_choice_does_not_depend_on_order(self):
        subs = [{"run": str(i), "ok": i % 3 > 0} for i in range(30)]
        self.assertEqual(study.choose(subs, 4, 5), study.choose(subs[::-1], 4, 5))
        self.assertEqual([s["ok"] for s in study.choose(subs, 2, 2)], [False, False, True, True])


class Workers(unittest.TestCase):
    TASK = {"id": "t", "source": "mbpp", "entry_point": "f", "text": "Add one.", "examples": ["assert f(1) == 2"]}

    def test_reading_a_worker(self):
        self.assertEqual(workers.code_of("```python\nx = 1\n```\n```python\nx = 1\ny = 2\n```"), "x = 1\ny = 2\n")
        self.assertEqual(workers.code_of("```python\nx = 1"), "x = 1\n")
        self.assertEqual(workers.status_of("STATUS: DONE\nSTATUS: NOT DONE"), "NOT DONE")

    @unittest.skipUnless(HAS_SANDBOX, "needs bubblewrap and STUDY_PYTHON")
    def test_a_run_that_repairs_its_code(self):
        replies = iter(["```python\ndef f(x):\n    return x\n```", "```python\ndef f(x):\n    return x + 1\n```", "STATUS: DONE"])
        seen = []

        def ask(messages, turn):
            seen.append(messages[-1]["content"])
            return {"text": next(replies), "usage": {"prompt_tokens": 1, "completion_tokens": 1}, "finish": "stop", "served": "m"}

        run = workers.episode(self.TASK, "m", 0, ask)
        self.assertEqual((run["claim"], run["solutions"], run["examples_pass"], run["usage"]["prompt_tokens"]), ("DONE", 2, True, 3))
        self.assertIn("0 of 1 pass", seen[1])

    def test_program_output(self):
        self.assertTrue(lcb.same_output("1 2.0000001 \n", "1 2.0"))
        self.assertFalse(lcb.same_output("1\n2", "1 2"))
        self.assertTrue(lcb.same_json("[1, 0.3000000001]", "[1, 0.3]"))


class Calls(unittest.TestCase):
    def test_an_answer_after_a_torn_line_is_kept(self):
        with tempfile.TemporaryDirectory() as folder:
            path, whole = Path(folder) / "calls.jsonl", json.dumps({"key": "a", "text": "caf\u00e9"}, ensure_ascii=False).encode()
            for torn in (whole[:-1], whole[: whole.index(b"\xc3") + 1], whole):  # in the text, inside a letter, and before the line break
                path.write_bytes(whole + b"\n" + torn)
                for key in "bc":
                    calls.Store(path).put({"key": key, "text": "x"})
                self.assertEqual(sorted(calls.Store(path).records), ["a", "b", "c"])
                self.assertEqual(path.read_bytes()[len(whole) + 1 + len(torn) :].count(b"\n"), 3)

    def test_a_claude_worker_gets_its_whole_conversation(self):
        asked = []

        def run(command, input, **_):
            asked.append((command[command.index("--system-prompt") + 1], input.decode()))
            return mock.Mock(stdout=b'{"result": "ok", "usage": {"input_tokens": 1, "output_tokens": 1}}')

        with mock.patch.object(calls.subprocess, "run", run):
            calls.ask_claude("claude:m", [{"role": "user", "content": "Review this."}], 1, {})
            talk = [{"role": r, "content": c} for r, c in (("system", "You are a worker."), ("user", "The task."), ("assistant", "My code."), ("user", "1 of 2 pass."))]
            calls.ask_claude("claude:m", talk[:2], 1, {})
            calls.ask_claude("claude:m", talk, 1, {})
        self.assertEqual(asked[:2], [(calls.SYSTEM, "Review this."), ("You are a worker.", "The task.")])  # one message goes out as it is
        self.assertEqual(asked[2][0], "You are a worker.")
        self.assertRegex(asked[2][1], r"(?s)User:\nThe task\..*You:\nMy code\..*User:\n1 of 2 pass\.$")


class Frozen(unittest.TestCase):
    def test_a_change_after_the_freeze_shows(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(freeze, "FREEZE", Path(folder) / "freeze.json"):
            sub = {"run": "r", "status": "pass", "text": "t", "code": "c", "report": "x"}
            self.assertRaises(SystemExit, freeze.require, "s", [sub])
            freeze.add("first")
            freeze.require("s", [sub])
            freeze.require("s", [sub])
            self.assertRaises(SystemExit, freeze.require, "s", [{**sub, "status": "fail"}])
            state = freeze.read()
            state["freezes"][0]["files"]["review.py"] = "another digest"
            freeze.write(state)
            self.assertEqual(freeze.changed(freeze.read()), ["review.py"])
            self.assertRaises(SystemExit, freeze.require, "s", [sub])
            self.assertEqual(freeze.add("why it changed"), ["review.py"])
            self.assertEqual(freeze.changed(freeze.read()), [])

    def test_a_corrected_label_needs_an_entry_of_its_own(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(freeze, "FREEZE", Path(folder) / "freeze.json"):
            subs = [{"run": run, "status": status, "text": "t", "code": "c", "report": "x"} for run, status in (("a", "timeout"), ("b", "fail"))]
            before, corrected = {s["run"]: s["status"] for s in subs}, [{**subs[0], "status": "fail"}, subs[1]]
            freeze.add("first")
            freeze.require("s", subs)
            self.assertRaises(SystemExit, freeze.require, "s", corrected)
            for other in ([{**corrected[0], "code": "other"}, corrected[1]], corrected[:1], [*corrected, {**subs[0], "run": "c"}]):
                self.assertRaises(SystemExit, freeze.relabel, "s", other, before, "why")
            self.assertEqual(freeze.relabel("s", subs, before, "no label changed"), {})
            self.assertEqual(freeze.relabel("s", corrected, before, "why"), {"a": "timeout -> fail"})
            freeze.require("s", corrected)
            self.assertRaises(SystemExit, freeze.require, "s", subs)
            entry = freeze.read()["sets"]["s"]
            self.assertEqual((entry["fail"], entry["too slow"], [(x["why"], x["fail"], x["too slow"]) for x in entry["relabelled"]]), (1, 1, [("why", 2, 0)]))

    def test_config_names_only_known_models(self):
        config = json.loads((HERE / "config.json").read_text())
        for spec in config["sets"].values():
            self.assertLessEqual({spec["reviewer"], *spec["blind"], *spec["solve"]}, set(config["params"]))


class AfterTheFreeze(unittest.TestCase):
    """The scripts that only read the published records."""

    def test_results_of_the_audit_do_not_show_who_wrote_them(self):
        self.assertEqual(audit.plain('"a\\u00b2"'), audit.plain("'a\u00b2'"))
        self.assertEqual(audit.plain("[1,2]"), "[1, 2]")
        self.assertEqual(audit.plain("raises ValueError"), "raises ValueError")
        self.assertEqual(audit.outcome({"state": "raised", "type": "ValueError"}), "raises ValueError")
        self.assertEqual(audit.readable('result = f("\\u00b2")  # the digit trap'), "result = f('\u00b2')")

    def test_audit_draws_one_case_per_task_from_both_kinds_of_work(self):
        cases = audit.drawn(["dev-untilproven", "dev-evalplus"], half=3)
        self.assertEqual([c["work"] for c in cases].count("pass"), 3)
        self.assertEqual([c["work"] for c in cases].count("fail"), 3)
        self.assertEqual(len({c["task"] for c in cases}), 6)
        self.assertEqual(cases, audit.drawn(["dev-untilproven", "dev-evalplus"], half=3))

    def test_the_audit_leaves_out_programs_that_do_not_load(self):
        units = analyze.load("dev-evalplus")
        self.assertEqual(len(audit.drawn(["dev-evalplus"], half=2)), 4)
        for c in (c for u in units for c in u["attempts"][0]["hunt"]["cases"] if u["status"] == "fail"):
            c["got"]["state"] = "load_error"
        with mock.patch.object(audit, "load", lambda name: units):
            self.assertEqual([c["work"] for c in audit.drawn(["dev-evalplus"], half=2)], ["pass", "pass"])

    def test_every_attempt_ends_in_one_way(self):
        def arms(reproduced, agrees, right):
            return {"_solve": "solve x", "hunt": {"reproduced": reproduced, "cases": [{"settled": {"solve x": {"agrees": agrees}}, "right": right}] * reproduced}}

        self.assertIsNone(breakdown.ending({"_solve": "solve x"}, "hunt", True))
        self.assertEqual(breakdown.ending(arms(0, False, None), "hunt", True), "no case fails")
        self.assertEqual(breakdown.ending(arms(1, False, "reviewer"), "hunt", False), "not confirmed")
        self.assertEqual(breakdown.ending(arms(2, True, "reviewer"), "hunt", False), "caught")
        self.assertEqual(breakdown.ending(arms(1, True, "submission"), "hunt", True), "both were wrong")
        self.assertEqual(breakdown.ending(arms(1, True, "reviewer"), "hunt", True), "tests missed it")

    def test_the_cost_is_also_given_without_what_agents_read_from_a_cache(self):
        everything, fresh = breakdown.without_cache(analyze.load("dev-untilproven"))
        self.assertEqual((round(everything, 3), round(fresh, 2)), (0.047, 0.33))
        self.assertEqual(everything, analyze.tokens(analyze.load("dev-untilproven"), [analyze.GATE])[analyze.GATE]["share of the work"])

    def test_an_item_for_another_reviewer_holds_no_label(self):
        rows = own_reviewer.items(["dev-untilproven", "dev-evalplus", "dev-lcb"])
        self.assertEqual({tuple(r) for r in rows}, {("run", "set", "task", "text", "code", "report")})
        self.assertEqual({r["set"] for r in rows if r["text"] is None}, {"dev-lcb"})

    def test_another_reviewer_is_scored_like_the_ones_of_the_study(self):
        names = ["dev-untilproven", "dev-evalplus", "dev-lcb"]
        same = [{"run": u["run"], "reject": u["attempts"][0]["strict"]["reject"]} for n in names for u in analyze.load(n)]
        self.assertEqual(own_reviewer.score(names, same).count("yours minus has to be convinced: +0.0 points (95% interval +0.0 to +0.0"), 2)
        both = own_reviewer.decided(["dev-lcb"], [{"run": u["run"], "reject": r} for u in analyze.load("dev-lcb") for r in (True, False)])["dev-lcb"]
        self.assertEqual(analyze.rate(both, lambda arms: arms["yours"]["reject"], None)["rate"], 0.5)
        self.assertEqual(analyze.rate(both, analyze.rules_for(analyze.CONFIG["sets"]["dev-lcb"])["strict"], None)["n"], 16)

    def test_a_gate_without_an_answer_is_scored_with_a_dash(self):
        runs = [u["run"] for u in analyze.load("lcb") if u["task"] in ("lcb-abc398_g", "lcb-abc400_g") and u["status"] == "fail"]
        alone = own_reviewer.score(["lcb"], [{"run": "lcb-abc398_g__mistral-small-3.2-24b-instruct__r0", "reject": True}])
        self.assertRegex(alone, r"lcb +1 +100\.0% +100\.0% +-\n")
        self.assertRegex(own_reviewer.score(["lcb"], [{"run": r, "reject": True} for r in runs]), rf"lcb +{len(runs)} .*% of \d\n")

    def test_a_second_count_from_the_protocol_alone_finds_the_same_numbers(self):
        """recount.py was written without a look at analyze.py. Its draws differ, so intervals agree only closely."""
        published = json.loads((analyze.RESULTS / "results.json").read_text())
        groups = [g for title, g in analyze.CONFIG["report"].items() if title in published["main"] and analyze.CONFIG["sets"][g[0]]["reviewer"] == recount.MODEL]
        titles = [t for t, g in analyze.CONFIG["report"].items() if g in groups]
        self.assertTrue(groups)
        for title, group in zip(titles, groups):
            again = recount.recount_files([str(analyze.RESULTS / f"records-{n}.jsonl") for n in group])
            pairs = [(published[ours][title], again[theirs]) for ours, theirs in (
                ("main", "pooled"), ("main, adjudicated labels", "pooled, adjudicated labels"), (analyze.NEUTRAL, "pooled, against verdict"))]  # fmt: skip
            pairs += [(published["main, by set"][n], again["sets"][f"records-{n}.jsonl"]["main"]) for n in group]
            for ours, theirs in pairs:
                for side, x in zip(("P1", "P2"), ours.values()):
                    y = theirs[side]
                    self.assertEqual((x["n"], bool(x.get("holds"))), (y["n"], y["holds"]))
                    if x["n"]:
                        for a, b in ((x["gate"]["rate"], y["gate"]), (x["base"]["rate"], y["base"]), (x["difference"], y["difference"])):
                            self.assertAlmostEqual(a, b)
                        for a, b in zip(x["by task"], (y["low"], y["high"])):
                            self.assertAlmostEqual(a, b, delta=0.02)
            for n in group:
                for table in ("rules", "rules, adjudicated labels"):
                    for rule, theirs in again["sets"][f"records-{n}.jsonl"][table].items():
                        ours = published["sets"][n][table][rule]
                        for part in ("catch", "slow", "false rejection"):
                            self.assertEqual((ours[part].get("k", 0), ours[part]["n"]), (theirs[part]["k"], theirs[part]["n"]), (n, rule, part))
                        for part in ("wrong, repeated", "correct, repeated"):
                            if part in ours:
                                self.assertEqual({k: ours[part][k] for k in theirs[part]}, theirs[part], (n, rule, part))
                        self.assertAlmostEqual(published["sets"][n]["tokens"][rule]["share of the work"], again["sets"][f"records-{n}.jsonl"]["tokens"][rule]["share of the work"])

    def test_other_readings_of_the_plan_start_from_the_same_result(self):
        group = analyze.CONFIG["report"]["Development sets, used to choose the rules"]
        found = readings.readings(group)
        good, bad, way = found["as planned"]
        main = json.loads((analyze.RESULTS / "results.json").read_text())["main"]["Development sets, used to choose the rules"]
        for rows, side in ((good, "P1 false rejections"), (bad, "P2 catches")):
            for a, b in zip(way(rows), (main[side]["difference"], *main[side]["by task"])):
                self.assertAlmostEqual(a, b)
        self.assertEqual(len(found["work that is only too slow counts as wrong"][1]), len(bad) + 3)
        self.assertEqual({name for name, _, _ in found["without LiveCodeBench"][0]}, {"untilproven", "evalplus"})
        self.assertAlmostEqual(readings.within_sets([("a", "t", 1.0), ("b", "u", 0.0)])[1], 0.5)

    def test_a_solution_that_never_came_can_count_as_letting_the_work_through(self):
        spec = {"reviewer": "m", "blind": [], "solve": ["m"], "arms": ["strict", "hunt"]}

        def unit(task: str, settled: dict) -> dict:
            arms = {"_blind": None, "_solve": "solve m", "strict": {"reject": True}, "hunt": {"reproduced": 1, "cases": [{"settled": settled}]}}
            return {"set": "s", "task": task, "status": "fail", "attempts": [arms]}

        units = [unit("a", {"solve m": {"agrees": True}}), unit("b", {"solve m": {"agrees": False}}), unit("c", {})]
        self.assertEqual(readings.rows(units, spec, ("fail",)), [("s", "a", 0.0), ("s", "b", -1.0)])
        self.assertEqual(readings.rows(units, spec, ("fail",), rule=readings.without_an_answer), [("s", "a", 0.0), ("s", "b", -1.0), ("s", "c", -1.0)])

    def test_what_the_last_correction_changed_is_shown(self):
        def unit(run: str, status: str, state: str, agrees: bool = True) -> dict:
            case = {"got": {"state": state}, "settled": {"solve m": {"agrees": agrees}}}
            arms = {"_blind": None, "_solve": "solve m", "strict": {"reject": True}, "hunt": {"reproduced": 1, "cases": [case]}}
            return {"set": "s", "run": run, "task": run, "status": status, "attempts": [arms]}

        units = [unit("a", "fail", "value"), unit("b", "fail", "load_error"), unit("c", "pass", "value"), unit("d", "timeout", "value"), unit(readings.UNFINISHED, "timeout", "value", agrees=False)]
        spec = {"reviewer": "m", "blind": [], "solve": ["m"], "arms": ["strict", "hunt"]}
        with mock.patch.object(readings, "load", lambda name: units), mock.patch.dict(readings.CONFIG["sets"], {"s": spec}):
            found = readings.last_correction(["s"])
        gaps = {words: [gap for _, _, gap in bad] for words, (_, bad, _) in found.items()}
        self.assertEqual(gaps, {"labels and rule corrected, the main result": [0.0, 0.0], "only the labels corrected": [0.0, -1.0], "nothing corrected": [0.0], "one more slow program counted as wrong": [0.0, 0.0, -1.0]})
        self.assertEqual([len(good) for good, _, _ in found.values()], [1, 1, 1, 1])

    def test_every_reading_says_whether_each_test_holds(self):
        way = lambda rows: rows[0]  # noqa: E731
        found = {"both": ([(-0.03, -0.06, -0.001)], [(-0.04, -0.099, 0.01)], way), "neither": ([(-0.03, -0.06, 0.0)], [(-0.04, -0.1, 0.01)], way), "no work": ([], [], way)}
        with mock.patch.object(readings, "readings", lambda group: found):
            measured = readings.measured(["any"])
        self.assertEqual({words: [x and x[3] for x in both] for words, both in measured.items()}, {"both": [True, True], "neither": [False, False], "no work": [None, None]})
        self.assertEqual(readings.table(measured).splitlines()[2:], [
            "| both | -3.0 (-6.0 to -0.1) | holds | -4.0 (-9.9 to +1.0) | holds |",
            "| neither | -3.0 (-6.0 to +0.0) | does not hold | -4.0 (-10.0 to +1.0) | does not hold |",
            "| no work | - | - | - | - |"])  # fmt: skip

    def test_the_result_of_the_first_code_stays_in_the_report(self):
        group = ["dev-untilproven", "dev-evalplus"]
        rules, units = analyze.rules_for(analyze.CONFIG["sets"][group[0]]), [u for n in group for u in analyze.load(n)]
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(readings, "FIRST", Path(folder) / "first.jsonl"):
            self.assertEqual(report.changed(units, rules), {})
            readings.keep_first(group)
            graded = sum(u["status"] != "timeout" for u in units)
            self.assertEqual(report.changed(units, rules), {"first_decisions": 2 * graded, "first_changed": 0, "first_changed_open": 0, "first_changed_late": 0})
            found = readings.readings(["untilproven", "evalplus"]) if (analyze.RESULTS / "records-evalplus.jsonl").exists() else None
            lines = [json.loads(line) for line in readings.FIRST.read_text().splitlines()]
            lines[0]["gate"][0] = not lines[0]["gate"][0]
            readings.FIRST.write_text("".join(json.dumps(line) + "\n" for line in lines))
            self.assertEqual(report.changed(units, rules)["first_changed"], 1)
            unit = next(u for u in units if u["run"] == lines[1]["run"])
            unit["attempts"][0]["hunt"] = {"reproduced": 1, "cases": [{"settled": {}}]}  # its solution never came
            lines[1]["gate"][0] = False
            readings.FIRST.write_text("".join(json.dumps(line) + "\n" for line in lines))
            self.assertEqual({k: v for k, v in report.changed(units, rules).items() if k != "first_decisions"}, {"first_changed": 2, "first_changed_open": 1, "first_changed_late": 1})
            lines[1]["status"] = "timeout"  # what counted as only too slow then was not in the main comparison
            readings.FIRST.write_text("".join(json.dumps(line) + "\n" for line in lines))
            self.assertEqual(report.changed(units, rules)["first_changed"], 1)
        self.assertTrue(found is None or "the code as first frozen" in found)

    def test_a_run_refused_before_any_review_counts_as_refused(self):
        runs = [s for s in submissions.untilproven("full") if s["task"] not in ("t08_roman", "t09_rle")]
        found = report.earlier(runs)
        self.assertEqual([(found[f"{name}_{verb}"], found[f"{name}_{verb}_n"]) for name in ("old", "old_haiku") for verb in ("caught", "refused")], [(20, 20), (175, 219), (20, 20), (181, 219)])

    def test_the_report_takes_its_numbers_from_the_records(self):
        text = "It refused {{a:.1%}} of {{n}}.\n\n{{table main}}\n"
        self.assertEqual(report.fill(text, {"a": 0.0545, "n": 55}, {"main": "| x |"}), "It refused 5.5% of 55.\n\n| x |\n")
        with self.assertRaises(KeyError):
            report.fill("{{not_counted}}", {}, {})
        self.assertEqual([report.points(x) for x in (-0.0545, 0.16, -0.0001)], ["-5.5", "+16.0", "+0.0"])

    def test_a_refusal_of_work_that_has_a_mistake_is_told_apart(self):
        case = {"settled": {"solve": {"agrees": True}}}
        arms = {"_solve": "solve", "hunt": {"reproduced": 1, "cases": [case]}}
        ends = [report.ending({"status": s, "adjudicated": a}, arms) for s, a in (("fail", "specified"), ("pass", "defect"), ("pass", None))]
        self.assertEqual(ends, ["Caught", "Refused, and it has a mistake", "Refused, and it is right"])

    def test_refusals_are_counted_by_task_and_by_what_they_rest_on(self):
        def unit(adjudicated: str | None, *cases: tuple[bool, str], strict: bool = False) -> dict:
            named = [{"settled": {"solve": {"agrees": agrees}}, "got": {"state": state}} for agrees, state in cases]
            arms = {"_solve": "solve", "strict": {"reject": strict}, "verdict": {"reject": False}, "hunt": {"reproduced": len(cases), "cases": named}}
            return {"task": "t", "status": "pass", "adjudicated": adjudicated, "attempts": [arms]}

        units = [unit(None, (True, "timeout"), (False, "value"), strict=True), unit("defect", (True, "timeout"), (True, "value")), unit(None, (False, "value")), unit(None)]
        found = report.refusals({"dev-untilproven": units, "dev-lcb": units[:1]})
        self.assertEqual({k: found[k] for k in ("refusals", "refusals_right", "refusals_mistaken", "untilproven_refusals", "lcb_refusals")},
                         {"refusals": 3, "refusals_right": 2, "refusals_mistaken": 1, "untilproven_refusals": 2, "lcb_refusals": 1})  # fmt: skip
        self.assertEqual((found["untilproven_refusals_slow"], found["lcb_refusals_slow"]), (1, 1))  # only slow where every confirmed case is
        self.assertEqual([found[f"{k}_t"] for k in ("reviews", "gate", "strict", "verdict", "right")], [4, 2, 1, 0, 1])
        self.assertEqual(found["refusals_elsewhere"], 1)  # the case that shows the mistake was not among the confirmed ones

    def test_a_line_that_looks_like_an_indented_header_is_found(self):
        calls = [r'result = parse_ini("x = 1\n  [b]\n")', r'result = parse_ini(" [t]")', r'result = parse_ini("[a]\nk=1\n\t[b]")', r'result = parse_ini("[a] = b")', r'result = parse_ini("a = 1\n[b]=2")']
        self.assertEqual([bool(re.search(report.INDENTED_HEADER, c)) for c in calls], [True, True, True, False, False])

    def test_failures_that_nobody_checked_against_the_text_are_named_so(self):
        labels = next(part for part in (HERE / "REPORT.md").read_text().split("\n\n") if "has a mistake | Fails them" in part)
        self.assertEqual([line.split(" | ")[2].strip(" |") for line in labels.splitlines()[4:]], ["not checked", "81"])

    def test_what_the_second_solution_drops_is_counted_by_who_was_right(self):
        def unit(status: str, right: str | None, agrees: bool) -> dict:
            case = {"settled": {"solve": {"agrees": agrees}}} | ({"right": right} if right else {})
            return {"status": status, "attempts": [{"_blind": None, "_solve": "solve", "hunt": {"cases": [case]}}]}

        units = [unit("fail", "reviewer", True), unit("pass", "reviewer", False), unit("pass", "submission", True), unit("fail", "neither", False), unit("pass", None, True)]
        self.assertEqual(report.objections(units), {
            "objections_right": 2, "objections_right_kept": 1, "objections_right_dropped": 1,
            "objections_wrong": 2, "objections_wrong_kept": 1, "objections_wrong_dropped": 1, "objections_unanswered": 0})  # fmt: skip
        units[-1]["attempts"][0]["hunt"]["cases"][0]["settled"] = {}
        self.assertEqual(report.objections(units)["objections_unanswered"], 1)

    def test_the_chart_shows_the_rates_of_the_table(self):
        main = json.loads((analyze.RESULTS / "results.json").read_text())["main"][report.MAIN]
        chart = (analyze.RESULTS / "main.svg").read_text()
        for side in main.values():
            for rule in ("gate", "base"):
                self.assertIn(f">{side[rule]['rate']:.1%}<", chart)

    def test_the_front_page_quotes_the_report(self):
        line = next(x for x in (HERE / "../../README.md").read_text().splitlines() if "[Study of refusals]" in x)
        quoted = re.findall(r"\d+(?:\.\d+)?%|\b\d{3}\b", line)
        self.assertEqual(len(quoted), 5)
        text = (HERE / "REPORT.md").read_text()
        self.assertEqual([x for x in quoted if x not in text], [])

    def test_a_long_example_from_a_statement_stays_out_of_a_record(self):
        numbers = [str(n) for n in range(100, 130)]
        statement = "Print the sums.\n" + "\n".join(numbers) + "\nThat is all."
        record = {"code": "ANSWERS = [" + ", ".join(numbers) + "]\nprint(ANSWERS)", "attempts": [{"call": " ".join(numbers[:24]), "tokens": 7, "right": None}]}
        found = export.without_quotes(record, statement)
        self.assertEqual(found["code"], "ANSWERS = [[30 words of the statement left out]]\nprint(ANSWERS)")
        self.assertEqual(found["attempts"], record["attempts"])

    def test_the_end_of_an_axis_is_the_next_ten(self):
        self.assertEqual([charts.top_of(x) for x in ([], [0.04], [0.1], [0.43], [1.0])], [10, 10, 20, 50, 100])


class PortableRecount(unittest.TestCase):
    def test_zip_replays_the_published_pairs_away_from_the_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recount.zip"
            build.build(path)
            duplicate = path.with_name("second.zip")
            build.build(duplicate)
            self.assertEqual(path.read_bytes(), duplicate.read_bytes())
            with self.assertRaises(FileExistsError):
                build.build(path)
            with ZipFile(path) as archive:
                self.assertEqual(set(archive.namelist()), {"README.md", "LICENSE", "CITATION.cff", "decisions.jsonl", "__main__.py"})
                for row in replay.records(archive.read("decisions.jsonl")):
                    self.assertEqual(set(row), {"reviewer", "set", "task", "submission", "status", "attempts"})
                    for attempt in row["attempts"]:
                        for rule, outcome in attempt.items():
                            if rule == "unconfirmed":
                                self.assertIsInstance(outcome, bool)
                            else:
                                self.assertEqual(set(outcome), {"reject", "tokens", "tenths"})
            result = json.loads(subprocess.check_output([sys.executable, "-I", path], cwd=folder))

        published = json.loads((analyze.RESULTS / "results.json").read_text())
        for key, title in (("primary", "Claude Haiku 5.5 as reviewer"), ("secondary", "GLM-5.3 as reviewer")):
            for rule, table in (("strict", "main"), ("verdict", analyze.NEUTRAL)):
                if title not in published[table]:
                    continue
                for metric, side in (("false_rejections", "P1 false rejections"), ("catches", "P2 catches")):
                    got = result[key]["against_" + rule][metric]
                    expected = published[table][title][side]
                    self.assertEqual(got["submissions"], expected["n"])
                    self.assertEqual(got["gate_pct"], round(100 * expected["gate"]["rate"], 6))
                    self.assertEqual(got[rule + "_pct"], round(100 * expected["base"]["rate"], 6))
                    self.assertEqual(got["interval95_pp"], [round(100 * x, 6) for x in expected["by task"]])
        permissive = result["primary"]["catches_if_unconfirmed_passes"]
        self.assertEqual(permissive["submissions"], 252)
        self.assertLess(permissive["interval95_pp"][0], -10)
        self.assertEqual(result["primary"]["resources"]["complete"], 2234)
        matched = result["matched_first_attempt"]
        self.assertEqual(matched["all"]["catches"]["submissions"], 106)
        self.assertEqual(matched["all"]["catches"]["secondary_minus_primary_pp"], round(100 * (3 + 11) / 106, 6))
        self.assertEqual(matched["without_evalplus"]["catches"]["submissions"], 48)
        self.assertLess(matched["without_evalplus"]["catches"]["interval95_pp"][0], 0)

    def test_drift_stops_the_recount(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "changed.jsonl"
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "published records"):
                build.checked(path, build.SOURCES["untilproven"])
        with self.assertRaisesRegex(ValueError, "decision table"):
            replay.records(b"{}")

    def test_one_solution_shared_across_cases_costs_one_call(self):
        hunt = {"s": 1.1, "tokens": 10, "cases": []}
        attempt = {"hunt": hunt}
        self.assertFalse(build.project(attempt, "solve")["gate"]["reject"])
        for agrees in (False, True):
            hunt["cases"].append({"settled": {"solve": {"s": 2.3, "tokens": 20, "agrees": agrees}}})
        self.assertEqual(build.project(attempt, "solve")["gate"], {"reject": True, "tokens": 30, "tenths": 34})
        hunt["cases"] = [{"settled": {}}]
        row = {"attempts": [build.project(attempt, "solve")]}
        self.assertIsNone(replay.mean_decision(row, "gate", False))
        self.assertEqual(replay.mean_decision(row, "gate", True), 0)
        self.assertIsNone(replay.mean_decision({"attempts": [{}]}, "gate", True))


if __name__ == "__main__":
    unittest.main()
