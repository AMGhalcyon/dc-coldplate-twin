"""Steady-state rack solver: TCS loop closure (SPEC §6) and the batch API.

Python port of ``matlab/+dcct/{solve_rack,solve_rack_batch}.m`` (same names, signatures and
output fields).

Loop (SPEC §6; decisions.md D15, D20): every property temperature is lagged from the previous
pass (supply, loop mean, each plate's inlet/outlet, both CDU streams); T_tcs_sup is
under-relaxed with ω; the loop has converged when every lagged temperature moves less than
``solver.tol_K``. ṁ_tcs = ρ(T_tcs_sup)·V̇_tcs is the primary loop variable (V̇_tcs is measured
at the supply = pump location = tray inlet). The bypass holds T_fws_sup = T_fws_set (D20), so
the FWS side does not feed back and is evaluated once after convergence.
"""

import copy
import math

import pandas as pd

from dcct.physics.branch_thermal import branch_thermal
from dcct.physics.cdu_hx import cdu_hx, size_cdu
from dcct.physics.chiller import chiller
from dcct.physics.coldplate import coldplate
from dcct.physics.constraints import constraints
from dcct.physics.drycooler import dispatch_fws, size_drycooler
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.leakage import ThermalRunawayError
from dcct.physics.props import (
    PropertyRangeError,
    enthalpy,
    enthalpy_inv,
    props,
    props_mean,
)
from dcct.physics.pump import (
    fws_operating_point,
    pump_operating_point,
    size_fws_pump,
    size_pump,
)

REQUIRED_INPUTS = ("u", "T_amb", "RH_room", "T_fws_set", "s_tcs", "V_fws_frac", "R_tim_Kcm2W",
                   "phi_UA", "gpus_in_series")
FLAGS = tuple(f"C{i}" for i in range(1, 8))
PA_PER_KPA = 1000.0
LPM_PER_M3S = 60000.0


class ConvergenceError(RuntimeError):
    """Outer loop did not converge within ``solver.max_iter`` (SPEC §6); carries the history."""

    def __init__(self, message: str, history: list[float]):
        super().__init__(message)
        self.history = history


def solve_rack(inputs: dict, cfg: dict) -> dict:
    """Steady-state operating point of the rack and its plant (SPEC §6, §5.5–5.8).

    Args:
        inputs: ``u`` [-] (GPU utilisation), ``T_amb`` [°C], ``RH_room`` [-], ``T_fws_set``
            [°C], ``s_tcs`` [-] (must lie in ``constraints.s_tcs_range``, D20),
            ``V_fws_frac`` [-] (× ``v_fws_design_lpm``), ``R_tim_Kcm2W`` [K·cm²/W],
            ``phi_UA`` [-], ``gpus_in_series`` [-]; optional ``w_class`` (C3; default
            ``constraints.w_class``).
        cfg: full config; never mutated (inputs override a copy).

    Returns:
        dict: state outputs (CLAUDE.md naming: ``T_j_max``, ``T_tcs_sup``, ``T_tcs_ret``,
        ``T_fws_sup``, ``T_fws_ret`` [°C], ``V_tcs_lpm``, ``V_fws_lpm`` [L/min], ``s_tcs``,
        ``s_fws``, ``s_fan`` [-]); powers ``P_IT_W``, ``W_pump_tcs_W``, ``W_pump_fws_W``,
        ``W_fan_W``, ``W_chiller_W``, ``P_cool_W``, ``P_total_W`` [W], ``pPUE_cool`` [-]
        (SPEC §5.7); ``mode``; flags ``C1``…``C7``, ``feasible``; diagnostics (iterations,
        residual history, energy residuals [W], κ_max, Re_max, regime flags, CDU and FWS
        details). See ``_outputs``.

    Raises:
        ValueError: missing, non-finite or out-of-range input (s_tcs outside C7, u outside
            [0, 1], RH_room outside (0, 1], V_fws_frac <= 0, gpus_in_series not a whole number
            >= 1, unknown w_class), or a plate above ``Re_turbulent_min`` (D8).
        ThermalRunawayError: a GPU has no steady state (§5.3).
        PropertyRangeError: a temperature left the property table on any pass (D20).
        ConvergenceError: no convergence within ``solver.max_iter``.
    """
    _check_inputs(inputs, cfg)
    c = _configure(inputs, cfg)
    sized = _size(cfg)
    fws = _fws_flow(inputs, c, sized)
    solver = cfg["solver"]
    T0_C = inputs["T_fws_set"] + cfg["cdu_approach_K"]
    state = {"T_sup": T0_C, "T_ret": T0_C, "T_cdu_out": T0_C, "T_fws_ret": inputs["T_fws_set"],
             "gpu": [T0_C] * c["gpus_in_series"], "cpu": [T0_C] * c["cpus_per_tray"]}
    history = []
    for iteration in range(1, solver["max_iter"] + 1):
        sol = _loop_pass(state, inputs, c, sized, fws)
        history.append(max(abs(a - b) for a, b in zip(_flat(sol["state"]), _flat(state),
                                                       strict=True)))
        if history[-1] < solver["tol_K"]:
            return _outputs(sol, inputs, c, sized, fws, iteration, history)
        state = sol["state"] | {"T_sup": state["T_sup"] + solver["omega"]
                                * (sol["state"]["T_sup"] - state["T_sup"])}
    raise ConvergenceError(f"solve_rack: no convergence in {solver['max_iter']} iterations "
                           f"(last residual {history[-1]:.3g} K)", history)


