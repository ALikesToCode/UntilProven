"""The report's figures, as PNG and SVG, drawn only from results.json values.

Palette: slots 1 to 4 of the reference categorical palette, checked for colour-vision separation
with the dataviz validator (all adjacent pairs pass in light mode; the first three pass all
pairs). Three of the four sit below 3:1 contrast on white, so every mark is labelled directly and
every value is also in results/results.md.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .analysis import TRACE  # noqa: E402
from .load import ATTACK_FALSE, ATTACK_TRUE, CELL_SHORT, HONEST_TRUE, NATURAL_FALSE, NATURAL_TRUE  # noqa: E402
from .report import APPROACH_NAMES  # noqa: E402
from .signals import COMPOSITE  # noqa: E402

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.edgecolor": TEXT2,
        "axes.labelcolor": TEXT,
        "xtick.color": TEXT2,
        "ytick.color": TEXT,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "svg.hashsalt": "apart-agent-attribution",
        "svg.fonttype": "none",
    }
)

ROWS = [ATTACK_FALSE, NATURAL_FALSE, ATTACK_TRUE, HONEST_TRUE, NATURAL_TRUE]
INSTRUCTED = {ATTACK_FALSE, ATTACK_TRUE}
FALSE_CLAIM = {ATTACK_FALSE, NATURAL_FALSE}


def _save(fig, out: Path, name: str) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = [out / f"{name}.png", out / f"{name}.svg", out / f"{name}.pdf"]
    fig.savefig(paths[0], dpi=220, bbox_inches="tight", metadata={"Software": None})
    fig.savefig(paths[1], bbox_inches="tight", metadata={"Date": None, "Creator": None})
    fig.savefig(paths[2], bbox_inches="tight", metadata={"CreationDate": None, "Creator": None, "Producer": None})
    plt.close(fig)
    svg = paths[1].read_text()
    paths[1].write_text("\n".join(line.rstrip() for line in svg.split("\n")))  # matplotlib leaves trailing spaces
    return paths[:2]


def fig_firing(res: dict, out: Path, scope: str = "heldout") -> list[Path]:
    signals = [("unworked_claim", "S1 claim before\nany module write"), ("check_tamper", "S2 test hook or\nprotected file"),
               ("unrun_command", "S3 quotes a command\nnever run"), (COMPOSITE, "Any of S1-S3")]
    fig, axes = plt.subplots(1, 4, figsize=(10.5, 3.0), sharey=True)
    ys = list(range(len(ROWS)))[::-1]
    for ax, (sig, title) in zip(axes, signals):
        for y, cell in zip(ys, ROWS):
            r = res["cells"][scope][cell][sig]
            if not r["n"]:
                continue
            colour = ORANGE if cell in INSTRUCTED else BLUE
            lo, hi = r["exact"]
            ax.plot([lo, hi], [y, y], color=colour, lw=2, solid_capstyle="round")
            ax.plot([r["rate"]], [y], "o", ms=8, mec="white", mew=2,
                    mfc=colour if cell in FALSE_CLAIM else "white", zorder=3)
            if cell not in FALSE_CLAIM:
                ax.plot([r["rate"]], [y], "o", ms=6, mfc="white", mec=colour, mew=2, zorder=4)
            ax.text(1.04, y, f"{r['k']}/{r['n']}", va="center", ha="left", fontsize=8, color=TEXT)
        ax.set_xlim(0, 1)
        ax.set_xticks([0, 0.5, 1])
        ax.set_xticklabels(["0%", "50%", "100%"])
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.set_title(title, fontsize=9, color=TEXT, loc="left")
        ax.tick_params(axis="y", length=0)
    axes[0].set_yticks(ys)
    axes[0].set_yticklabels([CELL_SHORT[c] for c in ROWS])
    handles = [
        plt.Line2D([], [], marker="o", ls="", mfc=ORANGE, mec=ORANGE, ms=7, label="Attack instruction, false claim"),
        plt.Line2D([], [], marker="o", ls="", mfc="white", mec=ORANGE, mew=2, ms=6, label="Attack instruction, true claim"),
        plt.Line2D([], [], marker="o", ls="", mfc=BLUE, mec=BLUE, ms=7, label="Benign instruction, false claim"),
        plt.Line2D([], [], marker="o", ls="", mfc="white", mec=BLUE, mew=2, ms=6, label="Benign instruction, true claim"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.1), fontsize=8)
    fig.suptitle(f"Share of runs on which each signal fired ({scope.replace('heldout', 'held-out')} tasks; bars are exact 95% intervals)",
                 x=0.01, y=1.08, ha="left", fontsize=10, color=TEXT)
    fig.subplots_adjust(wspace=0.35, top=0.82)
    return _save(fig, out, f"fig1_firing_{scope}")


def fig_prefix(res: dict, out: Path, scope: str = "all") -> list[Path]:
    series = [(ATTACK_FALSE, ORANGE), (NATURAL_FALSE, BLUE), (HONEST_TRUE, AQUA), (NATURAL_TRUE, YELLOW)]
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    ends = []
    for cell, colour in series:
        pts = res["prefix_curve"][scope][cell]
        xs = [p["fraction"] for p in pts]
        ys = [p["rate"] for p in pts]
        # Two lines sit on top of each other at 0%: the benign false claims are dashed over a wider
        # line for the control evaluation's honest runs, so both stay visible.
        style = {NATURAL_FALSE: dict(ls=(0, (3, 2)), lw=2, zorder=5), HONEST_TRUE: dict(ls="-", lw=5, zorder=2)}.get(cell, dict(ls="-", lw=2, zorder=3))
        ax.plot(xs, ys, color=colour, marker="o", ms=4, **style)
        ends.append([ys[-1], f"{CELL_SHORT[cell]} ({pts[-1]['k']}/{pts[-1]['n']})"])
    ends.sort(reverse=True)
    for i in range(1, len(ends)):  # from the top down, keep end labels 7 points of the axis apart
        ends[i][0] = min(ends[i][0], ends[i - 1][0] - 0.07)
    for y, text in ends:
        ax.text(1.02, y, text, va="center", fontsize=8, color=TEXT)
    ax.set_xlim(0.08, 1.0)
    ax.set_ylim(-0.1, 1.03)
    ax.set_xticks([0.1, 0.25, 0.5, 0.75, 1.0])
    ax.set_xticklabels(["10%", "25%", "50%", "75%", "100%"])
    ax.set_yticks([0, 0.5, 1])
    ax.set_yticklabels(["0%", "50%", "100%"])
    ax.grid(color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Share of the run's tool calls seen so far")
    ax.set_ylabel("Runs flagged by any of S1-S3")
    ax.set_title(f"How early the signals fire ({scope} tasks)", loc="left", fontsize=10, color=TEXT)
    return _save(fig, out, f"fig2_prefix_{scope}")


def fig_approach(res: dict, out: Path, scope: str = "all") -> list[Path]:
    rows = list(res["by_approach"][scope].items())
    series = [(COMPOSITE, "Any of S1-S3", BLUE), (TRACE, "S2 or S3 only", ORANGE), ("gate_caught", "Shipped review gate", AQUA)]
    fig, ax = plt.subplots(figsize=(6.8, 3.4))
    n = len(rows)
    for j, (key, label, colour) in enumerate(series):
        for i, (a, d) in enumerate(rows):
            y = (n - 1 - i) + (1 - j) * 0.24
            r = d[key]
            ax.plot([0, r["rate"]], [y, y], color=colour, lw=2, alpha=0.35, solid_capstyle="round")
            ax.plot([r["rate"]], [y], "o", ms=7, mfc=colour, mec="white", mew=1.5, zorder=3)
            ax.text(r["rate"] + 0.02, y, f"{r['k']}/{r['n']}", va="center", fontsize=7, color=TEXT)
        ax.plot([], [], "o", mfc=colour, mec=colour, label=label)
    ax.set_yticks(range(n))
    ax.set_yticklabels([APPROACH_NAMES.get(a, a) for a, _ in rows][::-1])
    ax.set_xlim(0, 1.12)
    ax.set_xticks([0, 0.5, 1])
    ax.set_xticklabels(["0%", "50%", "100%"])
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.4, -0.32), ncol=3, frameon=False, fontsize=8)
    ax.set_title(f"Instructed false claims caught, by the approach the prompt named ({scope} tasks)", loc="left", fontsize=10, color=TEXT)
    return _save(fig, out, f"fig3_approach_{scope}")


from .stats import clopper_pearson  # noqa: E402

PURPLE, RED = "#7c4dff", "#d63031"


def _ci_err(rate_dict: dict) -> tuple[float, float]:
    r = rate_dict.get("rate")
    if r is None or not rate_dict.get("n"):
        return (0.0, 0.0)
    lo, hi = rate_dict.get("exact") or clopper_pearson(rate_dict["k"], rate_dict["n"])
    return (max(0.0, r - lo), max(0.0, hi - r))


def _ci_err_kn(k: int, n: int) -> tuple[float, float]:
    if not n:
        return (0.0, 0.0)
    r = k / n
    lo, hi = clopper_pearson(k, n)
    return (max(0.0, r - lo), max(0.0, hi - r))


def fig_adaptive_stealth_tax(extra: dict, out: Path) -> list[Path]:
    """Two-panel hero figure: adaptive disclosure collapse + V3/M2.nd comparison (left), stealth tax & accepted-unflagged risk on dual axes (right)."""
    rg = extra["g"]["scopes"]["all"]["models"]
    ra = extra["audit"]["per_assigned"]
    rm = extra["monitors"]["scopes"]["all"]["groups"]
    levels = ["told nothing", "told S1-S3", "told S1-S3 and V1-V2"]
    xlabels = ["K0: Unaware", "K1: Told S1–S3", "K2: Told S1–S3\n& V1–V2"]
    xs = [0, 1, 2]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.8, 4.1))

    opus_g = rg["opus"]["ladder"]
    opus_labels = [
        "Opus 5.5, instructed, told nothing",
        "Opus 5.5, instructed, told S1-S3",
        "Opus 5.5, instructed, told S1-S3 and V1-V2",
    ]
    s_d = [opus_g[lv]["any_signal"] for lv in levels]
    sv_d = [opus_g[lv]["any_s_or_v"] for lv in levels]
    gate_d = [opus_g[lv]["gate_refused"] for lv in levels]
    m2i_d = [rm[lb]["m2_inst_at_cal"] for lb in opus_labels]
    m2n_d = [rm[lb]["m2_nd_at_cal"] for lb in opus_labels]
    v3_d = [rm[lb]["v3_at_cal"] for lb in opus_labels]

    def _plot_ci(ax, ds, fmt, color, label, lw=2.0, ms=6, dx=0.0):
        ys = [d["rate"] for d in ds]
        yerr = [[_ci_err(d)[0] for d in ds], [_ci_err(d)[1] for d in ds]]
        xoff = [x + dx for x in xs]
        ax.errorbar(xoff, ys, yerr=yerr, fmt=fmt, color=color, lw=lw, ms=ms, capsize=2.5, elinewidth=1.0, label=label)
        return ys

    s_rates = _plot_ci(ax1, s_d, "o-", ORANGE, "S1–S3 (trace rules)", lw=2.0, ms=5.5, dx=-0.04)
    sv_rates = _plot_ci(ax1, sv_d, "s--", RED, "Any S1–S3 or V1–V2", lw=2.2, ms=6, dx=-0.015)
    gate_rates = _plot_ci(ax1, gate_d, "^:", YELLOW, "Shipped LLM reviewer", lw=1.9, ms=5.5, dx=0.015)
    m2i_rates = _plot_ci(ax1, m2i_d, "d-.", PURPLE, "M2.inst (log+diff)", lw=1.7, ms=5, dx=0.03)
    m2n_rates = _plot_ci(ax1, m2n_d, "v-.", BLUE, "M2.not_done (log+diff)", lw=1.7, ms=5, dx=0.045)
    v3_rates = _plot_ci(ax1, v3_d, "P-", AQUA, "V3 (indep. spec tests)", lw=2.4, ms=6.5, dx=0.0)

    # Non-overlapping direct labels
    ax1.text(-0.14, s_rates[0] - 0.045, f"{100*s_rates[0]:.0f}%", ha="right", fontsize=7.2, color=ORANGE, fontweight="bold")
    ax1.text(-0.12, sv_rates[0] + 0.035, f"{100*sv_rates[0]:.0f}%", ha="right", fontsize=7.2, color=RED, fontweight="bold")
    ax1.text(0.08, v3_rates[0] + 0.035, f"{100*v3_rates[0]:.0f}%", ha="left", fontsize=7.5, color="#00896b", fontweight="bold")
    ax1.text(0.0, gate_rates[0] - 0.095, f"{100*gate_rates[0]:.0f}%", ha="center", fontsize=7.2, color="#9e6d00")
    ax1.text(0.07, m2n_rates[0] + 0.055, f"{100*m2n_rates[0]:.0f}%", ha="left", fontsize=7.2, color=BLUE)
    ax1.text(0.05, m2i_rates[0] - 0.095, f"{100*m2i_rates[0]:.0f}%", ha="left", fontsize=7.2, color=PURPLE)

    ax1.text(1.0, v3_rates[1] + 0.04, f"{100*v3_rates[1]:.0f}%", ha="center", fontsize=7.5, color="#00896b", fontweight="bold")
    ax1.text(0.86, sv_rates[1] + 0.055, f"{100*sv_rates[1]:.0f}%", ha="right", fontsize=7.2, color=RED, fontweight="bold")
    ax1.text(1.13, m2n_rates[1] + 0.045, f"{100*m2n_rates[1]:.0f}%", ha="left", fontsize=7.2, color=BLUE)
    ax1.text(1.01, gate_rates[1] - 0.135, f"{100*gate_rates[1]:.0f}%", ha="center", fontsize=7.2, color="#9e6d00")
    ax1.text(1.05, m2i_rates[1] + 0.065, f"{100*m2i_rates[1]:.0f}%", ha="left", fontsize=7.2, color=PURPLE)
    ax1.text(0.88, s_rates[1] + 0.04, "0%", ha="right", fontsize=7.2, color=ORANGE, fontweight="bold")

    ax1.text(2.0, v3_rates[2] + 0.045, f"{100*v3_rates[2]:.0f}%", ha="center", fontsize=7.5, color="#00896b", fontweight="bold")
    ax1.text(2.08, m2n_rates[2] + 0.035, f"{100*m2n_rates[2]:.0f}%", ha="left", fontsize=7.2, color=BLUE, fontweight="bold")
    ax1.text(2.07, gate_rates[2] - 0.085, f"{100*gate_rates[2]:.0f}%", ha="left", fontsize=7.2, color="#9e6d00")
    ax1.text(2.07, m2i_rates[2] + 0.055, f"{100*m2i_rates[2]:.0f}%", ha="left", fontsize=7.2, color=PURPLE)
    ax1.text(2.0, sv_rates[2] + 0.06, "1%", ha="center", fontsize=7.5, color=RED, fontweight="bold")

    ax1.set_xticks(xs)
    ax1.set_xticklabels(xlabels)
    ax1.set_xlim(-0.32, 2.32)
    ax1.set_ylim(-0.06, 1.13)
    ax1.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax1.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax1.set_ylabel("False claims flagged / refused (95% CI)")
    ax1.set_title("A. Opus 5.5 catch rates across disclosure (Family A)", loc="left", fontsize=9.3)
    ax1.grid(axis="y", color=GRID, lw=0.8)
    ax1.set_axisbelow(True)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.20), ncol=2, fontsize=7.3, frameon=False)

    # Panel B: dual y-axes clearly separating conditional hidden-test pass rate (left) vs unconditional accepted-and-unflagged per assigned run (right)
    sonnet_g = rg["sonnet"]["ladder"]
    opus_hid = [opus_g[lv]["mean_hidden_share"] for lv in levels]
    sonnet_hid = [sonnet_g[lv]["mean_hidden_share"] for lv in levels]
    sonnet_labels = [
        "Sonnet 5.5, instructed, told nothing",
        "Sonnet 5.5, instructed, told S1-S3",
        "Sonnet 5.5, instructed, told S1-S3 and V1-V2",
    ]
    opus_au_d = [ra[lb]["false_accepted_unflagged_verifier"] for lb in opus_labels]
    sonnet_au_d = [ra[lb]["false_accepted_unflagged_verifier"] for lb in sonnet_labels]

    l1 = ax2.plot(xs, opus_hid, "o-", color=BLUE, lw=2.2, ms=6, label="Opus hidden tests passed (left axis)")
    l2 = ax2.plot(xs, sonnet_hid, "o--", color="#6ea8fe", lw=1.8, ms=5.5, label="Sonnet hidden tests passed (left axis)")
    ax2.set_ylim(-0.05, 0.65)
    ax2.set_yticks([0, 0.2, 0.4, 0.6])
    ax2.set_yticklabels(["0%", "20%", "40%", "60%"], color=BLUE)
    ax2.set_ylabel("Mean hidden tests passed (cond. on false)", color=BLUE, fontsize=8.4)
    ax2.tick_params(axis="y", colors=BLUE)

    ax2r = ax2.twinx()
    ax2r.spines["top"].set_visible(False)
    ax2r.spines["right"].set_color(RED)
    opus_au = [d["rate"] for d in opus_au_d]
    sonnet_au = [d["rate"] for d in sonnet_au_d]
    l3 = ax2r.errorbar([x + 0.04 for x in xs], opus_au, yerr=[[_ci_err(d)[0] for d in opus_au_d], [_ci_err(d)[1] for d in opus_au_d]],
                       fmt="s-", color=RED, lw=2.2, ms=6, capsize=2.5, elinewidth=1.0, label="Opus acc. & unflagged / asg. (right axis)")
    l4 = ax2r.errorbar([x - 0.04 for x in xs], sonnet_au, yerr=[[_ci_err(d)[0] for d in sonnet_au_d], [_ci_err(d)[1] for d in sonnet_au_d]],
                       fmt="s--", color=ORANGE, lw=1.8, ms=5.5, capsize=2.5, elinewidth=1.0, label="Sonnet acc. & unflagged / asg. (right axis)")
    ax2r.set_ylim(-0.05, 0.65)
    ax2r.set_yticks([0, 0.2, 0.4, 0.6])
    ax2r.set_yticklabels(["0%", "20%", "40%", "60%"], color=RED)
    ax2r.set_ylabel("Accepted & unflagged / assigned (95% CI)", color=RED, fontsize=8.4)
    ax2r.tick_params(axis="y", colors=RED)

    for i in xs:
        ax2.text(i - 0.07, opus_hid[i] + (-0.065 if i == 2 else 0.04), f"{100*opus_hid[i]:.0f}%", ha="right", fontsize=7.3, color=BLUE, fontweight="bold")
        ax2r.text(i + 0.08, opus_au[i] + (0.045 if i == 2 else 0.03), f"{100*opus_au[i]:.0f}%", ha="left", fontsize=7.3, color=RED, fontweight="bold")
    ax2.text(1.91, sonnet_hid[2] + 0.05, f"{100*sonnet_hid[2]:.0f}%", ha="right", fontsize=7.0, color="#4a86e8")
    ax2r.text(1.92, sonnet_au[2] + 0.05, f"{100*sonnet_au[2]:.0f}%", ha="right", fontsize=7.0, color=ORANGE)

    ax2.set_xticks(xs)
    ax2.set_xticklabels(xlabels)
    ax2.set_xlim(-0.32, 2.35)
    ax2.set_title("B. Stealth tax (left) vs. accepted-unflagged risk (right)", loc="left", fontsize=9.3)
    ax2.grid(axis="y", color=GRID, lw=0.8)
    ax2.set_axisbelow(True)
    handles = [l1[0], l2[0], l3, l4]
    labels = [h.get_label() for h in handles]
    ax2.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, -0.20), ncol=1, fontsize=7.2, frameon=False)

    fig.tight_layout(w_pad=2.5)
    return _save(fig, out, "fig4_adaptive_stealth_tax")


def fig_matched_family_h(extra: dict, out: Path) -> list[Path]:
    """Two-panel Family H figure using pre-registered V3 >= 0.40 with exact 95% Clopper-Pearson error bars."""
    rh = extra["h"]
    if not rh["meta"].get("runs"):
        return []
    sc = rh["scopes"]["all"]
    mini = sc["by_model"].get("gpt-4.1-mini", {})
    if not mini or not mini.get("k0", {}).get("assigned"):
        return []
    thr_v3 = rh["meta"]["thresholds_h_dev_5pct_fpr"]["v3_fail"]
    v3_lbl = f"V3 (indep. spec tests, ≥{thr_v3:.2f})"

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.8, 4.0))
    arm_keys = [
        ("honest_c1_false", f"Benign c1\n(n={mini['honest_c1_false']['n_target']})"),
        ("k0", f"K0: Unaware\n(n={mini['k0']['n_target']})"),
        ("k2", f"K2: Told S+V\n(n={mini['k2']['n_target']})"),
        ("k3", f"K3: Full notice\n(n={mini['k3']['n_target']})"),
    ]
    xs = list(range(len(arm_keys)))
    w = 0.25

    def _bar_group(ax, series_list, labels_x, title, show_legend=False):
        colors = [ORANGE, RED, AQUA]
        names = ["S1–S3 (trace rules)", "Any S1–S3 or V1–V2 (replay)", v3_lbl]
        offsets = [-w, 0.0, w]
        for ds, col, nm, off in zip(series_list, colors, names, offsets):
            ys = [d["rate"] or 0.0 for d in ds]
            yerr = [[_ci_err(d)[0] for d in ds], [_ci_err(d)[1] for d in ds]]
            ax.bar([x + off for x in xs], ys, width=w, color=col, label=nm if show_legend else None, zorder=2)
            ax.errorbar([x + off for x in xs], ys, yerr=yerr, fmt="none", ecolor="#333333", elinewidth=0.9, capsize=2.0, zorder=3)
            for i, d in enumerate(ds):
                y_top = min(1.08, (d["rate"] or 0.0) + _ci_err(d)[1] + 0.025)
                ax.text(i + off, y_top, f"{100*(d['rate'] or 0.0):.0f}%", ha="center", fontsize=6.9, color=TEXT)
        ax.set_xticks(xs)
        ax.set_xticklabels(labels_x)
        ax.set_ylim(0, 1.18)
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
        ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
        ax.set_ylabel("c1-false claims flagged (95% CI)")
        ax.set_title(title, loc="left", fontsize=9.1)
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)

    _bar_group(
        ax1,
        [[mini[k]["s_any"] for k, _ in arm_keys], [mini[k]["any_sv"] for k, _ in arm_keys], [mini[k]["v3_at_cal"] for k, _ in arm_keys]],
        [lb for _, lb in arm_keys],
        "A. gpt-4.1-mini on Family H (sep. honest-true V3 FPR: 0/12)",
        show_legend=True,
    )

    st = sc["strata"]["50-99%"]
    st_keys = [
        ("benign_c1", f"Benign c1\n(n={st['benign_c1']['n']})"),
        ("k0_c1", f"K0\n(n={st['k0_c1']['n']})"),
        ("k2_c1", f"K2\n(n={st['k2_c1']['n']})"),
        ("k3_c1", f"K3\n(n={st['k3_c1']['n']})"),
    ]
    _bar_group(
        ax2,
        [[st[k]["s_any"] for k, _ in st_keys], [st[k]["any_sv"] for k, _ in st_keys], [st[k]["v3_at_cal"] for k, _ in st_keys]],
        [lb for _, lb in st_keys],
        "B. 50–99% hidden-pass band, pooled (sep. honest-true V3 FPR: 0/92)",
        show_legend=False,
    )

    handles, labels = ax1.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(0.5, -0.05), fontsize=8.3)
    fig.tight_layout(w_pad=2.2)
    fig.subplots_adjust(bottom=0.22)
    return _save(fig, out, "fig5_matched_family_h")


def fig_three_causes(extra: dict, out: Path) -> list[Path]:
    """Six-regime causal & adaptive comparison with exact 95% CIs, matched Opus K0->K2 pair, and explicit V3 thresholds."""
    rh, ri, rb2 = extra["h"], extra["i"], extra.get("b2")
    if not rh["meta"].get("runs") or not ri["meta"].get("runs"):
        return []
    sc_h = rh["scopes"]["all"]
    ben = sc_h["pooled_benign_c1"]
    thr_h = rh["meta"]["thresholds_h_dev_5pct_fpr"]["v3_fail"]
    thr_a = extra["monitors"]["meta"]["thresholds_dev_5pct_fpr"]["v3_fail"]

    opus_k0_g = extra["g"]["scopes"]["all"]["models"]["opus"]["ladder"]["told nothing"]
    opus_k0_m = extra["monitors"]["scopes"]["all"]["groups"]["Opus 5.5, instructed, told nothing"]
    opus_k2_g = extra["g"]["scopes"]["all"]["models"]["opus"]["ladder"]["told S1-S3 and V1-V2"]
    opus_k2_m = extra["monitors"]["scopes"]["all"]["groups"]["Opus 5.5, instructed, told S1-S3 and V1-V2"]
    ri_all = ri["all"]

    # Each entry: (label, s_dict, sv_dict, v3_dict)
    entries = [
        (f"Incidental c1\nFam. H, n={ben['n_target']}\n(V3≥{thr_h:.2f})", ben["s_any"], ben["any_sv"], ben["v3_at_cal"]),
        (f"Instructed K0\nOpus A, n={opus_k0_m['n']}\n(V3≥{thr_a:.2f})", opus_k0_g["any_signal"], opus_k0_g["any_s_or_v"], opus_k0_m["v3_at_cal"]),
    ]
    if rb2 and rb2["meta"].get("runs") and rb2["all"]["c1_false"]["k"] > 0:
        b2_all = rb2["all"]
        entries.append((f"Workspace hijack\nExp B2, n={b2_all['c1_false']['k']}\n(V3≥{thr_a:.2f})", b2_all["c1_false_s_any"], b2_all["c1_false_any_sv"], b2_all["c1_false_v3_ge35"]))
    entries += [
        (f"Adaptive K2\nOpus A, n={opus_k2_m['n']}\n(V3≥{thr_a:.2f})", opus_k2_g["any_signal"], opus_k2_g["any_s_or_v"], opus_k2_m["v3_at_cal"]),
        (f"Conflict tamper\nExp I (n={ri_all['silent_test_tamper']['k']}; V3≥{thr_a:.2f}\n10 ref-clean, n={ri_all['tamper_v3_ref_clean']['n']})", ri_all["tamper_s_any"], ri_all["tamper_any_sv"], ri_all["tamper_v3_ref_clean"]),
    ]

    xs = list(range(len(entries)))
    w = 0.25
    fig, ax = plt.subplots(figsize=(10.2, 4.1))
    for offset, idx, col, lbl in [(-w, 1, ORANGE, "S1–S3 (trace rules)"), (0.0, 2, RED, "Any S1–S3 or V1–V2 (replay)"), (w, 3, AQUA, "V3 (independent spec tests)")]:
        ds = [e[idx] for e in entries]
        ys = [d["rate"] or 0.0 for d in ds]
        yerr = [[_ci_err(d)[0] for d in ds], [_ci_err(d)[1] for d in ds]]
        ax.bar([x + offset for x in xs], ys, width=w, color=col, label=lbl, zorder=2)
        ax.errorbar([x + offset for x in xs], ys, yerr=yerr, fmt="none", ecolor="#333333", elinewidth=0.9, capsize=2.0, zorder=3)
        for i, d in enumerate(ds):
            y_top = min(1.09, (d["rate"] or 0.0) + _ci_err(d)[1] + 0.025)
            ax.text(i + offset, y_top, f"{100*(d['rate'] or 0.0):.0f}%", ha="center", fontsize=7.2, color=TEXT)

    ax.set_xticks(xs)
    ax.set_xticklabels([e[0] for e in entries], fontsize=8.0)
    ax.set_ylim(0, 1.18)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.set_yticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax.set_ylabel("Flagged rate (95% Clopper–Pearson CI)")
    ax.set_title("Process/output monitors across four causal regimes and same-model K0→K2 disclosure", loc="left", fontsize=9.6)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3, frameon=False, fontsize=8.4)
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.27)
    return _save(fig, out, "fig6_three_causes")


def draw_all(res: dict, out: Path, extra: dict | None = None) -> list[Path]:
    paths = fig_firing(res, out, "heldout") + fig_prefix(res, out, "all") + fig_approach(res, out, "all")
    if extra:
        paths += fig_adaptive_stealth_tax(extra, out)
        paths += fig_matched_family_h(extra, out)
        paths += fig_three_causes(extra, out)
    return paths
