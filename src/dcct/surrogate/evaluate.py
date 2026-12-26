"""Surrogate metrics (SPEC §10 acceptance table; decisions.md D31).

The C1 false-safe rate follows the owner's definition of 2026-12-20: the share of rows that the
optimizer's own rule calls safe, T̂_j + z·σ̂ <= T_j_lim, although C1 is violated. It is reported
for the whole test set and for the boundary band (true T_j_max within ±band of the limit), next
to the other two definitions (share of all rows, share of truly unsafe rows).

Until Day 18 the margin uses one σ̂ per model and split, so every false-safe figure is labelled
``SIGMA_LABEL`` (owner, 2026-12-20). The 14 ``out_of_property_range`` rows of dataset v1 have no
outputs; they are kept as infeasible ground truth (coolant above 80 °C implies T_tcs_ret > 65 °C,
so C4 is violated by construction), and ``failed_rows_c4`` counts the ones the C4 rule on the
predicted T_tcs_ret does not flag; each miss is a false-safe row.
"""

import numpy as np
import pandas as pd

P99_PERCENTILE = 99
SIGMA_LABEL = "constant σ̂ (validation RMSE)"
OUT_OF_RANGE_STATUS = "out_of_property_range"


def error_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Absolute-error summary of one quantity.

    Args:
        y_true: solver values [unit of the quantity].
        y_pred: predictions, same shape and unit.

    Returns:
        ``n`` [-], ``MAE``, ``P99`` (99th percentile of |error|) and ``max_abs`` [unit].
    """
    error = np.abs(np.asarray(y_pred, float) - np.asarray(y_true, float))
    return {"n": float(len(error)), "MAE": float(error.mean()),
            "P99": float(np.percentile(error, P99_PERCENTILE)), "max_abs": float(error.max())}


def _rate(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else float("nan")


def _counts(unsafe: np.ndarray, pred_safe: np.ndarray, prefix: str) -> dict[str, float]:
    false_safe = unsafe & pred_safe
    n, n_unsafe, n_safe, n_false = (int(len(unsafe)), int(unsafe.sum()), int(pred_safe.sum()),
                                    int(false_safe.sum()))
    return {f"{prefix}n_rows": n, f"{prefix}n_unsafe": n_unsafe, f"{prefix}n_pred_safe": n_safe,
            f"{prefix}n_false_safe": n_false,
            f"{prefix}rate_of_pred_safe": _rate(n_false, n_safe),
            f"{prefix}rate_of_all": _rate(n_false, n),
            f"{prefix}rate_of_unsafe": _rate(n_false, n_unsafe)}


def false_safe(c1_true: np.ndarray, T_j_true: np.ndarray, T_j_pred: np.ndarray, *,
               sigma_K: float, z: float, T_j_lim_C: float, band_K: float) -> dict[str, float]:
    """C1 false-safe counts and rates under the optimizer's decision rule (SPEC §11.1).

    A row is predicted safe if T̂_j + z·σ̂ <= T_j_lim; it is a false-safe row if C1 is violated
    (``c1_true`` = 1). Rows without a known C1 or T_j_max (failed solves) are left out and
    counted in ``n_excluded``.

    Args:
        c1_true: solver C1 flag, 1 violated / 0 / NaN unknown [-].
        T_j_true: solver T_j_max [°C], NaN on failed rows.
        T_j_pred: predicted T_j_max [°C].
        sigma_K: one-sigma uncertainty of the prediction [K].
        z: one-sided margin multiplier (SPEC §11.1: 1.645) [-].
        T_j_lim_C: junction limit [°C].
        band_K: half-width of the boundary band around the limit [K].

    Returns:
        dict of counts (``n_rows``, ``n_excluded``, ``n_unsafe``, ``n_pred_safe``,
        ``n_false_safe``) and rates ``rate_of_pred_safe`` (the acceptance metric), ``rate_of_all``,
        ``rate_of_unsafe``; the same counts and rates for the band under a ``band_`` prefix. A
        rate is NaN when its denominator is zero.
    """
    c1, t, p = (np.asarray(a, float) for a in (c1_true, T_j_true, T_j_pred))
    used = ~np.isnan(c1) & ~np.isnan(t)
    unsafe = c1[used] == 1
    pred_safe = p[used] + z * sigma_K <= T_j_lim_C
    in_band = np.abs(t[used] - T_j_lim_C) <= band_K
    return ({"n_excluded": int((~used).sum())} | _counts(unsafe, pred_safe, "")
            | _counts(unsafe[in_band], pred_safe[in_band], "band_"))


def failed_rows_c4(status: np.ndarray, T_tcs_ret_pred: np.ndarray,
                   T_tcs_ret_max_C: float) -> dict[str, float]:
    """How many ``out_of_property_range`` rows the C4 rule on the predicted T_tcs_ret flags.

    Those rows are infeasible by construction (coolant above the property table's 80 °C implies
    T_tcs_ret > 65 °C: C4). A row the rule does not flag (T̂_tcs_ret <= limit) is a false-safe row.

    Args:
        status: solver status per row.
        T_tcs_ret_pred: predicted T_tcs_ret [°C] for the same rows.
        T_tcs_ret_max_C: C4 limit (``constraints.T_tcs_ret_max_C``) [°C].

    Returns:
        ``n_rows`` (failed rows), ``n_flagged``, ``n_false_safe`` [-] and ``rate_of_rows``
        (NaN without failed rows).
    """
    failed = np.asarray(status) == OUT_OF_RANGE_STATUS
    flagged = np.asarray(T_tcs_ret_pred, float)[failed] > T_tcs_ret_max_C
    n, n_flagged = int(failed.sum()), int(flagged.sum())
    return {"n_rows": n, "n_flagged": n_flagged, "n_false_safe": n - n_flagged,
            "rate_of_rows": _rate(n - n_flagged, n)}


def mode_accuracy(mode_true: np.ndarray, mode_pred: np.ndarray,
                  p_on: np.ndarray) -> dict[str, float]:
    """Three-class and chiller on/off accuracy of the mode classifier (D32).

    Args:
        mode_true: solver modes (``free``, ``partial``, ``chiller``).
        mode_pred: most likely predicted mode.
        p_on: predicted probability that the chiller runs, 1 − P(free) [-]; on above 0.5.

    Returns:
        ``n``, ``accuracy_3class`` and ``accuracy_on_off`` [-].
    """
    mode_true = np.asarray(mode_true)
    on_right = (np.asarray(p_on, float) > 0.5) == (mode_true != "free")
    return {"n": float(len(mode_true)),
            "accuracy_3class": float((np.asarray(mode_pred) == mode_true).mean()),
            "accuracy_on_off": float(on_right.mean())}


def evaluate_predictions(truth: pd.DataFrame, pred: pd.DataFrame, sigma_K: float, cfg: dict,
                         scfg: dict) -> pd.DataFrame:
    """Error metrics of every predicted quantity plus the C1 false-safe counts of one test set.

    Args:
        truth: stored-dataset rows (``status``, ``C1``, ``T_j_max`` and the quantities) [-].
        pred: predictions for the same rows (same index); quantities not in ``truth`` are skipped.
        sigma_K: T_j_max uncertainty used in the C1 rule [K].
        cfg: full config (``T_j_lim_C``).
        scfg: ``config/surrogate.json`` (``z``, ``boundary_band_K``, ``chiller_small_W``).

    Returns:
        DataFrame ``quantity``, ``metric``, ``value``. Quantities are the predicted columns, on
        solved rows only, plus ``C1`` (σ̂ is ``SIGMA_LABEL``) and ``C4_failed_rows``
        (``failed_rows_c4``). ``P_total_W`` adds ``MAPE``; ``W_chiller_W`` adds
        ``MAPE_positive`` (rows with chiller power > 0, SPEC §10), ``WAPE`` (sum |error| over
        sum of the solver values: the positive values start at 0.57 W, so MAPE alone is noisy)
        and ``MAPE_above_<chiller_small_W>_W`` (D32).
    """
    ok = (truth["status"] == "ok").to_numpy()
    rows = []
    for q in (c for c in pred.columns if c in truth.columns):
        y, y_hat = truth[q].to_numpy(float)[ok], pred[q].to_numpy(float)[ok]
        metrics = error_metrics(y, y_hat)
        rel = np.abs(y_hat - y) / np.where(y == 0, np.nan, y)
        if q == "P_total_W":
            metrics["MAPE"] = float(rel[y != 0].mean())  # a NaN prediction must not drop out
        if q == "W_chiller_W":
            positive = y > 0
            metrics["MAPE_positive"] = float(rel[positive].mean()) if positive.any() else np.nan
            metrics["WAPE"] = float(np.abs(y_hat - y).sum() / np.abs(y).sum())
            large = y > scfg["chiller_small_W"]
            metrics[f"MAPE_above_{scfg['chiller_small_W']:g}_W"] = (
                float(rel[large].mean()) if large.any() else np.nan)
        rows += [(q, m, v) for m, v in metrics.items()]
    if "T_j_max" in pred.columns:
        counts = false_safe(truth["C1"], truth["T_j_max"], pred["T_j_max"], sigma_K=sigma_K,
                            z=scfg["z"], T_j_lim_C=cfg["T_j_lim_C"], band_K=scfg["boundary_band_K"])
        rows += [("C1", m, v) for m, v in counts.items()]
    if "T_tcs_ret" in pred.columns:
        c4 = failed_rows_c4(truth["status"], pred["T_tcs_ret"],
                            cfg["constraints"]["T_tcs_ret_max_C"])
        rows += [("C4_failed_rows", m, v) for m, v in c4.items()]
    return pd.DataFrame(rows, columns=["quantity", "metric", "value"])