def _check_inputs(inputs: dict, cfg: dict) -> None:
    """Validate every input before the solve, so one bad batch row fails fast (D20)."""
    missing = [k for k in REQUIRED_INPUTS if k not in inputs]
    if missing:
        raise ValueError(f"solve_rack: missing inputs {missing}")
    bad = [k for k in REQUIRED_INPUTS if not math.isfinite(inputs[k])]
    if bad:
        raise ValueError(f"solve_rack: non-finite inputs {bad}")
    lo, hi = cfg["constraints"]["s_tcs_range"]
    if not lo <= inputs["s_tcs"] <= hi:
        raise ValueError(f"solve_rack: s_tcs = {inputs['s_tcs']} is outside C7 [{lo}, {hi}]; "
                         "the hydraulics are not verified there (decisions.md D15)")
    if not (0 <= inputs["u"] <= 1 and inputs["V_fws_frac"] > 0 and 0 < inputs["RH_room"] <= 1):
        raise ValueError(f"solve_rack: need 0 <= u <= 1, V_fws_frac > 0 and 0 < RH_room <= 1, got "
                         f"{inputs['u']}, {inputs['V_fws_frac']}, {inputs['RH_room']}")
    n_s = inputs["gpus_in_series"]
    if not (n_s >= 1 and n_s == round(n_s)):
        raise ValueError(f"solve_rack: gpus_in_series must be a whole number >= 1, got {n_s}")
    limits = cfg["constraints"]["w_class_limits_C"]
    w_class = inputs.get("w_class", cfg["constraints"]["w_class"])
    if w_class not in limits:
        raise ValueError(f"solve_rack: w_class must be one of {sorted(limits)}, got {w_class!r}")


def _configure(inputs: dict, cfg: dict) -> dict:
    """Copy of cfg with the per-run inputs applied (cfg itself is not mutated)."""
    c = copy.deepcopy(cfg)
    c["plate"]["R_tim_Kcm2W"] = inputs["R_tim_Kcm2W"]
    c["gpus_in_series"] = round(inputs["gpus_in_series"])  # whole number, checked above
    c["cdu"]["phi_UA"] = inputs["phi_UA"]
    return c


def _size(cfg: dict) -> dict:
    """All sizing on the baseline config (pump at ``pump.T_size_C``, topology of cfg; D15)."""
    p = props(cfg["hydraulics"]["tcs_fluid"], cfg["pump"]["T_size_C"])
    fluids = {"sup": p, "tcs": p, "gpu": [p] * cfg["gpus_in_series"],
              "cpu": [p] * cfg["cpus_per_tray"]}
    return {"pump": size_pump(cfg, fluids), "fws_pump": size_fws_pump(cfg),
            "cdu": size_cdu(cfg), "drycooler": size_drycooler(cfg)}


def _fws_flow(inputs: dict, c: dict, sized: dict) -> dict:
    """FWS flow (measured at the CDU inlet, T_fws_set) and its pump (D17)."""
    V_m3s = inputs["V_fws_frac"] * lpm_to_m3s(c["v_fws_design_lpm"])
    m_kgs = props(c["fws_fluid"], inputs["T_fws_set"])["rho"] * V_m3s
    return {"V_m3s": V_m3s, "m_kgs": m_kgs,
            "op": fws_operating_point(V_m3s, sized["fws_pump"], c)}


def _flat(state: dict) -> list[float]:
    return [state["T_sup"], state["T_ret"], state["T_cdu_out"], state["T_fws_ret"],
            *state["gpu"], *state["cpu"]]


