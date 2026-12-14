"""Global (Sobol) sensitivity of the rack to its uncertain parameters (SPEC §9; decisions.md D27).

Saltelli sampling over ``config/sensitivity.json`` (uniform, independent ranges), one
``solve_rack`` per sample (E1–E10 and SPEC §5–6) at each operating point, then first-order (S1)
and total-order (ST) indices of each output with SALib. The same sample is used at every point.
A sample without a solution (thermal runaway, property range, no convergence) makes the indices
undefined, so the study stops instead of dropping or imputing it.
"""

import copy
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat

import numpy as np
import pandas as pd
from SALib.analyze import sobol as sobol_analyze
from SALib.sample import sobol as sobol_sample

from dcct.physics.config import REPO_ROOT
from dcct.physics.solve_rack import solve_rack_batch

SENSITIVITY_CONFIG = REPO_ROOT / "config" / "sensitivity.json"
CHUNK_ROWS = 256  # rows per worker task
INDEX_KEYS = ("S1", "S1_conf", "ST", "ST_conf")


def problem(sens: dict) -> dict:
    """SALib problem definition of the study.

    Args:
        sens: ``config/sensitivity.json``; ``parameters`` entries carry ``name``, ``min``, ``max``
            (units as in the name).

    Returns:
        dict with ``num_vars`` [-], ``names`` and ``bounds`` (per parameter, its unit).
    """
    params = sens["parameters"]
    return {"num_vars": len(params), "names": [p["name"] for p in params],
            "bounds": [[p["min"], p["max"]] for p in params]}


def point_inputs(point: str, sens: dict, cfg: dict) -> dict:
    """``solve_rack`` inputs of one operating point.

    Args:
        point: key of ``sens["points"]`` [-].
        sens: ``config/sensitivity.json``: ``u`` [-], ``points`` (``T_fws_set``, ``T_amb`` [°C]).
        cfg: full config; ``golden_rack_inputs`` gives the other inputs (units as ``solve_rack``).

    Returns:
        dict of ``solve_rack`` inputs.
    """
    golden = {k: v for k, v in cfg["golden_rack_inputs"].items() if not k.startswith("_")}
    return golden | {"u": sens["u"]} | sens["points"][point]


def apply_parameters(values, inputs: dict, sens: dict, cfg: dict) -> tuple[dict, dict]:
    """Copies of ``inputs`` and ``cfg`` with one sample applied (neither argument is mutated).

    Args:
        values: one value per ``sens["parameters"]`` entry, in order (unit as in its name).
        inputs: ``solve_rack`` inputs [units as ``solve_rack``].
        sens: ``config/sensitivity.json``; each parameter sets either a ``solve_rack`` ``input``
            or a dotted config ``key``.
        cfg: full config.

    Returns:
        (inputs, cfg) for ``solve_rack``.

    Raises:
        KeyError: a parameter names a config key that does not exist.
    """
    inputs_i, cfg_i = dict(inputs), copy.deepcopy(cfg)
    for spec, value in zip(sens["parameters"], values, strict=True):
        if "input" in spec:
            inputs_i[spec["input"]] = float(value)
            continue
        *path, leaf = spec["key"].split(".")
        node = cfg_i
        for key in path:
            node = node[key]
        if leaf not in node:
            raise KeyError(f"sensitivity: config has no key {spec['key']!r}")
        node[leaf] = float(value)
    return inputs_i, cfg_i


def _solve_rows(X: np.ndarray, inputs: dict, sens: dict, cfg: dict) -> pd.DataFrame:
    """One ``solve_rack_batch`` per sample, because each sample has its own cfg."""
    rows = []
    for values in X:
        inputs_i, cfg_i = apply_parameters(values, inputs, sens, cfg)
        rows.append(solve_rack_batch(pd.DataFrame([inputs_i]), cfg_i))
    return pd.concat(rows, ignore_index=True)


