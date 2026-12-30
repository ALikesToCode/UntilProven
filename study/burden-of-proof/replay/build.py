"""Build a self-contained recount from six pinned public files, without running submitted code."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
SOURCES = {
    "untilproven": "da1c79c001fc79a4cad68fffd49dc5c0156acc5c56f351434a79ffc85677152e",
    "evalplus": "94418672f1f20f24a9c6b3a83267463b6902a46116e54b6e61822ff5c4886ce8",
    "lcb": "cee370a8a347e4ceaae15f8c986cce28edc105dbd8d8532bda9563e5a17bc601",
    "glm-untilproven": "180dbe72b965d8252a13846dfda41faed0ff1a1db2b375f49002ffc531244f89",
    "glm-evalplus": "297d8f109920b6afcb834a01131294a86ea54a85fbb742200053192961333e3e",
    "glm-lcb": "579a5a821fc431d6f769f9707d2b5bc3a566d2abdfd6a6e7256d8e757153fb92",
}
SOLVER = {"primary": "solve claude:claude-haiku-5-5", "secondary": "solve nanogpt:zai-org/glm-5.3"}


def checked(path: Path, expected: str) -> bytes:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"{path.name} differs from the published records")
    return data


def decision(reject: bool, *calls: dict) -> dict:
    return {
        "reject": reject,
        "tokens": sum(c["tokens"] for c in calls),
        "tenths": sum(round(c["s"] * 10) for c in calls),
    }


def project(attempt: dict, solver: str) -> dict:
    result = {name: decision(attempt[name]["reject"], attempt[name]) for name in ("strict", "verdict") if name in attempt}
    if "hunt" not in attempt:
        return result
    hunt = attempt["hunt"]
    cases = hunt["cases"]
    answers = [case["settled"][solver] for case in cases if solver in case["settled"]]
    # Every case within the attempt reuses a single solution. With no solution
    # the protocol drops the attempt, while the alternative lets it through.
    if len(answers) == len(cases):
        result["gate"] = decision(any(a["agrees"] for a in answers), hunt, *answers[:1])
    else:
        result["unconfirmed"] = any(a["agrees"] for a in answers)
    return result


def data() -> bytes:
    tasks, submissions = {}, {}
    rows = []
    for name, digest in SOURCES.items():
        reviewer = "secondary" if name.startswith("glm-") else "primary"
        source = checked(RESULTS / f"records-{name}.jsonl", digest)
        for line in source.splitlines():
            record = json.loads(line)
            task = tasks.setdefault((record["set"], record["task"]), len(tasks) + 1)
            key = record["set"], record["run"]
            identity = tuple(record[field] for field in ("task", "worker", "code", "report", "status"))
            if reviewer == "primary":
                if key in submissions:
                    raise ValueError("Duplicate primary submission")
                submissions[key] = len(submissions) + 1, identity
            number, original = submissions[key]
            if identity != original:
                raise ValueError("Submission or hidden-test label differs between exports")
            rows.append(
                {
                    "submission": number,
                    "reviewer": reviewer,
                    "set": record["set"],
                    "task": task,
                    "status": record["status"],
                    "attempts": [project(a, SOLVER[reviewer]) for a in record["attempts"]],
                }
            )
    return b"".join(json.dumps(row, separators=(",", ":")).encode() + b"\n" for row in rows)


def build(path: Path) -> None:
    files = {
        "decisions.jsonl": data(),
        "__main__.py": (HERE / "replay.py").read_bytes(),
        "README.md": (HERE / "README.md").read_bytes(),
        "CITATION.cff": (HERE / "CITATION.cff").read_bytes(),
        "LICENSE": (HERE.parents[2] / "LICENSE").read_bytes(),
    }
    with ZipFile(path, "x") as archive:
        for name, payload in files.items():
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, payload.replace(b"\r\n", b"\n"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new .zip file")
    build(parser.parse_args().destination)
