"""Surrogate features and the 0-D physics baseline (SPEC §10; decisions.md D31).

Every feature is built from the solver inputs and the config, never from an output column, and
never from ``RH_room`` (D28: room humidity enters only C2, which is closed form). The four
engineered features are rough physical estimates, not solver results:

- ``mcp_est_WK``: TCS capacity rate ṁ·c_p at the full-speed design flow scaled by ``s_tcs``,
  properties at T_fws_set + CDU approach (the supply temperature the loop settles near).
- ``dT_cal_est_K``: caloric rise Q_design·u / (ṁ·c_p) (SPEC §10; cf. E6 R_cal).
- ``T_fws_minus_amb_K``: facility water set point minus outdoor air [K].
- ``Re_est``: channel Reynolds number (E2) of a plate at an even split over the tray's branches.
"""

import numpy as np
import pandas as pd

from dcct.physics.coldplate import _geometry
from dcct.physics.hydraulics import lpm_to_m3s
from dcct.physics.plate_thermal import KCM2_TO_KM2, plate_thermal
from dcct.physics.props import COLUMNS, PropertyRangeError, _table, props
from dcct.physics.pump import W_PER_KW, design_heat_W

INPUT_COLUMNS = ("u", "T_amb", "T_fws_set", "s_tcs", "V_fws_frac", "R_tim_Kcm2W", "phi_UA",
                 "gpus_in_series")
ENGINEERED_COLUMNS = ("mcp_est_WK", "dT_cal_est_K", "T_fws_minus_amb_K", "Re_est")
FEATURE_COLUMNS = INPUT_COLUMNS + ENGINEERED_COLUMNS
# D36: what a T_j_max model may see; T_j_max does not depend on T_amb (D26).
NO_AMB_COLUMNS = tuple(c for c in FEATURE_COLUMNS if c not in ("T_amb", "T_fws_minus_amb_K"))


def _props_at(fluid: str, T_C: np.ndarray) -> dict[str, np.ndarray]:
    """``props`` for an array of temperatures: the same table and linear interpolation (SPEC §5.1).

    Args:
        fluid: table name, e.g. ``"pg25"`` [-].
        T_C: temperatures [°C], inside the table range.

    Returns:
        ``rho`` [kg/m³], ``cp`` [J/(kg·K)], ``mu`` [Pa·s] at each temperature.

    Raises:
        PropertyRangeError: a temperature outside the table (nothing is extrapolated).
    """
    table = _table(fluid)
    T_grid_C = table[:, 0]
    if T_C.min() < T_grid_C[0] or T_C.max() > T_grid_C[-1]:
        raise PropertyRangeError(f"_props_at: temperatures [{T_C.min()}, {T_C.max()}] degC are "
                                 f"outside the {fluid} table [{T_grid_C[0]}, {T_grid_C[-1]}]")
    return {name: np.interp(T_C, T_grid_C, table[:, COLUMNS.index(name)])
            for name in ("rho", "cp", "mu")}


