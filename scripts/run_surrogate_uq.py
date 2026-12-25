"""Per-point uncertainty of T_j_max on validation rows, or on new solver points near the limit.

    python scripts/run_surrogate_uq.py                 # needs the torch extra
    python scripts/run_surrogate_uq.py --near-limit    # new solver points near T_j_lim
    python scripts/run_surrogate_uq.py --no-amb        # D36: ridge base without T_amb, ~10 min

SPEC §10 model 5; decisions.md D34.

Writes reports/surrogate_uq_validation_v{N}.csv and reports/figures/surrogate_uncertainty.png:
the five-member ``ridge_mlp`` ensemble, the quantile GBM on the ridge residual and one constant σ
on the ensemble mean, each raw and recalibrated. On the random split the factors are fitted on one
half of the validation rows and scored on the other, both ways. The stress splits' validation
bands are information only, scored without the rows that helped to fit the random split's factors.
No test row is read and no model file is saved.

``--near-limit`` writes reports/surrogate_uq_near_limit_v{N}.csv: new uniform points over the
sampling box (not dataset rows) that the random split's ensemble predicts near T_j_lim, solved
with the Python solver, and each method scored on those whose true T_j_max is within the boundary
band, with the random split's all-rows factors, plus a paired exact McNemar test of the
recalibrated ensemble against the recalibrated constant σ.

``--no-amb`` runs both stages for the ``ridge_mlp_no_amb`` ensemble (no quantile GBM) and writes
reports/surrogate_uq_no_amb_{validation,near_limit,rules}_v{N}.csv and
reports/figures/surrogate_uncertainty_no_amb.png: in addition the sweeps, the error by T_amb, every
false-safe point, the interval scores and the verdicts of the rules written in D36. The rules
compare with the committed D34 and D35 CSVs of the current ensemble.
"""

import argparse
import math
import sys
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import norm, spearmanr  # noqa: E402

from dcct.data.io import load_dataset, stored_table  # noqa: E402
from dcct.data.sampling import uniform_inputs  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.physics.solve_rack import solve_rack_batch  # noqa: E402
from dcct.surrogate.evaluate import error_metrics  # noqa: E402
from dcct.surrogate.features import build_features  # noqa: E402
from dcct.surrogate.gbm import monotonicity_sweeps  # noqa: E402
from dcct.surrogate.hybrid import comparison_splits  # noqa: E402
from dcct.surrogate.mlp import fit_ensemble  # noqa: E402
from dcct.surrogate.train import _rmse, _solved, load_surrogate_config  # noqa: E402
from dcct.surrogate.uncertainty import (  # noqa: E402
    SIDES,
    calibration_factors,
    covered,
    cross_calibrate,
    ensemble_predict,
    fit_quantile_gbm,
    interval_report,
    interval_score,
    limit_report,
    mcnemar_exact,
    paired_bootstrap_ci,
    train_distance,
)
from run_surrogate import BLUE, GRID, INK, ORANGE  # noqa: E402
from run_surrogate_checks import residual_bins  # noqa: E402

COLUMNS = ["split", "model", "quantity", "metric", "value", "note"]
CURVE_LEVELS = (0.5, 0.6, 0.7, 0.8, 0.9)  # two-sided nominal coverage in figure panel (a)
SIGMA_NOTE = {"ensemble": "std of 5 members (ddof 1)",
              "constant": "one value, the random split's validation RMSE of the ensemble mean",
              "quantile_gbm": "quantile half-width / z"}
STYLE = {"ensemble": (BLUE, "ensemble"), "quantile_gbm": (ORANGE, "quantile GBM"),
         "constant": (INK, "constant σ")}
# nested shapes, drawn in STYLE order, so coinciding points stay visible
MARKERS = {"ensemble": ("o", 14), "quantile_gbm": ("D", 9), "constant": ("s", 4.5)}
FIGURE_BANDS = {"random": "random split", "extrap_u": "stress band 0.8 < u ≤ 0.9"}
NO_AMB = "ridge_mlp_no_amb"  # D36
STRICT_SWEEPS = ("u", "T_fws_set", "R_tim_Kcm2W")  # no wrong step allowed (D36 rule 2)


def long_rows(model: str, quantity: str, values: dict, note: str = "") -> pd.DataFrame:
    """One block of the long metrics table."""
    return pd.DataFrame({"model": model, "quantity": quantity, "metric": list(values),
                         "value": [float(v) for v in values.values()], "note": note})


