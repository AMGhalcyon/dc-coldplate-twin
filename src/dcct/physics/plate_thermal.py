"""Junction-to-inlet resistance chain of one cold plate, SPEC §5.2 equations E7–E9.

Python port of ``matlab/+dcct/plate_thermal.m`` (same name, signature and output fields).
Properties are passed in, as for ``coldplate`` (decisions.md D9).
"""

from dcct.physics.coldplate import coldplate
from dcct.physics.spreading import spreading

KCM2_TO_KM2 = 1e-4  # E8 unit trap: config stores R''_TIM in K·cm²/W


def plate_thermal(plate: dict, fluid: dict, V_plate_m3s: float) -> dict:
    """``coldplate`` (E1–E6, E10) plus base/spreading (E7), TIM and R_jc (E8), series sum (E9).

    Args:
        plate: ``cfg["plate"]``; besides the ``coldplate`` keys uses ``t_b_m``,
            ``A_src_W_m``, ``A_src_L_m`` [m], ``R_jc_KW`` [K/W], ``R_tim_Kcm2W`` [K·cm²/W].
        fluid: ``props()`` output: ``rho`` [kg/m³], ``cp`` [J/(kg·K)], ``k`` [W/(m·K)],
            ``mu`` [Pa·s].
        V_plate_m3s: volumetric flow through this plate [m³/s], > 0.

    Returns:
        ``coldplate`` dict plus ``h_eff_Wm2K`` [W/(m²·K)] and, in [K/W], ``R_base_KW`` (E7),
        ``R_TIM_KW``, ``R_jc_KW`` (E8), ``R_plate_KW`` = R_base + R_conv + R_cal (lid → inlet)
        and ``R_total_KW`` = R_jc + R_TIM + R_plate (E9; T_j = T_in + Q·R_total).

    Raises:
        ValueError: from ``coldplate`` or ``spreading``.
    """
    out = coldplate(plate, fluid, V_plate_m3s)
    A_p_m2 = plate["W_m"] * plate["L_m"]
    A_src_m2 = plate["A_src_W_m"] * plate["A_src_L_m"]
    h_eff_Wm2K = 1 / (out["R_conv_KW"] * A_p_m2)
    R_base_KW = spreading(A_src_m2, A_p_m2, plate["t_b_m"], plate["k_s_WmK"],
                          h_eff_Wm2K)["R_base_KW"]
    R_TIM_KW = plate["R_tim_Kcm2W"] * KCM2_TO_KM2 / A_src_m2
    R_plate_KW = R_base_KW + out["R_conv_KW"] + out["R_cal_KW"]
    return out | {
        "h_eff_Wm2K": h_eff_Wm2K,
        "R_base_KW": R_base_KW,
        "R_TIM_KW": R_TIM_KW,
        "R_jc_KW": plate["R_jc_KW"],
        "R_plate_KW": R_plate_KW,
        "R_total_KW": plate["R_jc_KW"] + R_TIM_KW + R_plate_KW,
    }
