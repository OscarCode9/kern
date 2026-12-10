"""Regenerate the README chart with Python and Matplotlib."""

import json
from math import floor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator


RESULTS = Path(__file__).resolve().parent
TOKENIZERS = ("cl100k_base", "o200k_base")
CHARCOAL = "#414141"
YELLOW = "#fff356"
RED = "#df332b"
INK = "#262522"
IVORY = "#f9f6ef"


def main():
    data = json.loads((RESULTS / "kern-token-savings-history.json").read_text())
    stages = data["stages"]
    totals = {
        tokenizer: [stage["tokens_on_common_cases"][tokenizer] for stage in stages]
        for tokenizer in TOKENIZERS
    }
    relative_tokens = {
        tokenizer: [100 * count / counts[0] for count in counts]
        for tokenizer, counts in totals.items()
    }
    fig = plt.figure(figsize=(14.4, 7.25), facecolor=CHARCOAL)
    fig.text(.076, .919, "Kern token use over time", color=YELLOW, fontsize=36, weight="bold")
    fig.text(.078, .862, "Same programs at every milestone · lower is better", color=YELLOW, fontsize=18)

    ax = fig.add_axes((.089, .215, .595, .575))
    gradient = LinearSegmentedColormap.from_list("paper", ("#decca1", "#f1e6cd", "#fffefa"))
    ax.imshow(
        np.linspace(0, 1, 256)[:, None], cmap=gradient, origin="lower", extent=(0, 1, 0, 1),
        transform=ax.transAxes, aspect="auto", interpolation="bicubic", zorder=0,
    )
    lowest = min(min(values) for values in relative_tokens.values())
    ax.set(xlim=(-.26, len(stages) - .72), ylim=(floor(lowest) - 1, 102.4))
    ax.set_xticks(
        range(len(stages)),
        [f'{stage["date"].upper()}\n{stage["label"]}' for stage in stages],
    )
    ax.tick_params(axis="both", colors=IVORY, labelsize=12, length=5, pad=7)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    ax.grid(axis="y", color="white", linewidth=1.3, zorder=1)
    ax.axhline(100, color=INK, alpha=.26, linewidth=1.1, zorder=2)
    for edge in ax.spines.values():
        edge.set_color(IVORY)
        edge.set_linewidth(1.15)
    ax.set_ylabel("Tokens used (v0.2 = 100)", color=IVORY, fontsize=15, labelpad=11)

    for tokenizer, offset, color, marker_fill in (
        ("cl100k_base", -.035, "#ac2923", RED),
        ("o200k_base", .035, "#4d4b44", "#fff9e9"),
    ):
        x = np.arange(len(stages)) + offset
        y = relative_tokens[tokenizer]
        ax.plot(x[:-1], y[:-1], color=color, linewidth=2.1, zorder=3)
        ax.plot(x[-2:], y[-2:], color=color, linestyle=(0, (4, 2)), linewidth=2.1, zorder=3)
        ax.scatter(x, y, s=80, facecolor=marker_fill, edgecolor=color, linewidth=1.4, zorder=4)
    for index, value in enumerate(relative_tokens["cl100k_base"]):
        label = "100" if index == 0 else f"{value:.1f}"
        ax.annotate(
            label, (index, value), xytext=(0, 10), textcoords="offset points",
            ha="center", va="bottom", fontsize=13, fontweight="bold", color=INK,
        )

    panel = fig.add_axes((.708, .215, .259, .575))
    panel.set_axis_off()
    panel.add_patch(FancyBboxPatch(
        (0, 0), 1, 1, boxstyle="round,pad=0,rounding_size=.073",
        transform=panel.transAxes, facecolor="#efebe2", edgecolor="none",
    ))
    panel.text(.084, .925, "Same Python programs", transform=panel.transAxes,
               fontsize=16, weight="bold", color=INK, va="top")
    panel.text(.084, .835, f'{data["common_cases"]:,} of {data["input_cases"]:,} tested',
               transform=panel.transAxes, fontsize=13, color=INK, va="top")
    panel.text(.084, .771, "Every revision compiled back to the\nsame normalized Python AST.",
               transform=panel.transAxes, fontsize=11.4, color=INK, va="top", linespacing=1.3)
    panel.plot([.084, .916], [.60, .60], color="#c7beaa", linewidth=1, transform=panel.transAxes)
    panel.text(.084, .542, "March → December", transform=panel.transAxes,
               fontsize=16, weight="bold", color=INK, va="top")
    for index, tokenizer in enumerate(TOKENIZERS):
        y = .448 - index * .185
        first, last = totals[tokenizer][0], totals[tokenizer][-1]
        panel.text(.084, y, tokenizer, transform=panel.transAxes,
                   fontsize=11.3, color=INK, va="top")
        panel.text(.084, y - .049, f"{first:,} → {last:,}", transform=panel.transAxes,
                   fontsize=14.7, weight="bold", color=INK, va="top")
        panel.text(.084, y - .108, f"{100 * (first - last) / first:.2f}% fewer tokens",
                   transform=panel.transAxes, fontsize=11.3, color="#8e2d25", va="top")

    legend = (
        Line2D([], [], color="#ff726b", marker="o", markerfacecolor=RED, label="cl100k_base"),
        Line2D([], [], color="#ded9cd", marker="o", markerfacecolor="#fff9e9", label="o200k_base"),
        Line2D([], [], color="#ded9cd", linestyle=(0, (4, 2)), label="December symbol-table prototype"),
    )
    fig.legend(
        handles=legend, loc="lower left", bbox_to_anchor=(.087, .078), ncol=3,
        frameon=False, fontsize=12, labelcolor=IVORY, borderaxespad=0,
    )
    fig.text(.089, .043, "December counts the entire symbol-table header. Exact totals appear in the panel.",
             fontsize=11, color="#d9d5cc")

    fig.savefig(RESULTS / "kern-token-savings-history.png", dpi=150, metadata={"Title": "Kern token use over time"})
    plt.close(fig)


if __name__ == "__main__":
    main()