def method_rows(method: str, kind: str, report: pd.DataFrame, z: float,
                factor: str) -> pd.DataFrame:
    """``interval_report`` of one method, raw or recalibrated, with the C1 rows labelled."""
    note = f"bound = prediction + {z}·k_up·σ; σ: {SIGMA_NOTE[method]}; k_up {factor}"
    out = report.assign(model=method, quantity=report.quantity + "_" + kind)
    out["note"] = np.where(report.quantity == "C1", note, "")
    return out


def distance_rows(method: str, error: np.ndarray, sigma: np.ndarray, distance: np.ndarray,
                  n_bins: int) -> list[pd.DataFrame]:
    """Rank correlations of |error|, σ and train distance, and their means per distance bin."""
    ranks = {"error_vs_sigma": spearmanr(error, sigma).statistic,
             "error_vs_distance": spearmanr(error, distance).statistic,
             "sigma_vs_distance": spearmanr(sigma, distance).statistic}
    frames = [long_rows(method, "rank_correlation", ranks)]
    for i, rows in enumerate(np.array_split(np.argsort(distance, kind="stable"), n_bins)):
        frames.append(long_rows(method, f"distance_bin_{i:02d}", {
            "n_rows": len(rows), "mean_distance": distance[rows].mean(),
            "mean_abs_error": error[rows].mean(), "mean_sigma_K": sigma[rows].mean()}))
    return frames


def coverage_curve(truth: np.ndarray, pred: np.ndarray, sigma: np.ndarray,
                   scfg: dict) -> dict[str, float]:
    """Observed two-sided coverage at each nominal level, raw and recalibrated."""
    error, values = np.abs(truth - pred), {}
    for level in CURVE_LEVELS:
        values[f"raw_{level:.2f}"] = (error <= norm.ppf((1 + level) / 2) * sigma).mean()
        k = cross_calibrate(truth, pred, sigma, seed=scfg["seed"], z=scfg["z"], coverage=level)[0]
        values[f"recalibrated_{level:.2f}"] = (error <= scfg["z"] * k["two"] * sigma).mean()
    return values


def predict_methods(members: list, quantile, truth: pd.DataFrame,
                    constant_sigma: float | None = None) -> tuple[dict, float, np.ndarray]:
    """({method: (prediction [°C], σ [K])}, the constant σ [K], True where quantiles crossed).

    Without ``constant_sigma`` it is the RMSE of the ensemble mean on ``truth``. Without
    ``quantile`` there is no quantile method and the last value is None.
    """
    mean, spread = ensemble_predict(members, truth)
    if constant_sigma is None:
        constant_sigma = _rmse(pd.Series(mean - truth["T_j_max"].to_numpy(float)))
    methods = {"ensemble": (mean, spread),
               "constant": (mean, np.full(len(truth), constant_sigma))}
    crossed = None
    if quantile is not None:
        mid, half, crossed = quantile.predict(truth)
        methods["quantile_gbm"] = (mid, half)
    return methods, constant_sigma, crossed


def false_safe_rows(method: str, kind: str, truth: pd.DataFrame, pred: np.ndarray,
                    sigma: np.ndarray, k_up, cfg, scfg) -> list[pd.DataFrame]:
    """Every row predicted safe by pred + z·k_up·σ ≤ T_j_lim that the solver finds unsafe."""
    bound = pred + scfg["z"] * np.asarray(k_up) * sigma
    violated = truth["C1"].to_numpy(float) == 1  # the solver flag: 1 = violated
    bad = np.flatnonzero((bound <= cfg["T_j_lim_C"]) & violated)
    t = truth["T_j_max"].to_numpy(float)
    return [long_rows(method, f"false_safe_{kind}_point_{i:03d}", {
        "true_T_j_C": t[row], "pred_C": pred[row], "bound_C": bound[row],
        "over_limit_K": t[row] - cfg["T_j_lim_C"]}) for i, row in enumerate(bad)]


def sweep_and_t_amb_rows(members, truth, mean, cfg, scfg, bounds) -> list[pd.DataFrame]:
    """D36 rules 2 and 3 for the ensemble mean on the random split."""
    sweeps = monotonicity_sweeps(lambda x: ensemble_predict(members, x)[0], bounds,
                                 seed=scfg["seed"], **scfg["sweeps"])
    frames = [long_rows("ensemble", f"sweep_{name}", row.to_dict())
              for name, row in sweeps.set_index("input").iterrows()]
    bins = residual_bins(truth["T_amb"].to_numpy(float),
                         mean - truth["T_j_max"].to_numpy(float), bounds["T_amb"],
                         scfg["checks"]["n_bins"])
    return frames + [long_rows("ensemble", f"T_j_residual_vs_T_amb_bin_{i:02d}", values)
                     for i, values in enumerate(bins)]


