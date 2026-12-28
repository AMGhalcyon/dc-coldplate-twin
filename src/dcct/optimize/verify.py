"""Solver check of every optimized setting, and the V-OPT grid (SPEC §11.1; decisions.md D40).

``verified_optimum`` is the only way an optimized setting leaves the optimizer: it re-solves the
choice with ``solve_rack`` and raises z until the solver accepts it, or records why it did not.
C2 is always taken from the room dew point, not from RH_room (D28, D29). Orchestration only, so no
MATLAB twin.
"""

from math import nan

import numpy as np
import pandas as pd

from dcct.annual.weather import hour_of_day
from dcct.annual.workload import PROFILES, workload_profile
from dcct.data.generate import generate
from dcct.optimize.operational import (
    DECISION,
    Condition,
    box,
    condition,
    grid_points,
    optimize_operation,
)
from dcct.physics.solve_rack import FAILED_STATUS, FLAGS, REQUIRED_INPUTS, solve_rack
from dcct.surrogate.checks import Candidate

VERIFIED, NOT_VERIFIED, INFEASIBLE = "verified", "not_verified", "infeasible"
SOLVE_ERRORS = tuple(error for error, _, _ in FAILED_STATUS)
SOLVER_OUTPUTS = ("P_total_W", "P_IT_W", "P_cool_W", "T_j_max", "T_tcs_sup", "T_tcs_ret",
                  "V_tcs_lpm", "mode")
RANDOM = "random"


# --- one setting -----------------------------------------------------------------------------

def _rack_inputs(cond: Condition, cfg: dict) -> dict:
    """``solve_rack`` inputs that do not depend on the setting. RH_room only enters the solver's
    C2, which is replaced by the dew-point form, so any valid value serves."""
    return {"u": cond.u, "T_amb": cond.T_amb, "RH_room": cfg["room"]["RH_room_max"],
            "R_tim_Kcm2W": cond.R_tim_Kcm2W, "phi_UA": cond.phi_UA,
            "gpus_in_series": cond.gpus_in_series}


def solver_check(x: np.ndarray, cond: Condition, cfg: dict) -> tuple[dict | None, dict]:
    """Solve one setting and list what it breaks (SPEC §5.8).

    Args:
        x: ``DECISION`` [°C, -, -].
        cond: the condition.
        cfg: full config.

    Returns:
        (``solve_rack`` output, or None if the solve failed; {flag: excess over the limit}, empty
        if the setting is accepted). Excess: C1, C2, C3, C4 [K], C5 [m/s], C6 Re_max − limit [-],
        C7 None. A failed solve gives {status: None}.
    """
    inputs = _rack_inputs(cond, cfg) | dict(zip(DECISION, map(float, x), strict=True))
    try:
        out = solve_rack(inputs | {"w_class": cond.w_class}, cfg)
    except SOLVE_ERRORS as err:
        status = next(s for error, s, _ in FAILED_STATUS if isinstance(err, error))
        return None, {status: None}
    c = cfg["constraints"]
    T_sup_min_C = cond.T_dew_C + c["dew_margin_K"]
    broken = {f: out[f] for f in FLAGS} | {"C2": out["T_tcs_sup"] < T_sup_min_C}
    excess = {"C1": out["T_j_max"] - (cfg["T_j_lim_C"] - c["T_j_margin_K"]),
              "C2": T_sup_min_C - out["T_tcs_sup"],
              "C3": inputs["T_fws_set"] - c["w_class_limits_C"][cond.w_class],
              "C4": out["T_tcs_ret"] - c["T_tcs_ret_max_C"],
              "C5": out["v_manifold_ret_ms"] - c["v_manifold_max_ms"],
              "C6": out["Re_max"] - cfg["plate"]["Re_laminar_max"],
              "C7": None}
    return out, {f: excess[f] for f in FLAGS if broken[f]}


def _record(status: str, cond: Condition, settings: dict, z: float, found: dict,
            out: dict | None, violations: dict, history: list, fallback: bool = False) -> dict:
    T_lo_C, T_hi_C = settings["bounds"]["T_amb"]
    empty = {k: nan for k in SOLVER_OUTPUTS} | {"mode": ""}
    return ({"status": status, "fallback": fallback,
             "T_amb_outside_dataset": not T_lo_C <= cond.T_amb <= T_hi_C, "z": z,
             "n_rejected": sum(h["violations"] is not None for h in history),
             "slsqp_used": found["slsqp_used"]}
            | dict(zip(DECISION, map(float, found["x"]), strict=True))
            | {"P_total_surrogate_W": found["P_total_W"]}
            | ({k: out[k] for k in SOLVER_OUTPUTS} if out else empty)
            | {"violations": violations, "history": history})


