"""Operational optimizer: T_fws_set, s_tcs and V_fws_frac at one condition (SPEC §11.1; D40).

min P_total subject to the limits C1, C2, C4, C5 and C6 of SPEC §5.8, each moved inward by z·σ;
C3 and C7 hold inside the box of the decision variables. The surrogate is searched on a grid and
then by one SLSQP run from the best feasible grid point. No result of this module is trusted by
itself: ``dcct.optimize.verify`` re-solves every choice. Orchestration only, so no MATLAB twin.
"""

import itertools
from dataclasses import dataclass
from math import isfinite, pi

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from dcct.physics.config import REPO_ROOT, load_config
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.props import _table
from dcct.surrogate.checks import Candidate, predict_candidate
from dcct.surrogate.features import _props_at
from dcct.surrogate.train import load_surrogate_config

OPTIMIZE_CONFIG = REPO_ROOT / "config" / "optimize.json"
DECISION = ("T_fws_set", "s_tcs", "V_fws_frac")
LIMITS = ("C1", "C2", "C4", "C5", "C6")
W_PER_KW = 1000.0
NOT_FINITE = 1e3  # what SLSQP sees for a point without a prediction (kW, K, m/s or -)


@dataclass(frozen=True)
class Condition:
    """What the optimizer is given: load, weather, room, class and the rack's state."""

    u: float
    T_amb: float
    T_dew_C: float
    w_class: str
    R_tim_Kcm2W: float
    phi_UA: float
    gpus_in_series: int


def condition(u: float, T_amb: float, T_dew_C: float, w_class: str, cfg: dict) -> Condition:
    """A checked ``Condition`` for the rack of ``cfg``.

    The room is given by its dew point, not by RH_room: without humidity control the room's
    relative humidity can exceed 1 (D28), which ``solve_rack`` does not accept.

    Args:
        u: GPU utilisation [-], 0 to 1.
        T_amb: outdoor dry bulb [°C].
        T_dew_C: room dew point [°C] (C2).
        w_class: facility water class, a key of ``constraints.w_class_limits_C`` (C3).
        cfg: full config (``plate.R_tim_Kcm2W``, ``cdu.phi_UA``, ``gpus_in_series``).

    Raises:
        ValueError: a value that is not finite, u outside [0, 1] or an unknown class.
    """
    if not (all(map(isfinite, (u, T_amb, T_dew_C))) and 0 <= u <= 1):
        raise ValueError(f"condition: need finite values and 0 <= u <= 1, got u = {u}, "
                         f"T_amb = {T_amb}, T_dew_C = {T_dew_C}")
    if w_class not in cfg["constraints"]["w_class_limits_C"]:
        raise ValueError(f"condition: unknown w_class {w_class!r}")
    return Condition(float(u), float(T_amb), float(T_dew_C), w_class,
                     cfg["plate"]["R_tim_Kcm2W"], cfg["cdu"]["phi_UA"], cfg["gpus_in_series"])


def load_optimize_config() -> dict:
    """``config/optimize.json`` with the values that live elsewhere.

    Returns:
        The file plus ``z0`` [-] (``surrogate.json``), ``sigma["T_j_max"]`` [K] (k·σ of
        ``surrogate_final.json``) and ``bounds`` {name: [min, max]} of the decision variables and
        of the dataset's T_amb [°C, -, -, °C] (``sampling_bounds.json``).
    """
    settings = load_config(OPTIMIZE_CONFIG)
    final = load_config(REPO_ROOT / "config" / "surrogate_final.json")
    sampled = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    return settings | {
        "z0": load_surrogate_config()["z"],
        "sigma": settings["sigma"] | {"T_j_max": final["k"] * final["sigma_K"]},
        "bounds": {k: [sampled[k]["min"], sampled[k]["max"]] for k in (*DECISION, "T_amb")}}


