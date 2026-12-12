"""V12 report: chiller power change per kelvin of FWS setpoint vs the 2–3 %/K rule of thumb.

SPEC §8 V12, §5.6; decisions.md D24. W = Q_trim/COP with COP = η_II·T_evap/(T_cond − T_evap), so
at a fixed trim duty ln W = ln(T_cond − T_evap) − ln T_evap + const and, with T_evap = T_set − ΔT_e,
    −d ln W/dT_set = 1/T_evap + 1/lift   [1/K]        (η_II cancels; lift = T_cond − T_evap).
The second term dominates, so the sensitivity is set by the lift, not by the absolute temperatures.
Here it is measured by a central difference of ``chiller()`` and printed next to the closed form.
The rule of thumb (SPEC §5.6: 2–3 %/K) is a Johnson Controls estimate of the power saving of "a
typical chiller", quoted by Data Center Dynamics; it states no chiller type, lift or setpoint range
(docs/validation.md V12). The lift, and so the result, depends on ΔT_c (ASSUMED), which is swept in
the printout. Writes reports/figures/chiller_sensitivity_v12.png.
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from dcct.physics.chiller import KELVIN_OFFSET, chiller  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402

OUT_PATH = REPO_ROOT / "reports" / "figures" / "chiller_sensitivity_v12.png"
RULE_PCT_PER_K = (2.0, 3.0)  # SPEC §5.6 / §8 V12; Johnson Controls via DCD (see docstring)
# 7 = conventional chilled water (outside SPEC §9), 15 = SPEC §9 lower bound, 18 = Appendix A,
# 32 = golden rack.
T_CONV_C = 7.0
T_SET_C = (T_CONV_C, 15.0, 18.0, 25.0, 32.0)
# Upper end of the SPEC §9 T_amb range (−10…45 °C); below ~20 °C the lift nears the 3 K clip.
T_AMB_C = np.linspace(20.0, 45.0, 101)
T_APPX_SET_C, T_APPX_AMB_C = 18.0, 35.0  # SPEC Appendix A chiller case
DT_COND_SWEEP_K = (10.0, 15.0, 20.0)  # ΔT_c, config value (ASSUMED) first
DUTY_W = 1000.0  # sensitivity is per unit duty; any positive value gives the same %/K
HALF_STEP_K = 0.5
PCT = 100.0
COLORS = ("#ee7fac", "#257de0", "#f47230", "#00b894", "#f2a600")  # dataviz palette slots 5, 1-4
INK = "#191919"


def pct_per_K(T_set_C: float, T_amb_C: float, cfg: dict) -> float:
    """Chiller power fall per +1 K of setpoint at fixed duty [%/K], central difference."""
    w_lo = chiller(DUTY_W, T_set_C - HALF_STEP_K, T_amb_C, cfg)["W_chiller_W"]
    w_hi = chiller(DUTY_W, T_set_C + HALF_STEP_K, T_amb_C, cfg)["W_chiller_W"]
    w_mid = chiller(DUTY_W, T_set_C, T_amb_C, cfg)["W_chiller_W"]
    return -PCT * (w_hi - w_lo) / (2 * HALF_STEP_K * w_mid)


def touches_clip(T_set_C: float, T_amb_C: float, cfg: dict) -> bool:
    """True if the lift clip (``chiller.min_lift_K``) is active at any point of the difference."""
    return any(chiller(DUTY_W, T_set_C + d, T_amb_C, cfg)["lift_clipped"]
               for d in (-HALF_STEP_K, 0.0, HALF_STEP_K))


def closed_form_pct_per_K(T_set_C: float, T_amb_C: float, cfg: dict) -> float:
    """−d ln W/dT_set = 1/T_evap + 1/lift [%/K], valid while the lift is not clipped."""
    ch = cfg["chiller"]
    T_evap_K = T_set_C - ch["dT_evap_K"] + KELVIN_OFFSET
    lift_K = T_amb_C + ch["dT_cond_K"] + KELVIN_OFFSET - T_evap_K
    return PCT * (1 / T_evap_K + 1 / lift_K)


def lift_for_pct_K(pct: float, T_set_C: float, cfg: dict) -> float:
    """Lift [K] at which the sensitivity equals ``pct`` [%/K] for a given setpoint."""
    T_evap_K = T_set_C - cfg["chiller"]["dT_evap_K"] + KELVIN_OFFSET
    return 1 / (pct / PCT - 1 / T_evap_K)


def main() -> None:
    cfg = load_config()
    ch = cfg["chiller"]
    pct_appx = pct_per_K(T_APPX_SET_C, T_APPX_AMB_C, cfg)
    print(f"eta_II {ch['eta_II']}, dT_evap {ch['dT_evap_K']} K, dT_cond {ch['dT_cond_K']} K, "
          f"min lift {ch['min_lift_K']} K")
    w_set, w_next = (chiller(DUTY_W, T_set, T_APPX_AMB_C, cfg)["W_chiller_W"]
                     for T_set in (T_APPX_SET_C, T_APPX_SET_C + 1.0))
    print(f"{T_APPX_SET_C:.0f} °C / {T_APPX_AMB_C:.0f} °C: finite difference "
          f"{pct_appx:.4f} %/K, closed form "
          f"{closed_form_pct_per_K(T_APPX_SET_C, T_APPX_AMB_C, cfg):.4f} %/K "
          f"(1 K step: {PCT * (1 - w_next / w_set):.2f} %)")
    lift_conv_K = T_APPX_AMB_C + ch["dT_cond_K"] - (T_CONV_C - ch["dT_evap_K"])
    print(f"{T_CONV_C:.0f} °C / {T_APPX_AMB_C:.0f} °C (conventional chilled water): lift "
          f"{lift_conv_K:.0f} K, {pct_per_K(T_CONV_C, T_APPX_AMB_C, cfg):.4f} %/K")
    for dT_cond_K in DT_COND_SWEEP_K:
        swept = cfg | {"chiller": ch | {"dT_cond_K": dT_cond_K}}
        print(f"{T_APPX_SET_C:.0f} °C / {T_APPX_AMB_C:.0f} °C with dT_cond {dT_cond_K:.0f} K: "
              f"{pct_per_K(T_APPX_SET_C, T_APPX_AMB_C, swept):.4f} %/K")
    for T_set in T_SET_C:
        lifts = [lift_for_pct_K(p, T_set, cfg) for p in RULE_PCT_PER_K[::-1]]
        ambs = [lift + T_set - ch["dT_evap_K"] - ch["dT_cond_K"] for lift in lifts]
        print(f"T_set {T_set:4.1f} °C: 3 %/K at lift {lifts[0]:.1f} K (T_amb {ambs[0]:.1f} °C), "
              f"2 %/K at lift {lifts[1]:.1f} K (T_amb {ambs[1]:.1f} °C)")
    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)
    ax.axhspan(*RULE_PCT_PER_K, color="#e6e6e6", zorder=0, label="rule of thumb 2–3 %/K")
    for T_set, color in zip(T_SET_C, COLORS, strict=True):
        y = np.array([pct_per_K(T_set, T, cfg) if not touches_clip(T_set, T, cfg) else np.nan
                      for T in T_AMB_C])
        note = " (conventional chilled water)" if T_set == T_CONV_C else ""
        ax.plot(T_AMB_C, y, color=color, lw=2, label=f"T_fws_set = {T_set:.0f} °C{note}")
    ax.plot([T_APPX_AMB_C], [pct_appx], ls="none", marker="o", ms=7, mfc="white",
            mec=INK, mew=1.5, zorder=3,
            label=f"Appendix A, {T_APPX_SET_C:.0f} °C / {T_APPX_AMB_C:.0f} °C: {pct_appx:.2f} %/K")
    ax.set_yscale("log")
    ax.set_yticks([1, 2, 3, 5, 10, 20, 30], ["1", "2", "3", "5", "10", "20", "30"])
    ax.set(xlabel="Outdoor air T_amb [°C]", ylabel="Chiller power fall per +1 K setpoint [%/K]",
           xlim=(T_AMB_C[0], T_AMB_C[-1]), ylim=(1, 40),
           title="V12: chiller sensitivity to the FWS setpoint (fixed duty; clipped lift omitted)")
    ax.title.set_fontsize(10)
    ax.grid(True, color="#e6e6e6", lw=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout()
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PATH)
    print(f"wrote {OUT_PATH}")


if __name__ == "__main__":
    main()
