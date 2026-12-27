"""Validation-row report of the final surrogate: metrics, physics checks, SHAP, timing (D38).

    python scripts/run_surrogate_checks.py           # needs the torch extra and shap (ml extra)
    python scripts/run_surrogate_checks.py --bands   # the validation bands of the other splits

The system (``dcct.surrogate.checks``) is fitted on the random split's train rows. No dataset test
row is read and no model file is saved. Writes, for dataset v{N}:

- reports/surrogate_checks_final_validation_v{N}.csv and
  figures/surrogate_physics_checks_final.png: validation-row metrics of every output, the worst
  rows, the SPEC §10 acceptance verdicts, the σ margin, monotonicity sweeps, the coolant energy
  balance, negative powers and the T_j_max residual by input;
- reports/surrogate_slopes_final_v{N}.csv: dP_total/d(T_fws_set, s_tcs, V_fws_frac) of the
  surrogate against central differences of the Python solver;
- reports/surrogate_shap_final_v{N}.csv and figures/surrogate_shap_final.png: Shapley values of
  T_j_max and P_total for two background samples, and a brute-force check against the solver;
- reports/surrogate_timing_final_v{N}.csv: surrogate time per row, one row per call and batched,
  and solver time on one process and on several. Timings differ between runs;
- with ``--bands``, reports/surrogate_bands_final_v{N}.csv: the same recipe fitted on the train
  rows of each stress split and scored on its validation band (information only).

All CSVs but the timing one are reproduced byte for byte by a repeat run.

The D35 files and the D37 ``_no_amb`` files describe earlier candidates; they are kept and never
written again. Commit a10da15 reproduces the D37 files.
"""

import argparse
import math
import os
import platform
import sys
import time
from functools import partial
from importlib.metadata import version as package_version

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from joblib import Parallel, delayed  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from dcct.data.generate import generate  # noqa: E402
from dcct.data.io import load_dataset  # noqa: E402
from dcct.data.sampling import uniform_inputs  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.solve_rack import FAILED_STATUS, REQUIRED_INPUTS, solve_rack  # noqa: E402
from dcct.surrogate.checks import (  # noqa: E402
    OUTPUTS,
    energy_residual,
    fit_candidate,
    predict_candidate,
    shap_values,
    shapley_brute_force,
    t_j_and_p_total,
    t_j_max_C,
)
from dcct.surrogate.evaluate import (  # noqa: E402
    OUT_OF_RANGE_STATUS,
    error_metrics,
    evaluate_predictions,
    mode_accuracy,
)
from dcct.surrogate.features import INPUT_COLUMNS, build_features  # noqa: E402
from dcct.surrogate.gbm import monotonicity_sweeps  # noqa: E402
from dcct.surrogate.hybrid import comparison_splits  # noqa: E402
from dcct.surrogate.models import PARTS_OF_P_TOTAL, fws_side_W, tcs_heat_W  # noqa: E402
from dcct.surrogate.train import _rmse, _solved, load_surrogate_config  # noqa: E402
from dcct.surrogate.uncertainty import ensemble_predict  # noqa: E402
from run_surrogate import BLUE, GRID, INK  # noqa: E402

CHECK_COLUMNS = ["model", "quantity", "metric", "value", "note"]
SHAP_COLUMNS = ["run", "model", "quantity", "input", "metric", "value", "note"]
TIMING_COLUMNS = ["system", "part", "rows_per_call", "processes", "metric", "value", "note"]
BACKGROUNDS = ("background_a", "background_b")
UNITS = {"T_j_max": "K", "P_total_W": "W"}
ONE_HUE = LinearSegmentedColormap.from_list("one_blue", ["#a9c8ee", BLUE, "#0b2545"])
PACKAGES = ("numpy", "scipy", "scikit-learn", "torch")
FINAL_CONFIG = REPO_ROOT / "config" / "surrogate_final.json"
NOT_A_QUANTITY = ["mode", "C4_infeasible"]  # prediction columns that are not scored as numbers
SLOPE_COLUMNS = ["input", "subset", "metric", "value"]
STRESS_SPLITS = ("extrap_T_amb", "extrap_u", "topology")


