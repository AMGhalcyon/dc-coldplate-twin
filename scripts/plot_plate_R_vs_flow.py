"""V10 figure: cold-plate resistances vs plate flow, 0.3–3 L/min (SPEC §8 V10, prompt P2).

Properties fixed at 40 °C (as Appendix A). R_plate = R_base + R_conv + R_cal (E7, E6) is shown
with the caloric term referenced to the inlet (R_cal) and to the mean fluid (R_cal/2), since
reference definitions differ between sources. Published points: MSI GB300 plate data via
StorageReview (B. Beeler, 14 Sep 2026; MSI-sponsored article; "coolant to plate", definitions not
disclosed): 0.031 / 0.017 / 0.012 °C/W at 0.3 / 1.5 / 3 L/min (docs/validation.md V10).
Writes reports/figures/plate_R_vs_flow.png.
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.plate_thermal import plate_thermal  # noqa: E402
from dcct.physics.props import props  # noqa: E402

OUT_PATH = REPO_ROOT / "reports" / "figures" / "plate_R_vs_flow.png"
T_PROPS_C = 40.0
FLOWS_LPM = np.linspace(0.3, 3.0, 200)
PUBLISHED = ([0.3, 1.5, 3.0], [0.031, 0.017, 0.012])  # MSI via StorageReview (sponsored), V10

# dataviz reference palette, categorical slots 1-3, and text inks (validated, light mode).
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK_2 = "#191919", "#666666"
LABEL_NUDGE_PT = {"R_cal_KW": 5, "R_conv_KW": -5}  # the two end labels nearly coincide at 3 L/min


def resistances() -> dict[str, np.ndarray]:
    plate, fluid = load_config()["plate"], props("pg25", T_PROPS_C)
    rows = [plate_thermal(plate, fluid, V / 60000) for V in FLOWS_LPM]
    R = {k: np.array([r[k] for r in rows]) for k in ("R_conv_KW", "R_cal_KW", "R_base_KW")}
    R["R_plate_inlet"] = R["R_base_KW"] + R["R_conv_KW"] + R["R_cal_KW"]
    R["R_plate_mean"] = R["R_base_KW"] + R["R_conv_KW"] + R["R_cal_KW"] / 2
    return R


def main() -> None:
    R = resistances()
    series = [
        ("R_plate_inlet", "R_plate, inlet-referenced", "R_plate (inlet)", INK, "-"),
        ("R_plate_mean", "R_plate, mean-fluid-referenced (R_cal/2)", "R_plate (mean)", INK, "--"),
        ("R_base_KW", "R_base (E7, Lee)", "R_base", AQUA, "-"),
        ("R_cal_KW", "R_cal (caloric)", "R_cal", ORANGE, "-"),
        ("R_conv_KW", "R_conv (convective)", "R_conv", BLUE, "-"),
    ]
    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)
    for key, label, short, color, ls in series:
        ax.plot(FLOWS_LPM, R[key], color=color, ls=ls, lw=2, label=label)
        dy = LABEL_NUDGE_PT.get(key, 0)
        ax.annotate(short, (FLOWS_LPM[-1], R[key][-1]), xytext=(6, dy), textcoords="offset points",
                    va="center", fontsize=8, color=INK_2)
    ax.plot(*PUBLISHED, ls="none", marker="o", ms=7, mfc="white", mec=INK, mew=1.5,
            clip_on=False, zorder=3,
            label="MSI GB300 plate (StorageReview, MSI-sponsored; definitions undisclosed)")
    ax.set(xlabel="Plate flow [L/min]", ylabel="Thermal resistance [K/W]",
           xlim=(0.3, 3.0), ylim=(0, None),
           title=f"Cold-plate resistances vs flow (PG25, properties at {T_PROPS_C:.0f} °C)")
    ax.grid(True, color="#e6e6e6", lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PATH)
    for V_lpm, R_pub in zip(*PUBLISHED, strict=True):
        i = np.argmin(abs(FLOWS_LPM - V_lpm))
        print(f"{V_lpm} L/min: inlet {R['R_plate_inlet'][i]:.4f}, mean {R['R_plate_mean'][i]:.4f}"
              f" K/W; MSI {R_pub}")
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