def verified_optimum(model: Candidate, cond: Condition, cfg: dict, settings: dict) -> dict:
    """Optimize, re-solve with the physics model, raise z while the solver rejects (SPEC §11.1).

    z starts at ``z0`` and rises by ``z_step`` at most ``max_z_steps`` times (D40).

    Args:
        model: the final surrogate (D39).
        cond: the condition.
        cfg: full config, used by the margins and by the solver.
        settings: ``load_optimize_config()``.

    Returns:
        dict: ``status``: ``verified`` (the solver accepts the setting), ``not_verified`` (still
        rejected after the last step, or no feasible grid point at a higher z) or ``infeasible``
        (no feasible grid point at z0 and the solver rejects the least-violating one). Only
        ``verified`` is a clean hour. ``fallback``: verified although no grid point met the
        margins. ``z`` [-] of the returned setting, ``n_rejected``, ``slsqp_used``,
        ``T_amb_outside_dataset``, ``DECISION`` [°C, -, -], ``P_total_surrogate_W`` [W], the
        solver's ``SOLVER_OUTPUTS`` (NaN if it failed), ``violations`` of the returned setting and
        ``history`` of every rejection ({z, x, violations}; violations None where no grid point
        was left).
    """
    history, last = [], None
    for step in range(settings["max_z_steps"] + 1):
        z = settings["z0"] + step * settings["z_step"]
        found = optimize_operation(model, cond, z, cfg, settings)
        if step and not found["feasible"]:
            history.append({"z": z, "violations": None})
            break
        out, violations = solver_check(found["x"], cond, cfg)
        if not violations:
            return _record(VERIFIED, cond, settings, z, found, out, {}, history,
                           fallback=not found["feasible"])
        history.append({"z": z, "x": [float(v) for v in found["x"]], "violations": violations})
        last = (z, found, out, violations)
        if not found["feasible"]:
            return _record(INFEASIBLE, cond, settings, *last, history)
    return _record(NOT_VERIFIED, cond, settings, *last, history)


# --- the conditions of V-OPT and of the timing sample ----------------------------------------

def _hour(weather: dict, annual: dict, site: str, workload: str, i: int) -> dict:
    """One weather hour with its workload u; the room takes the outdoor dew point (D28)."""
    wx = weather[site]
    u = workload_profile(workload, hour_of_day(wx), annual)
    return {"site": site, "workload": workload, "time_local": wx["time_local"].iloc[i],
            "u": float(u[i]), "T_amb": float(wx["T_amb"].iloc[i]),
            "T_dew_C": float(wx["T_dew_C"].iloc[i])}


def _highest_load(weather: dict, annual: dict) -> tuple[str, int]:
    """(site, row) of the highest training-workload u, the hottest such hour."""
    best = []
    for site, wx in weather.items():
        u = workload_profile("training", hour_of_day(wx), annual)
        at_max = np.flatnonzero(u == u.max())
        i = int(at_max[wx["T_amb"].to_numpy()[at_max].argmax()])
        best.append((u[i], wx["T_amb"].iloc[i], site, i))
    return max(best)[2:]


def vopt_conditions(weather: dict, annual: dict, cfg: dict, settings: dict) -> pd.DataFrame:
    """The 20 V-OPT conditions: ten per W-class of ``policies.w_classes`` (D40).

    Six random hours, one per site and workload (their own for each class), and four hard hours
    that are the same for both classes: the hottest at Phoenix (training), the coldest at Ashburn
    and the highest dew point at Ashburn (both inference) and the highest load.

    Args:
        weather: ``load_weather`` frame per site [°C].
        annual: ``config/annual.json``.
        cfg: full config.
        settings: ``load_optimize_config()`` (``vopt.seed``).

    Returns:
        DataFrame: ``w_class``, ``case``, ``site``, ``workload``, ``time_local``, ``u`` [-],
        ``T_amb``, ``T_dew_C`` [°C].
    """
    phoenix, ashburn = weather["phoenix"], weather["ashburn"]
    hard = [("hottest_phoenix", "phoenix", "training", int(phoenix["T_amb"].to_numpy().argmax())),
            ("coldest_ashburn", "ashburn", "inference", int(ashburn["T_amb"].to_numpy().argmin())),
            ("most_humid_ashburn", "ashburn", "inference",
             int(ashburn["T_dew_C"].to_numpy().argmax()))]
    site, i = _highest_load(weather, annual)
    hard.append(("highest_load", site, "training", i))
    rows = []
    for c, w_class in enumerate(annual["policies"]["w_classes"]):
        for s, site in enumerate(annual["sites"]):
            for w, workload in enumerate(PROFILES):
                rng = np.random.default_rng([settings["vopt"]["seed"], c, s, w])
                i = int(rng.integers(len(weather[site])))
                rows.append({"w_class": w_class, "case": RANDOM}
                            | _hour(weather, annual, site, workload, i))
        rows += [{"w_class": w_class, "case": case} | _hour(weather, annual, site, workload, i)
                 for case, site, workload, i in hard]
    return pd.DataFrame(rows)