def long_rows(model: str, quantity: str, values: dict, note: str = "") -> pd.DataFrame:
    """One block of the long checks table."""
    return pd.DataFrame({"model": model, "quantity": quantity, "metric": list(values),
                         "value": [float(v) for v in values.values()], "note": note})


def signed_metrics(x: np.ndarray) -> dict[str, float]:
    """Mean and absolute-value summary of a residual."""
    return {"mean": x.mean()} | error_metrics(np.zeros(len(x)), x)


def residual_bins(values: np.ndarray, residual_K: np.ndarray, limits: dict,
                  n_bins: int) -> list[dict]:
    """T_j_max residual by one input: per distinct value if there are at most ``n_bins``,
    else per equal-width bin of the sampling range."""
    distinct = np.unique(values)
    if len(distinct) <= n_bins:
        index = np.searchsorted(distinct, values)
    else:
        edges = np.linspace(limits["min"], limits["max"], n_bins + 1)
        index = np.clip(np.digitize(values, edges) - 1, 0, n_bins - 1)
    return [{"n_rows": (index == i).sum(), "mean_input": values[index == i].mean(),
             "mean_residual_K": residual_K[index == i].mean(),
             "MAE_K": np.abs(residual_K[index == i]).mean(),
             "max_abs_K": np.abs(residual_K[index == i]).max()} for i in np.unique(index)]


def margin_values(t_C: np.ndarray, p_C: np.ndarray, sigma_K: float, cfg: dict,
                  scfg: dict) -> dict[str, float]:
    """Coverage of the constant margin ±z·σ on all, hot and near-limit rows (D38).

    Args:
        t_C: solver T_j_max [°C].
        p_C: predicted T_j_max [°C].
        sigma_K: one-sigma margin [K].
        cfg: full config (``T_j_lim_C``).
        scfg: ``config/surrogate.json`` (``z``, ``boundary_band_K``, ``uq.hot_above_C``).

    Returns:
        ``sigma_K`` [K], then per subset the row count, the two-sided share |t − p| <= z·σ and
        the upper share t − p <= z·σ [-].
    """
    half_K = scfg["z"] * sigma_K
    subsets = {"all": np.ones(len(t_C), bool), "hot": t_C > scfg["uq"]["hot_above_C"],
               "band": np.abs(t_C - cfg["T_j_lim_C"]) <= scfg["boundary_band_K"]}
    values = {"sigma_K": sigma_K}
    for name, keep in subsets.items():
        values |= {f"n_{name}": keep.sum(),
                   f"two_sided_{name}": (np.abs(t_C - p_C)[keep] <= half_K).mean(),
                   f"upper_{name}": ((t_C - p_C)[keep] <= half_K).mean()}
    return values


def acceptance_rows(values: dict[str, float], targets: dict) -> pd.DataFrame:
    """One row per SPEC §10 target with its verdict in ``note`` (D38).

    Args:
        values: {target name: value} [unit in the name].
        targets: ``config/surrogate_final.json`` ``targets``: {name: {"min", "max"}}.
    """
    rows = long_rows("final", "acceptance", values)
    notes = []
    for name, value in values.items():
        low, high = targets[name].get("min", -math.inf), targets[name].get("max", math.inf)
        verdict = "pass" if low <= value <= high else "fail"
        notes.append(f"{verdict} (target {low:g} to {high:g})")
    return rows.assign(note=notes)


def mode_scores(mode_true: np.ndarray, mode_pred: np.ndarray) -> dict[str, float]:
    """``mode_accuracy`` of the closed-form mode; a row without a prediction counts as wrong,
    both on/off and three-class."""
    on = np.where(mode_pred == OUT_OF_RANGE_STATUS, mode_true == "free", mode_pred != "free")
    return mode_accuracy(mode_true, mode_pred, on.astype(float))


def unpredicted_rows(pred: pd.DataFrame, pred_all: pd.DataFrame) -> pd.DataFrame:
    """Solved rows left without fan, chiller and total power, and rows marked C4 infeasible."""
    return long_rows("final", "out_of_property_range", {
        "n_solved_rows": (pred["mode"] == OUT_OF_RANGE_STATUS).sum(),
        "n_C4_infeasible": pred_all["C4_infeasible"].sum()})