def build_features(inputs: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """The eight solver inputs without ``RH_room`` plus four engineered estimates (SPEC §10; D30).

    Args:
        inputs: one row per case with ``INPUT_COLUMNS`` [units as in ``solve_rack``]; other
            columns are ignored.
        cfg: full config (rack counts, ``design_flow_lpm_per_kW_full_speed``,
            ``cdu_approach_K`` [K], ``hydraulics.tcs_fluid``, ``plate``).

    Returns:
        DataFrame, same index, columns ``FEATURE_COLUMNS``, float64: the inputs, then
        ``mcp_est_WK`` [W/K], ``dT_cal_est_K`` [K], ``T_fws_minus_amb_K`` [K], ``Re_est`` [-].

    Raises:
        KeyError: an input column is missing.
        PropertyRangeError: T_fws_set + approach outside the property table.
    """
    X = inputs.loc[:, list(INPUT_COLUMNS)].astype(float)
    p = _props_at(cfg["hydraulics"]["tcs_fluid"],
                  (X["T_fws_set"] + cfg["cdu_approach_K"]).to_numpy())
    Q_design_W = design_heat_W(cfg)
    V_full_m3s = lpm_to_m3s(cfg["design_flow_lpm_per_kW_full_speed"] * Q_design_W / W_PER_KW)
    V_est_m3s = X["s_tcs"].to_numpy() * V_full_m3s
    mcp_est_WK = p["rho"] * V_est_m3s * p["cp"]
    # Branches per tray: parallel GPU branches plus the CPU branch; one plate sees one branch.
    n_branches = cfg["gpus_per_tray"] / X["gpus_in_series"].to_numpy() + 1
    V_plate_m3s = V_est_m3s / cfg["n_trays"] / n_branches
    g = _geometry(cfg["plate"])
    Re_est = p["rho"] * V_plate_m3s / (g["N_ch"] * g["A_ch_m2"]) * g["D_h_m"] / p["mu"]
    return X.assign(mcp_est_WK=mcp_est_WK,
                    dT_cal_est_K=Q_design_W * X["u"].to_numpy() / mcp_est_WK,
                    T_fws_minus_amb_K=X["T_fws_set"] - X["T_amb"], Re_est=Re_est)


def _slope(fluid: str, column: str, T_C: np.ndarray) -> np.ndarray:
    """Derivative of one linearly interpolated property by temperature [unit per K]; at a table
    node, the slope of the segment above it."""
    table = _table(fluid)
    T_grid_C, values = table[:, 0], table[:, COLUMNS.index(column)]
    i = np.clip(np.searchsorted(T_grid_C, T_C, side="right") - 1, 0, len(T_grid_C) - 2)
    return (values[i + 1] - values[i]) / (T_grid_C[i + 1] - T_grid_C[i])


def feature_jacobian(inputs: pd.DataFrame, cfg: dict) -> np.ndarray:
    """d(``build_features``)/d(inputs), analytic (for the surrogate input gradients, SPEC §11.1).

    Args:
        inputs: one row per case with ``INPUT_COLUMNS`` [units as in ``solve_rack``].
        cfg: full config.

    Returns:
        Array (rows, ``FEATURE_COLUMNS``, ``INPUT_COLUMNS``) [feature unit per input unit]. The
        ``gpus_in_series`` column of the engineered features is zero: the input is discrete.
    """
    F = build_features(inputs, cfg)
    fluid = cfg["hydraulics"]["tcs_fluid"]
    T_C = (F["T_fws_set"] + cfg["cdu_approach_K"]).to_numpy()
    p = _props_at(fluid, T_C)
    dln_rho, dln_cp, dln_mu = (_slope(fluid, c, T_C) / p[c] for c in ("rho", "cp", "mu"))
    s, mcp, dT_cal, Re = (F[c].to_numpy() for c in ("s_tcs", "mcp_est_WK", "dT_cal_est_K",
                                                     "Re_est"))
    J = np.zeros((len(F), len(FEATURE_COLUMNS), len(INPUT_COLUMNS)))

    def put(feature, column, value):
        J[:, FEATURE_COLUMNS.index(feature), INPUT_COLUMNS.index(column)] = value

    for c in INPUT_COLUMNS:
        put(c, c, 1.0)
    put("mcp_est_WK", "s_tcs", mcp / s)
    put("mcp_est_WK", "T_fws_set", mcp * (dln_rho + dln_cp))
    put("dT_cal_est_K", "u", design_heat_W(cfg) / mcp)
    put("dT_cal_est_K", "s_tcs", -dT_cal / s)
    put("dT_cal_est_K", "T_fws_set", -dT_cal * (dln_rho + dln_cp))
    put("T_fws_minus_amb_K", "T_fws_set", 1.0)
    put("T_fws_minus_amb_K", "T_amb", -1.0)
    put("Re_est", "s_tcs", Re / s)
    put("Re_est", "T_fws_set", Re * (dln_rho - dln_mu))
    return J


def physics_0d(inputs: pd.DataFrame, cfg: dict, scfg: dict) -> pd.DataFrame:
    """The 0-D physics estimate, ``T_in + Q·R_design`` (SPEC §10 baseline 1; D31).

    No leakage coupling, no topology, no flow solve: the supply is T_fws_set + CDU approach,
    each GPU dissipates u·TDP, and the plate resistance is E9's R_total at the design flow per
    plate (``scfg["design_plate_flow_lpm"]``, PG25 at ``cdu.T_props_tcs_C``) with the row's
    R''_TIM. Powers scale with u (SPEC §5.3: CPUs constant power × u).

    Args:
        inputs: ``INPUT_COLUMNS`` [units as in ``solve_rack``].
        cfg: full config.
        scfg: ``config/surrogate.json``.

    Returns:
        DataFrame, same index: ``T_j_max`` [°C], ``T_tcs_sup`` [°C], ``T_tcs_ret`` [°C],
        ``P_IT_W`` [W].
    """
    X = inputs.loc[:, list(INPUT_COLUMNS)].astype(float)
    plate = cfg["plate"] | {"R_tim_Kcm2W": 0.0}
    R_no_tim_KW = plate_thermal(plate, props(cfg["hydraulics"]["tcs_fluid"],
                                             cfg["cdu"]["T_props_tcs_C"]),
                                lpm_to_m3s(scfg["design_plate_flow_lpm"]))["R_total_KW"]
    A_src_m2 = plate["A_src_W_m"] * plate["A_src_L_m"]
    R_design_KW = R_no_tim_KW + X["R_tim_Kcm2W"] * KCM2_TO_KM2 / A_src_m2
    T_sup_C = X["T_fws_set"] + cfg["cdu_approach_K"]
    Q_chips_W = X["u"] * cfg["n_trays"] * (cfg["gpus_per_tray"] * cfg["gpu_tdp_W"]
                                           + cfg["cpus_per_tray"] * cfg["cpu_power_W"])
    P_IT_W = Q_chips_W + cfg["q_other_liquid_W"]
    mcp_est_WK = build_features(X, cfg)["mcp_est_WK"]
    return pd.DataFrame({"T_j_max": T_sup_C + X["u"] * cfg["gpu_tdp_W"] * R_design_KW,
                         "T_tcs_sup": T_sup_C, "T_tcs_ret": T_sup_C + P_IT_W / mcp_est_WK,
                         "P_IT_W": P_IT_W})
