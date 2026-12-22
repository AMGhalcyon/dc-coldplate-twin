"""Day 14 baselines: splits, metrics and a parity figure (SPEC §10; decisions.md D31).

Fits the 0-D physics estimate and the ridge baseline on four splits of the operating dataset,
writes reports/surrogate_metrics_v{N}.csv (long format: split, model, quantity, metric, value)
and reports/figures/surrogate_parity_baselines.png, saves the random-split ridge with its
sidecar to data/generated/ (gitignored), and prints the headline numbers and the maximum
relative error of the closed-form FWS pump power on the dataset.

The random split is the acceptance split; the two extrapolation splits are stress tests and the
topology split is a limitation demo (D31): the model deployed in Week 4 is trained on the full
ranges.

    python scripts/run_surrogate.py
"""

import sys
from functools import partial

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from dcct.data.io import OFFICIAL_DIR, file_sha256, load_dataset  # noqa: E402
from dcct.physics.config import DEFAULT_CONFIG, REPO_ROOT, load_config  # noqa: E402
from dcct.surrogate.evaluate import SIGMA_LABEL  # noqa: E402
from dcct.surrogate.features import build_features  # noqa: E402
from dcct.surrogate.models import save_model, w_pump_fws_W  # noqa: E402
from dcct.surrogate.train import (  # noqa: E402
    MODEL_NAMES,
    SPLIT_NAMES,
    SURROGATE_CONFIG,
    fit_ridge,
    load_surrogate_config,
    make_splits,
    run_baselines,
)

FIG_PATH = REPO_ROOT / "reports" / "figures" / "surrogate_parity_baselines.png"
SPLIT_TITLES = {"random": "random 15 % test",
                "extrap_T_amb": "stress test: T_amb ≥ 35 °C",
                "extrap_u": "stress test: u > 0.9",
                "topology": "limitation demo: 2 GPUs in series"}
MODEL_LABELS = {"physics_0d": "0-D physics", "ridge": "ridge, 2nd-order polynomial"}
BLUE, ORANGE, INK, GRID = "#257de0", "#f47230", "#191919", "#e5e5e5"  # validated with dataviz
AXIS_LIMITS_C = (20, 130)


def metric(table: pd.DataFrame, split: str, model: str, quantity: str, name: str) -> float:
    """One value of the long metrics table; NaN if the model has no such quantity."""
    row = table[(table.split == split) & (table.model == model) & (table.quantity == quantity)
                & (table.metric == name)]
    return float(row.value.iloc[0]) if len(row) else float("nan")


def plot_parity(table: pd.DataFrame, preds: dict, cfg: dict, scfg: dict) -> None:
    """T_j parity: rows are models, columns are splits; the limit is dashed."""
    lim_C = cfg["T_j_lim_C"]
    fig, axes = plt.subplots(len(MODEL_NAMES), len(SPLIT_NAMES), figsize=(15, 7.6), sharex=True,
                             sharey=True, layout="constrained")
    for i, model in enumerate(MODEL_NAMES):
        for j, split in enumerate(SPLIT_NAMES):
            ax, p = axes[i, j], preds[(split, model)].dropna(subset=["T_j_true"])
            miss = (p.C1 == 1) & (p.T_j_pred + scfg["z"] * p.sigma_K <= lim_C)
            ax.scatter(p.T_j_true[~miss], p.T_j_pred[~miss], s=3, color=BLUE, alpha=0.25,
                       linewidths=0, rasterized=True)
            ax.scatter(p.T_j_true[miss], p.T_j_pred[miss], s=16, color=ORANGE, edgecolors=INK,
                       linewidths=0.5)
            ax.plot(AXIS_LIMITS_C, AXIS_LIMITS_C, color=INK, lw=0.8)
            ax.axvline(lim_C, color=INK, lw=0.8, ls="--")
            ax.axhline(lim_C, color=INK, lw=0.8, ls="--")
            n_miss, n_safe = (metric(table, split, model, "C1", k)
                              for k in ("n_false_safe", "n_pred_safe"))
            rate = metric(table, split, model, "C1", "rate_of_pred_safe")
            ax.text(0.97, 0.04, f"MAE {metric(table, split, model, 'T_j_max', 'MAE'):.2f} K\n"
                    f"false-safe {n_miss:.0f} of {n_safe:.0f}\npredicted safe "
                    f"({100 * rate:.2f} %,\nconstant σ̂)",
                    transform=ax.transAxes, ha="right", va="bottom", fontsize=8.5, color=INK)
            if i == 0:
                ax.set_title(SPLIT_TITLES[split], fontsize=10.5, color=INK)
            if j == 0:
                ax.set_ylabel(f"{MODEL_LABELS[model]}\npredicted T_j,max [°C]", color=INK)
            if i == len(MODEL_NAMES) - 1:
                ax.set_xlabel("solver T_j,max [°C]", color=INK)
            ax.set_xlim(AXIS_LIMITS_C)
            ax.set_ylim(AXIS_LIMITS_C)
            ax.set_aspect("equal")
            ax.grid(color=GRID)
            ax.set_axisbelow(True)
    handles = [plt.Line2D([], [], marker="o", ls="", color=BLUE, alpha=0.6,
                          label="test rows (solver)"),
               plt.Line2D([], [], marker="o", ls="", color=ORANGE, mec=INK,
                          label=f"false-safe: C1 violated, predicted T_j + {scfg['z']}·σ̂ ≤ "
                                f"{lim_C} °C\n({SIGMA_LABEL})"),
               plt.Line2D([], [], color=INK, ls="--", label=f"T_j limit {lim_C} °C")]
    fig.legend(handles=handles, loc="outside lower center", ncol=3, frameon=False)
    fig.suptitle("Baseline surrogates, junction temperature: model-estimated, dataset v1, "
                 "test rows only", x=0.01, ha="left", fontsize=12, color=INK)
    FIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_PATH, dpi=150)
    plt.close(fig)