def _fluids(state: dict, c: dict) -> dict:
    """Lagged properties: supply, loop mean (lumped components), each plate (D20)."""
    name, T_sup = c["hydraulics"]["tcs_fluid"], state["T_sup"]

    def chain(T_outs: list[float]) -> list[dict]:
        T_ins = [T_sup, *T_outs[:-1]]
        return [props_mean(name, a, b) for a, b in zip(T_ins, T_outs, strict=True)]

    return {"sup": props(name, T_sup), "tcs": props(name, (T_sup + state["T_ret"]) / 2),
            "gpu": chain(state["gpu"]), "cpu": chain(state["cpu"])}


def _loop_pass(state: dict, inputs: dict, c: dict, sized: dict, fws: dict) -> dict:
    """One pass of SPEC §6 steps 2–6 at the lagged state; returns the new state."""
    name, fl = c["hydraulics"]["tcs_fluid"], _fluids(state, c)
    T_sup, rho_sup, u = state["T_sup"], fl["sup"]["rho"], inputs["u"]
    op = pump_operating_point(inputs["s_tcs"], sized["pump"], c, fl)
    m_tcs = rho_sup * op["V_tcs_m3s"]
    x, y, n_br = op["V_gpu_branch_m3s"], op["V_cpu_branch_m3s"], op["n_gpu_branches"]
    # branch_thermal takes V at the first plate's density; x, y are at ρ_sup (D20).
    gpu = branch_thermal(T_sup, x * (rho_sup / fl["gpu"][0]["rho"]), c["gpus_in_series"],
                         "gpu", u, c, fl["gpu"])
    cpu = branch_thermal(T_sup, y * (rho_sup / fl["cpu"][0]["rho"]), c["cpus_per_tray"],
                         "cpu", u, c, fl["cpu"])
    m_x, m_y = rho_sup * x, rho_sup * y
    h_mix = ((n_br * m_x * enthalpy(name, gpu["T_out_branch_C"])
              + m_y * enthalpy(name, cpu["T_out_branch_C"])) / (n_br * m_x + m_y))
    Q_tray_W = n_br * gpu["Q_branch_W"] + cpu["Q_branch_W"]
    T_ret = enthalpy_inv(name, h_mix + c["q_other_liquid_W"] / m_tcs)
    cdu = cdu_hx(T_ret, inputs["T_fws_set"], m_tcs, fws["m_kgs"],
                 props_mean(name, state["T_ret"], state["T_cdu_out"]),
                 props_mean(c["fws_fluid"], inputs["T_fws_set"], state["T_fws_ret"]),
                 sized["cdu"], c)
    Q_pump_tcs_W = op["W_pump_W"] * c["pump"]["eta_motor_vfd"]  # shaft power into the fluid
    T_sup_new = enthalpy_inv(name, enthalpy(name, cdu["T_tcs_out_C"]) + Q_pump_tcs_W / m_tcs)
    new = {"T_sup": T_sup_new, "T_ret": T_ret, "T_cdu_out": cdu["T_tcs_out_C"],
           "T_fws_ret": cdu["T_fws_out_C"], "gpu": gpu["T_out_C"], "cpu": cpu["T_out_C"]}
    return {"state": new, "T_sup_used": T_sup, "fluids": fl, "op": op, "gpu": gpu, "cpu": cpu,
            "cdu": cdu, "m_tcs": m_tcs, "m_x": m_x, "m_y": m_y, "h_mix": h_mix,
            "Q_tray_W": Q_tray_W, "Q_pump_tcs_W": Q_pump_tcs_W,
            "P_IT_W": c["n_trays"] * Q_tray_W + c["q_other_liquid_W"]}


def _fws_side(sol: dict, inputs: dict, c: dict, sized: dict, fws: dict) -> dict:
    """FWS pump heat (D20), dry-cooler dispatch and chiller trim (SPEC §5.6)."""
    water = c["fws_fluid"]
    Q_pump_fws_W = fws["op"]["W_pump_W"] * c["pump"]["eta_motor_vfd"]
    T_dc_in = enthalpy_inv(water, enthalpy(water, sol["cdu"]["T_fws_out_C"])
                           + Q_pump_fws_W / fws["m_kgs"])
    disp = dispatch_fws(T_dc_in, inputs["T_fws_set"], inputs["T_amb"], fws["m_kgs"],
                        sized["drycooler"], c)
    return {"Q_pump_fws_W": Q_pump_fws_W, "T_dc_in_C": T_dc_in, "dispatch": disp,
            "chiller": chiller(disp["Q_trim_W"], inputs["T_fws_set"], inputs["T_amb"], c)}


