import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["pdf.fonttype"] = 42

with Path("scale_results_paper/priority2_ablation_orbstack.csv").open() as stream:
    rows = list(csv.DictReader(stream))

variants = ["proactive-delta", "reactive-delta", "proactive-full"]
colors = ["#22649a", "#ae5017", "#54806e"]
labels = ["Proactive incremental", "Reactive incremental", "Proactive full"]
fig, axes = plt.subplots(2, 1, figsize=(5.5, 4.2), layout="constrained")
for ax, window, metric, title in [
    (axes[0], "around_expiry", "longest_sustained_miss_span_ms",
     "(a) Miss span near expiry"),
    (axes[1], "installation", "install_ms", "(b) Route installation time"),
]:
    for column, nodes in enumerate(["27", "102"]):
        for i, variant in enumerate(variants):
            selected = sorted((r for r in rows if r["nodes"] == nodes
                               and r["variant"] == variant and r["probe_hz"] == "50"
                               and r["window"] == window), key=lambda r: r["seed"])
            assert [r["seed"] for r in selected] == ["1000", "1001"]
            values = [float(r[metric]) / 1000 for r in selected]
            x = column + (i - 1) * .23
            ax.plot([x, x], values, color=colors[i], linewidth=1)
            ax.scatter([x - .025, x + .025], values, color=colors[i],
                       marker=["o", "s", "^"][i], s=30, clip_on=False,
                       label=labels[i] if column == 0 and ax is axes[0] else None)
    ax.set(xticks=[0, 1], xticklabels=["27 nodes", "102 nodes"],
           ylabel="Time (s)", xlim=(-.42, 1.42))
    ax.set_title(title, fontsize=15)
    ax.grid(axis="y", alpha=.3)
axes[0].set_yscale("symlog", linthresh=.05)
axes[0].set_yticks([0, .05, .1, 1, 10], labels=["0", "0.05", "0.1", "1", "10"])
axes[0].set_ylim(0, 19)
fig.legend(loc="outside lower center", ncol=3, frameon=False, fontsize=12,
           handlelength=1.0, handletextpad=0.35, columnspacing=0.75)
fig.savefig("paper/figures/priority2_ablation.pdf")
