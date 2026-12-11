"""Single-phase laminar microchannel cold plate, SPEC §5.2 equations E1–E6 and E10.

Python port of ``matlab/+dcct/coldplate.m``: same function names, signatures and output
field names (SPEC §15 rule 7). Fluid properties are passed in; evaluating them at the mean
bulk temperature (SPEC §6) is the caller's job.
"""

import math

# E1 guard: W/(w_c+w_f) is an exact integer for typical geometries (0.060/0.0005 = 120), and
# floating-point round-off must not floor it to 119. Numerical, not physical (decisions.md D10).
N_CH_FLOOR_TOL = 1e-9

NU_MODELS = ("hausen", "fully_developed")


def shah_london(alpha: float) -> tuple[float, float]:
    """Fully-developed laminar rectangular-duct friction and Nusselt number (E3).

    Args:
        alpha: channel aspect ratio min/max, 0 <= alpha <= 1 [-].

    Returns:
        ``(fRe_fanning, Nu_fd)``: Fanning friction factor times Re [-] and Shah & London
        (1978) Nu_H1 [-]. Limits (V1): alpha=0 -> 24, 8.235; alpha=1 -> 14.23, 3.61.
    """
    a = alpha
    fRe_fanning = 24 * (1 - 1.3553 * a + 1.9467 * a**2 - 1.7012 * a**3 + 0.9564 * a**4
                        - 0.2537 * a**5)
    Nu_fd = 8.235 * (1 - 2.0421 * a + 3.0853 * a**2 - 2.4765 * a**3 + 1.0578 * a**4
                     - 0.1861 * a**5)
    return fRe_fanning, Nu_fd


def coldplate(plate: dict, fluid: dict, V_plate_m3s: float) -> dict:
    """Thermal resistances and pressure drop of one cold plate (E1–E6, E10).

    Args:
        plate: ``cfg["plate"]`` with ``W_m, L_m, w_c_m, w_f_m, H_c_m`` [m], ``k_s_WmK``
            [W/(m·K)], ``nu_model`` ("hausen" | "fully_developed"), ``K_plate`` [-],
            ``d_port_m`` [m], ``Re_laminar_max``, ``Re_turbulent_min`` [-].
        fluid: ``props()``/``props_mean()`` output: ``rho`` [kg/m³], ``cp`` [J/(kg·K)] (Pr),
            ``cp_cal`` [J/(kg·K)] (R_cal, D20), ``k`` [W/(m·K)], ``mu`` [Pa·s].
        V_plate_m3s: volumetric flow through this plate [m³/s], > 0.

    Returns:
        dict with E1 ``N_ch`` [-], ``A_ch_m2``, ``D_h_m``, ``alpha`` [-]; E2 ``v_ms``, ``Re``,
        ``Pr``, ``Gz``; E3 ``fRe_fanning``, ``f_fanning``, ``Nu_fd``; E4 ``Nu``, ``h_Wm2K``;
        E5 ``m_fin_perm`` [1/m], ``eta_fin``, ``A_eff_m2``; E6 ``m_dot_kgs``, ``R_conv_KW``,
        ``R_cal_KW`` [K/W]; E10 ``v_port_ms``, ``dp_channels_Pa``, ``dp_ports_Pa``,
        ``dp_plate_Pa`` [Pa]; ``regime_flag`` ("laminar" | "transitional").

    Raises:
        ValueError: non-positive flow, unknown ``nu_model``, or Re above ``Re_turbulent_min``
            (turbulent correlations not implemented; decisions.md D8).
    """
    if not V_plate_m3s > 0:
        raise ValueError(f"coldplate: V_plate_m3s must be > 0, got {V_plate_m3s}")
    if plate["nu_model"] not in NU_MODELS:
        raise ValueError(f"coldplate: nu_model must be one of {NU_MODELS}, got "
                         f"{plate['nu_model']!r}")

    out = _geometry(plate)
    out |= _flow(plate, fluid, V_plate_m3s, out)
    out["regime_flag"] = _regime(plate, out["Re"])
    out |= _heat_transfer(plate, fluid, V_plate_m3s, out)
    out |= _pressure_drop(plate, fluid, V_plate_m3s, out)
    return out


