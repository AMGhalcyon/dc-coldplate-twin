"""Per-point uncertainty of T_j_max on validation rows, or on new solver points near the limit.

    python scripts/run_surrogate_uq.py                 # needs the torch extra
    python scripts/run_surrogate_uq.py --near-limit    # new solver points near T_j_lim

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
"""

import argparse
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
    limit_report,
    mcnemar_exact,
    train_distance,
)
from run_surrogate import BLUE, GRID, INK, ORANGE  # noqa: E402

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

    Without ``constant_sigma`` it is the RMSE of the ensemble mean on ``truth``.
    """
    mean, spread = ensemble_predict(members, truth)
    mid, half, crossed = quantile.predict(truth)
    if constant_sigma is None:
        constant_sigma = _rmse(pd.Series(mean - truth["T_j_max"].to_numpy(float)))
    methods = {"ensemble": (mean, spread),
               "constant": (mean, np.full(len(truth), constant_sigma)),
               "quantile_gbm": (mid, half)}
    return methods, constant_sigma, crossed


def split_report(name: str, df, features, split, random_val, shared: dict, cfg, scfg,
                 n_jobs: int) -> list[pd.DataFrame]:
    """Fit both methods on one split's train rows and score its validation rows.

    ``shared`` carries the random split's constant σ and factors to the stress splits.
    """
    z, coverage = scfg["z"], scfg["uq"]["coverage"]
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    random = name == "random"
    scored = val if random else np.setdiff1d(val, random_val)
    members = fit_ensemble(features, df, split, cfg, scfg, n_jobs=n_jobs)
    quantile = fit_quantile_gbm(features, df, split, cfg, scfg)
    truth = df.iloc[scored]
    t = truth["T_j_max"].to_numpy(float)
    methods, shared["sigma"], crossed = predict_methods(members, quantile, truth,
                                                        None if random else shared["sigma"])
    mean, mid = methods["ensemble"][0], methods["quantile_gbm"][0]

    single = members[0].predict_t_j(truth)
    frames = [long_rows(m, "T_j_max", error_metrics(t, p)) for m, p in
              (("ensemble", mean), ("ridge_mlp_single", single), ("quantile_gbm", mid))]
    frames.append(long_rows("quantile_gbm", "T_j_max", {
        "crossed_share": crossed.mean(), "n_trees_lower": quantile.lower.n_iter_,
        "n_trees_upper": quantile.upper.n_iter_}))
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
    for method, (color, label) in STYLE.items():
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
        for method in ("ensemble", "quantile_gbm"):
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
    fig.suptitle("T_j_max uncertainty: surrogate error against the solver, validation rows only, "
                 "dataset v1", x=0.01, ha="left", fontsize=12, color=INK)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def validation_stage(df, features, cfg, scfg, path, figure, n_jobs: int = -1) -> None:
    """Fit and score every split on its train and validation rows; write the CSV and figure."""
    bands = comparison_splits(df, scfg)  # "random" comes first
    random_val = _solved(df, bands["random"]["val"])
    frames, shared = [], {}
    for name, split in bands.items():
        start = time.perf_counter()
        blocks = split_report(name, df, features, split, random_val, shared, cfg, scfg, n_jobs)
        frames.append(pd.concat(blocks).assign(split=name))
        print(f"{name}: fitted and scored in {time.perf_counter() - start:.0f} s")
    table = pd.concat(frames, ignore_index=True)[COLUMNS]
    table.to_csv(path, index=False)
    plot(table, figure)
    shown = table[(table.split == "random") & ~table.quantity.str.startswith("distance_bin")
                  & (table.quantity != "coverage_curve")]
    print(shown.drop(columns=["split", "note"]).to_string(index=False,
                                                          float_format=lambda v: f"{v:.5g}"))
    print(f"wrote {path.relative_to(REPO_ROOT)} and {figure.relative_to(REPO_ROOT)}")


def near_limit_stage(df, features, cfg, scfg, bounds, path, n_jobs: int = -1) -> None:
    """Score each method on new solver points within the boundary band of T_j_lim (D34)."""
    near, z, coverage = scfg["uq"]["near_limit"], scfg["z"], scfg["uq"]["coverage"]
    split = comparison_splits(df, scfg)["random"]
    members = fit_ensemble(features, df, split, cfg, scfg, n_jobs=n_jobs)
    quantile = fit_quantile_gbm(features, df, split, cfg, scfg)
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
    hits = {m: covered(t, *predicted[m], factors[m]["two"], factors[m]["up"], z=z)
            for m in ("ensemble", "constant")}
    paired = {}
    for side in SIDES:
        a, b, p = mcnemar_exact(hits["ensemble"][side], hits["constant"][side])
        paired |= {f"{side}_only_ensemble": a, f"{side}_only_constant": b, f"{side}_p_value": p}
    frames.append(long_rows("ensemble_vs_constant", "mcnemar_recalibrated", paired,
                            "exact McNemar, two-sided p, the same scored points"))
    table = pd.concat(frames, ignore_index=True)
    table.to_csv(path, index=False)
    print(table.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    print(f"wrote {path.relative_to(REPO_ROOT)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ is not in cp1252, the default when piped
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--near-limit", action="store_true",
                        help="score new solver points near T_j_lim instead of the validation rows")
    near_limit = parser.parse_args().near_limit
    cfg, scfg = load_config(), load_surrogate_config()
    version = scfg["dataset_version"]
    df = load_dataset(version)[0].reset_index(drop=True)
    start = time.perf_counter()
    features = build_features(df, cfg)
    if near_limit:
        bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
        near_limit_stage(df, features, cfg, scfg, bounds,
                         REPO_ROOT / "reports" / f"surrogate_uq_near_limit_v{version}.csv")
    else:
        validation_stage(df, features, cfg, scfg,
                         REPO_ROOT / "reports" / f"surrogate_uq_validation_v{version}.csv",
                         REPO_ROOT / "reports" / "figures" / "surrogate_uncertainty.png")
    print(f"total {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