def split_report(name: str, df, features, split, random_val, shared: dict, cfg, scfg,
                 n_jobs: int, no_amb: bool = False, bounds: dict | None = None,
                 ) -> list[pd.DataFrame]:
    """Fit both methods on one split's train rows and score its validation rows.

    ``shared`` carries the random split's constant σ and factors to the stress splits.
    """
    z, coverage = scfg["z"], scfg["uq"]["coverage"]
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    random = name == "random"
    scored = val if random else np.setdiff1d(val, random_val)
    members = fit_ensemble(features, df, split, cfg, scfg, n_jobs=n_jobs,
                           name=NO_AMB if no_amb else "ridge_mlp")
    quantile = None if no_amb else fit_quantile_gbm(features, df, split, cfg, scfg)
    truth = df.iloc[scored]
    t = truth["T_j_max"].to_numpy(float)
    methods, shared["sigma"], crossed = predict_methods(members, quantile, truth,
                                                        None if random else shared["sigma"])
    mean = methods["ensemble"][0]

    single = members[0].predict_t_j(truth)
    points = [("ensemble", mean), ("ridge_mlp_single", single)]
    if quantile is not None:
        points.append(("quantile_gbm", methods["quantile_gbm"][0]))
    frames = [long_rows(m, "T_j_max", error_metrics(t, p)) for m, p in points]
    if quantile is not None:
        frames.append(long_rows("quantile_gbm", "T_j_max", {
            "crossed_share": crossed.mean(), "n_trees_lower": quantile.lower.n_iter_,
            "n_trees_upper": quantile.upper.n_iter_}))
    if no_amb and random:
        frames += sweep_and_t_amb_rows(members, truth, mean, cfg, scfg, bounds)
    distance = train_distance(df.iloc[train], truth)
    for method, (pred, sigma) in methods.items():
        frames.append(long_rows(method, "sigma", {"mean_K": sigma.mean(),
                                                  "median_K": np.median(sigma)}))
        raw = interval_report(truth, pred, sigma, 1.0, 1.0, cfg, scfg)
        frames.append(method_rows(method, "raw", raw, z, "= 1 (raw)"))
        if random:
            k, factors, _ = cross_calibrate(t, pred, sigma, seed=scfg["seed"], z=z,
                                            coverage=coverage)
            shared[method] = factors["all"]
            frames.append(long_rows(method, "factor", {f"k_{side}_{fit}": factors[fit][side]
                                                       for side in SIDES for fit in factors}))
            frames.append(long_rows(method, "coverage_curve",
                                    coverage_curve(t, pred, sigma, scfg)))
            used = "cross-fitted on the other half"
        else:
            k, used = shared[method], "from all random-split validation rows"
        recal = interval_report(truth, pred, sigma, k["two"], k["up"], cfg, scfg)
        frames.append(method_rows(method, "recalibrated", recal, z, used))
        if no_amb:
            frames += false_safe_rows(method, "raw", truth, pred, sigma, 1.0, cfg, scfg)
            frames += false_safe_rows(method, "recalibrated", truth, pred, sigma, k["up"], cfg,
                                      scfg)
        if method != "constant":  # a constant σ has no rank
            frames += distance_rows(method, np.abs(t - pred), sigma, distance,
                                    scfg["uq"]["n_distance_bins"])
    return frames


