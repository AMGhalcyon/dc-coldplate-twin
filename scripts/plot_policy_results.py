"""The two figures of the README results section, drawn from the stored tables (decisions.md D41).

    python scripts/plot_policy_results.py

policy_comparison_w32.png: each policy's annual IT + cooling energy against B W32. saving_split.png:
policy C's saving over B of the same class as better fixed setting + hourly control.
"""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from dcct.annual.weather import ANNUAL_CONFIG  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.pump import design_heat_W  # noqa: E402

SPLIT_CSV = REPO_ROOT / "reports" / "best_fixed_v1.csv"
ANNUAL_CSV = REPO_ROOT / "reports" / "policy_c_v2.csv"
FIGURES = REPO_ROOT / "reports" / "figures"
SITES, WORKLOADS = ("phoenix", "ashburn", "dublin"), ("training", "inference")
INK, MUTED, GRID = "#191919", "#666666", "#e5e5e5"
C_BLUE, F_ORANGE, A_GREY = "#257de0", "#f47230", "#8a8a8a"  # validated: blue and orange
WIDTH_IN, DPI = 8.0, 200  # 800 px wide at 100 px per inch


def comparison_rows(split: pd.DataFrame, annual: pd.DataFrame) -> pd.DataFrame:
    """One W32 row per site × workload: change against B W32 [%] of A, F and C, A's hours over a
    limit [h].

    Args:
        split: ``best_fixed_v1.csv``.
        annual: ``policy_c_v2.csv``.
    """
    s = split[split["w_class"] == "W32"].set_index(["site", "workload"])
    a = annual[(annual["policy"] == "A") & (annual["w_class"] == "W32")].set_index(
        ["site", "workload"])
    rows = []
    for key in [(site, workload) for site in SITES for workload in WORKLOADS]:
        E_B = s.loc[key, "E_B_MWh"]
        rows.append({"site": key[0], "workload": key[1],
                     "A": 100 * (a.loc[key, "E_total_MWh"] - E_B) / E_B,
                     "F": -s.loc[key, "from_fixed_pct"], "C": -s.loc[key, "saving_pct"],
                     "A_hours": int(a.loc[key, "hours_any_uncontrolled"])})
    return pd.DataFrame(rows)


def _signed(value: float) -> str:
    return f"{value:+.1f} %".replace("-", "−")


