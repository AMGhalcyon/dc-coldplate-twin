"""Pump curves vs TCS system curves, s = 0.3…1.0 (SPEC §5.4, prompt P3).

Pump sized at the design point (``size_pump``: 2.0 L/min/kW, shut-off 1.3 × design Δp) on the
baseline topology; system curves for ``gpus_in_series`` = 1 and 2, properties fixed at
``pump.T_size_C`` (40 °C). Operating points from ``pump_operating_point``.
Writes reports/figures/pump_vs_system.png.
"""

import copy

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.hydraulics import LPM_PER_M3S, lpm_to_m3s, system_dp  # noqa: E402
from dcct.physics.props import props  # noqa: E402
from dcct.physics.pump import pump, pump_operating_point, size_pump  # noqa: E402

OUT_PATH = REPO_ROOT / "reports" / "figures" / "pump_vs_system.png"
SPEEDS = np.round(np.arange(0.3, 1.0001, 0.1), 10)
FLOWS_LPM = np.linspace(0.0, 320.0, 161)
PA_PER_KPA = 1000.0

# dataviz reference palette: categorical slots 2-3 (validated pair; blue skipped), inks, grid.
TOPOLOGY_COLORS = {1: "#f47230", 2: "#00b894"}
INK, INK_2, GRID = "#191919", "#666666", "#e7e7e7"


def main() -> None:
    cfg = load_config()
    p = props(cfg["hydraulics"]["tcs_fluid"], cfg["pump"]["T_size_C"])
    fluids = {"sup": p, "tcs": p, "gpu": [p, p], "cpu": [p, p]}
    pp = size_pump(cfg, fluids)

    fig, ax = plt.subplots(figsize=(8, 5.5), dpi=150)
    for s in SPEEDS:
        V_m3s = np.minimum(lpm_to_m3s(FLOWS_LPM), s * np.sqrt(pp["a0_Pa"] / pp["a2_Pas2m6"]))
        dp_kPa = [pump(V, s, pp, cfg["pump"])["dp_pump_Pa"] / PA_PER_KPA for V in V_m3s]
        ax.plot(V_m3s * LPM_PER_M3S, dp_kPa, color=INK_2, lw=1.2)
        ax.annotate(f"s = {s:.1f}", (0, dp_kPa[0]), xytext=(4, 3), textcoords="offset points",
                    fontsize=7.5, color=INK_2)

    for topo, color in TOPOLOGY_COLORS.items():
        c = copy.deepcopy(cfg)
        c["gpus_in_series"] = topo
        dp_kPa = [system_dp(lpm_to_m3s(V), c, fluids)["dp_total_Pa"] / PA_PER_KPA
                  for V in FLOWS_LPM]
        label = f"System, {topo} GPU{'s' if topo > 1 else ''} in series"
        ax.plot(FLOWS_LPM, dp_kPa, color=color, lw=2, label=label, zorder=3)
        ax.annotate(f"gpus_in_series = {topo}", (FLOWS_LPM[-1], dp_kPa[-1]), xytext=(-4, 6),
                    textcoords="offset points", ha="right", fontsize=8, color=INK)
        ops = [pump_operating_point(s, pp, c, fluids) for s in SPEEDS]
        ax.plot([op["V_tcs_m3s"] * LPM_PER_M3S for op in ops],
                [op["dp_total_Pa"] / PA_PER_KPA for op in ops], ls="none", marker="o", ms=6,
                mfc=color, mec="white", mew=1.5, zorder=4)
        print(f"topology {topo}: " + ", ".join(
            f"s={s:.1f}: {op['V_tcs_m3s'] * LPM_PER_M3S:.1f} L/min, "
            f"{op['dp_total_Pa'] / PA_PER_KPA:.1f} kPa, {op['W_pump_W']:.0f} W"
            for s, op in zip(SPEEDS, ops, strict=True)))

    ax.plot([], [], color=INK_2, lw=1.2, label="Pump curve (affinity laws), s = 0.3 … 1.0")
    ax.plot([], [], ls="none", marker="o", ms=6, mfc=INK_2, mec="white", mew=1.5,
            label="Operating point")
    ax.set(xlabel="TCS flow [L/min]", ylabel="Δp [kPa]", xlim=(0, FLOWS_LPM[-1]), ylim=(0, None),
           title=(f"TCS pump vs system curves (PG25 at {cfg['pump']['T_size_C']} °C; pump sized"
                  f" at {pp['V_design_m3s'] * LPM_PER_M3S:.0f} L/min,"
                  f" {pp['dp_design_Pa'] / PA_PER_KPA:.0f} kPa)"))
    ax.title.set_fontsize(10)
    ax.grid(True, color=GRID, lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper left")  # empty region above s = 1.0
    fig.tight_layout()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PATH)
    print(f"a0 = {pp['a0_Pa']:.6g} Pa, a2 = {pp['a2_Pas2m6']:.6g} Pa/(m3/s)^2")
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
