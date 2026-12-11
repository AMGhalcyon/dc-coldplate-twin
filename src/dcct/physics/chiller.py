"""Chiller trim, Carnot-fraction model (SPEC §5.6).

Python port of ``matlab/+dcct/chiller.m`` (same name, signature and output fields).
"""

KELVIN_OFFSET = 273.15


def chiller(Q_trim_W: float, T_set_C: float, T_amb_C: float, cfg: dict) -> dict:
    """Chiller electrical power for a trim duty (SPEC §5.6).

    COP = η_II·T_evap/(T_cond − T_evap) [K], T_evap = T_fws_set − ΔT_e, T_cond = T_amb + ΔT_c;
    W = Q_trim/COP. Guard: a lift T_cond − T_evap below ``chiller.min_lift_K`` is clipped to it
    and flagged when the chiller runs (Q_trim > 0).

    Args:
        Q_trim_W: trim duty [W], >= 0 (``dispatch_fws``; enthalpy form, D20).
        T_set_C: FWS supply setpoint [°C].
        T_amb_C: outdoor air [°C].
        cfg: full config (``chiller``: ``eta_II``, ``dT_evap_K``, ``dT_cond_K``, ``min_lift_K``).

    Returns:
        dict with ``COP`` [-], ``W_chiller_W`` [W], ``lift_K`` [K] (after the clip),
        ``lift_clipped`` [bool].

    Raises:
        ValueError: Q_trim < 0 or NaN.
    """
    if not Q_trim_W >= 0:
        raise ValueError(f"chiller: Q_trim_W must be >= 0, got {Q_trim_W}")
    ch = cfg["chiller"]
    T_evap_K = T_set_C - ch["dT_evap_K"] + KELVIN_OFFSET
    T_cond_K = T_amb_C + ch["dT_cond_K"] + KELVIN_OFFSET
    lift_K = max(T_cond_K - T_evap_K, ch["min_lift_K"])
    COP = ch["eta_II"] * T_evap_K / lift_K
    return {"COP": COP, "W_chiller_W": Q_trim_W / COP, "lift_K": lift_K,
            "lift_clipped": bool(Q_trim_W > 0 and T_cond_K - T_evap_K < ch["min_lift_K"])}
