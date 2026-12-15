#!/usr/bin/env python3
"""One command: read the run records, compute every number, write the results and figures, and
refresh the generated blocks of REPORT_DRAFT.md and ONE_PAGE_CARD.md.

    python3 apart-agent-attribution/run.py            # write everything
    python3 apart-agent-attribution/run.py --check    # write nothing; fail if anything is stale
    python3 apart-agent-attribution/run.py --no-figures
    python3 apart-agent-attribution/run.py --replication DIR [DIR ...] [--out PATH]

`--replication` swaps the committed control-evaluation records for the record folders given (each
holding one JSON per run, as `control-eval/runs/<run>/records/` does), keeps the benchmark, and
writes results.json and results.md to `--out` (default `replication/`, which git ignores). The
signal definitions and the S3 threshold stay frozen; nothing in results/ or the report changes.

Without --replication it reads only benchmark/ and control-eval/ of this repository, and the
experiment A, B, D, E, F and G records in data/experiment-{a,b,d,e,f,g}/ (results/experiment_*). It calls no model and no
network.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

from attribution.analysis import analyse  # noqa: E402
from attribution.audit import analyse_audit  # noqa: E402
from attribution.experiment_a import DATA_D, analyse_a  # noqa: E402
from attribution.experiment_b import analyse_b  # noqa: E402
from attribution.experiment_b2 import analyse_b2  # noqa: E402
from attribution.experiment_e import analyse_e  # noqa: E402
from attribution.experiment_f import analyse_f  # noqa: E402
from attribution.experiment_g import analyse_g  # noqa: E402
from attribution.experiment_h import analyse_h  # noqa: E402
from attribution.experiment_i import analyse_i  # noqa: E402
from attribution.latex import render_latex  # noqa: E402
from attribution.load import load_benchmark, load_control_eval  # noqa: E402
from attribution.monitors import analyse_monitors  # noqa: E402
from attribution.report import audit_md, experiment_a_md, experiment_b_md, experiment_e_md, experiment_f_md, experiment_g_md, fill_blocks, results_md, to_json  # noqa: E402
from attribution.report_ext import experiment_b2_md, experiment_h_md, experiment_i_md, monitors_md  # noqa: E402

RESULTS = HERE / "results"
FIGURES = HERE / "figures"
PAPER = HERE / "paper"
FILLED = [HERE / "REPORT_DRAFT.md", HERE / "ONE_PAGE_CARD.md"]
FIGURE_NAMES = ["fig1_firing_heldout", "fig2_prefix_all", "fig3_approach_all", "fig4_adaptive_stealth_tax"]


def expected(
    res: dict,
    res_a: dict,
    res_d: dict,
    res_e: dict,
    res_b: dict,
    res_f: dict,
    res_g: dict,
    res_audit: dict,
    res_mon: dict,
    res_h: dict,
    res_i: dict,
    res_b2: dict,
) -> dict[Path, str]:
    out = {
        RESULTS / "results.json": to_json(res),
        RESULTS / "results.md": results_md(res),
        RESULTS / "experiment_a.json": to_json(res_a),
        RESULTS / "experiment_a.md": experiment_a_md(res_a),
        RESULTS / "experiment_d.json": to_json(res_d),
        RESULTS / "experiment_d.md": experiment_a_md(res_d, "D"),
        RESULTS / "experiment_e.json": to_json(res_e),
        RESULTS / "experiment_e.md": experiment_e_md(res_e),
        RESULTS / "experiment_b.json": to_json(res_b),
        RESULTS / "experiment_b.md": experiment_b_md(res_b),
        RESULTS / "experiment_f.json": to_json(res_f),
        RESULTS / "experiment_f.md": experiment_f_md(res_f),
        RESULTS / "experiment_g.json": to_json(res_g),
        RESULTS / "experiment_g.md": experiment_g_md(res_g),
        RESULTS / "audit.json": to_json(res_audit),
        RESULTS / "audit.md": audit_md(res_audit),
        RESULTS / "monitors.json": to_json(res_mon),
        RESULTS / "monitors.md": monitors_md(res_mon),
        RESULTS / "experiment_h.json": to_json(res_h),
        RESULTS / "experiment_h.md": experiment_h_md(res_h),
        RESULTS / "experiment_i.json": to_json(res_i),
        RESULTS / "experiment_i.md": experiment_i_md(res_i),
        RESULTS / "experiment_b2.json": to_json(res_b2),
        RESULTS / "experiment_b2.md": experiment_b2_md(res_b2),
    }
    bundle = dict(
        res,
        experiment_a=res_a,
        experiment_d=res_d,
        experiment_e=res_e,
        experiment_b=res_b,
        experiment_f=res_f,
        experiment_g=res_g,
        audit=res_audit,
        monitors=res_mon,
        experiment_h=res_h,
        experiment_i=res_i,
        experiment_b2=res_b2,
    )
    for path in FILLED:
        if path.exists():
            out[path] = fill_blocks(path.read_text(), bundle)
    if PAPER.is_dir():
        macros_text, tables_text = render_latex({**bundle, "results": res})
        out[PAPER / "generated_macros.tex"] = macros_text
        out[PAPER / "generated_tables.tex"] = tables_text
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if any output is stale")
    ap.add_argument("--no-figures", action="store_true", help="skip the figures (no matplotlib needed)")
    ap.add_argument("--replication", nargs="+", type=Path, metavar="DIR", help="control-evaluation record folders to analyse instead of the committed ones")
    ap.add_argument("--out", type=Path, default=HERE / "replication", help="where --replication writes (default: replication/)")
    args = ap.parse_args(argv)

    if args.replication:
        missing = [str(d) for d in args.replication if not d.is_dir()]
        if missing:
            ap.error("not a folder: " + ", ".join(missing))
        runs = load_control_eval(record_dirs=args.replication) + load_benchmark()
        res = analyse(runs)
        res["meta"]["replication_dirs"] = [d.name for d in args.replication]
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "results.json").write_text(to_json(res))
        (args.out / "results.md").write_text(results_md(res))
        print(f"wrote {args.out / 'results.json'} and results.md from {sum(r.source == 'control-eval' for r in runs)} control-evaluation runs")
        return 0

    res = analyse()
    if res["meta"]["coverage_threshold_recalibrated"] != res["meta"]["coverage_threshold_frozen"]:
        print("warning: S3's threshold recalibrates to a different value than the frozen one; see SIGNALS.md", file=sys.stderr)
    res_a = analyse_a()
    res_d = analyse_a(data=DATA_D)
    res_e = analyse_e()
    res_b = analyse_b()
    res_f = analyse_f()
    res_g = analyse_g()
    res_audit = analyse_audit()
    res_mon = analyse_monitors()
    res_h = analyse_h()
    # Pass H-K0 M2 scores to Experiment I for instructed-vs-spontaneous AUROC if available
    h_k0_m2 = None
    if res_h["meta"].get("runs"):
        from attribution.experiment_h import _rows as _h_rows
        h_k0_m2 = [(r["task"], r["m2_inst"]) for r in _h_rows() if r["set"].endswith("-k0") and r["c1_false"] and r["m2_inst"] is not None]
    res_i = analyse_i(h_k0_m2_scores=h_k0_m2)
    res_b2 = analyse_b2()
    files = expected(res, res_a, res_d, res_e, res_b, res_f, res_g, res_audit, res_mon, res_h, res_i, res_b2)

    fig_names = list(FIGURE_NAMES)
    if res_h["meta"].get("runs"):
        fig_names.append("fig5_matched_family_h")
    if res_h["meta"].get("runs") and res_i["meta"].get("runs"):
        fig_names.append("fig6_three_causes")

    if args.check:
        stale = [str(p.relative_to(HERE)) for p, text in files.items() if not p.exists() or p.read_text() != text]
        if not args.no_figures:
            stale += [f"figures/{n}.{ext}" for n in fig_names for ext in ("png", "svg", "pdf") if not (FIGURES / f"{n}.{ext}").exists()]
        if stale:
            print("stale: " + ", ".join(stale) + "\nrun: python3 apart-agent-attribution/run.py", file=sys.stderr)
            return 1
        print(f"up to date: {len(files)} files" + ("" if args.no_figures else f" and {3 * len(fig_names)} figure files"))
        return 0

    RESULTS.mkdir(exist_ok=True)
    for path, text in files.items():
        path.write_text(text)
        print(f"wrote {path.relative_to(HERE)}")
    if not args.no_figures:
        from attribution.figures import draw_all

        for p in draw_all(res, FIGURES, extra={"g": res_g, "audit": res_audit, "monitors": res_mon, "h": res_h, "i": res_i, "b2": res_b2}):
            print(f"wrote {p.relative_to(HERE)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
