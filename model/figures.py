"""Draw the README figures from the CSVs in results/.

Both figures compare three designs at code distance 3, 5 and 7:
one unit in measurement order, one unit in EDF order, and two units in
measurement order.

  results/fig_gap.png   worst-case gap between rounds
  results/fig_cost.png  iCE40 logic cells of the feedback engine
"""
from __future__ import annotations

import csv
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
DISTANCES = (3, 5, 7)
DESIGNS = [  # label, units, order, colour, hatch
    ("1 unit, measurement order", 1, "index", "#257de0", ""),
    ("1 unit, EDF order", 1, "edf", "#f47230", "//"),
    ("2 units, measurement order", 2, "index", "#00b894", ".."),
]

plt.rcParams.update({"font.size": 9, "hatch.linewidth": 0.6, "hatch.color": "white"})


def read(name):
    with (RESULTS / name).open() as f:
        return list(csv.DictReader(f))


def grouped_bars(values, ylabel, path):
    fig, ax = plt.subplots(figsize=(4.6, 3.0))
    width = 0.26
    for i, (label, _, _, color, hatch) in enumerate(DESIGNS):
        xs = [k + (i - 1) * width for k in range(len(DISTANCES))]
        ys = [values[d][i] for d in DISTANCES]
        bars = ax.bar(xs, ys, width, label=label, color=color, hatch=hatch, edgecolor="white", linewidth=0)
        ax.bar_label(bars, fontsize=7, padding=1.5)
    ax.set_xticks(range(len(DISTANCES)), [f"d = {d}" for d in DISTANCES])
    ax.set_xlabel("Code distance")
    ax.set_ylabel(ylabel)
    ax.set_ylim(0, max(max(v) for v in values.values()) * 1.15)
    ax.grid(axis="y", color="#e0e0e0", linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def fig_gap():
    rows = [r for r in read("min_gap.csv") if r["prep"] == "standard"]
    values = {d: [int(next(r[f"{o}_gap"] for r in rows if int(r["d"]) == d and int(r["units"]) == u))
                  for _, u, o, _, _ in DESIGNS] for d in DISTANCES}
    grouped_bars(values, "Worst-case gap (cycles)", RESULTS / "fig_gap.png")


def fig_cost():
    rows = [r for r in read("synth_ice40.csv") if r["top"] == "fb_engine"]
    values = {d: [int(next(r["logic_cells"] for r in rows
                           if int(r["d"]) == d and int(r["units"]) == u and r["order"] == o))
                  for _, u, o, _, _ in DESIGNS] for d in DISTANCES}
    grouped_bars(values, "Logic cells (iCE40)", RESULTS / "fig_cost.png")


if __name__ == "__main__":
    fig_gap()
    fig_cost()
    print("wrote results/fig_gap.png, results/fig_cost.png")
