"""MLP surrogates on validation rows only (SPEC §10 model 3; decisions.md D33).

    python scripts/run_surrogate_mlp.py     # needs the torch extra

Writes reports/surrogate_mlp_validation_v{N}.csv: the three candidates, fitted on train and scored
on validation with the same T_j report as the residual hybrids; for the multi-output model also
the other targets and, on the random split, P_total with the D32 hurdle's chiller power. The
random split decides the comparison; the other bands are information only. No test row is read,
and no model file is saved.
"""

import sys
import time

import pandas as pd

from dcct.data.io import load_dataset
from dcct.physics.config import REPO_ROOT, load_config
from dcct.surrogate.evaluate import SIGMA_LABEL, evaluate_predictions
from dcct.surrogate.features import build_features
from dcct.surrogate.gbm import fit_gbm
from dcct.surrogate.hybrid import comparison_splits, t_j_report
from dcct.surrogate.mlp import fit_mlp
from dcct.surrogate.models import PARTS_OF_P_TOTAL, w_pump_fws_W
from dcct.surrogate.train import load_surrogate_config

COLUMNS = ["split", "model", "quantity", "metric", "value", "note"]
PRINTED = ("MAE", "P99", "max_abs", "MAPE", "sigma_K", "rate_of_pred_safe", "violation_rate",
           "wrong_step_share", "max_violation", "n_epochs")


def multi_output_report(model, features, df, split, cfg, scfg, p_total: bool) -> pd.DataFrame:
    """The non-T_j targets of ``mlp_multi`` on validation rows; with ``p_total``, P_total too."""
    truth = df.iloc[split["val"]]
    pred = model.predict(truth).drop(columns="T_j_max")
    if p_total:
        hurdle = fit_gbm(features, df, split, cfg, scfg, n_jobs=-1)[1]
        forms = hurdle.chiller_forms(features.iloc[split["val"]])
        pred["W_chiller_W"] = forms[f"{scfg['chiller_variant']}_expected"]
        pred["W_pump_fws_W"] = w_pump_fws_W(truth["V_fws_frac"].to_numpy(float), cfg)
        pred["P_total_W"] = pred[list(PARTS_OF_P_TOTAL)].sum(axis=1)
        pred = pred.drop(columns=["W_chiller_W", "W_pump_fws_W"])
    return evaluate_predictions(truth, pred, 0.0, cfg, scfg).assign(model="mlp_multi")


def validation_stage(df, features, cfg, scfg, bounds, path) -> None:
    """Fit and score every candidate on each split's train and validation rows."""
    frames = []
    for name, split in comparison_splits(df, scfg).items():
        start = time.perf_counter()
        models, sigma_K = fit_mlp(features, df, split, cfg, scfg, n_jobs=-1)
        predictors = {m: model.predict_t_j for m, model in models.items()}
        report = t_j_report(predictors, sigma_K, df.iloc[split["val"]], cfg, scfg, bounds)
        epochs = pd.DataFrame([(m, "network", "n_epochs", float(model.epochs))
                               for m, model in models.items()], columns=report.columns)
        extra = multi_output_report(models["mlp_multi"], features, df, split, cfg, scfg,
                                    p_total=name == "random")
        frames.append(pd.concat([report, epochs, extra]).assign(split=name))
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
    path = REPO_ROOT / "reports" / f"surrogate_mlp_validation_v{version}.csv"
    start = time.perf_counter()
    validation_stage(df, build_features(df, cfg), cfg, scfg, bounds, path)
    print(f"total {time.perf_counter() - start:.0f} s")


if __name__ == "__main__":
    main()
