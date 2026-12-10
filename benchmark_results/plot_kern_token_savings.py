"""Regenerate the README chart with Python and Matplotlib."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FixedFormatter, FixedLocator, NullLocator


RESULTS = Path(__file__).resolve().parent
TOKENIZERS = ("cl100k_base", "o200k_base")
CHARCOAL = "#414141"
YELLOW = "#fff356"
RED = "#e43831"
INK = "#262522"


def savings(reference, output):
    return 100 * (reference - output) / reference


def modern_savings():
    path = RESULTS / "modern" / "modern-benchmark-summary.json"
    rows = json.loads(path.read_text())["summary"]
    totals = {tokenizer: [0, 0] for tokenizer in TOKENIZERS}
    for row in rows:
        if row["representation"] == "kern_compact":
            counts = totals[row["tokenizer"]]
            counts[0] += row["python_tokens"]
            counts[1] += row["representation_tokens"]
    return tuple(savings(*totals[tokenizer]) for tokenizer in TOKENIZERS)


def symbol_table_savings():
    path = RESULTS / "optimization-2026-12-10" / "round2" / "symbols"
    splits = [json.loads((path / name).read_text())["results"] for name in ("train.json", "valid.json")]
    rows = [value["reversible"] for split in splits for value in split.values()]
    return [
        tuple(
            100 * sum(row["variants_ast_equal"][variant][tokenizer + "_saved_vs_raw"] for row in rows)
            / sum(row["raw_tokens_ast_equal"][tokenizer] for row in rows)
            for tokenizer in TOKENIZERS
        )
        for variant in ("original", "selected")
    ]


def main():
    # The original v0.2 totals are pinned in commit 8be2123. The two grammar
    # transitions are paired measurements from the v0.3 and v0.4 README audits.
    milestones = [
        ("v0.2\nMAR 03", (savings(51570, 25659), savings(51677, 25906))),
        ("v0.3\nJUL 23", (savings(2026215, 1976878), savings(2056102, 2009906))),
        ("v0.4\nJUL 23", (savings(1977185, 1911630), savings(2010221, 1946174))),
        ("Compact\nAUG 01", modern_savings()),
        *zip(("First table\nDEC 10", "Improved table\nDEC 10"), symbol_table_savings()),
    ]
    fig = plt.figure(figsize=(14.4, 7.25), facecolor=CHARCOAL)
    fig.text(.076, .919, "Kern token savings", color=YELLOW, fontsize=38, weight="bold")
    fig.text(.078, .862, "Measured milestones from v0.2 to the December prototypes", color=YELLOW, fontsize=18)

    ax = fig.add_axes((.079, .214, .605, .58))
    gradient = LinearSegmentedColormap.from_list("paper", ("#decca1", "#f1e6cd", "#fffefa"))
    ax.imshow(np.linspace(0, 1, 256)[:, None], cmap=gradient, origin="lower", extent=(0, 1, 0, 1),
              transform=ax.transAxes, aspect="auto", interpolation="bicubic", zorder=0)
    ax.set(xlim=(-.53, 5.53), ylim=(1.14, 85), yscale="log")
    ax.set_xticks(range(len(milestones)), [label for label, _ in milestones])
    ax.yaxis.set_major_locator(FixedLocator((2, 3, 5, 10, 20, 50)))
    ax.yaxis.set_major_formatter(FixedFormatter(("2%", "3%", "5%", "10%", "20%", "50%")))
    ax.yaxis.set_minor_locator(NullLocator())
    ax.tick_params(axis="both", colors="#f9f6ef", labelsize=12, length=5, pad=7)
    ax.grid(axis="y", color="white", linewidth=1.3, zorder=1)
    for divider in (.5, 2.5, 3.5):
        ax.axvline(divider, color=INK, alpha=.18, linewidth=1, zorder=2)
    for edge in ax.spines.values():
        edge.set_color("#f9f6ef")
        edge.set_linewidth(1.15)
    ax.set_ylabel("Tokens saved vs. reference", color="#f9f6ef", fontsize=15, labelpad=11)
    ax.text(.98, .95, "LOG SCALE", transform=ax.transAxes, ha="right", va="top", fontsize=11,
            fontweight="bold", color=INK)

    primary = [value[0] for _, value in milestones]
    secondary = [value[1] for _, value in milestones]
    ax.plot([3.90, 4.90], primary[-2:], color="#a72b25", linestyle=(0, (3, 2)), linewidth=1.8, zorder=3)
    ax.scatter(np.arange(len(milestones)) - .10, primary, s=102, color=RED, edgecolor=INK, linewidth=1.15,
               zorder=5, clip_on=False)
    ax.scatter(np.arange(len(milestones)) + .10, secondary, s=77, facecolor="#fff9e9", edgecolor="#a72b25",
               linewidth=1.5, zorder=5, clip_on=False)
    for i, value in enumerate(primary):
        ax.annotate(f"{value:.2f}%", (i, value), xytext=(0, 13), textcoords="offset points", ha="center",
                    va="bottom", fontsize=13, fontweight="bold", color=INK, zorder=6)

    panel = fig.add_axes((.708, .214, .259, .58))
    panel.set_axis_off()
    panel.add_patch(FancyBboxPatch((0, 0), 1, 1, boxstyle="round,pad=0,rounding_size=.073",
                                  transform=panel.transAxes, facecolor="#efebe2", edgecolor="none"))
    panel.text(.076, .92, "Benchmark references", transform=panel.transAxes,
               fontsize=18, weight="bold", color=INK)
    groups = (
        ("v0.2", "Python · HumanEval + MBPP\n538 programs"),
        ("v0.3 and v0.4", "Previous grammar · CodeSearchNet\n19,998 and 20,000 programs"),
        ("Compact", "Python · HumanEval+, MBPP+ and\nBigCodeBench · 1,682 programs"),
        ("Symbol table", "Reversible Kern · CodeSearchNet\n19,422 matching ASTs · prototype"),
    )
    for i, (label, description) in enumerate(groups):
        top = .81 - .194 * i
        panel.plot([.080, .080], [top - .094, top + .018], color=RED, linewidth=2.5,
                   transform=panel.transAxes, solid_capstyle="round")
        panel.text(.119, top, label, transform=panel.transAxes, fontsize=14,
                   weight="bold", va="center", color=INK)
        panel.text(.119, top - .041, description, transform=panel.transAxes,
                   fontsize=11.6, va="top", color=INK, linespacing=1.26)

    legend = fig.add_axes((.078, .045, .889, .070))
    legend.set(xlim=(0, 1), ylim=(0, 1))
    legend.set_axis_off()
    legend.scatter([.01], [.72], s=70, facecolor=RED, edgecolor="#1f1f1f", linewidth=1)
    legend.text(.026, .72, "cl100k_base", color="#f9f6ef", fontsize=12, va="center")
    legend.scatter([.153], [.72], s=62, facecolor="#fff9e9", edgecolor=RED, linewidth=1.4)
    legend.text(.168, .72, "o200k_base", color="#f9f6ef", fontsize=12, va="center")
    legend.plot([.291, .321], [.72, .72], color="#ff726b", linestyle=(0, (3, 2)), linewidth=1.9)
    legend.text(.332, .72, "Shared reference for the symbol-table measurements", color="#f9f6ef", fontsize=12,
                va="center")
    legend.text(.004, .05, "Oct 05 · Precedence audit restored 151 AST matches per profile.", color="#d9d5cc",
                fontsize=11, va="center")

    fig.savefig(RESULTS / "kern-token-savings-history.png", dpi=150, metadata={"Title": "Kern token savings"})
    plt.close(fig)


if __name__ == "__main__":
    main()
