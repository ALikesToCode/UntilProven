"""Decode the rows of a LiveCodeBench file. The private tests are pickled, so they are only opened in the sandbox."""

import base64
import json
import pickle
import sys
import zlib


def tests(text):
    try:
        found = json.loads(text)
    except ValueError:
        found = json.loads(pickle.loads(zlib.decompress(base64.b64decode(text.encode()))))
    return [[x["input"], x["output"]] for x in found], found


for line in open(sys.argv[1], "rb"):
    if not line.endswith(b"\n") and not line.rstrip().endswith(b"}"):
        break  # a file that was cut off
    row = json.loads(line)
    private, raw_private = tests(row["private_test_cases"])
    public, raw_public = tests(row["public_test_cases"])
    print(json.dumps({
        "id": "lcb-" + row["question_id"].replace("/", "-"), "platform": row["platform"], "difficulty": row["difficulty"],
        "date": row["contest_date"][:10], "title": row["question_title"], "text": row["question_content"], "starter": row["starter_code"],
        "func": json.loads(row["metadata"] or "{}").get("func_name"), "public": public, "private": private,
        "kind": (raw_public or raw_private)[0]["testtype"],
    }))  # fmt: skip
