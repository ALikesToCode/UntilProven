"""Compare two results the way a reader would: 1 equals 1.0, floats agree within 1e-6, a tuple equals a list.

A result can also be an error, written `raises ValueError`. Cases often catch the error themselves and leave
its name in `result`, so the text "raises ValueError" means the same.

What a program prints is text. A reviewer who expects it to print 1 often writes the number and not '1', so
claims about printed output are compared as text.
"""

import math
import re
from decimal import Decimal, InvalidOperation

NAMES = {
    "set": set, "frozenset": frozenset, "float": float, "complex": complex, "tuple": tuple,
    "list": list, "dict": dict, "range": range, "inf": math.inf, "nan": math.nan,
}  # fmt: skip


def literal(text):
    return eval(compile(text, "<literal>", "eval"), {"__builtins__": NAMES})


def same_output(a, b):
    """Is printed text the same? Line by line without outer blanks. Numbers with a decimal point may differ by 1e-6."""
    left, right = ([line.split() for line in text.strip().split("\n")] for text in (a, b))
    if len(left) != len(right):
        return False
    for x, y in zip(left, right):
        if len(x) != len(y):
            return False
        for u, v in zip(x, y):
            if u == v:
                continue
            if "." not in u + v:
                return False
            try:
                p, q = Decimal(u), Decimal(v)
            except InvalidOperation:
                return False
            if not (p.is_finite() and q.is_finite()):
                return False
            if abs(p - q) > Decimal("1e-6") * max(1, abs(q)):
                return False
    return True


def same(a, b, depth=0):
    if depth > 40:
        return a == b
    if isinstance(a, bool) and isinstance(b, bool):
        return a == b
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b and not isinstance(a, (list, tuple, dict, set, str))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if a == b:
            return True
        if isinstance(a, int) and isinstance(b, int):
            return False  # whole numbers are the same or not, however large they are
        try:
            return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6) or (a != a and b != b)
        except OverflowError:
            return False
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y, depth + 1) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k], depth + 1) for k in a)
    try:
        return bool(a == b)
    except BaseException:
        return False


def error_name(value):
    """`ValueError` for "raises ValueError", "ValueError" or "ValueError('...')", otherwise None."""
    m = re.match(r"(?:raise[sd]?\s+)?([A-Za-z_][\w.]*(?:Error|Exception))\b", value.strip()) if isinstance(value, str) else None
    return m.group(1).split(".")[-1] if m else None


def claimed_error(text):
    """The error in a claim of the form `raises SomeError`. Empty when no error is named, None for a value."""
    if not text.startswith("raises"):
        return None
    words = text.split()
    return words[1].strip("`.,()").split(".")[-1] if len(words) > 1 else ""


def agree(a, b, printed=False):
    """Do two claimed results, each a literal or `raises SomeError`, say the same? `printed`: they stand for output."""
    ea, eb = claimed_error(a), claimed_error(b)
    try:
        va = None if ea is not None else literal(a)
        vb = None if eb is not None else literal(b)
    except BaseException:
        return False
    if ea is None and eb is None and (same_output(str(va), str(vb)) if printed else same(va, vb)):
        return True
    ea = error_name(va) if ea is None else ea
    eb = error_name(vb) if eb is None else eb
    return ea is not None and ea == eb