def score(scored: pd.DataFrame, pred_all: pd.DataFrame, sigma_K: float, cfg: dict, scfg: dict):
    """Metrics of the predictions of one set of rows (failed solves too: C4 is checked on them).

    Args:
        scored: stored-dataset rows [-].
        pred_all: ``predict_candidate`` of every one of those rows.
        sigma_K: margin used in the C1 rule [K].
        cfg: full config.
        scfg: ``config/surrogate.json``.

    Returns:
        (solver rows that solved, their predictions, ``evaluate_predictions`` of every row).
    """
    truth = scored[scored.status == "ok"]
    report = evaluate_predictions(scored, pred_all.drop(columns=NOT_A_QUANTITY), sigma_K, cfg,
                                  scfg)
    return truth, pred_all.loc[truth.index], report


def split_rows(truth: pd.DataFrame, pred: pd.DataFrame, pred_all: pd.DataFrame, sigma_K: float,
               own_sigma_K: float, cfg: dict, scfg: dict) -> list[pd.DataFrame]:
    """What a split reports beside ``evaluate_predictions`` (D38).

    Margin coverage, the split's own validation RMSE ``own_sigma_K`` [K] beside the constant
    ``sigma_K`` [K], mode accuracy, the smallest fan power [W] and the rows left unpredicted.
    """
    t, p = truth["T_j_max"].to_numpy(float), pred["T_j_max"].to_numpy()
    return [long_rows("final", "margin", margin_values(t, p, sigma_K, cfg, scfg)),
            long_rows("final", "T_j_max", {"own_sigma_K": own_sigma_K}),
            long_rows("final", "mode", mode_scores(truth["mode"].to_numpy(),
                                                   pred["mode"].to_numpy())),
            long_rows("final", "W_fan_W", {"min_W": pred["W_fan_W"].min(skipna=False)}),
            unpredicted_rows(pred, pred_all)]


def acceptance_values(table: pd.DataFrame, pred: pd.DataFrame) -> dict[str, float]:
    """The value of every SPEC §10 target, from long rows with report, margin and mode (D38).

    Args:
        table: ``long_rows`` of ``evaluate_predictions``, ``margin`` and ``mode`` of one split.
        pred: predictions of the solved rows, for the smallest fan power [W].
    """
    value = table.set_index(["quantity", "metric"]).value
    return {"T_j_MAE_K": value["T_j_max", "MAE"], "T_j_P99_K": value["T_j_max", "P99"],
            "P_total_MAPE": value["P_total_W", "MAPE"],
            "chiller_MAPE": value["W_chiller_W", "MAPE_positive"],
            "on_off_accuracy": value["mode", "accuracy_on_off"],
            "false_safe_rate": value["C1", "rate_of_pred_safe"],
            "coverage_two_sided": value["margin", "two_sided_all"],
            "fan_min_W": pred["W_fan_W"].min(skipna=False)}


def worst_rows(truth: pd.DataFrame, pred: pd.DataFrame) -> list[pd.DataFrame]:
    """The row with the largest error of every output."""
    frames = []
    for q in (c for c in pred.columns if c in truth.columns and c not in NOT_A_QUANTITY):
        error = np.abs(pred[q].to_numpy(float) - truth[q].to_numpy(float))
        i = int(np.argmax(error))
        frames.append(long_rows("final", f"worst_{q}", {
            "row": truth.index[i], "true": truth[q].iloc[i], "predicted": pred[q].iloc[i],
            "abs_error": error[i]}))
    return frames


