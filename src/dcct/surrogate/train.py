"""Splits and baseline runs (SPEC §10; decisions.md D31).

The random split is the acceptance split and the basis of the deployed model. The two
extrapolation splits are stress tests only, and the topology split is a limitation demo: the
Week 4 model is trained on the full u and T_amb ranges. Validation rows pick the ridge alpha and
σ̂; the test rows are touched only by ``evaluate_predictions`` (CLAUDE.md rule 8). After tuning,
each model is refit on train + validation.
"""

import numpy as np
import pandas as pd

from dcct.physics.config import REPO_ROOT, load_config
from dcct.surrogate.evaluate import SIGMA_LABEL, evaluate_predictions
from dcct.surrogate.features import build_features, physics_0d
from dcct.surrogate.models import RidgeSurrogate, predict_all, tune_alphas

SURROGATE_CONFIG = REPO_ROOT / "config" / "surrogate.json"
SPLIT_NAMES = ("random", "extrap_T_amb", "extrap_u", "topology")
MODEL_NAMES = ("physics_0d", "ridge")
METRIC_COLUMNS = ["split", "model", "quantity", "metric", "value", "note"]


def load_surrogate_config(path=SURROGATE_CONFIG) -> dict:
    """Read ``config/surrogate.json`` (splits, seed, alpha grid, z, boundary band)."""
    return load_config(path)


def _edge_split(x: np.ndarray, spec: dict) -> dict[str, np.ndarray]:
    """Train below ``val_from``, validation up to ``test_from``, test from there up."""
    if spec["edge_belongs_to_upper_set"]:
        def above(edge):
            return x >= edge
    else:
        def above(edge):
            return x > edge
    test = above(spec["test_from"])
    val = above(spec["val_from"]) & ~test
    return {"train": np.flatnonzero(~(test | val)), "val": np.flatnonzero(val),
            "test": np.flatnonzero(test)}


def make_splits(df: pd.DataFrame, scfg: dict) -> dict[str, dict[str, np.ndarray]]:
    """Positional row indices of train, validation and test for every split (SPEC §10).

    Args:
        df: stored dataset rows, every row (failed solves too) [-].
        scfg: ``config/surrogate.json``.

    Returns:
        {split name: {"train", "val", "test": sorted positions}}; each split partitions the rows.
    """
    n, spec = len(df), scfg["splits"]
    perm = np.random.default_rng([scfg["seed"], 0]).permutation(n)
    n_train, n_val = round(spec["random"]["train"] * n), round(spec["random"]["val"] * n)
    random = {"train": np.sort(perm[:n_train]), "val": np.sort(perm[n_train:n_train + n_val]),
              "test": np.sort(perm[n_train + n_val:])}
    topo = spec["topology"]
    is_test = df[topo["column"]].to_numpy() == topo["test_value"]
    pool = np.random.default_rng([scfg["seed"], 1]).permutation(np.flatnonzero(~is_test))
    n_topo_val = round(topo["val_share"] * len(pool))
    topology = {"train": np.sort(pool[n_topo_val:]), "val": np.sort(pool[:n_topo_val]),
                "test": np.flatnonzero(is_test)}
    return {"random": random,
            "extrap_T_amb": _edge_split(df[spec["extrap_T_amb"]["column"]].to_numpy(),
                                        spec["extrap_T_amb"]),
            "extrap_u": _edge_split(df[spec["extrap_u"]["column"]].to_numpy(), spec["extrap_u"]),
            "topology": topology}


def _solved(df: pd.DataFrame, positions: np.ndarray) -> np.ndarray:
    return positions[(df["status"].to_numpy() == "ok")[positions]]


def _rmse(error: pd.Series) -> float:
    return float(np.sqrt(np.mean(np.square(error.to_numpy(float)))))


def fit_ridge(features: pd.DataFrame, df: pd.DataFrame, split: dict[str, np.ndarray],
              scfg: dict) -> tuple[RidgeSurrogate, float]:
    """Tune alpha on the validation rows, then refit on train + validation (solved rows only).

    Args:
        features: ``build_features(df)``, every row [-].
        df: stored dataset rows [-].
        split: one entry of ``make_splits``.
        scfg: ``config/surrogate.json``.

    Returns:
        (the refit model, σ̂ = validation RMSE of T_j_max before the refit [K]).
    """
    train, val = _solved(df, split["train"]), _solved(df, split["val"])
    alphas = tune_alphas(features.iloc[train], df.iloc[train], features.iloc[val], df.iloc[val],
                         scfg["alphas"], scfg["targets"])
    probe = RidgeSurrogate(alphas).fit(features.iloc[train], df.iloc[train])
    sigma_K = _rmse(probe.predict(features.iloc[val])["T_j_max"] - df["T_j_max"].iloc[val])
    both = np.concatenate([train, val])
    return RidgeSurrogate(alphas).fit(features.iloc[both], df.iloc[both]), sigma_K


def run_baselines(df: pd.DataFrame, cfg: dict,
                  scfg: dict) -> tuple[pd.DataFrame, dict[tuple[str, str], pd.DataFrame]]:
    """Both baselines on all four splits (SPEC §10 models 1; D31).

    Args:
        df: stored dataset rows, every row [-].
        cfg: full config.
        scfg: ``config/surrogate.json``.

    Returns:
        (metrics in long format ``METRIC_COLUMNS``, with the split sizes and σ̂ as rows and the
        σ̂ kind (``SIGMA_LABEL``) in ``note`` on the C1 rows;
        {(split, model): DataFrame of T_j_true, T_j_pred, C1} for the parity figure).
    """
    df = df.reset_index(drop=True)
    features, zero_d = build_features(df, cfg), physics_0d(df, cfg, scfg)
    frames, preds = [], {}
    for name, split in make_splits(df, scfg).items():
        val, test = _solved(df, split["val"]), split["test"]
        ridge, ridge_sigma_K = fit_ridge(features, df, split, scfg)
        zero_sigma_K = _rmse(zero_d["T_j_max"].iloc[val] - df["T_j_max"].iloc[val])
        truth = df.iloc[test]
        for model, pred, sigma_K in (
                ("physics_0d", zero_d.iloc[test], zero_sigma_K),
                ("ridge", predict_all(ridge, truth, cfg), ridge_sigma_K)):
            sizes = [("split", f"n_{k}", float(len(split[k]))) for k in ("train", "val", "test")]
            extra = pd.DataFrame(sizes + [("T_j_max", "sigma_K", sigma_K)],
                                 columns=["quantity", "metric", "value"])
            frames.append(pd.concat([evaluate_predictions(truth, pred, sigma_K, cfg, scfg), extra])
                          .assign(split=name, model=model))
            preds[(name, model)] = pd.DataFrame({"T_j_true": truth["T_j_max"].to_numpy(),
                                                 "T_j_pred": pred["T_j_max"].to_numpy(),
                                                 "C1": truth["C1"].to_numpy(),
                                                 "sigma_K": sigma_K})
    table = pd.concat(frames, ignore_index=True)
    table["note"] = np.where(table.quantity == "C1", SIGMA_LABEL, "")  # D31
    return table[METRIC_COLUMNS], preds