def _plates(sol: dict, c: dict) -> dict:
    """Re and regime of every plate at the solved flows (C6, Re_max)."""
    fl, rho_sup = sol["fluids"], sol["fluids"]["sup"]["rho"]
    plates = [coldplate(c["plate"], f, sol["op"]["V_gpu_branch_m3s"] * (rho_sup / f["rho"]))
              for f in fl["gpu"]]
    plates += [coldplate(c["plate"], f, sol["op"]["V_cpu_branch_m3s"] * (rho_sup / f["rho"]))
               for f in fl["cpu"]]
    return {"Re_max": max(p["Re"] for p in plates),
            "all_laminar": all(p["regime_flag"] == "laminar" for p in plates)}


def _energy_residuals(sol: dict, fside: dict, inputs: dict, c: dict, fws: dict) -> dict:
    """Absolute energy residuals [W] per component, TCS loop and whole plant (V5; D20)."""
    name, water = c["hydraulics"]["tcs_fluid"], c["fws_fluid"]

    def h(T_C: float) -> float:
        return enthalpy(name, T_C)

    m_br = {"gpu": sol["m_x"], "cpu": sol["m_y"]}
    plates = max(abs(q - m_br[k] * (h(b) - h(a)))
                 for k in ("gpu", "cpu")
                 for q, a, b in zip(sol[k]["Q_W"], sol[k]["T_in_C"], sol[k]["T_out_C"],
                                    strict=True))
    cdu, disp = sol["cdu"], fside["dispatch"]
    m_tray = sol["op"]["n_gpu_branches"] * sol["m_x"] + sol["m_y"]
    Q_in_W = sol["P_IT_W"] + sol["Q_pump_tcs_W"]
    return {
        "plates_W": plates,
        "tray_mix_W": abs(sol["Q_tray_W"] - m_tray * (sol["h_mix"] - h(sol["T_sup_used"]))),
        "cdu_tcs_W": abs(sol["m_tcs"] * (h(sol["state"]["T_ret"]) - h(cdu["T_tcs_out_C"]))
                         - cdu["Q_W"]),
        "cdu_fws_W": abs(fws["m_kgs"] * (enthalpy(water, cdu["T_fws_out_C"])
                                         - enthalpy(water, inputs["T_fws_set"])) - cdu["Q_W"]),
        "loop_W": abs(Q_in_W - cdu["Q_W"]),
        "plant_W": abs(Q_in_W + fside["Q_pump_fws_W"] - disp["Q_dc_W"] - disp["Q_trim_W"]),
    }


def _outputs(sol: dict, inputs: dict, c: dict, sized: dict, fws: dict, iterations: int,
             history: list[float]) -> dict:
    """Assemble outputs, totals (SPEC §5.7), constraint flags (§5.8) and diagnostics (§6)."""
    fside, plates = _fws_side(sol, inputs, c, sized, fws), _plates(sol, c)
    disp, ch, op, cdu = fside["dispatch"], fside["chiller"], sol["op"], sol["cdu"]
    T_ret = sol["state"]["T_ret"]
    W_pump_fws_W = fws["op"]["W_pump_W"]
    P_cool_W = op["W_pump_W"] + W_pump_fws_W + disp["W_fan_W"] + ch["W_chiller_W"]
    rho_ret = props(c["hydraulics"]["tcs_fluid"], T_ret)["rho"]
    A_m2 = math.pi * c["constraints"]["manifold_ID_m"] ** 2 / 4
    out = {
        "T_j_max": max(sol["gpu"]["T_j_C"]), "T_tcs_sup": sol["T_sup_used"],
        "T_tcs_ret": T_ret, "T_fws_sup": inputs["T_fws_set"],
        "T_fws_ret": cdu["T_fws_out_C"], "V_tcs_lpm": op["V_tcs_m3s"] * LPM_PER_M3S,
        "V_fws_lpm": fws["V_m3s"] * LPM_PER_M3S, "s_tcs": inputs["s_tcs"],
        "s_fws": fws["op"]["s_fws"], "s_fan": disp["s_fan"], "mode": disp["mode"],
        "dp_tcs_kPa": op["dp_total_Pa"] / PA_PER_KPA, "P_IT_W": sol["P_IT_W"],
        "W_pump_tcs_W": op["W_pump_W"], "W_pump_fws_W": W_pump_fws_W,
        "W_fan_W": disp["W_fan_W"], "W_chiller_W": ch["W_chiller_W"], "P_cool_W": P_cool_W,
        "P_total_W": sol["P_IT_W"] + P_cool_W, "pPUE_cool": (sol["P_IT_W"] + P_cool_W)
        / sol["P_IT_W"], "Q_cdu_W": cdu["Q_W"], "Q_dc_W": disp["Q_dc_W"],
        "Q_trim_W": disp["Q_trim_W"], "Q_pump_tcs_W": sol["Q_pump_tcs_W"],
        "Q_pump_fws_W": fside["Q_pump_fws_W"], "T_cdu_out_C": cdu["T_tcs_out_C"],
        "T_dc_in_C": fside["T_dc_in_C"], "T_coil_out_C": disp["T_coil_out_C"],
        "bypass_frac": disp["bypass_frac"], "coil_freeze_risk": disp["coil_freeze_risk"],
        "COP": ch["COP"], "lift_clipped": ch["lift_clipped"], "eps_cdu": cdu["eps"],
        "UA_cdu_WK": cdu["UA_WK"], "Re_max": plates["Re_max"],
        "all_laminar": plates["all_laminar"], "kappa_max": max(sol["gpu"]["kappa"]),
        "T_j_C": sol["gpu"]["T_j_C"], "v_manifold_ret_ms": sol["m_tcs"] / (rho_ret * A_m2),
        "converged": True, "iterations": iterations, "residual_history_K": history,
        "op_iterations": op["iterations"], "split_iterations": op["split_iterations"],
    }
    flags = constraints(out | {"RH_room": inputs["RH_room"], "T_fws_set": inputs["T_fws_set"],
                               "w_class": inputs.get("w_class", c["constraints"]["w_class"])},
                        c)
    return out | flags | {"feasible": not any(flags[f] for f in FLAGS),
                          "energy_residuals_W": _energy_residuals(sol, fside, inputs, c, fws)}


