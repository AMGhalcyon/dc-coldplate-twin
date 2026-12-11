"""Dry cooler (cross-flow, both fluids unmixed, ε-NTU) and FWS dispatch (SPEC §5.6; D20).

Python port of ``matlab/+dcct/{eps_crossflow_unmixed,size_drycooler,drycooler,dispatch_fws}.m``
(same names, signatures and output fields; Brent via ``scipy.optimize.brentq`` here, ``fzero``
in MATLAB).

Dispatch (owner, D20): a bypass valve holds T_fws_sup = T_fws_set. ``free`` = dry cooler alone
(with or without bypass), ``partial`` = dry cooler at full fan plus chiller trim, ``chiller`` =
dry cooler bypassed, fans off (T_amb >= dry-cooler inlet, or cheaper than ``partial``; D22).
"""

import math

from scipy.optimize import brentq

from dcct.physics.chiller import chiller
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.props import cp_mean, enthalpy, props
from dcct.physics.pump import design_heat_W


def eps_crossflow_unmixed(NTU: float, C_r: float) -> float:
    """Cross-flow effectiveness, both fluids unmixed (Incropera approximation; SPEC §5.6).

    ε = 1 − exp[(NTU^0.22/C_r)·(e^(−C_r·NTU^0.78) − 1)], evaluated with expm1 so C_r → 0 is
    accurate; C_r = 0 gives the limit 1 − e^(−NTU).

    Args:
        NTU: number of transfer units [-], >= 0.
        C_r: capacity ratio C_min/C_max [-], in [0, 1].

    Returns:
        ε [-].

    Raises:
        ValueError: NTU < 0 or C_r outside [0, 1] (or NaN).
    """
    if not (NTU >= 0 and 0 <= C_r <= 1):
        raise ValueError(f"eps_crossflow_unmixed: need NTU >= 0 and 0 <= C_r <= 1, "
                         f"got {NTU}, {C_r}")
    if C_r == 0:
        return 1 - math.exp(-NTU)
    return 1 - math.exp(NTU**0.22 / C_r * math.expm1(-C_r * NTU**0.78))


def size_drycooler(cfg: dict) -> dict:
    """UA_dc,rated from the dry-cooler design point (SPEC §5.6, Appendix A).

    At s_fan = 1: Q_design, FWS ``v_fws_design_lpm`` of water at ``cdu.T_props_fws_C`` (the
    same point properties as ``size_cdu``; Appendix A's C_r = 0.867 needs them), water out
    ``design.T_fws_sup_C``, water in = out + Q/C_w, air in ``design.T_air_in_C``, air rise
    ``design.dT_air_K`` (C_air = Q/ΔT_air). ε = Q/(C_min·(T_w,in − T_air,in)); NTU by bracketed
    root on [0, ``drycooler.NTU_max``]. W_fan,rated = ``dry_cooler_fan_power_frac``·Q.

    Args:
        cfg: full config.

    Returns:
        dict with ``UA_rated_WK``, ``C_air_rated_WK``, ``C_w_WK`` [W/K], ``W_fan_rated_W``,
        ``Q_W`` [W], ``eps``, ``NTU``, ``C_r`` [-], ``T_w_in_C``, ``T_w_out_C``, ``T_air_in_C``
        [°C], ``iterations`` [-].

    Raises:
        ValueError: ε not reachable on [0, NTU_max].
        RuntimeError: Brent did not converge.
    """
    design, dc = cfg["design"], cfg["drycooler"]
    Q_W = design_heat_W(cfg)
    pw = props(cfg["fws_fluid"], cfg["cdu"]["T_props_fws_C"])
    C_w = pw["rho"] * lpm_to_m3s(cfg["v_fws_design_lpm"]) * pw["cp"]
    C_air = Q_W / design["dT_air_K"]
    T_w_out_C = design["T_fws_sup_C"]
    T_w_in_C = T_w_out_C + Q_W / C_w
    C_min, C_r = min(C_w, C_air), min(C_w, C_air) / max(C_w, C_air)
    eps = Q_W / (C_min * (T_w_in_C - design["T_air_in_C"]))
    if not 0 < eps < eps_crossflow_unmixed(dc["NTU_max"], C_r):
        raise ValueError(f"size_drycooler: eps = {eps} not reachable for NTU in "
                         f"[0, {dc['NTU_max']}]")
    NTU, iterations = _brent(lambda n: eps_crossflow_unmixed(n, C_r) - eps, 0.0, dc["NTU_max"],
                             dc["tol_dimless"], dc, "size_drycooler")
    return {"UA_rated_WK": NTU * C_min, "C_air_rated_WK": C_air, "C_w_WK": C_w,
            "W_fan_rated_W": cfg["dry_cooler_fan_power_frac"] * Q_W, "Q_W": Q_W, "eps": eps,
            "NTU": NTU, "C_r": C_r, "T_w_in_C": T_w_in_C, "T_w_out_C": T_w_out_C,
            "T_air_in_C": design["T_air_in_C"], "iterations": iterations}


