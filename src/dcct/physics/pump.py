"""TCS and FWS pumps, SPEC §5.4: sizing, affinity-law curve, efficiency, operating point.

Python port of ``matlab/+dcct/{design_heat_W,size_pump,pump,pump_operating_point,fws_system_dp,
size_fws_pump,fws_operating_point}.m`` (same names, signatures and output fields; Brent via
``scipy.optimize.brentq`` here, ``fzero`` in MATLAB).
"""

import logging
import math

from scipy.optimize import brentq

from dcct.physics.hydraulics import lpm_to_m3s, rack_components_dp, system_dp

log = logging.getLogger(__name__)

W_PER_KW = 1000.0


def design_heat_W(cfg: dict) -> float:
    """Rack design heat Q_design = n_trays·(gpus·TDP + cpus·P_cpu) + Q_other (SPEC §4).

    Shared by ``size_pump``, ``size_cdu`` and ``size_drycooler`` (120 kW for the reference rack).

    Args:
        cfg: full config (``n_trays``, ``gpus_per_tray``, ``gpu_tdp_W``, ``cpus_per_tray``,
            ``cpu_power_W`` [W], ``q_other_liquid_W`` [W]).

    Returns:
        Q_design [W].
    """
    return (cfg["n_trays"] * (cfg["gpus_per_tray"] * cfg["gpu_tdp_W"]
                              + cfg["cpus_per_tray"] * cfg["cpu_power_W"])
            + cfg["q_other_liquid_W"])


def size_pump(cfg: dict, fluids: dict) -> dict:
    """Pump curve coefficients from the design point (SPEC §5.4; decisions.md D15).

    Q_design = n_trays·(gpus·TDP + cpus·P_cpu) + Q_other; V_design = flow ratio at s = 1 × Q_design;
    Δp_design = system_dp(V_design). Shut-off Δp a0 = ``shutoff_ratio``·Δp_design, and
    a2 = (a0 − Δp_design)/V_design² so that the s = 1 curve passes through the design point.
    Best-efficiency flow V_BEP = V_design (ASSUMED). Logs a0 and a2.

    Args:
        cfg: full config (rack counts and powers, ``design_flow_lpm_per_kW_full_speed``,
            ``pump.shutoff_ratio``, ``hydraulics``).
        fluids: ``system_dp`` fluids, evaluated by the caller at ``pump.T_size_C``.

    Returns:
        dict with ``a0_Pa`` [Pa], ``a2_Pas2m6`` [Pa/(m³/s)²], ``V_BEP_m3s``, ``V_design_m3s``
        [m³/s], ``dp_design_Pa`` [Pa], ``Q_design_W`` [W].

    Raises:
        ValueError: ``shutoff_ratio`` <= 1 (the curve would have a2 <= 0, no run-out flow).
    """
    if not cfg["pump"]["shutoff_ratio"] > 1:
        raise ValueError(f"size_pump: pump.shutoff_ratio must be > 1, "
                         f"got {cfg['pump']['shutoff_ratio']}")
    Q_design_W = design_heat_W(cfg)
    V_design_m3s = lpm_to_m3s(cfg["design_flow_lpm_per_kW_full_speed"] * Q_design_W / W_PER_KW)
    dp_design_Pa = system_dp(V_design_m3s, cfg, fluids)["dp_total_Pa"]
    a0_Pa = cfg["pump"]["shutoff_ratio"] * dp_design_Pa
    a2_Pas2m6 = (a0_Pa - dp_design_Pa) / V_design_m3s**2
    log.info("size_pump: a0 = %.6g Pa, a2 = %.6g Pa/(m3/s)^2 (design %.4g L/min at %.6g Pa)",
             a0_Pa, a2_Pas2m6, cfg["design_flow_lpm_per_kW_full_speed"] * Q_design_W / W_PER_KW,
             dp_design_Pa)
    return {"a0_Pa": a0_Pa, "a2_Pas2m6": a2_Pas2m6, "V_BEP_m3s": V_design_m3s,
            "V_design_m3s": V_design_m3s, "dp_design_Pa": dp_design_Pa, "Q_design_W": Q_design_W}


