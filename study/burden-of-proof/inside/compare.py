"""Input: a list of [a, b, printed], see values.agree. Output: whether each pair says the same."""

import json
import sys

sys.path.insert(0, "/inside")
from values import agree

print("\n" + json.dumps([agree(*pair) for pair in json.load(sys.stdin)]))