def _row_positions(per_row: int, gap: float = 0.9) -> list[float]:
    """y of every row, top to bottom, with a gap for each site's heading."""
    return [-(i + gap * (i // per_row + 1)) for i in range(per_row * len(SITES))]


def _frame(height_in: float, title: str, subtitle: str, caption: str,
           top_in: float, bottom_in: float) -> tuple[Figure, plt.Axes]:
    fig = plt.figure(figsize=(WIDTH_IN, height_in), dpi=DPI)
    ax = fig.add_axes((0.2, bottom_in / height_in, 0.77, 1 - (top_in + bottom_in) / height_in))
    left = 0.15 / WIDTH_IN
    fig.text(left, 1 - 0.12 / height_in, title, fontsize=12.5, fontweight="bold", color=INK,
             va="top")
    fig.text(left, 1 - 0.40 / height_in, subtitle, fontsize=9.5, color=MUTED, va="top")
    fig.text(left, 0.08 / height_in, caption, fontsize=8.5, color=MUTED, va="bottom",
             linespacing=1.45)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0, labelsize=9, labelcolor=MUTED)
    ax.set_yticks([])
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    return fig, ax


def _row_labels(ax: plt.Axes, ys: list[float], labels: list[str], per_row: int) -> None:
    across = ax.get_yaxis_transform()  # x in axes units, y in data units
    for y, label in zip(ys, labels, strict=True):
        ax.text(-0.015, y, label, transform=across, ha="right", va="center", fontsize=9,
                color=INK)
    for i, site in enumerate(SITES):
        ax.text(-0.235, ys[i * per_row] + 0.85, site.title(), transform=across, ha="left",
                va="center", fontsize=9.5, fontweight="bold", color=INK)


def comparison_figure(rows: pd.DataFrame, T_A_C: float, T_B_C: float, rack_kW: float, year: int
                      ) -> Figure:
    """``comparison_rows`` as one dot per policy, B W32 at 0."""
    height = 5.4
    fig, ax = _frame(
        height,
        "Annual energy of every policy against fixed warm water (W32)",
        f"One {rack_kW:.0f} kW rack, {year} weather, model estimates; W32 facility water",
        "The best fixed setting is tuned with full-year hindsight; one C hour was repaired after "
        "the run\n(D41; a W40 hour, not shown here). W40 is in the next figure.",
        top_in=1.2, bottom_in=0.95)
    ys = _row_positions(len(WORKLOADS))
    ax.axvline(0, color=INK, linewidth=1, zorder=1)
    ring = {"linewidths": 1.0, "edgecolors": "white", "zorder": 3}  # a gap where marks meet
    for y, row in zip(ys, rows.itertuples(), strict=True):
        ax.plot([row.C, row.A], [y, y], color=GRID, linewidth=2, zorder=0)
        hollow = row.A_hours > 0
        ax.scatter(row.A, y, s=64, marker="o", facecolors="white" if hollow else A_GREY,
                   edgecolors=A_GREY, linewidths=1.8, zorder=2)
        ax.scatter(0, y, s=56, marker="s", color=INK, **ring)
        ax.scatter(row.F, y, s=76, marker="^", color=F_ORANGE, **ring)
        ax.scatter(row.C, y, s=64, marker="D", color=C_BLUE, **ring)
        ax.annotate(_signed(row.C), (row.C, y), (-8, 0), textcoords="offset points",
                    ha="right", va="center", fontsize=9.5, fontweight="bold", color=INK)
        ax.annotate(_signed(row.A) + (f" ({row.A_hours:,} h)" if hollow else ""), (row.A, y),
                    (8, 0), textcoords="offset points", ha="left", va="center", fontsize=8.5,
                    color=MUTED)
    _row_labels(ax, ys, list(rows["workload"]), len(WORKLOADS))
    ax.set_xlim(rows["C"].min() - 2.0, rows["A"].max() + 2.9)
    ax.set_ylim(ys[-1] - 0.6, ys[0] + 1.35)
    ax.set_xlabel("Change in annual IT + cooling energy against B W32 (%)   ← less energy",
                  fontsize=9, color=MUTED)
    marks = [("D", C_BLUE, C_BLUE, "C: optimized every hour"),
             ("^", F_ORANGE, F_ORANGE, "Best fixed setting"),
             ("s", INK, INK, f"B W32: fixed {T_B_C:.0f} °C water"),
             ("o", "white", A_GREY, f"A: fixed {T_A_C:.0f} °C water (hollow: hours over a limit)")]
    handles = [plt.Line2D([], [], linestyle="", marker=m, markersize=7, markerfacecolor=face,
                          markeredgecolor=edge, markeredgewidth=1.5) for m, face, edge, _ in marks]
    fig.legend(handles, [label for *_, label in marks], loc="upper left", ncols=2,
               bbox_to_anchor=(0.0, 1 - 0.62 / height), frameon=False, fontsize=8.5,
               labelcolor=INK, handletextpad=0.3, columnspacing=1.6)
    return fig


def split_figure(split: pd.DataFrame) -> Figure:
    """Policy C's saving over B of the same class: better fixed setting + hourly control."""
    height = 6.2
    order = [(site, workload, w) for site in SITES for workload in WORKLOADS
             for w in ("W32", "W40")]
    rows = split.set_index(["site", "workload", "w_class"]).loc[order].reset_index()
    broken = rows["B_hours_over_a_limit"]
    notes = [f"† B W40 breaks the junction limit (C1) in {broken.max():,} h, so it is not a "
             "like-for-like comparison.",
             "The best fixed setting is tuned with full-year hindsight; one C hour was repaired "
             "after the run (D41)."]
    for r in rows[rows["from_fixed_pct"] < 0].itertuples():
        notes.append(f"{r.site.title()} {r.workload} {r.w_class}: the best fixed setting uses "
                     f"{-r.from_fixed_pct:.2f} % more energy than B.")
    fig, ax = _frame(
        height, "Where policy C's saving over fixed warm water comes from",
        "Saving against B of the same W-class, % of B's annual IT + cooling energy",
        "\n".join(notes), top_in=1.0, bottom_in=1.15)
    ys = _row_positions(2 * len(WORKLOADS))
    ax.barh(ys, rows["from_fixed_pct"], height=0.66, color=F_ORANGE, edgecolor="white",
            linewidth=1, label="Better fixed setting (B → best fixed)")
    ax.barh(ys, rows["from_hourly_pct"], left=rows["from_fixed_pct"], height=0.66, color=C_BLUE,
            edgecolor="white", linewidth=1, label="Hourly control (best fixed → C)")
    for y, r in zip(ys, rows.itertuples(), strict=True):
        ax.annotate(f"{r.saving_pct:.1f} %", (r.saving_pct, y), (5, 0),
                    textcoords="offset points", ha="left", va="center", fontsize=9, color=INK)
    labels = [f"{r.workload} {r.w_class}" + (" †" if r.B_hours_over_a_limit else "")
              for r in rows.itertuples()]
    _row_labels(ax, ys, labels, 2 * len(WORKLOADS))
    ax.set_xlim(min(0.0, rows["from_fixed_pct"].min()), rows["saving_pct"].max() * 1.15)
    ax.set_ylim(ys[-1] - 0.6, ys[0] + 1.35)
    ax.set_xlabel("Saving (%)", fontsize=9, color=MUTED)
    fig.legend(loc="upper left", ncols=2, bbox_to_anchor=(0.0, 1 - 0.62 / height),
               frameon=False, fontsize=8.5, labelcolor=INK)
    return fig


def figures() -> dict[str, Figure]:
    """Both figures from the stored tables, by file name."""
    split, annual = pd.read_csv(SPLIT_CSV), pd.read_csv(ANNUAL_CSV)
    T_set = annual[annual["w_class"] == "W32"].groupby("policy")["T_fws_set_C"].first()
    year = load_config(ANNUAL_CONFIG)["year"]
    comparison = comparison_figure(comparison_rows(split, annual), T_set["A"], T_set["B"],
                                   design_heat_W(load_config()) / 1000, year)
    return {"policy_comparison_w32.png": comparison, "saving_split.png": split_figure(split)}


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    for name, fig in figures().items():
        fig.savefig(FIGURES / name, dpi=DPI, facecolor="white")
        plt.close(fig)
        print(FIGURES / name)


if __name__ == "__main__":
    main()