def plot(table: pd.DataFrame, path) -> None:
    """(a) nominal against observed coverage; (b, c) |error| and σ against train distance."""
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.8), layout="constrained")
    value = table.set_index(["split", "model", "quantity", "metric"]).value
    ax = axes[0]
    ax.plot([0.45, 0.95], [0.45, 0.95], color=GRID, lw=2)
    drawn = set(table.model)
    style = {m: v for m, v in STYLE.items() if m in drawn}
    for method, (color, label) in style.items():
        for kind, ls, fill in (("raw", "--", "white"), ("recalibrated", "-", color)):
            y = [value["random", method, "coverage_curve", f"{kind}_{p:.2f}"]
                 for p in CURVE_LEVELS]
            x, y = (CURVE_LEVELS, y) if method != "quantile_gbm" else (CURVE_LEVELS[-1:], y[-1:])
            marker, size = MARKERS[method]
            ax.plot(x, y, ls=ls, color=color, marker=marker, mfc=fill, ms=size, lw=2,
                    label=f"{label}, {kind}")
    ax.set(title="(a) two-sided coverage, random split", xlabel="nominal coverage [-]",
           ylabel="observed coverage [-]")
    ax.legend(frameon=False, fontsize=8)
    for ax, (split, title), letter in zip(axes[1:], FIGURE_BANDS.items(), "bc", strict=True):
        part = table[(table.split == split) & table.quantity.str.startswith("distance_bin")]
        for method in (m for m in ("ensemble", "quantile_gbm") if m in drawn):
            color, label = STYLE[method]
            bins = part[part.model == method].pivot(index="quantity", columns="metric",
                                                    values="value")
            ax.plot(bins.mean_distance, bins.mean_abs_error, color=color, marker="o", lw=2,
                    label=f"{label}, mean |error|")
            ax.plot(bins.mean_distance, bins.mean_sigma_K, color=color, ls="--", lw=2,
                    label=f"{label}, mean σ")
        ax.set(title=f"({letter}) error and raw σ, {title}", yscale="log",
               xlabel="distance to nearest train row [standardized]", ylabel="[K]")
        ax.legend(frameon=False, fontsize=8)
    for ax in axes:
        ax.grid(color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    title = ("T_j_max uncertainty: surrogate error against the solver, validation rows only, "
             "dataset v1")
    if "quantile_gbm" not in drawn:
        title += ", ridge base without T_amb"
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, color=INK)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def validation_stage(df, features, cfg, scfg, path, figure, n_jobs: int = -1,
                     no_amb: bool = False, bounds: dict | None = None) -> None:
    """Fit and score every split on its train and validation rows; write the CSV and figure."""
    bands = comparison_splits(df, scfg)  # "random" comes first
    random_val = _solved(df, bands["random"]["val"])
    frames, shared = [], {}
    for name, split in bands.items():
        start = time.perf_counter()
        blocks = split_report(name, df, features, split, random_val, shared, cfg, scfg, n_jobs,
                              no_amb, bounds)
        frames.append(pd.concat(blocks).assign(split=name))
        print(f"{name}: fitted and scored in {time.perf_counter() - start:.0f} s")
    table = pd.concat(frames, ignore_index=True)[COLUMNS]
    table.to_csv(path, index=False)
    plot(table, figure)
    shown = table[(table.split == "random") & ~table.quantity.str.startswith("distance_bin")
                  & (table.quantity != "coverage_curve")
                  & ~table.quantity.str.startswith("T_j_residual")]
    print(shown.drop(columns=["split", "note"]).to_string(index=False,
                                                          float_format=lambda v: f"{v:.5g}"))
    print(f"wrote {path.relative_to(REPO_ROOT)} and {figure.relative_to(REPO_ROOT)}")