def box(cond: Condition, cfg: dict, settings: dict) -> tuple[np.ndarray, np.ndarray]:
    """Lower and upper bounds of ``DECISION`` [°C, -, -]; T_fws_set stops at the class (C3)."""
    lo, hi = (np.array([settings["bounds"][k][end] for k in DECISION], float) for end in (0, 1))
    hi[0] = min(hi[0], cfg["constraints"]["w_class_limits_C"][cond.w_class])
    return lo, hi


def grid_points(lo: np.ndarray, hi: np.ndarray, settings: dict) -> np.ndarray:
    """Full factorial of ``settings["grid"]`` points per variable, shape (points, 3)."""
    axes = [np.linspace(a, b, settings["grid"][k])
            for k, a, b in zip(DECISION, lo, hi, strict=True)]
    return np.array(list(itertools.product(*axes)))


def margins(pred: pd.DataFrame, T_dew_C: float, z: float, sigma: dict, cfg: dict) -> pd.DataFrame:
    """How far each limit of SPEC §5.8 is from being broken, after moving it inward by z·σ.

    Positive means violated: C1 T_j_max + z·σ − (T_j_lim − margin) [K]; C2 T_dew + dew margin −
    (T_tcs_sup − z·σ) [K]; C4 T_tcs_ret + z·σ − its limit [K]; C5 the return-manifold velocity at
    V_tcs + z·σ, ρ_sup·V/(ρ_ret·A), − its limit [m/s]; C6 (Re_max + z·σ)/Re_laminar_max − 1 [-].

    Args:
        pred: ``T_j_max``, ``T_tcs_sup``, ``T_tcs_ret`` [°C], ``V_tcs_lpm`` [L/min], ``Re_max``
            [-], predicted or solved.
        T_dew_C: room dew point [°C].
        z: margin in standard deviations [-]; 0 gives the solver's own flags.
        sigma: {quantity: σ} in the units of ``pred``.
        cfg: full config (``constraints``, ``T_j_lim_C``, ``plate``, ``hydraulics.tcs_fluid``).

    Returns:
        DataFrame, same index, columns ``LIMITS``; inf where a value is missing.
    """
    c, fluid = cfg["constraints"], cfg["hydraulics"]["tcs_fluid"]
    T_grid_C = _table(fluid)[:, 0]
    # Clipped only so that a density exists; a return above the table is far over the C4 limit.
    rho_sup, rho_ret = (_props_at(fluid, np.clip(pred[name].to_numpy(float), T_grid_C[0],
                                                 T_grid_C[-1]))["rho"]
                        for name in ("T_tcs_sup", "T_tcs_ret"))
    V_m3s = lpm_to_m3s(pred["V_tcs_lpm"].to_numpy(float) + z * sigma["V_tcs_lpm"])
    A_m2 = pi * c["manifold_ID_m"] ** 2 / 4
    out = pd.DataFrame({
        "C1": pred["T_j_max"] + z * sigma["T_j_max"] - (cfg["T_j_lim_C"] - c["T_j_margin_K"]),
        "C2": T_dew_C + c["dew_margin_K"] - (pred["T_tcs_sup"] - z * sigma["T_tcs_sup"]),
        "C4": pred["T_tcs_ret"] + z * sigma["T_tcs_ret"] - c["T_tcs_ret_max_C"],
        "C5": V_m3s * rho_sup / (rho_ret * A_m2) - c["v_manifold_max_ms"],
        "C6": (pred["Re_max"] + z * sigma["Re_max"]) / cfg["plate"]["Re_laminar_max"] - 1,
    }, index=pred.index)
    return out.where(np.isfinite(out), np.inf)