def drycooler(s_fan: float, T_w_in_C: float, T_air_C: float, C_w_WK: float, sized: dict,
              cfg: dict) -> dict:
    """Coil duty at fan speed s_fan (SPEC §5.6).

    UA = UA_rated·s^``UA_fan_exponent``, C_air = C_air,rated·s (air flow ∝ s),
    W_fan = W_fan,rated·s^``fan_power_exponent``; Q = ε·C_min·(T_w,in − T_air).

    Args:
        s_fan: fan speed fraction [-], > 0.
        T_w_in_C: water inlet [°C].
        T_air_C: air inlet = T_amb [°C].
        C_w_WK: water capacity rate through the coil [W/K], > 0.
        sized: ``size_drycooler`` output.
        cfg: full config (``drycooler``).

    Returns:
        dict with ``Q_W`` [W], ``eps``, ``NTU``, ``C_r`` [-], ``UA_WK``, ``C_air_WK`` [W/K],
        ``W_fan_W`` [W].

    Raises:
        ValueError: s_fan or C_w not > 0.
    """
    if not (s_fan > 0 and C_w_WK > 0):
        raise ValueError(f"drycooler: need s_fan > 0 and C_w_WK > 0, got {s_fan}, {C_w_WK}")
    dc = cfg["drycooler"]
    UA_WK = sized["UA_rated_WK"] * s_fan ** dc["UA_fan_exponent"]
    C_air = sized["C_air_rated_WK"] * s_fan
    C_min, C_r = min(C_w_WK, C_air), min(C_w_WK, C_air) / max(C_w_WK, C_air)
    eps = eps_crossflow_unmixed(UA_WK / C_min, C_r)
    return {"Q_W": eps * C_min * (T_w_in_C - T_air_C), "eps": eps, "NTU": UA_WK / C_min,
            "C_r": C_r, "UA_WK": UA_WK, "C_air_WK": C_air,
            "W_fan_W": sized["W_fan_rated_W"] * s_fan ** dc["fan_power_exponent"]}


def dispatch_fws(T_dc_in_C: float, T_set_C: float, T_amb_C: float, m_fws_kgs: float,
                 sized: dict, cfg: dict) -> dict:
    """Dry-cooler fan speed, bypass and chiller trim that deliver T_fws_set (SPEC §5.6; D20).

    Load Q_need = ṁ·(h(T_in) − h(T_set)). Modes:

    - ``chiller``: T_amb >= T_in; dry cooler bypassed, fans off, the chiller takes Q_need.
    - ``partial``: even s_fan = 1 cannot reach T_set; s_fan = 1 and the outlet solves
      ṁ·(h(T_in) − h(T_out)) = Q_dc(1, c̄p over [T_out, T_in]) on [T_set, T_in]; chiller trims
      ṁ·(h(T_out) − h(T_set)). D22: if fans off with the chiller taking Q_need needs less
      W_fan + W_chiller, ``chiller`` mode is used instead (ties stay ``partial``). s_fan is not
      optimised otherwise (the Carnot-fraction COP is optimistic at low lift).
    - ``free``: minimum s_fan in ``constraints.s_fan_range`` with Q_dc(s) = Q_need (bracketed,
      Q_dc rises with s). If even the minimum speed overcools, s_fan = minimum and a bypass
      sends fraction b of the flow through the coil, with Q_dc(b) = Q_need; mixing restores
      T_set. The coil outlet T_coil = T_in − Q_need/(b·ṁ·c̄p) is a diagnostic (it may fall below
      the table's 0 °C floor, so c̄p is the secant over [T_set, T_in]); ``coil_freeze_risk``
      flags T_coil <= 0 °C (flag, not error).

    Args:
        T_dc_in_C: water into the dry cooler (CDU outlet + FWS pump heat) [°C], > T_set_C.
        T_set_C: FWS supply setpoint T_fws_set [°C].
        T_amb_C: outdoor air [°C].
        m_fws_kgs: FWS mass flow [kg/s], > 0.
        sized: ``size_drycooler`` output.
        cfg: full config (``drycooler``, ``constraints.s_fan_range``, ``fws_fluid``, ``chiller``).

    Returns:
        dict with ``mode``, ``s_fan`` [-] (0 in chiller mode), ``W_fan_W``, ``Q_dc_W``,
        ``Q_trim_W`` [W], ``T_dc_out_C`` (to the chiller, after bypass mixing) [°C],
        ``T_coil_out_C`` [°C] (NaN when bypassed), ``bypass_frac`` [-] (coil share of flow),
        ``coil_freeze_risk`` [bool], ``iterations`` [-].

    Raises:
        ValueError: T_dc_in <= T_set (no load) or m_fws not > 0.
        RuntimeError: Brent did not converge.
    """
    if not (T_dc_in_C > T_set_C and m_fws_kgs > 0):
        raise ValueError(f"dispatch_fws: need T_dc_in_C > T_set_C and m_fws_kgs > 0, got "
                         f"{T_dc_in_C}, {T_set_C}, {m_fws_kgs}")
    fluid = cfg["fws_fluid"]
    Q_need = m_fws_kgs * (enthalpy(fluid, T_dc_in_C) - enthalpy(fluid, T_set_C))
    chiller_only = _dispatch("chiller", 0.0, 0.0, 0.0, Q_need, T_dc_in_C, math.nan, 0.0, 0)
    if T_amb_C >= T_dc_in_C:
        return chiller_only
    s_lo, s_hi = cfg["constraints"]["s_fan_range"]
    C_w = m_fws_kgs * cp_mean(fluid, T_set_C, T_dc_in_C)

    def Q_dc(s: float) -> float:
        return drycooler(s, T_dc_in_C, T_amb_C, C_w, sized, cfg)["Q_W"]

    if Q_dc(s_hi) < Q_need:
        part = _partial(T_dc_in_C, T_set_C, T_amb_C, m_fws_kgs, Q_need, sized, cfg)
        # D22: the trim and full-load chillers share T_set and T_amb, so the same COP.
        W_part = part["W_fan_W"] + chiller(part["Q_trim_W"], T_set_C, T_amb_C, cfg)["W_chiller_W"]
        W_off = chiller(Q_need, T_set_C, T_amb_C, cfg)["W_chiller_W"]
        return chiller_only if W_off < W_part else part
    if Q_dc(s_lo) >= Q_need:
        return _bypass(T_dc_in_C, T_set_C, T_amb_C, C_w, Q_need, s_lo, sized, cfg)
    dc = cfg["drycooler"]
    s_fan, iterations = _brent(lambda s: Q_dc(s) - Q_need, s_lo, s_hi, dc["tol_dimless"], dc,
                               "dispatch_fws")
    W_fan = drycooler(s_fan, T_dc_in_C, T_amb_C, C_w, sized, cfg)["W_fan_W"]
    return _dispatch("free", s_fan, W_fan, Q_need, 0.0, T_set_C, T_set_C, 1.0, iterations)


