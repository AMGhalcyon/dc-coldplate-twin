"""Constraint flags C1–C7 and the dew point (SPEC §5.8).

Python port of ``matlab/+dcct/{dew_point,constraints}.m`` (same names, signatures and output
fields). Every flag is True when the constraint is violated.
"""

import math


def dew_point(T_C: float, RH: float, cfg: dict) -> float:
    """Dew point by the Magnus formula (SPEC §5.8 C2).

    γ = ln(RH) + a·T/(b + T), T_dew = b·γ/(a − γ), with a = ``constraints.magnus_a``,
    b = ``constraints.magnus_b_C``.

    Args:
        T_C: air temperature [°C].
        RH: relative humidity [-], in (0, 1].
        cfg: full config (``constraints``).

    Returns:
        T_dew [°C].

    Raises:
        ValueError: RH outside (0, 1].
    """
    if not 0 < RH <= 1:
        raise ValueError(f"dew_point: RH must be in (0, 1], got {RH}")
    a, b = cfg["constraints"]["magnus_a"], cfg["constraints"]["magnus_b_C"]
    gamma = math.log(RH) + a * T_C / (b + T_C)
    return b * gamma / (a - gamma)


def constraints(state: dict, cfg: dict) -> dict:
    """Feasibility flags C1–C7 (SPEC §5.8; True = violated).

    C1 T_j_max > T_j_lim − ``T_j_margin_K``; C2 T_tcs_sup < T_dew(room) + ``dew_margin_K``;
    C3 T_fws_set > the W-class limit; C4 T_tcs_ret > ``T_tcs_ret_max_C``; C5 return-manifold
    velocity > ``v_manifold_max_ms`` (the worst case, D15); C6 any plate not laminar; C7 s_tcs or
    s_fws outside their ranges, or the fans running outside ``s_fan_range`` (fans off in chiller
    mode, s_fan = 0, is not a violation).

    Args:
        state: ``T_j_max``, ``T_tcs_sup``, ``T_tcs_ret``, ``T_fws_set`` [°C], ``RH_room`` [-],
            ``v_manifold_ret_ms`` [m/s], ``all_laminar`` [bool], ``s_tcs``, ``s_fws``,
            ``s_fan`` [-], ``w_class`` (key of ``constraints.w_class_limits_C``).
        cfg: full config (``constraints``, ``T_j_lim_C``, ``room.T_room_C``).

    Returns:
        dict with ``C1`` … ``C7`` [bool] and ``T_dew_C`` [°C].

    Raises:
        ValueError: unknown ``w_class``, or from ``dew_point``.
    """
    c = cfg["constraints"]
    limits = c["w_class_limits_C"]
    if state["w_class"] not in limits:
        raise ValueError(f"constraints: w_class must be one of {sorted(limits)}, "
                         f"got {state['w_class']!r}")
    T_dew_C = dew_point(cfg["room"]["T_room_C"], state["RH_room"], cfg)

    def outside(x: float, bounds: list) -> bool:
        return not bounds[0] <= x <= bounds[1]

    return {
        "C1": state["T_j_max"] > cfg["T_j_lim_C"] - c["T_j_margin_K"],
        "C2": state["T_tcs_sup"] < T_dew_C + c["dew_margin_K"],
        "C3": state["T_fws_set"] > limits[state["w_class"]],
        "C4": state["T_tcs_ret"] > c["T_tcs_ret_max_C"],
        "C5": state["v_manifold_ret_ms"] > c["v_manifold_max_ms"],
        "C6": not state["all_laminar"],
        "C7": (outside(state["s_tcs"], c["s_tcs_range"])
               or outside(state["s_fws"], c["s_fws_range"])
               or (state["s_fan"] > 0 and outside(state["s_fan"], c["s_fan_range"]))),
        "T_dew_C": T_dew_C,
    }
