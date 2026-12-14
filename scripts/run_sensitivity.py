"""Global sensitivity study: Sobol indices at three operating points (SPEC §9; decisions.md D27).

Saltelli sampling of ``config/sensitivity.json`` (N = 1024, eight parameters, 10 240 solves per
point) through ``dcct.sensitivity.sobol.run_study``. Writes reports/sobol_indices.csv and
reports/figures/sobol_total_order.png, and prints the assumption-register cells, the change in
S_T against half the sample, and the ranking (">" only where the 95 % intervals do not overlap).
Any sample without a solution stops the run.

    python scripts/run_sensitivity.py [--workers 8]
"""

import argparse
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.sensitivity.sobol import SENSITIVITY_CONFIG, run_study  # noqa: E402

CSV_PATH = REPO_ROOT / "reports" / "sobol_indices.csv"
FIG_PATH = REPO_ROOT / "reports" / "figures" / "sobol_total_order.png"
PARAM_LABELS = {
    "R_jc_KW": "R_jc", "R_tim_Kcm2W": "R''_TIM", "f_leak": "f_leak", "beta_perK": "β (leakage)",
    "eta_II": "chiller η_II", "cdu_approach_K": "CDU approach", "eta_max": "pump η_max",
    "dry_cooler_fan_power_frac": "fan power fraction",
}
OUTPUT_LABELS = {"T_j_max": "T_j_max", "P_total_W": "P_total (IT + cooling)",
                 "P_cool_W": "P_cool (cooling only)"}
POINT_LABELS = {"legacy": "Legacy: 18 °C water, 35 °C air (chiller)",
                "W32": "W32: 30 °C water, 15 °C air (free cooling)",
                "W40": "W40: 38 °C water, 35 °C air (partial)"}
COLORS = ("#257de0", "#f47230", "#00b894")  # one per point; validated with the dataviz palette
INK = "#191919"
ST_NEGLIGIBLE = 0.005  # left out of the printed ranking; rounds to 0.00 in the register


def ranking_line(table: pd.DataFrame) -> str:
    """Parameters by total-order index; ">" if the 95 % intervals of neighbours do not overlap."""
    rows = list(table[table["ST"] >= ST_NEGLIGIBLE].sort_values("ST", ascending=False)
                .itertuples())
    line = f"{PARAM_LABELS[rows[0].parameter]} {rows[0].ST:.2f}"
    for a, b in zip(rows, rows[1:], strict=False):
        sep = ">" if a.ST - a.ST_conf > b.ST + b.ST_conf else "~"
        line += f" {sep} {PARAM_LABELS[b.parameter]} {b.ST:.2f}"
    return line


def plot(indices: pd.DataFrame, sens: dict) -> None:
    """Total-order indices with 95 % intervals: one panel per output, one bar per point."""
    order = indices.groupby("parameter")["ST"].mean().sort_values(ascending=False).index
    y = np.arange(len(order))
    points = list(sens["points"])
    height = 0.8 / len(points)
    fig, axes = plt.subplots(1, len(sens["outputs"]), figsize=(12, 5), sharey=True, sharex=True)
    for ax, output in zip(axes, sens["outputs"], strict=True):
        for i, (point, color) in enumerate(zip(points, COLORS, strict=True)):
            rows = indices[(indices["output"] == output) & (indices["point"] == point)]
            rows = rows.set_index("parameter").loc[order]
            ax.barh(y + (i - 1) * height, rows["ST"], height * 0.9, color=color,
                    xerr=rows["ST_conf"], error_kw={"ecolor": INK, "elinewidth": 0.8},
                    label=POINT_LABELS[point])
        ax.set_title(OUTPUT_LABELS[output], color=INK)
        ax.set_xlabel("total-order index S_T [-]")
        ax.grid(axis="x", color="#e5e5e5")
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_yticks(y, [PARAM_LABELS[p] for p in order])
    axes[0].invert_yaxis()
    axes[0].set_xlim(left=0)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=len(points),
               frameon=False)
    fig.suptitle(f"Sobol total-order sensitivity, u = {sens['u']}, N = {sens['n_base']} "
                 "(bars: 95 % interval)", color=INK)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(FIG_PATH, dpi=150)
    plt.close(fig)


def report(indices: pd.DataFrame, sens: dict, summary: dict) -> None:
    """Print solve counts, convergence, register cells and ranking."""
    for point, s in summary.items():
        print(f"{point}: {s['rows']} solves, modes {s['modes']}, max kappa {s['kappa_max']:.3f}, "
              f"C1 violated in {s['c1_violated']} ({100 * s['c1_violated'] / s['rows']:.2f} %), "
              f"T_j_max {s['T_j_max_C'][0]:.1f}..{s['T_j_max_C'][1]:.1f} C, standard deviation "
              + ", ".join(f"{k} {v:.3g}" for k, v in s["sd"].items()))
    change = (indices["ST"] - indices["ST_half"]).abs()
    print(f"largest change in S_T against N/2: {change.max():.4f}; "
          f"largest 95 % half-width: {indices['ST_conf'].max():.4f}")
    table = indices.set_index(["output", "parameter", "point"])["ST"]
    print("register cells (" + " / ".join(sens["points"]) + "):")
    for p in [spec["name"] for spec in sens["parameters"]]:
        cells = [" / ".join(f"{table[(o, p, point)]:.2f}" for point in sens["points"])
                 for o in ("T_j_max", "P_total_W")]
        print(f"  {p}: T_j_max {cells[0]} | P_total {cells[1]}")
    for (output, point), rows in indices.groupby(["output", "point"], sort=False):
        print(f"{output} @ {point}: {ranking_line(rows)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workers", type=int, default=8, help="solver processes")
    args = parser.parse_args()
    sens, cfg = load_config(SENSITIVITY_CONFIG), load_config()
    start = time.perf_counter()
    indices, summary = run_study(sens, cfg, workers=args.workers)
    print(f"solved and analysed in {time.perf_counter() - start:.0f} s")
    indices.to_csv(CSV_PATH, index=False, float_format="%.6f", lineterminator="\n")
    plot(indices, sens)
    report(indices, sens, summary)


if __name__ == "__main__":
    main()