def _geometry(plate: dict) -> dict:
    """E1: channel count, cross-section, hydraulic diameter, aspect ratio."""
    w_c, H_c = plate["w_c_m"], plate["H_c_m"]
    return {
        "N_ch": math.floor(plate["W_m"] / (w_c + plate["w_f_m"]) + N_CH_FLOOR_TOL),
        "A_ch_m2": w_c * H_c,
        "D_h_m": 2 * w_c * H_c / (w_c + H_c),
        "alpha": min(w_c, H_c) / max(w_c, H_c),
    }


def _flow(plate: dict, fluid: dict, V_plate_m3s: float, g: dict) -> dict:
    """E2: channel velocity, Re, Pr, Gz."""
    v_ms = V_plate_m3s / (g["N_ch"] * g["A_ch_m2"])
    Re = fluid["rho"] * v_ms * g["D_h_m"] / fluid["mu"]
    Pr = fluid["cp"] * fluid["mu"] / fluid["k"]
    return {"v_ms": v_ms, "Re": Re, "Pr": Pr, "Gz": g["D_h_m"] / plate["L_m"] * Re * Pr}


def _regime(plate: dict, Re: float) -> str:
    """SPEC §5.2 regime guard (laminar only, decisions.md D8)."""
    if Re > plate["Re_turbulent_min"]:
        raise ValueError(
            f"coldplate: Re = {Re:.1f} > {plate['Re_turbulent_min']} is turbulent; "
            "turbulent correlations (Gnielinski/Petukhov) are not implemented"
        )
    return "transitional" if Re >= plate["Re_laminar_max"] else "laminar"


def _heat_transfer(plate: dict, fluid: dict, V_plate_m3s: float, s: dict) -> dict:
    """E3–E6: Nu, h, fin efficiency, effective area, R_conv, R_cal."""
    fRe_fanning, Nu_fd = shah_london(s["alpha"])
    Nu = Nu_fd
    if plate["nu_model"] == "hausen":
        Nu = Nu_fd + 0.0668 * s["Gz"] / (1 + 0.04 * s["Gz"] ** (2 / 3))
    h_Wm2K = Nu * fluid["k"] / s["D_h_m"]

    H_c = plate["H_c_m"]
    m_fin_perm = math.sqrt(2 * h_Wm2K / (plate["k_s_WmK"] * plate["w_f_m"]))
    eta_fin = math.tanh(m_fin_perm * H_c) / (m_fin_perm * H_c)
    A_eff_m2 = s["N_ch"] * plate["L_m"] * (plate["w_c_m"] + 2 * eta_fin * H_c)

    m_dot_kgs = fluid["rho"] * V_plate_m3s
    return {
        "fRe_fanning": fRe_fanning,
        "f_fanning": fRe_fanning / s["Re"],
        "Nu_fd": Nu_fd,
        "Nu": Nu,
        "h_Wm2K": h_Wm2K,
        "m_fin_perm": m_fin_perm,
        "eta_fin": eta_fin,
        "A_eff_m2": A_eff_m2,
        "m_dot_kgs": m_dot_kgs,
        "R_conv_KW": 1 / (h_Wm2K * A_eff_m2),
        # Caloric term: cp_cal is the enthalpy secant over the plate (D20); = cp from props().
        "R_cal_KW": 1 / (m_dot_kgs * fluid["cp_cal"]),
    }


def _pressure_drop(plate: dict, fluid: dict, V_plate_m3s: float, s: dict) -> dict:
    """E10: Darcy form with Fanning f (hence 4 f_F), plus lumped ports/plenums."""
    rho = fluid["rho"]
    dp_channels_Pa = 4 * s["f_fanning"] * plate["L_m"] / s["D_h_m"] * rho * s["v_ms"] ** 2 / 2
    v_port_ms = V_plate_m3s / (math.pi * plate["d_port_m"] ** 2 / 4)
    dp_ports_Pa = plate["K_plate"] * rho * v_port_ms**2 / 2
    return {
        "v_port_ms": v_port_ms,
        "dp_channels_Pa": dp_channels_Pa,
        "dp_ports_Pa": dp_ports_Pa,
        "dp_plate_Pa": dp_channels_Pa + dp_ports_Pa,
    }