def timing_conditions(weather: dict, annual: dict, cfg: dict, settings: dict) -> pd.DataFrame:
    """``timing.hours_per_cell`` random hours for every site × workload × W-class (D40).

    Args and columns as ``vopt_conditions``.
    """
    seed, n = settings["timing"]["seed"], settings["timing"]["hours_per_cell"]
    rows = []
    for c, w_class in enumerate(annual["policies"]["w_classes"]):
        for s, site in enumerate(annual["sites"]):
            for w, workload in enumerate(PROFILES):
                rng = np.random.default_rng([seed, c, s, w])
                rows += [{"w_class": w_class, "case": RANDOM}
                         | _hour(weather, annual, site, workload, int(i))
                         for i in np.sort(rng.choice(len(weather[site]), n, replace=False))]
    return pd.DataFrame(rows)


def row_condition(row, cfg: dict) -> Condition:
    """The ``Condition`` of one row of ``vopt_conditions`` (``u``, ``T_amb``, ``T_dew_C``,
    ``w_class``)."""
    return condition(row.u, row.T_amb, row.T_dew_C, row.w_class, cfg)


# --- the brute-force solver grid ---------------------------------------------------------------

def vopt_grid(conditions: pd.DataFrame, cfg: dict, settings: dict, workers: int) -> pd.DataFrame:
    """Every point of the settings grid at every condition, solved (SPEC §11.1 V-OPT).

    Args:
        conditions: ``vopt_conditions`` rows.
        cfg: the default config; ``generate`` solves with that one only.
        settings: ``load_optimize_config()``.
        workers: chunks solved at the same time [-].

    Returns:
        ``solve_rack_batch`` columns and ``condition`` (row number in ``conditions``).
    """
    parts = []
    for i, row in enumerate(conditions.itertuples(index=False)):
        cond = row_condition(row, cfg)
        points = grid_points(*box(cond, cfg, settings), settings)
        parts.append(pd.DataFrame(points, columns=list(DECISION))
                     .assign(**_rack_inputs(cond, cfg), condition=i))
    table = pd.concat(parts, ignore_index=True)
    solved, _ = generate(table[list(REQUIRED_INPUTS)].astype(float), "python", workers)
    return solved.assign(condition=table["condition"].to_numpy())


def best_feasible(rows: pd.DataFrame, cond: Condition, cfg: dict) -> dict:
    """The lowest-power solved grid point that breaks no limit at this condition.

    C3 is left out (the grid stops at the class limit; the solver flags it for the default class
    only) and C2 is taken from the dew point.

    Args:
        rows: ``vopt_grid`` rows of one condition.
        cond: that condition.
        cfg: full config.

    Returns:
        dict: ``grid_P_total_W`` [W] and ``grid_T_fws_set``, ``grid_s_tcs``, ``grid_V_fws_frac``
        (NaN if no point is feasible), ``grid_n_feasible``, ``grid_n_not_converged``.
    """
    ok = ((rows["status"] == "ok") & (rows[["C1", "C4", "C5", "C6", "C7"]] == 0).all(axis=1)
          & (rows["T_tcs_sup"] >= cond.T_dew_C + cfg["constraints"]["dew_margin_K"]))
    counts = {"grid_n_feasible": int(ok.sum()),
              "grid_n_not_converged": int((rows["status"] == "not_converged").sum())}
    names = ("P_total_W", *DECISION)
    if not ok.any():
        return {f"grid_{k}": nan for k in names} | counts
    best = rows.loc[rows.loc[ok, "P_total_W"].idxmin()]
    return {f"grid_{k}": float(best[k]) for k in names} | counts