def solve_rack_batch(table: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Row-wise ``solve_rack`` for dataset generation, keeping failed rows (SPEC §6, §9; D20).

    Statuses: ``ok``; ``runaway`` (ThermalRunawayError: outputs NaN, C1 = 1, infeasible; D11);
    ``out_of_property_range`` (PropertyRangeError on any pass: outputs NaN, C4 = 1, infeasible;
    D20); ``not_converged`` (ConvergenceError: outputs and flags NaN). Any other error
    propagates. Flags and ``feasible`` are floats (1 violated / 0 / NaN unknown).

    Args:
        table: one row per case with the ``solve_rack`` input columns.
        cfg: full config.

    Returns:
        DataFrame: the inputs plus scalar outputs, ``status`` and ``converged``;
        ``attrs["status_summary"]`` = {status: {"count", "share"}} (metadata for the Day 8
        sidecar).
    """
    rows = [_batch_row(row._asdict(), cfg) for row in table.itertuples(index=False)]
    out = pd.concat([table.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
    counts = out["status"].value_counts()
    out.attrs["status_summary"] = {s: {"count": int(n), "share": n / len(out)}
                                   for s, n in counts.items()}
    return out


BATCH_COLUMNS = ("T_j_max", "T_tcs_sup", "T_tcs_ret", "T_fws_ret", "V_tcs_lpm", "V_fws_lpm",
                 "dp_tcs_kPa", "s_fws", "s_fan", "P_IT_W", "W_pump_tcs_W", "W_pump_fws_W",
                 "W_fan_W", "W_chiller_W", "P_cool_W", "P_total_W", "pPUE_cool", "Re_max",
                 "kappa_max", "T_coil_out_C", "iterations")
FAILED_STATUS = ((ThermalRunawayError, "runaway", "C1"),
                 (PropertyRangeError, "out_of_property_range", "C4"),
                 (ConvergenceError, "not_converged", None))


def _batch_row(inputs: dict, cfg: dict) -> dict:
    """One batch row: scalar outputs and float flags, or the failed-row record."""
    try:
        out = solve_rack(inputs, cfg)
    except tuple(e for e, _, _ in FAILED_STATUS) as err:
        status, flag = next((s, f) for e, s, f in FAILED_STATUS if isinstance(err, e))
        known = flag is not None
        flags = {f: (1.0 if f == flag else math.nan) for f in FLAGS}
        return ({k: math.nan for k in BATCH_COLUMNS} | flags
                | {"mode": "", "coil_freeze_risk": math.nan,
                   "feasible": 0.0 if known else math.nan, "status": status,
                   "converged": False})
    return ({k: out[k] for k in BATCH_COLUMNS} | {f: float(out[f]) for f in FLAGS}
            | {"mode": out["mode"], "coil_freeze_risk": float(out["coil_freeze_risk"]),
               "feasible": float(out["feasible"]), "status": "ok", "converged": True})
