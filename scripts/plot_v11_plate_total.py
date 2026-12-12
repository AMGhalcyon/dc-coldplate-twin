"""V11 report: plate resistance vs ~0.02 °C/W for modern cold plates (SPEC §8 V11, D24).

The reference (SPEC §8: Uptime Institute, ~0.02 °C/W) was not read, so which resistances, flow and
coolant temperature it means are unknown (docs/validation.md V11). Every definition is therefore
printed, at the GPU-plate flow the golden rack solves to:
base plate → coolant (R_base + R_conv, E7, E6; without TIM and R_jc), with the caloric term excluded
or at the mean fluid (R_cal/2), and R_base as Lee (E7, centre; the model), the exact series at the
centre, and the exact series averaged over the source (D12 test oracle); then the model's own
definitions (inlet or mean reference, without or with R_TIM).
Writes reports/figures/plate_R_design_v11.png.
"""

import copy
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.plate_thermal import plate_thermal  # noqa: E402
from dcct.physics.props import props  # noqa: E402
from dcct.physics.pump import pump_operating_point, size_pump  # noqa: E402
from dcct.physics.solve_rack import solve_rack  # noqa: E402

sys.path.insert(0, str(REPO_ROOT / "tests"))  # the exact series is a test oracle, not model code
from oracle.spreading_series import R_base_exact_avg_KW, R_base_exact_KW  # noqa: E402

OUT_PATH = REPO_ROOT / "reports" / "figures" / "plate_R_design_v11.png"
R_REF_KW = 0.02  # Uptime Intelligence Update 433 (SPEC §8 V11); definition unknown
FACTOR = 1.5  # SPEC §8 V11 pass criterion: within this factor of R_REF_KW
LPM_PER_M3S = 60000.0
LOOP_FLOW_AGREEMENT = 2e-3  # solver loop flow vs the rebuilt operating point, relative
# dataviz reference palette, categorical slots 1-3 and 7, and text inks. Validated, light mode, in
# stacking order; slot 4 (yellow) is too close to orange to sit next to it.
BLUE, ORANGE, AQUA, VIOLET = "#257de0", "#f47230", "#00b894", "#6a4ce2"
INK, INK_2 = "#191919", "#666666"


def golden_plate_flow_lpm(cfg: dict, out: dict) -> float:
    """GPU-plate flow [L/min] at the solved golden operating point (SPEC §5.4, D15).

    Rebuilds the TCS operating point from the solved temperatures. Properties are taken at the loop
    mean for every plate instead of the solver's per-plate chain (shortcut: the plate flow is then
    off by the difference between the chain-mean and loop-mean density, well under 0.1 %, enough
    for a factor-1.5 report check; upgrade if V11 ever becomes a test). The branch flow is at the
    supply density and is converted to the plate's density as ``solve_rack`` does (solve_rack.py
    ``_loop_pass``).
    """
    inputs, name = cfg["golden_rack_inputs"], cfg["hydraulics"]["tcs_fluid"]
    c = copy.deepcopy(cfg)
    c["plate"]["R_tim_Kcm2W"] = inputs["R_tim_Kcm2W"]
    c["gpus_in_series"] = round(inputs["gpus_in_series"])
    p_size = props(name, cfg["pump"]["T_size_C"])
    sized = size_pump(cfg, {"sup": p_size, "tcs": p_size, "gpu": [p_size] * cfg["gpus_in_series"],
                            "cpu": [p_size] * cfg["cpus_per_tray"]})
    p_sup = props(name, out["T_tcs_sup"])
    p_mean = props(name, (out["T_tcs_sup"] + out["T_tcs_ret"]) / 2)
    fluids = {"sup": p_sup, "tcs": p_mean, "gpu": [p_mean] * c["gpus_in_series"],
              "cpu": [p_mean] * c["cpus_per_tray"]}
    op = pump_operating_point(inputs["s_tcs"], sized, c, fluids)
    V_loop_lpm = op["V_tcs_m3s"] * LPM_PER_M3S
    if abs(V_loop_lpm / out["V_tcs_lpm"] - 1) > LOOP_FLOW_AGREEMENT:
        raise RuntimeError(f"rebuilt loop flow {V_loop_lpm:.3f} L/min differs from solve_rack "
                           f"{out['V_tcs_lpm']:.3f} L/min")
    return op["V_gpu_branch_m3s"] * (p_sup["rho"] / p_mean["rho"]) * LPM_PER_M3S


def plate_segments(plate: dict, fluid: dict, V_lpm: float) -> dict[str, float]:
    """Plate resistances [K/W] at one plate flow [L/min]: ``plate_thermal`` plus exact R_base."""
    pt = plate_thermal(plate, fluid, V_lpm / LPM_PER_M3S)
    args = (plate["A_src_W_m"] * plate["A_src_L_m"], plate["W_m"] * plate["L_m"], plate["t_b_m"],
            plate["k_s_WmK"], pt["h_eff_Wm2K"])
    return pt | {"R_base_centre_KW": R_base_exact_KW(*args),
                 "R_base_avg_KW": R_base_exact_avg_KW(*args)}