def _partial(T_in_C: float, T_set_C: float, T_amb_C: float, m_kgs: float, Q_need: float,
             sized: dict, cfg: dict) -> dict:
    """Full fan; outlet T with ṁ·Δh = Q_dc(1, c̄p over [T, T_in]) (bracketed on [T_set, T_in])."""
    fluid, dc = cfg["fws_fluid"], cfg["drycooler"]
    h_in = enthalpy(fluid, T_in_C)
    s_hi = cfg["constraints"]["s_fan_range"][1]

    def g(T_C: float) -> float:
        C_w = m_kgs * cp_mean(fluid, T_C, T_in_C)
        return m_kgs * (h_in - enthalpy(fluid, T_C)) - drycooler(
            s_hi, T_in_C, T_amb_C, C_w, sized, cfg)["Q_W"]

    T_out_C, iterations = _brent(g, T_set_C, T_in_C, dc["tol_K"], dc, "dispatch_fws")
    Q_dc = m_kgs * (h_in - enthalpy(fluid, T_out_C))
    W_fan = sized["W_fan_rated_W"] * s_hi ** dc["fan_power_exponent"]
    return _dispatch("partial", s_hi, W_fan, Q_dc, Q_need - Q_dc, T_out_C, T_out_C, 1.0,
                     iterations)


def _bypass(T_in_C: float, T_set_C: float, T_amb_C: float, C_w: float, Q_need: float,
            s_lo: float, sized: dict, cfg: dict) -> dict:
    """Minimum fan overcools: coil flow share b with Q_dc(b) = Q_need, mixed back to T_set."""
    dc = cfg["drycooler"]

    def g(b: float) -> float:
        if b == 0:
            return -Q_need
        return drycooler(s_lo, T_in_C, T_amb_C, b * C_w, sized, cfg)["Q_W"] - Q_need

    b, iterations = _brent(g, 0.0, 1.0, dc["tol_dimless"], dc, "dispatch_fws")
    T_coil_C = T_in_C - Q_need / (b * C_w)
    W_fan = sized["W_fan_rated_W"] * s_lo ** dc["fan_power_exponent"]
    return _dispatch("free", s_lo, W_fan, Q_need, 0.0, T_set_C, T_coil_C, b, iterations)


def _dispatch(mode: str, s_fan: float, W_fan_W: float, Q_dc_W: float, Q_trim_W: float,
              T_dc_out_C: float, T_coil_out_C: float, bypass_frac: float,
              iterations: int) -> dict:
    return {"mode": mode, "s_fan": s_fan, "W_fan_W": W_fan_W, "Q_dc_W": Q_dc_W,
            "Q_trim_W": Q_trim_W, "T_dc_out_C": T_dc_out_C, "T_coil_out_C": T_coil_out_C,
            "bypass_frac": bypass_frac, "coil_freeze_risk": bool(T_coil_out_C <= 0),
            "iterations": iterations}


def _brent(f, lo: float, hi: float, xtol: float, dc: dict, who: str) -> tuple[float, int]:
    """Brent root of f on [lo, hi] to xtol; RuntimeError if not converged."""
    x, info = brentq(f, lo, hi, xtol=xtol, maxiter=dc["max_iter"], full_output=True, disp=False)
    if not info.converged:
        raise RuntimeError(f"{who}: Brent did not converge in {dc['max_iter']} iterations "
                           f"({info.flag})")
    return x, info.iterations
