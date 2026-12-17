"""Regenerate the README chart from matched historical and adaptive results."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MultipleLocator, PercentFormatter


RESULTS = Path(__file__).resolve().parent
TOKENIZERS = ("cl100k_base", "o200k_base")
CHARCOAL = "#414141"
YELLOW = "#fff356"
INK = "#262522"
IVORY = "#f9f6ef"
REFERENCES = (
    ("python", "Original Python", "#ab2923", "#ff746d", "o"),
    ("generated_python", "Generated Python", "#006761", "#6ee1cc", "s"),
)


def savings(tokens, baseline):
    return 100 * (1 - tokens / baseline)


def main():
    data = json.loads((RESULTS / "kern-token-savings-history.json").read_text())
    dense = json.loads((RESULTS / "optimization-2026-12-17/results.json").read_text())["combined"]
    adaptive = json.loads((RESULTS / "adaptive/history.json").read_text())["combined"]
    totals = dense["totals"]
    if (dense["cases"] != data["common_cases"]
            or totals["python"] != data["python_original_tokens_on_common_cases"]
            or totals["public"] != data["stages"][-1]["tokens_on_common_cases"]):
        raise ValueError("Dense results use a different set of reference counts")
    if (adaptive["cases"] != dense["cases"] or any(
            adaptive["totals"][k] != totals[k] for k in ("python", "generated_python", "kern", "public"))):
        raise ValueError("Adaptive results use a different set of reference counts")
    stages = data["stages"] + [
        {"date": "Dec 17", "label": label, "prototype": True,
         "tokens_on_common_cases": totals[key]}
        for key, label in (("local_edits", "Local"), ("all", "Shared"))
    ]
    latest = adaptive["totals"]["with_compact"]
    stages.extend([
        {"date": "Dec 17", "label": "Adaptive", "prototype": True,
         "tokens_on_common_cases": adaptive["totals"]["adaptive"]},
        {"date": "Dec 17", "label": "Adaptive compact", "prototype": True,
         "tokens_on_common_cases": latest},
    ])
    fig = plt.figure(figsize=(18.5, 7.6), facecolor=CHARCOAL)
    fig.text(.075, .915, "Kern token savings over time", color=YELLOW, fontsize=34, weight="bold")
    fig.text(.077, .858, f'{dense["cases"]:,} matched programs   ·   o200k_base   ·   Higher means more tokens saved',
             color=YELLOW, fontsize=17)

    ax = fig.add_axes((.080, .215, .59, .575))
    gradient = LinearSegmentedColormap.from_list("paper", ("#decca1", "#f1e6cd", "#fffefa"))
    ax.imshow(
        np.linspace(0, 1, 256)[:, None], cmap=gradient, origin="lower", extent=(0, 1, 0, 1),
        transform=ax.transAxes, aspect="auto", interpolation="bicubic", zorder=0,
    )
    ax.set(xlim=(-.48, len(stages) - .52), ylim=(0, 72))
    ax.set_xticks(
        range(len(stages)),
        ["\n".join([stage["date"].upper(), *stage["label"].split()]) for stage in stages],
    )
    ax.tick_params(axis="both", colors=IVORY, labelsize=10, length=5, pad=7)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.yaxis.set_major_formatter(PercentFormatter(xmax=100, decimals=0))
    ax.grid(axis="y", color="white", linewidth=1.3, zorder=1)
    for edge in ax.spines.values():
        edge.set_color(IVORY)
        edge.set_linewidth(1.15)
    ax.set_ylabel("Tokens saved", color=IVORY, fontsize=14, labelpad=10)

    legend = []
    for key, name, color, bright, marker in REFERENCES:
        baseline = totals[key]["o200k_base"]
        y = [savings(s["tokens_on_common_cases"]["o200k_base"], baseline) for s in stages]
        for i in range(1, len(stages)):
            style = (0, (4, 2)) if stages[i].get("prototype") else "-"
            ax.plot([i - 1, i], y[i-1:i+1], color=color, linewidth=2.4, linestyle=style, zorder=3)
        ax.scatter(range(len(stages)), y, s=85, facecolor=bright, edgecolor=color,
                   marker=marker, linewidth=1.6, zorder=4)
        for index, value in enumerate(y):
            ax.annotate(f"{value:.1f}%", (index, value), xytext=(0, 10), textcoords="offset points",
                        ha="center", va="bottom", fontsize=12.5, fontweight="bold", color=color)
        legend.append(Line2D([], [], color=bright, marker=marker, label=f"vs. {name.lower().replace('python', 'Python')}"))

    panel = fig.add_axes((.696, .215, .27, .575))
    panel.set_axis_off()
    panel.add_patch(FancyBboxPatch(
        (0, 0), 1, 1, boxstyle="round,pad=0,rounding_size=.073",
        transform=panel.transAxes, facecolor="#f4f0e7", edgecolor="none",
    ))

    def label(x, y, text, size, color=INK, weight="normal", align="left"):
        panel.text(x, y, text, transform=panel.transAxes, fontsize=size, color=color,
                   weight=weight, ha=align, va="top")

    label(.075, .93, "Dec 17 · Adaptive + compact", 16, weight="bold")
    label(.075, .836, "Both dictionaries installed", 12.5)
    label(.075, .696, "Token savings", 11.5, weight="bold")
    for col, tokenizer in zip((.647, .91), TOKENIZERS):
        label(col, .696, tokenizer.removesuffix("_base"), 11.5, weight="bold", align="right")
    for row, (key, name, color, _, _) in enumerate(REFERENCES):
        y = .586 - .139 * row
        label(.075, y, name, 12.5, color)
        for col, tokenizer in zip((.647, .91), TOKENIZERS):
            value = savings(latest[tokenizer], totals[key][tokenizer])
            label(col, y, f"{value:.2f}%", 13.5, color, "bold", "right")
    panel.plot([.075, .91], [.328, .328], color="#c7beaa", linewidth=1, transform=panel.transAxes)
    label(.075, .257, "Encoded tokens", 12, weight="bold")
    for row, tokenizer in enumerate(TOKENIZERS):
        y = .18 - .075 * row
        label(.075, y, tokenizer, 11.8)
        label(.91, y, f'{latest[tokenizer]:,}', 12, weight="bold", align="right")

    legend.append(Line2D([], [], color="#ded9cd", linestyle=(0, (4, 2)), label="Prototype"))
    fig.legend(handles=legend, loc="lower left", bbox_to_anchor=(.078, .078), ncol=3,
               frameon=False, fontsize=12, labelcolor=IVORY, borderaxespad=0)
    fig.text(.08, .038, "Original Python includes comments and docstrings. Generated Python uses the Dec 11 compiler. The final step allows local renaming.",
             fontsize=11.5, color="#e0ded6")
    fig.savefig(RESULTS / "kern-token-savings-history.png", dpi=150,
                metadata={"Title": "Kern savings against original and generated Python"})
    plt.close(fig)


if __name__ == "__main__":
    main()
