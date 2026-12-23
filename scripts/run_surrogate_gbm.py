"""Gradient-boosted surrogate on the operating dataset (SPEC §10 model 2; decisions.md D32).

Two stages, so that the test rows are scored once, after every choice is made:

    python scripts/run_surrogate_gbm.py          # random split, train and validation rows only
    python scripts/run_surrogate_gbm.py --test   # all four splits, test rows
    python scripts/run_surrogate_gbm.py --folds  # k-fold spread of the chiller error, no test row

The first writes reports/surrogate_gbm_validation_v{N}.csv: the model fitted on train, scored on
validation (constrained against unconstrained T_j, the four W_chiller forms, the mode
accuracies), the monotonicity sweeps and the share of the small chiller powers. Set
``chiller_variant`` in config/surrogate.json from it. The second refuses to run if that variant
is not the better one on validation, and writes reports/surrogate_gbm_test_v{N}.csv and
reports/figures/surrogate_gbm.png. No model file is saved.

``--folds`` writes reports/surrogate_gbm_folds_v{N}.csv: the configured chiller variant fitted once
per fold (``n_folds`` in config/surrogate.json) on the random split's train and validation rows,
each time scored on the held-out fold, with a separate slice of the other rows (the random split's
validation share) for early stopping. It selects no model.
"""

import argparse
import sys
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from dcct.data.io import load_dataset  # noqa: E402
from dcct.physics.config import REPO_ROOT, load_config  # noqa: E402
from dcct.surrogate.evaluate import SIGMA_LABEL, evaluate_predictions  # noqa: E402
from dcct.surrogate.features import build_features  # noqa: E402
from dcct.surrogate.gbm import (  # noqa: E402
    check_chiller_variant,
    evaluate_gbm,
    fit_gbm,
    monotonicity_sweeps,
)
from dcct.surrogate.train import (  # noqa: E402
    SPLIT_NAMES,
    load_surrogate_config,
    make_splits,
)
from run_surrogate import (  # noqa: E402
    AXIS_LIMITS_C,
    BLUE,
    GRID,
    INK,
    ORANGE,
    SPLIT_TITLES,
    metric,
)

FIG_PATH = REPO_ROOT / "reports" / "figures" / "surrogate_gbm.png"
CHILLER_LIMITS_KW = (0, 40)
COLUMNS = ["split", "model", "quantity", "metric", "value", "note"]
PRINTED = {("T_j_max", "MAE"), ("T_j_max", "P99"), ("T_j_max", "sigma_K"), ("P_total_W", "MAPE"),
           ("W_chiller_W", "WAPE"), ("W_chiller_W", "MAPE_positive"), ("C1", "rate_of_pred_safe"),
           ("C1", "band_rate_of_pred_safe"), ("C4_failed_rows", "n_false_safe"),
           ("mode", "accuracy_on_off"), ("mode", "accuracy_3class")}


def sweep_rows(model, bounds: dict, scfg: dict) -> pd.DataFrame:
    """Monotonicity sweeps of both T_j models in the long layout."""
    frames = []
    for name, predict in (("gbm", model.predict_t_j), ("gbm_free", model.predict_t_j_free)):
        got = monotonicity_sweeps(predict, bounds, seed=scfg["seed"], **scfg["sweeps"])
        got = got.drop(columns="wrong_step_share")  # not in the D32 reports
        long = got.melt(id_vars="input", var_name="metric", value_name="value")
        frames.append(long.assign(model=name, quantity="sweep_" + long.input)
                      .drop(columns="input"))
    return pd.concat(frames, ignore_index=True)


def small_chiller_rows(df: pd.DataFrame, rows, scfg: dict) -> pd.DataFrame:
    """Share of the chiller-on rows and of their energy below ``chiller_small_W``."""
    W_W = df.W_chiller_W.iloc[rows].dropna()
    on = W_W[W_W > 0]
    small = on[on <= scfg["chiller_small_W"]]
    return pd.DataFrame({"model": "data", "quantity": "W_chiller_below_small",
                         "metric": ["n_on_rows", "share_of_on_rows", "share_of_energy"],
                         "value": [float(len(on)), len(small) / len(on), small.sum() / on.sum()]})


