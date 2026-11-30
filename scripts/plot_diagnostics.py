"""Standard diagnostic plots (ASSIGNMENT.md) for every report section.

    python scripts/plot_diagnostics.py      # writes plots/part*.png

One figure per section; each run keeps the same color in every figure.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNS, OUT = ROOT / "runs", ROOT / "plots"

# run -> (legend label, color); fixed so a run looks the same in every figure
RUN_STYLE = {
    "p2a_number_search_reinforce": ("p2a REINFORCE (sync)", "#2a78d6"),
    "p2b_number_search_grpo": ("p2b GRPO G=8 (sync)", "#eb6834"),
    "p3_number_search_async": ("p3 GRPO async, stale 2", "#1baf7a"),
    "p41_number_search_grpo_g2": ("p41 GRPO G=2 (sync)", "#eda100"),
    "p43_number_search_async_stale4_iw": ("p43 async stale 4, IW (ppo)", "#e87ba4"),
    "p43_number_search_async_stale4_noiw": ("p43 async stale 4, no IW", "#6250d6"),
    "p5_textcraft_grpo": ("p5 TextCraft GRPO async", "#008300"),
}

FIGURES = {
    "part2_reinforce_vs_grpo": ("Part 2: REINFORCE vs GRPO",
                                ["p2a_number_search_reinforce", "p2b_number_search_grpo"]),
    "part3_async_grpo": ("Part 3: async GRPO", ["p3_number_search_async"]),
    "part4_1_group_size": ("Part 4.1: group size",
                           ["p2a_number_search_reinforce", "p2b_number_search_grpo",
                            "p41_number_search_grpo_g2"]),
    "part4_2_sync_vs_async": ("Part 4.2: sync vs async",
                              ["p2b_number_search_grpo", "p3_number_search_async"]),
    "part4_3_importance_weighting": ("Part 4.3: importance weighting at staleness 4",
                                     ["p43_number_search_async_stale4_iw",
                                      "p43_number_search_async_stale4_noiw"]),
    "part5_textcraft": ("Part 5: TextCraft-Synth", ["p5_textcraft_grpo"]),
}

# (panel title, metric key or "train/pass@*"/"eval/pass@*", "train" | "eval")
PANELS = [
    ("train/success_rate", "train/success_rate", "train"),
    ("eval/success_rate", "eval/success_rate", "eval"),
    ("train/pass@k", "train/pass@*", "train"),
    ("eval/pass@k", "eval/pass@*", "eval"),
    ("train/grad_norm", "train/grad_norm", "train"),
    ("train/importance_weight_mean", "train/importance_weight_mean", "train"),
    ("train/importance_weight_max", "train/importance_weight_max", "train"),
    ("train/importance_weight_std", "train/importance_weight_std", "train"),
    ("train/frac_degenerate_groups", "train/frac_degenerate_groups", "train"),
    ("train/entropy_proxy", "train/entropy_proxy", "train"),
]


def load(run: str) -> dict[str, list[dict]]:
    recs = [json.loads(line) for line in open(RUNS / f"{run}.jsonl")]
    return {
        "train": [r for r in recs if "train/num_groups" in r],
        "eval": [r for r in recs if "eval/success_rate" in r],
    }


def series(recs: list[dict], key: str) -> list[tuple[str, list, list]]:
    """[(exact key, steps, values)]; a pass@* pattern expands to every logged k."""
    keys = [key]
    if key.endswith("pass@*"):
        prefix = key[:-1]
        keys = sorted({k for r in recs for k in r if k.startswith(prefix)})
    out = []
    for k in keys:
        pts = [(r["step"], r[k]) for r in recs if isinstance(r.get(k), (int, float))]
        if pts:
            out.append((k, [p[0] for p in pts], [p[1] for p in pts]))
    return out


def plot_figure(name: str, title: str, runs: list[str], data: dict) -> Path:
    fig, axes = plt.subplots(2, 5, figsize=(22, 8.5), constrained_layout=True)
    for ax, (panel, key, kind) in zip(axes.flat, PANELS):
        for run in runs:
            label, color = RUN_STYLE[run]
            if key == "train/frac_degenerate_groups" and "reinforce" in run:
                continue  # no group baseline: the logged 0 is not meaningful (N/A)
            for exact, xs, ys in series(data[run][kind], key):
                line_label = f"{label} [{exact}]" if "pass@" in key else label
                marker = dict(marker="o", markersize=6) if kind == "eval" else {}
                ax.plot(xs, ys, color=color, linewidth=2, label=line_label, **marker)
        if key == "train/frac_degenerate_groups" and any("reinforce" in r for r in runs):
            panel += "\n(REINFORCE: N/A, no group baseline)"
        ax.set_title(panel, fontsize=11, color="#0b0b0b")
        ax.ticklabel_format(axis="y", useOffset=False)
        ax.set_xlabel("training step", fontsize=9, color="#52514e")
        ax.grid(True, color="#e6e5e0", linewidth=0.8)
        ax.tick_params(colors="#52514e", labelsize=8)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        if "pass@" in key and ax.get_lines():
            ax.legend(fontsize=7.5, frameon=False, loc="lower right")
    handles = [plt.Line2D([], [], color=RUN_STYLE[r][1], linewidth=2.5) for r in runs]
    fig.legend(handles, [RUN_STYLE[r][0] for r in runs], loc="outside lower center",
               ncol=len(runs), frameon=False, fontsize=11)
    fig.suptitle(title, fontsize=15, color="#0b0b0b")
    path = OUT / f"{name}.png"
    fig.savefig(path, dpi=150, facecolor="#fcfcfb")
    plt.close(fig)
    return path


def main() -> None:
    OUT.mkdir(exist_ok=True)
    data = {run: load(run) for run in RUN_STYLE}
    for name, (title, runs) in FIGURES.items():
        print(plot_figure(name, title, runs, data).relative_to(ROOT))


if __name__ == "__main__":
    main()