def checks_stage(model, df, split, cfg, scfg, final, bounds, path, figure) -> None:
    """Validation-row metrics, acceptance and physics checks; write the CSV and figure."""
    sigma_final_K = final["k"] * final["sigma_K"]
    scored = df.iloc[split["val"]]
    pred_all = predict_candidate(model, scored)
    truth, pred, report = score(scored, pred_all, sigma_final_K, cfg, scfg)
    t = truth["T_j_max"].to_numpy(float)
    residual_K = pred["T_j_max"].to_numpy() - t
    note = f"constant sigma {sigma_final_K:g} K (D38)"
    frames = [report.assign(model="final", note=np.where(report.quantity == "C1", note, ""))]
    frames.append(long_rows("final", "T_j_max", {"sigma_K": _rmse(pd.Series(residual_K))}))
    margin = margin_values(t, pred["T_j_max"].to_numpy(), sigma_final_K, cfg, scfg)
    frames.append(long_rows("final", "margin", margin, note))
    accuracy = mode_scores(truth["mode"].to_numpy(), pred["mode"].to_numpy())
    frames.append(long_rows("final", "mode", accuracy))
    frames.append(unpredicted_rows(pred, pred_all))
    frames += worst_rows(truth, pred)

    frames.append(acceptance_rows(acceptance_values(pd.concat(frames), pred), final["targets"]))

    sweeps = monotonicity_sweeps(lambda x: ensemble_predict(model.members, x)[0], bounds,
                                 seed=scfg["seed"], **scfg["sweeps"])
    frames += [long_rows("final", f"sweep_{name}", row.to_dict())
               for name, row in sweeps.set_index("input").iterrows()]

    residuals = {}
    for name, outputs in (("final", pred), ("solver", truth)):
        residuals[name] = energy_residual(outputs, cfg)
        frames.append(long_rows(name, "coolant_rise_residual_K",
                                signed_metrics(residuals[name].residual_K.to_numpy())))
        frames.append(long_rows(name, "energy_residual_share",
                                signed_metrics(residuals[name].residual_share.to_numpy())))
    for part in PARTS_OF_P_TOTAL:
        frames.append(long_rows("final", part, {
            "share_negative": (pred[part] < 0).mean(), "min_W": pred[part].min(),
            "solver_min_W": truth[part].min()}))
    for column in INPUT_COLUMNS:
        bins = residual_bins(truth[column].to_numpy(float), residual_K, bounds[column],
                             scfg["checks"]["n_bins"])
        frames += [long_rows("final", f"T_j_residual_vs_{column}_bin_{i:02d}", values)
                   for i, values in enumerate(bins)]

    table = pd.concat(frames, ignore_index=True)[CHECK_COLUMNS]
    table.to_csv(path, index=False)
    plot_checks(truth, residual_K, residuals["final"].residual_K.to_numpy(), figure)
    shown = table[~table.quantity.str.startswith("T_j_residual")]
    print(shown.to_string(index=False, float_format=lambda v: f"{v:.5g}"))


def slope_rows(column: str, mine: np.ndarray, truth: np.ndarray,
               switch: np.ndarray) -> list[tuple]:
    """Error of the surrogate's slope against the solver's, all rows and by mode switch.

    Args:
        column: the input varied [-].
        mine: surrogate dP_total/d(column) per row [W per unit of the input].
        truth: solver dP_total/d(column), same rows [W per unit of the input].
        switch: True where the two solver ends are in different cooling modes [-].

    Returns:
        Rows of ``SLOPE_COLUMNS``; errors in W per unit of the input, shares [-].
    """
    rows = []
    for subset, keep in (("all", np.ones(len(truth), bool)), ("same_mode", ~switch),
                         ("mode_switch", switch)):
        rows.append((column, subset, "n", float(keep.sum())))
        if not keep.any():
            continue
        m, t = mine[keep], truth[keep]
        error, moving = np.abs(m - t), t != 0
        stats = {"MAE": error.mean(), "P99": np.percentile(error, 99), "max_abs": error.max(),
                 "mean_abs_solver_slope": np.abs(t).mean()}
        if moving.any():
            stats |= {"median_relative_error": np.median(error[moving] / np.abs(t[moving])),
                      "sign_match": (np.sign(m[moving]) == np.sign(t[moving])).mean()}
        rows += [(column, subset, name, float(v)) for name, v in stats.items()]
    return rows