def finish(frames: list[pd.DataFrame], path) -> pd.DataFrame:
    """Label the C1 rows, write the CSV and print the headline rows."""
    table = pd.concat(frames, ignore_index=True)
    table["note"] = table.quantity.map({"C1": SIGMA_LABEL}).fillna("")
    table = table[COLUMNS]
    table.to_csv(path, index=False)
    keys = list(zip(table.quantity, table.metric, strict=True))
    shown = table[[k in PRINTED or k[0].startswith("sweep_") or k[0] == "W_chiller_below_small"
                   for k in keys]]
    print(shown.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    print(f"false-safe rates: {SIGMA_LABEL}\nwrote {path.relative_to(REPO_ROOT)}")
    return table


def validation_stage(df, features, cfg, scfg, bounds, path) -> None:
    """Random split only; no test row is read."""
    split = make_splits(df, scfg)["random"]
    _, probe, sigma = fit_gbm(features, df, split, cfg, scfg, n_jobs=-1)
    both = [*split["train"], *split["val"]]
    frames = [evaluate_gbm(probe, sigma, df.iloc[split["val"]], cfg, scfg),
              sweep_rows(probe, bounds, scfg), small_chiller_rows(df, both, scfg)]
    finish([f.assign(split="random") for f in frames], path)


def test_stage(df, features, cfg, scfg, bounds, path) -> None:
    """All four splits on their test rows; the variant is checked before the first is scored."""
    frames, preds = [], {}
    for name, split in make_splits(df, scfg).items():  # "random" comes first
        start = time.perf_counter()
        model, probe, sigma = fit_gbm(features, df, split, cfg, scfg, n_jobs=-1)
        if name == "random":
            check_chiller_variant(evaluate_gbm(probe, sigma, df.iloc[split["val"]], cfg, scfg),
                                  scfg)
        truth = df.iloc[split["test"]]
        sizes = pd.DataFrame({"model": "gbm", "quantity": "split",
                              "metric": [f"n_{k}" for k in ("train", "val", "test")],
                              "value": [float(len(split[k])) for k in ("train", "val", "test")]})
        frames += [f.assign(split=name) for f in
                   (evaluate_gbm(model, sigma, truth, cfg, scfg),
                    sweep_rows(model, bounds, scfg), sizes)]
        at_test = features.iloc[split["test"]]
        forms = model.chiller_forms(at_test)
        preds[name] = truth.assign(gbm=model.predict_t_j(at_test),
                                   gbm_free=model.predict_t_j_free(at_test),
                                   W_hat_W=forms[f"{scfg['chiller_variant']}_expected"],
                                   sigma_gbm=sigma["gbm"], sigma_gbm_free=sigma["gbm_free"])
        print(f"{name}: fitted and scored in {time.perf_counter() - start:.0f} s")
    plot_parity(finish(frames, path), preds, cfg, scfg)


def fold_splits(df: pd.DataFrame, scfg: dict) -> list[dict]:
    """``n_folds`` folds of the random split's train + validation positions (D32).

    Args:
        df: stored dataset rows [-].
        scfg: ``config/surrogate.json`` (``n_folds``, ``seed``, random validation share).

    Returns:
        One {"train", "val": early-stopping slice, "test": held-out fold} of sorted positions per
        fold. The random split's test rows are in none of them.
    """
    random = make_splits(df, scfg)["random"]
    rng = np.random.default_rng([scfg["seed"], 3])
    pool = rng.permutation(np.concatenate([random["train"], random["val"]]))
    folds = []
    for held in np.array_split(pool, scfg["n_folds"]):
        rest = rng.permutation(np.setdiff1d(pool, held))
        n_stop = round(scfg["splits"]["random"]["val"] * len(rest))
        folds.append({"train": np.sort(rest[n_stop:]), "val": np.sort(rest[:n_stop]),
                      "test": np.sort(held)})
    return folds


def folds_stage(df, features, cfg, scfg, bounds, path) -> None:
    """Chiller error of the configured variant on each held-out fold, with its worst row."""
    variant, rows = scfg["chiller_variant"], []
    above = f"MAPE_above_{scfg['chiller_small_W']:g}_W"
    for i, split in enumerate(fold_splits(df, scfg), 1):
        model = fit_gbm(features, df, split, cfg, scfg, n_jobs=-1)[0]
        truth = df.iloc[split["test"]]
        W_hat = model.chiller_forms(features.iloc[split["test"]])[f"{variant}_expected"]
        pred = pd.DataFrame({"W_chiller_W": W_hat}, index=truth.index)
        got = evaluate_predictions(truth, pred, 0.0, cfg, scfg).set_index("metric").value
        y = truth.W_chiller_W
        error_W = (pred.W_chiller_W - y).abs()
        worst = (error_W / y).where(y > 0).idxmax()
        rows.append({"fold": i, "n_rows": len(truth), "n_on": int((y > 0).sum()),
                     "MAPE_positive": got["MAPE_positive"], above: got[above],
                     "WAPE": got["WAPE"], "worst_row": worst, "worst_W_true": y[worst],
                     "worst_W_pred": pred.W_chiller_W[worst],
                     "worst_APE": error_W[worst] / y[worst],
                     "max_abs_error_W": error_W.max()})
    table = pd.DataFrame(rows)
    table.to_csv(path, index=False)
    print(table.to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    print(f"wrote {path.relative_to(REPO_ROOT)}")


def plot_parity(table: pd.DataFrame, preds: dict, cfg: dict, scfg: dict) -> None:
    """Rows: monotone T_j, unconstrained T_j, chiller power; columns: the four splits."""
    lim_C, z, variant = cfg["T_j_lim_C"], scfg["z"], scfg["chiller_variant"]
    labels = {"gbm": "monotone GBM", "gbm_free": "unconstrained GBM"}
    fig, axes = plt.subplots(3, len(SPLIT_NAMES), figsize=(15, 11.4), sharex="row", sharey="row",
                             layout="constrained")
    for j, split in enumerate(SPLIT_NAMES):
        p = preds[split][preds[split].status == "ok"]
        for i, model in enumerate(labels):
            ax = axes[i, j]
            miss = (p.C1 == 1) & (p[model] + z * p[f"sigma_{model}"] <= lim_C)
            ax.scatter(p.T_j_max[~miss], p[model][~miss], s=3, color=BLUE, alpha=0.25,
                       linewidths=0, rasterized=True)
            ax.scatter(p.T_j_max[miss], p[model][miss], s=16, color=ORANGE, edgecolors=INK,
                       linewidths=0.5)
            ax.plot(AXIS_LIMITS_C, AXIS_LIMITS_C, color=INK, lw=0.8)
            ax.axvline(lim_C, color=INK, lw=0.8, ls="--")
            ax.axhline(lim_C, color=INK, lw=0.8, ls="--")
            n_miss, n_safe, rate = (metric(table, split, model, "C1", k) for k in
                                    ("n_false_safe", "n_pred_safe", "rate_of_pred_safe"))
            ax.text(0.97, 0.04, f"MAE {metric(table, split, model, 'T_j_max', 'MAE'):.2f} K\n"
                    f"false-safe {n_miss:.0f} of {n_safe:.0f}\npredicted safe "
                    f"({100 * rate:.2f} %,\nconstant σ̂)",
                    transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, color=INK)
            ax.set(xlim=AXIS_LIMITS_C, ylim=AXIS_LIMITS_C, xlabel="solver T_j,max [°C]")
            if j == 0:
                ax.set_ylabel(f"{labels[model]}\npredicted T_j,max [°C]", color=INK)
        axes[0, j].set_title(SPLIT_TITLES[split], fontsize=10.5, color=INK)
        ax, name = axes[2, j], f"chiller_{variant}_expected"
        ax.scatter(p.W_chiller_W / 1e3, p.W_hat_W / 1e3, s=3, color=BLUE, alpha=0.25,
                   linewidths=0, rasterized=True)
        ax.plot(CHILLER_LIMITS_KW, CHILLER_LIMITS_KW, color=INK, lw=0.8)
        ax.text(0.03, 0.96, f"WAPE {100 * metric(table, split, name, 'W_chiller_W', 'WAPE'):.1f} %"
                f"\nMAPE (chiller on) "
                f"{100 * metric(table, split, name, 'W_chiller_W', 'MAPE_positive'):.1f} %",
                transform=ax.transAxes, va="top", fontsize=8.5, color=INK)
        ax.set(xlim=CHILLER_LIMITS_KW, ylim=CHILLER_LIMITS_KW, xlabel="solver W_chiller [kW]")
        if j == 0:
            ax.set_ylabel(f"chiller hurdle, {variant.replace('_', ' ')}\npredicted W_chiller [kW]",
                          color=INK)
    for ax in axes.flat:
        ax.set_aspect("equal")
        ax.grid(color=GRID)
        ax.set_axisbelow(True)
    handles = [plt.Line2D([], [], marker="o", ls="", color=BLUE, alpha=0.6,
                          label="test rows (solver)"),
               plt.Line2D([], [], marker="o", ls="", color=ORANGE, mec=INK,
                          label=f"false-safe: C1 violated, predicted T_j + {z}·σ̂ ≤ {lim_C} °C\n"
                                f"({SIGMA_LABEL})"),
               plt.Line2D([], [], color=INK, ls="--", label=f"T_j limit {lim_C} °C")]
    fig.legend(handles=handles, loc="outside lower center", ncol=3, frameon=False)
    fig.suptitle("Gradient-boosted surrogate: model-estimated, dataset v1, test rows only",
                 x=0.01, ha="left", fontsize=12, color=INK)
    FIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_PATH, dpi=150)
    plt.close(fig)
    print(f"wrote {FIG_PATH.relative_to(REPO_ROOT)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ̂ is not in cp1252, the default when piped
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    stages = parser.add_mutually_exclusive_group()
    stages.add_argument("--test", action="store_true", help="score the test rows of all splits")
    stages.add_argument("--folds", action="store_true", help="k-fold chiller error, no test row")
    args = parser.parse_args()

    cfg, scfg = load_config(), load_surrogate_config()
    version = scfg["dataset_version"]
    df = load_dataset(version)[0].reset_index(drop=True)
    features = build_features(df, cfg)
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    stage = "test" if args.test else "folds" if args.folds else "validation"
    run = {"validation": validation_stage, "test": test_stage, "folds": folds_stage}[stage]
    path = REPO_ROOT / "reports" / f"surrogate_gbm_{stage}_v{version}.csv"
    start = time.perf_counter()
    run(df, features, cfg, scfg, bounds, path)
    print(f"total {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
