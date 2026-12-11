"""Golden rack case: full solve_rack output and the design energy-flow figure (SPEC §6, P4).

Inputs from config ``golden_rack_inputs`` (u = 1, T_amb = 25 °C, T_fws_set = 32 °C, s_tcs = 0.76
≈ the 180 L/min CDU design flow). Prints every output and writes
reports/figures/energy_flow_design.png: heat in (IT, other liquid loads, TCS pump heat) → CDU →
FWS (+ FWS pump heat) → dry cooler and chiller, plus the electrical cooling power P_cool.
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.solve_rack import solve_rack  # noqa: E402

OUT_PATH = REPO_ROOT / "reports" / "figures" / "energy_flow_design.png"
W_PER_KW = 1000.0
# dataviz reference palette, categorical slots 1-6 in fixed order (validated light mode; the
# contrast WARN is relieved by the value labels in the legend and on the bars).
SLOTS = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17")
INK, INK_2, GRID = "#191919", "#666666", "#e7e7e7"


def print_outputs(out: dict) -> None:
    for k, v in out.items():
        if isinstance(v, dict):
            print(f"{k}:")
            for kk, vv in v.items():
                print(f"    {kk:14s} {vv:.6g}")
        elif isinstance(v, list):
            print(f"{k:22s} [{', '.join(f'{x:.6g}' for x in v)}]")
        elif isinstance(v, float):
            print(f"{k:22s} {v:.6g}")
        else:
            print(f"{k:22s} {v}")


def heat_rows(out: dict, q_other_W: float) -> list[tuple[str, list[tuple[str, float]]]]:
    """Stacked heat-balance rows [W]; every row sums to the same plant total (V5)."""
    return [
        ("Heat into TCS", [("GPU/CPU trays", out["P_IT_W"] - q_other_W),
                           ("Other liquid loads", q_other_W),
                           ("TCS pump heat", out["Q_pump_tcs_W"])]),
        ("CDU → FWS", [("CDU duty", out["Q_cdu_W"]), ("FWS pump heat", out["Q_pump_fws_W"])]),
        ("Heat rejected", [("Dry cooler", out["Q_dc_W"]), ("Chiller trim", out["Q_trim_W"])]),
    ]


def plot(out: dict, q_other_W: float) -> None:
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 6), dpi=150,
                                   gridspec_kw={"height_ratios": [3, 2.4]})
    colors = iter(SLOTS)
    rows = heat_rows(out, q_other_W)
    for y, (_, segs) in enumerate(rows):
        left = 0.0
        for name, q_W in segs:
            color = INK_2 if name == "CDU duty" else next(colors)
            ax1.barh(y, q_W / W_PER_KW, left=left, color=color, edgecolor="white", linewidth=2,
                     height=0.6, label=f"{name}: {q_W / W_PER_KW:.2f} kW")
            left += q_W / W_PER_KW
    ax1.set_yticks(range(len(rows)), [r[0] for r in rows])
    ax1.invert_yaxis()
    ax1.set_xlabel("Heat flow [kW]")
    ax1.set_title(f"Golden rack heat balance (mode: {out['mode']}; plant residual "
                  f"{out['energy_residuals_W']['plant_W']:.1e} W)", fontsize=10, color=INK)
    ax1.legend(frameon=False, fontsize=7.5, loc="upper left", bbox_to_anchor=(1.01, 1.0))

    parts = [("TCS pump", out["W_pump_tcs_W"]), ("FWS pump", out["W_pump_fws_W"]),
             ("Dry-cooler fans", out["W_fan_W"]), ("Chiller", out["W_chiller_W"])]
    bars = ax2.barh([p[0] for p in parts], [p[1] for p in parts], color=SLOTS[0], height=0.6)
    ax2.bar_label(bars, labels=[f"{p[1]:.0f} W" for p in parts], padding=3, fontsize=8,
                  color=INK)
    ax2.invert_yaxis()
    ax2.set_xlabel("Electrical power [W]")
    ax2.set_title(f"P_cool = {out['P_cool_W']:.0f} W, pPUE_cool = {out['pPUE_cool']:.4f}",
                  fontsize=10, color=INK)
    ax2.set_xlim(0, max(p[1] for p in parts) * 1.15)
    for ax in (ax1, ax2):
        ax.grid(True, axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    fig.tight_layout()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PATH, bbox_inches="tight")


def main() -> None:
    cfg = load_config()
    out = solve_rack(cfg["golden_rack_inputs"], cfg)
    print_outputs(out)
    plot(out, cfg["q_other_liquid_W"])
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
