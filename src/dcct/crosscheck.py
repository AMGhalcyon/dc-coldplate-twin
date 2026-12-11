"""V6 MATLAB ↔ Python cross-check: the input sample and the comparison (SPEC §8 V6;
decisions.md D23).

Orchestration only, so it has no MATLAB twin. The MATLAB side is
``matlab/scripts/v6_matlab_batch.m``; ``scripts/v6_cross_check.py`` runs both.
"""

import math

import numpy as np
import pandas as pd
from scipy.stats import qmc

from dcct.physics.compare import relative_changes, scaled_errors
from dcct.physics.solve_rack import BATCH_COLUMNS, FLAGS, REQUIRED_INPUTS

V6_LOG2_N = 10        # 2^10 = 1024 Sobol points (SPEC §8 V6 "1000 random inputs"; D23)
V6_SEED = 20261210    # V5's seed, so the points are those of the 1024-point V5 sweep
V6_TOL = 1e-8         # SPEC §8 V6, on the scaled errors of D20 item 15

# Overrides of the golden rack case (D23): golden; either side of the partial/chiller switch
# (40.689 °C, D22) and of the free/partial switch (24.953 °C); a runaway row; a row that leaves
# the property table.
EDGE_CASES = (
    {},
    {"T_amb": 40.68},
    {"T_amb": 40.70},
    {"T_amb": 24.94},
    {"T_amb": 24.96},
    {"R_tim_Kcm2W": 1.0},
    {"T_fws_set": 40.0, "s_tcs": 0.3, "gpus_in_series": 2, "R_tim_Kcm2W": 0.1, "phi_UA": 0.7,
     "V_fws_frac": 0.4, "T_amb": 45.0},
)

# Iteration counts differ between brentq and fzero and are excluded (D14).
NUMERIC_COLUMNS = [c for c in BATCH_COLUMNS if c != "iterations"]
EXACT_COLUMNS = ["status", "mode", "converged", *FLAGS, "coil_freeze_risk", "feasible"]


def v6_inputs(cfg: dict, bounds: dict) -> pd.DataFrame:
    """The V6 sample: scrambled Sobol points over the SPEC §9 ranges, then ``EDGE_CASES``.

    Args:
        cfg: full config (``golden_rack_inputs`` is the base of the edge rows).
        bounds: ``config/sampling_bounds.json`` (units per entry).

    Returns:
        DataFrame: one row per case with the ``solve_rack`` inputs, all float64 [units as in
        ``solve_rack``].
    """
    continuous = REQUIRED_INPUTS[:-1]  # the last input is the categorical gpus_in_series
    x = qmc.Sobol(d=len(REQUIRED_INPUTS), scramble=True, seed=V6_SEED).random_base2(V6_LOG2_N)
    sample = pd.DataFrame({k: bounds[k]["min"] + x[:, i] * (bounds[k]["max"] - bounds[k]["min"])
                           for i, k in enumerate(continuous)})
    first, second = bounds["gpus_in_series"]["values"]
    sample["gpus_in_series"] = np.where(x[:, -1] < 0.5, first, second)
    edges = pd.DataFrame([cfg["golden_rack_inputs"] | case for case in EDGE_CASES])
    return pd.concat([sample, edges[list(REQUIRED_INPUTS)]], ignore_index=True).astype(float)


def compare_batches(py: pd.DataFrame, ml: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compare two ``solve_rack_batch`` outputs row by row, with MATLAB as the reference.

    Status, mode, flags and convergence must match exactly (NaN equals NaN). Numeric outputs
    pass when their scaled error (``dcct.physics.compare``) is <= ``V6_TOL``.

    Args:
        py: Python batch output [-].
        ml: MATLAB batch output for the same input rows [-].

    Returns:
        (per-output summary: ``output``, ``max_scaled_error`` [-], ``max_relative_change`` [-]
        (information only), ``worst_row``, ``n_fail``, ``passed``;
        one row per failing (row, output) with both values and both iteration counts).

    Raises:
        ValueError: the two batches were not solved from the same inputs.
    """
    inputs = list(REQUIRED_INPUTS)
    if not np.array_equal(py[inputs].to_numpy(float), ml[inputs].to_numpy(float)):
        raise ValueError("compare_batches: the batches were not solved from the same inputs")
    py, ml = py.reset_index(drop=True), ml.reset_index(drop=True)
    py_rows, ml_rows = py.to_dict("records"), ml.to_dict("records")
    scaled, relative = (pd.DataFrame([metric(a, b, NUMERIC_COLUMNS)
                                      for a, b in zip(py_rows, ml_rows, strict=True)])
                        for metric in (scaled_errors, relative_changes))
    mismatch = pd.DataFrame({k: ~((py[k] == ml[k]) | (py[k].isna() & ml[k].isna()))
                             for k in EXACT_COLUMNS})
    bad = pd.concat([mismatch, ~(scaled <= V6_TOL)], axis=1)
    summary = pd.DataFrame([
        {"output": k,
         "max_scaled_error": scaled[k].max() if k in scaled else math.nan,
         "max_relative_change": relative[k].max() if k in relative else math.nan,
         "worst_row": int(scaled[k].idxmax() if k in scaled else bad[k].idxmax()),
         "n_fail": int(bad[k].sum()),
         "passed": not bad[k].any()}
        for k in bad.columns])
    failures = pd.DataFrame([
        {"row": int(r), "output": k, "py": py_rows[r][k], "ml": ml_rows[r][k],
         "scaled_error": scaled[k][r] if k in scaled else math.nan,
         "iterations_py": py_rows[r]["iterations"], "iterations_ml": ml_rows[r]["iterations"]}
        for k in bad.columns for r in np.flatnonzero(bad[k])])
    return summary, failures