def reference_definitions(seg: dict[str, float]) -> dict[str, dict[str, float]]:
    """Base plate → coolant (no TIM, no R_jc): name → stacked segments [K/W]."""
    bases = (("Lee (centre)", "R_base_KW"), ("exact, centre", "R_base_centre_KW"),
             ("exact, source average", "R_base_avg_KW"))
    return {f"{name}, {cal}": {"R_base": seg[key], "R_conv": seg["R_conv_KW"],
                               "R_cal": frac * seg["R_cal_KW"]}
            for cal, frac in (("no caloric term", 0.0), ("+ R_cal/2", 0.5))
            for name, key in bases}


def model_definitions(seg: dict[str, float]) -> dict[str, dict[str, float]]:
    """The model's own definitions (Lee): inlet or mean reference, without or with R_TIM [K/W]."""
    return {f"{ref}{', + TIM' if tim else ''}": {
                "R_base": seg["R_base_KW"], "R_conv": seg["R_conv_KW"],
                "R_cal": frac * seg["R_cal_KW"], "R_TIM": seg["R_TIM_KW"] if tim else 0.0}
            for ref, frac in (("inlet", 1.0), ("mean", 0.5)) for tim in (False, True)}


def print_table(title: str, rows: dict[str, dict[str, float]], lo: float, hi: float) -> None:
    print(f"  {title}")
    for name, parts in rows.items():
        R_KW = sum(parts.values())
        verdict = "within" if lo <= R_KW <= hi else ("BELOW" if R_KW < lo else "ABOVE")
        print(f"    {name:40s} {R_KW:.4f} K/W  ratio {R_KW / R_REF_KW:.2f}  {verdict}")


def main() -> None:
    cfg = load_config()
    out = solve_rack(cfg["golden_rack_inputs"], cfg)
    T_mean_C = (out["T_tcs_sup"] + out["T_tcs_ret"]) / 2
    fluid = props(cfg["hydraulics"]["tcs_fluid"], T_mean_C)
    # The golden run's R''_TIM (solve_rack applies it to the plate), not the baseline plate value.
    plate = cfg["plate"] | {"R_tim_Kcm2W": cfg["golden_rack_inputs"]["R_tim_Kcm2W"]}
    V_gold_lpm = golden_plate_flow_lpm(cfg, out)
    lo, hi = R_REF_KW / FACTOR, R_REF_KW * FACTOR
    print(f"PG25 at {T_mean_C:.2f} °C (loop mean); reference {R_REF_KW} K/W, pass band "
          f"{lo:.4f}–{hi:.4f} K/W (factor {FACTOR})")
    seg = plate_segments(plate, fluid, V_gold_lpm)
    print(f"\ngolden: {V_gold_lpm:.3f} L/min per GPU plate")
    print_table("base plate to coolant (no TIM, no R_jc)", reference_definitions(seg), lo, hi)
    print_table("model definitions (Lee; lid to coolant)", model_definitions(seg), lo, hi)
    plot(reference_definitions(seg), model_definitions(seg), V_gold_lpm, T_mean_C, lo, hi)
    print(f"wrote {OUT_PATH}")


def plot(reference: dict[str, dict[str, float]], model: dict[str, dict[str, float]], V_lpm: float,
         T_mean_C: float, lo: float, hi: float) -> None:
    fig, ax = plt.subplots(figsize=(8, 7), dpi=150)
    ax.axvspan(lo, hi, color="#e6e6e6", zorder=0, label=f"within ×{FACTOR} of {R_REF_KW} K/W")
    ax.axvline(R_REF_KW, color=INK_2, lw=1, ls="--", zorder=1)
    segments = (("R_base", AQUA, "R_base (spreading + 1-D)"), ("R_conv", BLUE, "R_conv"),
                ("R_cal", ORANGE, "R_cal (caloric; half = mean fluid)"), ("R_TIM", VIOLET, "R_TIM"))
    groups = (("Base plate → coolant, no TIM", reference),
              ("Model's own (Lee; lid → coolant)", model))
    ticks, names, headers, labelled, y = [], [], [], set(), 0.0
    for title, rows in groups:
        headers.append(len(ticks))
        ticks.append(y)
        names.append(title)
        for name, parts in rows.items():
            y += 1
            ticks.append(y)
            names.append(name)
            left = 0.0
            for key, color, label in segments:
                val = parts.get(key, 0.0)
                if val:
                    ax.barh(y, val, left=left, color=color, height=0.6, edgecolor="white", lw=1.5,
                            label=None if key in labelled else label, zorder=2)
                    labelled.add(key)
                    left += val
            ax.text(left + 0.0008, y, f"{left:.4f} ({left / R_REF_KW:.2f}×)", va="center",
                    fontsize=8, color=INK)
        y += 1.6  # gap between the groups
    ax.set_yticks(ticks, names, fontsize=8)
    ax.tick_params(axis="y", length=0)
    for i in headers:
        ax.get_yticklabels()[i].set_fontweight("bold")
    ax.invert_yaxis()
    ax.set(xlabel="Plate resistance [K/W] (ratio to the 0.02 K/W reference)", xlim=(0, 0.042))
    fig.suptitle(f"V11: plate resistance at the golden flow ({V_lpm:.2f} L/min per plate, "
                 f"PG25 at {T_mean_C:.0f} °C)", fontsize=10)
    ax.grid(True, axis="x", color="#e6e6e6", lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.legend(frameon=False, fontsize=7.5, loc="lower center", ncols=3)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PATH)


if __name__ == "__main__":
    main()