def slope_stage(model, df, split, cfg, scfg, final, bounds, path) -> None:
    """dP_total/d(input) [W per input unit], central differences, surrogate against solver (D38).

    Rows are validation rows at least one step inside the box. A row whose two solver ends are in
    different cooling modes is also reported apart: P_total has a kink there.
    """
    steps, checks = final["slopes"]["steps"], scfg["checks"]
    X = df.iloc[_solved(df, split["val"])][list(INPUT_COLUMNS)].astype(float)
    inside = np.ones(len(X), bool)
    for column, h in steps.items():
        inside &= X[column].between(bounds[column]["min"] + h, bounds[column]["max"] - h)
    rng = np.random.default_rng([final["slopes"]["seed"], 0])
    X = X[inside].iloc[rng.permutation(inside.sum())[:final["slopes"]["n_rows"]]]
    rows = []
    for column, h in steps.items():
        ends = pd.concat([X.assign(**{column: X[column] + sign * h}) for sign in (1, -1)],
                         ignore_index=True)
        full = ends.assign(RH_room=checks["solver_RH_room"])[list(REQUIRED_INPUTS)]
        workers = checks["workers"]
        solved = generate(full, "python", workers, chunk_rows=math.ceil(len(full) / workers))[0]
        mine = predict_candidate(model, ends)["P_total_W"].to_numpy()
        n = len(X)
        slope = {name: (v[:n] - v[n:]) / (2 * h)
                 for name, v in (("mine", mine), ("truth", solved["P_total_W"].to_numpy(float)))}
        mode = solved["mode"].to_numpy()
        ok = np.isfinite(slope["mine"]) & np.isfinite(slope["truth"])
        rows.append((column, "all", "n_failed", float((~ok).sum())))
        rows += slope_rows(column, slope["mine"][ok], slope["truth"][ok],
                           (mode[:n] != mode[n:])[ok])
    table = pd.DataFrame(rows, columns=SLOPE_COLUMNS)
    table.to_csv(path, index=False)
    print(table.to_string(index=False, float_format=lambda v: f"{v:.5g}"))


def bands_stage(df, cfg, scfg, final, path) -> None:
    """The recipe fitted on each stress split's train rows, scored on its validation band.

    Information only: no random-split test row is in any band (``comparison_splits``).
    """
    sigma_K = final["k"] * final["sigma_K"]
    features, splits = build_features(df, cfg), comparison_splits(df, scfg)
    frames = []
    for name in STRESS_SPLITS:
        model = fit_candidate(features, df, splits[name], cfg, scfg, n_jobs=-1)
        scored = df.iloc[splits[name]["val"]]
        pred_all = predict_candidate(model, scored)
        truth, pred, report = score(scored, pred_all, sigma_K, cfg, scfg)
        own_sigma_K = _rmse(pred["T_j_max"] - truth["T_j_max"])
        extra = split_rows(truth, pred, pred_all, sigma_K, own_sigma_K, cfg, scfg)
        frames.append(pd.concat([report, *extra]).assign(split=name))
        print(f"{name}: done", flush=True)
    table = pd.concat(frames, ignore_index=True)[["split", "quantity", "metric", "value"]]
    table.to_csv(path, index=False)
    print(table.to_string(index=False, float_format=lambda v: f"{v:.5g}"))


def plot_checks(truth, residual_K, coolant_K, path) -> None:
    """Coolant energy-balance residual histogram and the T_j_max residual against each input."""
    fig, axes = plt.subplots(3, 3, figsize=(13, 10), layout="constrained")
    ax = axes.flat[0]
    ax.hist(coolant_K, bins=60, color=BLUE)
    ax.set(yscale="log", title="(a) coolant energy-balance residual",
           xlabel="T_tcs_ret − implied by P_IT, flow, T_tcs_sup [K]", ylabel="rows")
    for ax, column, letter in zip(axes.flat[1:], INPUT_COLUMNS, "bcdefghi", strict=True):
        ax.scatter(truth[column], residual_K, s=4, alpha=0.3, color=BLUE, linewidths=0)
        ax.axhline(0.0, color=INK, lw=0.8)
        ax.set(title=f"({letter}) T_j_max residual against {column}", xlabel=column,
               ylabel="predicted − solver [K]")
    for ax in axes.flat:
        ax.grid(color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Final surrogate against the solver, validation rows, dataset v1",
                 x=0.01, ha="left", fontsize=12, color=INK)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def solver_outputs(table: pd.DataFrame, RH_room: float, workers: int) -> np.ndarray:
    """``OUTPUTS`` of the Python solver for rows of ``INPUT_COLUMNS``; NaN on failed rows.

    Neither output depends on RH_room (D28), so one fixed value is used.
    """
    full = table.assign(RH_room=RH_room)[list(REQUIRED_INPUTS)]
    out = generate(full, "python", workers, chunk_rows=math.ceil(len(full) / workers))[0]
    return out[list(OUTPUTS)].to_numpy(float)


