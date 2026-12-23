"""Draw the two charts of the report from the published records: `python3 charts.py`.

results/main.svg    the two rules of the main comparison, on every set and on all of them together
results/rules.svg   every kind of rule by what it catches and what it wrongly refuses

`python3 charts.py "Development sets, used to choose the rules" FOLDER` draws another group of config.json.
Standard library only, and the same records give the same files.
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

from analyze import BASE, CONFIG, GATE, RESULTS, by_status, load, main_comparison, rate, rules_for, values

BLUE, ORANGE = "#257de0", "#f47230"  # the gate and the sceptical reviewer, in every chart
INK, SOFT, GRID, AXIS, GRAY = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#8f8f8f"
NAMES = {
    "untilproven": "UntilProven tasks", "evalplus": "EvalPlus", "lcb": "LiveCodeBench",
    "glm-untilproven": "UntilProven tasks", "glm-evalplus": "EvalPlus", "glm-lcb": "LiveCodeBench",
    "dev-untilproven": "UntilProven tasks", "dev-evalplus": "EvalPlus", "dev-lcb": "LiveCodeBench",
}  # fmt: skip
SERIES = ((GATE, BLUE, "A rejection needs a confirmed counterexample"), (BASE, ORANGE, "The reviewer has to be convinced"))
PLAIN = {
    "verdict": "Plain verdict", "strict": "Has to be convinced", "counter, claimed": "One counterexample, not run",
    "counter, solve": "One counterexample, confirmed", "hunt, unsettled": "Five cases, not confirmed",
    "hunt, blind": "Five cases, checked by hand", "hunt, solve": "Five cases, confirmed", "tests, solve": "Five cases without seeing the code",
}  # fmt: skip


class Svg:
    def __init__(self, width: int, height: int, title: str):
        self.head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" '
                     f'font-family="system-ui, -apple-system, \'Segoe UI\', sans-serif">\n<title>{escape(title)}</title>\n'
                     f'<rect width="{width}" height="{height}" fill="#ffffff"/>\n')  # fmt: skip
        self.parts: list[str] = []

    def text(self, x: float, y: float, words: str, size: int = 12, color: str = INK, anchor: str = "start", bold: bool = False, halo: bool = False) -> None:
        weight = (' font-weight="600"' if bold else "") + (' stroke="#ffffff" stroke-width="4" stroke-linejoin="round" paint-order="stroke"' if halo else "")
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}"{weight}>{escape(words)}</text>')

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1, dash: str = "") -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{width}" stroke-linecap="round"{extra}/>')

    def dot(self, x: float, y: float, color: str, r: float = 5) -> None:
        self.parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{color}" stroke="#ffffff" stroke-width="2"/>')

    def write(self, path: Path) -> None:
        path.write_text(self.head + "\n".join(self.parts) + "\n</svg>\n")
        print("wrote", path)


def top_of(shares: list[float]) -> int:
    """The end of an axis in percent: the next multiple of ten above the largest value."""
    return min(100, max(10, 10 * int(max(shares, default=0) * 10 + 1)))


def main_chart(group: list[str], reviewer: str, path: Path) -> None:
    spec, sets = CONFIG["sets"][group[0]], {n: load(n) for n in group}
    rows = [("All three sets", [u for units in sets.values() for u in units])] + [(NAMES[n], units) for n, units in sets.items()]
    compared = [main_comparison(units, spec) for _, units in rows]  # both rules on the same submissions, as in the report
    many = spec["attempts"] > 1
    svg = Svg(860, 372, f"Correct work refused and wrong work caught by two rules, {reviewer}")
    svg.text(24, 32, f"What each rule refuses and what it catches, {reviewer}", 16, bold=True)
    svg.text(24, 52, ("Mean of three attempts" if many else "One attempt") + " per submission. The lines are 95% intervals, drawn by task.", 12, SOFT)
    x = 24
    for _, color, words in SERIES:
        svg.dot(x + 5, 76, color)
        svg.text(x + 16, 80, words, 12)
        x += 36 + 6.3 * len(words)
    for status, side, title, left in (("pass", "P1 false rejections", "Correct work refused (lower is better)", 170), ("fail", "P2 catches", "Wrong work caught (higher is better)", 530)):
        found = [[c[side]["gate"], c[side]["base"]] for c in compared]
        end = 100 if status == "fail" else top_of([r["by task"][1] for pair in found for r in pair if r["n"]])
        place = lambda share, left=left, end=end: left + 300 * share * 100 / end  # noqa: E731
        svg.text(left, 116, title, 13, bold=True)
        for n in range(6 if end % 50 == 0 or end == 10 else 5):
            tick = end * n / (5 if end % 50 == 0 or end == 10 else 4)
            svg.line(place(tick / 100), 130, place(tick / 100), 336, AXIS if n == 0 else GRID)
            svg.text(place(tick / 100), 354, f"{tick:g}%", 11, SOFT, "middle")
        for n, pair in enumerate(found):
            y = 156 + 52 * n
            if status == "pass":
                svg.text(24, y + 4, rows[n][0], 13, bold=n == 0)
            for (_, color, _), r, dy in zip(SERIES, pair, (-9, 9)):
                if not r["n"]:
                    if dy < 0:
                        svg.text(left + 8, y + 4, "no wrong work in this set" if status == "fail" else "no correct work in this set", 11, SOFT)
                    continue
                low, high = r["by task"]
                svg.line(place(low), y + dy, place(high), y + dy, color, 2)
                svg.dot(place(r["rate"]), y + dy, color)
                if n == 0:
                    right = place(high) + 10 < left + 266
                    svg.text(place(high) + 10 if right else place(low) - 10, y + dy + 4, f"{r['rate']:.1%}", 12, bold=True, anchor="start" if right else "end")
    svg.write(path)


def majority(units: list[dict], rule) -> float:
    votes = [v for u in units if (v := values(u, rule))]
    return sum(2 * sum(v) > len(v) for v in votes) / max(1, len(votes))


def rules_chart(group: list[str], reviewer: str, path: Path) -> None:
    spec, units = CONFIG["sets"][group[0]], [u for n in group for u in load(n)]
    rules, good, bad = rules_for(spec), by_status(units, "pass"), by_status(units, "fail")
    points = {PLAIN[n]: (rate(good, rules[n], None)["rate"], rate(bad, rules[n], None)["rate"]) for n in PLAIN if n in rules and rate(bad, rules[n], None)["n"]}
    if spec["attempts"] > 1:
        points["Has to be convinced, majority of 3"] = (majority(good, rules[BASE]), majority(bad, rules[BASE]))
    left, top, width, height = 76, 92, 740, 372
    end = top_of([x for x, _ in points.values()])
    low = max(0, 10 * int(min(y for _, y in points.values()) * 10) - 10)
    px = lambda x: left + width * x * 100 / end  # noqa: E731
    py = lambda y: top + height * (100 - y * 100) / (100 - low)  # noqa: E731
    svg = Svg(860, 520, f"Every rule by correct work refused and wrong work caught, {reviewer}")
    svg.text(24, 32, f"Every kind of rule on the same submissions, {reviewer}", 16, bold=True)
    svg.text(24, 52, "All three sets together. The best place is the top left corner.", 12, SOFT)
    step = 10 if 100 - low <= 60 else 20
    for tick in range(low, 101, step):
        svg.line(left, py(tick / 100), left + width, py(tick / 100), AXIS if tick == low else GRID)
        svg.text(left - 10, py(tick / 100) + 4, f"{tick}%", 11, SOFT, "end")
    parts = 5 if end % 50 == 0 or end == 10 else 4
    for n in range(parts + 1):
        svg.text(px(end * n / parts / 100), top + height + 20, f"{end * n / parts:g}%", 11, SOFT, "middle")
    svg.text(left + width / 2, top + height + 42, "Correct work refused", 12, SOFT, "middle")
    svg.text(24, top - 16, "Wrong work caught", 12, SOFT)
    svg.line(px(0.05), top, px(0.05), top + height, SOFT, 1.5, "6 4")
    svg.text(px(0.05) + 6, top + height - 8, "target: at most 5%", 11, SOFT)
    svg.line(left, py(0.9), left + width, py(0.9), SOFT, 1.5, "6 4")
    svg.text(left + width, py(0.9) - 6, "target: at least 90%", 11, SOFT, "end")
    together: dict[tuple[int, int], list[str]] = {}
    for name, (x, y) in points.items():  # rules that decide alike share one mark and one label
        together.setdefault((round(px(x)), round(py(y))), []).append(name)
    points = {" / ".join(names): points[names[0]] for names in together.values()}
    marks = [(px(x), py(y)) for x, y in points.values()]
    boxes = [(x - 7, y - 7, x + 7, y + 7) for x, y in marks]
    boxes += [(px(0.05) + 4, top + height - 20, px(0.05) + 110, top + height - 4), (left + width - 112, py(0.9) - 18, left + width, py(0.9) - 2)]
    main = {name: color for name in points for rule, color in ((GATE, BLUE), (BASE, ORANGE)) if PLAIN[rule] in name.split(" / ")}
    for (name, _), (x, y) in sorted(zip(points.items(), marks), key=lambda p: (p[0][0] not in main, p[1])):
        size = 6.4 * len(name)
        spots = []
        for far in (0, 14, 28, 42, 56):
            for dx, dy in ((1, 0), (-1, 0), (1, -1), (1, 1), (-1, -1), (-1, 1), (0, -1), (0, 1)):
                if far and not dy:
                    continue
                a = x + 11 if dx > 0 else x - 11 - size if dx < 0 else x - size / 2
                b = y + dy * (16 + far) if not dx or far else y + dy * 10
                box = (a, b - 8, a + size, b + 6)
                hit = sum(max(0, min(box[2], o[2]) - max(box[0], o[0])) * max(0, min(box[3], o[3]) - max(box[1], o[1])) for o in boxes)
                out = max(0, left + 4 - box[0]) + max(0, box[2] - left - width) + max(0, top - box[1]) + max(0, box[3] - top - height)
                spots.append((hit + 50 * out + far, far, box, a, b))
        _, far, box, a, b = min(spots, key=lambda s: s[0])
        boxes.append(box)
        if far:
            svg.line(x, y, min(max(x, a), a + size), b - 7 if b > y else b + 5, AXIS)
        svg.dot(x, y, main.get(name, GRAY), 6 if name in main else 5)
        svg.text(a, b + 4, name, 12, INK if name in main else SOFT, bold=name in main, halo=True)
    svg.write(path)


if __name__ == "__main__":
    title = sys.argv[1] if len(sys.argv) > 1 else "Claude Haiku 5.5 as reviewer"
    folder = Path(sys.argv[2]) if len(sys.argv) > 2 else RESULTS
    main_chart(CONFIG["report"][title], title, folder / "main.svg")
    rules_chart(CONFIG["report"][title], title, folder / "rules.svg")
