"""Residual-hybrid T_j_max candidates on validation rows only (SPEC §10 model 4; decisions.md D33).

    python scripts/run_surrogate_hybrid.py

Writes reports/surrogate_hybrid_validation_v{N}.csv: each candidate and the ridge reference, fitted
on train and scored on validation, with the monotonicity sweeps. The random split decides the
comparison; the other splits' validation bands are information only. No test row is read, and no
model file is saved.
"""

import sys
import time

import pandas as pd

from dcct.data.io import load_dataset
from dcct.physics.config import REPO_ROOT, load_config
from dcct.surrogate.evaluate import SIGMA_LABEL
from dcct.surrogate.features import build_features
from dcct.surrogate.hybrid import comparison_splits, fit_hybrid, t_j_report
from dcct.surrogate.train import load_surrogate_config

COLUMNS = ["split", "model", "quantity", "metric", "value", "note"]
PRINTED = ("MAE", "P99", "max_abs", "sigma_K", "rate_of_pred_safe", "violation_rate",
           "wrong_step_share", "max_violation", "n_trees")


def validation_stage(df, features, cfg, scfg, bounds, path) -> None:
    """Fit and score every candidate on each split's train and validation rows."""
    frames = []
    for name, split in comparison_splits(df, scfg).items():
        start = time.perf_counter()
        _, probes, sigma_K = fit_hybrid(features, df, split, cfg, scfg, n_jobs=-1)
        predictors = {model: probe.predict_t_j for model, probe in probes.items()}
        report = t_j_report(predictors, sigma_K, df.iloc[split["val"]], cfg, scfg, bounds)
        trees = pd.DataFrame([(model, "residual", "n_trees", float(probe.residual.n_iter_))
                              for model, probe in probes.items() if probe.residual is not None],
                             columns=report.columns)
        frames.append(pd.concat([report, trees]).assign(split=name))
        print(f"{name}: fitted and scored in {time.perf_counter() - start:.0f} s")
    table = pd.concat(frames, ignore_index=True)
    table["note"] = table.quantity.map({"C1": SIGMA_LABEL}).fillna("")
    table = table[COLUMNS]
    table.to_csv(path, index=False)
    shown = table[table.metric.isin(PRINTED) & (table.split == "random")]
    print(shown.drop(columns="note").to_string(index=False, float_format=lambda v: f"{v:.5g}"))
    print(f"false-safe rates: {SIGMA_LABEL}\nwrote {path.relative_to(REPO_ROOT)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # σ̂ is not in cp1252, the default when piped
    cfg, scfg = load_config(), load_surrogate_config()
    version = scfg["dataset_version"]
    df = load_dataset(version)[0].reset_index(drop=True)
    bounds = load_config(REPO_ROOT / "config" / "sampling_bounds.json")
    path = REPO_ROOT / "reports" / f"surrogate_hybrid_validation_v{version}.csv"
    start = time.perf_counter()
    validation_stage(df, build_features(df, cfg), cfg, scfg, bounds, path)
    print(f"total {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