def rank_rows(run: str, values: np.ndarray, base: np.ndarray) -> list[tuple]:
    """Mean |SHAP|, its share of the total, the rank (1 = largest) and the base value."""
    mean_abs = np.abs(values).mean(axis=0)
    rows = []
    for k, output in enumerate(OUTPUTS):
        order = np.argsort(-mean_abs[:, k], kind="stable")
        rank = np.argsort(order) + 1
        for i, column in enumerate(INPUT_COLUMNS):
            stats = {"mean_abs_shap": mean_abs[i, k],
                     "share_of_total": mean_abs[i, k] / mean_abs[:, k].sum(), "rank": rank[i]}
            rows += [(run, "surrogate", output, column, m, float(v), "")
                     for m, v in stats.items()]
        rows.append((run, "surrogate", output, "all", "base_value", float(base[k]), ""))
    return rows


def solver_check(predict, X, explained, background, cfg_checks: dict) -> list[tuple]:
    """Brute-force Shapley values of the solver and of the surrogate on the same few rows.

    A row whose coalitions include a failed solve is replaced by the next one and counted.
    """
    solver = partial(solver_outputs, RH_room=cfg_checks["solver_RH_room"],
                     workers=cfg_checks["workers"])
    used, truth, replaced = [], [], 0
    for row in explained:
        values = shapley_brute_force(solver, X.iloc[[row]], background)[0]
        if not np.isfinite(values).all():
            replaced += 1
            continue
        used.append(row)
        truth.append(values[0])
        if len(used) == cfg_checks["solver_rows"]:
            break
    else:
        raise RuntimeError(f"solver_check: only {len(used)} of {cfg_checks['solver_rows']} rows "
                           "solved in every coalition")
    truth = np.stack(truth)
    mine = shapley_brute_force(predict, X.iloc[used], background)[0]
    counts = {"n_rows": len(used), "n_replaced": replaced, "n_background": len(background)}
    rows = [("solver_check", "both", "all", "all", m, float(v), "") for m, v in counts.items()]
    for k, output in enumerate(OUTPUTS):
        diff = np.abs(mine[:, :, k] - truth[:, :, k])
        rows.append(("solver_check", "both", output, "all", "max_abs_diff", float(diff.max()),
                     UNITS[output]))
        for i, column in enumerate(INPUT_COLUMNS):
            stats = {"solver_mean_abs_shap": np.abs(truth[:, i, k]).mean(),
                     "surrogate_mean_abs_shap": np.abs(mine[:, i, k]).mean(),
                     "max_abs_diff": diff[:, i].max()}
            rows += [("solver_check", "both", output, column, m, float(v), UNITS[output])
                     for m, v in stats.items()]
    return rows