def pump(V_m3s: float, s: float, pump_params: dict, pump_cfg: dict) -> dict:
    """Pump head, efficiency and shaft-to-wire power at flow V and speed fraction s (SPEC §5.4).

    Δp = a0·s² − a2·V² (affinity laws, closed loop, no static head);
    η = η_max·[1 − ((V/s − V_BEP)/V_BEP)²], clipped at ``eta_min``; W = V·Δp/(η·η_motor).

    Args:
        V_m3s: flow [m³/s], >= 0.
        s: speed fraction [-], > 0.
        pump_params: ``size_pump`` output.
        pump_cfg: ``cfg["pump"]`` (``eta_max``, ``eta_min``, ``eta_motor_vfd`` [-]).

    Returns:
        dict with ``dp_pump_Pa`` [Pa], ``eta_pump`` [-], ``W_pump_W`` [W] (electrical).

    Raises:
        ValueError: s <= 0 or V < 0.
    """
    if not (s > 0 and V_m3s >= 0):
        raise ValueError(f"pump: need s > 0 and V_m3s >= 0, got {s}, {V_m3s}")
    dp_Pa = pump_params["a0_Pa"] * s**2 - pump_params["a2_Pas2m6"] * V_m3s**2
    q = (V_m3s / s - pump_params["V_BEP_m3s"]) / pump_params["V_BEP_m3s"]
    eta = max(pump_cfg["eta_max"] * (1 - q**2), pump_cfg["eta_min"])
    return {"dp_pump_Pa": dp_Pa, "eta_pump": eta,
            "W_pump_W": V_m3s * dp_Pa / (eta * pump_cfg["eta_motor_vfd"])}


def pump_operating_point(s: float, pump_params: dict, cfg: dict, fluids: dict) -> dict:
    """TCS operating point: Δp_pump(V, s) = Δp_sys(V), bracketed root (SPEC §5.4, §6).

    The bracket's upper end is the plate-free operating point (pump curve against the fixed
    components only, itself a bracketed root on [0, run-out flow]). Plates only add Δp, so the
    true root lies below it; this keeps trial flows near the operating flow, so no trial point
    trips the plate turbulence guard (decisions.md D15).

    Args:
        s: TCS pump speed fraction ``s_tcs`` [-], > 0.
        pump_params: ``size_pump`` output.
        cfg: full config (``pump``, ``hydraulics``: ``tol_m3s`` [m³/s], ``max_iter``).
        fluids: ``system_dp`` fluids.

    Returns:
        ``system_dp`` fields at the root, plus ``pump`` fields, ``V_tcs_m3s`` [m³/s],
        ``V_upper_m3s`` [m³/s] (bracket end), ``residual_Pa`` [Pa], ``iterations`` [-].

    Raises:
        ValueError: s <= 0 or not finite.
        RuntimeError: Brent did not converge within ``max_iter``.
    """
    if not (s > 0 and math.isfinite(s)):
        raise ValueError(f"pump_operating_point: s must be > 0 and finite, got {s}")
    hyd = cfg["hydraulics"]

    def dp_pump(V: float) -> float:
        return pump(V, s, pump_params, cfg["pump"])["dp_pump_Pa"]

    V_runout_m3s = s * math.sqrt(pump_params["a0_Pa"] / pump_params["a2_Pas2m6"])
    V_upper_m3s, _ = _brent(
        lambda V: dp_pump(V) - rack_components_dp(V, cfg, fluids)["dp_components_Pa"],
        V_runout_m3s, hyd)

    def f(V: float) -> float:
        return dp_pump(V) - system_dp(V, cfg, fluids)["dp_total_Pa"]

    V_m3s, iterations = _brent(f, V_upper_m3s, hyd)
    return (system_dp(V_m3s, cfg, fluids) | pump(V_m3s, s, pump_params, cfg["pump"])
            | {"V_tcs_m3s": V_m3s, "V_upper_m3s": V_upper_m3s, "residual_Pa": abs(f(V_m3s)),
               "iterations": iterations})


def fws_system_dp(V_fws_m3s: float, cfg: dict) -> float:
    """FWS system curve, single quadratic (SPEC §5.4; decisions.md D17).

    Δp_sys = Δp_ref·(V/V_ref)², with Δp_ref = ``fws_pump.dp_sys_design_Pa`` and
    V_ref = ``v_fws_design_lpm``.

    Args:
        V_fws_m3s: FWS flow [m³/s], >= 0.
        cfg: full config (``v_fws_design_lpm`` [L/min], ``fws_pump.dp_sys_design_Pa`` [Pa]).

    Returns:
        Δp_sys [Pa].

    Raises:
        ValueError: negative (or NaN) flow.
    """
    if not V_fws_m3s >= 0:
        raise ValueError(f"fws_system_dp: V_fws_m3s must be >= 0, got {V_fws_m3s}")
    return (cfg["fws_pump"]["dp_sys_design_Pa"]
            * (V_fws_m3s / lpm_to_m3s(cfg["v_fws_design_lpm"]))**2)