def print_summary(table: pd.DataFrame) -> None:
    """Headline numbers per split and model."""
    for split in SPLIT_NAMES:
        sizes = [metric(table, split, "ridge", "split", f"n_{k}") for k in ("train", "val", "test")]
        print(f"\n{split}: train {sizes[0]:.0f}, validation {sizes[1]:.0f}, test {sizes[2]:.0f}")
        for model in MODEL_NAMES:
            m = partial(metric, table, split, model)
            print(f"  {model:10s} T_j MAE {m('T_j_max', 'MAE'):6.2f} K, "
                  f"P99 {m('T_j_max', 'P99'):6.2f}, max {m('T_j_max', 'max_abs'):6.2f}; "
                  f"sigma {m('T_j_max', 'sigma_K'):.2f} K; "
                  f"P_total MAPE {100 * m('P_total_W', 'MAPE'):.2f} %; chiller MAPE+ "
                  f"{100 * m('W_chiller_W', 'MAPE_positive'):.1f} %, "
                  f"WAPE {100 * m('W_chiller_W', 'WAPE'):.1f} %")
            print(f"  {'':10s} false-safe ({SIGMA_LABEL}) of predicted safe: "
                  f"all {m('C1', 'n_false_safe'):.0f}/"
                  f"{m('C1', 'n_pred_safe'):.0f} = {100 * m('C1', 'rate_of_pred_safe'):.2f} %, "
                  f"band {m('C1', 'band_n_false_safe'):.0f}/{m('C1', 'band_n_pred_safe'):.0f} = "
                  f"{100 * m('C1', 'band_rate_of_pred_safe'):.2f} %; of all rows "
                  f"{100 * m('C1', 'rate_of_all'):.2f} %; of unsafe rows "
                  f"{100 * m('C1', 'rate_of_unsafe'):.2f} %; excluded {m('C1', 'n_excluded'):.0f}")
            print(f"  {'':10s} out_of_property_range rows flagged by the C4 rule: "
                  f"{m('C4_failed_rows', 'n_flagged'):.0f} of {m('C4_failed_rows', 'n_rows'):.0f}, "
                  f"false-safe {m('C4_failed_rows', 'n_false_safe'):.0f}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ̂ is not in cp1252, the default when piped
    cfg, scfg = load_config(), load_surrogate_config()
    version = scfg["dataset_version"]
    df, dataset_meta = load_dataset(version)
    table, preds = run_baselines(df, cfg, scfg)
    csv_path = REPO_ROOT / "reports" / f"surrogate_metrics_v{version}.csv"
    table.to_csv(csv_path, index=False)
    plot_parity(table, preds, cfg, scfg)
    print_summary(table)

    solved = df[df.status == "ok"]
    rel = (w_pump_fws_W(solved.V_fws_frac, cfg) / solved.W_pump_fws_W - 1).abs()
    print(f"\nW_pump_fws closed form on {len(solved)} solved rows: max relative error "
          f"{rel.max():.2e}")

    split = make_splits(df, scfg)["random"]
    model, sigma_K = fit_ridge(build_features(df, cfg), df, split, scfg)
    model_path = OFFICIAL_DIR / f"surrogate_ridge_random_v{version}.joblib"
    save_model(model, model_path, {
        "role": "baseline, random split; the Week 4 model is refit on the full ranges",
        "split": "random", "sigma_T_j_K": sigma_K, "z": scfg["z"],
        "dataset": {"version": version, "git_commit": dataset_meta["provenance"]["git_commit"],
                    "created_utc": dataset_meta["created_utc"]},
        "config_sha256": {p.name: file_sha256(p) for p in (DEFAULT_CONFIG, SURROGATE_CONFIG)}})
    print(f"wrote {csv_path.relative_to(REPO_ROOT)}, {FIG_PATH.relative_to(REPO_ROOT)} and "
          f"{model_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