def shap_stage(model, df, split, cfg, scfg, path, figure) -> None:
    """Shapley values for two background samples and the solver check; write the CSV and figure.

    Background rows come from train, explained and checked rows from validation.
    """
    checks = scfg["checks"]
    rng = np.random.default_rng([checks["seed"], 0])
    n = checks["n_background"]
    train = rng.permutation(_solved(df, split["train"]))
    explained = rng.permutation(_solved(df, split["val"]))[:checks["n_explained"]]
    X = df[list(INPUT_COLUMNS)].astype(float)
    predict = partial(t_j_and_p_total, model)
    chunks = np.array_split(explained, min(checks["workers"], len(explained)))

    results, rows = {}, []
    for run, background in zip(BACKGROUNDS, (train[:n], train[n:2 * n]), strict=True):
        parts = Parallel(n_jobs=checks["workers"])(
            delayed(shap_values)(predict, X.iloc[chunk], X.iloc[background]) for chunk in chunks)
        results[run] = np.concatenate([values for values, _ in parts]), parts[0][1]
        rows += rank_rows(run, *results[run])
    mean_abs = [np.abs(results[run][0]).mean(axis=0) for run in BACKGROUNDS]
    for k, output in enumerate(OUTPUTS):
        orders = [np.argsort(-m[:, k], kind="stable") for m in mean_abs]
        rows.append(("ranking", "surrogate", output, "all", "order_differs",
                     float(not np.array_equal(*orders)), ""))
    rows += solver_check(predict, X, explained, X.iloc[train[:checks["solver_background"]]],
                         checks)
    rows.append(("meta", "surrogate", "all", "all", "n_explained", float(len(explained)),
                 f"shap {package_version('shap')}"))

    table = pd.DataFrame(rows, columns=SHAP_COLUMNS)
    table.to_csv(path, index=False)
    plot_shap(results[BACKGROUNDS[0]][0], X.iloc[explained], figure)
    shown = table[table.metric.isin(["mean_abs_shap", "rank", "order_differs", "max_abs_diff",
                                     "solver_mean_abs_shap", "n_replaced"])]
    print(shown.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))


def plot_shap(values: np.ndarray, X: pd.DataFrame, path) -> None:
    """shap's beeswarm of T_j_max and P_total, one panel each, coloured by the input's value."""
    import shap

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
    for k, (ax, output) in enumerate(zip(axes, OUTPUTS, strict=True)):
        explanation = shap.Explanation(values[:, :, k], data=X.to_numpy(),
                                       feature_names=list(X.columns))
        np.random.seed(0)  # the beeswarm jitter
        shap.plots.beeswarm(explanation, ax=ax, show=False, plot_size=None, color=ONE_HUE,
                            color_bar=k == 1, max_display=len(X.columns),
                            color_bar_label="input value")
        ax.set_title(f"({'ab'[k]}) {output}", loc="left", color=INK)
        ax.set_xlabel(f"SHAP value for {output} [{UNITS[output]}]")
    fig.suptitle("Which inputs move the final surrogate, over the sampling box "
                 "(validation rows, train background)", x=0.01, ha="left", fontsize=12, color=INK)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def timing_stage(model, df, split, cfg, scfg, bounds, path) -> None:
    """Surrogate and solver time per row on new uniform points; write the CSV.

    Surrogate parts other than ``features`` each include building the features they need.
    """
    import torch

    checks = scfg["checks"]
    table = uniform_inputs(bounds, checks["n_parallel_rows"], checks["seed"])
    X = table[list(INPUT_COLUMNS)]
    calls = checks["spec_model_calls"]
    rows = []

    def add(system, part, per_call, processes, values, note=""):
        rows.extend((system, part, per_call, processes, m, float(v), note)
                    for m, v in values.items())

    loads = model.loads.predict(X.iloc[:max(checks["batch_sizes"])])

    def fws_side(batch):
        at = loads.iloc[:len(batch)]
        return fws_side_W(tcs_heat_W(at["P_IT_W"], at["W_pump_tcs_W"], cfg), batch, cfg)

    parts = {"features": partial(build_features, cfg=cfg),
             "ensemble": partial(t_j_max_C, model.members),
             "loads": model.loads.predict,
             "fws_side": fws_side,
             "total": partial(predict_candidate, model)}
    sizes = list(zip(checks["batch_sizes"], checks["batch_repeats"], strict=True))
    failures = tuple(e for e, _, _ in FAILED_STATUS)
    records = table.iloc[:checks["n_timed_solves"]].to_dict("records")
    # one list of per-row times [ms] per round, for each (system, part, rows per call)
    timed = {("surrogate", part, n): [] for n, _ in sizes for part in parts}
    timed["solver", "total", 1] = []
    failed = 0
    for chunk in np.array_split(np.arange(len(records)), checks["timing_rounds"]):
        for n, repeats in sizes:
            batch = X.iloc[:n]
            for part, run in parts.items():
                run(batch)  # warm-up
                ms = []
                for _ in range(repeats):
                    start = time.perf_counter()
                    run(batch)
                    ms.append(1e3 * (time.perf_counter() - start) / n)
                timed["surrogate", part, n].append(ms)
        solve_rack(records[chunk[0]], cfg)  # warm-up
        ms = []
        for i in chunk:
            start = time.perf_counter()
            try:
                solve_rack(records[i], cfg)
            except failures:
                failed += 1
            ms.append(1e3 * (time.perf_counter() - start))
        timed["solver", "total", 1].append(ms)
    for (system, part, n), rounds in timed.items():
        every = np.concatenate(rounds)
        means = [np.mean(r) for r in rounds]
        add(system, part, n, 1, {"ms_per_row": np.median(every), "mean_ms_per_row": every.mean(),
                                 "round_min_ms_per_row": min(means),
                                 "round_max_ms_per_row": max(means),
                                 "hours_for_spec_calls": every.mean() * calls / 3.6e6})
    add("solver", "total", 1, 1, {"n_failed": failed})

    workers = checks["workers"]
    start = time.perf_counter()
    generate(table, "python", workers, chunk_rows=math.ceil(len(table) / workers))
    wall_ms = 1e3 * (time.perf_counter() - start)
    add("solver", "total", 1, workers,
        {"ms_per_row": wall_ms / len(table), "mean_ms_per_row": wall_ms / len(table),
         "hours_for_spec_calls": wall_ms / len(table) * calls / 3.6e6},
        f"wall time of {len(table)} rows, worker start-up included")

    add("machine", "cpu", 0, 0, {"logical_cpus": os.cpu_count(),
                                 "torch_threads": torch.get_num_threads()}, platform.processor())
    for package in PACKAGES:
        add("machine", package, 0, 0, {"version_recorded": 1}, package_version(package))

    out = pd.DataFrame(rows, columns=TIMING_COLUMNS)
    out.to_csv(path, index=False)
    print(out.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))