def near_limit_stage(df, features, cfg, scfg, bounds, path, n_jobs: int = -1,
                     no_amb: bool = False) -> None:
    """Score each method on new solver points within the boundary band of T_j_lim (D34)."""
    near, z, coverage = scfg["uq"]["near_limit"], scfg["z"], scfg["uq"]["coverage"]
    split = comparison_splits(df, scfg)["random"]
    members = fit_ensemble(features, df, split, cfg, scfg, n_jobs=n_jobs,
                           name=NO_AMB if no_amb else "ridge_mlp")
    quantile = None if no_amb else fit_quantile_gbm(features, df, split, cfg, scfg)
    val = df.iloc[_solved(df, split["val"])]
    methods, constant_sigma, _ = predict_methods(members, quantile, val)
    t_val = val["T_j_max"].to_numpy(float)
    factors = {m: calibration_factors(t_val, p, s, z=z, coverage=coverage)
               for m, (p, s) in methods.items()}

    lim = cfg["T_j_lim_C"]
    pool = uniform_inputs(bounds, near["n_pool"], near["seed"])
    close = pool[np.abs(ensemble_predict(members, pool)[0] - lim) <= near["window_K"]]
    if len(close) < near["n_solve"]:
        raise ValueError(f"near_limit_stage: {len(close)} of {len(pool)} draws are within "
                         f"{near['window_K']} K, {near['n_solve']} wanted; raise n_pool")
    solved = stored_table(solve_rack_batch(close.iloc[:near["n_solve"]], cfg))
    ok = solved["status"] == "ok"
    truth = solved[ok & (np.abs(solved["T_j_max"] - lim) <= scfg["boundary_band_K"])]
    if truth.empty:
        raise ValueError("near_limit_stage: no solved point is within the boundary band")

    frames = [long_rows("data", "sample", {
        "n_pool": len(pool), "n_within_window": len(close), "n_solved": len(solved),
        "n_not_ok": (~ok).sum(), "n_scored": len(truth)})]
    predicted = predict_methods(members, quantile, truth, constant_sigma)[0]
    t = truth["T_j_max"].to_numpy(float)
    for method, (pred, sigma) in predicted.items():
        for kind, k, factor in (("raw", {"two": 1.0, "up": 1.0}, "= 1 (raw)"),
                                ("recalibrated", factors[method],
                                 "from all random-split validation rows")):
            note = f"bound = prediction + {z}·k_up·σ; σ: {SIGMA_NOTE[method]}; k_up {factor}"
            values = limit_report(truth, pred, sigma, k["two"], k["up"], cfg, scfg)
            frames.append(long_rows(method, f"limit_{kind}",
                                    values | {"k_two": k["two"], "k_up": k["up"]}, note))
            if no_amb:
                frames += false_safe_rows(method, kind, truth, pred, sigma, k["up"], cfg, scfg)
    hits = {m: covered(t, *predicted[m], factors[m]["two"], factors[m]["up"], z=z)
            for m in ("ensemble", "constant")}
    paired = {}
    for side in SIDES:
        a, b, p = mcnemar_exact(hits["ensemble"][side], hits["constant"][side])
        paired |= {f"{side}_only_ensemble": a, f"{side}_only_constant": b, f"{side}_p_value": p}
    frames.append(long_rows("ensemble_vs_constant", "mcnemar_recalibrated", paired,
                            "exact McNemar, two-sided p, the same scored points"))
    if no_amb:
        alpha, boot = 1 - coverage, scfg["uq"]["bootstrap"]
        score = {}
        for method in ("ensemble", "constant"):
            pred, sigma = predicted[method]
            half = z * factors[method]["two"] * sigma
            score[method] = interval_score(t, pred - half, pred + half, alpha)
            frames.append(long_rows(method, "interval_score",
                                    {"mean_recalibrated_K": score[method].mean()}))
        mean, low, high = paired_bootstrap_ci(score["ensemble"] - score["constant"], **boot)
        frames.append(long_rows("ensemble_vs_constant", "interval_score",
                                {"mean_diff_K": mean, "ci_low": low, "ci_high": high},
                                "ensemble minus constant; paired percentile bootstrap, 95 %"))
    table = pd.concat(frames, ignore_index=True)
    table.to_csv(path, index=False)
    print(table.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    print(f"wrote {path.relative_to(REPO_ROOT)}")


def d36_rules(validation: pd.DataFrame, near: pd.DataFrame, current: dict,
              scfg: dict) -> pd.DataFrame:
    """The rules written in D36, applied to the two ``--no-amb`` tables.

    Args:
        validation, near: the long tables of the two stages.
        current: the current ensemble's ``MAE``, ``P99`` [K] and V_fws_frac ``violation_rate`` [-]
            and ``max_violation`` [K].
        scfg: ``config/surrogate.json`` (``uq.rules``).

    Returns:
        One row per check (``rule``, ``model``, ``metric``, ``value``, ``limit``, ``passed``) and
        two ``verdict`` rows whose ``note`` holds the answer: ``candidate`` is holds, fails or
        owner decides; ``sigma`` is per-point, constant, waits for the owner or not revisited.
    """
    limits = scfg["uq"]["rules"]
    random = validation[validation.split == "random"]

    def value(table, model, quantity, metric):
        found = table[(table.model == model) & (table.quantity == quantity)
                      & (table.metric == metric)].value
        if len(found) != 1:
            raise ValueError(f"d36_rules: {len(found)} rows for {model} {quantity} {metric}")
        return float(found.iloc[0])

    rows = []

    def check(rule, model, metric, got, limit, passed):
        rows.append((rule, model, metric, got, limit, bool(passed), ""))

    for metric in ("MAE", "P99"):
        got = value(random, "ensemble", "T_j_max", metric)
        check(metric, "ensemble", metric, got, current[metric], got < current[metric])
    for name in STRICT_SWEEPS:
        got = value(random, "ensemble", f"sweep_{name}", "violation_rate")
        check("monotonicity", "ensemble", f"sweep_{name} violation_rate", got, 0.0, got == 0.0)
    v_fws = []
    for metric in ("violation_rate", "max_violation"):
        got = value(random, "ensemble", "sweep_V_fws_frac", metric)
        check("monotonicity", "ensemble", f"sweep_V_fws_frac {metric}", got, current[metric],
              got <= current[metric])
        v_fws.append(rows[-1][5])
    bins = random[(random.model == "ensemble") & (random.metric == "MAE_K")
                  & random.quantity.str.startswith("T_j_residual_vs_T_amb")].value
    ratio = bins.max() / bins.min()
    check("t_amb_bins", "ensemble", "max_over_min_MAE", ratio, limits["t_amb_bin_max_over_min"],
          ratio < limits["t_amb_bin_max_over_min"])
    for model in ("ensemble", "constant"):
        got = value(near, model, "limit_recalibrated", "false_safe_rate_upper95")
        check("false_safe", model, "near_limit_rate_upper95", got, limits["false_safe_max"],
              got < limits["false_safe_max"])
        got = value(random, model, "C1_recalibrated", "rate_of_pred_safe")
        check("false_safe", model, "validation_rate", got, limits["false_safe_max"],
              got <= limits["false_safe_max"])

    failed = sum(not row[5] for row in rows)
    if not failed:
        candidate = "holds"
        high = value(near, "ensemble_vs_constant", "interval_score", "ci_high")
        sigma = "per-point" if high < 0 else "constant"
    elif failed == 1 and sum(v_fws) == 1:
        candidate, sigma = "owner decides", "waits for the owner"
    else:
        candidate, sigma = "fails", "not revisited"
    rows += [("verdict", "", metric, np.nan, np.nan, np.nan, note)
             for metric, note in (("candidate", candidate), ("sigma", sigma))]
    return pd.DataFrame(rows, columns=["rule", "model", "metric", "value", "limit", "passed",
                                       "note"])


def current_values(reports, version: int) -> dict[str, float]:
    """The numbers the D36 rules compare with: those of the ensemble on the D31 ridge base, from
    the D34 and D35 CSVs. Raises ValueError if the D35 file no longer describes that ensemble.
    """
    uq = pd.read_csv(reports / f"surrogate_uq_validation_v{version}.csv")
    uq = uq[(uq.split == "random") & (uq.model == "ensemble") & (uq.quantity == "T_j_max")]
    checks = pd.read_csv(reports / f"surrogate_checks_validation_v{version}.csv")
    mae = checks[(checks.quantity == "T_j_max") & (checks.metric == "MAE")].value.iloc[0]
    if not math.isclose(mae, uq.set_index("metric").value["MAE"], rel_tol=1e-6):
        raise ValueError(f"current_values: the D35 checks file has T_j_max MAE {mae:.4g} K, not "
                         "the D34 ensemble's: it was overwritten by another model's results")
    checks = checks[checks.quantity == "sweep_V_fws_frac"]
    both = pd.concat([uq, checks]).set_index("metric").value
    return {k: float(both[k]) for k in ("MAE", "P99", "violation_rate", "max_violation")}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ is not in cp1252, the default when piped
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--near-limit", action="store_true",
                       help="score new solver points near T_j_lim instead of the validation rows")
    group.add_argument("--no-amb", action="store_true",
                       help="both stages and the D36 rules for the ridge base without T_amb")
    args = parser.parse_args()
    cfg, scfg = load_config(), load_surrogate_config()
    version = scfg["dataset_version"]
    df = load_dataset(version)[0].reset_index(drop=True)
    start = time.perf_counter()
    features = build_features(df, cfg)
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    reports = REPO_ROOT / "reports"
    if args.near_limit:
        near_limit_stage(df, features, cfg, scfg, bounds,
                         reports / f"surrogate_uq_near_limit_v{version}.csv")
    elif args.no_amb:
        current = current_values(reports, version)
        paths = {k: reports / f"surrogate_uq_no_amb_{k}_v{version}.csv"
                 for k in ("validation", "near_limit", "rules")}
        validation_stage(df, features, cfg, scfg, paths["validation"],
                         reports / "figures" / "surrogate_uncertainty_no_amb.png",
                         no_amb=True, bounds=bounds)
        near_limit_stage(df, features, cfg, scfg, bounds, paths["near_limit"], no_amb=True)
        rules = d36_rules(pd.read_csv(paths["validation"]), pd.read_csv(paths["near_limit"]),
                          current, scfg)
        rules.to_csv(paths["rules"], index=False)
        print(rules.to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    else:
        validation_stage(df, features, cfg, scfg,
                         reports / f"surrogate_uq_validation_v{version}.csv",
                         reports / "figures" / "surrogate_uncertainty.png")
    print(f"total {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