def evaluate(model: Candidate, x: np.ndarray, cond: Condition, z: float, cfg: dict,
             settings: dict) -> tuple[np.ndarray, np.ndarray]:
    """One batched surrogate call: P_total and the margins of every setting.

    Args:
        model: the final surrogate (D39).
        x: settings, shape (points, 3) in the order of ``DECISION`` [°C, -, -].
        cond: the condition.
        z: margin [-].
        cfg: full config.
        settings: ``load_optimize_config()``.

    Returns:
        (P_total [W], margins shape (points, ``LIMITS``)); both inf where there is no P_total
        (facility water outside the property table).
    """
    inputs = pd.DataFrame(np.atleast_2d(x), columns=list(DECISION)).assign(
        u=cond.u, T_amb=cond.T_amb, R_tim_Kcm2W=cond.R_tim_Kcm2W, phi_UA=cond.phi_UA,
        gpus_in_series=cond.gpus_in_series)
    pred = predict_candidate(model, inputs)
    P_W = pred["P_total_W"].to_numpy(float).copy()
    g = margins(pred, cond.T_dew_C, z, settings["sigma"], cfg).to_numpy().copy()
    missing = ~np.isfinite(P_W)
    P_W[missing], g[missing] = np.inf, np.inf
    return P_W, g


def _slsqp(fun, x0: np.ndarray, lo: np.ndarray, hi: np.ndarray, s: dict) -> np.ndarray:
    """One SLSQP run in the unit box, with forward differences taken in one call per point."""
    span, memo = hi - lo, {}

    def at(y):
        y = np.clip(y, 0.0, 1.0)
        key = y.tobytes()
        if key not in memo:
            step = np.where(y + s["step"] <= 1, s["step"], -s["step"])
            P_W, g = fun(lo + np.vstack([y, y + np.diag(step)]) * span)
            P_kW = np.where(np.isfinite(P_W), P_W / W_PER_KW, NOT_FINITE)
            g = np.where(np.isfinite(g), g, NOT_FINITE)
            memo[key] = (P_kW[0], g[0], (P_kW[1:] - P_kW[0]) / step, (g[1:] - g[0]).T / step)
        return memo[key]

    # SLSQP meets an active limit only to its own tolerance, so it aims just inside each one.
    result = minimize(lambda y: at(y)[0], (x0 - lo) / span, jac=lambda y: at(y)[2],
                      method="SLSQP", bounds=[(0.0, 1.0)] * len(x0),
                      constraints={"type": "ineq", "fun": lambda y: -at(y)[1] - s["inside"],
                                   "jac": lambda y: -at(y)[3]},
                      options={"maxiter": s["max_iter"], "ftol": s["ftol"]})
    return lo + np.clip(result.x, 0.0, 1.0) * span


def optimize_operation(model: Candidate, cond: Condition, z: float, cfg: dict,
                       settings: dict) -> dict:
    """Surrogate grid, then SLSQP from its best feasible point (SPEC §11.1; D40).

    The SLSQP end point is taken only if it meets every margin and needs less power than the grid
    point; otherwise the grid point is kept.

    Args:
        model: the final surrogate (D39).
        cond: the condition.
        z: margin [-].
        cfg: full config.
        settings: ``load_optimize_config()``.

    Returns:
        dict: ``x`` (``DECISION``) [°C, -, -], ``P_total_W`` [W] (surrogate), ``feasible``,
        ``slsqp_used``. Without a feasible grid point ``x`` is the grid point whose largest margin
        is smallest (mixed units; only a point to hand to the solver) and ``feasible`` is False.
    """
    lo, hi = box(cond, cfg, settings)

    def fun(x):
        return evaluate(model, x, cond, z, cfg, settings)

    points = grid_points(lo, hi, settings)
    P_W, g = fun(points)
    ok = (g <= 0).all(axis=1)
    if not ok.any():
        i = int(np.where(np.isfinite(P_W), g.max(axis=1), np.inf).argmin())
        return {"x": points[i], "P_total_W": float(P_W[i]), "feasible": False,
                "slsqp_used": False}
    i = int(np.where(ok, P_W, np.inf).argmin())
    x_end = _slsqp(fun, points[i], lo, hi, settings["slsqp"])
    P_end_W, g_end = fun(x_end)
    if (g_end <= 0).all() and P_end_W[0] < P_W[i]:
        return {"x": x_end, "P_total_W": float(P_end_W[0]), "feasible": True, "slsqp_used": True}
    return {"x": points[i], "P_total_W": float(P_W[i]), "feasible": True, "slsqp_used": False}