def output_paths(reports, version: int) -> dict:
    """Where ``main`` writes; none of these is a D35 or D37 file (D38)."""
    figures = reports / "figures"
    return {"checks": reports / f"surrogate_checks_final_validation_v{version}.csv",
            "checks_figure": figures / "surrogate_physics_checks_final.png",
            "slopes": reports / f"surrogate_slopes_final_v{version}.csv",
            "shap": reports / f"surrogate_shap_final_v{version}.csv",
            "shap_figure": figures / "surrogate_shap_final.png",
            "timing": reports / f"surrogate_timing_final_v{version}.csv",
            "bands": reports / f"surrogate_bands_final_v{version}.csv"}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ̂ is not in cp1252, the default when piped
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bands", action="store_true", help="only the stress-split bands")
    args = parser.parse_args()
    import torch

    threads = torch.get_num_threads()  # fitting in this process sets it to 1
    cfg, scfg = load_config(), load_surrogate_config()
    final = load_config(FINAL_CONFIG)
    version = scfg["dataset_version"]
    df = load_dataset(version)[0].reset_index(drop=True)
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    split = comparison_splits(df, scfg)["random"]
    paths = output_paths(REPO_ROOT / "reports", version)
    start = time.perf_counter()

    def done(stage: str) -> None:
        print(f"{stage}: done at {time.perf_counter() - start:.0f} s", flush=True)

    if args.bands:
        bands_stage(df, cfg, scfg, final, paths["bands"])
        done("bands")
        return
    model = fit_candidate(build_features(df, cfg), df, split, cfg, scfg, n_jobs=-1)
    done("fit")
    checks_stage(model, df, split, cfg, scfg, final, bounds, paths["checks"],
                 paths["checks_figure"])
    done("checks")
    slope_stage(model, df, split, cfg, scfg, final, bounds, paths["slopes"])
    done("slopes")
    shap_stage(model, df, split, cfg, scfg, paths["shap"], paths["shap_figure"])
    done("shap")
    torch.set_num_threads(threads)  # time with the library's default
    timing_stage(model, df, split, cfg, scfg, bounds, paths["timing"])
    done("timing")


if __name__ == "__main__":
    main()
