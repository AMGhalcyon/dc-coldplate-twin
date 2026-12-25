"""Physics-consistency checks, SHAP and timings of the candidate surrogate (SPEC §10; D35, D37).

    python scripts/run_surrogate_checks.py     # needs the torch extra and shap (the ml extra)

The candidate system (``dcct.surrogate.checks``) is fitted once on the random split's train rows.
No dataset test row is read and no model file is saved. Writes, for dataset v{N}:

- reports/surrogate_checks_no_amb_validation_v{N}.csv and
  figures/surrogate_physics_checks_no_amb.png:
  validation-row metrics, monotonicity sweeps, the coolant energy balance, negative powers and
  the T_j_max residual by input;
- reports/surrogate_shap_no_amb_v{N}.csv and figures/surrogate_shap_no_amb.png: Shapley values of
  T_j_max and P_total over the sampling box for two background samples, and a brute-force check
  against the Python solver on a few rows;
- reports/surrogate_timing_no_amb_v{N}.csv: surrogate time per row, one row per call and batched,
  and
  solver time on one process and on several. Timings differ between runs.

The first two CSVs are reproduced byte for byte by a repeat run.

The D35 files (the same names without ``_no_amb``) describe the candidate with the D31 ridge base.
The D36 rules compare with them, so they are kept and never written again (D37).
"""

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
    chiller_power_W,
    energy_residual,
    fit_candidate,
    predict_candidate,
    shap_values,
    shapley_brute_force,
    t_j_and_p_total,
    t_j_max_C,
)
from dcct.surrogate.evaluate import (  # noqa: E402
    SIGMA_LABEL,
    error_metrics,
    evaluate_predictions,
    mode_accuracy,
)
from dcct.surrogate.features import INPUT_COLUMNS, build_features  # noqa: E402
from dcct.surrogate.gbm import monotonicity_sweeps  # noqa: E402
from dcct.surrogate.hybrid import comparison_splits  # noqa: E402
from dcct.surrogate.models import PARTS_OF_P_TOTAL  # noqa: E402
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


def checks_stage(model, df, split, cfg, scfg, bounds, path, figure) -> None:
    """Validation-row metrics and the physics-consistency checks; write the CSV and figure."""
    scored = df.iloc[split["val"]]  # failed solves too: the C4 rule is checked on them
    truth = df.iloc[_solved(df, split["val"])]
    pred_all = predict_candidate(model, scored)
    pred = pred_all.loc[truth.index]
    t = truth["T_j_max"].to_numpy(float)
    residual_K = pred["T_j_max"].to_numpy() - t
    sigma_K = _rmse(pd.Series(residual_K))

    report = evaluate_predictions(scored, pred_all, sigma_K, cfg, scfg)
    frames = [report.assign(model="candidate",
                            note=np.where(report.quantity == "C1", SIGMA_LABEL, ""))]
    frames.append(long_rows("candidate", "T_j_max", {"sigma_K": sigma_K}))
    features = build_features(truth, cfg)
    frames.append(long_rows("candidate", "mode", mode_accuracy(
        truth["mode"].to_numpy(), model.hurdle.predict_mode(features),
        1.0 - model.hurdle.mode_proba(features)["free"].to_numpy())))

    sweeps = monotonicity_sweeps(lambda x: ensemble_predict(model.members, x)[0], bounds,
                                 seed=scfg["seed"], **scfg["sweeps"])
    frames += [long_rows("candidate", f"sweep_{name}", row.to_dict())
               for name, row in sweeps.set_index("input").iterrows()]

    residuals = {}
    for name, outputs in (("candidate", pred), ("solver", truth)):
        residuals[name] = energy_residual(outputs, cfg)
        frames.append(long_rows(name, "coolant_rise_residual_K",
                                signed_metrics(residuals[name].residual_K.to_numpy())))
        frames.append(long_rows(name, "energy_residual_share",
                                signed_metrics(residuals[name].residual_share.to_numpy())))
    for part in PARTS_OF_P_TOTAL:
        frames.append(long_rows("candidate", part, {
            "share_negative": (pred[part] < 0).mean(), "min_W": pred[part].min(),
            "solver_min_W": truth[part].min()}))
    for column in INPUT_COLUMNS:
        bins = residual_bins(truth[column].to_numpy(float), residual_K, bounds[column],
                             scfg["checks"]["n_bins"])
        frames += [long_rows("candidate", f"T_j_residual_vs_{column}_bin_{i:02d}", values)
                   for i, values in enumerate(bins)]

    table = pd.concat(frames, ignore_index=True)[CHECK_COLUMNS]
    table.to_csv(path, index=False)
    plot_checks(truth, residual_K, residuals["candidate"].residual_K.to_numpy(), figure)
    shown = table[~table.quantity.str.startswith("T_j_residual") & (table.quantity != "C1")]
    print(shown.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))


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
    fig.suptitle("Candidate surrogate against the solver, validation rows, dataset v1",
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
    fig.suptitle("Which inputs move the candidate surrogate, over the sampling box "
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

    parts = {"features": partial(build_features, cfg=cfg),
             "ensemble": partial(t_j_max_C, model.members),
             "mlp_multi": model.multi.predict,
             "chiller_hurdle": partial(chiller_power_W, model.hurdle),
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
    """Where ``main`` writes; none of these is a D35 file, which the D36 rules read (D37)."""
    figures = reports / "figures"
    return {"checks": reports / f"surrogate_checks_no_amb_validation_v{version}.csv",
            "checks_figure": figures / "surrogate_physics_checks_no_amb.png",
            "shap": reports / f"surrogate_shap_no_amb_v{version}.csv",
            "shap_figure": figures / "surrogate_shap_no_amb.png",
            "timing": reports / f"surrogate_timing_no_amb_v{version}.csv"}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ̂ is not in cp1252, the default when piped
    import torch

    threads = torch.get_num_threads()  # fitting in this process sets it to 1
    cfg, scfg = load_config(), load_surrogate_config()
    version = scfg["dataset_version"]
    df = load_dataset(version)[0].reset_index(drop=True)
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    split = comparison_splits(df, scfg)["random"]
    paths = output_paths(REPO_ROOT / "reports", version)
    start = time.perf_counter()

    def done(stage: str) -> None:
        print(f"{stage}: done at {time.perf_counter() - start:.0f} s", flush=True)

    model = fit_candidate(build_features(df, cfg), df, split, cfg, scfg, n_jobs=-1)
    done("fit")
    checks_stage(model, df, split, cfg, scfg, bounds, paths["checks"], paths["checks_figure"])
    done("checks")
    shap_stage(model, df, split, cfg, scfg, paths["shap"], paths["shap_figure"])
    done("shap")
    torch.set_num_threads(threads)  # time with the library's default
    timing_stage(model, df, split, cfg, scfg, bounds, paths["timing"])
    done("timing")


if __name__ == "__main__":
    main()