def size_fws_pump(cfg: dict) -> dict:
    """FWS pump curve coefficients from the sizing point (SPEC §5.4; decisions.md D17).

    Same rule as ``size_pump``: Δp_sp = fws_system_dp(V_sp), V_sp = ``fws_pump.V_sizing_lpm``
    (180 L/min = 1.2 × 150, so SPEC §9's V_fws_frac = 1.2 is reached at s = 1);
    a0 = ``pump.shutoff_ratio``·Δp_sp, a2 = (a0 − Δp_sp)/V_sp². V_BEP = V_sp (owner, D17).
    Output field names match ``size_pump`` so ``pump`` works unchanged; ``V_design_m3s`` and
    ``dp_design_Pa`` hold the sizing point (the TCS pump's naming). Logs a0 and a2.

    Args:
        cfg: full config (``fws_pump``, ``v_fws_design_lpm``, ``pump.shutoff_ratio``).

    Returns:
        dict with ``a0_Pa`` [Pa], ``a2_Pas2m6`` [Pa/(m³/s)²], ``V_BEP_m3s``, ``V_design_m3s``
        [m³/s], ``dp_design_Pa`` [Pa].
    """
    V_sp_m3s = lpm_to_m3s(cfg["fws_pump"]["V_sizing_lpm"])
    dp_sp_Pa = fws_system_dp(V_sp_m3s, cfg)
    a0_Pa = cfg["pump"]["shutoff_ratio"] * dp_sp_Pa
    a2_Pas2m6 = (a0_Pa - dp_sp_Pa) / V_sp_m3s**2
    log.info("size_fws_pump: a0 = %.6g Pa, a2 = %.6g Pa/(m3/s)^2 (sizing %.4g L/min at %.6g Pa)",
             a0_Pa, a2_Pas2m6, cfg["fws_pump"]["V_sizing_lpm"], dp_sp_Pa)
    return {"a0_Pa": a0_Pa, "a2_Pas2m6": a2_Pas2m6, "V_BEP_m3s": V_sp_m3s,
            "V_design_m3s": V_sp_m3s, "dp_design_Pa": dp_sp_Pa}


def fws_operating_point(V_fws_m3s: float, pump_params: dict, cfg: dict) -> dict:
    """FWS pump speed that delivers the requested flow (SPEC §5.4; decisions.md D17).

    On the FWS loop the flow is the decision variable (V_fws_frac × ``v_fws_design_lpm``), so
    the speed is solved for. With Δp_sys = c·V² the balance a0·s² − a2·V² = c·V² gives
    s_fws = V·√((a2 + c)/a0) in closed form (c = Δp_ref/V_ref²). It is exact, so no root find
    is needed and SPEC §6's bracketed-root rule does not apply. s_fws outside C7 ([0.3, 1]) is
    not an error: C7 is a feasibility flag (SPEC §5.8).

    Args:
        V_fws_m3s: FWS flow [m³/s], > 0 and finite.
        pump_params: ``size_fws_pump`` output.
        cfg: full config (``pump``, ``fws_pump``, ``v_fws_design_lpm``).

    Returns:
        ``pump`` fields (``dp_pump_Pa`` [Pa], ``eta_pump`` [-], ``W_pump_W`` [W]) plus
        ``s_fws`` [-], ``dp_sys_Pa`` [Pa], ``V_fws_m3s`` [m³/s].

    Raises:
        ValueError: V_fws_m3s not > 0 or not finite.
    """
    if not (V_fws_m3s > 0 and math.isfinite(V_fws_m3s)):
        raise ValueError(f"fws_operating_point: V_fws_m3s must be > 0 and finite, got {V_fws_m3s}")
    c_Pas2m6 = cfg["fws_pump"]["dp_sys_design_Pa"] / lpm_to_m3s(cfg["v_fws_design_lpm"])**2
    s_fws = V_fws_m3s * math.sqrt((pump_params["a2_Pas2m6"] + c_Pas2m6) / pump_params["a0_Pa"])
    return (pump(V_fws_m3s, s_fws, pump_params, cfg["pump"])
            | {"s_fws": s_fws, "dp_sys_Pa": fws_system_dp(V_fws_m3s, cfg),
               "V_fws_m3s": V_fws_m3s})


def _brent(f, V_hi_m3s: float, hyd: dict) -> tuple[float, int]:
    """Brent root of f on [0, V_hi] to ``hyd.tol_m3s``; raise RuntimeError if not converged."""
    V_m3s, info = brentq(f, 0.0, V_hi_m3s, xtol=hyd["tol_m3s"], maxiter=hyd["max_iter"],
                         full_output=True, disp=False)
    if not info.converged:
        raise RuntimeError(f"pump_operating_point: Brent did not converge in "
                           f"{hyd['max_iter']} iterations on [0, {V_hi_m3s:.6g}] m3/s "
                           f"({info.flag})")
    return V_m3s, info.iterations
