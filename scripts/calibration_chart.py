"""Draws the calibration chart in docs/validation-report.md from the saved results.

uv run python scripts/calibration_chart.py docs/backtest-results.csv docs/calibration.png
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt

from goldloan.backtest import MAIN_DAYS, MAIN_METHOD, table_of
from goldloan.backtest_run import calibration, load
from goldloan.forecast import Model

BLUE, INK, QUIET, GRID = "#257de0", "#191919", "#666666", "#e6e6e6"


def draw(results: Path, image: Path) -> None:
    rows = load(results)
    table = table_of(rows, MAIN_DAYS)
    figure, panels = plt.subplots(1, 3, figsize=(11, 4.6), sharey=True)
    found = [calibration(table, i, MAIN_METHOD) for i in range(len(Model))]
    highest = max(100 * max(group[2:]) for groups in found for group in groups)
    top = min(100, 20 * (int(highest // 20) + 1))
    for groups, (model, panel) in zip(found, zip(Model, panels, strict=True), strict=True):
        panel.plot([0, 100], [0, 100], color=QUIET, linewidth=1, linestyle=(0, (4, 3)), zorder=1)
        said = [100 * group[2] for group in groups]
        real = [100 * group[3] for group in groups]
        panel.plot(said, real, color=BLUE, linewidth=2, zorder=2)
        panel.scatter(said, real, s=70, color=BLUE, edgecolors="white", linewidths=2, zorder=3)
        for x, y, group in zip(said, real, groups, strict=True):
            panel.annotate(
                f"{group[1]:,}",
                (x, y),
                xytext=(7, -12),
                textcoords="offset points",
                ha="left",
                fontsize=8.5,
                color=QUIET,
            )
        panel.set_title(f"Model {model}", loc="left", fontsize=11, color=INK)
        panel.set_xlim(-0.05 * top, 1.08 * top)
        panel.set_ylim(-0.08 * top, 1.04 * top)
        panel.set_xticks(range(0, top + 1, 20), [f"{n}%" for n in range(0, top + 1, 20)])
        panel.set_yticks(range(0, top + 1, 20), [f"{n}%" for n in range(0, top + 1, 20)])
        panel.tick_params(colors=QUIET, length=0, labelsize=9)
        panel.grid(color=GRID, linewidth=0.8)
        panel.set_axisbelow(True)
        for side in panel.spines.values():
            side.set_visible(False)
        panel.set_xlabel("Average odds given", fontsize=9, color=QUIET)
    panels[0].set_ylabel("How often it really happened", fontsize=9, color=QUIET)
    figure.suptitle(
        f"When a model gave these odds, how often did it happen? {MAIN_DAYS} days, current method",
        x=0.01,
        ha="left",
        fontsize=13,
        color=INK,
    )
    figure.text(
        0.01,
        0.01,
        f"Forecast dates {table.dates[0]} to {table.dates[-1]}, 5 and 10 per cent loans together."
        " Dashed: perfect odds. Above it, the risk was understated."
        " Numbers: forecasts in each group.",
        fontsize=8.5,
        color=QUIET,
    )
    figure.tight_layout(rect=(0, 0.05, 1, 0.96))
    figure.savefig(image, dpi=160, facecolor="white", metadata={"Software": None})


if __name__ == "__main__":
    draw(Path(sys.argv[1]), Path(sys.argv[2]))