def solve_samples(X: np.ndarray, inputs: dict, sens: dict, cfg: dict,
                  workers: int = 1) -> pd.DataFrame:
    """Solve the rack for every row of ``X``, in row order.

    Args:
        X: samples, shape (rows, parameters) [unit per column as in the parameter name].
        inputs: ``solve_rack`` inputs of the operating point [units as ``solve_rack``].
        sens: ``config/sensitivity.json``.
        cfg: full config; not mutated.
        workers: processes [-].

    Returns:
        ``solve_rack_batch`` columns (outputs in SI as suffixed, ``status``), one row per sample.
    """
    chunks = [X[i:i + CHUNK_ROWS] for i in range(0, len(X), CHUNK_ROWS)]
    jobs = (chunks, repeat(inputs), repeat(sens), repeat(cfg))
    if workers == 1:
        parts = list(map(_solve_rows, *jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            parts = list(pool.map(_solve_rows, *jobs))
    return pd.concat(parts, ignore_index=True)


def check_statuses(solved: pd.DataFrame, point: str) -> None:
    """Stop if any sample has no solution.

    Args:
        solved: ``solve_samples`` output [-].
        point: operating point name, for the message [-].

    Raises:
        RuntimeError: with the count per status and the first failing row.
    """
    failed = solved[solved["status"] != "ok"]
    if len(failed):
        raise RuntimeError(f"sensitivity: point {point}: {len(failed)} of {len(solved)} samples "
                           f"failed {failed['status'].value_counts().to_dict()}, first at row "
                           f"{failed.index[0]}; the indices are undefined, nothing is dropped")


def sobol_indices(prob: dict, Y, seed: int) -> pd.DataFrame:
    """First- and total-order Sobol indices of one output (Saltelli et al. 2010 estimators).

    Args:
        prob: SALib problem (``problem``).
        Y: output at the ``sobol.sample(..., calc_second_order=False)`` rows, in order [any unit].
        seed: bootstrap seed for the 95 % confidence half-widths [-].

    Returns:
        DataFrame: ``parameter``, ``S1``, ``S1_conf``, ``ST``, ``ST_conf`` [-].

    Raises:
        ValueError: non-finite or constant Y (indices undefined).
    """
    Y = np.asarray(Y, dtype=float)
    if not np.isfinite(Y).all() or np.ptp(Y) == 0:
        raise ValueError("sobol_indices: Y must be finite and not constant")
    si = sobol_analyze.analyze(prob, Y, calc_second_order=False, seed=seed)
    return pd.DataFrame({"parameter": prob["names"]} | {k: si[k] for k in INDEX_KEYS})


def run_study(sens: dict, cfg: dict, n_base: int | None = None,
              workers: int = 1) -> tuple[pd.DataFrame, dict]:
    """Sample, solve and analyse every point and output.

    Args:
        sens: ``config/sensitivity.json``.
        cfg: full config; not mutated.
        n_base: Saltelli base size N [-], a power of 2; default ``sens["n_base"]``.
        workers: processes [-].

    Returns:
        (indices, summary). ``indices``: ``point``, ``output``, ``parameter``, the
        ``sobol_indices`` columns and ``ST_half`` (ST from the first N/2 base points) [-].
        ``summary`` per point: ``rows`` [-], ``modes`` (count per cooling mode), ``kappa_max`` [-],
        ``c1_violated`` (samples violating C1, the T_j_max limit; SPEC §5.8) [-],
        ``T_j_max_C`` (min, max) [°C], ``sd`` per output over all samples (its unit).

    Raises:
        RuntimeError: a sample has no solution (``check_statuses``).
    """
    prob, seed = problem(sens), sens["seed"]
    X = sobol_sample.sample(prob, n_base or sens["n_base"], calc_second_order=False, seed=seed)
    tables, summary = [], {}
    for point in sens["points"]:
        solved = solve_samples(X, point_inputs(point, sens, cfg), sens, cfg, workers)
        check_statuses(solved, point)
        summary[point] = {"rows": len(solved), "modes": solved["mode"].value_counts().to_dict(),
                          "kappa_max": float(solved["kappa_max"].max()),
                          "c1_violated": int((solved["C1"] == 1).sum()),
                          "T_j_max_C": (float(solved["T_j_max"].min()),
                                        float(solved["T_j_max"].max())),
                          "sd": {o: float(solved[o].std()) for o in sens["outputs"]}}
        for output in sens["outputs"]:
            table = sobol_indices(prob, solved[output], seed)
            # Rows are grouped by base point, so the first half is the first N/2 base points.
            table["ST_half"] = sobol_indices(prob, solved[output].iloc[:len(X) // 2], seed)["ST"]
            table.insert(0, "output", output)
            table.insert(0, "point", point)
            tables.append(table)
    return pd.concat(tables, ignore_index=True), summary
